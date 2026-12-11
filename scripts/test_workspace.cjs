/* Run against a disposable local workspace started in AUTH_MODE=local. */
const fs=require('node:fs'), path=require('node:path'), os=require('node:os');
const {createRequire}=require('node:module');
const assert=require('node:assert/strict');
const req=createRequire(path.resolve(__dirname,'../frontend/package.json'));
const {chromium}=req('playwright');
const url=new URL(process.env.CTI_TEST_URL||'http://127.0.0.1:8000');
assert(['127.0.0.1','localhost','[::1]'].includes(url.hostname),'Use an isolated local workbench');
const results=[], errors=[];
async function check(name,task){
 const start=Date.now();
 try{const details=await task();results.push({name,ok:true,details})}
 catch(e){results.push({name,ok:false,error:e.message.slice(0,650)})}
 const result=results.at(-1);
 result.seconds=(Date.now()-start)/1000;
 console.log(name,result.ok?'passed':result.error);
}
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.CTI_CHROMIUM_PATH||undefined});
 try{
  const page=await browser.newPage({viewport:{width:1366,height:900},reducedMotion:'reduce'});
  page.setDefaultTimeout(30000);
  page.on('pageerror',e=>errors.push(e.message));
  await page.goto(url.href);await page.getByRole('button',{name:'Open project',exact:true}).first().click();
  async function visit(route){await page.evaluate(r=>location.hash=r,route);await page.waitForFunction(r=>location.hash==='#'+r,route);await page.locator('main .loading-state').waitFor({state:'hidden',timeout:90000});}
  await visit('data');
  const records=['Study ID,Study Title,phase,enrollment,number_of_arms,primary_outcomes,secondary_outcomes,start_date,completion_date,completion_date_type,status'];
  // These 101 rows exercise software selection, never model quality.
  for(let i=1;i<=101;i++)records.push(['NCT'+String(i).padStart(8,'0'),'Software acceptance record '+i,i%2?'PHASE2':'PHASE3',100+i,2,1,2,'2020-01-01','2021-01-01','ACTUAL','COMPLETED'].join(','));
  await check('Preview, column mapping, import and auto-prediction',async()=>{
   await page.locator('input[type=file]').first().setInputFiles({name:'release-check.csv',mimeType:'text/csv',buffer:Buffer.from(records.join('\n'))});
   await page.getByRole('button',{name:'Preview and map columns'}).click();
   const preview=page.getByRole('region',{name:'Import preview'});
   await preview.getByRole('combobox',{name:'nct_id',exact:true}).selectOption('Study ID');
   await preview.getByRole('combobox',{name:'title',exact:true}).selectOption('Study Title');
   await preview.getByText('Correct source cells before import',{exact:true}).click();
   await preview.getByRole('spinbutton',{name:'Source row'}).fill('102');
   await preview.getByRole('combobox',{name:'Source column'}).selectOption('Study Title');
   await preview.getByRole('textbox',{name:'Replacement value'}).fill('Reviewed acceptance record 101');
   await preview.getByRole('button',{name:'Queue correction'}).click();
   await page.getByRole('button',{name:'Validate & import',exact:true}).first().click();
   await page.getByText(/100 of 101 matching studies processed/).waitFor({timeout:180000});
   return '101 rows imported, preview processed 100';
  });
  await check('Trial 101 and versioned CSV',async()=>{
   await page.getByLabel('Studies to score').selectOption('study');await page.getByLabel('Trial ID',{exact:true}).fill('NCT00000101');
   await page.getByRole('button',{name:'Predict now',exact:true}).click();
   await page.locator('.v5-prediction-detail h3').filter({hasText:'NCT00000101'}).first().waitFor({timeout:120000});
   const event=page.waitForEvent('download');await page.getByRole('button',{name:'CSV',exact:true}).first().click();
   const csv=fs.readFileSync(await(await event).path(),'utf8');
   assert(csv.includes('registry-duration-v5205')&&csv.includes('NCT00000101')&&csv.trim().split(/\r?\n/).length===2);
  });
  await check('Cohort paging and full export',async()=>{
   await page.getByLabel('Studies to score').selectOption('all');await page.getByRole('button',{name:'Predict now',exact:true}).click();
   await page.getByText(/101 of 101 matching studies processed/).waitFor({timeout:240000});
   const event=page.waitForEvent('download');await page.getByRole('button',{name:'CSV',exact:true}).first().click();
   const lines=fs.readFileSync(await(await event).path(),'utf8').trim().split(/\r?\n/).slice(1);
   assert.equal(new Set(lines.map(x=>x.split(',')[0])).size,101);
  });
  const routes={overview:'Overview',explorer:'Studies',predict:'Prediction Studio',protocols:'Protocol evidence','digital-twin':'Scenarios',models:'Model registry',assistant:'Research assistant',workspace:'Workspace settings','science-studio':'Science Studio',home:'Research home',sources:'Research sources',library:'Saved library','research-hub':'Research Hub',complexity:'Protocol complexity','formula-studio':'Formula Studio',experiments:'Experiments','validation-lab':'Validation Lab',academy:'Phase Academy','phase-model':'Phase model',data:'Data Manager','ai-pipeline':'Model pipeline','trial-timeline':'Trial timeline',xai:'Explainability',recruitment:'Recruitment','what-if':'What-If Lab',fusion:'Data fusion',roles:'Access control'};
  for(const [route,name] of Object.entries(routes)) await check('Open '+name,async()=>{
   await visit(route);
   const root=page.locator('main');
   await root.getByRole('heading',{name,exact:true}).first().waitFor();
   assert((await root.innerText()).length>50);
  });
  await check('Animation follows the selected cohort and trial',async()=>{
   await visit('science-studio');
   const studio=page.getByRole('region',{name:'Science Studio'});
   await studio.getByRole('button',{name:/Recorded trial phases.*101 source records/}).waitFor();
   await page.getByRole('combobox',{name:'Selected study for visualization'}).selectOption('NCT00000001');
   await studio.getByRole('button',{name:/Recorded trial milestones.*NCT00000001/}).waitFor();
  });
  await check('Dataset assistant count',async()=>{await visit('assistant');await page.getByRole('button',{name:'Look up answer'}).click();await page.getByText('101 trials match the filters out of 101 source records.').waitFor()});
  await check('Dataset assistant reads the corrected source row',async()=>{
   await page.getByRole('combobox',{name:'Question',exact:true}).selectOption('study');
   await page.getByRole('textbox',{name:'Trial ID'}).fill('NCT00000101');
   await page.getByRole('button',{name:'Look up answer'}).click();
   await page.getByText(/NCT00000101 · Reviewed acceptance record 101/).waitFor();
  });
  for(const width of [390,768,1366])await check('Customize graphs at '+width,async()=>{
   await visit('overview');await page.setViewportSize({width,height:900});
   await page.getByRole('button',{name:'Customize graphs'}).click();const dialog=page.getByRole('dialog',{name:'Customize overview graphs'});
   await dialog.getByRole('button',{name:'Apply'}).click();assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  });
  await check('Clinical tables',async()=>{await page.getByRole('button',{name:'Clinical tables',exact:true}).click();await page.getByRole('dialog',{name:'Clinical tables'}).getByRole('table').first().waitFor();await page.keyboard.press('Escape')});
  await check('Browser exceptions',async()=>assert.deepEqual(errors,[]));
 }finally{
  await browser.close();
  const dest=process.env.CTI_TEST_REPORT||path.join(os.tmpdir(),'cti-browser-check.json');
  fs.writeFileSync(dest,JSON.stringify(results,null,2));console.log(dest);
 }
 if(results.some(r=>!r.ok))process.exitCode=1;
})().catch(e=>{console.error(e.message);process.exitCode=1});

