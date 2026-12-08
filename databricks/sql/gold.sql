

CREATE OR REPLACE VIEW {gold}.current_contracts AS
SELECT c.contract_id, c.project_id, c.country_key, c.region, c.category, c.method, c.signing_date,
       year(c.signing_date) AS signing_year, c.reported_fiscal_year, c.currency, c.snapshot_date, c.known_at,
       c.eligible_reported_amount_usd, c.allocation_status, c.source_allocations,
       q.completeness, q.consistency, q.entity_linkage_reliability, q.overall_information_reliability,
       c.source_id, c.source_row
FROM {silver}.contracts c JOIN {intelligence}.quality_information_reliability q
ON q.entity_type = 'contract' AND q.entity_id = c.contract_id
WHERE c.signing_date <= c.snapshot_date AND c.contract_versions = 1 AND c.classification_versions = 1;

CREATE OR REPLACE VIEW {gold}.contract_award_benchmarks AS
SELECT signing_year, reported_fiscal_year, region, country_key, category, method, currency,
       grouping(signing_year) AS all_years, grouping(region) AS all_regions,
       grouping(country_key) AS all_countries, grouping(category) AS all_categories,
       grouping(method) AS all_methods,
       count(*) AS signed_contract_count, count(eligible_reported_amount_usd) AS eligible_amount_count,
       min(signing_date) AS first_signature, max(signing_date) AS last_signature,
       sum(eligible_reported_amount_usd) AS eligible_reported_amount_usd,
       percentile(eligible_reported_amount_usd, 0.25) AS p25_usd,
       percentile(eligible_reported_amount_usd, 0.50) AS median_usd,
       percentile(eligible_reported_amount_usd, 0.75) AS p75_usd,
       avg(overall_information_reliability) AS mean_information_reliability
FROM {gold}.current_contracts
GROUP BY GROUPING SETS ((currency), (signing_year, reported_fiscal_year, currency),
 (signing_year, reported_fiscal_year, region, currency),
 (signing_year, reported_fiscal_year, region, country_key, currency),
 (signing_year, reported_fiscal_year, category, currency),
 (signing_year, reported_fiscal_year, method, currency),
 (signing_year, reported_fiscal_year, category, method, currency));

CREATE OR REPLACE VIEW {gold}.legacy_signing_trends AS
SELECT year(signing_date) AS signing_year, reported_fiscal_year, currency,
       count(*) AS legacy_award_rows, count(reported_amount_usd) AS numeric_reported_rows,
       min(signing_date) AS first_signature, max(signing_date) AS last_signature,
       sum(reported_amount_usd) AS publisher_reported_amount_usd,
       avg(q.overall_information_reliability) AS mean_information_reliability
FROM {silver}.legacy_contract_awards a JOIN {intelligence}.quality_information_reliability q
ON q.entity_type = 'legacy_award' AND a.legacy_award_id = q.entity_id
WHERE signing_date <= snapshot_date GROUP BY ALL;

CREATE OR REPLACE VIEW {gold}.supplier_allocation_shares AS
WITH supplier_sums AS (
    SELECT c.signing_year, c.currency, a.supplier_id, count(*) AS allocation_rows,
           count(DISTINCT a.contract_id) AS distinct_contracts, sum(a.amount_usd) AS reported_share_usd
    FROM {gold}.current_contracts c JOIN {silver}.contract_suppliers a USING (contract_id)
    WHERE c.eligible_reported_amount_usd IS NOT NULL
    GROUP BY ALL
), totals AS (
    SELECT *, sum(reported_share_usd) over (PARTITION BY signing_year, currency) AS annual_denominator_usd
    FROM supplier_sums
)
SELECT *, reported_share_usd / nullif(annual_denominator_usd, 0) AS annual_share FROM totals;

CREATE OR REPLACE VIEW {gold}.supplier_concentration AS
SELECT signing_year, currency, count(*) AS suppliers, max(annual_denominator_usd) AS annual_denominator_usd,
       max(annual_share) AS largest_share, sum(annual_share * annual_share) AS herfindahl_index
FROM {gold}.supplier_allocation_shares GROUP BY ALL;

CREATE OR REPLACE VIEW {gold}.notice_trends AS
SELECT CAST(date_trunc('month', n.source_publication_date) AS DATE) AS publication_month, n.notice_type,
       n.region, n.country_key, n.category, n.method, count(*) AS notice_count,
       count(*) FILTER (WHERE n.deadline = n.source_publication_date) AS same_day_deadline_count,
       count(*) FILTER (WHERE n.deadline < n.source_publication_date) AS inverted_deadline_count,
       avg(q.completeness) AS mean_completeness,
       avg(q.overall_information_reliability) AS mean_information_reliability
FROM {silver}.notices n JOIN {intelligence}.quality_information_reliability q
ON q.entity_type = 'notice' AND q.entity_id = n.notice_id
WHERE n.source_publication_date <= CAST(n.retrieval_at AS DATE) GROUP BY ALL;

CREATE OR REPLACE VIEW {gold}.project_procurement_profiles AS
WITH contracts AS (
 SELECT project_id, count(*) AS signed_contract_count,
        count(eligible_reported_amount_usd) AS eligible_amount_count,
        sum(eligible_reported_amount_usd) AS eligible_reported_amount_usd,
        min(signing_date) AS first_signature, max(signing_date) AS last_signature
 FROM {gold}.current_contracts GROUP BY project_id
), notices AS (
 SELECT project_id, count(*) AS notice_count FROM {silver}.notices GROUP BY project_id
), legacy AS (
 SELECT project_id, count(*) AS legacy_award_count FROM {silver}.legacy_contract_awards GROUP BY project_id
)
SELECT p.project_id, p.project_name, p.status AS current_snapshot_project_status,
       p.known_at AS project_attributes_observed_at, c.eligible_reported_amount_usd, c.first_signature, c.last_signature,
       coalesce(c.signed_contract_count, 0) AS signed_contract_count,
       coalesce(c.eligible_amount_count, 0) AS eligible_amount_count,
       coalesce(n.notice_count, 0) AS notice_count, coalesce(l.legacy_award_count, 0) AS legacy_award_count,
       q.overall_information_reliability
FROM {silver}.projects p LEFT JOIN contracts c USING (project_id) LEFT JOIN notices n USING (project_id)
LEFT JOIN legacy l USING (project_id)
JOIN {intelligence}.quality_information_reliability q ON q.entity_type = 'project' AND q.entity_id = p.project_id;

CREATE OR REPLACE VIEW {gold}.data_quality_monitoring AS
SELECT entity_type, count(*) AS entities, avg(completeness) AS mean_completeness,
       avg(consistency) AS mean_consistency, count(entity_linkage_reliability) AS linkage_scored_entities,
       avg(entity_linkage_reliability) AS mean_linkage_reliability, count(source_freshness) AS freshness_scored_entities,
       avg(source_freshness) AS mean_source_freshness,
       avg(overall_information_reliability) AS mean_information_reliability
FROM {intelligence}.quality_information_reliability GROUP BY entity_type;

CREATE OR REPLACE VIEW {gold}.entity_resolution_coverage AS
SELECT 'contract' AS entity_type, match_status, count(*) AS entity_count,
       sum(generated_candidates) AS generated_pair_count, sum(retained_candidates) AS retained_pair_count,
       sum(verified_matches) AS verified_pair_count FROM {intelligence}.resolution_contract_coverage GROUP BY match_status
UNION ALL
SELECT 'notice', match_status, count(*), NULL, sum(retained_candidates), sum(verified_matches)
FROM {intelligence}.resolution_notice_coverage GROUP BY match_status;

CREATE OR REPLACE VIEW {gold}.verified_notice_to_signature AS
SELECT l.contract_id, l.notice_id, l.lag_days, l.reviewed_at, l.evidence_reference
FROM {intelligence}.resolution_entity_links l JOIN {intelligence}.resolution_contract_coverage c USING (contract_id)
WHERE l.match_status = 'Verified match' AND c.verified_matches = 1
  AND l.notice_phase = 'solicitation' AND l.lag_days >= 0;

CREATE OR REPLACE VIEW {gold}.financial_holdout AS
SELECT c.contract_id,c.project_id,c.signing_date,c.currency,c.source_allocations,c.allocation_status,
       c.published_allocation_sum_usd,c.source_id,c.source_row
FROM {silver}.contracts c JOIN {gold}.current_contracts g USING (contract_id)
WHERE g.eligible_reported_amount_usd IS NULL;

CREATE OR REPLACE VIEW {gold}.allocation_sensitivity AS
SELECT g.currency,count(*) AS signed_contracts,
       count(g.eligible_reported_amount_usd) AS eligible_contracts,
       count_if(g.eligible_reported_amount_usd IS NULL) AS held_contracts,
       sum(g.eligible_reported_amount_usd) AS eligible_published_amount,
       sum(c.published_allocation_sum_usd) AS including_held_published_amount
FROM {gold}.current_contracts g JOIN {silver}.contracts c USING (contract_id)
GROUP BY g.currency;

CREATE OR REPLACE VIEW {gold}.institutional_evidence_coverage AS
SELECT c.kind,count(DISTINCT c.version_id) AS document_versions,
       count(DISTINCT u.id) AS evidence_units,count(DISTINCT o.id) AS candidate_observations
FROM {intelligence}.doc_catalog c LEFT JOIN {intelligence}.doc_units u USING(version_id)
LEFT JOIN {intelligence}.doc_observations o ON u.id=o.unit_id
GROUP BY c.kind;
