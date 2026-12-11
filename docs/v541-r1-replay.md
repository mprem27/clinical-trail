# R1 evidence replay

The local evidence archive contained 1,260 payload files. The importer verified all expected SHA-256 checksums. Its archive digest matched the receipt retained with the original R1 analysis.

The new workload and PCI sensitivity CSV files are byte-identical to the retained results in `reviewer_validation/final_results`.

| Table | SHA-256 |
|---|---|
| R1_Review_Budgets.csv | `fbfb72a1eb55255d1bc08ed66d0197dc5a4bb75cb0a87645d23626176c87667b` |
| R1_PCI_Robustness.csv | `effac282a2c876f1e783a1e247e2fa8e8d58411cd8a22b35165ea4ea533f3d4` |

## R1.2 workload under fixed review budgets

This table uses the frozen ranking policy. The counts distinguish known outcomes from selected trials whose outcome is unresolved. The full output also retains the alternative policies, scenario assumptions and uncertainty bounds.

| Cohort | Reviews per 100 | Screened | Reviewed | Known prolonged found | Known false alerts | Known prolonged missed | Selected with unresolved outcomes |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original temporal cohort | 5 | 4,503 | 225 | 119 | 0 | 1,350 | 106 |
| Original temporal cohort | 10 | 4,503 | 450 | 227 | 0 | 1,242 | 223 |
| Original temporal cohort | 20 | 4,503 | 900 | 405 | 2 | 1,064 | 493 |
| Expanded 2022–2023 cohort | 5 | 8,206 | 410 | 224 | 26 | 1,921 | 160 |
| Expanded 2022–2023 cohort | 10 | 8,206 | 820 | 413 | 53 | 1,732 | 354 |
| Expanded 2022–2023 cohort | 20 | 8,206 | 1,641 | 751 | 115 | 1,394 | 775 |

Actual review capacity, alert use and downstream benefit remain unmeasured.

## R1.5 PCI weight and completeness sensitivity

The 3CTN replay matched 55 complete profiles and 19 incomplete profiles. It ran 39 formulations, including equal weights, prespecified perturbations and component removal with and without renormalization. Fixed-reference PCI had a Spearman association of 0.196 with the recorded 3CTN operational category. Its bootstrap 95% confidence interval was −0.083 to 0.453. The equal-weight association was 0.138, with a 95% interval of −0.148 to 0.423.

One category changed across 55 paired registry comparisons. Verified links to exact independently rated protocol revisions remained at zero. These observations support sensitivity analysis on public study-level matches.

## Reproduce

From the V5.4.1 project folder, use the original local evidence archive with the existing Python research dependencies.

```powershell
python reviewer_validation/import_r1_evidence.py "C:\Users\malep\Downloads\R1_Clinical_Trial_Evidence_Data.zip" --destination ../tmp/r1-verified-input
python reviewer_validation/evaluate_r1.py --data ../tmp/r1-verified-input --output ../tmp/r1-reproduction
```

The import checks each file before use. The replay uses the frozen released model and evaluates alternate candidates offline.
