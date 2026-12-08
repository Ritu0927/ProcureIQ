"""Bounded local procurement tools. SQL text comes only from fixed templates."""
from datetime import timezone
from pathlib import Path
import json
import os

import duckdb

from procureiq.documents.workbench import comparisons, dicts
from procureiq.intelligence.schedule import analyze
from procureiq.feasibility.prevention import checklist

GROUPS = {"total": "'All matching records'", "year": "signing_year::VARCHAR",
          "region": "region", "country": "country_key", "category": "category", "method": "method"}
NOTICE_GROUPS = {**GROUPS, "year":"year(publication_month)::VARCHAR"}


class ProcurementTools:
    def __init__(self, warehouse, documents, retriever, analytics_backend=None):
        self.warehouse = warehouse
        self.documents = documents
        self.retriever = retriever
        self.analytics_backend = analytics_backend

    @classmethod
    def local(cls, root, *, mode=None, demo=False):
        from procureiq.copilot.retrieval import Retriever
        base = json.loads((root/"reports/phase3-metrics.json").read_text())["release_id"]
        docs = json.loads((root/"reports/phase4/phase4-metrics.json").read_text())["release_id"]
        release = root/"data/documents/releases"/docs
        mode = mode or os.getenv("PROCUREIQ_DATA_BACKEND","duckdb")
        if mode not in {"duckdb","databricks"}:
            raise ValueError("PROCUREIQ_DATA_BACKEND must be duckdb or databricks")
        backend = None
        if mode == "databricks":
            from procureiq.copilot.lakehouse import DatabricksAnalytics
            backend = DatabricksAnalytics(root)
            if backend.warehouse_release != base:
                raise ValueError("The Databricks upload source differs from the local evidence release")
        index = root/"data/phase5b/corrected-focused.npz"
        return cls(root/"data/warehouse/releases"/base/"procureiq.duckdb",
                   release/"documents.duckdb",
                   Retriever(release,root/"data/models/e5",None if demo and not index.exists() else index),backend)

    def project_visible(self, request):
        if request.project_id is None:
            return True
        with duckdb.connect(str(self.warehouse),read_only=True) as db:
            return bool(db.execute("SELECT 1 FROM silver.projects WHERE project_id=? AND known_at<=?",
                                   [request.project_id,request.as_of]).fetchone())

    def snapshot_available(self, db, request, dataset=None):
        row = db.execute("""SELECT max(retrieval_at) FROM bronze.sources
                         WHERE (? IS NULL OR dataset=?)""",[dataset,dataset]).fetchone()[0]
        # Databricks returns naive timestamps in the SQL session timezone, pinned to UTC.
        if row is not None and row.tzinfo is None:
            row = row.replace(tzinfo=timezone.utc)
        return row is not None and row<=request.as_of

    def analytics(self, request):
        filters = [request.project_id,request.region,request.category,request.method,request.country_key,request.year]
        connection = (self.analytics_backend.connection() if self.analytics_backend else
                      duckdb.connect(str(self.warehouse),read_only=True))
        with connection as db:
            if request.metric=="supplier_concentration":
                if any(filters[:-1]) or request.group_by not in {"total","year"}:
                    return []
                if not self.snapshot_available(db,request,"awards"):
                    return []
                return dicts(db, """SELECT signing_year::VARCHAR cohort,currency,suppliers,annual_denominator_usd,
                            largest_share,herfindahl_index FROM gold.supplier_concentration
                            WHERE (? IS NULL OR signing_year=?) ORDER BY signing_year DESC LIMIT ?""",
                             [request.year,request.year,request.limit])
            if request.metric=="notices":
                if not self.snapshot_available(db,request,"notices"):
                    return []
                if request.project_id:
                    return dicts(db, """SELECT project_id cohort,count(*) notice_count,
                                min(source_publication_date) first_publication,max(source_publication_date) last_publication
                                FROM silver.notices WHERE project_id=? AND known_at<=? AND source_publication_date<=?::DATE
                                AND (? IS NULL OR year(source_publication_date)=?)
                                AND (? IS NULL OR region=lower(?)) AND (? IS NULL OR category=lower(?))
                                AND (? IS NULL OR method=lower(?)) AND (? IS NULL OR country_key=?)
                                GROUP BY project_id""",
                        [request.project_id,request.as_of,request.as_of,request.year,request.year,
                         request.region,request.region,request.category,request.category,request.method,request.method,
                         request.country_key,request.country_key])
                group=NOTICE_GROUPS[request.group_by]
                return dicts(db, f"""SELECT {group} cohort,sum(notice_count) notice_count,
                            min(publication_month) first_month,max(publication_month) last_month
                            FROM gold.notice_trends
                            WHERE (? IS NULL OR region=lower(?)) AND (? IS NULL OR category=lower(?))
                            AND (? IS NULL OR method=lower(?)) AND (? IS NULL OR country_key=?)
                            AND (? IS NULL OR year(publication_month)=?) GROUP BY 1
                            ORDER BY notice_count DESC,cohort LIMIT ?""",
                             [item for value in filters[1:] for item in (value,value)]+[request.limit])
            if not self.snapshot_available(db,request,"awards"):
                return []
            group=GROUPS[request.group_by]
            return dicts(db, f"""SELECT {group} cohort,currency,count(*) signed_contract_count,
                        count(eligible_reported_amount_usd) eligible_amount_count,
                        sum(eligible_reported_amount_usd) eligible_reported_amount_usd,
                        min(signing_date) first_signature,max(signing_date) last_signature
                        FROM gold.current_contracts WHERE known_at<=? AND signing_date<=?::DATE
                        AND (? IS NULL OR project_id=?) AND (? IS NULL OR region=lower(?))
                        AND (? IS NULL OR category=lower(?)) AND (? IS NULL OR method=lower(?))
                        AND (? IS NULL OR country_key=?) AND (? IS NULL OR signing_year=?)
                        GROUP BY 1,2 ORDER BY signed_contract_count DESC,cohort,currency LIMIT ?""",
                         [request.as_of,request.as_of]+[item for value in filters for item in (value,value)]+[request.limit])

    def quality(self, request):
        with duckdb.connect(str(self.warehouse),read_only=True) as db:
            if not self.snapshot_available(db,request):
                return []
            issues = dicts(db, """SELECT q.rule_id,q.dimension,q.recommendation,count(*) issue_rows,
                       count(DISTINCT q.entity_id) affected_contracts,max(s.retrieval_at) source_retrieved_at
                       FROM quality.issues q JOIN silver.contracts c ON q.entity_id=c.contract_id
                       JOIN bronze.sources s ON s.source_id=q.source_id
                       WHERE q.entity_type='contract' AND (? IS NULL OR c.project_id=?)
                       AND (? IS NULL OR c.region=lower(?))
                       GROUP BY 1,2,3 ORDER BY issue_rows DESC,q.rule_id LIMIT ?""",
                        [request.project_id,request.project_id,request.region,request.region,request.limit])

            reliability = dicts(db, """SELECT count(*) AS contract_coverage,
                avg(completeness) AS mean_completeness, avg(consistency) AS mean_consistency,
                avg(entity_linkage_reliability) AS mean_linkage_reliability,
                avg(overall_information_reliability) AS mean_information_reliability,
                (SELECT max(retrieval_at) FROM bronze.sources WHERE dataset='awards') AS source_retrieved_at
                FROM gold.current_contracts WHERE (? IS NULL OR project_id=?)
                AND (? IS NULL OR region=lower(?))""",
                [request.project_id, request.project_id, request.region, request.region])
            return reliability + issues if reliability[0]["contract_coverage"] else []

    def benchmark(self,request):
        # These grouping sets intentionally exclude notice-to-signature estimates.
        if request.project_id:
            return comparisons(self.documents,self.warehouse,request.project_id,
                               request.as_of.isoformat())["comparisons"][:request.limit]
        if any(value is not None for value in (request.region,request.country_key,request.method)):
            return []
        with duckdb.connect(str(self.warehouse),read_only=True) as db:
            if not self.snapshot_available(db,request,"awards"):
                return []
            return dicts(db, """SELECT signing_year,reported_fiscal_year,category,currency,signed_contract_count,
                  eligible_amount_count,median_usd,first_signature,last_signature
                  FROM gold.contract_award_benchmarks WHERE all_years=0 AND all_regions=1 AND all_countries=1 AND all_methods=1
                  AND ((? IS NULL AND all_categories=1) OR (all_categories=0 AND category=lower(?)))
                  AND (? IS NULL OR signing_year=?) ORDER BY signing_year DESC,reported_fiscal_year DESC,currency LIMIT ?""",
                  [request.category,request.category,request.year,request.year,request.limit])

    def documents_for(self, request, policy=False):
        return self.retriever.retrieve(request,policy=policy)

    def graph(self, request):
        if not request.project_id:
            return []
        with duckdb.connect(str(self.documents),read_only=True) as db:
            rows=dicts(db, """SELECT id,predicate,to_type,to_id,unit_id,version_id,verification_status,event_date,
                   source_url,try_cast(known_at AS TIMESTAMPTZ) AS known_at,publication_date,from_type,from_id
                   FROM edges WHERE from_type='project' AND from_id=?
                   AND try_cast(known_at AS TIMESTAMPTZ)<=?
                   ORDER BY row_number() OVER(PARTITION BY predicate ORDER BY event_date NULLS LAST,id),
                     CASE predicate WHEN 'PROJECT_HAS_DOCUMENT' THEN 0 ELSE 1 END,event_date NULLS LAST,id LIMIT ?""",
                   [request.project_id,request.as_of,request.limit])
        with duckdb.connect(str(self.warehouse),read_only=True) as db:
            rows.extend(dicts(db, """SELECT edge_id AS id,predicate,e.from_type,e.from_id,e.to_type,e.to_id,
                e.event_date,e.known_at,s.source_url,
                CASE WHEN predicate='LISTED_UNDER_PROJECT' THEN e.event_date::VARCHAR END AS publication_date,
                'publisher_identifier' AS verification_status,e.source_id,e.source_row,s.sha256
                FROM graph.edges e JOIN bronze.sources s USING(source_id)
                WHERE e.to_type='project' AND e.to_id=? AND e.known_at<=? AND e.event_date<=?::DATE
                AND e.predicate IN ('PART_OF_PROJECT','LISTED_UNDER_PROJECT')
                QUALIFY row_number() OVER(PARTITION BY predicate ORDER BY e.event_date,e.edge_id)=1
                ORDER BY e.event_date,e.edge_id""",[request.project_id,request.as_of,request.as_of]))
        return rows

    def contract_project(self, request):
        with duckdb.connect(str(self.warehouse),read_only=True) as db:
            return db.execute("""SELECT project_id FROM silver.contracts
                WHERE contract_id=? AND contract_versions=1 AND known_at<=? AND signing_date<=?::DATE""",
                [request.contract_id,request.as_of,request.as_of]).fetchone()

    def chronology(self, request):
        if request.contract_id:
            with duckdb.connect(str(self.warehouse),read_only=True) as db:
                return dicts(db,"""SELECT 'signature' AS kind,contract_id AS id,signing_date AS event_date,source_id,source_row
                    FROM silver.contracts WHERE contract_id=? AND project_id=? AND contract_versions=1
                    AND known_at<=? AND signing_date<=?::DATE""",
                    [request.contract_id,request.project_id,request.as_of,request.as_of])
        if not request.project_id:
            return []
        with duckdb.connect(str(self.warehouse),read_only=True) as db:
            return dicts(db, """WITH events AS (
                     (SELECT 'notice' kind,notice_id id,source_publication_date event_date,source_id,source_row
                     FROM silver.notices WHERE project_id=? AND known_at<=? AND source_publication_date<=?::DATE
                     ORDER BY source_publication_date,notice_id LIMIT ?)
                     UNION ALL
                     (SELECT 'signature',contract_id,signing_date,source_id,source_row FROM silver.contracts
                     WHERE project_id=? AND known_at<=? AND signing_date<=?::DATE
                     ORDER BY signing_date,contract_id LIMIT ?))
                     SELECT * FROM events ORDER BY event_date,kind,id""",
                     [request.project_id,request.as_of,request.as_of,min(3,request.limit)]*2)

    def investigation(self, request):
        if not request.project_id:
            return [], [], []
        with duckdb.connect(str(self.documents),read_only=True) as db:
            rows=dicts(db,"""SELECT id,unit_id,category,claim_class FROM observations
                WHERE project_id=? AND try_cast(known_at AS TIMESTAMPTZ)<=?
                AND category IN ('anticipated_risk','implementation_bottleneck','reported_delay_cause','intervention','lesson','observed_outcome')
                QUALIFY row_number() OVER(PARTITION BY category ORDER BY report_date DESC,id)=1
                ORDER BY category LIMIT ?""",[request.project_id,request.as_of,request.limit])
            differences=dicts(db,"""SELECT id,metric,classification,left_id,right_id,left_report_date,right_report_date
                FROM comparable_claim_differences WHERE project_id=? AND try_cast(known_at AS TIMESTAMPTZ)<=?
                ORDER BY left_report_date,right_report_date,id LIMIT ?""",
                [request.project_id,request.as_of,min(2,request.limit)])
            design=dicts(db,"""SELECT u.id FROM catalog c JOIN units u USING(version_id)
                WHERE c.kind='PAD' AND list_contains(c.project_ids,?)
                AND try_cast(c.retrieved_at AS TIMESTAMPTZ)<=?
                AND (c.publication_date IS NULL OR try_cast(c.publication_date AS TIMESTAMPTZ)<=?)
                AND u.page IS NOT NULL AND length(u.text)>100
                AND regexp_matches(lower(u.text),'project development objective|procurement arrangements')
                AND regexp_matches(lower(u.text),'procurement|project development objective')
                ORDER BY c.publication_date NULLS LAST,u.page,u.id LIMIT 1""",
                [request.project_id,request.as_of,request.as_of])
            return rows,differences,design

    def prevention(self, request):
        if request.package is None:
            return []
        package=request.package.model_dump()
        package["description"]=" ".join(package[field] for field in
            ("description","method","project_characteristics","risk_information","country"))
        package["region"]=request.region
        package["cutoff"]=request.as_of.isoformat()
        return checklist(self.documents,self.warehouse,package)["advisory_checklist"][:request.limit]

    def twin(self, request):
        return analyze(request.simulation) if request.simulation else None
