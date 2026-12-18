# ProcureIQ
### Evidence-Grounded AI for Public Procurement Intelligence

![Python](https://img.shields.io/badge/Python-3.13-326792) ![FastAPI](https://img.shields.io/badge/API-FastAPI-087F75) ![DuckDB](https://img.shields.io/badge/SQL-DuckDB-414141) ![Next.js](https://img.shields.io/badge/Next.js-TypeScript-23518C) ![Retrieval](https://img.shields.io/badge/Retrieval-BM25%20%2B%20E5-43618B)

A signed contract tells you who won and how much was awarded. A project report may explain why the tender took longer than planned. I built ProcureIQ to connect those records, check explanations against original pages and test how a similar delay could affect a new schedule.

![Portfolio Overview with signing dates, eligible value and award distribution](docs/assets/portfolio.png)

**[Explore the workflows](#04-product-walkthrough) · [Inspect the evidence](#08-evaluation-and-benchmarks) · [Run the synthetic demo](#12-getting-started)**

> **Try it locally.** Build nine fictional contracts and three documents with one command after setup. Ask *“What delayed utility procurement?”* and follow the citation to Harborview's site review. The screenshots and scale figures below use the full public-data snapshot.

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
    F --> H[E5 and FAISS focused index]
  end
  subgraph Runtime["Local request processing"]
    UI[Next.js and React] <--> API[FastAPI]
    API <--> L[LangGraph Copilot]
    API <--> P[Portfolio SQL and project records]
    API <--> S[NetworkX and NumPy simulation]
    L --> T[Approved SQL tools]
    L --> R[Hybrid retrieval]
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

**Engineering checks.** The full suite uses retained releases. The clean checkout runs independently.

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
databricks/      Offline lakehouse templates
demo/            Fictional schema and fixture builder
web/
  app/           Next.js application
  components/    React workspaces
  tests/         Playwright scenarios
tests/           Python regressions
docs/            Technical guides and browser captures
```

## 12. Getting started

**Run the synthetic demo.** This uses the same application with fictional records and local extractive retrieval by default. The signed-award snapshot, trained embedding assets and review records are excluded from Git. Tested on macOS with Python 3.13, SQLite FTS5, Node.js 24.13.0 and npm. Keep the application on loopback.

```sh
git clone https://github.com/Ritu0927/ProcureIQ.git
cd ProcureIQ
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip==26.3.1
python -m pip install -r requirements-demo.txt -c requirements-demo.lock
npm ci --prefix web
python -m demo.build
python -m pytest -q
PROCUREIQ_DEMO=1 python -m uvicorn procureiq.api.main:app --host 127.0.0.1 --port 8001
```

In another terminal from that clone's root run

```sh
PROCUREIQ_API_URL=http://127.0.0.1:8001 npm run build --prefix web
npm run start --prefix web -- --port 3001
```

Open [the demo](http://127.0.0.1:3001) and inspect [API health](http://127.0.0.1:3001/api/health). Try project **P900001**, compare the readiness reports in Document Library, then test a design delay in Planning & Risk. No cloud credentials or model downloads are required for the default synthetic path.

<details>
<summary>Optional local Qwen, hybrid retrieval and full snapshot setup</summary>

For the **full snapshot**, follow the [release inventory and preparation sequence](docs/data-pipeline.md#reproduction-boundary). The exact frozen releases and review annotations are unavailable from a clone alone. In a separate checkout with those inputs, leave `PROCUREIQ_DEMO` unset.

```sh
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip==26.3.1
python -m pip install -r requirements-demo.txt -c requirements-demo.lock
npm ci --prefix web
python -m uvicorn procureiq.api.main:app --host 127.0.0.1 --port 8000
```

For optional local generation in either setup, start Ollama and run these commands in the API terminal **before** starting Uvicorn. Ollama runs the Qwen model locally. Without generation the API retains SQL, simulation and extractive retrieval.

```sh
ollama pull qwen2.5:1.5b-instruct
export PROCUREIQ_GENERATION=ollama
export PROCUREIQ_OLLAMA_MODEL=qwen2.5:1.5b-instruct
```

To add E5 to a **fresh** synthetic setup, use `python -m procureiq.documents.embedding data/e5` followed by `python -m demo.build --e5-assets data/e5` in place of the default fixture build. This downloads the pinned [multilingual E5 model](https://huggingface.co/intfloat/multilingual-e5-small). Keep an existing demo directory intact by using another checkout.

For the full snapshot, in another terminal from the same root run `npm run build --prefix web` followed by `npm run start --prefix web`. See [test commands and prerequisites](docs/evaluation.md).

</details>

## 13. Limitations and future work

Only a small subset of projects has documents. Scanned tables lose structure and the semantic index covers a subset of chunks. A small model can miss context, especially across sectors. Schedule ranges are assumptions. Priority future work is independent specialist labeling, a larger cross-sector retrieval test, and calibration against validated activity histories. None is assumed complete.

## 14. Author and disclaimer

**Ritu Patel** · M.S. Data Science, The George Washington University · [GitHub](https://github.com/Ritu0927)

ProcureIQ is an independently developed research and engineering prototype built using publicly available procurement information. It is not an official World Bank product and does not represent the views or endorsement of the World Bank Group.
