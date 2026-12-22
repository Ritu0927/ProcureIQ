# Evaluation record

[Reproduce the public build](#reproduce-the-public-build)

## December 22 public snapshot

A clean checkout installed the public profile and built the portfolio from the Git-tracked Parquet inputs. It downloaded the document originals and E5 assets directly. No pre-existing warehouse, parsed files, model cache, user feedback or Databricks access was used.

| Check | Public build result |
|---|---|
| Python regression suite | 135 passed, 6 skipped, 5 subtests passed, 9 warnings |
| SQL validation | 67 warehouse checks and 35 historical controls matched |
| Original versus projected records | All 375,999 candidate links retained their scores and ranks. No row differences across 1,509,030 quality issues |
| Document reconstruction | 158 original hashes verified, 4,823 PDF pages, 20,916 lexical chunks, 881 focused vectors, 26,537 document graph edges |
| Evidence replay | 62 citation checks and 35 Copilot references with no reported failures. No independent specialist reviews |
| Frontend | TypeScript, production build and npm audit passed |
| Final Chrome selection | 16 passed, including the live local Qwen checks, dashboard, queue, project evidence, comparison, planning, simulation and read-only history |

The earlier browser pass on the rebuilt application had 70 passes and 11 configuration skips. The final 16 overlap with it. The six Python tests that need separate research packages passed separately against the retained artifacts. No live Databricks deployment was tested.

An initial email mask introduced shared words in free text and changed linkage. The final projection masks address identifiers while preserving token distinctions. Candidate and quality comparisons above were rerun after that correction. A missing project-impact example was recovered from the original publisher page using a normalized text hash. No reviewer notes are distributed. OCR recovered 23 of 47 scan-marked pages. Across all extraction paths 55 pages still had no extracted text.

## December 17 research release

## Verification matrix

| Experiment | Observed outcome | What it establishes |
|---|---|---|
| Clean Python environment | 70 passed, 68 skipped, 5 subtests passed, 9 warnings | Uses distributed code and synthetic data. Missing frozen releases are reported separately. |
| Frozen Python suite | 138 passed, 5 subtests passed, 9 warnings | Includes backend, release, scope, source validation and simulation tests |
| Synthetic browser suite | 4 passed | Fictional portfolio export, project and comparison, cited retrieval and mobile planning |
| Full Chrome regression | 70 passed, 11 configuration-specific skips, 0 failed | Live Ollama and schedule generation enabled. Review write and restart paths require separate storage settings. |
| TypeScript 5.9.3 | Passed | No emit, incremental cache disabled |
| Next.js 16.5.3 | Passed | Production build after clean npm install |
| Intelligence evaluator | 62 document citation checks, empty failure list | Zero independently reviewed claims |
| Copilot replay | 35 document references checked, zero failures | Compared current awards to independent SQL at December 1, 2026 |

### What failed during integration

The original replay requested a combined portfolio before the historical release was known. The independent reference used current contracts. The [evaluator](../procureiq/copilot/evaluate.py) explicitly scopes the current-series portfolio and benchmark. An empty numerical result now fails comparison without crashing the evaluator. The independently calculated total was $134,303,597,682.27. December 1 is still the cutoff. The combined award total is tested separately. Decimal inputs stabilize the repeated quality averages. The same correction applies to the portfolio summary, where identical country filters produced a difference of roughly two quadrillionths from floating-point aggregation.

The browser audit exposed a stale project handoff and a pronoun-based question that could expand to the entire portfolio after a grouped result. The regression tests now check the submitted project and require clarification without a usable prior scope. The feedback dialog displays page information separately from its disclosure. Tests check the page and the original link independently. Both model-assisted and deterministic clarification text are recognized explicitly.

An earlier full Chrome run had 61 passes, 6 failures and 11 skips. All six affected workflows passed in a targeted run with 15 passes and 2 configuration skips. Several assertions were racing pending responses. Those checks now await the response and verify its status before checking the page. The live intent test now separates four question groups and calculates independent SQL references once. The portfolio layout check passed unchanged on rerun.

The Next.js proxy previously disconnected long Copilot requests before the API could respond. The proxy now allows 90 seconds. Project findings and draft schedules allow up to 60 seconds for local generation. These bounds still permit timeouts on slow hardware.

Live browser runs use a single worker to avoid saturating the bounded local model slots. A configured provider alone does not show invocation. The [live intent test](../web/tests/copilot-model-intent.spec.ts) checks the returned model and interpretation status against SQL, while the [synopsis test](../web/tests/workspace.spec.ts) checks output tokens and quoted evidence. Concurrent requests may still fall back.

## Evidence retrieval

[Ranking code](../procureiq/experiments/retrieval.py) · [Archived aggregate measurements](evaluation-provenance.json)

| Method | Labeled anchors recovered within ten | Fraction |
|---|---:|---:|
| BM25 | 7 of 12 | 58.3% |
| Corrected focused E5 | 5 of 12 | 41.7% |
| Corrected fusion | 9 of 12 | 75.0% |

Replayed the fixed final set separately from 18 development questions. A correct page alone is weaker evidence than the labeled anchor. This is an offline ranking experiment with provisional labels. The runtime applies additional filtering and unit selection. Focused embeddings leave some relevant passages outside the dense candidate pool. Results cannot establish an overall response accuracy or a statistically reliable model advantage.

## Recorded case reviews

These results come from the December 17 case review and retained local run artifacts. The human judgments were not independently repeated.

| Investigation | Relevant passages out of ten | Selected sentences |
|---|---:|---:|
| P093775 | 7 | 3 |
| P172562 | 3 | 2 |
| P143580 | 2 | 3 |

All 30 units matched their project. Eight selected sentences passed the recorded source, relevance and meaning checks. More than one sentence can come from a passage. P000001 returned no documents or selections. Scope compliance cannot establish relevance. [Tests](../tests/test_project_findings.py)

| Synthetic package constraint | Observed disposition |
|---|---|
| Wastewater permits | Approval timing, P093775 p. 15 |
| Evaluation committee experience | Training, P130013 p. 44 |
| Road access | Land constraints, P154464 p. 27 |
| Cold chain delivery | Operations, P148181 p. 28, broader laboratory analogy |
| Design changes and supply chain | Unsupported budget effect rejected |
| Cryostat quench in wastewater works | Abstained |
| Nonsense input | Abstained |

All four returned actions addressed their constraint and matched the cited version, passage, page, project and link. Three were close parallels. Both negative controls abstained. The rejected substantive answer is separate from those controls. [Checklist tests](../tests/test_planning_generation.py)

## Reproduce the public build

After [public setup](../README.md#12-getting-started), run these commands in the project root. Tests use a disposable feedback store. The Copilot replay uses five document queries, a hypothetical schedule and independent SQL. It does not reproduce the separate 12-question ranking study.

```sh
. .venv/bin/activate
export PROCUREIQ_TEST_RELEASE="$PWD/data/warehouse/releases/public-v1"
export PROCUREIQ_DOCUMENT_RELEASE="$PWD/data/documents/releases/$(python -c 'import json; print(json.load(open("reports/phase4/phase4-metrics.json"))["release_id"])')"
export PROCUREIQ_APP_STORAGE="$(mktemp -d)"
python -m pytest -q -rs
python -m procureiq.copilot.evaluate
python -m procureiq.intelligence.evaluate
```

The setup already runs the intelligence evaluator to build evidence comparisons. It also verifies the seven portfolio and document controls. The original H2 landing package, historical feasibility audit and lakehouse transfer files are separate research artifacts. Tests that require these files skip in a public checkout.

With Chrome installed, start the full application on ports 8000 and 3000 using Ollama and Qwen. Keep review writes disabled for the read-only suite. Run from the root in a new terminal.

```sh
cd web
node_modules/.bin/tsc --noEmit --incremental false
PROCUREIQ_CHROME_CHANNEL=chrome PROCUREIQ_TEST_OLLAMA=live PROCUREIQ_BROWSER_LLM=ollama PROCUREIQ_LIVE_TWIN=1 npm test -- --project=snapshot
```

For the separate fictional fixture, follow the optional testing section in the README. With ports 8001 and 3001 running in that clone, use `PROCUREIQ_CHROME_CHANNEL=chrome npm test --prefix web -- --project=synthetic`.

## Original retrieval experiment

The phase 5 experiment needs the original labeled question file, caches and corrected embeddings. They are outside the public rebuild. The archived ranking table above reports the historical experiment. Replaying the five public queries tests a different sample.

## Dependency review

The locked demo uses LangGraph SDK 0.4.17 and LangSmith 0.18.0. Both migrated away from the earlier `orjson` dependency. The [upstream migration notes](https://github.com/trailofbits/meteorjson/blob/main/CHANGELOG.md) document the fixes. [Trail of Bits](https://github.com/trailofbits/meteorjson) describes the fork as temporary, with maintenance planned through May 31, 2027. Recheck upstream support before then.

The installed Python demo environment and the resolved offline web requirements were checked with pip-audit. npm audit covered the frontend lockfile. These scans check known advisories at review time. They cannot guarantee the absence of vulnerabilities. Keep both services local and use trusted inputs.
