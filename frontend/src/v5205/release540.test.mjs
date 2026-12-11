import test from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {fileURLToPath} from 'node:url';
test('cohort scenes show actual enrollment bins and status denominators, and switch to study evidence',async()=>{
 const out=await build({entryPoints:[fileURLToPath(new URL('./scienceEvidence.ts',import.meta.url))],bundle:true,format:'esm',write:false});
 const {evidenceSteps}=await import('data:text/javascript;base64,'+Buffer.from(out.outputFiles[0].contents).toString('base64'));
 const overview={dataset:{id:'test-source',row_count:6},quality:{missingness:{enrollment:1}},phase_counts:{},status_counts:{COMPLETED:4,RECRUITING:2}};
 const cohort=evidenceSteps(overview,undefined,undefined,{labels:['0–49','50–99'],values:[2,3],reporting_rows:5});
 assert.match(cohort.find(s=>s.id==='enrollment-bands').caption,/3 trials.*50–99.*5 of 6/);
 assert.match(cohort.find(s=>s.id==='registry-status').caption,/4 of 6/);
 const study=evidenceSteps(overview,{nct_id:'A',primary_outcomes:0,number_of_arms:2,phase:'Unknown',status:'Unknown'});
 assert(study.some(s=>s.id==='design-counts'&&s.caption.includes('Primary outcomes: 0')));
 assert(!study.some(s=>s.id==='enrollment-bands'));
});

