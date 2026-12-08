"""Create local read-only views spanning Phase 3 facts and Phase 4 evidence."""
import argparse
import json
from pathlib import Path

import duckdb

from procureiq.warehouse.bronze import literal


def connect(warehouse, documents):
    db = duckdb.connect()
    try:
        db.execute(f"ATTACH {literal(warehouse.resolve())} AS baseline (READ_ONLY)")
        db.execute(f"ATTACH {literal(documents.resolve())} AS pilot (READ_ONLY)")
        db.execute("""
            CREATE VIEW nodes AS
            SELECT node_type AS type,entity_id AS id,display_label AS label FROM baseline.graph.nodes
            UNION ALL
            SELECT n.* FROM pilot.main.nodes n ANTI JOIN baseline.graph.nodes b
            ON n.type=b.node_type AND n.id=b.entity_id;

            CREATE VIEW edges AS
            SELECT e.edge_id AS id,e.from_type,e.from_id,e.predicate,e.to_type,e.to_id,
                   NULL::VARCHAR AS version_id,NULL::VARCHAR AS unit_id,s.source_url,
                   e.event_date::VARCHAR AS event_date,NULL::VARCHAR AS publication_date,e.known_at::VARCHAR AS known_at,
                   e.evidence_confidence AS confidence,e.evidence_type AS verification_status,
                   e.source_id,e.source_row,NULL::VARCHAR AS comparison_id
            FROM baseline.graph.edges e JOIN baseline.bronze.sources s USING(source_id)
            UNION ALL
            SELECT e.id,e.from_type,e.from_id,e.predicate,e.to_type,e.to_id,
                   e.version_id,e.unit_id,e.source_url,e.event_date,e.publication_date,e.known_at,
                   e.confidence,e.verification_status,coalesce(c.sha256,p.project_source_sha256),p.project_source_row,e.comparison_id
            FROM pilot.main.edges e LEFT JOIN pilot.main.catalog c USING(version_id)
            LEFT JOIN pilot.main.projects p ON e.from_type='project' AND e.from_id=p.project_id
              AND e.verification_status='publisher_project_workbook';
        """)
        return db
    except BaseException:
        db.close()
        raise


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("warehouse",type=Path)
    cli.add_argument("documents",type=Path)
    args=cli.parse_args()
    with connect(args.warehouse,args.documents) as db:
        print(json.dumps({"nodes":db.execute("SELECT count(*) FROM nodes").fetchone()[0],
                          "edges":db.execute("SELECT count(*) FROM edges").fetchone()[0]}))
