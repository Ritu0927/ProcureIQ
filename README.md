# ProcureIQ

ProcureIQ is a local-first procurement intelligence workbench. It brings project records, bid notices, awards and document evidence into one place so a reviewer can reconstruct a procurement timeline, compare reported figures and see which conclusions the source record supports.

I built it around a recurring problem. A notice, contract award row and project report often describe different entities or stages. Joining them on similar text can inflate financial totals or turn a plausible link into a false claim. The application keeps allocation grain, relationship status, disclosure timing and evidence provenance visible all the way from ingestion to the interface.

This repository runs on a small fictional dataset. The results below describe a separately retained evaluation snapshot of World Bank public data. ProcureIQ is an independent prototype and has no World Bank endorsement.

## Product walkthrough

Screens show the local workspace running on the fictional fixture.

![Command center showing portfolios, filters, and reconciled award figures for fictional procurement records](docs/screenshots/command-center.png)

![Procurement Detective showing structured events and a project relationship graph for the fictional Harborview project](docs/screenshots/detective.png)

![Digital Twin comparing hypothetical delays and mitigation assumptions](docs/screenshots/digital-twin.png)

More views: [Copilot with a local attributed synopsis](docs/screenshots/ollama-copilot.png) and [quality follow-up grouping](docs/screenshots/quality-followups.png).

| Module | What it does |
| --- | --- |
| Command center | Filters projects and awards by region, sector, category, method and date. Shows eligible amounts with their record scope. |
| Management attention | Ranks cases for human review using visible, adjustable weights and shows how priorities change when a weight is removed. |
| Management reports | Produces a scoped briefing with linked evidence and CSV and Markdown exports. |
| Procurement Copilot | Routes questions to bounded analytics, evidence retrieval and other procurement tools. Can abstain and explain missing inputs. |
| Procurement Detective | Reconstructs a project or contract chronology and shows graph relationships with their provenance and verification status. |
| Planning & prevention | Produces an advisory checklist using relevant past evidence and the proposed package context. |
| Digital Twin | Simulates an explicitly hypothetical dependency network with schedule shocks and mitigation scenarios. |
| Document intelligence | Searches document metadata and lets reviewers compare two dated passages side by side. |
| Data quality | Groups overlapping source flags into follow-up requests and exposes the original flags behind a group. |
| Institutional learning | Records evidence-linked interventions and feedback in a separate, versioned SQLite registry. |
| System transparency | Explains source scope, runtime mode, retrieval evaluation status and availability of external integrations. |

## Architecture

```mermaid
flowchart LR
    Sources["Public projects, notices, awards and disclosed documents"]
    Bronze["Bronze · immutable inputs and source manifests"]
    Silver["Silver · entity resolution and quality flags"]
    Gold["Gold · reconciled analytics and graph edges"]
    Evidence["Document store · dated paragraphs and provenance"]
    Search["SQLite FTS5 BM25 + multilingual E5 / FAISS"]
    API["FastAPI · typed local API"]
    Agent["LangGraph · route → collect → verify → respond"]
    UI["Next.js · React, Recharts and Cytoscape"]
    Registry["SQLite · versioned reviewer feedback"]
    DBX["Optional Databricks SQL analytics adapter"]

    Sources --> Bronze --> Silver --> Gold
    Sources --> Evidence --> Search
    UI --> API
    API --> Agent
    Agent --> Gold
    Agent --> Search
    Agent --> Evidence
    API --> Registry
    DBX -. "certified SQL queries" .-> Agent
```

The local app uses **Next.js and TypeScript** for exploration, **FastAPI and Pydantic** for request validation, and **DuckDB and Parquet** for versioned analytical snapshots. Keeping the API read-only against the evidence stores lets the workbench rerun a query without overwriting evidence. SQLite holds both the lexical index and, in a separate file, human feedback. The Databricks adapter supports selected SQL analytics against a certified release while document retrieval remains local.

### Engineering decisions

- **Preserve source grain before joining.** Ingestion records retrieval time, source URL and file hash. Bronze preserves source positions. Silver normalizes identifiers and records candidate relationships with their evidence. The pipeline measures cardinality and keeps unresolved links separate from verified links. Gold totals use eligible supplier allocations and hold ambiguous amounts out of financial benchmarks.
- **Separate event time from what was knowable.** Signing, publication, disclosure and recording times serve different purposes. A query with an as-of cutoff excludes evidence that was unavailable then. A missing event remains unknown. Project-level observations do not establish a contract-level cause.
- **Use several retrieval signals and evaluate the trade-off.** The evaluated path combines SQLite FTS5 BM25 and corrected multilingual E5 query and passage encoding in ONNX Runtime. FAISS ranks the dense candidates, and reciprocal rank fusion merges rankings. Lexical search helps with identifiers and exact wording. Dense retrieval helps with paraphrases. Citation checks still apply to the resulting passages.
- **Bound what the agent can say.** LangGraph routes to named tools rather than accepting generated SQL. Tools bind filter values and return versioned evidence. The verification stage replays key numerical queries, checks the exact source passage and rejects unsupported responses. An Evidence Passport records the source, version, page or row reference, relevant dates and support scope. Optional generation is constrained to attributed excerpts, with extractive fallback when the provider is unavailable.
- **Keep decisions and simulations separate from evidence.** The Digital Twin evaluates a dependency graph, a seeded Monte Carlo duration model and user-specified delay shocks. It reports conditional completion times and deadline exceedance probabilities. The intervention registry stores authorizing roles, immutable version history and source anchors. It does not estimate causal effects from feedback.

## Measured results

| Result | Evidence and interpretation |
| --- | --- |
| 28,270 projects and 287,003 distinct signed contracts | Counts from the frozen evaluation warehouse. The contract count is distinct at contract grain, separate from supplier allocation rows. |
| USD 134,303,597,682.27 in eligible reported award value | Reconciled across 285,181 eligible contracts. A further 1,822 were held out of the money aggregate. The figure describes reported awards. |
| **75% exact-anchor Recall@10** | Corrected BM25 + E5 fusion on **12 provisional questions**. BM25 alone was **58.33%** on the same set. The **85%** target was unmet. The small query set and provisional labels limit generalization. |
| Databricks parity | Recorded live SQL connector results matched **7 query groups**. A separate live extension check covered **9 objects** and **5 source-consistency checks**. The earlier **101 matches, zero failures and 28 checks** was an operator-reported result. The original workspace result file was unavailable locally. The local DuckDB replay independently recorded 28 quality rules with zero violations. |
| Original application tests | **68 Python tests and 5 subtests**, plus **7 Chrome browser tests**, passed in an isolated verification run of the original application. The browser run included the token-gated review workflow and a local Ollama synopsis. |

The [evaluation notes](docs/evaluation.md) distinguish the historical results, the model experiment and the separate portfolio test run. No predictive model or field validation is claimed.

## Run locally

Use **Python 3.13**, **Node.js 20.9 or newer** and a Python SQLite build with FTS5. The verified frontend used Node 24.13.0. The commands below use ports 8001 and 3001 so the demo can run alongside an existing local ProcureIQ instance.

```sh
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip==26.3
python -m pip install -r requirements-demo.txt -c requirements-demo.lock
npm ci --prefix web
python -m demo.build
```

In the API terminal:

```sh
PROCUREIQ_DEMO=1 python -m uvicorn procureiq.api.main:app --host 127.0.0.1 --port 8001
```

In another terminal:

```sh
PROCUREIQ_API_URL=http://127.0.0.1:8001 npm run build --prefix web
npm run start --prefix web -- --port 3001
```

Open **http://127.0.0.1:3001**. Try investigating **P900001**, asking **“What delayed utility procurement?”**, or running the prefilled Twin scenario. Review writes require an optional local token. The default synthetic run uses BM25 and extractive responses, with no model downloads, credentials or cloud workspace.

To exercise hybrid retrieval on the fictional documents, fetch the pinned upstream model and tokenizer into the ignored data directory with `python -m procureiq.documents.embedding data/e5`. Move an existing generated `data/demo` directory aside, then run `python -m demo.build --e5-assets data/e5`. The builder verifies the assets and generates new vectors from the fictional passages. [Upstream E5 model card](https://huggingface.co/intfloat/multilingual-e5-small)

Run `python -m pytest -q` for local tests. Tests requiring the privately retained frozen releases are skipped when those data are absent. See the [verification notes](docs/evaluation.md) for the browser command and current results.

## Repository map

| Path | Purpose |
| --- | --- |
| `web/app/`, `web/components/` | Workbench navigation, charts, evidence cards, graphs and workflow forms |
| `procureiq/api/`, `procureiq/copilot/` | Typed endpoints, bounded orchestration, retrieval and source verification |
| `procureiq/warehouse/`, `procureiq/documents/` | Source schemas, SQL transformations, entity resolution and document indexing |
| `procureiq/intelligence/`, `procureiq/experiments/` | Graph and schedule analysis, evidence reports, feedback and evaluation utilities |
| `databricks/` | Generic SQL and notebook sources for the optional analytics integration |
| `demo/`, `web/public/demo/` | Fixture builder, schema-only definitions and traceable fictional source passages |
| `tests/`, `web/tests/` | Python and browser regression suites |

## Where I would take it next

Build a larger independently adjudicated retrieval set and measure performance by question type, language and disclosure period. Validate contract-level outcome labels before training predictive models. Add stronger access controls before using the feedback registry in a shared environment, and audit retention for source corrections and deleted documents. The local demo is a software walkthrough, and its fictional results are separate from the frozen evaluation.

Review the [data and publication audit](docs/publication-review.md) before redistributing this repository or adding data, publication excerpts or model files.
