-- Schema-only fixture definitions. No publisher rows or frozen values.
CREATE TABLE "main"."catalog" (
  "document_id" VARCHAR,
  "version_id" VARCHAR,
  "kind" VARCHAR,
  "raw_type" VARCHAR,
  "title" VARCHAR,
  "project_ids" VARCHAR[],
  "publication_date" VARCHAR,
  "document_date" VARCHAR,
  "reporting_period_candidate" VARCHAR,
  "language" VARCHAR,
  "report_number" VARCHAR,
  "source_url" VARCHAR,
  "download_url" VARCHAR,
  "resolved_url" VARCHAR,
  "retrieved_at" VARCHAR,
  "sha256" VARCHAR,
  "bytes" BIGINT,
  "edition" VARCHAR,
  "ingestion_status" VARCHAR,
  "ingestion_error" VARCHAR,
  "format" VARCHAR,
  "parse_status" VARCHAR,
  "page_count" BIGINT,
  "parse_warnings" JSON,
  "outline" JSON,
  "metadata" JSON
);

CREATE TABLE "main"."chunks" (
  "id" VARCHAR,
  "version_id" VARCHAR,
  "section_id" VARCHAR,
  "unit_ids" VARCHAR[],
  "pages" INTEGER[],
  "text" VARCHAR,
  "tokens" INTEGER,
  "sha256" VARCHAR,
  "kind" VARCHAR,
  "model_version" VARCHAR,
  "vector_processed_at" VARCHAR
);

CREATE TABLE "main"."claims" (
  "id" VARCHAR,
  "project_id" VARCHAR,
  "document_id" VARCHAR,
  "version_id" VARCHAR,
  "unit_id" VARCHAR,
  "page" INTEGER,
  "section_id" VARCHAR,
  "section" VARCHAR,
  "publication_date" VARCHAR,
  "report_date" VARCHAR,
  "source_kind" VARCHAR,
  "reporting_purpose" VARCHAR,
  "source_url" VARCHAR,
  "download_url" VARCHAR,
  "known_at" VARCHAR,
  "metric" VARCHAR,
  "value" VARCHAR,
  "rating_mentions" VARCHAR[],
  "scope" VARCHAR,
  "passage" VARCHAR,
  "verification_status" VARCHAR
);

CREATE TABLE "main"."differences" (
  "id" VARCHAR,
  "project_id" VARCHAR,
  "metric" VARCHAR,
  "left_id" VARCHAR,
  "right_id" VARCHAR,
  "classification" VARCHAR,
  "verification_status" VARCHAR,
  "known_at" VARCHAR,
  "source_table" VARCHAR
);

CREATE TABLE "main"."edges" (
  "id" VARCHAR,
  "from_type" VARCHAR,
  "from_id" VARCHAR,
  "predicate" VARCHAR,
  "to_type" VARCHAR,
  "to_id" VARCHAR,
  "version_id" VARCHAR,
  "unit_id" VARCHAR,
  "source_url" VARCHAR,
  "event_date" VARCHAR,
  "publication_date" VARCHAR,
  "known_at" VARCHAR,
  "confidence" VARCHAR,
  "verification_status" VARCHAR,
  "comparison_id" VARCHAR
);

CREATE TABLE "main"."fingerprint_dimensions" (
  "dimension" VARCHAR,
  "category" VARCHAR
);

CREATE TABLE "main"."nodes" (
  "type" VARCHAR,
  "id" VARCHAR,
  "label" VARCHAR
);

CREATE TABLE "main"."observations" (
  "id" VARCHAR,
  "project_id" VARCHAR,
  "document_id" VARCHAR,
  "version_id" VARCHAR,
  "unit_id" VARCHAR,
  "page" INTEGER,
  "section_id" VARCHAR,
  "section" VARCHAR,
  "publication_date" VARCHAR,
  "report_date" VARCHAR,
  "source_kind" VARCHAR,
  "reporting_purpose" VARCHAR,
  "source_url" VARCHAR,
  "download_url" VARCHAR,
  "known_at" VARCHAR,
  "category" VARCHAR,
  "procurement_stage" VARCHAR,
  "evidence_scope" VARCHAR,
  "claim_class" VARCHAR,
  "package_id" VARCHAR,
  "contract_id" VARCHAR,
  "observation_date" VARCHAR,
  "passage" VARCHAR,
  "verification_status" VARCHAR,
  "trigger" VARCHAR,
  "date_mentions" VARCHAR[],
  "amount_mentions" VARCHAR[],
  "extraction_confidence" VARCHAR
);

CREATE TABLE "main"."pages" (
  "version_id" VARCHAR,
  "number" INTEGER,
  "width" DOUBLE,
  "height" DOUBLE,
  "scanned" BOOLEAN,
  "ocr" BOOLEAN,
  "units" INTEGER
);

CREATE TABLE "main"."plan_facts" (
  "id" VARCHAR,
  "project_id" VARCHAR,
  "version_id" VARCHAR,
  "unit_id" VARCHAR,
  "page" INTEGER,
  "section" VARCHAR,
  "reference" VARCHAR,
  "metric" VARCHAR,
  "column_label" VARCHAR,
  "value" VARCHAR,
  "document_date" VARCHAR,
  "publication_date" VARCHAR,
  "known_at" VARCHAR,
  "source_url" VARCHAR,
  "verification_status" VARCHAR
);

CREATE TABLE "main"."project_documents" (
  "project_id" VARCHAR,
  "version_id" VARCHAR,
  "document_id" VARCHAR,
  "relation" VARCHAR,
  "source_url" VARCHAR,
  "known_at" VARCHAR
);

CREATE TABLE "main"."projects" (
  "project_id" VARCHAR,
  "project_name" VARCHAR,
  "country" VARCHAR,
  "status" VARCHAR,
  "region" VARCHAR,
  "board_date" VARCHAR,
  "closing_date" VARCHAR,
  "stratum" VARCHAR,
  "works_contracts" BIGINT,
  "project_source_url" VARCHAR,
  "project_known_at" VARCHAR,
  "project_source_row" BIGINT,
  "project_source_sha256" VARCHAR,
  "development_objective" VARCHAR,
  "wds_total" BIGINT,
  "explicit_project_records" BIGINT,
  "available_types" JSON,
  "selected_types" JSON,
  "discovery_incomplete" BOOLEAN,
  "selection_reason" VARCHAR
);

CREATE TABLE "main"."sections" (
  "id" VARCHAR,
  "version_id" VARCHAR,
  "parent_id" VARCHAR,
  "title" VARCHAR,
  "level" INTEGER,
  "page" INTEGER
);

CREATE TABLE "main"."units" (
  "id" VARCHAR,
  "version_id" VARCHAR,
  "section_id" VARCHAR,
  "page" INTEGER,
  "bbox" DOUBLE[],
  "text" VARCHAR,
  "kind" VARCHAR,
  "extraction" VARCHAR,
  "cells" JSON,
  "original_cells" JSON,
  "original_text" VARCHAR,
  "ocr_confidence" DOUBLE,
  "order" INTEGER
);

CREATE VIEW comparable_claim_differences AS SELECT d.*, l."value" AS left_value, r."value" AS right_value, l.source_kind AS left_source_kind, r.source_kind AS right_source_kind, l.reporting_purpose AS left_purpose, r.reporting_purpose AS right_purpose, l.report_date AS left_report_date, r.report_date AS right_report_date, l.download_url AS left_url, r.download_url AS right_url, l.page AS left_page, r.page AS right_page, l.passage AS left_passage, r.passage AS right_passage FROM differences AS d INNER JOIN claims AS l ON ((l.id = d.left_id)) INNER JOIN claims AS r ON ((r.id = d.right_id)) WHERE (d.source_table = 'claims');

CREATE VIEW comparable_plan_differences AS SELECT d.*, l.reference, l.column_label, l."value" AS left_value, r."value" AS right_value, l.document_date AS left_report_date, r.document_date AS right_report_date, l.source_url AS left_url, r.source_url AS right_url, l.page AS left_page, r.page AS right_page, u."text" AS left_table, v."text" AS right_table FROM differences AS d INNER JOIN plan_facts AS l ON ((l.id = d.left_id)) INNER JOIN plan_facts AS r ON ((r.id = d.right_id)) INNER JOIN units AS u ON ((u.id = l.unit_id)) INNER JOIN units AS v ON ((v.id = r.unit_id)) WHERE (d.source_table = 'plan_facts');

CREATE VIEW fingerprint AS WITH profiles AS (SELECT project_id, f.dimension, CASE  WHEN ((o.source_kind IN ('PAD', 'PLAN', 'PPSD'))) THEN ('planning_source') ELSE 'retrospective_or_monitoring' END AS time_role, count(DISTINCT o.id) AS candidate_evidence_count, list_sort(list(DISTINCT o.id), 'ORDER_DEFAULT', 'ORDER_DEFAULT') AS evidence_ids, min(o.known_at) AS earliest_known_at FROM observations AS o INNER JOIN fingerprint_dimensions AS f USING (category) GROUP BY ALL), expected AS (SELECT p.project_id, d.dimension, t.time_role FROM projects AS p , (SELECT DISTINCT dimension FROM fingerprint_dimensions) AS d , (SELECT * FROM (VALUES ('planning_source'), ('retrospective_or_monitoring')) AS valueslist) AS t(time_role))SELECT e.*, COALESCE(p.candidate_evidence_count, 0) AS candidate_evidence_count, p.evidence_ids, p.earliest_known_at, CASE  WHEN ((p.candidate_evidence_count IS NULL)) THEN ('missing') ELSE 'unreviewed_candidates_present' END AS information_status FROM expected AS e LEFT JOIN profiles AS p USING (project_id, dimension, time_role);

CREATE VIEW project_document_coverage AS SELECT p.project_id, p.project_name, p.status, p.country, p.stratum, c.kind, count(DISTINCT c.version_id) FILTER (WHERE (c.ingestion_status = 'downloaded')) AS downloaded_versions, count(DISTINCT c.version_id) FILTER (WHERE (c.parse_status IN ('success', 'partial'))) AS searchable_versions FROM projects AS p LEFT JOIN project_documents AS j USING (project_id) LEFT JOIN "catalog" AS c USING (version_id) GROUP BY ALL;

CREATE VIEW project_timeline AS (SELECT j.project_id, 'public_document' AS event_type, c.kind AS source_role, c.title AS title, c.document_date AS event_at, c.publication_date AS published_at, c.retrieved_at AS known_at, c.source_url AS url, c.download_url, CAST(NULL AS INTEGER) AS page, c.version_id AS reference, 'publisher_project_id' AS verification_status FROM project_documents AS j INNER JOIN "catalog" AS c USING (version_id)) UNION ALL (SELECT project_id, 'observation_candidate', reporting_purpose, category, observation_date, publication_date, known_at, source_url, download_url, page, id, verification_status FROM observations);

CREATE MACRO evidence_as_of(cutoff) AS TABLE (SELECT * FROM observations WHERE ((TRY_CAST(known_at AS TIMESTAMP WITH TIME ZONE) <= CAST(cutoff AS TIMESTAMP WITH TIME ZONE)) AND (TRY_CAST(publication_date AS TIMESTAMP WITH TIME ZONE) <= CAST(cutoff AS TIMESTAMP WITH TIME ZONE))));
