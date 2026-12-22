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

The [public quick start](../README.md#12-getting-started) uses [projected source inputs](../public_snapshot/README.md). Run it in a fresh checkout. In this workflow, Bronze materializes local tables from those Parquet columns. This avoids embedding machine-specific Parquet paths in DuckDB views. The original ingestion scripts remain available for new research releases.

| Local output | What creates it |
|---|---|
| `data/warehouse/releases/public-v1/procureiq.duckdb` | Current SQL stages, linkage, quality checks and structured evidence graph |
| `data/historical/h2/releases/<id>/historical.duckdb` | Historical transformations, combined award views and 35 comparisons against the recorded H2 controls |
| `data/documents/blobs` and `parsed` | Publisher downloads, SHA-256 verification, native extraction, RapidOCR and two targeted plan table repairs |
| `data/documents/releases/<id>/documents.duckdb` | Pages, evidence units, claims, plan facts, graph nodes and edges |
| `keywords.sqlite` and `vectors.npz` in that release | SQLite FTS5 index and the original focused embedding selection |
| `data/models/e5` and `data/phase5b/corrected-focused.npz` | Pinned ONNX assets and corrected 384-dimensional E5 vectors |
| `reports/` | Release pointers, local validation and comparison outputs |

The [retriever](../procureiq/copilot/retrieval.py) constructs a FAISS inner-product index in memory for each eligible subset. There is no standalone FAISS file to download. The local graph tables and lexical index are regenerated. OCR warnings and empty pages remain visible in the extraction metrics. Document retrieval depends on publisher availability, the operating system and parser versions. Changed or missing source bytes stop the build. Preserve the original files and prepare a separately validated release if sources change.

The [optional fixture](../demo/build.py) writes fictional records under `data/demo`. Keep this in a separate checkout. The original offline model comparisons, source exports, private review state and Databricks transfer packages are outside the public setup.

The [earlier evaluation manifest](evaluation-provenance.json) describes the current-only edition. Its 28,270 catalog projects and 287,003 contracts use different denominators from the combined signed-award cohort. The historical source adds 61,332 contracts.
