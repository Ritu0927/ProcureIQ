# Databricks notebook source
"""Optional additive migration for the certified public Phase 6B release."""
import re
dbutils.widgets.text("catalog","workspace")
dbutils.widgets.text("gold","piq_gold")
dbutils.widgets.text("intelligence","piq_intelligence")
dbutils.widgets.text("extension","piq_phase7")
dbutils.widgets.text("expected_release","e33b7903ae11cbc7d1a3804d8b19da387343940da065478cee22a04c0284e3e3")

# COMMAND ----------

names = {name:dbutils.widgets.get(name) for name in ("catalog","gold","intelligence","extension")}
if any(not re.fullmatch("[A-Za-z_][A-Za-z0-9_]*",value) for value in names.values()):
    raise ValueError("Invalid Unity Catalog identifier")
if len({names[key] for key in ("extension","intelligence","gold")})!=3:
    raise ValueError("Choose a separate Phase 7 schema")
catalog=names["catalog"]
gold=f"`{catalog}`.`{names['gold']}`"
intelligence=f"`{catalog}`.`{names['intelligence']}`"
target=f"`{catalog}`.`{names['extension']}`"
expected=dbutils.widgets.get("expected_release")
releases=[row.release_id for row in spark.sql(f"SELECT release_id FROM {gold}.validated_release LIMIT 2").collect()]
if releases!=[expected]:
    raise ValueError("Phase 6B certification does not match the requested release")

# COMMAND ----------

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {target}")
views = {
    "risk_observations":f"SELECT * FROM {intelligence}.doc_observations WHERE category IN ('anticipated_risk','implementation_bottleneck','reported_delay_cause')",
    "institutional_lessons":f"SELECT * FROM {intelligence}.doc_observations WHERE category='lesson'",
    "policy_versions":f"""SELECT document_id,version_id,title,edition,publication_date,retrieved_at,source_url,
        CAST(NULL AS DATE) AS effective_date,CAST(NULL AS STRING) AS supersedes_version_id
        FROM {intelligence}.doc_catalog WHERE kind IN ('POLICY','GUIDANCE','FRAMEWORK','SPD')""",
    "reported_development_impacts":f"""SELECT 'P146970' AS project_id,
        'reported combined financial-management and procurement delays' AS predecessor,
        'reported parent project extension' AS successor, 'reported_historical_impact' AS relationship_type,
        false AS package_dependency_verified, u.id AS unit_id,u.page,u.text AS passage,
        c.download_url,c.version_id,c.publication_date,c.retrieved_at
        FROM {intelligence}.doc_units u JOIN {intelligence}.doc_catalog c USING(version_id)
        WHERE u.id='d178a9e08803965aad290d970c7415ba38c94b686761c0c9eb0eca774f74b0c6'
          AND c.document_id='WDS:40067350' AND u.page=9 AND array_contains(c.project_ids,'P146970')""",
    "quality_followup_candidates":f"SELECT * FROM {intelligence}.quality_issues",
}
for name,query in views.items():
    spark.sql(f"CREATE OR REPLACE VIEW {target}.{name} AS {query}")

definitions = {
    "priority_reviews":"review_id STRING, project_id STRING, as_of TIMESTAMP, release_id STRING, weights_json STRING, explanation_json STRING",
    "dependency_relationships":"edge_id STRING, project_id STRING, predecessor STRING, successor STRING, relationship_type STRING, evidence_passport_json STRING, reviewed_at TIMESTAMP",
    "intervention_events":"registry_id STRING, version INT, project_id STRING, recorded_at TIMESTAMP, app_event_json STRING",
    "quality_followup_reviews":"request_id STRING, project_id STRING, observed_at TIMESTAMP, status STRING, evidence_passport_json STRING",
}
for name,fields in definitions.items():
    spark.sql(f"CREATE TABLE IF NOT EXISTS {target}.{name} ({fields}) USING DELTA")
print(f"PHASE7_EXTENSION_READY {target}")
