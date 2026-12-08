CREATE TABLE fingerprint_dimensions AS SELECT * FROM (VALUES
 ('complexity','procurement_complexity'),('design_readiness','specification_readiness'),
 ('design_readiness','planning_problem'),('market','market_constraint'),('evaluation','evaluation_bottleneck'),
 ('capacity','capacity'),('contract_management','contract_management'),('financial_execution','financial_execution'),
 ('outcomes','observed_outcome'),('outcomes','success'),('mitigation','mitigation'),('mitigation','intervention')
) t(dimension, category);

CREATE VIEW fingerprint AS
WITH profiles AS (
 SELECT project_id, f.dimension,
        CASE WHEN o.source_kind IN ('PAD','PLAN','PPSD') THEN 'planning_source'
             ELSE 'retrospective_or_monitoring' END AS time_role,
        count(DISTINCT o.id) AS candidate_evidence_count,
        list(DISTINCT o.id ORDER BY o.id) AS evidence_ids,
        min(o.known_at) AS earliest_known_at
 FROM observations o JOIN fingerprint_dimensions f USING(category) GROUP BY ALL
), expected AS (
 SELECT p.project_id,d.dimension,t.time_role FROM projects p
 CROSS JOIN (SELECT DISTINCT dimension FROM fingerprint_dimensions) d
 CROSS JOIN (VALUES ('planning_source'),('retrospective_or_monitoring')) t(time_role)
)
SELECT e.*, coalesce(p.candidate_evidence_count,0) AS candidate_evidence_count, p.evidence_ids,p.earliest_known_at,
       CASE WHEN p.candidate_evidence_count IS NULL THEN 'missing'
            ELSE 'unreviewed_candidates_present' END AS information_status
FROM expected e LEFT JOIN profiles p USING(project_id,dimension,time_role);

CREATE VIEW comparable_claim_differences AS
SELECT d.*, l.value left_value,r.value right_value,l.source_kind left_source_kind,r.source_kind right_source_kind,
       l.reporting_purpose left_purpose,r.reporting_purpose right_purpose,l.report_date left_report_date,
       r.report_date right_report_date,l.download_url left_url,r.download_url right_url,l.page left_page,r.page right_page,
       l.passage left_passage,r.passage right_passage
FROM differences d JOIN claims l ON l.id=d.left_id JOIN claims r ON r.id=d.right_id
WHERE d.source_table='claims';

CREATE VIEW comparable_plan_differences AS
SELECT d.*,l.reference,l.column_label,l.value left_value,r.value right_value,l.document_date left_report_date,
       r.document_date right_report_date,l.source_url left_url,r.source_url right_url,l.page left_page,r.page right_page,
       u.text left_table,v.text right_table
FROM differences d JOIN plan_facts l ON l.id=d.left_id JOIN plan_facts r ON r.id=d.right_id
JOIN units u ON u.id=l.unit_id JOIN units v ON v.id=r.unit_id
WHERE d.source_table='plan_facts';

CREATE MACRO evidence_as_of(cutoff) AS TABLE
SELECT * FROM observations WHERE try_cast(known_at AS TIMESTAMPTZ)<=cutoff::TIMESTAMPTZ
  AND try_cast(publication_date AS TIMESTAMPTZ)<=cutoff::TIMESTAMPTZ;

CREATE VIEW project_document_coverage AS
SELECT p.project_id,p.project_name,p.status,p.country,p.stratum,c.kind,
       count(DISTINCT c.version_id) FILTER (WHERE c.ingestion_status='downloaded') AS downloaded_versions,
       count(DISTINCT c.version_id) FILTER (WHERE c.parse_status IN ('success','partial')) AS searchable_versions
FROM projects p LEFT JOIN project_documents j USING(project_id)
LEFT JOIN catalog c USING(version_id) GROUP BY ALL;

CREATE VIEW project_timeline AS
SELECT j.project_id,'public_document' AS event_type,c.kind AS source_role,c.title AS title,
       c.document_date AS event_at,c.publication_date AS published_at,c.retrieved_at AS known_at,
       c.source_url AS url,c.download_url, NULL::INTEGER AS page,
       c.version_id AS reference,'publisher_project_id' AS verification_status
FROM project_documents j JOIN catalog c USING(version_id)
UNION ALL
SELECT project_id,'observation_candidate',reporting_purpose,category,observation_date,
       publication_date,known_at,source_url,download_url,page,id,verification_status FROM observations;
