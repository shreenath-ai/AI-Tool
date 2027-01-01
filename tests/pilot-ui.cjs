// Optional offline browser regression suite. Requires Playwright and Chromium.
// Run node tests/pilot-ui.cjs; set CHROME_PATH to use an installed Chrome. CI runs it too.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const origin = 'http://127.0.0.1:18765';
// The same rules the server sends, so a blocked style, font or script fails here too.
const csp = /"Content-Security-Policy"\] = "([^"]+)"/.exec(require('node:fs').readFileSync(path.join(__dirname,'../writinglab/main.py'),'utf8'))[1];
const text = 'The sample contained two groups. Researchers compared both results after the survey.';
const docs = ['A','B'].map(id => ({
  id, created:1700000000, title:'Sample draft '+id, versions:[{id, reviewed:true}]
}));

async function run(browser) {
  const page = await browser.newPage({viewport:{width:1366,height:840}});
  page.setDefaultTimeout(4000);
  const errors = [], sent = [];
  let configured = true, signedIn = true, expired = false, setup = false, humanizer = true, detector = {id:'test',version:'1',limitations:[]};
  let delayPreview;
  page.on('pageerror', e => errors.push(e.message));
  page.on('console', m => { if (/Content Security Policy/i.test(m.text())) errors.push(m.text()); });
  await page.route('**/*', async route => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.origin !== origin) {
      errors.push(url.origin);
      return route.abort();
    }
    const key = url.pathname;
    const pages = {'/':signedIn?'static/index.html':'static/landing.html','/sign-in':'static/sign-in.html'};
    if (pages[key] || /^\/static\/[a-z/-]+\.(css|js|html|woff2)$/.test(key)) {
      return route.fulfill({path:path.join(__dirname,'..',pages[key]||key.slice(1)),headers:{'Content-Security-Policy':csp}});
    }
    let json;
    if (key==='/api/me') json={authenticated:signedIn,setup_required:setup,name:'Tester',detector,humanizer,web_search_configured:configured,grammar:{version:'test',variants:{'en-GB':'British English','en-US':'American English'},disabled_rules:{EN_QUOTES:'curly quotes'},disabled_categories:{}}};
    else if (key==='/api/documents') json=docs;
    else if (key==='/api/logout') { signedIn=false; json={}; }
    else if (['/api/login','/api/register','/api/setup'].includes(key)) {
      const body=req.postDataJSON(); sent.push({key,...body});
      if (body.password!=='right-test-password') return route.fulfill({status:401,json:{detail:'Invalid name or password.'}});
      signedIn=true; json={ok:true,csrf:'test'};
    }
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
  // Signing out shows the landing page; its buttons open the sign-in page, then the app.
  await button('story').waitFor();
  for(const width of [320,390,820,1280]){
    await page.setViewportSize({width,height:844});
    await checkWidth();
  }
  for(const choice of ['Grammar','Similarity','AI check']) assert.equal(await page.locator('nav').getByText(choice,{exact:true}).count(),1);
  assert.equal(await page.locator('nav button').count(),3);
  await page.emulateMedia({reducedMotion:'reduce'});
  await page.reload();
  await button('story').evaluate(n=>{n.scrollTop=.43*(n.scrollHeight-n.clientHeight);});
  for(const word of ['leave','in evening.','have missed']) await page.getByRole('button',{name:word,exact:true}).click();
  await page.getByText('That is all three, and it is still your essay.').waitFor();
  for(const [tool,title] of [['Similarity','Then see what matches'],['AI check','Last, the AI check'],['Grammar','First, fix small mistakes']]){
    await page.getByRole('button',{name:tool,exact:true}).click();
    await page.getByRole('heading',{name:title}).waitFor();
  }
  await page.locator('header a').click();
  await page.waitForURL('**/sign-in');
  for(const width of [320,390,820,1280]){
    await page.setViewportSize({width,height:844});
    await checkWidth();
  }
  assert.equal(await page.locator('#auth .privacy-link').getAttribute('href'),'/static/privacy.html');
  const count=sent.length;
  await button('account-name').fill('tester');
  await button('password').fill('short');
  await click('login-button');
  assert.match(await button('auth-error').textContent(),/at least 12/);
  assert.equal(sent.length,count);
  await button('password').fill('wrong-test-password');
  await click('login-button');
  await button('auth-error').filter({hasText:'Invalid name or password.'}).waitFor();
  assert.equal(await button('account-name').inputValue(),'tester');
  assert.equal(await button('password').inputValue(),'');
  await button('password').fill('right-test-password');
  await click('login-button');
  await button('workspace').waitFor();
  assert.deepEqual(sent.at(-1),{key:'/api/login',name:'tester',password:'right-test-password',invite:''});
  // Joining needs the invitation code; an error keeps it. With motion on, the page opens into the app.
  signedIn=false;
  await page.emulateMedia({reducedMotion:'no-preference'});
  await page.goto(origin+'/sign-in#join');
  await button('account-name').fill('newcomer');
  await button('password').fill('right-test-password');
  await click('login-button');
  assert.match(await button('auth-error').textContent(),/invitation code/);
  await button('invite-code').fill(' code ');
  await click('login-button');
  await button('workspace').waitFor();
  assert.deepEqual(sent.at(-1),{key:'/api/register',name:'newcomer',password:'right-test-password',invite:'code'});
  // A new installation asks for the owner account and offers no invitation.
  signedIn=false; setup=true;
  await page.goto(origin+'/sign-in');
  await page.getByRole('button',{name:'Create owner account'}).waitFor();
  assert(await button('invite-row').isHidden() && await button('swap-row').isHidden());
  await button('account-name').fill('owner');
  await button('password').fill('right-test-password');
  await click('login-button');
  await button('workspace').waitFor();
  assert.equal(sent.at(-1).key,'/api/setup');
  setup=false;
  await page.setViewportSize({width:390,height:844});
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
  assert.equal(await button('workspace').count(),0);
  signedIn=true;
  detector=null;
  humanizer=false;
  await page.goto(origin);
  await button('detector-status').waitFor();
  assert.match(await button('detector-status').textContent(),/Not trained yet/);
  assert(await button('detector-check').isDisabled());
  assert(!await button('detector-check').isChecked());
  // This version has no Humanizer: no tab, no help text, and no old revision in the history.
  assert(await page.locator('[data-tab=rewrite]').isHidden());
  assert(await button('method-humanizer').isHidden());
  await page.locator('[data-tab=activity]').click();
  await page.getByText('Grammar check',{exact:true}).waitFor();
  assert.equal(await page.getByText('Revision candidate',{exact:true}).count(),1);
  await checkWidth();
  assert.deepEqual(errors,[]);
  console.log('Offline pilot UI checks passed');
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROME_PATH,headless:true});
  try { await run(browser); } finally { await browser.close(); }
})().catch(err=>{console.error(err);process.exitCode=1;});
