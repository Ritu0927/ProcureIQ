# Installation profiles and optional integrations

Use the [public-data quick start](../README.md#12-getting-started) in a clean clone. Source and dependency pins are versioned alongside the projected data. Publisher originals, generated databases, models and private reviews stay local.

## Choose one Python installation profile

Use a fresh Python 3.13 virtual environment for each profile. For the demo use the exact two-file command in the README. For a specialist workflow run `python -m pip install -r FILE` with the listed requirements file. Nested includes pull in earlier profiles. The public profile uses the demo constraints and adds the pinned document tools. Additional OCR dependencies are pinned in the public profile. Optional profiles can require additional platform tooling.

| File | Purpose | Includes or relationship |
|---|---|---|
| requirements-public.txt | Recommended local public snapshot | Demo constraints plus document tools |
| requirements.txt | Source spreadsheets, time zones and local DuckDB | Base |
| requirements-demo.txt | Served application, synthetic builder and tests | Base plus runtime dependencies |
| requirements-demo.lock | Exact resolved demo versions | Supply with `-c` alongside the demo requirements |
| requirements-documents.txt | PDF extraction, RapidOCR, embedding inference | Base |
| requirements-feasibility.txt | Docling parsing and offline feasibility experiments | Documents |
| requirements-copilot.txt | LangGraph, validation, vector search and optional provider adapter | Feasibility |
| requirements-intelligence.txt | NetworkX and intelligence workflows | Copilot |
| requirements-web.txt | Full Python service with research extras | Intelligence, FastAPI, Ollama and test tooling |
| requirements-databricks.txt | SQL connector and MLflow tooling | Copilot |
| requirements-spark-validation.txt | Separate local Spark checks requiring a compatible JVM | Base |

The frontend uses `web/package-lock.json` with `npm ci --prefix web`. Do not combine all Python profiles by default. The demo intentionally avoids heavy OCR, notebook and Spark packages.

## Optional services and boundaries

- **Qwen and E5.** See the [local setup](../README.md#12-getting-started). Model inference is optional. The existing hosted provider adapter is opt-in and unnecessary for these instructions. No API key ships in this package.
- **Feedback.** Read-only is the default. For a disposable full-snapshot review on localhost ports 3000 and 8000, export `PROCUREIQ_LOCAL_REVIEW=1` and `PROCUREIQ_APP_STORAGE="$(mktemp -d)"` in the API shell before startup. Retain that directory across restarts. Only use this mode on a trusted, private machine. A separate token-authorized path exists. Never publish review state or tokens.
- **Databricks.** Start with a prepared local release and the validated upload manifest. For a full API with the connector, install both `requirements-web.txt` and `requirements-databricks.txt` in the same environment. Use an authorized SQL warehouse, OAuth, `DATABRICKS_SERVER_HOSTNAME`, `DATABRICKS_HTTP_PATH`, `PROCUREIQ_DATABRICKS_CATALOG` and `PROCUREIQ_DATA_BACKEND=databricks`. Check the [connector](../procureiq/copilot/lakehouse.py) for schema and release matching. The [job](../databricks/jobs/phase6b.json) and notebook sources require workspace-specific preparation. The synthetic demo always selects DuckDB. API readiness alone cannot establish remote connectivity.
- **Rebuilding.** The [data guide](data-pipeline.md#reproduction-boundary) distinguishes public reconstruction from research-only artifacts. Run the [regression checks](evaluation.md) separately for read-only and write-enabled feedback configurations. Keep the environment at `.venv` because several browser tests invoke that interpreter directly.
