# Known issues and evidence gaps

- The historical risk cutoff of 0.50 missed 211 of 266 prolonged trials on the retrospective held-out set. Clinical alert benefit and operating capacity require evidence from the intended workflow.
- Public PCI comparisons include promising study-level links. The evidence package still records the exact rated-revision match gap.
- Layout extraction increased the KALOS excerpts from 19 to 126 across 192 pages. Automatic numeric PCI inputs remain unavailable. A revised extraction can be started from stored originals, with each review tied to its extraction revision.
- R 4.6.1 can load the core requested packages from the existing user library. renv and testthat remain unavailable in that library.
- CDISC Library entitlement still requires verification. CORE v1.0.0 and Pinnacle 21 Community 4.2.0.5013 were executed on the synthetic DM-only fixture. The report test lacked Define-XML, a study tagging file and the licensed MedDRA and SNOMED dictionaries.
- Participant mapping is currently limited to DM and ADSL drafts from the supplied CSV schema. It requires local R with haven and admiral. The standard Docker image has no bundled R runtime.
- The research Define-XML drafts passed schema checks on the synthetic fixture. A CORE run with the DM draft reported 13 issue rows and one execution error because rule `CORE-002001` tried to retrieve absent DMDUR metadata. The study tagging file remained unavailable.
- TxGemma access and suitability require model-card, license and hardware verification before selecting a local task.
- Live mail delivery, OCR, provider responses and Docker startup require separate acceptance checks. Native Windows verification is the initial target.
