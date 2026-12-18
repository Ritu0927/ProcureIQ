# How a request reaches evidence

[Product overview](../README.md) · [FastAPI entry point](../procureiq/api/main.py) · [Web client](../web/app/page.tsx)

| Entry | Execution | Boundary |
|---|---|---|
| Portfolio and queue | Next.js forwards API requests to FastAPI. Local SQL filters a signed-award cohort. | Scope and exclusions travel with the answer. |
| Copilot | LangGraph runs `propose_intent → route → collect → verify_and_render`. | The model can suggest an interpretation. Approved tools own the calculation. |
| Project Investigation | Project records and dated events join a separate, scoped knowledge request. | A missing document leaves the timeline usable. |
| Document Library | Document versions, evidence units and comparisons identify each side independently. | An uncertain activity match remains visible for confirmation. |
| Preventive Review | The package and explicit constraint drive a historical search and a guarded checklist request. | Advice depends on matching evidence. |
| Digital Twin | FastAPI validates the submitted plan, builds three cases and calls the schedule engine directly. | No inference service is required for numerical results. |

The browser retains explicit workspace context for handoffs. Follow-ups reuse structured scope from a successful answer. Document context can select a version. A scoped financial filter and document availability are different things.

The Next.js rewrite uses `PROCUREIQ_API_URL` at build time. Keep secrets server-side. A local request can involve a 25-second interpretation call followed by a 45-second synopsis call. The rewrite proxy allows 90 seconds so the API has time to return evidence or an extractive fallback under load. DuckDB releases and the keyword index are opened for reading. Local review state is separate and writes may be disabled. The review-history screenshot used a disposable local store.

No Databricks cluster is required for this path. Offline release preparation, optional model inference and review storage have separate failure modes. See [data preparation](data-pipeline.md) and [retrieval](retrieval-and-rag.md).
