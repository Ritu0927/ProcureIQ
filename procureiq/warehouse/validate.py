"""Release gates and measured warehouse diagnostics."""
from time import perf_counter

from procureiq.warehouse.bronze import SCHEMA


def records(db, sql):
    result = db.execute(sql)
    names = [column[0] for column in result.description]
    return [dict(zip(names, row)) for row in result.fetchall()]


def scalar(db, sql):
    return db.execute(sql).fetchone()[0]


def collect(db):
    checks = {}

    def zero(name, query):
        violations = scalar(db, query)
        checks[name] = violations
        if violations != 0:
            raise ValueError(f"Validation failed: {name} has {violations} violations")

    keys = {
        "silver.projects": "project_id",
        "silver.contracts": "contract_id",
        "silver.contract_suppliers": "contract_id, supplier_id",
        "silver.suppliers": "supplier_id",
        "silver.notices": "notice_id",
        "silver.legacy_contract_awards": "legacy_award_id",
        "silver.countries": "country_key",
        "silver.procurement_categories": "category",
        "silver.procurement_methods": "method",
        "resolution.entity_links": "contract_id, notice_id",
        "resolution.contract_coverage": "contract_id",
        "resolution.notice_coverage": "notice_id",
        "silver.temporal_metadata": "entity_type, entity_id",
        "quality.information_reliability": "entity_type, entity_id",
        "gold.project_procurement_profiles": "project_id",
        "graph.nodes": "node_type, entity_id",
        "graph.edges": "edge_id",
    }
    for table, columns in keys.items():
        zero(f"{table}_unique", f"SELECT count(*) FROM (SELECT {columns} FROM {table} GROUP BY ALL HAVING count(*) > 1)")
        required = columns.split(", ")[:1] if table == "resolution.entity_links" else columns.split(", ")
        null_terms = " OR ".join(f"{column} IS NULL" for column in required)
        zero(f"{table}_non_null", f"SELECT count(*) FROM {table} WHERE {null_terms}")

    for name in SCHEMA:
        zero(f"bronze_{name}_source_rows", f"""SELECT count(*) - count(DISTINCT source_row) FROM bronze.{name}""")
    zero("bronze_current_award_row_reconciliation", """SELECT
        (SELECT count(*) FROM bronze.awards) - (SELECT count(*) FROM silver.contract_suppliers)
        - (SELECT count(*) FROM silver.quarantine)""")
    zero("allocations_parent_contract", """SELECT count(*) FROM silver.contract_suppliers
        ANTI JOIN silver.contracts USING (contract_id)""")
    zero("allocations_parent_supplier", """SELECT count(*) FROM silver.contract_suppliers
        ANTI JOIN silver.suppliers USING (supplier_id)""")
    zero("link_contract_endpoints", """SELECT count(*) FROM resolution.entity_links
        ANTI JOIN silver.contracts USING (contract_id)""")
    zero("link_notice_endpoints", """SELECT count(*) FROM
        (SELECT * FROM resolution.entity_links WHERE notice_id IS NOT NULL)
        ANTI JOIN silver.notices USING (notice_id)""")
    zero("graph_from_endpoints", """SELECT count(*) FROM graph.edges e ANTI JOIN graph.nodes n
        ON e.from_type = n.node_type AND e.from_id = n.entity_id""")
    zero("graph_to_endpoints", """SELECT count(*) FROM graph.edges e ANTI JOIN graph.nodes n
        ON e.to_type = n.node_type AND e.to_id = n.entity_id""")
    zero("graph_provenance", """SELECT count(*) FROM graph.edges ANTI JOIN bronze.sources USING (source_id)""")
    zero("silver_raw_project_count", """SELECT
        (SELECT count(*) FROM bronze.projects) - (SELECT count(*) FROM silver.projects)""")
    zero("silver_raw_notice_count", """SELECT
        (SELECT count(*) FROM bronze.notices) - (SELECT count(*) FROM silver.notices)""")
    zero("silver_legacy_count", """SELECT
        (SELECT count(*) FROM bronze.major_awards) - (SELECT count(*) FROM silver.legacy_contract_awards)""")
    zero("join_contract_project_fanout", """SELECT
        (SELECT count(*) FROM silver.contracts LEFT JOIN silver.projects USING (project_id))
        - (SELECT count(*) FROM silver.contracts)""")
    zero("gold_project_fanout", """SELECT (SELECT count(*) FROM gold.project_procurement_profiles)
        - (SELECT count(*) FROM silver.projects)""")
    zero("contract_coverage_count", """SELECT (SELECT count(*) FROM silver.contracts)
        - (SELECT count(*) FROM resolution.contract_coverage)""")
    zero("candidate_cap", """SELECT count(*) FROM resolution.contract_coverage, audit.link_config
        WHERE retained_candidates > candidates_per_contract OR retained_candidates > generated_candidates""")
    zero("verification_requires_independent_review", """SELECT count(*) FROM resolution.entity_links
        WHERE match_status = 'Verified match' AND
              (verification_status <> 'verified' OR reviewer IS NULL OR evidence_reference IS NULL)""")
    zero("unreviewed_candidate_duration", """SELECT count(*) FROM gold.verified_notice_to_signature
        WHERE reviewed_at IS NULL OR lag_days < 0""")
    zero("retrieval_equals_safe_availability", """SELECT count(*) FROM silver.temporal_metadata
        WHERE known_at IS DISTINCT FROM source_retrieval_at""")
    zero("temporal_cutoff", """SELECT count(*) FROM silver.known_procurement(
        (SELECT min(retrieval_at) - INTERVAL '1 microsecond' FROM bronze.sources))""")
    zero("future_projects_excluded", """SELECT count(*) FROM silver.known_project_identity(
        (SELECT min(retrieval_at) FROM bronze.sources WHERE dataset = 'projects'))
        JOIN silver.projects USING (project_id)
        WHERE event_date > silver.projects.retrieval_at::DATE OR silver.label(status) NOT IN ('active','closed')""")
    zero("quality_scores_range", """SELECT count(*) FROM quality.information_reliability
        WHERE completeness NOT BETWEEN 0 AND 1 OR consistency NOT BETWEEN 0 AND 1
           OR entity_linkage_reliability NOT BETWEEN 0 AND 1 OR source_freshness NOT BETWEEN 0 AND 1
           OR overall_information_reliability NOT BETWEEN 0 AND 1""")

    financial = records(db, """
        WITH raw AS (
            SELECT sum(try_cast("Supplier Contract Amount (USD)" AS DECIMAL(30,6))) AS raw_parsed_usd
            FROM bronze.awards
        ), allocation AS (
            SELECT sum(amount_usd) AS allocation_usd,
                   count(*) FILTER (WHERE amount_state = 'zero') AS zero_allocation_rows,
                   count(*) FILTER (WHERE amount_state = 'invalid') AS invalid_allocation_rows
            FROM silver.contract_suppliers
        ), quarantine AS (
            SELECT coalesce(sum(try_cast(b."Supplier Contract Amount (USD)" AS DECIMAL(30,6))), 0) AS quarantine_usd
            FROM bronze.awards b JOIN silver.quarantine q USING (source_id, source_row)
        ), contract AS (
            SELECT sum(published_allocation_sum_usd) AS all_contract_allocation_usd,
                   sum(eligible_reported_amount_usd) AS eligible_usd,
                   coalesce(sum(published_allocation_sum_usd) FILTER (WHERE eligible_reported_amount_usd IS NULL),0) AS held_usd
            FROM silver.contracts
        ), gold AS (
            SELECT (SELECT sum(reported_share_usd) FROM gold.supplier_allocation_shares) AS gold_supplier_usd,
                   (SELECT sum(eligible_reported_amount_usd) FROM gold.current_contracts) AS gold_contract_usd
        )
        SELECT *, raw_parsed_usd - allocation_usd - quarantine_usd AS raw_delta_usd,
               allocation_usd - all_contract_allocation_usd AS rollup_delta_usd,
               all_contract_allocation_usd - eligible_usd - held_usd AS disposition_delta_usd,
               gold_contract_usd - gold_supplier_usd AS gold_delta_usd
        FROM raw, allocation, quarantine, contract, gold
    """)[0]
    for metric in ("raw_delta_usd", "rollup_delta_usd", "disposition_delta_usd", "gold_delta_usd"):
        if financial[metric] != 0:
            raise ValueError(f"Financial reconciliation failed: {metric}={financial[metric]}")
        checks[metric] = 0

    table_names = records(db, """SELECT table_schema, table_name FROM information_schema.tables
        WHERE table_schema IN ('bronze','silver','resolution','quality','gold','graph') ORDER BY ALL""")
    counts = {}
    for item in table_names:
        name = f"{item['table_schema']}.{item['table_name']}"
        counts[name] = scalar(db, f"SELECT count(*) FROM {name}")

    query_times = {}
    for name, sql in {
        "annual_awards": "SELECT signing_year, sum(eligible_reported_amount_usd) FROM gold.current_contracts GROUP BY 1",
        "project_profile": "SELECT * FROM gold.project_procurement_profiles WHERE project_id = 'P178694'",
        "supplier_concentration": "SELECT * FROM gold.supplier_concentration ORDER BY signing_year",
        "candidate_status": "SELECT match_status, count(*) FROM resolution.entity_links GROUP BY 1",
    }.items():
        samples = []
        for _ in range(5):
            start = perf_counter()
            db.execute(sql).fetchall()
            samples.append(round((perf_counter() - start) * 1000, 3))
        query_times[name] = {"first_ms": samples[0], "repeat_ms": samples[1:], "median_repeat_ms":
                             round(sum(sorted(samples[1:])[1:3]) / 2, 3)}

    return {
        "table_counts": counts, "release_checks": checks, "financial_reconciliation": financial,
        "allocation_disposition": records(db, """SELECT allocation_status, count(*) AS contracts,
            sum(published_allocation_sum_usd) AS reported_usd FROM silver.contracts GROUP BY 1 ORDER BY 1"""),
        "identifier_scope": records(db, """SELECT
            (SELECT count(*) FROM silver.contracts WHERE project_count > 1) AS current_numbers_spanning_projects,
            (SELECT count(*) FROM silver.contracts c JOIN silver.legacy_contract_awards l USING (contract_number_raw)) AS cross_export_number_overlap,
            (SELECT count(*) FROM silver.suppliers WHERE observed_name_count > 1) AS supplier_ids_with_multiple_names""")[0],
        "project_joins": records(db, """
            SELECT 'contracts' AS entity, count(*) AS total, count(p.project_id) AS linked
            FROM silver.contracts c LEFT JOIN silver.projects p USING (project_id)
            UNION ALL SELECT 'notices', count(*), count(p.project_id)
            FROM silver.notices n LEFT JOIN silver.projects p USING (project_id)
            UNION ALL SELECT 'legacy_awards', count(*), count(p.project_id)
            FROM silver.legacy_contract_awards a LEFT JOIN silver.projects p USING (project_id)
        """),
        "link_coverage": records(db, "SELECT * FROM gold.entity_resolution_coverage ORDER BY entity_type, match_status"),
        "candidate_methods": records(db, """SELECT matching_method, count(*) AS pairs
            FROM resolution.candidates GROUP BY 1 ORDER BY 1"""),
        "candidate_status": records(db, """SELECT match_status, count(*) AS rows
            FROM resolution.entity_links GROUP BY 1 ORDER BY 1"""),
        "candidate_phases": records(db, """SELECT notice_phase, count(*) AS pairs FROM resolution.entity_links
            WHERE notice_id IS NOT NULL GROUP BY 1 ORDER BY 1"""),
        "manual_review": records(db, """SELECT review_stratum, count(DISTINCT contract_id) AS contracts, count(*) AS rows
            FROM resolution.manual_review GROUP BY 1 ORDER BY 1"""),
        "quality_issues": records(db, """SELECT entity_type, rule_id, count(*) AS issues
            FROM quality.issues GROUP BY 1,2 ORDER BY 1,2"""),
        "quality_measures": records(db, "SELECT * FROM gold.data_quality_monitoring ORDER BY entity_type"),
        "graph_edges": records(db, "SELECT predicate, count(*) AS edges FROM graph.edges GROUP BY 1 ORDER BY 1"),
        "query_performance": query_times,
    }
