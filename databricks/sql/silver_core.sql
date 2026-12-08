-- Native controls reconcile raw snapshot values to the canonical normalized import.
CREATE OR REPLACE VIEW {silver}.native_notice_keys AS
WITH raw AS (
 SELECT CONCAT('DS00979:', NULLIF(TRIM(`ID`), '')) AS notice_id,
        CASE WHEN UPPER(TRIM(`Project ID`)) RLIKE '^P[0-9]{{6}}$'
             THEN UPPER(TRIM(`Project ID`)) END AS project_id,
        TRIM(`Publication Date`) AS publication_raw, TRIM(`Deadline Date`) AS deadline_raw,
        source_id,source_row
 FROM {bronze}.notices
)
SELECT notice_id,project_id,source_id,source_row,
       COALESCE(CAST(try_to_timestamp(publication_raw,'M/d/yyyy') AS DATE),
                try_cast(publication_raw AS DATE),
                CAST(try_cast(publication_raw AS TIMESTAMP) AS DATE)) AS source_publication_date,
       COALESCE(CAST(try_to_timestamp(deadline_raw,'M/d/yyyy') AS DATE),
                try_cast(deadline_raw AS DATE),
                CAST(try_cast(deadline_raw AS TIMESTAMP) AS DATE)) AS deadline
FROM raw;

CREATE OR REPLACE VIEW {silver}.native_project_keys AS
SELECT CASE WHEN UPPER(TRIM(`Project ID`)) RLIKE '^P[0-9]{{6}}$'
       THEN UPPER(TRIM(`Project ID`)) END AS project_id,source_id,source_row
FROM {bronze}.projects;

CREATE OR REPLACE VIEW {silver}.native_award_allocations AS
WITH raw AS (
 SELECT CONCAT('DS00005:', NULLIF(TRIM(`WB Contract Number`),'')) AS contract_id,
        CONCAT('DS00005:', NULLIF(TRIM(`Supplier ID`),'')) AS supplier_id,
        CASE WHEN TRIM(`Supplier Contract Amount (USD)`) RLIKE '^[+-]?[0-9]+([.][0-9]{{1,6}})?$'
             THEN try_cast(TRIM(`Supplier Contract Amount (USD)`) AS DECIMAL(30,6)) END AS amount_usd,
        source_id,source_row
 FROM {bronze}.awards
), counted AS (
 SELECT *,count(*) OVER(PARTITION BY contract_id,supplier_id) AS key_count FROM raw
)
SELECT contract_id,supplier_id,amount_usd,source_id,source_row FROM counted
WHERE key_count=1 AND contract_id IS NOT NULL AND supplier_id IS NOT NULL;

CREATE OR REPLACE VIEW {silver}.native_allocation_disposition AS
WITH allocations AS (
 SELECT contract_id,count(*) AS allocation_rows,count(amount_usd) AS numeric_allocations,
        sum(amount_usd) AS published_allocation_sum_usd,
        max(amount_usd)-min(amount_usd) AS share_spread_usd,
        count_if(amount_usd<0) AS negative_allocations
 FROM {silver}.native_award_allocations GROUP BY contract_id
), disposition AS (
 SELECT c.contract_id,a.published_allocation_sum_usd,
        CASE WHEN c.contract_versions>1 OR c.classification_versions>1 THEN 'conflicting_contract_fields'
             WHEN coalesce(a.allocation_rows,0)<>c.source_allocations THEN 'quarantined_allocation'
             WHEN a.numeric_allocations<>a.allocation_rows THEN 'missing_or_invalid_allocation'
             WHEN a.negative_allocations>0 THEN 'negative_allocation'
             WHEN a.share_spread_usd > {allocation_tolerance} THEN 'unequal_reported_shares'
             ELSE 'publisher_policy_consistent' END AS allocation_status
 FROM {silver}.contracts c LEFT JOIN allocations a USING(contract_id)
)
SELECT *,CASE WHEN allocation_status='publisher_policy_consistent' THEN published_allocation_sum_usd END
         AS eligible_reported_amount_usd FROM disposition;
