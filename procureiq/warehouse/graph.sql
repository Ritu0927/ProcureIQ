CREATE SCHEMA graph;
CREATE TABLE graph.node_types (node_type VARCHAR PRIMARY KEY);
INSERT INTO graph.node_types VALUES ('project'), ('contract'), ('supplier'), ('notice'), ('country'),
 ('sector'), ('procurement_method'), ('document'), ('milestone'), ('risk_observation'),
 ('lesson'), ('policy_version');
CREATE TABLE graph.nodes AS
SELECT 'project' AS node_type, project_id AS entity_id, project_name AS display_label FROM silver.projects
UNION ALL SELECT 'contract', contract_id, contract_number_raw FROM silver.contracts
UNION ALL SELECT 'supplier', supplier_id, normalized_name_example FROM silver.suppliers
UNION ALL SELECT 'notice', notice_id, notice_type_raw FROM silver.notices
UNION ALL SELECT 'country', country_key, coalesce(reported_names[1], wbg_code) FROM silver.countries
UNION ALL SELECT 'sector', sector, min(sector_raw) FROM silver.project_sectors WHERE sector IS NOT NULL GROUP BY sector
UNION ALL SELECT 'procurement_method', method, reported_labels[1] FROM silver.procurement_methods;

CREATE TABLE graph.edges AS
WITH evidence AS (
 SELECT 'contract' AS from_type, c.contract_id AS from_id, 'PART_OF_PROJECT' AS predicate,
        'project' AS to_type, c.project_id AS to_id, c.event_date, c.known_at, c.source_id, c.source_row,
        'publisher_identifier' AS evidence_type, NULL::VARCHAR AS reviewer_evidence
 FROM silver.contracts c JOIN silver.projects p USING (project_id) WHERE c.contract_versions = 1
 UNION ALL
 SELECT 'notice', n.notice_id, 'LISTED_UNDER_PROJECT', 'project', n.project_id,
        n.event_date, n.known_at, n.source_id, n.source_row, 'publisher_identifier', NULL
 FROM silver.notices n JOIN silver.projects p USING (project_id)
 UNION ALL
 SELECT 'supplier', a.supplier_id, 'ALLOCATED_SHARE_OF', 'contract', a.contract_id,
        a.event_date, a.known_at, a.source_id, a.source_row, 'publisher_identifier', NULL
 FROM silver.contract_suppliers a
 UNION ALL
 SELECT 'contract', contract_id, 'BORROWER_COUNTRY_REPORTED_AS', 'country', country_key,
        event_date, known_at, source_id, source_row, 'publisher_code_or_unmapped_label', NULL
 FROM silver.contracts WHERE country_key IS NOT NULL AND contract_versions = 1
 UNION ALL
 SELECT 'notice', notice_id, 'NOTICE_COUNTRY_REPORTED_AS', 'country', country_key,
        event_date, known_at, source_id, source_row, 'publisher_code_or_unmapped_label', NULL
 FROM silver.notices WHERE country_key IS NOT NULL
 UNION ALL
 SELECT 'project', project_id, 'PROJECT_COUNTRY_REPORTED_AS', 'country', country_key,
        NULL, known_at, source_id, source_row, 'publisher_label', NULL
 FROM silver.projects WHERE country_key IS NOT NULL
 UNION ALL
 SELECT 'project', p.project_id, 'REPORTED_SECTOR', 'sector', p.sector,
        NULL, s.retrieval_at, p.source_id, p.source_row, 'publisher_classification', NULL
 FROM silver.project_sectors p JOIN silver.projects pr USING (project_id) JOIN bronze.sources s ON p.source_id = s.source_id
 WHERE p.sector IS NOT NULL
 UNION ALL
 SELECT 'contract', contract_id, 'USES_REPORTED_METHOD', 'procurement_method', method,
        event_date, known_at, source_id, source_row, 'publisher_classification', NULL
 FROM silver.contracts WHERE method IS NOT NULL AND classification_versions = 1
 UNION ALL
 SELECT 'contract', l.contract_id, 'VERIFIED_RELATION_TO_NOTICE', 'notice', l.notice_id,
        n.event_date, greatest(n.known_at, c.known_at, l.reviewed_at), l.notice_source_id, l.notice_source_row,
        'independent_review', l.evidence_reference
 FROM resolution.entity_links l JOIN silver.notices n USING (notice_id) JOIN silver.contracts c USING (contract_id)
 WHERE l.match_status = 'Verified match'
)
SELECT sha256(to_json(row(from_type, from_id, predicate, to_type, to_id, source_id, source_row))) AS edge_id,
       *, 'directly_supported' AS evidence_confidence
FROM evidence;
