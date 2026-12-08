"""Scalar queries shared by the DuckDB export and Databricks release gate."""


def metric_queries(schemas):
    s, g, i = (schemas[key] for key in ("silver","gold","intelligence"))
    return {
        "projects": f"SELECT count(DISTINCT project_id) FROM {s}.projects",
        "contracts": f"SELECT count(DISTINCT contract_id) FROM {s}.contracts",
        "allocations": f"SELECT count(*) FROM {s}.contract_suppliers",
        "suppliers": f"SELECT count(*) FROM {s}.suppliers",
        "notices": f"SELECT count(*) FROM {s}.notices",
        "legacy_awards": f"SELECT count(*) FROM {s}.legacy_contract_awards",
        "contract_project_join": f"""SELECT count(*) FROM {s}.contracts c WHERE EXISTS
             (SELECT 1 FROM {s}.projects p WHERE c.project_id=p.project_id)""",
        "notice_project_join": f"""SELECT count(*) FROM {s}.notices n WHERE EXISTS
             (SELECT 1 FROM {s}.projects p WHERE n.project_id=p.project_id)""",
        "contract_null_value": f"SELECT count(*) FROM {s}.contracts WHERE eligible_reported_amount_usd IS NULL",
        "contract_null_method": f"SELECT count(*) FROM {s}.contracts WHERE method IS NULL",
        "contract_null_signing_date": f"SELECT count(*) FROM {s}.contracts WHERE signing_date IS NULL",
        "notice_null_project": f"SELECT count(*) FROM {s}.notices WHERE project_id IS NULL",
        "notice_null_deadline": f"SELECT count(*) FROM {s}.notices WHERE deadline IS NULL",
        "notice_inversions": f"SELECT count(*) FROM {s}.notices WHERE deadline < source_publication_date",
        "held_contracts": f"SELECT count(*) FROM {g}.current_contracts WHERE eligible_reported_amount_usd IS NULL",
        "eligible_usd": f"SELECT sum(eligible_reported_amount_usd) FROM {g}.current_contracts",
        "including_held_published_usd": f"""SELECT sum(c.published_allocation_sum_usd) FROM {s}.contracts c
                              JOIN {g}.current_contracts g USING (contract_id)""",
        "eligible_allocation_usd": f"""SELECT sum(a.amount_usd) FROM {s}.contract_suppliers a
                    JOIN {g}.current_contracts g USING(contract_id) WHERE g.eligible_reported_amount_usd IS NOT NULL""",
        "high_confidence_candidates": f"""SELECT count(*) FROM {i}.resolution_entity_links
                            WHERE match_status='High-confidence candidate' AND verification_status='unreviewed'""",
        "verified_links": f"SELECT count(*) FROM {i}.resolution_entity_links WHERE match_status='Verified match'",
        "unverified_links": f"SELECT count(*) FROM {i}.resolution_entity_links WHERE verification_status='unreviewed'",
        "blocking_misses": f"""SELECT count(*) FROM {i}.explicit_reference_candidates
                       WHERE lower(retained_by_phase3)='false'""",
        "quality_issue_flags": f"SELECT count(*) FROM {i}.quality_issues",
        "graph_nodes": f"SELECT count(*) FROM {i}.graph_nodes",
        "graph_edges": f"SELECT count(*) FROM {i}.graph_edges",
        "document_nodes": f"SELECT count(*) FROM {i}.doc_nodes",
        "document_edges": f"SELECT count(*) FROM {i}.doc_edges",
        "evidence_units": f"SELECT count(*) FROM {i}.doc_units",
        "evidence_observations": f"SELECT count(*) FROM {i}.doc_observations",
        "benchmark_2024_count": f"""SELECT sum(signed_contract_count) FROM {g}.contract_award_benchmarks
                               WHERE signing_year=2024 AND all_regions=1 AND all_countries=1
                               AND all_categories=1 AND all_methods=1""",
        "notice_2025_eca": f"""SELECT sum(notice_count) FROM {g}.notice_trends WHERE region='europe and central asia'
                               AND year(publication_month)=2025""",
    }


def quality_checks(schemas):
    b,s,g,i=(schemas[key] for key in ("bronze","silver","gold","intelligence"))
    queries={}
    keys={
        f"{s}.projects":("project_id",),f"{s}.contracts":("contract_id",),
        f"{s}.suppliers":("supplier_id",),f"{s}.contract_suppliers":("contract_id","supplier_id"),
        f"{s}.notices":("notice_id",),f"{s}.legacy_contract_awards":("legacy_award_id",),
        f"{g}.project_procurement_profiles":("project_id",),
        f"{i}.resolution_entity_links":("contract_id","notice_id"),
        f"{i}.quality_information_reliability":("entity_type","entity_id"),
    }
    for table,columns in keys.items():
        name=table.split(".")[-1]
        group=", ".join(columns)
        queries[f"{name}_duplicates"]=(f"SELECT count(*) FROM (SELECT {group} FROM {table} GROUP BY {group} HAVING count(*)>1) v")
        required=columns[:1] if name=="resolution_entity_links" else columns
        nulls=" OR ".join(f"{c} IS NULL" for c in required)
        queries[f"{name}_missing_key"]=f"SELECT count(*) FROM {table} WHERE {nulls}"
    for table,endpoint,target in (("contract_suppliers","contract_id","contracts"),
                                  ("contract_suppliers","supplier_id","suppliers")):
        queries[f"{table}_{endpoint}_orphan"] = (f"SELECT count(*) FROM {s}.{table} a LEFT ANTI JOIN "
                                                  f"{s}.{target} b ON a.{endpoint}=b.{endpoint}")
    queries.update({
        "unsupported_verified_links":f"""SELECT count(*) FROM {i}.resolution_entity_links WHERE match_status='Verified match'
                          AND (verification_status<>'verified' OR reviewer IS NULL OR evidence_reference IS NULL)""",
        "native_award_allocation_disagreement":f"""SELECT count(*) FROM {s}.native_award_allocations a
             FULL JOIN {s}.contract_suppliers b ON a.source_id=b.source_id AND a.source_row=b.source_row
             WHERE a.source_row IS NULL OR b.source_row IS NULL OR a.contract_id IS DISTINCT FROM b.contract_id OR a.supplier_id IS DISTINCT FROM b.supplier_id
             OR a.amount_usd IS DISTINCT FROM b.amount_usd""",
        "native_notice_disagreement":f"""SELECT count(*) FROM {s}.native_notice_keys a
             FULL JOIN {s}.notices b ON a.source_id=b.source_id AND a.source_row=b.source_row
             WHERE a.source_row IS NULL OR b.source_row IS NULL OR a.notice_id IS DISTINCT FROM b.notice_id OR a.project_id IS DISTINCT FROM b.project_id
               OR a.deadline IS DISTINCT FROM b.deadline
               OR a.source_publication_date IS DISTINCT FROM b.source_publication_date""",
        "native_project_disagreement":f"""SELECT count(*) FROM {s}.native_project_keys a
             FULL JOIN {s}.projects b ON a.source_id=b.source_id AND a.source_row=b.source_row
             WHERE a.source_row IS NULL OR b.source_row IS NULL OR a.project_id IS DISTINCT FROM b.project_id""",
        "native_allocation_disposition_disagreement":f"""SELECT count(*) FROM {s}.native_allocation_disposition a
             JOIN {s}.contracts b USING(contract_id) WHERE a.allocation_status IS DISTINCT FROM b.allocation_status
               OR a.eligible_reported_amount_usd IS DISTINCT FROM b.eligible_reported_amount_usd
               OR a.published_allocation_sum_usd IS DISTINCT FROM b.published_allocation_sum_usd""",
        "source_freshness_unavailable":f"SELECT count(*) FROM {b}.sources WHERE retrieval_at IS NULL",
        "information_score_out_of_range":f"""SELECT count(*) FROM {i}.quality_information_reliability
              WHERE completeness NOT BETWEEN 0 AND 1 OR consistency NOT BETWEEN 0 AND 1
                 OR entity_linkage_reliability NOT BETWEEN 0 AND 1 OR source_freshness NOT BETWEEN 0 AND 1
                 OR overall_information_reliability NOT BETWEEN 0 AND 1""",
        "published_allocation_reconciliation":f"""SELECT abs(
               (SELECT sum(eligible_reported_amount_usd) FROM {g}.current_contracts)
               -(SELECT sum(reported_share_usd) FROM {g}.supplier_allocation_shares))""",
    })
    return queries
