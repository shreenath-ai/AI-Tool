// Optional offline browser regression suite. Requires Playwright and Chromium.
// Run node tests/pilot-ui.cjs; set CHROME_PATH to use an installed Chrome. CI runs it too.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const origin = 'http://127.0.0.1:18765';
// The same rules the server sends, so a blocked style, font or script fails here too.
const csp = /"Content-Security-Policy"\] = "([^"]+)"/.exec(require('node:fs').readFileSync(path.join(__dirname,'../writinglab/main.py'),'utf8'))[1];
const ID = 'a'.repeat(32);
const text = 'My essay 😀\n\nStudents copied these words from a source <b>here</b>. It is important to note that buses matter a lot. There is few evidence.\n\nReferences\n\nAdams, A. (2018). Buses.';
const points = [...text]; // the server counts characters, not 16-bit units
const where = part => { const i = text.indexOf(part), start = [...text.slice(0, i)].length; return { start, end: start + [...part].length, original: part }; };
const blocks = text.split('\n\n').map((t, i) => { const w = where(t); return { kind: 'prose', start: w.start, end: w.end, heading: i === 0 || t === 'References' }; });
const details = { author: 'Hart, J.', year: '2021', title: 'Getting there', page: '4' };

/* A small stand-in for the server: one document with one thing to look at in every step. */
function flow(state) {
  const step = (k, job, items, more) => state.done[k] ? { state: 'done', used: state.done[k].used, total: items.length, share: 40, skipped: false } : state.started[k] ? { state: 'review', job, items, ...more } : { state: 'new' };
  const found = { author: 'Hart, J.', year: 'n.d.', title: 'Getting <b>there</b>', page: '', found: true, missing: ['year'] }, d = state.details;
  const cite = { place: 7, needs: null, to: `“Students copied these words from a source <b>here</b>” (Hart, ${d ? '2021, p. 4' : 'n.d.'}).`, reference: `Hart, J. (${d ? 2021 : 'n.d.'}). Getting <b>there</b>.`, details: d || found };
  return { id: ID, title: 'essay <i>.docx', delete_on: 1700600000, version: 'v' + state.version, versions: state.version, reviewed: state.reviewed, word_file: true, reading: { state: 'succeeded' },
    text, blocks, finds: !!state.finds, words: 30, warnings: ['Pictures and drawings are not read.'], sources: state.sources.map(name => ({ id: 's1', name, state: 'ready', details: state.details })),
    steps: { sim: state.papers ? step('sim', 'j1', [paperItem()], { share: null, checked_sources: 0, unread: 0, found: { papers: 1, looked: 2, total: 2, without: ['There is few evidence.'], unavailable: null } }) : step('sim', 'j1', [{ id: 's1', ...where('Students copied these words from a source <b>here</b>.'), kind: 'quote', source: 's1', source_name: state.sources[0], source_excerpt: 'copied <script>alert(1)</script> words', also: [], words: 12, long: false, ...cite }], { share: 40, checked_sources: 1, unread: 0 }),
      hum: step('hum', 'j2', [{ id: 'h1', ...where('It is important to note that buses matter a lot.'), to: 'Buses matter a lot.', reason: '“It is important to note that” is a stock phrase.', changes: [{ action: 'removed', category: 'qualifiers', value: 'note', count: 1 }] }]),
      gram: step('gram', 'j3', [{ id: 'g1', ...where('few'), message: 'Use “little”.', kind: 'grammar', replacements: ['little', 'less'], to: 'little' }]) },
    ...(state.final ? { final: { state: 'succeeded', share: 0 } } : {}) };
}

function paperItem() {
  const option = (source, who, url) => ({ source, source_name: `A paper by ${who} <b>x</b>`, source_excerpt: 'Buses matter <i>a lot</i> for students.', url, to: `It is important to note that buses matter a lot (${who}).`, reference: `${who}. Title. Journal, 1(2), 3-4. ${url}`, details: {} });
  const options = [option('pa', 'Hart & Müller, 2021', 'https://doi.org/10.1000/a'), option('pb', 'Osei, 2019', 'https://doi.org/10.1000/b')];
  return { id: 'p1', ...where('It is important to note that buses matter a lot.'), kind: 'find', words: 0, also: [], needs: null, long: false, place: null, options, ...options[0] };
}

async function run(browser) {
  const page = await browser.newPage({viewport:{width:1366,height:840}});
  page.setDefaultTimeout(4000);
  const errors = [], sent = [];
  let signedIn = true, expired = false, setup = false, profile = null, documents = [];
  const state = {finds:false, papers:false, version:1, reviewed:false, sources:[], details:null, started:{}, done:{}, final:false};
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
    if (pages[key] || /^\/static\/[a-z/-]+\.(css|js|html|woff2|svg)$/.test(key)) {
      return route.fulfill({path:path.join(__dirname,'..',pages[key]||key.slice(1)),headers:{'Content-Security-Policy':csp}});
    }
    let json;
    const post = req.method()==='POST', body = post && /json/.test(req.headers()['content-type']||'') ? req.postDataJSON() : null;
    if (key==='/api/me') json={authenticated:signedIn,setup_required:setup,name:'Tester',csrf:'test',profile,daily_words:5000,words_left:4200};
    else if (key==='/api/profile') { profile=req.postDataJSON(); json=profile; sent.push({key,...profile}); }
    else if (key==='/api/documents' && expired) { signedIn=false; return route.fulfill({status:401,json:{detail:'AUTH_REQUIRED: Sign in to continue.'}}); }
    else if (key==='/api/documents' && post) {
      const form=req.postData(); sent.push({key,form});
      if (form.includes('source_for')) state.sources=['hart <2021>.pdf']; else documents=[{id:ID,title:'essay',next:'read',delete_on:1700600000,versions:[]}];
      json={document_id:ID,version_id:'v1',job_id:'j0'};
    }
    else if (key==='/api/documents') json=documents;
    else if (key==='/api/documents/'+ID && req.method()==='DELETE') { documents=[]; sent.push({key,method:'DELETE'}); json={ok:true}; }
    else if (key==='/api/versions/v1/confirm') { state.reviewed=true; sent.push({key,...body}); json={ok:true}; }
    else if (key==='/api/flow/'+ID) json=flow(state);
    else if (key==='/api/flow/'+ID+'/details') { state.details=body; sent.push({key,...body}); json={ok:true}; }
    else if (key.endsWith('/start')) { const k=key.split('/')[4]; if (k==='final') state.final=true; else state.started[k]=true; sent.push({key:'start '+k,...body}); json={job_id:'j'}; }
    else if (key.endsWith('/save')) { const k=key.split('/')[4]; sent.push({key:'save '+k,...body}); const used=Object.keys(body.choices).length; state.done[k]={used}; if (used) state.version++; json={version:'v',used}; }
    else if (key==='/api/logout') { signedIn=false; json={}; }
    else if (['/api/login','/api/register','/api/setup'].includes(key)) {
      const body=req.postDataJSON(); sent.push({key,...body});
      if (body.password!=='right-test-password') return route.fulfill({status:401,json:{detail:'Invalid name or password.'}});
      signedIn=true; json={ok:true,csrf:'test'};
    }
    else { errors.push(key); return route.abort(); }
    return route.fulfill({json});
  });
  const button = id => page.locator('#'+id);
  const click = id => button(id).click();
  async function checkWidth() {
    assert(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1), page.url());
  }
  const act = d => page.locator(`.slip [data-do="${d}"]`).first().click();
  const last = () => sent.at(-1);
  async function everyWidth(name) {
    for (const width of [320,390,820,1366]) {
      await page.setViewportSize({width,height:width<821?740:840});
      await checkWidth();
      if (process.env.PREVIEW) { await page.waitForTimeout(250); await page.screenshot({path:`${process.env.PREVIEW}/${name}-${width}.png`}); }
    }
  }
  await page.goto(origin);
  // First visit: a short profile.
  await page.getByText('Set up your profile').waitFor();
  await everyWidth('welcome');
  await page.fill('#pn','Mira');
  await page.getByText('Harvard').click();
  await page.getByRole('button',{name:'Continue'}).click();
  await page.getByText('Check your document').waitFor();
  assert.equal(last().style,'Harvard');
  await everyWidth('home');
  // Paste or upload; only Word and PDF files are taken.
  await page.setInputFiles('#file',{name:'notes.txt',mimeType:'text/plain',buffer:Buffer.from('x')});
  await page.getByText('Choose a Word (.docx) or PDF file.').waitFor();
  const before=sent.length;
  await page.fill('#pt','word '.repeat(5001));
  await page.getByText('5,001 of 5,000 words. Please shorten it.').waitFor();
  await page.getByRole('button',{name:'Check this text'}).click({force:true});
  assert.equal(sent.length,before);
  await page.fill('#pt','My essay\nSome words.');
  await page.getByRole('button',{name:'Check this text'}).click();
  // The extracted text must be confirmed before anything runs.
  await page.getByText('Is this your text?').waitFor();
  assert(last().form.includes('My essay'));
  await page.getByText('Pictures and drawings are not read.').waitFor();
  await everyWidth('read');
  await page.getByRole('button',{name:'Start the check'}).click({force:true});
  assert(!state.reviewed);
  await page.setInputFiles('#srcfile',{name:'hart.pdf',mimeType:'application/pdf',buffer:Buffer.from('%PDF')});
  await page.getByText('hart <2021>.pdf').waitFor();
  await page.check('#ok');
  await page.getByRole('button',{name:'Start the check'}).click();
  // Similarity: the citation is ready at once, says what was not found and can be corrected; nothing is saved before the tick.
  await page.locator('.score').waitFor();
  assert.match(await page.locator('.score').textContent(),/^40%/);
  await everyWidth('sim');
  await page.locator('.slip blockquote').getByText('(Hart, n.d.)').waitFor();
  await page.getByText('Hart, J. (n.d.). Getting <b>there</b>.').waitFor();
  await page.getByText('No clear year found, so we write “n.d.” (no date). No page number found.').waitFor();
  await act('ask');
  const fields=page.locator('[data-in=det]');
  assert.deepEqual(await fields.evaluateAll(n=>n.map(x=>x.value)),['Hart, J.','','Getting <b>there</b>','']);
  await everyWidth('details');
  for (const [i,v] of Object.values(details).entries()) await fields.nth(i).fill(v);
  await act('details');
  assert.equal(sent.find(x=>x.key.endsWith('/details')).place,7);
  await page.locator('.slip blockquote').getByText('(Hart, 2021, p. 4)').waitFor();
  await everyWidth('cite');
  await act('use');
  assert.match(await page.locator('.score').textContent(),/^0%/);
  assert.equal(await page.locator('.essay .ink').textContent(),'“Students copied these words from a source <b>here</b>” (Hart, 2021, p. 4).');
  assert(await page.locator('.slip [data-do=save]').isDisabled());
  assert(!sent.some(x=>String(x.key).startsWith('save')));
  // Another tool first reminds the student to save.
  await page.locator('[data-do="tab:gram"]').click();
  await page.getByText('Save your other changes first').waitFor();
  await page.locator('.th [data-do="tab:sim"]').click();
  // A choice can be taken back.
  await page.locator('.essay .ink').click();
  await act('use');
  await page.check('[data-in=tick]');
  await act('save');
  assert.deepEqual(sent.find(x=>x.key==='save sim'),{key:'save sim',reviewed:true,version_id:'v1',choices:{s1:{}}});
  // Humanizer: a warning, and the student's own sentence.
  await page.getByText('This sentence might sound like AI').waitFor();
  await page.getByText('Check the meaning.').waitFor();
  assert.equal(await page.locator('.essay .now').textContent(),'It is important to note that buses matter a lot.');
  await everyWidth('hum');
  await act('edit:1');
  await page.locator('[data-in=own]').fill('Buses <matter>.');
  await act('own');
  // Choices survive a reload in the same tab.
  await page.reload();
  await page.locator('.essay .ink').filter({hasText:'Buses <matter>.'}).waitFor();
  await page.check('[data-in=tick]');
  await act('save');
  await page.getByText('1 possible mistake').waitFor();
  assert.deepEqual(sent.find(x=>x.key==='save hum').choices,{h1:{own:'Buses <matter>.'}});
  await everyWidth('gram');
  await act('pick:1');
  await act('use');
  await page.check('[data-in=tick]');
  await act('save');
  await page.getByText('The AI detector is off for now').waitFor();
  assert.deepEqual(sent.find(x=>x.key==='save gram').choices,{g1:{pick:'less'}});
  await act('example');
  await page.getByText('This is not a result for your text.').waitFor();
  await everyWidth('ai');
  await act('tab:fin');
  await page.getByText('Your document is ready').waitFor();
  await page.getByText('40%, now 0%').waitFor();
  assert.equal(await page.getByText('Download Word').getAttribute('href'),`/api/documents/${ID}/word`);
  await everyWidth('download');
  assert.equal(await page.locator('.wk script, .essay b, .tt i').count(),0); // text from files is never run as code
  // Finding papers: one press, two papers to choose from, a link to read it, and no key words sent when switched off.
  Object.assign(state,{finds:true,papers:true,version:1,reviewed:false,sources:[],details:null,started:{},done:{},final:false});
  await page.evaluate(()=>sessionStorage.clear());
  await page.reload();
  await page.getByText('Is this your text?').waitFor();
  assert(await page.locator('[data-in=find]').isChecked());
  await everyWidth('read-papers');
  await page.check('#ok');
  await page.getByRole('button',{name:'Start the check'}).click();
  await page.getByText('We found a source for 1 sentence').waitFor();
  assert.equal(sent.find(x=>x.key==='start sim'&&x.find===true)?.find,true);
  await page.locator('.slip blockquote').getByText('a lot (Hart & Müller, 2021).').waitFor();
  assert.equal(await page.locator('.slip .warn a').getAttribute('href'),'https://doi.org/10.1000/a');
  await everyWidth('papers');
  await act('pick:1');
  await page.locator('.slip blockquote').getByText('a lot (Osei, 2019).').waitFor();
  await act('use');
  assert.equal(await page.locator('.essay .ink').textContent(),'It is important to note that buses matter a lot (Osei, 2019).');
  await page.getByText('1 more sentence may need a source').click();
  await page.getByText('There is few evidence.').last().waitFor();
  await everyWidth('papers-end');
  await page.check('[data-in=tick]');
  await act('save');
  assert.deepEqual(sent.filter(x=>x.key==='save sim').at(-1).choices,{p1:{pick:'pb'}});
  Object.assign(state,{version:1,reviewed:false,started:{},done:{}});
  await page.reload();
  await page.locator('[data-in=find]').uncheck();
  await page.check('#ok');
  const starts=sent.length;
  await page.getByRole('button',{name:'Start the check'}).click();
  await page.getByText('Skip this step').waitFor();
  assert(!sent.slice(starts).some(x=>x.key==='start sim'));
  await page.locator('.me').click();
  await page.getByText('What we keep').waitFor();
  await everyWidth('profile');
  await page.getByText('Delete now').click();
  assert.equal(documents.length,1);
  await page.getByText('Tap again to delete').click();
  await page.getByText('You have no documents here.').waitFor();
  await page.setViewportSize({width:390,height:844});
  await page.locator('#out').click();
  // Signing out shows the landing page; its buttons open the sign-in page, then the app.
  await button('story').waitFor();
  await page.getByRole('heading',{name:'Check your draft before you submit'}).waitFor();
  for(const width of [320,390,820,1280]){
    await page.setViewportSize({width,height:844});
    await checkWidth();
  }
  for(const choice of ['Grammar checker','Similarity checker','Humanizer','AI detector']) assert.equal(await page.locator('nav').getByText(choice,{exact:true}).count(),1);
  await page.emulateMedia({reducedMotion:'reduce'});
  await page.reload();
  await button('story').evaluate(n=>{n.scrollTop=.43*(n.scrollHeight-n.clientHeight);});
  for(const word of ['leave','in evening.','have missed']) await page.getByRole('button',{name:word,exact:true}).click();
  await page.getByText('That is all three, and it is still your essay.').waitFor();
  await button('story').evaluate(n=>{n.scrollTop=.7*(n.scrollHeight-n.clientHeight);});
  await page.getByRole('button',{name:'Use this'}).click();
  await page.getByText('Changed, because you said yes.').waitFor();
  await page.getByRole('button',{name:'Go back to mine'}).click();
  await page.getByText('Your sentence stays as it is.').waitFor();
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
  await page.getByText('Check your document').waitFor();
  assert.deepEqual(sent.at(-1),{key:'/api/login',name:'tester',password:'right-test-password'});
  // Anyone can join: no invitation code. With motion on, the page opens into the app.
  signedIn=false;
  await page.emulateMedia({reducedMotion:'no-preference'});
  await page.goto(origin+'/sign-in#join');
  assert.equal(await page.locator('#invite-code').count(),0);
  assert.equal(await button('swap-lead').textContent(),'Already have an account? ');
  await button('account-name').fill('newcomer');
  await button('password').fill('right-test-password');
  await click('login-button');
  await page.getByText('Check your document').waitFor();
  assert.deepEqual(sent.at(-1),{key:'/api/register',name:'newcomer',password:'right-test-password'});
  // A new installation asks for the owner account and offers no way to switch.
  signedIn=false; setup=true;
  await page.goto(origin+'/sign-in');
  await page.getByRole('button',{name:'Create owner account'}).waitFor();
  assert(await button('swap-row').isHidden());
  await button('account-name').fill('owner');
  await button('password').fill('right-test-password');
  await click('login-button');
  await page.getByText('Check your document').waitFor();
  assert.equal(sent.at(-1).key,'/api/setup');
  setup=false;
  await page.setViewportSize({width:390,height:844});
  await page.goto(origin+'/static/privacy.html');
  await page.getByRole('heading',{name:'Privacy and your documents'}).waitFor();
  await checkWidth();
  // An expired session clears the page and then explains why.
  signedIn=true;
  expired=true;
  await page.goto(origin);
  await page.locator('#auth-error').filter({hasText:'session expired'}).waitFor();
  expired=false;
  assert.deepEqual(errors,[]);
  console.log('Offline pilot UI checks passed');
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROME_PATH,headless:true});
  try { await run(browser); } finally { await browser.close(); }
})().catch(err=>{console.error(err);process.exitCode=1;});
