# Design decisions and review questions

| Alternative | Choice in this build | What could change the decision |
|---|---|---|
| Let the model write arbitrary SQL | Approved calculations with explicit scope and eligibility | Expand only with independently reconciled query cases |
| Use one retrieval score | RRF over lexical and focused semantic ranks | Test a larger labeled corpus at the actual display cutoff |
| Ask for free-form investigation summaries | Select traceable sentences and preserve source links | Specialist review of omissions and anticipated versus observed labels |
| Remote inference by default | Optional local model with evidence-matched fallback | Measure latency, fallback frequency and useful answer coverage |
| One deterministic finish date | Paired distribution comparisons | Validate input ranges against reliable duration histories |

These are design rationales. Only the experiments reported in [evaluation](evaluation.md) support measured comparisons.

## Questions for procurement specialists

- Which approval steps can proceed concurrently, and which require formal clearance?
- When is a cross-sector analogy close enough to justify a preventive check?
- Which plan revisions require a confirmed activity reference before comparing status?
- What evidence would justify transferring a project observation to a contract?

Until those questions are independently reviewed, treat queue rankings as triage, recommendations as hypotheses and simulation outputs as conditional estimates.
