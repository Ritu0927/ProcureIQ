# Public snapshot inputs

The [setup command](../procureiq/public_setup.py) consumes 12 projected Parquet files. Each contains selected columns or provenance from a frozen public export. These are transformed inputs, not raw spreadsheets or a database backup. Existing SQL recreates the contract, supplier, project, quality and graph tables locally.

## Attribution and terms

Credit The World Bank and its data providers when reusing the data. Identify your modifications and pass the attribution and applicable terms to downstream recipients. The World Bank does not endorse this adaptation.

| Publisher | Dataset and source | Snapshot |
|---|---|---|
| The World Bank | [Contract Awards in Investment Project Financing, FY2020 onward](https://datacatalog.worldbank.org/search/dataset/0066219/contract-awards-in-investment-project-financing-since-fy-2020) · Finances One DS00005 | 2026-11-26 |
| The World Bank | [Contract Awards in Investment Project Financing, FY2017–FY2019](https://financesone.worldbank.org/d/DS04691) · Finances One | 2026-12-12 |
| The World Bank | [Contract Awards in Investment Project Financing, FY2001–FY2016](https://datacatalog.worldbank.org/search/dataset/0066220/contract-awards-in-investment-project-financing-since-fy-2001-fy-2016) · Finances One DS01004 | 2026-11-26 |
| The World Bank | [Procurement Notice](https://datacatalog.worldbank.org/search/dataset/0037776/procurement-notice) · Finances One DS00979 | 2026-11-26 |
| The World Bank | [World Bank Projects & Operations](https://datacatalog.worldbank.org/search/dataset/0037800/world-bank-projects-operations) · Projects API | 2026-11-26 |

See the [World Bank dataset terms](https://www.worldbank.org/ext/en/legal/terms-conditions/datasets), [Finances One terms](https://financesone.worldbank.org/terms) and [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Respect any third-party exceptions. These terms cover source data. They do not grant a software license or redistribution rights to separate publications.

## What changed

Rows retain their source identifiers and recording order fields. The projection removes unused columns and local filesystem paths, masks email-like text in selected free-text fields, and uses Zstandard-compressed Parquet. Names and narrative descriptions can differ from the original exports. Keep the original source URLs for verification. The complete original byte streams are outside Git.

- **Structured inputs.** The current group includes eight source tables, source metadata and a table manifest. The historical pair captures the additional FY2017–19 awards and their source. Source tables record upstream URLs, retrieval times and original SHA-256 digests. [Checksums](checksums.json) apply to the projected files. [Row counts](source-counts.json) come from the original discovery profile.
- **Document inputs.** [Catalog](catalog.json) and [cohort](cohort.json) identify 24 projects and 159 catalog entries. One source was unavailable at capture. The other 158 files must match their captured hashes. Publisher downloads are subject to [document terms](https://www.worldbank.org/ext/en/legal/terms-conditions/reproduction-and-use). Use the files locally. Do not assume permission to republish them.
- **Evidence.** [Anchor coordinates](anchors.json) bind seven example passages to projects, documents, categories and pages. The setup checks hashes against normalized text and derives the anchors locally. No private reviews, publisher passages or user feedback are included in these coordinates.
- **Evaluation.** [Historical controls](parity.json) contain aggregate values from an earlier operator-recorded comparison. The manifest hash refers to that earlier upload. Setup repeats local SQL checks without contacting the workspace. [Retrieval baseline](retrieval.json) is a recorded experiment. [Replay questions](retrieval-smoke-anchors.json) and the [fictional schedule](twin-input.json) support local regression runs.

The largest individual input is under 18 MiB. No Git LFS client, separate release archive, Databricks credentials or locally supplied database is needed.
