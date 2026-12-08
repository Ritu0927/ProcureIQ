CREATE SCHEMA resolution;
CREATE MACRO resolution.words(x) AS list_distinct(string_split(coalesce(x, ''), ' '));
CREATE MACRO resolution.reference_tokens(x) AS list_filter(
    list_distinct(regexp_extract_all(lower(coalesce(x, '')), '[a-z0-9]+(?:[-/][a-z0-9]+)+')),
    token -> length(token) >= 8 AND regexp_matches(token, '[0-9]'));
CREATE MACRO resolution.notice_phase(x) AS CASE
    WHEN x IN ('specific procurement notice', 'request for expression of interest', 'invitation for bids',
               'request for bids', 'request for proposals', 'request for expressions of interest',
               'invitation for prequalification') THEN 'solicitation'
    WHEN x IN ('contract award', 'contract award notice', 'goods and works award', 'small contracts award') THEN 'award'
    WHEN x = 'general procurement notice' THEN 'general'
    ELSE 'unknown' END;

CREATE TEMP TABLE link_contracts AS
SELECT contract_id, project_id, signing_date, title, category, method, reference_raw,
       resolution.words(title) AS words, resolution.reference_tokens(reference_raw) AS refs
FROM silver.contracts
WHERE project_id IS NOT NULL AND signing_date IS NOT NULL
  AND contract_versions = 1 AND classification_versions = 1
  AND (title IS NOT NULL OR len(resolution.reference_tokens(reference_raw)) > 0);

CREATE TEMP TABLE link_notices AS
SELECT notice_id, project_id, source_publication_date, title, category, method, notice_type,
       resolution.words(title) AS words, resolution.reference_tokens(description_raw) AS refs
FROM silver.notices
WHERE project_id IS NOT NULL AND source_publication_date IS NOT NULL AND title IS NOT NULL;

CREATE TEMP TABLE title_blocks AS
SELECT project_id, title, count(*) frequency FROM link_notices GROUP BY ALL;
CREATE TEMP TABLE notice_refs AS
SELECT project_id, notice_id, source_publication_date, unnest(refs) AS ref FROM link_notices;
CREATE TEMP TABLE ref_blocks AS
SELECT project_id, ref, count(*) frequency FROM notice_refs GROUP BY ALL;
CREATE TEMP TABLE notice_words AS
SELECT project_id, notice_id, source_publication_date, unnest(list_filter(words,
    word -> length(word) >= 5 AND NOT regexp_full_match(word, '[0-9]+'))) AS word
FROM link_notices;
CREATE TEMP TABLE word_blocks AS
SELECT project_id, word, count(*) AS frequency FROM notice_words GROUP BY ALL
HAVING count(*) <= (SELECT max_project_token_frequency FROM audit.link_config);
CREATE TEMP TABLE contract_words AS
SELECT contract_id, project_id, signing_date, word
FROM (SELECT contract_id, project_id, signing_date, unnest(words) AS word FROM link_contracts) c
JOIN word_blocks w USING (project_id, word)
QUALIFY row_number() over (PARTITION BY contract_id ORDER BY frequency, word)
    <= (SELECT tokens_per_contract FROM audit.link_config);

CREATE TEMP TABLE blocked_candidates AS
WITH exact AS (
    SELECT c.contract_id, n.notice_id, 'exact_title' AS block
    FROM link_contracts c JOIN title_blocks t USING (project_id, title)
    JOIN link_notices n USING (project_id, title), audit.link_config cfg
    WHERE t.frequency <= cfg.max_project_token_frequency
      AND date_diff('day', n.source_publication_date, c.signing_date)
          BETWEEN -cfg.post_signing_review_days AND cfg.max_prior_days
), reference AS (
    SELECT c.contract_id, n.notice_id, 'reference_in_description' AS block
    FROM (SELECT contract_id, project_id, signing_date, unnest(refs) AS ref FROM link_contracts) c
    JOIN ref_blocks b USING (project_id, ref) JOIN notice_refs n USING (project_id, ref), audit.link_config cfg
    WHERE b.frequency <= cfg.max_project_token_frequency
      AND date_diff('day', n.source_publication_date, c.signing_date)
          BETWEEN -cfg.post_signing_review_days AND cfg.max_prior_days
), keyword AS (
    SELECT c.contract_id, n.notice_id, 'rare_keyword' AS block
    FROM contract_words c JOIN word_blocks b USING (project_id, word)
    JOIN notice_words n USING (project_id, word), audit.link_config cfg
    WHERE date_diff('day', n.source_publication_date, c.signing_date)
          BETWEEN -cfg.post_signing_review_days AND cfg.max_prior_days
    GROUP BY c.contract_id, n.notice_id
    HAVING count(*) >= 2
)
SELECT contract_id, notice_id, string_agg(DISTINCT block, '+' ORDER BY block) matching_method
FROM (SELECT * FROM exact UNION ALL SELECT * FROM reference UNION ALL SELECT * FROM keyword)
GROUP BY contract_id, notice_id;

CREATE TEMP TABLE ranked_candidates AS
WITH signals AS (
    SELECT b.*, n.source_publication_date, c.signing_date, resolution.notice_phase(n.notice_type) AS notice_phase,
           date_diff('day', n.source_publication_date, c.signing_date) AS lag_days,
           list_has_any(c.refs, n.refs)::INTEGER AS reference_score,
           coalesce((c.title = n.title)::INTEGER, 0) AS exact_title_score,
           coalesce(len(list_intersect(c.words, n.words))::DOUBLE
               / nullif(len(list_distinct(list_concat(c.words, n.words))), 0), 0) AS token_score,
           CASE WHEN notice_phase = 'award' AND abs(lag_days) <= cfg.post_signing_review_days
                THEN 1.0 - abs(lag_days)::DOUBLE / cfg.post_signing_review_days
                WHEN notice_phase <> 'award' AND lag_days BETWEEN 0 AND cfg.max_prior_days
                THEN 1.0 - lag_days::DOUBLE / cfg.max_prior_days ELSE 0.0 END AS temporal_score,
           coalesce((c.category = n.category)::INTEGER, 0) AS category_score,
           coalesce((c.method = n.method)::INTEGER, 0) AS method_score,
           CASE WHEN notice_phase IN ('solicitation', 'award') THEN 1.0
                WHEN notice_phase = 'unknown' THEN 0.25 ELSE 0.0 END AS notice_type_score,
           list_intersect(c.refs, n.refs) AS shared_references,
           c.category IS NOT NULL AND n.category IS NOT NULL AND c.category <> n.category AS category_conflict,
           c.method IS NOT NULL AND n.method IS NOT NULL AND c.method <> n.method AS method_conflict,
           notice_phase = 'general' AS unsuitable_notice_type,
           CASE WHEN notice_phase = 'award' THEN abs(lag_days) > cfg.post_signing_review_days
                ELSE lag_days < 0 END AS incompatible_date,
           incompatible_date OR unsuitable_notice_type AS disqualifier,
           round(cfg.weight_reference * reference_score + cfg.weight_exact_title * exact_title_score
                 + cfg.weight_token * token_score + cfg.weight_time * temporal_score
                 + cfg.weight_category * category_score + cfg.weight_method * method_score
                 + cfg.weight_notice_type * notice_type_score, 6) AS combined_score
    FROM blocked_candidates b JOIN link_contracts c USING (contract_id)
    JOIN link_notices n USING (notice_id), audit.link_config cfg
)
SELECT *, row_number() over (PARTITION BY contract_id ORDER BY disqualifier, combined_score DESC, notice_id) AS candidate_rank,
       count(*) over (PARTITION BY contract_id) AS generated_candidate_count,
       lead(combined_score) over (PARTITION BY contract_id, disqualifier ORDER BY combined_score DESC, notice_id) AS next_eligible_score
FROM signals;

CREATE TABLE resolution.candidates AS
SELECT r.*,
       CASE WHEN disqualifier THEN 'Rejected candidate'
            WHEN candidate_rank = 1 AND (reference_score = 1 OR exact_title_score = 1)
                 AND notice_phase IN ('award', 'solicitation') AND NOT category_conflict AND NOT method_conflict
                 AND combined_score >= cfg.high_threshold
                 AND coalesce(combined_score - next_eligible_score, 1) >= cfg.min_score_margin
                 AND generated_candidate_count <= cfg.candidates_per_contract
                 THEN 'High-confidence candidate'
            WHEN combined_score >= cfg.ambiguous_threshold THEN 'Ambiguous candidate'
            ELSE 'Rejected candidate' END AS algorithm_status,
       CASE WHEN incompatible_date THEN 'incompatible_notice_signature_chronology'
            WHEN unsuitable_notice_type THEN 'general_notice_has_no_package_identity'
            WHEN category_conflict OR method_conflict THEN 'classification_conflict'
            ELSE 'review_block_and_features' END AS decision_evidence
FROM ranked_candidates r, audit.link_config cfg
WHERE candidate_rank <= cfg.candidates_per_contract;

CREATE TABLE resolution.reviews (
    contract_id VARCHAR NOT NULL, notice_id VARCHAR NOT NULL,
    decision VARCHAR NOT NULL CHECK (decision IN ('verified', 'rejected')),
    reviewer VARCHAR NOT NULL CHECK (length(trim(reviewer)) > 0),
    evidence_reference VARCHAR NOT NULL CHECK (length(trim(evidence_reference)) > 0),
    reviewed_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (contract_id, notice_id)
);
