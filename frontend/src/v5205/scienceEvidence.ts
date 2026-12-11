import type {Dataset,Detail,Overview,Study} from '../types';
import type {ScienceStep,ScienceVisual} from './science/types';

export function evidenceSteps(overview:Overview,study?:Study,detail?:Detail|null,enrollment?:{labels:string[];values:number[];reporting_rows:number}):ScienceStep[]{
 const {dataset}=overview;
 const steps:ScienceStep[]=[];
 const source=`${dataset.id}${study?` · ${study.nct_id}`:''}`;
 function add(id:string,title:string,caption:string,kind:ScienceVisual['kind'],values:ScienceVisual['values']){
  steps.push({id,title,caption,focus:'overview',narration:caption,labels:[],visual:{kind,values,source}});
 }
 if(!study){
  const top=Object.entries(overview.phase_counts).sort((a,b)=>b[1]-a[1]);
  if(top.length){
   const values=top.slice(0,7).map(([label,value])=>({label:label.slice(0,60),value}));
   if(top.length>7)values.push({label:'Other recorded groups',value:top.slice(7).reduce((sum,[,value])=>sum+value,0)});
   add('recorded-phases','Recorded trial phases',`${dataset.row_count.toLocaleString()} source records. Each bar counts trials in a recorded phase group.`, 'counts',values);
  }
  const missing=overview.quality?.missingness?.enrollment;
  if(typeof missing==='number'&&Number.isInteger(missing)&&missing>=0&&missing<=dataset.row_count&&!dataset.is_fixture){
   add('enrollment-coverage','Enrollment completeness',`${missing.toLocaleString()} of ${dataset.row_count.toLocaleString()} source trials have no enrollment value.`, 'counts',
    [{label:'Reported enrollment',value:dataset.row_count-missing},{label:'Missing enrollment',value:missing}]);
  }
  if(enrollment && enrollment.reporting_rows>0){
   const bins=enrollment.labels.map((label,i)=>({label,value:enrollment.values[i]}));
   const largest=bins.reduce((a,b)=>a.value>=b.value?a:b);
   add('enrollment-bands','Reported enrollment by size',largest.value.toLocaleString()+' trials fall in the '+largest.label+' participant band. '+enrollment.reporting_rows.toLocaleString()+' of '+dataset.row_count.toLocaleString()+' trials report enrollment.', 'counts',bins);
  }
  const statuses=Object.entries(overview.status_counts||{}).filter(([label,count])=>count>0&&!['Unknown','Not reported'].includes(label)).sort((a,b)=>b[1]-a[1]);
  if(statuses.length){
   const values=statuses.slice(0,7).map(([label,value])=>({label,value}));
   if(statuses.length>7)values.push({label:'Other statuses',value:statuses.slice(7).reduce((sum,item)=>sum+item[1],0)});
   add('registry-status','Recorded trial status',statuses[0][1].toLocaleString()+' of '+dataset.row_count.toLocaleString()+' records report '+statuses[0][0]+'. Bars show registry status at the source snapshot.', 'counts',values);
  }
  return steps;
 }
 const recorded=detail?.study||study;
 const dateCells=[{label:'Recorded start',value:recorded.start_date},{label:'Recorded completion',value:recorded.completion_date}]
  .flatMap(item=>typeof item.value==='string'&&item.value?[{label:item.label,value:item.value}]:[])
  .sort((a,b)=>a.value.localeCompare(b.value));
 if(dateCells.length)add('dates','Recorded trial milestones',`${recorded.nct_id}. ${dateCells.map(item=>`${item.label}: ${item.value} (${item.value.length===10?'day':item.value.length===7?'month':'year'} precision)`).join('. ')}. ${dateCells.length===1?'The other milestone is unavailable.':''}`, 'timeline',dateCells);
 const design=[['Study arms',recorded.number_of_arms],['Primary outcomes',recorded.primary_outcomes],['Secondary outcomes',recorded.secondary_outcomes]].flatMap(([label,value])=>typeof value==='number'&&Number.isFinite(value)?[{label:String(label),value}]:[]);
 if(design.length)add('design-counts','Recorded protocol design',recorded.nct_id+'. '+design.map(v=>v.label+': '+v.value).join('. ')+'. Each count comes from the selected study.', 'counts',design);
 const prediction=detail?.prediction;
 if(prediction?.status==='available'&&typeof prediction.duration_days==='number'&&Number.isFinite(prediction.duration_days)){
  const values=[{label:'Estimated duration (days)',value:Math.round(prediction.duration_days*10)/10}];
  const lower=prediction.uncertainty?.lower_days,upper=prediction.uncertainty?.upper_days;
  if(Number.isFinite(lower)&&Number.isFinite(upper))values.push({label:'Interval lower bound (days)',value:Math.round(lower)},{label:'Interval upper bound (days)',value:Math.round(upper)});
  add('duration','Saved model estimate',`The ${prediction.model_name||'approved'} model estimates ${values[0].value.toLocaleString()} days. ${values.length>1?`The model interval spans ${values[1].value.toLocaleString()} to ${values[2].value.toLocaleString()} days. `:''}${prediction.prediction_scope||'Research planning estimate.'}`.slice(0,1400), 'estimate',values);
 }else add('study-source','Registry study record',`${recorded.nct_id}. Recorded phase: ${value(recorded.phase)}. Study status: ${value(recorded.status)}. ${prediction?.reason||'No duration estimate is available.'}`.slice(0,1400), 'estimate',
  [{label:'Recorded phase',value:value(recorded.phase).slice(0,80)},{label:'Study status',value:value(recorded.status).slice(0,80)}]);
 return steps;
}

function value(input:unknown){return input===null||input===undefined||input===''?'Not reported':typeof input==='number'&&!Number.isFinite(input)?'Unavailable':String(input)}
/** Only source/returned values become captions; no invented statistics or biology. */
export function scienceEvidence(dataset:Dataset,study?:Study,detail?:Detail|null){
 const current=detail?.study.nct_id===study?.nct_id?detail:null;
 const selected=current?.study||study;
 const source=['Source',`Dataset: ${dataset.name}`,`Dataset ID: ${dataset.id}`,`Records: ${dataset.row_count}`,`Source: ${dataset.source}`,
  `Source SHA-256: ${value(dataset.sha256)}`,dataset.is_fixture?'Software fixture; no scientific prediction is supported.':'Public or imported source records; current registry fields may be updated after study start.'];
 if(!selected)return {title:'Dataset processing and evidence',notes:['Context: dataset',source.join('\n'),
  'Recorded method\nSelect a study to connect this explanation to its protocol fields and approved saved model.',
  'Returned result\nDataset counts describe source records, not the number used to fit a model. No selected-study prediction is supplied.',
  'Interpretation\nThe processing scene is an illustration. Model accuracy requires labelled held-out evaluation in Settings → Model quality.'].join('\n\n')};
 const prediction=current?.prediction;
 const method=['Recorded method',`PCI score: ${value(current?.pci.score)}`,`PCI category: ${value(current?.pci.category)}`,
  `Approved model ID: ${value(prediction?.approved_model_id)}`,`Model branch: ${value(prediction?.model_name)}`,`Run ID: ${value(prediction?.run_id)}`];
 const result=prediction?.status==='available'?['Returned result',`Predicted total duration (days): ${value(prediction.duration_days)}`,
  `Prolonged-duration probability: ${value(prediction.probability)}`,`Prediction scope: ${value(prediction.prediction_scope)}`]:
  ['Returned result',prediction?.reason||'No prediction has been loaded for this selected study.'];
 return {title:selected.title.slice(0,160),notes:[`Context: study\nTopic: ${selected.title}\n${selected.brief_summary?.slice(0,1000)||''}`,
  [...source,`Study ID: ${selected.nct_id}`,`Recorded phase: ${value(selected.phase)}`,`Status: ${value(selected.status)}`,
   `Start date as reported: ${value(selected.start_date)}`,`Completion date as reported: ${value(selected.completion_date)}`].join('\n'),
  method.join('\n'),result.join('\n'),
  'Interpretation\nBiological shapes are educational schematics, not measured anatomy or model architecture. Prolonged duration is not delay against a planned schedule. Registry snapshots do not establish pretrial validation; model explanations do not establish causality.'].join('\n\n')};
}
