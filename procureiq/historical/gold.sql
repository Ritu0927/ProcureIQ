CREATE VIEW {gold}.historical_step_awards AS
SELECT * FROM {silver}.historical_contracts
WHERE signing_date <= snapshot_date AND contract_versions = 1 AND classification_versions = 1;

CREATE VIEW {gold}.current_step_awards AS
SELECT * FROM {silver}.current_contracts;

CREATE VIEW {gold}.combined_step_awards AS
SELECT 'DS04691' AS award_series, contract_id, contract_number_raw, project_id, description_raw,
       signing_date, reported_fiscal_year, category, method, country_key, region, currency,
       eligible_reported_amount_usd, allocation_status, source_allocations, snapshot_date, known_at,
       source_id, source_row
FROM {gold}.historical_step_awards
UNION ALL
SELECT 'DS00005', contract_id, contract_number_raw, project_id, description_raw,
       signing_date, reported_fiscal_year, category, method, country_key, region, currency,
       eligible_reported_amount_usd, allocation_status, source_allocations, snapshot_date, known_at,
       source_id, source_row
FROM {gold}.current_step_awards;

CREATE VIEW {gold}.legacy_prior_review_awards AS
SELECT * FROM {silver}.legacy_awards;

CREATE VIEW {gold}.contract_search AS
SELECT award_series, contract_id AS source_award_id, 'signed_contract' AS record_grain,
       contract_number_raw, project_id, description_raw, signing_date, reported_fiscal_year,
       category, method, country_key, region, source_id, source_row
FROM {gold}.combined_step_awards
UNION ALL
SELECT 'DS01004', legacy_award_id, 'legacy_source_row', contract_number_raw, project_id,
       description_raw, signing_date, reported_fiscal_year, category, method, country_key,
       region, source_id, source_row
FROM {gold}.legacy_prior_review_awards;

CREATE VIEW {gold}.step_trends AS
SELECT award_series, reported_fiscal_year, category, method, currency,
       COUNT(*) AS signed_contracts, SUM(source_allocations) AS source_allocation_rows,
       COUNT(eligible_reported_amount_usd) AS eligible_contracts,
       SUM(eligible_reported_amount_usd) AS eligible_reported_amount_usd
FROM {gold}.combined_step_awards GROUP BY award_series, reported_fiscal_year, category, method, currency;

CREATE VIEW {gold}.step_project_profiles AS
SELECT award_series, project_id, currency, COUNT(*) AS signed_contracts,
       SUM(source_allocations) AS source_allocation_rows,
       SUM(eligible_reported_amount_usd) AS eligible_reported_amount_usd,
       MIN(signing_date) AS first_signature, MAX(signing_date) AS last_signature
FROM {gold}.combined_step_awards GROUP BY award_series, project_id, currency;

CREATE VIEW {gold}.step_benchmarks AS
SELECT award_series, reported_fiscal_year, category, currency, COUNT(*) AS signed_contracts,
       COUNT(eligible_reported_amount_usd) AS eligible_contracts,
       MIN(eligible_reported_amount_usd) AS min_eligible_usd,
       AVG(eligible_reported_amount_usd) AS mean_eligible_usd,
       MAX(eligible_reported_amount_usd) AS max_eligible_usd
FROM {gold}.combined_step_awards GROUP BY award_series, reported_fiscal_year, category, currency;
