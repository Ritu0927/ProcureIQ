# Databricks notebook source
"""Read-only acceptance checks after the additive Phase 7 migration."""
from datetime import datetime, timezone
import json
import re

dbutils.widgets.text("catalog","workspace")
dbutils.widgets.text("gold","piq_gold")
dbutils.widgets.text("extension","piq_phase7")
dbutils.widgets.text("expected_release","e33b7903ae11cbc7d1a3804d8b19da387343940da065478cee22a04c0284e3e3")

# COMMAND ----------

settings={name:dbutils.widgets.get(name) for name in ("catalog","gold","extension","expected_release")}
for name in ("catalog","gold","extension"):
    if not re.fullmatch("[A-Za-z_][A-Za-z0-9_]*",settings[name]):
        raise ValueError("Invalid Unity Catalog identifier")
prefix=f"`{settings['catalog']}`"
gold=f"{prefix}.`{settings['gold']}`"
extension=f"{prefix}.`{settings['extension']}`"
certified=[r.release_id for r in spark.sql(f"SELECT release_id FROM {gold}.validated_release LIMIT 2").collect()]
if certified != [settings["expected_release"]]:
    raise ValueError("Phase 6B certification mismatch")
tables=["risk_observations","institutional_lessons","policy_versions","reported_development_impacts",
        "quality_followup_candidates","priority_reviews","dependency_relationships","intervention_events","quality_followup_reviews"]
counts={name:spark.sql(f"SELECT count(*) FROM {extension}.`{name}`").first()[0] for name in tables}
if any(counts[key]==0 for key in tables[:5]):
    raise ValueError(f"An expected Phase 7 evidence view is empty: {counts}")
report={"prior_release":certified[0],"checked_at":datetime.now(timezone.utc).isoformat(),
        "component":"phase7 additive workspace","counts":counts}
print(json.dumps(report,indent=2))
