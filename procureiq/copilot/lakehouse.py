"""Opt-in read-only Databricks SQL access for the existing analytics tool."""
from contextlib import contextmanager
import json
import os
import re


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
                    yield self.Cursor(cursor,self.names)
            self.status = "Databricks SQL verified · local evidence"
        except Exception:
            self.status = "Databricks SQL failed · local evidence remains available"
            raise

    class Cursor:
        def __init__(self, cursor, schemas):
            self.cursor, self.schemas = cursor,schemas

        def execute(self, query, params):
            # Queries are constructed by ProcurementTools from fixed templates with bound values.
            if not query.lstrip().upper().startswith("SELECT") or ";" in query:
                raise ValueError("Databricks analytics permits a single SELECT")
            query = re.sub(r"\b(bronze|silver|gold)\.",lambda m:self.schemas[m[1]]+".",query)
            query = query.replace("signing_year::VARCHAR","CAST(signing_year AS STRING)")
            query = query.replace("year(publication_month)::VARCHAR","CAST(year(publication_month) AS STRING)")
            query = query.replace("?::DATE","CAST(? AS DATE)")
            self.cursor.execute(query,params)
            return self.cursor
