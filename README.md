# ProcureIQ

**Enterprise procurement intelligence · Agentic AI · Hybrid RAG · Data engineering**

A project report says procurement was delayed. Which award does it refer to? What evidence was available when the decision was made?

I built ProcureIQ to help reviewers investigate those questions. It connects award analytics, dated document passages and schedule simulation in a local web application. Reviewers can follow a finding back to its source, see which links remain uncertain and test a proposed response.

[Run locally](#run-locally) · [Architecture](#architecture) · [Evaluation](#historical-evaluation) · [Test evidence](docs/evaluation.md)

![ProcureIQ command center with three fictional projects and nine signed contracts](docs/screenshots/command-center.png)

ProcureIQ is an independent prototype. The demo uses fictional records and runs without cloud credentials. The separate evaluation used World Bank public data. No affiliation or endorsement is implied.

## Synthetic demo walkthrough

1. **Find the project.** Open Procurement Detective and select Harborview Water Renewal (`P900001`). Inspect the chronology and the evidence behind each relationship.
2. **Check the explanation.** Ask Copilot “What delayed utility procurement?” Open the site review. It reports a delay while the team confirmed utility locations. That observation alone cannot establish which contract was affected.
3. **Explore a response.** Open the Digital Twin and change a delay assumption. Compare completion distributions and the dependency graph. The scenario is hypothetical and runs independently of the project report.

| Investigate relationships | Inspect an attributed answer |
| --- | --- |
| [![Detective evidence and graph](docs/screenshots/detective.png)](docs/screenshots/detective.png) | [![Copilot with optional local Ollama synopsis](docs/screenshots/ollama-copilot.png)](docs/screenshots/ollama-copilot.png) |

<details>
<summary>Explore the schedule simulator, data quality review and full feature list</summary>

![Digital Twin schedule comparison](docs/screenshots/digital-twin.png)

![Grouped data quality follow-ups in the synthetic demo](docs/screenshots/quality-followups.png)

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

</details>

## Architecture

The public-data pipeline builds versioned releases. The demo builder writes directly to compatible local schemas, so a first run needs no external data feeds.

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

### How the agent checks an answer

```mermaid
flowchart LR
    Q[Question and scope] --> R[LangGraph router]
    R --> T[Allowlisted tools]
    T --> V{Evidence checks}
    V -->|Supported| A[Finding with source references]
    V -->|Insufficient| G[Evidence gap or abstention]
    A --> H[Human review]
```

### Engineering decisions

- **Preserve source grain before joining.** Ingestion records retrieval time, source URL and file hash. Bronze preserves source positions. Silver normalizes identifiers and records candidate relationships with their evidence. The pipeline measures cardinality and keeps unresolved links separate from verified links. Gold totals use eligible supplier allocations and hold ambiguous amounts out of financial benchmarks.
- **Separate event time from what was knowable.** Signing, publication, disclosure and recording times serve different purposes. Document retrieval checks recording and available publication dates against the requested cutoff. A missing event remains unknown. Project-level observations do not establish a contract-level cause.
- **Use several retrieval signals and evaluate the trade-off.** The evaluated path combines SQLite FTS5 BM25 and corrected multilingual E5 query and passage encoding in ONNX Runtime. FAISS ranks the dense candidates, and reciprocal rank fusion merges rankings. Lexical search helps with identifiers and exact wording. Dense retrieval helps with paraphrases. Citation checks still apply to the resulting passages.
- **Bound what the agent can say.** LangGraph routes to named tools rather than accepting generated SQL. Tools bind filter values and return versioned evidence. The verification stage replays key numerical queries, checks the exact source passage and rejects unsupported responses. An Evidence Passport records the source, version, page or row reference, relevant dates and support scope. Optional generation is constrained to attributed excerpts, with extractive fallback when the provider is unavailable.
- **Keep decisions and simulations separate from evidence.** The Digital Twin evaluates a dependency graph, a seeded Monte Carlo duration model and user-specified delay shocks. It reports conditional completion times and deadline exceedance probabilities. The intervention registry stores authorizing roles, version history and source anchors. It does not estimate causal effects from feedback.

## Historical evaluation

These results come from a retained snapshot of World Bank public data. The synthetic demo and screenshots use three fictional projects and nine contracts. The historical warehouse contains **28,270 projects** and **287,003 distinct signed contracts**. Of those contracts, **285,181** contributed **USD 134,303,597,682.27** in reported award allocations. The remaining **1,822** were excluded from the total.

| Retrieval method | Exact-anchor Recall@5 | Exact-anchor Recall@10 |
| --- | ---: | ---: |
| BM25 | 7/12 (58.33%) | 7/12 (58.33%) |
| BM25 + multilingual E5 with reciprocal rank fusion | 6/12 (50%) | **9/12 (75%)** |

**The cutoff changed the result.** Hybrid retrieval found two more anchors at ten results, but one fewer at five. It missed the 85% Recall@10 target. With just 12 provisionally labeled questions, the next step is independent review across a larger query set.

The local SQL replay passed **28 quality checks**. Archived Databricks results matched **7 query groups**. [Verification methods and limits](docs/evaluation.md) distinguish rerun checks from archived results.

## Run locally

> **Local demo only.** Use trusted synthetic inputs and keep both servers on loopback. The pinned environment includes a transitive dependency with [open security advisories](docs/evaluation.md#dependency-review). Avoid shared deployments and untrusted data until a patched version has been tested.

From the repository root, use **Python 3.13**, **Node.js 24.13.0** and Python SQLite with FTS5. These commands were tested on macOS. The commands below use ports 8001 and 3001 so the demo can run alongside an existing local ProcureIQ instance.

```sh
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip==26.3
python -m pip install -r requirements-demo.txt -c requirements-demo.lock
npm ci --prefix web
python -m demo.build
```

Keep the virtual environment active and start the API.

```sh
PROCUREIQ_DEMO=1 python -m uvicorn procureiq.api.main:app --host 127.0.0.1 --port 8001
```

In a second terminal at the repository root, build and start the frontend.

```sh
PROCUREIQ_API_URL=http://127.0.0.1:8001 npm run build --prefix web
npm run start --prefix web -- --port 3001
```

Open [ProcureIQ](http://127.0.0.1:3001) and check [API health](http://127.0.0.1:3001/api/health) for `Synthetic demo`. Try investigating **P900001**, asking **“What delayed utility procurement?”**, or running the prefilled Twin scenario. Review writes require an optional local token. The default synthetic run uses BM25 and extractive responses, with no model downloads, credentials or cloud workspace.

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
