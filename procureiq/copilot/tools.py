"""Bounded local procurement tools. SQL text comes only from fixed templates."""
from datetime import timezone
from pathlib import Path
import json
import os

import duckdb

from procureiq import award_scope as history

from procureiq.documents.workbench import comparisons, dicts
from procureiq.sectors import predicate as sector_predicate
from procureiq.geography import group_label, predicate, region_group
from procureiq.intelligence.schedule import analyze
from procureiq.feasibility.prevention import checklist

GROUPS = {"total": "'All matching records'", "year": "signing_year::VARCHAR",
          "region": region_group("region"), "country": group_label("country_key"), "category": "category", "method": "method"}
NOTICE_GROUPS = {**GROUPS, "year":"year(publication_month)::VARCHAR"}


class ProcurementTools:
    def __init__(self, warehouse, documents, retriever, analytics_backend=None, historical=None):
        self.warehouse = warehouse
        self.documents = documents
        self.retriever = retriever
        self.analytics_backend = analytics_backend
        self.historical = historical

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
                   Retriever(release,root/"data/models/e5",None if demo and not index.exists() else index),
                   backend,None if demo else history.release_path(root))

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
        if self.historical and request.metric == "notices" and (request.group_by in {"review_type","fiscal_year"} or request.fiscal_year or request.start or request.end or request.review_type):
            return []
        if self.historical and request.metric in {"awards","suppliers","projects_with_awards"}:
            return self.step_analytics(request)
        if self.historical and request.metric == "supplier_concentration" and request.award_series != "current_step":
            return []
        filters = [request.project_id,request.region,request.category,request.method,request.country_key,request.year]
        geography_filter, geography_params = predicate("country_key", request.country_key)
        connection = (self.analytics_backend.connection() if self.analytics_backend else
                      duckdb.connect(str(self.warehouse),read_only=True))
        with connection as db:
            sector_filter, sector_params = sector_predicate(db, "geographic_record.project_id", request.sector, request.subsector)
            if request.metric=="supplier_concentration":
                if request.start or request.end or request.review_type or request.fiscal_year or any(filters[:-1]) or request.sector or request.subsector or request.group_by not in {"total","year"}:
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
                    return dicts(db, f"""SELECT project_id cohort,count(*) notice_count,
                                min(source_publication_date) first_publication,max(source_publication_date) last_publication
                                FROM silver.notices geographic_record WHERE project_id=? AND known_at<=? AND source_publication_date<=?::DATE
                                AND (? IS NULL OR year(source_publication_date)=?)
                                AND (? IS NULL OR region=lower(?)) AND (? IS NULL OR category=lower(?))
                                AND (? IS NULL OR method=lower(?)) AND {geography_filter} AND {sector_filter}
                                GROUP BY project_id""",
                        [request.project_id,request.as_of,request.as_of,request.year,request.year,
                         request.region,request.region,request.category,request.category,request.method,request.method,
                         *geography_params,*sector_params])
                if request.sector or request.subsector:
                    group = {**NOTICE_GROUPS, "year": "CAST(year(source_publication_date) AS VARCHAR)"}[request.group_by]
                    return dicts(db, f"""SELECT {group} cohort,count(*) notice_count,
                                min(date_trunc('month',source_publication_date)) first_month,
                                max(date_trunc('month',source_publication_date)) last_month
                                FROM silver.notices geographic_record
                                WHERE known_at<=? AND source_publication_date<=?::DATE
                                AND (? IS NULL OR region=lower(?)) AND (? IS NULL OR category=lower(?))
                                AND (? IS NULL OR method=lower(?)) AND {geography_filter}
                                AND {sector_filter} AND (? IS NULL OR year(source_publication_date)=?)
                                GROUP BY 1 ORDER BY notice_count DESC,cohort LIMIT ?""",
                                 [request.as_of,request.as_of]+[item for value in filters[1:4] for item in (value,value)] +
                                 geography_params + sector_params + [request.year,request.year,request.limit])
                group=NOTICE_GROUPS[request.group_by]
                return dicts(db, f"""SELECT {group} cohort,sum(notice_count) notice_count,
                            min(publication_month) first_month,max(publication_month) last_month
                            FROM gold.notice_trends
                            WHERE (? IS NULL OR region=lower(?)) AND (? IS NULL OR category=lower(?))
                            AND (? IS NULL OR method=lower(?)) AND {geography_filter}
                            AND (? IS NULL OR year(publication_month)=?) GROUP BY 1
                            ORDER BY notice_count DESC,cohort LIMIT ?""",
                             [item for value in filters[1:4] for item in (value,value)] +
                             geography_params + [request.year,request.year,request.limit])
            if not self.snapshot_available(db,request,"awards"):
                return []
            group=GROUPS[request.group_by]
            return dicts(db, f"""SELECT {group} cohort,currency,count(*) signed_contract_count,
                        count(eligible_reported_amount_usd) eligible_amount_count,
                        sum(eligible_reported_amount_usd) eligible_reported_amount_usd,
                        min(signing_date) first_signature,max(signing_date) last_signature
                        FROM gold.current_contracts geographic_record WHERE known_at<=? AND signing_date<=?::DATE
                        AND (? IS NULL OR project_id=?) AND (? IS NULL OR region=lower(?))
                        AND (? IS NULL OR category=lower(?)) AND (? IS NULL OR method=lower(?))
                        AND {geography_filter} AND {sector_filter} AND (? IS NULL OR signing_year=?)
                        GROUP BY 1,2 ORDER BY signed_contract_count DESC,cohort,currency LIMIT ?""",
                         [request.as_of,request.as_of]+[item for value in filters[:4] for item in (value,value)] +
                         geography_params + sector_params + [request.year,request.year,request.limit])

    def step_analytics(self, request, *, benchmark=False):
        from procureiq.api.read import Filters, award_source, scoped_supplier_count
        from procureiq.copilot.evidence import source_url

        filters = Filters(award_series=request.award_series, region=request.region, category=request.category,
                          method=request.method, country=request.country_key, sector=request.sector,
                          subsector=request.subsector, project_id=request.project_id, start=request.start,
                          end=request.end, review_type=request.review_type)
        metadata = history.sources(self, request.award_series)
        if not metadata or any(row["retrieval_at"] > request.as_of for row in metadata):
            return []
        with history.connection(self) as db:
            source, params = award_source(db, filters, as_of=request.as_of, year=request.year, fiscal_year=request.fiscal_year)
            if request.metric == "suppliers":
                if request.award_series == "all_step" or request.group_by != "total":
                    return []
                rows = [{"cohort": "All matching records",
                         "unique_supplier_count": scoped_supplier_count(db, request.award_series, source, params)}]
            else:
                group = {**GROUPS, "review_type": "c.review_type", "fiscal_year": "CAST(reported_fiscal_year AS VARCHAR)"}[request.group_by]
                benchmark_fields = (", MIN(eligible_reported_amount_usd) AS min_eligible_usd,"
                    " CAST(AVG(eligible_reported_amount_usd) AS DECIMAL(30,2)) AS mean_eligible_usd,"
                    " MAX(eligible_reported_amount_usd) AS max_eligible_usd,"
                    " CAST(quantile_cont(eligible_reported_amount_usd, 0.5) AS DECIMAL(30,2)) AS median_usd") if benchmark else ""
                project_field = ", COUNT(DISTINCT project_id) AS covered_project_count" if request.metric=="projects_with_awards" else ""
                rows = dicts(db, f"""SELECT {group} cohort, currency, COUNT(*) signed_contract_count,
                          COUNT(eligible_reported_amount_usd) eligible_amount_count,
                          SUM(eligible_reported_amount_usd) eligible_reported_amount_usd,
                          MIN(signing_date) first_signature, MAX(signing_date) last_signature
                          {benchmark_fields} {project_field} {source} GROUP BY 1,2
                          ORDER BY signed_contract_count DESC,cohort,currency LIMIT ?""", [*params, request.limit])
        return [dict(row, award_series=history.LABELS[request.award_series],
                     source_datasets=list(history.SERIES[request.award_series]),
                     source_references=[{"dataset": item["dataset"], "url": source_url(item["source_url"]),
                                         "sha256": item["sha256"]} for item in metadata if source_url(item["source_url"])]) for row in rows]

    def project_approvals(self, request):
        """Board approval cohorts are project records, with no join to signed awards."""
        fiscal = "year(p.event_date) + CASE WHEN month(p.event_date)>=7 THEN 1 ELSE 0 END"
        groups = {"total": "'All matching records'", "year":"CAST(year(p.event_date) AS VARCHAR)",
                  "fiscal_year":f"CAST(({fiscal}) AS VARCHAR)", "region":region_group("p.region"),
                  "country":group_label("p.country_key")}
        filters,params=predicate("p.country_key",request.country_key)
        with duckdb.connect(str(self.warehouse),read_only=True) as db:
            sectors,sector_params=sector_predicate(db,"p.project_id",request.sector,request.subsector)
            return dicts(db,f"""SELECT {groups[request.group_by]} cohort,COUNT(DISTINCT p.project_id) approved_project_count
                FROM silver.projects p WHERE p.known_at<=? AND p.event_date<=?::DATE
                AND (? IS NULL OR year(p.event_date)=?) AND (? IS NULL OR ({fiscal})=?)
                AND (? IS NULL OR p.region=lower(?)) AND (? IS NULL OR p.project_id=?)
                AND {filters} AND {sectors} GROUP BY 1 ORDER BY approved_project_count DESC,cohort LIMIT ?""",
                [request.as_of,request.as_of,request.year,request.year,request.fiscal_year,request.fiscal_year,
                 request.region,request.region,request.project_id,request.project_id,*params,*sector_params,request.limit])

    def quality(self, request):
        with duckdb.connect(str(self.warehouse),read_only=True) as db:
            if not self.snapshot_available(db,request):
                return []
            contract_geography, geography_args = predicate("c.country_key", request.country_key)
            issue_sector, issue_sector_args = sector_predicate(db, "c.project_id", request.sector, request.subsector)
            issues = dicts(db, f"""SELECT q.rule_id,q.dimension,q.recommendation,count(*) issue_rows,
                       count(DISTINCT q.entity_id) affected_contracts,max(s.retrieval_at) source_retrieved_at
                       FROM quality.issues q JOIN silver.contracts c ON q.entity_id=c.contract_id
                       JOIN bronze.sources s ON s.source_id=q.source_id
                       WHERE q.entity_type='contract' AND (? IS NULL OR c.project_id=?)
                       AND (? IS NULL OR c.region=lower(?)) AND {contract_geography} AND {issue_sector}
                       GROUP BY 1,2,3 ORDER BY issue_rows DESC,q.rule_id LIMIT ?""",
                        [request.project_id,request.project_id,request.region,request.region,*geography_args,*issue_sector_args,request.limit])

            reliability_geography, geography_args = predicate("country_key", request.country_key)
            reliability_sector, reliability_sector_args = sector_predicate(db, "g.project_id", request.sector, request.subsector)
            reliability = dicts(db, f"""SELECT count(*) AS contract_coverage,
                avg(CAST(completeness AS DECIMAL(24,15))) AS mean_completeness, avg(CAST(consistency AS DECIMAL(24,15))) AS mean_consistency,
                avg(CAST(entity_linkage_reliability AS DECIMAL(24,15))) AS mean_linkage_reliability,
                avg(CAST(overall_information_reliability AS DECIMAL(24,15))) AS mean_information_reliability,
                (SELECT max(retrieval_at) FROM bronze.sources WHERE dataset='awards') AS source_retrieved_at
                FROM gold.current_contracts g WHERE (? IS NULL OR project_id=?)
                AND (? IS NULL OR region=lower(?)) AND {reliability_geography} AND {reliability_sector}""",
                [request.project_id, request.project_id, request.region, request.region, *geography_args, *reliability_sector_args])
            return reliability + issues if reliability[0]["contract_coverage"] else []

    def benchmark(self,request):
        # These grouping sets intentionally exclude notice-to-signature estimates.
        if request.project_id:
            return comparisons(self.documents,self.warehouse,request.project_id,
                               request.as_of.isoformat())["comparisons"][:request.limit]
        if self.historical:
            return self.step_analytics(request, benchmark=True)
        if any(value is not None for value in (request.region,request.country_key,request.method,request.sector,request.subsector)):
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
        if self.historical:
            with history.connection(self, remote=False) as db:
                parents = db.execute("""SELECT DISTINCT project_id FROM (
                    SELECT contract_id AS id, project_id, known_at, signing_date FROM history.gold.combined_step_awards
                    UNION ALL SELECT legacy_award_id,project_id,known_at,signing_date FROM history.gold.legacy_prior_review_awards
                    ) signed WHERE id=? AND known_at<=? AND signing_date<=?::DATE LIMIT 2""",
                    [request.contract_id,request.as_of,request.as_of]).fetchall()
                return parents[0] if len(parents) == 1 else None
        with duckdb.connect(str(self.warehouse),read_only=True) as db:
            return db.execute("""SELECT project_id FROM silver.contracts
                WHERE contract_id=? AND contract_versions=1 AND known_at<=? AND signing_date<=?::DATE""",
                [request.contract_id,request.as_of,request.as_of]).fetchone()

    def chronology(self, request):
        if self.historical and request.project_id:
            with history.connection(self, remote=False) as db:
                signed = dicts(db, """SELECT 'signature' kind,id,event_date,source_id,source_row,award_series,
                      source_url,retrieval_at,sha256 FROM (
                    SELECT x.source_award_id AS id,x.signing_date AS event_date,x.source_id,x.source_row,x.award_series,
                           coalesce(h.source_url,s.source_url) source_url,
                           coalesce(h.retrieval_at,s.retrieval_at) retrieval_at,coalesce(h.sha256,s.sha256) sha256
                    FROM history.gold.contract_search x
                    LEFT JOIN history.bronze.sources h ON h.source_id=x.source_id
                    LEFT JOIN bronze.sources s ON s.source_id=x.source_id
                    WHERE x.project_id=? AND (? IS NULL OR x.source_award_id=?) AND x.signing_date<=?::DATE
                    ) known WHERE retrieval_at<=? QUALIFY row_number()
                        OVER(PARTITION BY award_series ORDER BY event_date,id,source_row)<=?
                    ORDER BY event_date,id,source_row""",
                    [request.project_id,request.contract_id,request.contract_id,request.as_of,request.as_of,
                     min(3,request.limit)])
                if request.contract_id:
                    return signed
                notices = dicts(db, """SELECT 'notice' kind,notice_id id,source_publication_date event_date,source_id,source_row
                    FROM silver.notices WHERE project_id=? AND known_at<=? AND source_publication_date<=?::DATE
                    ORDER BY source_publication_date,notice_id LIMIT ?""",
                    [request.project_id,request.as_of,request.as_of,min(3,request.limit)])
                return sorted(signed + notices, key=lambda row: (row["event_date"],row["kind"],row["id"]))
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
            # A blank plan template can trigger "risk" solely in its column heading.
            # Exclude that match before selecting the latest observation per topic.
            rows=dicts(db,r"""SELECT id,unit_id,category,claim_class FROM observations
                WHERE project_id=? AND try_cast(known_at AS TIMESTAMPTZ)<=?
                AND category IN ('anticipated_risk','implementation_bottleneck','reported_delay_cause','intervention','lesson','observed_outcome')
                AND NOT (category='anticipated_risk' AND source_kind='PLAN'
                    AND regexp_matches(passage, 'High\s+SEA/SH\s+Risk\s*\|', 'i')
                    AND NOT regexp_matches(regexp_replace(passage, 'High\s+SEA/SH\s+Risk\s*\|', '', 'gi'),
                                           '\b(risk|challenge)', 'i'))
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
