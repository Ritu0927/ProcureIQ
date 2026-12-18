ALTER TABLE silver.contracts RENAME TO historical_contracts;
ALTER TABLE silver.contract_suppliers RENAME TO historical_allocations;
ALTER TABLE silver.suppliers RENAME TO historical_suppliers;
ALTER TABLE silver.quarantine RENAME TO historical_quarantine;

CREATE TABLE silver.historical_award_context AS
SELECT r.contract_id, r.supplier_id, r.source_id, r.source_row,
       b."Review type" AS review_type_raw,
       CASE lower(trim(b."Review type")) WHEN 'post' THEN 'Post' WHEN 'prior' THEN 'Prior'
            ELSE 'Unknown' END AS review_type,
       b."Project Global Practice" AS global_practice_raw,
       b."Contract signed - Calendar year" AS calendar_year_raw,
       try_cast(b."Contract signed - Calendar year" AS INTEGER) AS signing_calendar_year
FROM current_award_rows r JOIN bronze.awards b USING (source_id, source_row);

CREATE TABLE silver.current_contracts AS
SELECT g.*, c.contract_number_raw, c.description_raw, c.country_raw
FROM frozen.gold.current_contracts g JOIN frozen.silver.contracts c USING (contract_id);

CREATE TABLE silver.legacy_awards AS
SELECT * FROM frozen.silver.legacy_contract_awards;

CREATE TABLE silver.projects AS
SELECT project_id, project_name, known_at, source_id, source_row
FROM frozen.silver.projects WHERE project_id IS NOT NULL;

CREATE TABLE silver.project_sectors AS
SELECT * FROM frozen.silver.project_sectors;

CREATE TABLE bronze.reference_sources AS
SELECT * FROM frozen.bronze.sources;

CREATE TABLE silver.step_supplier_id_review AS
WITH observations AS (
    SELECT 'DS04691' AS award_series, trim(supplier_id_raw) AS raw_supplier_id, supplier_name, supplier_country_key
    FROM silver.historical_allocations
    UNION ALL
    SELECT 'DS00005', trim(supplier_id_raw), supplier_name, supplier_country_key
    FROM frozen.silver.contract_suppliers
), comparisons AS (
    SELECT raw_supplier_id,
           list(DISTINCT supplier_name) FILTER (WHERE award_series = 'DS04691' AND supplier_name IS NOT NULL) historical_names,
           list(DISTINCT supplier_name) FILTER (WHERE award_series = 'DS00005' AND supplier_name IS NOT NULL) current_names,
           list(DISTINCT supplier_country_key) FILTER (WHERE award_series = 'DS04691' AND supplier_country_key IS NOT NULL) historical_countries,
           list(DISTINCT supplier_country_key) FILTER (WHERE award_series = 'DS00005' AND supplier_country_key IS NOT NULL) current_countries
    FROM observations WHERE lower(raw_supplier_id) NOT IN ('', '0', 'null')
    GROUP BY raw_supplier_id HAVING COUNT(DISTINCT award_series) = 2
)
SELECT *, coalesce(list_has_any(historical_names, current_names), false) AS shared_normalized_name,
       coalesce(list_has_any(historical_countries, current_countries), false) AS shared_source_country_key,
       'unverified' AS review_status
FROM comparisons;

CREATE TABLE silver.current_supplier_keys AS
SELECT DISTINCT a.supplier_id
FROM frozen.silver.contract_suppliers a JOIN frozen.gold.current_contracts c USING (contract_id)
WHERE a.supplier_id IS NOT NULL AND nullif(trim(a.supplier_id_raw), '') IS NOT NULL
  AND trim(a.supplier_id_raw) <> '0';
