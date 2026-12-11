# Clinical Trial Intelligence v5.3.1 public-evidence validation

All 11 reviewer comments are addressed in the manuscript or point-by-point response. Nine have verified supporting evidence. The operating-point study produced a negative result under the modeled conditions. The external PCI study establishes study-level comparisons while exact rated revisions remain unverified.

## Prolonged-duration alerts

The outcome is total duration greater than 1,105 days. The analysis concerns prolonged duration and cannot determine delay against a sponsor's planned completion date.

| Published source | Finding used in the evaluation |
|---|---|
| Minnesota 2022 feasibility study | About five specialists managed the workflow. The team reviewed up to two drafts per week with a cross-disciplinary panel, taking six working days from a draft. The authors reported 116 completed reviews through 2021. |
| Minnesota 2026 feasibility update | Reports a 90-minute multidisciplinary discussion and 186 feasibility reviews to date. Discussion time excludes preparation, scheduling, reporting and follow-up. |
| Siglinsky et al. | Oncology resource planning incorporates differing workloads from active and follow-up patients as well as trial changes. Staffing models need local workload measurements. |
| ASCO feasibility statement | Redundant feasibility assessments are resource intensive. The task force proposed standardizing communications, forms and questions. |
| Gloy et al. | Found ten public feasibility checklists spanning seven domains. The review identified no published user testing or validation of those checklists. |
| CapaCiTY SWAT | Eligible populations were overestimated. Two trials had six active recruiting sites against ten intended. Recruitment-period extensions were used when adding sites was infeasible. |
| Decision curve analysis | Decision thresholds reflect relative consequences of actions. Using an uncalibrated model score as a probability threshold would misstate that tradeoff. |

[Minnesota workflow](https://pmc.ncbi.nlm.nih.gov/articles/PMC10337011/) · [Minnesota follow-up](https://doi.org/10.1017/cts.2026.10606) · [Staffing study](https://pmc.ncbi.nlm.nih.gov/articles/PMC12434995/) · [ASCO](https://doi.org/10.1200/OP.20.00821) · [Feasibility checklists](https://pmc.ncbi.nlm.nih.gov/articles/PMC9118562/) · [CapaCiTY](https://pmc.ncbi.nlm.nih.gov/articles/PMC11566598/) · [Decision curve analysis](https://pmc.ncbi.nlm.nih.gov/articles/PMC2577036/)

The nine scenarios cross 10, 25 and 50 trials screened weekly with 0.5, 1 and 2 spare full-review slots weekly. Two slots were a scenario upper bound informed by published throughput. The actual available spare capacity remains unknown. A full discussion occupies 1.5 elapsed hours and uses 7.5 person-hours when five attendees are assumed. The study reports approximately five specialists coordinating the service. Meeting attendance in the scenarios is an independent assumption. A 50% sensitivity target serves as a research planning criterion.

New plain and class-balanced structured boosting models fitted 8,806 earlier training records. The threshold grid ran from 0.00 through 1.00 using 4,624 later development records and 173 prolonged events. Development AP was 0.1547 for the released classifier, 0.1495 for plain boosting and 0.1415 for balanced boosting. Archived validation scores include CatBoost, linear, text and late-fusion branches. The late-fusion branch achieved AP 0.1692 on development data. Decision curves require calibrated probabilities in the intended setting. The decision-cost sensitivity uses assumed ratios of 1, 5, 10 and 20 units for a missed prolonged trial per false alert.

Thresholds were selected by maximizing true detections within the development workload cap. The policy and candidate model hashes were saved before evaluation. The new comparisons reuse the 2022 and 2023 ID-disjoint cohorts from the original frozen study, so this analysis is a follow-on evaluation on previously examined cohorts. The original frozen cohort statistics reproduced. Both cohorts have heavily selected resolved case mixes. Unresolved cases were included in total flagged reviews, and the false-alert bounds assign them first no false alerts and then all unresolved alerts as false. Confidence intervals use Wilson intervals for observed rates. Transport estimates use the original observed retrospective prevalence of 266 of 8,299 with class-conditional rates and should be interpreted cautiously given only 29 confirmed negatives.

| Cohort | Screened | Resolved | Sensitivity at 0.47 (95% CI) | Precision among resolved | False-alert bounds per 100 screened | All alerts per 100 screened | Discussion hours per 100 | Observed misses |
|---|---:|---:|---|---:|---|---:|---:|---:|
| 2022 | 1,945 | 852 | 56.96% (53.60–60.25) | 99.79% | 0.05–22.31 | 47.15 | 70.72 | 365 |
| 2023 | 2,558 | 642 | 56.73% (52.79–60.58) | 98.59% | 0.20–31.78 | 45.47 | 68.20 | 267 |

None of the 27 model/scenario pairs met both observed review capacity and assumed sensitivity in either cohort. Even at the most permissive assumption of two slots for ten weekly screens, the three candidates projected approximately 4.25 to 7.39 alerts weekly in these samples. The study supports declining to recommend a clinical cutoff from current evidence.

## Independent protocol complexity comparison

The report corpus spans multiple 3CTN scoring eras. The current guidelines rate operational oncology complexity, including elements the CTI fixed score does not measure. The analysis preserved unmodified published categories. Raw repeated records were retained for provenance. Exact duplicates were removed using NCT ID, normalized sponsor label and substudy marker. Ambiguous duplicate NCT groups, explicit substudy records, non-NCT records and special category values were kept in the inventory and left out of the whole-study ordinal comparison.

278 PDF rating rows yielded 243 distinct NCT/label/substudy records. Of those, 228 met the rules for study-level comparison. The pinned historical archive held 14,987 eligible public version records across 237 linked NCT IDs. The primary analysis used the last valid public registry snapshot available at the beginning of each reporting period. The secondary analysis used the version through the reporting-period end. These are versioned registry records with dated public provenance. The individual rating sources give no matched amendment identifier.

| Registry anchor | Inputs | N | Spearman rho (95% CI) | Kendall tau-b | Quadratic weighted kappa | Exact class agreement |
|---|---|---:|---|---:|---:|---:|
| Period beginning | Four | 194 | -0.057 (-0.193 to 0.088) | -0.044 | 0.011 | 23.71% |
| Period beginning | Six | 163 | 0.287 (0.138 to 0.430) | 0.227 | 0.162 | 36.81% |
| Period end | Four | 213 | -0.058 (-0.192 to 0.082) | -0.045 | 0.010 | 24.41% |
| Period end | Six | 182 | 0.283 (0.140 to 0.416) | 0.224 | 0.161 | 36.81% |

Comparisons used fixed thresholds and weights and 2,000 trial-level bootstrap draws. Eligibility count was reconstructed only when both headings and explicit top-level lists were available. The eligibility-text proxy was mean words per sentence. The four- to six-input comparisons differ in eligibility, so the differences cannot establish a causal advantage for the two extra features. Complete-case calculations, equal weights, and one-at-a-time 25% perturbations are in the results. No weights were tuned on 3CTN. The original threshold above 70 remains unchanged.

The live 3CTN Power BI index displayed 886 portfolio trials and individual detail ratings. The public view exposed no bulk rating export or rated amendment identifier. The project used the quarterly PDF tables for the reproducible cohort. Willigers Additional File 3 provided 16 sets of before/after consensus scores. The existing 13 public PDFs were re-inspected. No exact rated version could be verified. The Italian OPAL paper reports that individual data are available from the corresponding author. The supplied AACT snapshot URL returned 404. The public Zenodo mirror provided the September 27, 2024 design-group table, with 214 linked NCT IDs. The file passed the depositor's MD5 check and received a local SHA-256. Historical snapshots for the primary analysis came from the previously approved Anamnesis archive. The ClinicalTrials.gov API retrieval verified 237 study records and 19 linked PDF files. CTIS and the Hugging Face corpus help locate documents and give no linkage from an expert rating to the assessed revision.

[3CTN reports](https://3ctn.ca/our-impact/3ctn-reports/) · [3CTN rating guidelines](https://3ctn.ca/wp-content/uploads/2022/08/Portfolio-Weighting-Guidelines-v3.0.pdf) · [Willigers et al.](https://doi.org/10.1186/s12874-025-02652-9) · [Italian OPAL](https://doi.org/10.1007/s43441-026-01006-x) · [Zenodo AACT snapshot](https://zenodo.org/records/13984069)

## Reproduction and data limits

The manifests identify failed retrieval routes, successful alternate sources, hashes and license notes. The project preserves its original models and cohorts. Research analyses use separate scripts and output files. Raw third-party documents are retained locally when redistribution terms are unclear. Derived outputs disclose estimated values, coverage, sample selection and missing data. The header-only verified-version CSV records zero eligible matches.
