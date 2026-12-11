# Frozen duration and risk benchmark replay

The Python replay verified the archived test IDs against the model manifest and independently checked all outcome labels against observed durations greater than 1,105 days. No fitting occurred. The original model branch was design_task_selected, with 8,299 trials and 266 prolonged events. Mean absolute error was 244.26 days, RMSE was 313.71 days and median absolute error was 187.86 days.

At the recorded 0.50 risk cutoff, the prediction flagged 311 trials. Of those, 55 were prolonged and 256 were false alerts. The model missed 211 prolonged trials, or 79.32%. A base-R check reproduced these values.

| Hypothetical maximum reviews per 100 screened | Reviews used | Prolonged trials found | False alerts | Prolonged trials missed |
|---:|---:|---:|---:|---:|
| 5 | 414 | 63 | 351 | 203 |
| 10 | 829 | 106 | 723 | 160 |
| 20 | 1,659 | 167 | 1,492 | 99 |

Each budget ranks the entire frozen test cohort by risk, resolves ties by NCT ID and takes the integer floor of the available slots. The cohort-level exercise assumes all scores are available together. These budgets are research assumptions. The separate temporal evidence uses arrival-based review policies and includes unresolved outcomes. Clinical benefit remains unmeasured.

Run from the project folder with the existing Python research dependencies.

```powershell
python scripts/replay_v541_benchmark.py --output replay-results.json
```

The retained JSON in this directory records the input digests, confidence intervals, duration ranges and additional classification metrics. The existing reports under reviewer_validation/final_results are the source for prior independent temporal analyses.
