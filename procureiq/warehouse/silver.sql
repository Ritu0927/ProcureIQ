CREATE SCHEMA silver;
CREATE MACRO silver.clean(x) AS nullif(trim(x), '');
CREATE MACRO silver.label(x) AS nullif(lower(regexp_replace(trim(nfc_normalize(x)), '\s+', ' ', 'g')), '');
CREATE MACRO silver.title(x) AS nullif(trim(regexp_replace(lower(nfc_normalize(x)), '[^\p{L}\p{N}]+', ' ', 'g')), '');
CREATE MACRO silver.project_key(x) AS
    CASE WHEN regexp_full_match(upper(trim(x)), 'P[0-9]{6}') THEN upper(trim(x)) END;
CREATE MACRO silver.wb_date(x) AS
    CASE WHEN regexp_full_match(trim(x), '[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}')
         THEN try_strptime(trim(x), '%m/%d/%Y')::DATE
         WHEN regexp_full_match(trim(x), '[0-9]{4}-[0-9]{2}-[0-9]{2}')
         THEN try_cast(trim(x) AS DATE)
         WHEN regexp_full_match(trim(x), '[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z')
         THEN try_cast(trim(x) AS TIMESTAMPTZ)::DATE END;
CREATE MACRO silver.value_state(raw, parsed, is_zero) AS
    CASE WHEN silver.clean(raw) IS NULL THEN 'missing'
         WHEN lower(trim(raw)) IN ('not applicable', 'n/a - not applicable') THEN 'not_applicable'
         WHEN lower(trim(raw)) IN ('unavailable', 'not available', 'not disclosed') THEN 'unavailable'
         WHEN parsed IS NULL THEN 'invalid'
         WHEN is_zero THEN 'zero'
         ELSE 'present' END;
CREATE MACRO silver.usd(x) AS
    CASE WHEN regexp_full_match(trim(x), '[+-]?[0-9]+(\.[0-9]{1,6})?')
           THEN try_cast(trim(x) AS DECIMAL(30,6)) END;
CREATE MACRO silver.country_key(code, label) AS
    coalesce('wbg-code:' || nullif(upper(trim(code)), ''),
             'reported-label:' || silver.label(label));

CREATE TABLE silver.source_provenance AS
SELECT s.*, t.table_name, t.sheet, t.publisher_banner, t.schema_version,
       t.bronze_ingestion_run_id, t.row_count
FROM bronze.sources s JOIN bronze.table_manifest t USING (source_id);

CREATE TABLE silver.projects AS
SELECT silver.project_key("Project ID") AS project_id, "Project ID" AS project_id_raw,
       "Project Name" AS project_name, "Project Status" AS status,
       "Country" AS country_raw, silver.country_key(NULL, "Country") AS country_key,
       "Region" AS region_raw, silver.label("Region") AS region,
       "Board Approval Date" AS board_date_raw, silver.wb_date("Board Approval Date") AS event_date,
       "Public Disclosure Date" AS publication_date_raw,
       silver.wb_date("Public Disclosure Date") AS source_publication_date,
       "Loan Effective Date" AS effective_date_raw,
       silver.wb_date("Loan Effective Date") AS effective_date,
       "Project Closing Date" AS closing_date_raw,
       silver.wb_date("Project Closing Date") AS reported_closing_date,
       "Last Update Date" AS update_date_raw,
       silver.wb_date("Last Update Date") AS record_update_date,
       silver.wb_date(regexp_extract(t.publisher_banner, '[0-9]+/[0-9]+/[0-9]+')) AS snapshot_date,
       silver.value_state("Board Approval Date", silver.wb_date("Board Approval Date"), false) AS board_date_state,
       silver.value_state("Last Update Date", silver.wb_date("Last Update Date"), false) AS record_update_state,
       s.retrieval_at, s.retrieval_at AS known_at,
       b.source_id, b.source_row
FROM bronze.projects b JOIN bronze.sources s USING (source_id)
JOIN bronze.table_manifest t ON t.table_name = 'projects';

CREATE TABLE silver.notices AS
SELECT 'DS00979:' || silver.clean("ID") AS notice_id, "ID" AS notice_id_raw,
       "URL" AS notice_url, "Notice Type" AS notice_type_raw,
       silver.label("Notice Type") AS notice_type,
       "Project ID" AS project_id_raw, silver.project_key("Project ID") AS project_id,
       "Bid Description" AS description_raw, silver.title("Bid Description") AS title,
       "Procurement Category" AS category_raw, silver.label("Procurement Category") AS category,
       "Procurement Method" AS method_raw, silver.label("Procurement Method") AS method,
       "Country Code" AS country_code_raw, "Country Name" AS country_raw,
       silver.country_key("Country Code", "Country Name") AS country_key,
       "Region" AS region_raw, silver.label("Region") AS region,
       "Publication Date" AS publication_date_raw,
       silver.wb_date("Publication Date") AS source_publication_date,
       "Deadline Date" AS deadline_raw, silver.wb_date("Deadline Date") AS deadline,
       silver.wb_date("Publication Date") AS event_date,
       try_cast("Publication - Fiscal year" AS INTEGER) AS publication_fiscal_year,
       s.retrieval_at, s.retrieval_at AS known_at, b.source_id, b.source_row
FROM bronze.notices b JOIN bronze.sources s USING (source_id);

CREATE TEMP TABLE current_award_rows AS
SELECT 'DS00005:' || silver.clean("WB Contract Number") AS contract_id,
       "WB Contract Number" AS contract_number_raw,
       'DS00005:' || silver.clean("Supplier ID") AS supplier_id, "Supplier ID" AS supplier_id_raw,
       "Supplier" AS supplier_name_raw, silver.label("Supplier") AS supplier_name,
       "Supplier Country / Economy Code" AS supplier_country_code_raw,
       "Supplier Country / Economy" AS supplier_country_raw,
       silver.country_key("Supplier Country / Economy Code", "Supplier Country / Economy") AS supplier_country_key,
       "Project ID" AS project_id_raw, silver.project_key("Project ID") AS project_id,
       "Borrower Contract Reference Number" AS reference_raw,
       silver.label("Borrower Contract Reference Number") AS reference,
       "Contract Description" AS description_raw, silver.title("Contract Description") AS title,
       "Procurement Category" AS category_raw, silver.label("Procurement Category") AS category,
       "Procurement Method" AS method_raw, silver.label("Procurement Method") AS method,
       "Borrower Country / Economy Code" AS country_code_raw, "Borrower Country / Economy" AS country_raw,
       silver.country_key("Borrower Country / Economy Code", "Borrower Country / Economy") AS country_key,
       "Region" AS region_raw, silver.label("Region") AS region,
       "Contract Signing Date" AS signing_date_raw,
       silver.wb_date("Contract Signing Date") AS signing_date,
       "As of Date" AS snapshot_date_raw, silver.wb_date("As of Date") AS snapshot_date,
       try_cast("Fiscal Year" AS INTEGER) AS reported_fiscal_year,
       "Supplier Contract Amount (USD)" AS amount_raw,
       silver.usd("Supplier Contract Amount (USD)") AS amount_usd,
       silver.value_state(amount_raw, amount_usd, amount_usd = 0) AS amount_state,
       'USD' AS currency, s.retrieval_at, s.retrieval_at AS known_at, b.source_id, b.source_row
FROM bronze.awards b JOIN bronze.sources s USING (source_id);

CREATE TABLE silver.quarantine AS
WITH numbered AS (
    SELECT *, count(*) over (PARTITION BY contract_id, supplier_id) AS key_count
    FROM current_award_rows
)
SELECT 'awards' AS table_name, source_id, source_row, contract_id AS entity_id,
       CASE WHEN contract_id IS NULL OR supplier_id IS NULL THEN 'missing_award_key'
            ELSE 'duplicate_contract_supplier_key' END AS reason
FROM numbered WHERE key_count > 1 OR contract_id IS NULL OR supplier_id IS NULL;

CREATE TABLE silver.contract_suppliers AS
SELECT contract_id, supplier_id, supplier_id_raw, supplier_name_raw, supplier_name,
       supplier_country_raw, supplier_country_code_raw, supplier_country_key,
       amount_raw, amount_usd, amount_state, currency, signing_date AS event_date,
       snapshot_date, retrieval_at, known_at, a.source_id, a.source_row
FROM current_award_rows a ANTI JOIN silver.quarantine q USING (source_id, source_row);

CREATE TABLE silver.contracts AS
WITH grouped AS (
    SELECT contract_id, min(source_row) AS representative_row, count(*) AS source_allocations,
           count(DISTINCT row(project_id, signing_date, description_raw, reference,
                             country_key, region, snapshot_date)) AS contract_versions,
           count(DISTINCT row(category, method)) AS classification_versions,
           count(DISTINCT project_id) AS project_count
    FROM current_award_rows WHERE contract_id IS NOT NULL GROUP BY contract_id
), allocation AS (
    SELECT contract_id, count(*) AS allocation_rows, count(amount_usd) AS numeric_allocations,
           sum(amount_usd) AS published_allocation_sum_usd,
           max(amount_usd) - min(amount_usd) AS share_spread_usd,
           count(*) FILTER (WHERE amount_usd < 0) AS negative_allocations
    FROM silver.contract_suppliers GROUP BY contract_id
)
SELECT a.contract_id, a.contract_number_raw, a.project_id, a.project_id_raw, a.reference_raw,
       a.reference, a.description_raw, a.title, a.category_raw, a.category, a.method_raw, a.method,
       a.country_raw, a.country_code_raw, a.country_key, a.region_raw, a.region, a.signing_date_raw,
       a.signing_date, a.signing_date AS event_date, a.snapshot_date_raw, a.snapshot_date,
       a.reported_fiscal_year, a.currency, g.source_allocations, g.contract_versions,
       g.classification_versions, g.project_count,
       coalesce(b.allocation_rows, 0) AS allocation_rows, coalesce(b.numeric_allocations, 0) AS numeric_allocations,
       b.published_allocation_sum_usd, b.share_spread_usd, coalesce(b.negative_allocations, 0) AS negative_allocations,
       CASE WHEN g.contract_versions > 1 OR g.classification_versions > 1 THEN 'conflicting_contract_fields'
            WHEN coalesce(b.allocation_rows, 0) <> g.source_allocations THEN 'quarantined_allocation'
            WHEN b.numeric_allocations <> b.allocation_rows THEN 'missing_or_invalid_allocation'
            WHEN b.negative_allocations > 0 THEN 'negative_allocation'
            WHEN b.share_spread_usd > cfg.allocation_tolerance_usd THEN 'unequal_reported_shares'
            ELSE 'publisher_policy_consistent' END AS allocation_status,
       CASE WHEN allocation_status = 'publisher_policy_consistent'
            THEN b.published_allocation_sum_usd END AS eligible_reported_amount_usd,
       a.retrieval_at, a.known_at, a.source_id, a.source_row
FROM grouped g JOIN current_award_rows a ON a.source_row = g.representative_row
LEFT JOIN allocation b ON b.contract_id = g.contract_id
CROSS JOIN audit.quality_config cfg;

CREATE TABLE silver.suppliers AS
SELECT supplier_id, min(supplier_name) AS normalized_name_example,
       count(DISTINCT supplier_name) AS observed_name_count,
       count(DISTINCT supplier_country_key) AS observed_country_count,
       count(*) AS allocation_rows, min(known_at) AS known_at
FROM silver.contract_suppliers GROUP BY supplier_id;

CREATE TABLE silver.legacy_contract_awards AS
SELECT 'DS01004:' || silver.clean("Contract Number") AS legacy_award_id,
       "Contract Number" AS contract_number_raw,
       "Project ID" AS project_id_raw, silver.project_key("Project ID") AS project_id,
       "Borrower Contract Reference Number" AS reference_raw,
       "Contract Description" AS description_raw, "Supplier" AS supplier_name_raw,
       silver.label("Supplier") AS supplier_name,
       "Supplier Country / Economy" AS supplier_country_raw,
       "Procurement Category" AS category_raw, silver.label("Procurement Category") AS category,
       "Procurement Method" AS method_raw, silver.label("Procurement Method") AS method,
       "Borrower Country / Economy" AS country_raw,
       silver.country_key(NULL, "Borrower Country / Economy") AS country_key,
       "Region" AS region_raw, silver.label("Region") AS region,
       "Contract Signing Date" AS signing_date_raw, silver.wb_date("Contract Signing Date") AS signing_date,
       silver.wb_date("Contract Signing Date") AS event_date,
       "As of Date" AS snapshot_date_raw, silver.wb_date("As of Date") AS snapshot_date,
       try_cast("Fiscal Year" AS INTEGER) AS reported_fiscal_year,
       "Supplier Contract Amount (US$)" AS amount_raw,
       silver.usd("Supplier Contract Amount (US$)") AS reported_amount_usd,
       silver.value_state(amount_raw, reported_amount_usd, reported_amount_usd = 0) AS amount_state,
       'USD' AS currency, s.retrieval_at, s.retrieval_at AS known_at, b.source_id, b.source_row
FROM bronze.major_awards b JOIN bronze.sources s USING (source_id);

CREATE TABLE silver.countries AS
WITH observations AS (
    SELECT country_key, country_code_raw AS code, country_raw AS label FROM silver.contracts
    UNION ALL SELECT supplier_country_key, supplier_country_code_raw, supplier_country_raw FROM silver.contract_suppliers
    UNION ALL SELECT country_key, country_code_raw, country_raw FROM silver.notices
    UNION ALL SELECT country_key, NULL, country_raw FROM silver.projects
    UNION ALL SELECT country_key, NULL, country_raw FROM silver.legacy_contract_awards
)
SELECT country_key, min(nullif(upper(trim(code)), '')) AS wbg_code,
       list(DISTINCT label ORDER BY label) FILTER (WHERE silver.clean(label) IS NOT NULL) AS reported_names,
       count(*) AS observation_count
FROM observations WHERE country_key IS NOT NULL GROUP BY country_key;

CREATE TABLE silver.procurement_categories AS
SELECT category, list(DISTINCT category_raw ORDER BY category_raw) AS reported_labels
FROM (SELECT category, category_raw FROM silver.contracts
      UNION ALL SELECT category, category_raw FROM silver.notices
      UNION ALL SELECT category, category_raw FROM silver.legacy_contract_awards)
WHERE category IS NOT NULL GROUP BY category;

CREATE TABLE silver.procurement_methods AS
SELECT method, list(DISTINCT method_raw ORDER BY method_raw) AS reported_labels
FROM (SELECT method, method_raw FROM silver.contracts
      UNION ALL SELECT method, method_raw FROM silver.notices
      UNION ALL SELECT method, method_raw FROM silver.legacy_contract_awards)
WHERE method IS NOT NULL GROUP BY method;

CREATE VIEW silver.project_sectors AS
SELECT silver.project_key("Project ID") AS project_id, "Major Sector" AS major_sector_raw,
       "Sector" AS sector_raw, silver.label("Sector") AS sector, "Sector Percent" AS percent_raw,
       try_cast("Sector Percent" AS DECIMAL(12,4)) AS sector_percent, source_id, source_row
FROM bronze.sectors;

CREATE VIEW silver.project_themes AS
SELECT silver.project_key("Project ID") AS project_id, * FROM bronze.themes;

CREATE VIEW silver.project_locations AS
SELECT silver.project_key("Project ID") AS project_id,
       nullif(upper(trim("WBG Country Key")), '') AS wbg_country_key, * FROM bronze.geo_locations;

CREATE VIEW silver.project_financers AS
SELECT silver.project_key("Project") AS project_id, nullif(upper(trim("Currency")), '') AS currency_code,
       silver.usd("Amount (USD)") AS reported_usd, * FROM bronze.financers;

CREATE TABLE silver.temporal_metadata AS
SELECT 'project' AS entity_type, project_id AS entity_id, event_date, 'reported_board_date' AS event_type,
       source_publication_date, retrieval_at AS source_retrieval_at, record_update_date,
       effective_date, snapshot_date, known_at, source_id, source_row FROM silver.projects
UNION ALL
SELECT 'notice', notice_id, event_date, 'notice_publication', source_publication_date, retrieval_at,
       NULL, NULL, NULL, known_at, source_id, source_row FROM silver.notices
UNION ALL
SELECT 'contract', contract_id, event_date, 'contract_signature', NULL, retrieval_at,
       NULL, NULL, snapshot_date, known_at, source_id, source_row FROM silver.contracts
UNION ALL
SELECT 'legacy_award', legacy_award_id, event_date, 'contract_signature', NULL, retrieval_at,
       NULL, NULL, snapshot_date, known_at, source_id, source_row FROM silver.legacy_contract_awards;

-- Serving policies prevent historical use of a future observation and exclude mutable project attributes.
CREATE MACRO silver.known_procurement(cutoff) AS TABLE
SELECT * FROM silver.temporal_metadata
WHERE entity_type IN ('notice', 'contract', 'legacy_award') AND known_at <= cutoff::TIMESTAMPTZ
  AND event_date <= timezone('UTC', cutoff::TIMESTAMPTZ)::DATE;

CREATE MACRO silver.known_project_identity(cutoff) AS TABLE
SELECT project_id, source_id, known_at FROM silver.projects
WHERE known_at <= cutoff::TIMESTAMPTZ
  AND event_date <= timezone('UTC', cutoff::TIMESTAMPTZ)::DATE
  AND source_publication_date <= timezone('UTC', cutoff::TIMESTAMPTZ)::DATE
  AND silver.label(status) IN ('active', 'closed')
  AND (record_update_date IS NULL OR record_update_date <= timezone('UTC', cutoff::TIMESTAMPTZ)::DATE);
