# Evaluation and verification

## Local verification on 16 December 2026

A fresh export of the portfolio was installed on macOS using Python 3.13 and Node 24.13.0. The README installation commands, pip dependency check, Next.js production build and synthetic database generation succeeded.

| Run | Result | Scope |
| --- | --- | --- |
| Clean install | 45 tests and 5 subtests passed, 27 skipped | Distributed files and generated synthetic records |
| Full Python suite | 72 tests and 5 subtests passed, zero skipped | Same suite with retained inputs restored in an isolated copy |
| Chrome and Playwright | 7 passed | Synthetic records, temporary review token and local Qwen2.5 1.5B via Ollama |
| API through the production frontend | Ready in both modes | Default BM25 and optional E5 fusion each returned the Harborview site review |

The Python runs emitted nine dependency warnings each. The full suite includes the clean-install cases. It requires warehouse and document releases, reviewed passage anchors, evaluation reports, model assets and the lakehouse export. Those inputs stay outside the repository.

Run `python -m pytest -q -rs` for the local suite. With the README servers running, use an installed Chrome browser.

```sh
PROCUREIQ_CHROME_CHANNEL=chrome npm test --prefix web
```

Alternatively, install Chromium with `(cd web && npm exec playwright install chromium)` and run `npm test --prefix web`. Five browser checks run by default. To include both optional checks, use a disposable demo registry, set a temporary `PROCUREIQ_REVIEW_TOKEN` on the API and pass the same value as `PROCUREIQ_BROWSER_REVIEW_TOKEN` to Playwright. Start local Ollama with the model installed, enable `PROCUREIQ_GENERATION=ollama` and `PROCUREIQ_OLLAMA_MODEL=qwen2.5:1.5b-instruct` on the API, and set `PROCUREIQ_BROWSER_LLM=ollama` for Playwright.

## What the historical measurements establish

The [aggregate record](evaluation-provenance.json) identifies five retained artifacts by SHA-256. All five hashes matched during review. The [source registry](../procureiq/sources.json) identifies the public feeds. The synthetic fixture cannot reproduce the historical benchmark.

- **Warehouse.** Read-only DuckDB queries counted distinct project and contract identifiers and summed eligible reported dollars at contract grain. Both retained releases returned 28,270 projects, 287,003 contracts and USD 134,303,597,682.27 across 285,181 eligible contracts. Subtraction gives 1,822 held contracts. These figures describe reported awards, not disbursements.
- **Retrieval.** Recalculation from 12 archived per-question scores gave BM25 7/12 at both cutoffs and corrected fusion 6/12 at five and 9/12 at ten. Labels are provisional. The API records an 85% target at ten. No new relevance judgments were collected.
- **SQL.** A fresh DuckDB replay of adapted Spark SQL returned zero violations across 28 checks. The previous local replay hash could not be matched and was retired. Separate archived connector reports show seven matched query groups, nine extension objects and five successful consistency checks. No live cloud session was used for this review.
- **Local synopsis.** Each model had six supported final calls after excluding diagnostic cases and cases without a model call. Automated topic matches were 3/6 for Qwen2.5 0.5B and 5/6 each for Qwen2.5 1.5B and Llama 3.2 3B. Median runtimes from the archived rows were approximately 1.98, 3.11 and 4.66 seconds respectively. Exact excerpt support does not establish answer quality. These timings describe one machine.

The simulator models conditional outcomes under supplied assumptions. Contract-level forecasting and causal conclusions would require additional evidence and independent validation.

## Dependency review

On 16 December 2026 the demo tests emitted eight SWIG binding deprecation warnings and one warning about FastAPI importing the deprecated OpenTelemetry logs module. These are compatibility notices.

A separate scan with pip-audit flagged four advisories in `orjson==3.13.0`, installed through LangGraph SDK and LangSmith. [PyPI advisory metadata](https://pypi.org/pypi/orjson/3.13.0/json) listed PYSEC-2026-4403 through PYSEC-2026-4406, covering incorrect key handling and memory safety issues. No fixed release was listed. The application has no direct orjson imports. Exposure through dependencies remains unverified. Keep the demo local with trusted inputs and re-audit the lock before deployment. The npm production audit reported zero known vulnerabilities.
