const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {randomBytes} = require('node:crypto');
const {chromium} = require('../frontend/node_modules/playwright');

const testUrl = new URL(process.env.CTI_TEST_URL || 'http://127.0.0.1:8918');
assert(['localhost','127.0.0.1','[::1]'].includes(testUrl.hostname), 'Use an isolated loopback installation.');
assert(process.env.SETUP_TOKEN, 'Use the setup token of a fresh test installation.');
const base = testUrl.origin;
const title = 'Clinical Trial Intelligence Workbench';
const email = 'owner-v541@example.invalid';
const password = randomBytes(24).toString('base64url');
const screenshots = path.resolve(process.env.CTI_TEST_SCREENSHOTS || path.join(__dirname, '../docs/v541-ui'));

(async () => {
  fs.mkdirSync(screenshots, {recursive:true});
  const browser = await chromium.launch({channel:'chrome', headless:true});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:1000}});
    page.setDefaultTimeout(30000);
    const errors = [];
    page.on('pageerror', error=>errors.push(String(error)));
    await page.goto(base);
    assert.equal(await page.title(), title);
    await page.getByRole('heading',{name:'Set up your workbench'}).waitFor();
    assert.doesNotMatch(await page.locator('body').innerText(), /\bv(?:5|6)\.\d+\b/i);
    await page.screenshot({path:path.join(screenshots,'owner-setup.png')});
    await page.getByLabel('Your name').fill('Release QA');
    await page.getByLabel('Email address').fill(email);
    await page.getByLabel('Create a password').fill(password);
    await page.getByLabel('Setup token').fill(process.env.SETUP_TOKEN);
    await page.getByRole('button',{name:'Create owner account'}).click();
    await page.getByRole('heading',{name:'Projects',exact:true}).waitFor();
    await page.getByLabel('Project name',{exact:true}).fill('Release QA');
    await page.locator('form').getByRole('button',{name:'Create project',exact:true}).click();
    await page.getByRole('heading',{name:'Overview',exact:true}).waitFor({timeout:180000});
    assert.doesNotMatch(await page.locator('body').innerText(), /\bv(?:5|6)\.\d+\b/i);
    await page.screenshot({path:path.join(screenshots,'overview.png')});
    await page.getByRole('button',{name:'More tools'}).click();
    await page.getByRole('button',{name:'CDISC Standards'}).click();
    await page.getByRole('heading',{name:'CDISC Standards',exact:true}).waitFor();
    await page.getByRole('combobox',{name:'Metadata type'}).selectOption('sdtm-domain');
    await page.getByRole('textbox',{name:'SDTMIG version'}).fill('3.4');
    await page.getByRole('textbox',{name:'Domain code'}).fill('DM');
    await page.getByRole('button',{name:'Retrieve metadata'}).click();
    await page.getByRole('alert').filter({hasText:'Set CDISC_API_KEY'}).waitFor();
    await page.screenshot({path:path.join(screenshots,'standards-setup.png')});
    if (process.env.CTI_TEST_STANDARDS === '1') {
      const type = page.getByRole('combobox',{name:'Metadata type'});
      for (const [kind,label,expected] of [
        ['cdash-domain','CDASHIG version','2.1'],
        ['adam-structure','Data structure code','ADSL'],
        ['terminology-codelist','Codelist code','C66731'],
      ]) {
        await type.selectOption(kind);
        assert.equal(await page.getByRole('textbox',{name:label,exact:true}).inputValue(),expected);
        await page.getByRole('button',{name:'Retrieve metadata'}).click();
        await page.getByRole('alert').filter({hasText:'Set CDISC_API_KEY'}).waitFor();
      }
      await page.screenshot({path:path.join(screenshots,'standards-terminology.png')});
      console.log('CDASH, ADaM and controlled terminology forms displayed their defaults and server credential guidance.');
    }
    if (process.env.CTI_TEST_LIVE_REGISTRY === '1') {
      await page.getByRole('button',{name:'Research sources',exact:true}).click();
      await page.getByRole('textbox',{name:'Research search query'}).fill('NCT04609904');
      await page.getByRole('button',{name:'Search source',exact:true}).click();
      const result = page.locator('article').filter({hasText:'NCT04609904'});
      await result.getByText('Registry details',{exact:true}).click({timeout:45000});
      await result.getByText('Lead sponsor',{exact:true}).waitFor();
      await result.getByText('AstraZeneca',{exact:true}).waitFor();
      await page.screenshot({path:path.join(screenshots,'registry-lookup.png')});
      console.log('Live ClinicalTrials.gov returned NCT04609904 with source-linked registry details.');
    }
    if (process.env.CTI_TEST_SOURCE_PAGES === '1') {
      await page.getByRole('button',{name:'Research sources',exact:true}).click();
      const query = page.getByRole('textbox',{name:'Research search query'});
      const results = page.getByRole('region',{name:'Source results',exact:true});
      const articles = results.locator('article');
      await query.fill('stroke rehabilitation');
      await page.getByRole('button',{name:'Search source',exact:true}).click();
      await results.getByRole('button',{name:'Load more results',exact:true}).click({timeout:45000});
      await articles.nth(10).waitFor({timeout:45000});
      const trialIds = await articles.locator('code').allTextContents();
      assert.equal(new Set(trialIds).size,trialIds.length);
      await articles.first().scrollIntoViewIfNeeded();
      await page.screenshot({path:path.join(screenshots,'registry-second-page.png')});
      console.log('Chrome loaded two live ClinicalTrials.gov pages and kept each trial ID once.');
    }
    if (process.env.CTI_TEST_EPMC === '1') {
      await page.getByRole('button',{name:'Research sources',exact:true}).click();
      const sources = page.getByRole('group',{name:'Research source',exact:true});
      const query = page.getByRole('textbox',{name:'Research search query'});
      const results = page.getByRole('region',{name:'Source results',exact:true});
      const articles = results.locator('article');
      await sources.getByRole('button',{name:/Europe PMC/}).click();
      await query.fill(process.env.CTI_TEST_EPMC_QUERY || 'EXT_ID:38773058');
      await page.getByRole('button',{name:'Search source',exact:true}).click();
      await articles.first().waitFor({timeout:45000});
      if (process.env.CTI_TEST_EPMC_PAGES === '1') {
        await results.getByRole('button',{name:'Load more results',exact:true}).click({timeout:45000});
        await articles.nth(10).waitFor({timeout:45000});
      }
      assert.match(await articles.first().getByRole('link').getAttribute('href'), /^https:\/\/europepmc\.org\/article\//);
      await articles.first().getByRole('button',{name:'Save evidence',exact:true}).click();
      await articles.first().getByRole('button',{name:'Saved',exact:true}).waitFor();
      await articles.first().scrollIntoViewIfNeeded();
      await page.screenshot({path:path.join(screenshots,'europe-pmc-discovery.png')});
      console.log('Chrome retrieved and saved a live Europe PMC citation.');
    }
    if (process.env.CTI_TEST_PROTOCOL === '1') {
      await page.getByRole('button',{name:'Protocol Evidence',exact:true}).click();
      await page.getByLabel('Document title',{exact:true}).fill('Illustrative schedule');
      await page.getByLabel('Or paste protocol text',{exact:true}).fill(
        'STUDY DESIGN\nAn illustrative randomized study.\nINCLUSION CRITERIA\nAdults in the example cohort.\n'
        + 'Schedule of activities\nVisit 1 at Week 2. Review the example worksheet.'
      );
      await page.getByRole('button',{name:'Extract & save evidence',exact:true}).click();
      const outline = page.getByRole('region',{name:'Structured protocol evidence'});
      await outline.getByText('Inclusion criteria · page 1',{exact:true}).click();
      await outline.getByText('Adults in the example cohort.',{exact:true}).waitFor();
      await outline.getByText('Visit references (2)',{exact:true}).click();
      await outline.getByText('Week 2',{exact:true}).waitFor();
      await page.getByRole('button',{name:'Re-extract stored document'}).click();
      await page.getByText('The stored source produced the same extraction.',{exact:true}).waitFor();
      await page.getByLabel('Review rationale',{exact:true}).fill('Checked the illustrated page in the software-only protocol.');
      await page.getByRole('button',{name:'Record review',exact:true}).click();
      await page.getByText('Review status: accepted.',{exact:false}).waitFor();
      await outline.scrollIntoViewIfNeeded();
      await page.screenshot({path:path.join(screenshots,'protocol-outline.png')});
      console.log('Protocol outline, page citations, repeat extraction and human review passed in Chrome.');
    }
    if (process.env.CTI_TEST_CLINICAL === '1') {
      await page.getByRole('button',{name:'Clinical Programming',exact:true}).click();
      await page.getByRole('button',{name:'Download participant template',exact:true}).waitFor();
      const file = page.getByLabel('De-identified participant CSV');
      await file.setInputFiles(path.join(__dirname,'../data/sample/clinical-subjects-synthetic.csv'));
      const [archive] = await Promise.all([
        page.waitForEvent('download',{timeout:90000}),
        (async () => {
          const [response] = await Promise.all([
            page.waitForResponse(response => response.url().endsWith('/clinical-programming/subject-mapping'),{timeout:80000}),
            page.getByRole('button',{name:'Generate DM and ADSL drafts',exact:true}).click(),
          ]);
          assert.ok(response.ok(), `Subject mapping returned ${response.status()}: ${await (response.ok() ? '' : response.text())}`);
        })(),
      ]);
      await page.getByText('Downloaded both mapping drafts and the verification manifest.',{exact:true}).waitFor();
      assert.equal(archive.suggestedFilename(),'clinical-subject-mapping.zip');
      await archive.saveAs(path.join(screenshots,'clinical-subject-mapping.zip'));
      await page.screenshot({path:path.join(screenshots,'clinical-programming.png')});
      console.log('Clinical Programming ran the local R mapping and downloaded the ZIP in Chrome.');
    }
    if (process.env.CTI_TEST_CORE_REPORT || process.env.CTI_TEST_P21_REPORT) {
      await page.getByRole('button',{name:'Clinical Programming',exact:true}).click();
      const region = page.getByRole('region',{name:'Independent validation report',exact:true});
      await region.scrollIntoViewIfNeeded();
      if (process.env.CTI_TEST_CORE_REPORT) {
        await region.getByLabel('Validator report',{exact:true}).setInputFiles(process.env.CTI_TEST_CORE_REPORT);
        await region.getByRole('button',{name:'Import validation report',exact:true}).click();
        const summary = region.getByRole('region',{name:'Validation report summary',exact:true});
        await summary.getByText('14 issue summary rows · 20 reported occurrences',{exact:true}).waitFor();
        await summary.getByText('Skipped 395',{exact:true}).waitFor();
        await summary.scrollIntoViewIfNeeded();
        await page.screenshot({path:path.join(screenshots,'clinical-core-report.png')});
        console.log('Chrome imported the real CORE JSON report and displayed issue counts and skipped rules.');
      }
      if (process.env.CTI_TEST_P21_REPORT) {
        await region.getByRole('combobox',{name:'Validator',exact:true}).selectOption('pinnacle21');
        await region.getByLabel('Validator report',{exact:true}).setInputFiles(process.env.CTI_TEST_P21_REPORT);
        await region.getByRole('button',{name:'Import validation report',exact:true}).click();
        const summary = region.getByRole('region',{name:'Validation report summary',exact:true});
        await summary.getByText('23 issue summary rows · 24 reported occurrences',{exact:true}).waitFor();
        await summary.getByText('MedDRA not configured',{exact:true}).waitFor();
        await summary.scrollIntoViewIfNeeded();
        await page.screenshot({path:path.join(screenshots,'clinical-p21-report.png')});
        console.log('Chrome imported the Pinnacle 21 XLSX report and displayed its issue summary.');
      }
    }
    assert.equal((await page.request.get(base+'/api/v1/health')).ok(),true);
    assert.equal((await (await page.request.get(base+'/api/v1/health')).json()).version,'5.4.1');
    const quit = page.getByRole('button',{name:/sign out/i});
    await quit.first().click();
    await page.getByRole('heading',{name:'Welcome back'}).waitFor();
    assert.equal((await page.request.get(base+'/api/v5/standards/catalog')).status(),401);
    await page.getByLabel('Email address').fill(email);
    await page.getByLabel('Password',{exact:true}).fill('invalid-password');
    await page.getByRole('button',{name:'Sign in',exact:true}).click();
    await page.getByRole('alert').waitFor();
    await page.getByLabel('Password',{exact:true}).fill(password);
    await page.getByRole('button',{name:'Sign in',exact:true}).click();
    await page.getByRole('button',{name:'Open project',exact:true}).first().waitFor();
    assert.deepEqual(errors, []);
    console.log('Chrome verified owner setup, project navigation, version-free UI, standards missing-key state, logout, restricted access and login.');
  } finally {
    await browser.close();
  }
})().catch(error=>{console.error(error.message);process.exitCode=1});
