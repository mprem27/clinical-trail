# V5.4.1 requirements traceability

Status applies to the current development snapshot. Historical evidence remains identifiable by version.

| Brief requirement | State | Evidence and next verification |
|---|---|---|
| Separate verified development workspace | VERIFIED | The V5.4.0 release SHA-256 and 1,204 payload checksums matched during extraction. |
| Branding, native startup, authentication and credential setup | PARTIALLY IMPLEMENTED | Baseline code is present. Replay application, sign-in and report surfaces for the new version. |
| Registry import, protocol analysis, prediction and scientific visualizations | PARTIALLY IMPLEMENTED | V5.4.0 runtime results document the existing workflows. Verify V5.4.1 changes against public records and protocols. |
| Public source paging and citation retrieval | VERIFIED | Direct API checks retrieved distinct pages from ClinicalTrials.gov and Europe PMC. Chrome verified registry paging and a Europe PMC bookmark using a live citation. |
| Held-out duration and 0.50 risk benchmark | VERIFIED | The original prediction file reproduced 8,299 records, 244.26 days MAE, 20.68% sensitivity and 17.68% precision in R. Confirm cutoff from actual outcome labels. |
| Release-level science, review policy and model selection | PARTIALLY IMPLEMENTED | See reviewer_validation/final_results. Reproduce budgets, assumptions and uncertainty against versioned cohorts. |
| Participant transformation and SAS transport | PARTIALLY IMPLEMENTED | Verified DM and ADSL drafts, matching Define-XML, a participant summary and a missing-input listing on the synthetic fixture. Other domains and SAS import remain open. |
| Independent clinical dataset validation | PARTIALLY IMPLEMENTED | Ran CORE and Pinnacle 21 Community on the same synthetic DM XPT and imported the resulting reports. See `docs/v541-validator-replay.json`. Broader validation on complete study packages remains open. |
| Standards metadata and controlled terms | PARTIALLY IMPLEMENTED | Catalog, SDTMIG, CDASHIG, ADaMIG and dated terminology codelists use a server key. Chrome verified the missing-key state. Live CDISC access remains untested. |
| TxGemma | NOT IMPLEMENTED | Model cards identified through Hugging Face. Entitlement, model suitability, device capacity, verified local execution and task evaluation still required. |
| Complete manual interaction inventory and final delivery | NOT IMPLEMENTED | Existing RUN-AND-TEST.md is the mechanical baseline. Capture V5.4.1 screenshots and the final interaction inventory. |

## Reviewer evidence

The requests below come from page 2 of the original ICAAIC-198 acceptance letter. The baseline result artifacts are in reviewer_validation/final_results. An experimental or manuscript result remains linked to its original version.

| Review | Request from acceptance letter | Evidence, manuscript location and remaining work | State |
|---|---|---|---|
| R1.1 | Evaluate selected models on a new, untouched temporal cohort. | Sections IX–X and V7_Temporal_Validation_Results.csv describe the frozen 4,503-trial cohort. Replicate outcome coverage and uncertainty. | PARTIALLY IMPLEMENTED |
| R1.2 | Explain 20.68% sensitivity despite 94.37% accuracy, and justify operating points across cohorts. | Section X, R1_Review_Budgets.csv and the new retrospective replay cover threshold and workload scenarios. Actual reviewer capacity and consequences of acting on alerts remain unmeasured. | PARTIALLY IMPLEMENTED |
| R1.3 | Investigate duration errors by subgroup and range given near-zero R² and modest RMSE change. | Section X, the frozen model analysis and the new script replay report duration ranges. Recheck phase-stratified errors with the same manifest. | PARTIALLY IMPLEMENTED |
| R1.4 | Reconstruct predictors available at trial initiation and reassess baseline-only performance. | Sections III and IX, final_temporal_validation.py and the independent cohort contain strictly pre-start inputs. Replay outside the inspected benchmark. | PARTIALLY IMPLEMENTED |
| R1.5 | Address the 35 missing PCI points and validate weights against independent expert assessments. | Section IV and PCI_Weight_Validation_Results.csv describe external ratings and partial exact-feature profiles. Independent score linkage to the exact rated revision remains unresolved. | PARTIALLY IMPLEMENTED |
| R1.6 | Proofread sentence construction and grammar. | Acceptance document and revised manuscript located. Final proofread remains open. | PARTIALLY IMPLEMENTED |
| R2.1 | Enlarge Figure 7 and dashboard labels. | Revised figure and reports located. Verify both panels in the latest compiled PDF. | PARTIALLY IMPLEMENTED |
| R2.2 | Consistently distinguish the two PCI scores. | Section IV and the workbench export paths distinguish fixed-reference and training-relative PCI. Verify across exports by replay. | PARTIALLY IMPLEMENTED |
| R2.3 | Reconcile Table 1 and Section X eligibility count wording. | Table 1 and Section X distinguish length measures from unavailable numeric criterion counts. Compare with the source dictionary and Protocol Evidence. | PARTIALLY IMPLEMENTED |
| R2.4 | Clarify the duration and phase benchmark cohorts. | Sections IX–X report separate denominators. The frozen registry replay records 8,299 duration and 8,133 phase test records. The duration count was independently reproduced. | PARTIALLY IMPLEMENTED |
| R2.5 | Standardize IEEE reference initials, conference titles, publication details and DOI presentation. | Revised bibliography found. Compare its current entries with primary sources and the applicable reference guide. | PARTIALLY IMPLEMENTED |
