# Evaluation and verification

## Original snapshot and test provenance

The public-data baseline was frozen on 26 November 2026. The existing original API returned 28,270 projects, 287,003 signed contract keys and USD 134,303,597,682.27 in eligible reported allocations across 285,181 eligible contracts. The warehouse reconciliation retained 1,822 held contracts outside the value aggregate. The figures are reported awards with original allocation treatment.

The retained retrieval comparison records 9 hits in 12 provisional exact-anchor questions for the corrected hybrid method and 7 in 12 for BM25. The 85% acceptance target was unmet. This is a query-set result with small-sample uncertainty and provisional labels.

Live Databricks evidence recorded seven matched SQL groups, nine additive objects and five source-consistency checks. The 101 matches and 28 quality checks from the earlier workspace release were operator reported. The local validation artifact records 28 rule results with zero violations. The prior local regression of the original application ran all 68 Python tests and five subtests, plus seven Chrome Playwright tests using the original frozen releases, isolated synthetic review feedback, and local Ollama. No fresh Databricks connection was made for this portfolio review.

The model experiment used a bounded, attributed synopsis over selected excerpts. It measured source fidelity and fallback behavior on a small set; it did not establish general answer quality. The Digital Twin runs a seeded Monte Carlo simulation. Forecasting, calibrated risk scores and causal attributions remain proposed.

## Portfolio copy

The browser checks exercise the synthetic dashboard, Detective and evidence linking, Copilot and attention, the Twin, reports, and transparency. Use the running API and frontend from the README, then run:

```sh
(cd web && npm exec playwright install chromium)
npm test --prefix web
```

The synthetic browser checks target `http://127.0.0.1:3001`. Use `PROCUREIQ_CHROME_CHANNEL=chrome` to use an existing local Chrome in place of Playwright Chromium.

Screenshots are captures of the running portfolio copy with fictional records. Evaluation totals are reported in the README and do not appear in the synthetic transparency screen as measurements of the demo.

### Local synopsis trade-off

The archived model comparison ran six evidence-bounded questions per model. The automated exact-span checks supported all six outputs for each model. Provisional topic checks found 3/6 hits for Qwen2.5 0.5B and 5/6 each for Qwen2.5 1.5B and Llama 3.2 3B. Median local runtimes were 1.978 s, 3.106 s, and 4.663 s respectively. The pilot selected Qwen2.5 1.5B for the observed topic-match and latency trade-off. The experiment used automated checks on one machine and does not establish independent accuracy or general usefulness.

The [aggregate provenance record](evaluation-provenance.json) gives the counts and SHA-256 identifiers for the retained source artifacts.

The final portfolio run passed **45 Python tests and 5 subtests**, with **27 skips** for optional frozen-data paths. The production build and all **7 Chrome browser tests** passed with the fictional hybrid index, an isolated review token, and a local Ollama 0.5B model. The browser suite exercised the model off the default startup path; the normal first run remains extractive without generation.
