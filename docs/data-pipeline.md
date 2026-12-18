# From source rows to eligible awards

Sources are the World Bank's public data and document repositories. See the [structured manifest](../procureiq/sources.json) and [document manifest](../procureiq/documents/sources.json). Attribution belongs to the World Bank and the credited source publishers. Check [dataset terms](https://www.worldbank.org/ext/en/legal/terms-conditions/datasets) and [document reproduction terms](https://www.worldbank.org/ext/en/legal/terms-conditions/reproduction-and-use) for each item. Access alone does not establish redistribution rights.

| Source | Snapshot | Signing interval | Contracts | Eligible | Eligible USD |
|---|---|---|---:|---:|---:|
| DS04691 | 2026-12-12 | 2016-07-01 to 2019-06-30 | 61,332 | 60,929 | 41,266,849,220.01 |
| DS00005 | 2026-11-26 | 2019-07-01 to 2026-11-23 | 287,003 | 285,181 | 134,303,597,682.27 |
| Combined | Two snapshots | Non-overlapping periods | 348,335 | 346,110 | 175,570,446,902.28 |

The historical release became known on December 13. Signing, source publication, retrieval and system availability are different dates. Legacy prior-reviewed records can appear in a project investigation and stay outside this total.

1. **Capture.** Retain raw exports unchanged with retrieval metadata, schema and content hashes. Keep identifiers as strings.
2. **Normalize.** Bronze preserves source rows. Silver reconciles dates, country keys, categories, original amounts and supplier allocations. Check identifier multiplicity and conflicting values before aggregation.
3. **Reconcile.** Gold exposes contract-level measures with financial holds. The 363,339 supplier allocation rows have a different grain. Joining them back before summing contract values would repeat some awards. Test distinct IDs and component sums independently.
4. **Refresh.** Build a separate release and compare control totals and known dates before switching inputs. Parquet supports offline exchange. Local DuckDB serves the audited view. The [H2 builder](../procureiq/historical/build.py) prepares a separate transfer package for Databricks parity work. No live cloud run was performed during this review.

Run in the historical release's `historical.duckdb` read-only.

```sql
SELECT count(*) AS rows_seen, count(DISTINCT contract_id) AS contracts,
       count(DISTINCT project_id) AS projects,
       sum(eligible_reported_amount_usd) AS eligible_usd
FROM gold.combined_step_awards;
```

For geography, map each distinct `country_key` through [geography](../procureiq/geography.py), retain entries whose kind is `country` and count distinct canonical keys. This excludes aggregates.

Run separately against `documents.duckdb`.

```sql
SELECT count(*), count(DISTINCT sha256), count(DISTINCT version_id) FROM catalog;
SELECT count(*) FROM pages;
SELECT count(*), count(DISTINCT project_id) FROM project_documents;
```

Expected counts are 159 / 158 / 158, 4,823 and 150 / 24. A document can be associated with multiple projects. An identical artifact need not represent a new version.

## Reproduction boundary

The [fictional builder](../demo/build.py) creates a self-contained warehouse, document database and keyword index under `data/demo`. It does not access the real award releases. The same FastAPI routes and React components consume both sets of records. The synthetic dataset has no historical STEP release or independent passage reviews. Its numbers cannot reproduce the portfolio benchmark.

For the full local workflow, prepare a separate environment with `requirements-web.txt` for offline processing. The following order describes release dependencies. A fresh download will have different dates and hashes.

1. Use the [ingestion CLI](../procureiq/ingest.py) to capture an immutable snapshot. Verify file hashes before passing the snapshot and destination to the [warehouse builder](../procureiq/warehouse/__main__.py). The runtime resolves the warehouse ID from `reports/phase3-metrics.json`.
2. Prepare the historical DS04691 source and manifest in `data/historical/h1/snapshot`. The [historical builder](../procureiq/historical/build.py) checks the original frozen warehouse digest. The full runtime requires the corresponding release, validation and [parity record](../procureiq/award_scope.py). Do not fabricate confirmations for fresh data.
3. Run [document ingestion](../procureiq/documents/ingest.py) against the warehouse. The matching release under `data/documents/releases` needs the document store, keyword index and the release ID in `reports/phase4/phase4-metrics.json`. The full retriever also reads `data/models/e5` and `data/phase5b/corrected-focused.npz`. Vectors must match the release's chunk IDs.
4. The comparison and diagnostics routes use phase 5B and phase 7 artifacts. Independently prepared source checks can be supplied in `data/reviewed/reviewed-passages.json`. The distributed placeholder contains no passages. Preserve original project, document, page and category references and recheck each anchor against its source.

The [earlier evaluation manifest](evaluation-provenance.json) describes the current-only edition. Its 28,270 catalog projects and 287,003 contracts use different denominators from the combined signed-award cohort. The historical source adds 61,332 contracts.
