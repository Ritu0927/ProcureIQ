# Installation profiles and optional integrations

Use the [public-data quick start](../README.md#12-getting-started) in a clean clone. Source and dependency pins are versioned alongside the projected data. Publisher originals, generated databases, models and private reviews stay local.

## Python installation

For the complete public application, activate a fresh Python 3.13 environment in the repository root and run one command.

```sh
python -m pip install -r requirements.txt
```

The [root profile](../requirements.txt) includes the shared application packages and version constraints used by the synthetic demo, then adds RapidOCR and its pinned dependencies. Installing Python packages does not select the dataset. Follow the [public setup instructions](../README.md#12-getting-started) to prepare the data.

### Optional profiles

Use a separate environment for a narrower workflow. Run `python -m pip install -r requirements/demo.txt` for the fictional fixture, or substitute the appropriate path below. Pip resolves nested includes relative to the including file.

| Profile | Purpose | Includes |
|---|---|---|
| [requirements/demo.txt](../requirements/demo.txt) | Shared application runtime, fixture builder and regression tools | Base and [demo.lock](../requirements/demo.lock) constraints |
| [requirements/base.txt](../requirements/base.txt) | Spreadsheets, time zones and DuckDB | Core packages only |
| [requirements/documents.txt](../requirements/documents.txt) | PDF processing, OCR and embedding inference | Base |
| [requirements/feasibility.txt](../requirements/feasibility.txt) | Docling, modeling and experiment charts | Documents |
| [requirements/copilot.txt](../requirements/copilot.txt) | Research tools for orchestration and vector search | Feasibility |
| [requirements/intelligence.txt](../requirements/intelligence.txt) | Dependency graph analysis | Copilot |
| [requirements/web.txt](../requirements/web.txt) | Python API with research extras | Intelligence |
| [requirements/databricks.txt](../requirements/databricks.txt) | SQL connector and MLflow tooling | Copilot |
| [requirements/spark-validation.txt](../requirements/spark-validation.txt) | Local Spark checks with a compatible JVM | Base |

The frontend uses `web/package-lock.json` with `npm ci --prefix web`. Do not combine all Python profiles by default. The demo intentionally avoids heavy OCR, notebook and Spark packages.

## Optional services and boundaries

- **Qwen and E5.** See the [local setup](../README.md#12-getting-started). Model inference is optional. The existing hosted provider adapter is opt-in and unnecessary for these instructions. No API key ships in this package.
- **Feedback.** Read-only is the default. For a disposable full-snapshot review on localhost ports 3000 and 8000, export `PROCUREIQ_LOCAL_REVIEW=1` and `PROCUREIQ_APP_STORAGE="$(mktemp -d)"` in the API shell before startup. Retain that directory across restarts. Only use this mode on a trusted, private machine. A separate token-authorized path exists. Never publish review state or tokens.
- **Databricks.** Start with a prepared local release and the validated upload manifest. For a full API with the connector, run `python -m pip install -r requirements/web.txt -r requirements/databricks.txt` in the same environment. Use an authorized SQL warehouse, OAuth, `DATABRICKS_SERVER_HOSTNAME`, `DATABRICKS_HTTP_PATH`, `PROCUREIQ_DATABRICKS_CATALOG` and `PROCUREIQ_DATA_BACKEND=databricks`. Check the [connector](../procureiq/copilot/lakehouse.py) for schema and release matching. The [job](../databricks/jobs/phase6b.json) and notebook sources require workspace-specific preparation. The synthetic demo always selects DuckDB. API readiness alone cannot establish remote connectivity.
- **Rebuilding.** The [data guide](data-pipeline.md#reproduction-boundary) distinguishes public reconstruction from research-only artifacts. Run the [regression checks](evaluation.md) separately for read-only and write-enabled feedback configurations. Keep the environment at `.venv` because several browser tests invoke that interpreter directly.
