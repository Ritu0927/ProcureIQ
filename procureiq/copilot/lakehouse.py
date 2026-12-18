"""Opt-in read-only Databricks SQL access for the existing analytics tool."""
from contextlib import contextmanager
import json
import os
import re

from procureiq.award_scope import NAMESPACE, PARITY


class DatabricksAnalytics:
    def __init__(self, root):
        required = ("DATABRICKS_SERVER_HOSTNAME","DATABRICKS_HTTP_PATH","PROCUREIQ_DATABRICKS_CATALOG")
        absent = [key for key in required if not os.getenv(key)]
        if absent:
            raise ValueError(f"Set the Databricks connection variables: {', '.join(absent)}")
        catalog = os.environ[required[2]]
        self.names = {part: os.getenv(f"PROCUREIQ_DATABRICKS_{part.upper()}",f"piq_{part}")
                      for part in ("bronze","silver","gold")}
        if any(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*",x) is None for x in [catalog,*self.names.values()]):
            raise ValueError("Invalid Databricks catalog or schema identifier")
        self.names = {k:f"`{catalog}`.`{v}`" for k,v in self.names.items()}
        self.history = f"`{catalog}`.`{NAMESPACE}`"
        self.historical_release = json.loads(PARITY.read_text())["release"]
        self.host, self.path = (os.environ[key] for key in required[:2])
        manifest_path = root / "data/databricks/procureiq_6b/release-manifest.json"
        manifest = json.loads(manifest_path.read_text())
        self.release = manifest["release_id"]
        self.warehouse_release = manifest["warehouse_release"]
        self.status = "Databricks configured · live connection unverified"

    @contextmanager
    def connection(self):
        from databricks import sql

        try:
            with sql.connect(server_hostname=self.host,http_path=self.path,auth_type="databricks-oauth") as db:
                with db.cursor() as cursor:
                    cursor.execute("SET TIME ZONE 'UTC'")
                    cursor.execute(f"SELECT release_id FROM {self.names['gold']}.validated_release LIMIT 2")
                    recorded = cursor.fetchall()
                    if [row[0] for row in recorded] != [self.release]:
                        raise RuntimeError("Databricks Gold did not certify the same public upload release")
                    cursor.execute(f"SHOW TBLPROPERTIES {self.history}.bronze_awards")
                    if [row[1] for row in cursor.fetchall() if row[0] == 'procureiq.release'] != [self.historical_release]:
                        raise RuntimeError("Databricks historical namespace does not match the validated H2 release")
                    yield self.Cursor(cursor,self.names,self.history)
            self.status = "Databricks SQL verified · local evidence"
        except Exception:
            self.status = "Databricks SQL failed · local evidence remains available"
            raise

    class Cursor:
        def __init__(self, cursor, schemas, history=None):
            self.cursor, self.schemas, self.history = cursor,schemas,history

        def execute(self, query, params):
            # Queries are constructed by ProcurementTools from fixed templates with bound values.
            if not query.lstrip().upper().startswith("SELECT") or ";" in query:
                raise ValueError("Databricks analytics permits a single SELECT")
            query = re.sub(r"\b(history\.)?(bronze|silver|gold)\.", lambda m:
                           self.history + "." + m[2] + "_" if m[1] else self.schemas[m[2]] + ".", query)
            query = query.replace('"Review type"', '`Review type`').replace('"WB Contract Number"', '`WB Contract Number`')
            query = query.replace("signing_year::VARCHAR","CAST(signing_year AS STRING)")
            query = query.replace("year(publication_month)::VARCHAR","CAST(year(publication_month) AS STRING)")
            query = query.replace("?::DATE","CAST(? AS DATE)")
            query = query.replace(" AS VARCHAR)", " AS STRING)")
            query = query.replace("quantile_cont(", "percentile(")
            self.cursor.execute(query,params)
            return self.cursor
