// Optional offline browser regression suite. Requires Playwright and Chromium.
// Run node tests/pilot-ui.cjs; set CHROME_PATH to use an installed Chrome. CI runs it too.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const origin = 'http://127.0.0.1:18765';
const text = 'The sample contained two groups. Researchers compared both results after the survey.';
const docs = ['A','B'].map(id => ({
  id, created:1700000000, title:'Sample draft '+id, versions:[{id, reviewed:true}]
}));

async function run(browser) {
  const page = await browser.newPage({viewport:{width:1366,height:840}});
  page.setDefaultTimeout(4000);
  const errors = [], sent = [];
  let configured = true, signedIn = true, expired = false, detector = {id:'test',version:'1',limitations:[]};
  let delayPreview;
  page.on('pageerror', e => errors.push(e.message));
  await page.route('**/*', async route => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.origin !== origin) {
      errors.push(url.origin);
      return route.abort();
    }
    const key = url.pathname;
    if (['/','/static/app.css','/static/app.js','/static/privacy.html'].includes(key)) {
      return route.fulfill({path:path.join(__dirname,'..',key==='/'?'static/index.html':key.slice(1))});
    }
    let json;
    if (key==='/api/me') json={authenticated:signedIn,name:'Tester',detector,web_search_configured:configured,grammar:{version:'test',variants:{'en-GB':'British English','en-US':'American English'},disabled_rules:{EN_QUOTES:'curly quotes'},disabled_categories:{}}};
    else if (key==='/api/documents') json=docs;
    else if (key==='/api/logout') { signedIn=false; json={}; }
    else if (key==='/api/jobs' && expired) {
      signedIn=false;
      return route.fulfill({status:401,json:{detail:'AUTH_REQUIRED: Sign in to continue.'}});
    }
    else if (key==='/api/jobs') json=[{kind:'rewrite',state:'succeeded',id:'review',created:1700000000},{kind:'grammar',state:'succeeded',id:'grammar1',version:'B',created:1700000001}];
    else if (key==='/api/jobs/grammar1') json={kind:'grammar',version:'B',config:{language:'en-US'},result:{version_id:'B',checked_words:13,variant_label:'American English',issues:[
      {id:'g1',start:11,end:20,original:'contained',message:'Use the present tense here?',kind:'grammar',replacements:['contains']},
      {id:'g2',start:11,end:24,original:'contained two',message:'Overlapping problem.',kind:'style',replacements:['had two']},
      {id:'g3',start:33,end:44,original:'Researchers',message:'Possible spelling mistake.',kind:'spelling',replacements:['Researcher']}]}};
    else if (key==='/api/grammar') { sent.push(req.postDataJSON()); json={job_id:'grammar2'}; }
    else if (key==='/api/grammar/grammar1/accept') { sent.push(req.postDataJSON()); json={version_id:'A'}; }
    else if (key==='/api/jobs/review') json={kind:'rewrite',version:'A',config:{start:0,end:text.length,protected:['two groups']},result:{
      original:text, revised:'The sample contained three groups.', diff:[],
      preservation:{changes:[{action:'removed',category:'written_numbers',value:'two',count:1}]}
    }};
    else if (key.endsWith('/passages')) json=[{text,words:13,location:'Line 1',start:0,end:text.length}];
    else if (key.endsWith('/search-preview')) {
      if (delayPreview) await delayPreview;
      json={queries:['Sample excerpt']};
    } else if (key.startsWith('/api/versions/')) json={
      document:key.slice(-1),title:'Draft '+key.slice(-1),filename:'sample.txt',reviewed:true,
      extraction:{text,word_count:13,warnings:[],blocks:[{kind:'prose',location:'Line 1',start:0,end:text.length}]}
    };
    else if (key==='/api/analyses') { sent.push(req.postDataJSON()); json={job_id:'123'}; }
    else { errors.push(key); return route.abort(); }
    return route.fulfill({json});
  });
  const button = id => page.locator('#'+id);
  const click = id => button(id).click();
  async function checkWidth() {
    assert(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1), page.url());
  }
  await page.goto(origin);
  await button('document-meta').locator('button').waitFor();
  await checkWidth();
  if (process.env.PREVIEW) await page.screenshot({path:'runtime/desktop.png'});
  await click('search-preview');
  await click('search-consent');
  await button('search-queries').fill('Edited excerpt');
  assert(!await button('search-consent').isChecked());
  await click('search-consent');
  const analysis=page.waitForResponse(r=>r.url().endsWith('/api/analyses'));
  await click('run-analysis');
  await analysis;
  assert.deepEqual(sent[0].search_queries,['Edited excerpt']);
  assert.equal(sent[0].search_consent,true);
  // The approval covers one analysis: the excerpts close and the page says they were used.
  await page.waitForFunction(()=>!document.getElementById('run-analysis').disabled);
  assert(await button('search-box').isHidden());
  assert.match(await button('search-status').textContent(),/sent with that analysis only/);
  assert.match(await button('analysis-help').textContent(),/Add a reference/);
  await button('source-urls').fill('https://example.org/');
  assert.equal(await button('analysis-help').textContent(),'Ready to run.');
  await click('search-preview');
  await click('search-consent');
  await click('similarity-check');
  await click('run-analysis');
  await page.waitForFunction(()=>!document.getElementById('run-analysis').disabled);
  assert.deepEqual(sent[1],{version_id:'A',detector:true,similarity:false,reference_ids:[],urls:[],search_queries:[],search_consent:false});
  await click('similarity-check');
  let release;
  delayPreview=new Promise(resolve=>{release=resolve;});
  const pending=page.waitForRequest(r=>r.url().endsWith('/search-preview'));
  await click('search-preview');
  await pending;
  await page.getByText('Sample draft B',{exact:true}).click();
  await page.getByText('Draft B',{exact:true}).waitFor();
  const response=page.waitForResponse(r=>r.url().endsWith('/search-preview'));
  release();
  await response;
  await page.waitForLoadState('networkidle');
  assert(await button('search-box').isHidden());
  assert.equal(await button('source-urls').inputValue(),'');
  await page.locator('[data-tab=activity]').click();
  await page.getByText('View result',{exact:true}).first().click();
  await button('revision-content').waitFor();
  assert.equal(await button('protected-items').inputValue(),'two groups');
  assert(await button('accept-revision').isDisabled());
  await click('reviewed-revision');
  assert(await button('accept-revision').isDisabled());
  await click('acknowledge-changes');
  assert(await button('accept-revision').isEnabled());
  // Opening a document must not discard the candidate under review or its protected phrases.
  await page.locator('[data-tab=analyse]').click();
  await page.getByText('Sample draft A',{exact:true}).click();
  await page.getByText('Draft A',{exact:true}).waitFor();
  await page.waitForLoadState('networkidle');
  await page.locator('[data-tab=rewrite]').click();
  assert(await button('revision-content').isVisible());
  assert.equal(await button('protected-items').inputValue(),'two groups');
  // Grammar: suggestions change nothing until the student accepts one, ticks the box and saves.
  await page.locator('[data-tab=activity]').click();
  await page.getByText('View result',{exact:true}).nth(1).click();
  await button('grammar-card-g1').waitFor();
  assert(await button('grammar-tab').isVisible());
  assert.equal(await button('grammar-language').inputValue(),'en-US');
  assert.equal(await button('grammar-count').textContent(),'3');
  assert(await button('save-grammar').isDisabled());
  const before=sent.length;
  await button('grammar-card-g1').getByRole('button',{name:'Use “contains”'}).click();
  assert.equal(await button('grammar-text').locator('ins').textContent(),'contains');
  assert(await button('grammar-card-g2').getByRole('button',{name:'Use “had two”'}).isDisabled());
  assert.equal(sent.length,before);
  assert(await button('save-grammar').isDisabled());
  await button('grammar-card-g3').getByRole('button',{name:'Ignore'}).click();
  assert(await button('grammar-card-g3').count()===0);
  await click('grammar-reviewed');
  assert(await button('save-grammar').isEnabled());
  const saved=page.waitForResponse(r=>r.url().endsWith('/api/grammar/grammar1/accept'));
  await click('save-grammar');
  await saved;
  assert.deepEqual(sent[before],{reviewed:true,fixes:{g1:'contains'}});
  await page.locator('[data-tab=grammar]').click();
  await button('grammar-document').selectOption('B');
  const queued=page.waitForResponse(r=>r.url().endsWith('/api/grammar'));
  await click('run-grammar');
  await queued;
  assert.deepEqual(sent[before+1],{version_id:'B',language:'en-US'});
  for(const width of [320,390,820,1280]){
    await page.setViewportSize({width,height:820});
    for(const tab of ['grammar','rewrite','activity','analyse']){
      await page.locator('[data-tab='+tab+']').click();
      await checkWidth();
    }
  }
  configured=false;
  await page.setViewportSize({width:390,height:844});
  await page.reload();
  await button('document-meta').locator('button').waitFor();
  assert(await button('search-preview').isDisabled());
  await click('upload-open');
  assert(await page.locator('#upload-dialog .privacy-link').isVisible());
  await click('upload-close');
  await click('mobile-logout');
  await page.locator('#auth .privacy-link').waitFor();
  await checkWidth();
  assert.equal(await page.locator('#auth .privacy-link').getAttribute('href'),'/static/privacy.html');
  await page.goto(origin+'/static/privacy.html');
  await page.getByRole('heading',{name:'Privacy and your documents'}).waitFor();
  await checkWidth();
  if(process.env.PREVIEW)await page.screenshot({path:'runtime/mobile.png'});
  // An expired session clears the page and then explains why.
  signedIn=true;
  expired=true;
  await page.goto(origin);
  await page.locator('#auth-error').filter({hasText:'session expired'}).waitFor();
  expired=false;
  // Without a trained detector the check stays visible but cannot be chosen.
  assert(await button('workspace').isHidden());
  signedIn=true;
  detector=null;
  await page.goto(origin);
  await button('detector-status').waitFor();
  assert.match(await button('detector-status').textContent(),/Not trained yet/);
  assert(await button('detector-check').isDisabled());
  assert(!await button('detector-check').isChecked());
  await checkWidth();
  assert.deepEqual(errors,[]);
  console.log('Offline pilot UI checks passed');
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROME_PATH,headless:true});
  try { await run(browser); } finally { await browser.close(); }
})().catch(err=>{console.error(err);process.exitCode=1;});
