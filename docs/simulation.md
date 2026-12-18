# Replaying the design delay

Open Scenario Simulation and load the example. Set the start to December 17, 2026 and target to February 26, 2027. Choose Design consultancy, enter 10 days, accelerate by 7 and simulate. These are illustrative assumptions.

| Activity in sequence | Minimum | Most likely | Maximum |
|---|---:|---:|---:|
| Design consultancy | 12 | 21 | 32 |
| Tender preparation | 12 | 15 | 18 |
| Bid evaluation | 20 | 25 | 30 |
| Contract award | 8 | 10 | 12 |

All lags and baseline buffers are zero. Most likely inputs total 71 days. The median of the sampled sum need not equal that sum.

[Impact handler](../procureiq/api/twin_impact.py) deep-copies the plan and adds 10 days to the selected activity buffer in the delayed case and 3 in the accelerated case. Recovery is capped at the delay. Custom mitigation uses the confirmed changed plan with the delay applied.

[NetworkX analysis](../procureiq/intelligence/schedule.py) traces descendants and computes a critical path. The [NumPy engine](../procureiq/experiments/twin.py) shares activity draws across 10,000 trials per plan with seed 17. It transforms uniform draws through the triangular inverse distribution or uses a fixed duration. In topological order, start time is the latest predecessor finish plus its applicable lag. Completion includes the schedule buffer.

The observed medians were 71.429, 81.429 and 74.429 days. The interface rounds up fractional completion days for dates. The proportions finishing after day 71 were 53.59%, 99.12% and 75.85%. The full shift is expected on this serial path. A parallel branch with slack can absorb part of a delay. A descendant is highlighted only if it finishes later in at least one paired trial.

The Works, Goods and Consulting Services templates are editable planning examples. They carry no official timing requirements. The model does not independently validate resource capacity or the feasibility of an acceleration. [Regression scenarios](../tests/test_twin_impact.py)
