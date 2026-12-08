CREATE SCHEMA quality;
CREATE TABLE quality.rules (
  rule_id VARCHAR PRIMARY KEY, dimension VARCHAR, recommendation VARCHAR
);
INSERT INTO quality.rules VALUES
 ('missing_identifier','completeness','Obtain the publisher identifier before linking the record.'),
 ('orphan_project','linkage','Check the project ID against a newer public Projects snapshot or the original record.'),
 ('duplicate_award_key','consistency','Inspect every quarantined source row before restoring supplier allocations.'),
 ('unproven_child_key','consistency','Inspect repeated supporting-row identifiers and preserve publisher row provenance.'),
 ('invalid_chronology','consistency','Confirm the dates and their source semantics with the public record.'),
 ('invalid_date','consistency','Inspect and correct the source date format or calendar value.'),
 ('future_board_date','consistency','Confirm the pipeline stage and exclude future board events from historical analysis.'),
 ('same_day_notice','consistency','Check whether this notice type uses the publication date as its deadline.'),
 ('missing_classification','completeness','Review the source for a procurement category and method.'),
 ('conflicting_classification','consistency','Resolve conflicting source labels for this contract before aggregation.'),
 ('candidate_classification_difference','linkage','Review both source records and the classification vocabulary before accepting this candidate.'),
 ('missing_contract_value','completeness','Request the supplier share and confirm whether the publisher intentionally withheld it.'),
 ('invalid_contract_value','consistency','Check the published amount and currency, including the meaning of negative amounts.'),
 ('unresolved_allocation','consistency','Reconcile supplier shares against the disclosed signed contract or an authorized amount register.'),
 ('unmatched_record','linkage','Look for project-scoped package references, lots and revised notice versions.'),
 ('rejected_only','linkage','Review the blocking window and look for alternative notice versions or package identifiers.'),
 ('multiple_candidate_contracts','linkage','Review lot boundaries and decide whether several contracts legitimately share this notice.'),
 ('ambiguous_relationship','linkage','Ask a specialist to review competing package candidates and notice versions.'),
 ('no_verified_relationship','linkage','Record independent evidence before confirming a package link.'),
 ('stale_record','freshness','Check whether a newer public project record is available.'),
 ('unknown_freshness','freshness','Locate the source update timestamp for this active project.'),
 ('missing_description','completeness','Obtain the source description or exact package reference for linkage.');

CREATE TABLE quality.issues AS
WITH flags AS (
 SELECT 'contract' AS entity_type, c.contract_id AS entity_id, f.rule_id, c.source_id, c.source_row
 FROM silver.contracts c JOIN resolution.contract_coverage l USING (contract_id),
 LATERAL (VALUES
  ('missing_identifier', c.project_id IS NULL),
  ('orphan_project', c.project_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM silver.projects p WHERE p.project_id = c.project_id)),
  ('invalid_date', c.signing_date IS NULL OR c.snapshot_date IS NULL),
  ('invalid_chronology', c.signing_date > c.snapshot_date),
  ('missing_classification', c.category IS NULL OR c.method IS NULL),
  ('conflicting_classification', c.classification_versions > 1),
  ('missing_contract_value', c.published_allocation_sum_usd IS NULL OR c.numeric_allocations < c.allocation_rows),
  ('invalid_contract_value', c.negative_allocations > 0),
  ('unresolved_allocation', c.allocation_status <> 'publisher_policy_consistent'),
  ('unmatched_record', l.match_status IN ('Unmatched','Insufficient information')),
  ('rejected_only', l.match_status = 'Rejected candidate'),
  ('ambiguous_relationship', l.match_status = 'Ambiguous candidate'),
  ('no_verified_relationship', l.verified_matches = 0),
  ('missing_description', c.title IS NULL)
 ) f(rule_id, flagged) WHERE f.flagged
 UNION ALL
 SELECT 'notice', n.notice_id, f.rule_id, n.source_id, n.source_row
 FROM silver.notices n JOIN resolution.notice_coverage l USING (notice_id),
 LATERAL (VALUES
  ('missing_identifier', n.project_id IS NULL),
  ('orphan_project', n.project_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM silver.projects p WHERE p.project_id = n.project_id)),
  ('invalid_date', n.source_publication_date IS NULL OR n.deadline IS NULL),
  ('invalid_chronology', n.deadline < n.source_publication_date OR n.source_publication_date > n.retrieval_at::DATE),
  ('same_day_notice', n.deadline = n.source_publication_date),
  ('missing_classification', n.category IS NULL OR n.method IS NULL),
  ('missing_description', n.title IS NULL),
  ('unmatched_record', l.match_status IN ('Unmatched','Insufficient information')),
  ('rejected_only', l.match_status = 'Rejected candidate'),
  ('ambiguous_relationship', l.match_status = 'Ambiguous candidate'),
  ('multiple_candidate_contracts', l.candidate_contracts > 1)
 ) f(rule_id, flagged) WHERE f.flagged
 UNION ALL
 SELECT 'project', p.project_id, f.rule_id, p.source_id, p.source_row
 FROM silver.projects p, audit.quality_config cfg,
 LATERAL (VALUES
  ('invalid_date', (silver.clean(p.board_date_raw) IS NOT NULL AND p.event_date IS NULL)
                OR (silver.clean(p.update_date_raw) IS NOT NULL AND p.record_update_date IS NULL)
                OR (silver.clean(p.closing_date_raw) IS NOT NULL AND p.reported_closing_date IS NULL)
                OR (silver.clean(p.publication_date_raw) IS NOT NULL AND p.source_publication_date IS NULL)
                OR (silver.clean(p.effective_date_raw) IS NOT NULL AND p.effective_date IS NULL)),
  ('invalid_chronology', p.reported_closing_date < p.effective_date OR p.record_update_date > p.retrieval_at::DATE),
  ('future_board_date', p.event_date > p.retrieval_at::DATE),
  ('stale_record', silver.label(p.status) = 'active'
                 AND date_diff('day', p.record_update_date, p.retrieval_at::DATE) > cfg.stale_days),
  ('unknown_freshness', silver.label(p.status) = 'active' AND p.record_update_date IS NULL)
 ) f(rule_id, flagged) WHERE f.flagged
 UNION ALL
 SELECT 'legacy_award', a.legacy_award_id, f.rule_id, a.source_id, a.source_row
 FROM silver.legacy_contract_awards a,
 LATERAL (VALUES
  ('orphan_project', a.project_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM silver.projects p WHERE p.project_id = a.project_id)),
  ('missing_identifier', a.project_id IS NULL),
  ('invalid_date', a.signing_date IS NULL OR a.snapshot_date IS NULL),
  ('invalid_chronology', a.signing_date > a.snapshot_date),
  ('missing_classification', a.category IS NULL OR a.method IS NULL),
  ('missing_contract_value', a.amount_state IN ('missing', 'unavailable', 'not_applicable')),
  ('invalid_contract_value', a.amount_state = 'invalid' OR a.reported_amount_usd < 0)
 ) f(rule_id, flagged) WHERE f.flagged
 UNION ALL
 SELECT 'allocation', entity_id, CASE WHEN reason = 'missing_award_key' THEN 'missing_identifier'
                                      ELSE 'duplicate_award_key' END, source_id, source_row
 FROM silver.quarantine
 UNION ALL
 SELECT 'allocation', contract_id || '/' || supplier_id, CASE WHEN amount_state = 'invalid'
                  OR amount_usd < 0 THEN 'invalid_contract_value' ELSE 'missing_contract_value' END, source_id, source_row
 FROM silver.contract_suppliers
 WHERE amount_state NOT IN ('present', 'zero') OR amount_usd < 0
 UNION ALL
 SELECT 'project_theme', project_id, 'unproven_child_key', source_id, source_row
 FROM silver.project_themes
 QUALIFY count(*) over (PARTITION BY project_id, "Level 1", "Level 2", "Level 3") > 1
 UNION ALL
 SELECT 'project_location', project_id || '/' || "GEO Loc ID", 'unproven_child_key', source_id, source_row
 FROM silver.project_locations
 QUALIFY count(*) over (PARTITION BY project_id, "GEO Loc ID") > 1
 UNION ALL
 SELECT 'project_financer', project_id || '/' || "Financer ID", 'unproven_child_key', source_id, source_row
 FROM silver.project_financers WHERE currency_code IS NOT NULL
 QUALIFY count(*) over (PARTITION BY project_id, "Financer ID", currency_code) > 1
 UNION ALL
 SELECT 'candidate_link', contract_id || '/' || notice_id, 'candidate_classification_difference',
        contract_source_id, contract_source_row FROM resolution.entity_links
 WHERE notice_id IS NOT NULL AND (category_conflict OR method_conflict)
)
SELECT f.*, r.dimension, r.recommendation FROM flags f JOIN quality.rules r USING (rule_id);

CREATE TABLE quality.risk_input_availability AS
SELECT * FROM (VALUES
 ('contract_actual_completion','unavailable','Obtain dated completion evidence and the definition of administrative versus physical completion.'),
 ('contract_planned_completion','unavailable','Obtain the approved baseline schedule and revisions.'),
 ('contract_amendment_history','unavailable','Obtain dated, package-linked amendment records.'),
 ('package_cancellation_and_retender','unavailable','Obtain explicit outcomes and predecessor links for a defined package population.'),
 ('contract_interventions','unavailable','Obtain dated actions, observed outcomes and comparable cases.'),
 ('contract_dependency_graph','unavailable','Obtain validated predecessor and successor milestones.'),
 ('historical_attribute_availability','unavailable','Acquire dated snapshots or attribute-level disclosure evidence.')
) v(input, availability_state, follow_up);

CREATE MACRO quality.combine(completeness, consistency, linkage, freshness, wc, ws, wl, wf) AS
    (coalesce(completeness * wc, 0) + coalesce(consistency * ws, 0)
     + coalesce(linkage * wl, 0) + coalesce(freshness * wf, 0))
    / nullif((CASE WHEN completeness IS NOT NULL THEN wc ELSE 0 END
              + CASE WHEN consistency IS NOT NULL THEN ws ELSE 0 END
              + CASE WHEN linkage IS NOT NULL THEN wl ELSE 0 END
              + CASE WHEN freshness IS NOT NULL THEN wf ELSE 0 END), 0);

CREATE TABLE quality.information_reliability AS
WITH flags AS (
 SELECT entity_type, entity_id,
        bool_or(rule_id IN ('invalid_date','invalid_chronology','conflicting_classification',
                            'duplicate_award_key','unresolved_allocation','invalid_contract_value')) AS failed_consistency,
        bool_or(rule_id IN ('stale_record','unknown_freshness')) AS failed_freshness,
        count(*) AS issue_count
 FROM quality.issues GROUP BY entity_type, entity_id
), checks AS (
 SELECT 'contract' AS entity_type, c.contract_id AS entity_id,
        ((c.project_id IS NOT NULL)::INTEGER + (c.signing_date IS NOT NULL)::INTEGER
        + (c.title IS NOT NULL)::INTEGER + (c.category IS NOT NULL)::INTEGER + (c.method IS NOT NULL)::INTEGER
        + (c.numeric_allocations = c.source_allocations)::INTEGER) / 6.0 AS completeness,
        (l.verified_matches > 0)::DOUBLE AS linkage, NULL::BOOLEAN AS freshness_applicable
 FROM silver.contracts c JOIN resolution.contract_coverage l USING (contract_id)
 UNION ALL
 SELECT 'notice', n.notice_id,
        ((n.project_id IS NOT NULL)::INTEGER + (n.source_publication_date IS NOT NULL)::INTEGER
        + (n.deadline IS NOT NULL)::INTEGER + (n.title IS NOT NULL)::INTEGER
        + (n.category IS NOT NULL)::INTEGER + (n.method IS NOT NULL)::INTEGER) / 6.0,
        (l.verified_matches > 0)::DOUBLE, NULL
 FROM silver.notices n JOIN resolution.notice_coverage l USING (notice_id)
 UNION ALL
 SELECT 'project', project_id,
        ((project_name IS NOT NULL AND trim(project_name) <> '')::INTEGER + (country_key IS NOT NULL)::INTEGER
        + (event_date IS NOT NULL)::INTEGER + (source_publication_date IS NOT NULL)::INTEGER
        + (reported_closing_date IS NOT NULL)::INTEGER + (record_update_date IS NOT NULL)::INTEGER) / 6.0,
        NULL, silver.label(status) = 'active' AND record_update_date IS NOT NULL
 FROM silver.projects
 UNION ALL
 SELECT 'legacy_award', a.legacy_award_id,
        ((a.project_id IS NOT NULL)::INTEGER + (a.signing_date IS NOT NULL)::INTEGER
        + (silver.clean(a.description_raw) IS NOT NULL)::INTEGER + (a.category IS NOT NULL)::INTEGER
        + (a.method IS NOT NULL)::INTEGER + (a.reported_amount_usd IS NOT NULL)::INTEGER) / 6.0,
        CASE WHEN a.project_id IS NOT NULL THEN (p.project_id IS NOT NULL)::DOUBLE END, NULL
 FROM silver.legacy_contract_awards a LEFT JOIN silver.projects p USING (project_id)
), dimensions AS (
 SELECT c.entity_type, c.entity_id, c.completeness,
       (NOT coalesce(f.failed_consistency, false))::DOUBLE AS consistency,
       c.linkage AS entity_linkage_reliability,
       CASE WHEN c.freshness_applicable THEN (NOT coalesce(f.failed_freshness, false))::DOUBLE END AS source_freshness,
       coalesce(f.issue_count, 0) AS issue_count
 FROM checks c LEFT JOIN flags f USING (entity_type, entity_id)
)
SELECT d.*, round(quality.combine(completeness, consistency, entity_linkage_reliability, source_freshness,
    cfg.weight_completeness, cfg.weight_consistency, cfg.weight_linkage, cfg.weight_freshness), 6)
    AS overall_information_reliability
FROM dimensions d, audit.quality_config cfg;
