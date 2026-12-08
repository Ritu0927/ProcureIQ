CREATE TABLE resolution.entity_links AS
WITH assessed AS (
    SELECT c.contract_id, c.notice_id, c.matching_method,
           c.reference_score, c.exact_title_score, c.token_score, c.temporal_score,
           c.category_score, c.method_score, c.notice_type_score, c.combined_score,
           c.shared_references, c.lag_days, c.notice_phase, c.category_conflict, c.method_conflict,
           c.decision_evidence, c.candidate_rank, c.generated_candidate_count,
           CASE r.decision WHEN 'verified' THEN 'Verified match'
                           WHEN 'rejected' THEN 'Rejected candidate'
                           ELSE c.algorithm_status END AS match_status,
           coalesce(r.decision, 'unreviewed') AS verification_status,
           r.reviewer, r.evidence_reference, r.reviewed_at
    FROM resolution.candidates c LEFT JOIN resolution.reviews r USING (contract_id, notice_id)
), unpaired AS (
    SELECT c.contract_id, NULL::VARCHAR AS notice_id, 'no_candidate' AS matching_method,
           NULL AS reference_score, NULL AS exact_title_score, NULL AS token_score, NULL AS temporal_score,
           NULL AS category_score, NULL AS method_score, NULL AS notice_type_score, NULL AS combined_score,
           NULL AS shared_references, NULL AS lag_days, NULL AS notice_phase, NULL AS category_conflict, NULL AS method_conflict,
           CASE WHEN eligible.contract_id IS NULL THEN 'missing_or_conflicting_blocking_fields'
                ELSE 'no_candidate_in_configured_blocks' END AS decision_evidence,
           NULL AS candidate_rank, 0 AS generated_candidate_count,
           CASE WHEN eligible.contract_id IS NULL THEN 'Insufficient information'
                ELSE 'Unmatched' END AS match_status,
           'unreviewed' AS verification_status, NULL AS reviewer, NULL AS evidence_reference, NULL AS reviewed_at
    FROM silver.contracts c LEFT JOIN link_contracts eligible USING (contract_id)
    ANTI JOIN resolution.candidates candidates ON c.contract_id = candidates.contract_id
)
SELECT a.*, cfg.algorithm_version, current_timestamp AS processed_at,
       c.source_id AS contract_source_id, c.source_row AS contract_source_row,
       n.source_id AS notice_source_id, n.source_row AS notice_source_row
FROM (SELECT * FROM assessed UNION ALL SELECT * FROM unpaired) a
JOIN silver.contracts c USING (contract_id)
LEFT JOIN silver.notices n USING (notice_id), audit.link_config cfg;

CREATE TABLE resolution.contract_coverage AS
SELECT contract_id, count(notice_id) AS retained_candidates, max(generated_candidate_count) AS generated_candidates,
       count(*) FILTER (WHERE match_status = 'Verified match') AS verified_matches,
       CASE WHEN bool_or(match_status = 'Verified match') THEN 'Verified match'
            WHEN bool_or(match_status = 'High-confidence candidate') THEN 'High-confidence candidate'
            WHEN bool_or(match_status = 'Ambiguous candidate') THEN 'Ambiguous candidate'
            WHEN bool_or(match_status = 'Rejected candidate') THEN 'Rejected candidate'
            ELSE min(match_status) END AS match_status
FROM resolution.entity_links GROUP BY contract_id;

CREATE TABLE resolution.notice_coverage AS
SELECT n.notice_id, count(l.contract_id) AS retained_candidates,
       count(*) FILTER (WHERE l.match_status = 'Verified match') AS verified_matches,
       count(DISTINCT l.contract_id) AS candidate_contracts,
       CASE WHEN count(*) FILTER (WHERE l.match_status = 'Verified match') > 0 THEN 'Verified match'
            WHEN bool_or(l.match_status = 'High-confidence candidate') THEN 'High-confidence candidate'
            WHEN bool_or(l.match_status = 'Ambiguous candidate') THEN 'Ambiguous candidate'
            WHEN count(l.contract_id) > 0 THEN 'Rejected candidate'
            WHEN n.title IS NULL OR n.project_id IS NULL OR n.source_publication_date IS NULL THEN 'Insufficient information'
            ELSE 'Unmatched' END AS match_status
FROM silver.notices n LEFT JOIN resolution.entity_links l USING (notice_id)
GROUP BY n.notice_id, n.title, n.project_id, n.source_publication_date;

CREATE VIEW resolution.manual_review AS
WITH sampled AS (
    SELECT l.*, row_number() over (
        PARTITION BY v.match_status ORDER BY sha256(l.contract_id), l.candidate_rank NULLS LAST, l.notice_id
    ) AS sample_rank,
    v.match_status AS review_stratum
    FROM resolution.entity_links l JOIN resolution.contract_coverage v USING (contract_id)
    WHERE l.candidate_rank = 1 OR l.candidate_rank IS NULL
), cases AS (
    SELECT contract_id, review_stratum FROM sampled
    WHERE sample_rank <= (SELECT review_per_stratum FROM audit.link_config)
)
SELECT cases.review_stratum, l.contract_id, l.notice_id, l.candidate_rank, l.match_status,
       l.verification_status, l.algorithm_version, l.matching_method, l.combined_score,
       l.reference_score, l.exact_title_score, l.token_score, l.temporal_score, l.category_score,
       l.method_score, l.notice_type_score, l.category_conflict, l.method_conflict,
       l.generated_candidate_count, l.notice_phase, l.lag_days AS publication_to_signature_days,
       l.decision_evidence, array_to_string(l.shared_references, '|') AS shared_references,
       c.project_id, c.contract_number_raw, c.reference_raw, c.description_raw AS contract_description,
       c.category_raw AS contract_category, c.method_raw AS contract_method, c.signing_date,
       c.source_allocations, n.description_raw AS notice_description, n.notice_type_raw AS notice_type,
       n.category_raw AS notice_category, n.method_raw AS notice_method, n.source_publication_date,
       n.deadline, n.notice_url, c.source_row AS contract_source_row, n.source_row AS notice_source_row,
       l.contract_source_id, l.notice_source_id, c_source.source_url AS contract_source_url,
       n_source.source_url AS notice_export_url, c_source.sha256 AS contract_source_sha256,
       n_source.sha256 AS notice_source_sha256,
       NULL::VARCHAR AS reviewer_decision, NULL::VARCHAR AS reviewer_evidence, NULL::VARCHAR AS reviewer_notes
FROM cases JOIN resolution.entity_links l USING (contract_id)
JOIN silver.contracts c USING (contract_id)
LEFT JOIN silver.notices n USING (notice_id)
JOIN bronze.sources c_source ON c_source.source_id = l.contract_source_id
LEFT JOIN bronze.sources n_source ON n_source.source_id = l.notice_source_id;
