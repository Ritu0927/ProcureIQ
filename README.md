# ProcureIQ
### Evidence-Grounded AI for Public Procurement Intelligence

![Python](https://img.shields.io/badge/Python-3.13-326792) ![FastAPI](https://img.shields.io/badge/API-FastAPI-087F75) ![DuckDB](https://img.shields.io/badge/SQL-DuckDB-414141) ![Next.js](https://img.shields.io/badge/Next.js-TypeScript-23518C) ![Retrieval](https://img.shields.io/badge/Retrieval-BM25%20%2B%20E5-43618B)

A signed contract tells you who won and how much was awarded. A project report may explain why the tender took longer than planned. I built ProcureIQ to connect those records, check explanations against original pages and test how a similar delay could affect a new schedule.

![Portfolio Overview with signing dates, eligible value and award distribution](docs/assets/portfolio.png)

**[Explore the workflows](#04-product-walkthrough) · [Databricks](#databricks--enterprise-lakehouse-integration) · [Inspect the evidence](#08-evaluation-and-benchmarks) · [Run on public data](#12-getting-started)**

> **Run locally with public data.** Rebuild the portfolio from the included Parquet inputs and original World Bank documents. No cloud account is required. A small fictional fixture is available for testing.

## 01. The problem

One contract can have several supplier rows. A revised procurement plan can change an activity's status. A completion report may attribute a delay to approvals, while an earlier appraisal only anticipated that risk. Summing rows, comparing similar titles or asking a model to infer causes can each produce a persuasive error.

## 02. The solution

ProcureIQ routes totals to SQL, document questions to page-level retrieval and schedule questions to simulation. A specialist can follow a portfolio signal into a project, inspect the source, compare plan versions and use historical evidence to challenge a proposed package. A recommendation remains subject to review.

## 03. Product at a glance

| Frozen snapshot | Verified coverage | Counting rule |
|---|---:|---|
| Projects | 3,777 | Distinct project IDs with signed contracts |
| Signed contracts | 348,335 | Distinct combined STEP contract IDs |
| Eligible award value | $175.57 billion | 346,110 eligible contracts, excluding 2,225 holds |
| Countries and economies | 139 | Distinct normalized country-level keys |
| Document artifacts | 158 | Distinct content hashes across 159 catalog entries |
| Pages | 4,823 | Includes pages without usable text |

The combined view spans signings from July 1, 2016 through November 23, 2026. The two extracts have different cutoffs, November 26 and December 12, 2026. The November 27 document snapshot maps to just **24 projects**. These counts describe coverage. Award amounts do not measure disbursements or savings. [Reconciliation and queries](docs/data-pipeline.md)

## 04. Product walkthrough

### A. Portfolio Overview and Management Review

**Which projects need attention first?** Filter the portfolio above, then inspect the reason each project appears in the queue. The closing-date view orders active projects by the nearest usable closing date. A near deadline alone cannot establish a delay.

![Review queue ordered by reported closing dates](docs/assets/review-queue.png)

### B. Procurement Copilot

**How much did Kenya award for works?** SQL returned **$2,265,015,791.59** across **883 contracts** in this snapshot. The answer carries its date range and scope so the next question can narrow the selection.

![Copilot answer with Kenya works total, scope and sources](docs/assets/copilot.png)

### C. Project Investigation

**What contributed to procurement delays in Romania?** For P093775 the completion report on page 67 describes procurement challenges and internal approvals. That describes the project. It cannot establish the cause for an individual contract. The capture shows the complementary case, P150496, where dated notices and awards remain visible without a qualifying finding.

![Project timeline and explicit absence of a relevant finding for P150496](docs/assets/investigation.png)

### D. Document Library

**What changed between procurement plans?** Two plans for P169168 report different activity statuses. Review the reference, dates and source pages before accepting the match. A changed field alone cannot explain the reason.

![Earlier and later procurement plans with an activity match warning](docs/assets/documents.png)

### E. Preventive Review

**Which approvals could delay a proposed tender?** A hypothetical wastewater package with permit constraints prompts a check on internal approval lead times. Expand the evidence to judge whether the precedent applies.

![Hypothetical works inputs and the returned preventive check](docs/assets/prevention.png)

### F. Procurement Digital Twin

**What happens if design consultancy slips by ten days?** Edit one schedule, select the activity and specify a recovery. The engine replays all three plans against the same random draws.

![Editable schedule with a ten-day delay and seven-day recovery](docs/assets/schedule.png)

### G. Review History

**What did a reviewer decide?** Inspect the decision alongside its source links. This capture uses an isolated, synthetic review entry. It carries no specialist endorsement.

![Review History showing a synthetic comparison decision](docs/assets/history.png)

## 05. System architecture

```mermaid
flowchart TB
  subgraph Offline["Offline release preparation"]
    A[Public award exports] --> B[Normalize and reconcile] --> C[DuckDB and Parquet]
    D[Public PDFs] --> E[PyMuPDF and selective OCR] --> F[Pages and evidence units]
    F --> G[SQLite FTS5]
    F --> H[Focused E5 vectors]
  end
  subgraph Runtime["Local request processing"]
    UI[Next.js and React] <--> API[FastAPI]
    API <--> L[LangGraph Copilot]
    API <--> P[Portfolio SQL and project records]
    API <--> S[NetworkX and NumPy simulation]
    L --> T[Approved SQL tools]
    L --> R[BM25 and scoped FAISS search]
    L <--> M[Optional Ollama and Qwen]
    R --> V[Evidence checks]
    T --> V
    V --> L
  end
  C --> T
  C --> P
  G --> R
  H --> R
  F --> V
```

[Request paths and deployment boundaries](docs/architecture.md)

## Databricks & Enterprise Lakehouse Integration

**DuckDB is the default for the public application.** The optional Databricks path lets a team share versioned Delta Lake tables through Unity Catalog and query them from a SQL Warehouse. Release checks let engineers compare warehouse results against the same local procurement snapshot.

```mermaid
flowchart TD
  A[Local Parquet exports and release manifest] -->|Upload| B[Unity Catalog volume]
  B --> C[Bronze · Delta tables]
  C --> D[Silver · Normalization checks]
  D --> E[Gold · Analytics views]
  E --> F[Quality, evidence and release checks]
  F -->|Validated release| G[Databricks SQL Warehouse]
  H[FastAPI analytics tools] -->|Read-only SQL Connector| G
```

The [exporter](procureiq/lakehouse_export.py) prepares a snapshot for upload. The [notebooks](databricks/notebooks) load source records into **Bronze** with ingestion metadata. **Silver** imports normalized records and [reconciles keys](databricks/sql/silver_core.sql) against raw values. **Gold** exposes [contract and portfolio views](databricks/sql/gold.sql). The [job definition](databricks/jobs/phase6b.json) orders these stages and the subsequent checks.

**Switching supported analytics to Databricks**

1. Follow the [setup guide](docs/distribution.md#optional-services-and-boundaries). Prepare a matching local release, upload manifest, validated Gold release and historical H2 tables. Public setup alone does not provision these resources.
2. Install the connector alongside the API with `python -m pip install -r requirements/web.txt -r requirements/databricks.txt`.
3. In the API shell, unset `PROCUREIQ_DEMO`. Set `DATABRICKS_SERVER_HOSTNAME` and `DATABRICKS_HTTP_PATH` from the SQL Warehouse connection details, plus `PROCUREIQ_DATABRICKS_CATALOG`. Export `PROCUREIQ_DATA_BACKEND=databricks` and restart FastAPI. Authenticate through Databricks OAuth with warehouse access and read permissions.

The [SQL Connector adapter](procureiq/copilot/lakehouse.py) checks release identifiers before issuing parameterized queries. Document retrieval stays local.

**Previous validation.** The [recorded Phase 6B summary](procureiq/api/main.py) reports 101 matches and zero failures. A separate [H2 comparison](public_snapshot/parity.json) matched 35 of 35 checks using transcribed workspace results. Neither establishes live connectivity for this release.

**Enterprise extension.** A team could schedule snapshot uploads and job runs, then size warehouse compute for concurrent reviewers. The supplied job has no schedule. Concurrent performance remains unverified.

## 06. The intelligence behind ProcureIQ

### 6.1 Structured analytics

DuckDB counts contracts at contract grain and sums eligible reported amounts. Separate allocation records preserve supplier detail. Parameterized filters constrain the cohort. Management Review uses explicit rules such as days to closing so a reviewer can inspect the ranking.

### 6.2 Hybrid retrieval-augmented generation

```mermaid
flowchart TD
  Q[Question and prior scope] --> F[Project, source type and date eligibility]
  F --> B[FTS5 BM25]
  F --> E[Multilingual E5 and FAISS]
  B --> R[Reciprocal rank fusion]
  E --> R
  R --> U[Select distinct source units]
  U --> M[Optional Qwen synopsis]
  U --> X[Extractive candidate]
  M --> V[Check references and source text]
  X --> V
  V --> Y[Supported answer or fallback]
  V --> N[Abstain if evidence is insufficient]
```

The two ranking paths are logical branches executed sequentially. BM25 preserves exact references. E5 can retrieve similar wording within a smaller indexed subset. Each list contributes by one-based rank, avoiding direct comparison of incompatible scores.

$$
\mathrm{RRF}(d)=\sum_{r\,\mathrm{containing}\,d}\frac{1}{45+\mathrm{rank}_{r}(d)}
$$

[Extraction, indexing and citation checks](docs/retrieval-and-rag.md)

### 6.3 Agentic orchestration

LangGraph carries the request, proposed intent, selected route and tool results through verification. An optional local Qwen2.5 1.5B Instruct call can propose intent. Typed context carries forward the previous successful scope. A financial question uses controlled SQL. A question about documented causes retrieves passages. Unsupported scopes can require clarification.

### 6.4 Preventive intelligence

The checklist searches historical evidence for the stated constraint, checks overlap with the package and asks Qwen for an action and reason tied to a specific source. When generation is unavailable a rule-based action must still match eligible evidence. Weak matches can leave the checklist empty. A precedent from another sector needs human judgment.

### 6.5 Procurement Digital Twin

NetworkX represents activities as nodes and dependencies as directed edges. Each trial waits for all required predecessors. NumPy samples uncertain durations from minimum, most likely and maximum assumptions. The following browser run used 10,000 paired trials and a February 26, 2027 deadline.

| Design consultancy scenario | Median days | Estimated completion | Probability of missing target |
|---|---:|---|---:|
| Original | 71.43 | Feb 27 | 53.59% |
| 10 days late | 81.43 | Mar 9 | 99.12% |
| Recover 7 days | 74.43 | Mar 2 | 75.85% |

![Actual simulation output with three distributions and affected activities](docs/assets/simulation.png)

Seven days of recovery still leave the median three days behind the original. These are hypothetical outcomes under [editable planning assumptions](docs/simulation.md). No operational improvement was observed or claimed.

## 07. Engineering decisions and trade-offs

| Challenge | Decision | Rationale | Trade-off |
|---|---|---|---|
| Financial accuracy | Controlled SQL | Recompute exact totals | Limited query vocabulary |
| Local analytics | DuckDB | Query releases without a server | Local resource limits |
| Codes and paraphrases | Hybrid retrieval | Cover literal and semantic matches | Uneven corpus coverage |
| Incompatible scores | RRF | Combine rank positions | Discards score gaps |
| Local inference | Qwen via Ollama | Optional local execution | Latency and limited reasoning |
| Follow-ups | LangGraph | Inspect routing and state | Explicit transitions to maintain |
| Schedule dependencies | NetworkX | Trace downstream paths | Requires a valid acyclic plan |
| Uncertain durations | Paired Monte Carlo | Compare equivalent trials | Sensitive to assumptions |
| Unsupported answers | Citation checks and abstention | Expose evidence gaps | Some useful answers withheld |

[Alternatives considered and specialist questions](docs/design-decisions.md)

## 08. Evaluation and benchmarks

**Retrieval rerun.** Twelve provisional test questions, separate from 18 development questions. A hit requires the labeled evidence anchor within the cutoff.

| Ranker | Recall@5 | Recall@10 |
|---|---:|---:|
| BM25 | 7/12 | 7/12 |
| Multilingual E5 | 5/12 | 5/12 |
| RRF | 6/12 | 9/12 |

Fusion found two additional anchors at ten but lost one at five versus BM25. Its 75% Recall@10 missed the 85% target. This experiment measures retrieval, not answer correctness.

**Project Investigation.** Recorded manual audit of three projects with documents plus an empty control.

| Check | Result | Review criterion |
|---|---:|---|
| Project scope | 30/30 | Retrieved unit belongs to requested project |
| Raw relevance | 12/30 | Procurement-specific event, action or risk |
| Selected relevance | 8/8 | Retained sentence addresses procurement |
| Faithfulness | 8/8 | Wording and meaning preserved |
| Citation accuracy | 8/8 | Version, page, URL and project match |

**Preventive Review.** Seven synthetic packages against real historical evidence. Four yielded advice. One substantive case was withheld after an unsupported budget claim.

| Check | Result | Review criterion |
|---|---:|---|
| Recommendation relevance | 4/4 | Action addresses stated constraint |
| Citation accuracy | 4/4 | Returned source and page support the check |
| Close precedent | 3/4 | Comparable context, one broader equipment analogy |
| Correct abstention | 2/2 | Both weak controls withheld |

These small, internally reviewed samples cannot establish general accuracy. Selected sentences may share a passage. The denominators differ. [Validation results, failures and reproduction](docs/evaluation.md)

**December 22 public rebuild.** A fresh checkout reproduced all seven controls. Python recorded 135 passes and six research-artifact skips. All 16 selected Chrome checks passed with local Qwen enabled. [Reproduce the checks](docs/evaluation.md#reproduce-the-public-build)

**December 17 engineering checks.** These results used the original research release and its separate synthetic fixture. See the [December 22 rebuild results](docs/evaluation.md#december-22-public-snapshot) for the GitHub inputs.

| Check | Observed result |
|---|---|
| Backend and Python regression suite | 138 passed, 5 subtests passed, 9 warnings |
| Playwright on Chrome | 70 passed, 11 configuration-specific skips, 0 failed |
| TypeScript and production web build | Both passed |
| Citation replay | 62 checks, no failures, no independent reviews |
| Copilot replay | Matched the current-series SQL total and validated 35 document references |
| Clean synthetic checkout | 70 passed, 68 skipped, 5 subtests passed, 9 warnings, 4 browser tests passed |

## 09. Responsible AI and reliability

A project filter restricts documentary claims to that project. A preventive analogy deliberately looks elsewhere and identifies the historical source. Verification checks source identity and quoted text. It cannot prove causation or guarantee that an action is suitable. Unavailable evidence stays unknown. Procurement specialists retain responsibility for decisions.

## 10. Data engineering

Public World Bank exports pass through source capture, schema normalization and reconciled analytical views. Separate offline Databricks work exercises lakehouse transformations. The local application reads DuckDB releases. PDF extraction follows its own versioned path. [Source attribution, grain and refresh](docs/data-pipeline.md) · [Publication boundaries](docs/publication-review.md)

## 11. Repository structure

```text
procureiq/
  api/           FastAPI endpoints, planning and model adapters
  copilot/       Graph, retrieval, tools and verification
  documents/     PDF ingestion and embedding assets
  warehouse/     Structured transformations
  historical/    Historical release preparation
  intelligence/  Evidence, review and scheduling
  experiments/   Retrieval comparisons and Monte Carlo engine
  feasibility/   Offline extraction and prevention studies
  integration/   Model comparisons and parity checks
databricks/      Offline lakehouse templates
public_snapshot/ Projected Parquet, attribution and document manifest
demo/            Fictional schema and fixture builder
web/
  app/           Next.js application
  components/    React workspaces
  tests/         Playwright scenarios
tests/           Python regressions
docs/            Technical guides and browser captures
```

## 12. Getting started

**Recommended · World Bank public data.** Use a fresh checkout with Python 3.13, Node.js 24, npm, Git, curl and SQLite FTS5. Tested on macOS with Apple silicon. Allow several GB of free space and keep the computer online during preparation. No Databricks account, cloud key or personal files are needed.

### Prepare the data once

[requirements.txt](requirements.txt) installs the complete Python environment for public data. The profiles in [requirements/](requirements/) are for specialized workflows.

```sh
git clone https://github.com/Ritu0927/ProcureIQ.git
cd ProcureIQ
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip==26.3.1
python -m pip install -r requirements.txt
python -m pip check
npm ci --prefix web
unset PROCUREIQ_DEMO PROCUREIQ_DATA_BACKEND PROCUREIQ_API_URL
python -m procureiq.public_setup
npm run build --prefix web
```

The [setup command](procureiq/public_setup.py) checks the [public inputs](public_snapshot/README.md), rebuilds DuckDB, downloads 158 publisher originals and pinned E5 assets, extracts text, runs selective OCR and creates the retrieval indexes. This CPU-intensive step takes several minutes. Wait for **Public snapshot ready**. If a download is interrupted, rerun the setup command in the same checkout. Content that fails checksum verification is rejected. Keep the checkout separate from any earlier research or demo installation.

### Start the application

In the same terminal run

```sh
python -m uvicorn procureiq.api.main:app --host 127.0.0.1 --port 8000
```

In a second terminal inside the repository run

```sh
npm run start --prefix web
```

Open [ProcureIQ](http://127.0.0.1:3000) and check [API health](http://127.0.0.1:3000/api/health). Look for **Local snapshot** and **348,335 signed contracts**. On later visits, reactivate the virtual environment and start both services. Keep both on loopback.

### Enable local Qwen

Start [Ollama](https://ollama.com/) and run these commands in the API terminal before starting Uvicorn. If it is already running, restart the API after setting the variables.

```sh
ollama pull qwen2.5:1.5b-instruct
export PROCUREIQ_GENERATION=ollama
export PROCUREIQ_OLLAMA_MODEL=qwen2.5:1.5b-instruct
```

SQL, hybrid retrieval, extractive answers and schedule simulation work without generation. Try asking Copilot *“How much did Kenya award for works?”* Then investigate project P093775 and open its cited pages.

[Installation profiles and feedback](docs/distribution.md) · [Regression and evaluation commands](docs/evaluation.md) · [Data lineage and reconstruction](docs/data-pipeline.md)

<details>
<summary>Optional testing mode · fictional records only</summary>

Use a separate clone and fresh Python 3.13 virtual environment. This smaller fixture runs without publisher or model downloads. It cannot reproduce the portfolio metrics.

```sh
python -m pip install -r requirements/demo.txt
npm ci --prefix web
python -m demo.build
PROCUREIQ_DEMO=1 python -m uvicorn procureiq.api.main:app --host 127.0.0.1 --port 8001
```

In a second terminal in that clone run

```sh
PROCUREIQ_API_URL=http://127.0.0.1:8001 npm run build --prefix web
npm run start --prefix web -- --port 3001
```

Open [the synthetic demo](http://127.0.0.1:3001). Try fictional project P900001.

</details>

## 13. Limitations and future work

Only a small subset of projects has documents. Scanned tables lose structure and the semantic index covers a subset of chunks. A small model can miss context, especially across sectors. Schedule ranges are assumptions. Priority future work is independent specialist labeling, a larger cross-sector retrieval test, and calibration against validated activity histories. None is assumed complete.

## 14. Author and disclaimer

**Ritu Patel** · M.S. Data Science, The George Washington University · [GitHub](https://github.com/Ritu0927)

ProcureIQ is an independently developed research and engineering prototype built using publicly available procurement information. It is not an official World Bank product and does not represent the views or endorsement of the World Bank Group.
