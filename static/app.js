'use strict';
const $ = id => document.getElementById(id);
const state = {me:null, docs:[], version:null, detail:null, jobs:[], result:null, revision:null, revisionJob:null, passages:[], grammar:null, tab:'analyse'};
function el(tag, text, cls) { const n=document.createElement(tag); if(text!==undefined)n.textContent=text; if(cls)n.className=cls; return n; }
function clear(id){$(id).replaceChildren();}
function notify(message){$('toast').textContent=message;$('toast').hidden=false;clearTimeout(notify.timer);notify.timer=setTimeout(()=>$('toast').hidden=true,7500);}
async function api(path, options={}){
 const headers={...(options.headers||{})};
 if(options.body && !(options.body instanceof FormData)){headers['Content-Type']='application/json';options.body=JSON.stringify(options.body);}
 if(options.method && options.method!=='GET' && state.me?.csrf)headers['X-CSRF-Token']=state.me.csrf;
 const response=await fetch(path,{...options,headers});
 if(response.status===401 && state.me?.authenticated){
   state.me.authenticated=false;
   $('workspace').hidden=true;
   document.querySelectorAll('dialog[open]').forEach(dialog=>dialog.close());
   try{sessionStorage.setItem('wl-expired','1');}catch{}
   location.reload();
   throw new Error('Your session expired. Please sign in again.');
 }
 const body=await response.json();
 if(!response.ok){let detail=body.detail; if(Array.isArray(detail))detail=detail.map(x=>`${x.loc?.slice(-1)}: ${x.msg}`).join('; ');throw new Error(detail||`Request failed (${response.status})`);}
 return body;
}
function wrap(fn){return async event=>{try{await fn(event);}catch(error){notify(error.message);}};}
function setTab(tab){state.tab=tab;for(const name of ['analyse','grammar','rewrite','activity'])$(name+'-tab').hidden=name!==tab;document.querySelectorAll('[data-tab]').forEach(n=>n.classList.toggle('active',n.dataset.tab===tab));const titles={analyse:['Analyse writing','Review your draft','Check the extracted text, then choose which analyses to run.'],grammar:['Grammar','Check grammar and spelling','Accept the suggestions you agree with, then save them as a new version.'],rewrite:['Humanizer','Revise a passage','Compare the suggestion with your draft before saving a new version.'],activity:['Activity & exports','Activity and exports','Review processing states, model versions, and downloadable evidence.']};$('page-crumb').textContent=titles[tab][0];$('page-title').textContent=titles[tab][1];$('page-description').textContent=titles[tab][2];}
async function boot(){
 state.me=await api('/api/me');$('auth').hidden=state.me.authenticated;$('workspace').hidden=!state.me.authenticated;
 if(!state.me.authenticated){$('auth-title').textContent=state.me.setup_required?'Make this lab yours.':'Welcome back.';$('auth-description').textContent=state.me.setup_required?'Create the owner account on this computer.':'Sign in to pick up where you left off.';$('login-button').textContent=state.me.setup_required?'Create private workspace':'Open workspace';$('register-toggle').hidden=state.me.setup_required;let expired=false;try{expired=sessionStorage.getItem('wl-expired')==='1';sessionStorage.removeItem('wl-expired');}catch{}if(expired)$('auth-error').textContent='Your session expired, so the page was cleared. Sign in again to continue.';return;}
 $('account-label').textContent=state.me.name;$('avatar').textContent=state.me.name[0].toUpperCase();$('create-invite').hidden=!state.me.admin;
 renderModels(); grammarLanguages(); updateChecks(); await refreshDocuments();renderGrammar();await refreshJobs();
}
function renderModels(){clear('model-details');const d=state.me.detector;$('detector-check').disabled=!d;if(!d)$('detector-check').checked=false;$('detector-status').hidden=!!d;const r=state.me.rewriter;let p=el('p');p.append(el('strong','AI detector: '),el('span',d?`${d.id} · ${d.version} · local research only. No categorical flags. ${d.limitations.join(' ')}`:'Not trained yet. No invented scores are shown.'));$('model-details').append(p);p=el('p');p.append(el('strong','Rewriting model: '),el('span',r?`${r.repository} · ${r.file}. Download status is not a quality guarantee.`:'Not configured. Start local inference after setup.'));$('model-details').append(p);$('model-details').append(el('p',state.me.web_search_configured?'Web discovery: configured; outgoing excerpts require approval.':'Web discovery: no search key configured. Uploaded references and public source URLs remain available.'));const g=state.me.grammar;if(g){p=el('p');p.append(el('strong','Grammar: '),el('span','LanguageTool on our own server ('+g.version+'). Switched off because they suit academic writing badly: '+[...Object.entries(g.disabled_rules),...Object.entries(g.disabled_categories)].map(([k,v])=>k+' ('+v+')').join('; ')+'.'));$('model-details').append(p);}$('model-details').append(el('p','Similarity checks exact and close matches. Recognised cited quotations and reference lists are reported separately. DOCX table cells are excluded from prose tools.'));
}
async function refreshDocuments(){
 state.docs=await api('/api/documents');clear('document-list');$('document-count').textContent=state.docs.length;
 for(const doc of state.docs){const b=el('button',undefined,'document-button');b.classList.toggle('selected',doc.versions.some(v=>v.id===state.version));b.append(el('strong',doc.title),el('small',`${doc.versions.length} version${doc.versions.length===1?'':'s'} · ${new Date(doc.created*1000).toLocaleDateString()}`));b.onclick=wrap(()=>selectVersion(doc.versions[0].id));$('document-list').append(b);}
 const selectedRefs=Array.from($('reference-select').selectedOptions).map(n=>n.value);clear('reference-select');
 const previousRewrite=$('rewrite-document').value;clear('rewrite-document');$('rewrite-document').append(new Option('Choose a confirmed version',''));const previousGrammar=$('grammar-document').value;clear('grammar-document');$('grammar-document').append(new Option('Choose a confirmed version',''));
 for(const doc of state.docs)for(const [i,v] of doc.versions.entries()){
  if(v.reviewed){if(v.id!==state.version){const option=new Option(`${doc.title} · v${doc.versions.length-i}`,v.id);option.selected=selectedRefs.includes(v.id);$('reference-select').append(option);}$('rewrite-document').append(new Option(`${doc.title} · v${doc.versions.length-i}`,v.id));$('grammar-document').append(new Option(`${doc.title} · v${doc.versions.length-i}`,v.id));}
 }
 if(Array.from($('rewrite-document').options).some(o=>o.value===previousRewrite))$('rewrite-document').value=previousRewrite;if(Array.from($('grammar-document').options).some(o=>o.value===previousGrammar))$('grammar-document').value=previousGrammar;else if(previousGrammar){state.grammar=null;renderGrammar();}updateGrammarButton();
 if(!state.version && state.docs.length)await selectVersion(state.docs[0].versions[0].id);
}
let previewRequest = 0;
let versionRequest = 0;
let sending = false;
let searchNote = '';
function discardSearch() {
  previewRequest++;
  searchNote='';
  $('search-queries').value='';
  $('search-consent').checked=false;
  $('search-box').hidden=true;
  $('search-preview').setAttribute('aria-expanded','false');
}
function updateChecks() {
  const sources=$('similarity-check').checked;
  const ready=!!state.detail?.reviewed && !!state.detail.extraction;
  $('source-settings').hidden=!sources;
  $('search-preview').disabled=!ready || !sources || !state.me.web_search_configured;
  $('search-status').textContent=!state.me.web_search_configured
    ? 'Web search is off. You can compare uploaded references or public URLs.'
    : ready ? searchNote || 'Optional. Nothing goes to Tavily without your approval.'
            : 'Confirm the document to preview excerpts.';
  const selected=sources || $('detector-check').checked;
  const hasSource=$('reference-select').selectedOptions.length>0 || lines('source-urls').length>0
    || (!$('search-box').hidden && $('search-consent').checked && lines('search-queries').length>0);
  $('run-analysis').disabled=sending || !ready || !selected;
  $('analysis-help').textContent=!ready ? 'Choose a document and confirm its text.'
    : !selected ? 'Choose at least one check.'
    : !sources ? 'Only the experimental detector will run.'
    : hasSource ? 'Ready to run.' : 'Add a reference, a URL or approved search excerpts for a similarity result.';
}
function resetSources() {
  discardSearch();
  $('source-urls').value='';
  $('reference-select').selectedIndex=-1;
}
async function selectVersion(version){
 const request=++versionRequest;
 resetSources();
 clear('document-preview');
 clear('document-meta');
 clear('extraction-warnings');
 $('confirm-box').hidden=true;
 $('text-export').hidden=true;
 $('document-title').textContent='Loading document…';
 state.detail=null;
 updateChecks();
 state.version=version;state.result=null;$('analysis-result').hidden=true;
 let detail;
 try{detail=await api('/api/versions/'+version);}
 catch(error){
   if(request!==versionRequest)return false;
   $('document-title').textContent='Document unavailable';
   throw error;
 }
 if(request!==versionRequest)return false;
 state.detail=detail;
 renderDocument();await refreshDocuments();
 if(request!==versionRequest)return false;
 if(state.detail.reviewed && !state.revision){$('rewrite-document').value=version;await loadPassages();}
 return request===versionRequest;
}
function markedText(text,spans,base=0){const frag=document.createDocumentFragment();let pos=0;for(const s of spans){const start=Math.max(0,s.start-base),end=Math.min(Array.from(text).length,s.end-base);if(end<=start || start<pos)continue;const chars=Array.from(text);frag.append(document.createTextNode(chars.slice(pos,start).join('')));const mark=el('mark',chars.slice(start,end).join(''),s.kind?'match-'+s.kind:undefined);if(s.kind)mark.title=MATCH_LABELS[s.kind]||'';frag.append(mark);pos=end;}frag.append(document.createTextNode(Array.from(text).slice(pos).join('')));return frag;}
function renderDocument(){
 const d=state.detail;const ex=d?.extraction;clear('document-preview');clear('document-meta');clear('extraction-warnings');$('document-preview').classList.remove('empty');$('document-title').textContent=d?.title||'Choose a document';$('confirm-box').hidden=!ex||!!d.reviewed;$('confirm-check').checked=false;updateChecks();$('text-export').hidden=!ex;$('text-export').href='/api/versions/'+state.version+'/export';
 const control=el('button','Delete','text-button');control.onclick=wrap(async()=>{if(!confirm('Delete this document, all versions, and associated results?'))return;await api('/api/documents/'+d.document,{method:'DELETE'});versionRequest++;state.version=null;state.detail=null;state.result=null;
 resetSources();updateChecks();clear('analysis-result');clear('document-meta');clear('extraction-warnings');
 $('rewrite-document').value='';await loadPassages();
 $('analysis-result').hidden=true;await refreshDocuments();if(!state.docs.length){clear('document-preview');$('document-preview').append(el('p','Add a document to begin.'));$('document-title').textContent='Preview your draft';$('run-analysis').disabled=true;$('confirm-box').hidden=true;$('text-export').hidden=true;}await refreshJobs();notify('Deleted from active storage. Other reports may still contain reference excerpts.');});
 if(!ex){$('document-preview').append(el('p','Extraction is queued or processing. Check Activity for details.'));$('analysis-help').textContent='Waiting for extraction.';$('document-meta').append(control);return;}
 $('document-meta').append(el('span',ex.word_count+' words'),el('span',d.filename),el('span',d.reviewed?'Extraction confirmed':'Review extraction'),control);
 const document=state.docs.find(doc=>doc.id===d.document);if(document&&document.versions.length>1){const versions=el('select');versions.setAttribute('aria-label','Preview document version');for(const [i,v]of document.versions.entries()){const option=new Option('Version '+(document.versions.length-i)+(v.parent?' · revision':' · original'),v.id);option.selected=v.id===state.version;versions.append(option);}versions.onchange=wrap(()=>selectVersion(versions.value));$('document-meta').append(versions);}
 for(const warning of ex.warnings)$('extraction-warnings').append(el('div',warning,'warning'));
 const spans=state.result?.similarity?.highlight_spans||state.result?.similarity?.spans||[];
 for(const block of ex.blocks){$('document-preview').append(el('div',block.location+(block.kind==='table'?' · table: excluded from prose tools':''),'location-label'));const p=el('p',undefined,'document-block');const text=Array.from(ex.text).slice(block.start,block.end).join('');p.append(markedText(text,spans.filter(s=>s.end>block.start&&s.start<block.end),block.start));$('document-preview').append(p);}

}
async function refreshJobs(){
 const previous=state.jobs;const next=await api('/api/jobs');if(state.jobsLoaded&&JSON.stringify(next)===JSON.stringify(previous))return;state.jobsLoaded=true;state.jobs=next;clear('job-list');
 if(!state.jobs.length)$('job-list').append(el('p','Your processing history will appear here.','muted'));
 for(const job of state.jobs){const row=el('div',undefined,'job-row');const main=el('div');main.append(el('strong',({extract:'Document extraction',analyse:'Writing analysis',grammar:'Grammar check',rewrite:'Revision candidate'})[job.kind]),el('small',new Date(job.created*1000).toLocaleString()));const status=el('div');status.append(el('span',job.state,'status '+job.state),el('small',job.error||job.stage));const actions=el('div',undefined,'job-actions');if(['succeeded','partial'].includes(job.state)&&job.kind!=='extract'){const view=el('button','View result','text-button');view.onclick=wrap(()=>showJob(job.id));actions.append(view);const exportLink=el('a','Export JSON','text-button');exportLink.href='/api/jobs/'+job.id+'/export';actions.append(exportLink);}if(['running','queued'].includes(job.state)){const cancel=el('button','Cancel','text-button');cancel.onclick=wrap(async()=>{await api('/api/jobs/'+job.id+'/cancel',{method:'POST'});await refreshJobs();});actions.append(cancel);}row.append(main,status,actions);$('job-list').append(row);}
 for(const job of state.jobs){const old=previous.find(j=>j.id===job.id);if(old&&['queued','running'].includes(old.state)&&!['queued','running'].includes(job.state)){if(job.kind==='extract'&&job.version===state.version){await selectVersion(job.version);}if(['succeeded','partial'].includes(job.state)&&job.kind!=='extract'){const tab=job.kind==='rewrite'?'rewrite':job.kind;if(state.tab===tab&&!(tab==='rewrite'&&state.revision)&&!(tab==='grammar'&&grammarChosen()))await showJob(job.id);else notify(({analyse:'Analysis',grammar:'Grammar check',rewrite:'Revision candidate'})[job.kind]+' finished. Open it from Activity & exports.');}else if(job.state==='failed')notify(job.error||'Processing failed.');}}
}
async function showJob(id){const job=await api('/api/jobs/'+id);if(job.kind==='grammar'){await openGrammar({...job,id});setTab('grammar');return;}if(job.kind==='analyse'){if(!await selectVersion(job.version))return;state.result=job.result;renderAnalysis(job.result);renderDocument();setTab('analyse');}else if(job.kind==='rewrite'){$('rewrite-document').value=job.version;
 if(!await loadPassages())return;
 state.revision=job.result;state.revisionJob=id;
 const cfg=job.config||{};
 const index=state.passages.findIndex(p=>cfg.start!==undefined?p.start===cfg.start&&p.end===cfg.end:p.text===job.result.original);
 if(index>=0){$('passage-select').value=String(index);choosePassage();if(Array.isArray(cfg.protected)&&cfg.protected.length&&!$('protected-items').value){$('protected-items').value=cfg.protected.join('\n');saveProtected();}}
 else{$('passage-select').selectedIndex=-1;$('generate-revision').disabled=true;notify('This passage no longer matches the document version. You can review the candidate but not generate a new one from it.');}
 renderRevision(job.result);setTab('rewrite');}}
const MATCH_LABELS={exact:'Exact copy',near:'Close rewording',cited_quotation:'Cited quotation · not counted',reference_list:'Reference list · not counted'};
function percentOf(words,total){return total?(100*words/total).toFixed(1)+'%':'not assessable';}
function similaritySummary(sim){const card=el('section',undefined,'panel');const b=sim.breakdown;const score=b?sim.match_coverage:sim.coverage;
 card.append(el('div','SOURCE SIMILARITY','eyebrow'),el('h2',b?'Matching text':'Observed exact-text coverage'),el('div',score===null?'Not assessable':score.toFixed(1)+'%','metric-value'));
 if(b&&score!==null){const split=el('p',undefined,'small match-legend');split.append(el('span','Exact copies '+percentOf(b.exact_words,sim.eligible_words),'legend legend-exact'),el('span','Close rewording '+percentOf(b.near_words,sim.eligible_words),'legend legend-near'));card.append(split);
  const left=[];if(b.cited_quotation_words)left.push(b.cited_quotation_words+' words in cited quotations');if(b.reference_list_words)left.push(b.reference_list_words+' words in the reference list');
  if(left.length){const note=el('p','Not counted: '+left.join(' and ')+'.','small muted');note.prepend(el('span','','legend legend-excluded'));card.append(note);}
  if(b.uncited_quotation_words)card.append(el('div',b.uncited_quotation_words+' matched words are in quotation marks with no citation next to them. If they are quotations, add a citation.','warning'));
  card.append(el('p','Exact-text coverage of all words, including quotations and references: '+(sim.coverage===null?'not assessable':sim.coverage.toFixed(1)+'%')+'.','small muted'));}
 else if(!b)card.append(el('p',`${sim.matched_words} unique matched words / ${sim.eligible_words} eligible words.`,'small muted'));
 card.append(el('p',`${sim.sources.length} ${sim.sources.length===1?'source':'sources'} checked. Finds copied and lightly reworded text, not reordered or heavily paraphrased text. A match is not a plagiarism judgment.`,'small muted'));return card;}
function similarityEvidence(sim){const card=el('section',undefined,'panel');card.append(el('h2','Matching-source evidence'));
 for(const s of sim.sources)if(s.jaccard!=null)card.append(el('p',(s.title||s.url||s.id)+' · '+s.shared_sequences+' shared / '+s.union_sequences+' distinct '+sim.configuration.n+'-word sequences (Jaccard '+s.jaccard.toFixed(3)+'). Separate from coverage.','small muted'));
 if(!sim.matches.length)card.append(el('p','No verified matches found among the available sources.','muted'));
 const matches=[...sim.matches].sort((a,b)=>(b.counted!==false)-(a.counted!==false)||b.words-a.words);
 for(const match of matches.slice(0,100)){const source=sim.sources.find(s=>s.id===match.source_id);const kind=match.in_reference_list?'reference_list':match.quotation==='cited'?'cited_quotation':(match.kind||'exact');
  const row=el('div',undefined,'source-match');const head=el('div',undefined,'match-head');head.append(el('span',MATCH_LABELS[kind],'tag tag-'+kind),el('strong',source?.title||match.source_id));row.append(head);
  row.append(el('small',(kind==='near'?`${match.identical_words} of ${match.words} words identical`:`${match.words} words`)+` · document offsets ${match.start}–${match.end} · source offsets ${match.source_start}–${match.source_end}`));
  if(match.quotation==='uncited')row.append(el('div','In quotation marks, but no citation was found next to it.','warning'));
  const pair=el('div',undefined,'match-pair');const mine=el('div');mine.append(el('small','Your text'),el('blockquote',match.excerpt));pair.append(mine);
  if(match.source_excerpt){const theirs=el('div');theirs.append(el('small','Source'),el('blockquote',match.source_excerpt));pair.append(theirs);}row.append(pair);
  if(source?.url){const link=el('a',source.url);link.href=source.url;link.target='_blank';link.rel='noopener noreferrer';row.append(link);}
  row.append(el('small',`Source SHA-256: ${source?.text_sha256||'unavailable'}`));card.append(row);}
 if(matches.length>100)card.append(el('p',`Showing the first 100 of ${matches.length} matches. Export JSON for all of them.`,'small muted'));return card;}
function renderAnalysis(result){clear('analysis-result');$('analysis-result').hidden=false;const top=el('div',undefined,'results-top');const sim=result.similarity,det=result.detector;
 if(sim)top.append(similaritySummary(sim));
 if(det){const card=el('section',undefined,'panel');card.append(el('div','AI WRITING PATTERNS','eyebrow'),el('h2','Experimental passage scores'),el('div',String(det.passages.filter(p=>p.eligible).length)+' passages','metric-value'),el('p',`${det.scored_words} of ${det.total_words} words scored. ${det.short_prose_words===undefined?'':det.short_prose_words+' words in short passages, '+det.excluded_words+' excluded.'} No categorical flags.`,'small muted'),el('p','This research model cannot establish authorship and is not equivalent to Turnitin.','small muted'),el('p','Tested only on text from open-source AI models: results on ChatGPT, Claude and Gemini text are unknown.','small muted'));top.append(card);}$('analysis-result').append(top);
 for(const error of result.errors||[])$('analysis-result').append(el('div',error,'warning'));
 if(sim)$('analysis-result').append(similarityEvidence(sim));
 if(det){const card=el('section',undefined,'panel');card.append(el('h2','Passage-level model output'),el('p','Higher values indicate greater similarity to AI-labelled examples in the training sample. Calibration and generalisation are unverified.','small muted'));for(const p of det.passages){const row=el('div',undefined,'score-row');row.append(el('strong',p.score===undefined?'Unscored':p.score.toFixed(3)),el('small',`${p.location} · ${p.words} words · offsets ${p.start}–${p.end}`),el('p',Array.from(state.detail.extraction.text).slice(p.start,Math.min(p.end,p.start+180)).join('')+'…'));card.append(row);}$('analysis-result').append(card);}
}
let passageRequest=0;
const protectedText=new Map();
function passageKey(){const p=state.passages[Number($('passage-select').value)];return p?$('rewrite-document').value+':'+p.start+':'+p.end:null;}
function saveProtected(){const key=passageKey();if(!key)return;const value=$('protected-items').value;if(value.trim())protectedText.set(key,value);else protectedText.delete(key);}
async function loadPassages(){
 const request=++passageRequest;
 $('protected-items').value='';
 state.revision=null;state.revisionJob=null;
 for(const id of ['original-passage','revised-passage','revision-diff','preservation-changes'])clear(id);
 clear('passage-select');state.passages=[];$('generate-revision').disabled=true;$('revision-content').hidden=true;$('revision-empty').hidden=false;const id=$('rewrite-document').value;if(!id){$('original-passage').textContent='Choose a confirmed document version.';return;}const passages=await api('/api/versions/'+id+'/passages');if(request!==passageRequest)return false;state.passages=passages;for(const [i,p]of state.passages.entries())$('passage-select').append(new Option(`${p.location} · ${p.words} words · passage ${i+1}`,String(i)));choosePassage();return true;}
function choosePassage(){ const key=passageKey();$('protected-items').value=key&&protectedText.get(key)||'';const p=state.passages[Number($('passage-select').value)];$('original-passage').textContent=p?.text||'No eligible prose passages.';$('generate-revision').disabled=!p||p.words<10||p.words>500;$('revision-content').hidden=true;$('revision-empty').hidden=false;}
function renderPreservation(report) {
  const list = $('preservation-changes');
  clear('preservation-changes');
  list.setAttribute('aria-live', 'polite');
  if (!report.changes.length) {
    list.append(el('p','No tracked changes found. Check facts, conditions and attribution before saving.','small muted'));
    return;
  }
  const labels = {
    order_of_events: 'Order of events', frequency: 'How often', quantity: 'Amount or limit', relation: 'Reason or contrast',
    certainty: 'How certain it sounds', attribution: 'Who says it', detail_removed: 'Removed detail',
    decision: 'Decision or permission', possible_role_swap: 'Possible reversal', direction: 'Direction or polarity',
    possible_name: 'Possible name change', possible_label: 'Group or condition label', date_order: 'Year order',
    conditions: 'Condition or scope', qualifiers: 'Certainty or obligation',
    scope: 'Who or what is included', quantity_order: 'Order of quantities',
    treatment: 'Treatment or substance', calendar: 'Day or season', months: 'Month',
    units: 'Unit of measurement', volume: 'Volume unit', signed_amounts: 'Amount',
    negations: 'Negation', contractions: 'Negative contraction', named_items: 'Name',
    numbers_and_dates: 'Number or date', written_numbers: 'Number in words',
    protected_text: 'Protected text', acronyms: 'Acronym', citations: 'Citation',
    quotations: 'Quotation', urls: 'Link'
  };
  for (const c of report.changes) {
    const label = labels[c.category] || c.category.replaceAll('_',' ');
    const row = el('div', undefined, 'change-item');
    row.append(el('strong',label));
    if (c.action === 'review') {
      row.append(el('div', c.value), el('div', 'Original — '+c.original),
                 el('div', 'Revision — '+c.revised));
    } else {
      row.append(el('div', c.action.toUpperCase()+' “'+c.value+'”'+(c.count>1?' × '+c.count:'')));
    }
    list.append(row);
  }
}

function renderRevision(result){$('revision-content').hidden=false;$('revision-empty').hidden=true;$('original-passage').textContent=result.original;$('revised-passage').textContent=result.revised;clear('revision-diff');for(const part of result.diff){if(part.operation==='equal')$('revision-diff').append(document.createTextNode(part.original));else{if(part.original)$('revision-diff').append(el('del',part.original));if(part.revised)$('revision-diff').append(el('ins',part.revised));}}renderPreservation(result.preservation);
 $('acknowledge-label').hidden=!result.preservation.changes.length;$('reviewed-revision').checked=false;$('acknowledge-changes').checked=false;const blocked=result.preservation.changes.some(c=>c.category==='protected_text');
 if(blocked) $('preservation-changes').append(el('p','Protected text changed. This candidate cannot be saved.','warning'));
 updateSave();$('accept-revision').textContent=result.accepted_version?'Saved as a new version':'Save as a new version';}
function updateSave(){
  const result=state.revision;
  if(!result)return;
  const changes=result.preservation.changes;
  const reason=result.accepted_version ? 'This version is already saved.'
    : changes.some(c=>c.category==='protected_text') ? 'Generate another suggestion to preserve the protected text.'
    : !$('reviewed-revision').checked ? 'Review the comparison and tick the first box to continue.'
    : changes.length && !$('acknowledge-changes').checked ? 'Review the listed changes before saving.' : '';
  $('save-help').textContent=reason;
  $('accept-revision').disabled=!!reason;
}
// Grammar: suggestions from the local LanguageTool. A fix is applied only when the student accepts it and saves.
const GRAMMAR_KINDS={spelling:'Spelling',grammar:'Grammar',punctuation:'Punctuation',word_choice:'Word choice',style:'Style',capital_letters:'Capital letters'};
function grammarLanguages(){clear('grammar-language');for(const [code,label] of Object.entries(state.me.grammar?.variants||{'en-GB':'British English'}))$('grammar-language').append(new Option(label,code));}
function grammarChosen(){return state.grammar?Object.keys(state.grammar.choices).length:0;}
function updateGrammarButton(){const id=$('grammar-document').value;$('run-grammar').disabled=!id||grammarSending;if(!state.grammar)$('grammar-help').textContent=id?'Ready to check. Long documents take up to a minute.':'Choose a confirmed document version.';}
let grammarSending=false;let grammarRequest=0;
async function openGrammar(job){
 const request=++grammarRequest;
 const detail=await api('/api/versions/'+job.version);if(request!==grammarRequest)return;
 if(!Array.from($('grammar-document').options).some(o=>o.value===job.version)){notify('This document version is no longer available.');return;}
 $('grammar-document').value=job.version;if(job.config?.language)$('grammar-language').value=job.config.language;
 const chars=Array.from(detail.extraction.text);
 const stale=job.result.accepted_version?'saved':null;
 state.grammar={job:job.id,result:job.result,chars,blocks:detail.extraction.blocks,choices:{},ignored:new Set(),saved:stale};
 renderGrammar();
}
function grammarOverlaps(issue){const g=state.grammar;return g.result.issues.some(o=>o.id!==issue.id&&g.choices[o.id]!==undefined&&o.start<issue.end&&issue.start<o.end);}
function renderGrammar(){
 clear('grammar-text');clear('grammar-issues');const g=state.grammar;$('grammar-save').hidden=!g;
 if(!g){$('grammar-count').textContent='0';$('grammar-text').textContent='Run a check to see possible problems marked in your text.';updateGrammarButton();return;}
 const issues=g.result.issues;const open=issues.filter(i=>!g.ignored.has(i.id));
 $('grammar-count').textContent=String(open.length);
 $('grammar-help').textContent=`${issues.length} possible ${issues.length===1?'problem':'problems'} in ${g.result.checked_words} words · ${g.result.variant_label}`+(g.result.reference_list_skipped?' · reference list not checked':'')+'.';
 for(const block of g.blocks){
  const p=el('p',undefined,'document-block');let pos=block.start;
  for(const issue of issues.filter(i=>i.start>=block.start&&i.end<=block.end&&!g.ignored.has(i.id)).sort((a,b)=>a.start-b.start)){
   if(issue.start<pos)continue;
   p.append(document.createTextNode(g.chars.slice(pos,issue.start).join('')));
   const words=g.chars.slice(issue.start,issue.end).join('');const choice=g.choices[issue.id];
   if(choice!==undefined){const span=el('span',undefined,'grammar-fixed');span.append(el('del',words),el('ins',choice));p.append(span);}
   else{const mark=el('button',words,'grammar-mark grammar-'+issue.kind);mark.type='button';mark.title=GRAMMAR_KINDS[issue.kind]||'Possible problem';mark.setAttribute('aria-label',(GRAMMAR_KINDS[issue.kind]||'Possible problem')+': '+words);mark.onclick=()=>{const card=$('grammar-card-'+issue.id);card?.scrollIntoView({block:'nearest'});card?.focus();};p.append(mark);}
   pos=issue.end;
  }
  p.append(document.createTextNode(g.chars.slice(pos,block.end).join('')));$('grammar-text').append(p);
 }
 if(!issues.length)$('grammar-issues').append(el('p','No problems found. The checker can miss errors, so read your text once more yourself.','muted'));
 for(const issue of issues){
  if(g.ignored.has(issue.id))continue;
  const card=el('div',undefined,'grammar-card');card.id='grammar-card-'+issue.id;card.tabIndex=-1;
  card.append(el('span',GRAMMAR_KINDS[issue.kind]||'Possible problem','tag grammar-tag-'+issue.kind));
  const before=g.chars.slice(Math.max(0,issue.start-40),issue.start).join('').replace(/^\S*\s/,'');const after=g.chars.slice(issue.end,issue.end+40).join('').replace(/\s\S*$/,'');
  const context=el('p',undefined,'grammar-context');context.append(document.createTextNode('…'+before),el('mark',g.chars.slice(issue.start,issue.end).join('')),document.createTextNode(after+'…'));
  card.append(el('p',issue.message),context);
  if(issue.kind==='spelling')card.append(el('p','Not in the dictionary. Names and technical terms are often marked: ignore it if the word is right.','small muted'));
  const actions=el('div',undefined,'grammar-actions');const choice=g.choices[issue.id];const blocked=!!g.saved||(choice===undefined&&grammarOverlaps(issue));
  if(choice!==undefined){actions.append(el('span','Accepted: “'+choice+'”','small'));const undo=el('button','Undo','text-button');undo.disabled=!!g.saved;undo.onclick=()=>{delete g.choices[issue.id];renderGrammar();};actions.append(undo);}
  else{
   for(const value of issue.replacements){const b=el('button',value===''?'Delete it':'Use “'+value+'”','secondary small-button');b.disabled=blocked;b.onclick=()=>{g.choices[issue.id]=value;renderGrammar();$('grammar-card-'+issue.id)?.focus();};actions.append(b);}
   if(!issue.replacements.length)actions.append(el('span','No suggestion: edit this yourself in your own copy if needed.','small muted'));
   const ignore=el('button','Ignore','text-button');ignore.disabled=!!g.saved;ignore.onclick=()=>{g.ignored.add(issue.id);renderGrammar();};actions.append(ignore);if(issue.kind==='spelling'){const same=g.result.issues.filter(o=>o.kind==='spelling'&&o.original.toLowerCase()===issue.original.toLowerCase()&&g.choices[o.id]===undefined);if(same.length>1){const all=el('button',`Ignore all ${same.length}`,'text-button');all.disabled=!!g.saved;all.title='Ignore this word everywhere in this check';all.onclick=()=>{for(const o of same)g.ignored.add(o.id);renderGrammar();};actions.append(all);}}
   if(blocked&&!g.saved)actions.append(el('span','Overlaps a fix you accepted.','small muted'));
  }
  card.append(actions);$('grammar-issues').append(card);
 }
 updateGrammarSave();
}
function updateGrammarSave(){const g=state.grammar;if(!g)return;const count=grammarChosen();
 $('grammar-chosen').textContent=count?`${count} accepted ${count===1?'fix':'fixes'} will be saved as a new version. Your current version stays as it is.`:'No fixes accepted yet.';
 const reason=g.saved?'Fixes from this check are already saved. Check the new version to continue.':!count?'Accept at least one suggestion to save.':!$('grammar-reviewed').checked?'Tick the box to confirm you checked each fix.':'';
 $('grammar-save-help').textContent=reason;$('save-grammar').disabled=!!reason;}
$('grammar-reviewed').onchange=updateGrammarSave;
$('grammar-document').onchange=()=>{grammarRequest++;if(grammarChosen()&&!confirm('Discard the fixes you accepted from this check?')){$('grammar-document').value=state.grammar.result.version_id;return;}state.grammar=null;$('grammar-reviewed').checked=false;renderGrammar();};
$('run-grammar').onclick=wrap(async()=>{const id=$('grammar-document').value;if(!id)throw new Error('Choose a confirmed document version.');if(grammarChosen()&&!confirm('Start a new check and discard the fixes you accepted?'))return;grammarSending=true;updateGrammarButton();try{await api('/api/grammar',{method:'POST',body:{version_id:id,language:$('grammar-language').value}});state.grammar=null;renderGrammar();$('grammar-help').textContent='Grammar check queued. Results appear here when it finishes.';await refreshJobs();}finally{grammarSending=false;updateGrammarButton();}});
$('save-grammar').onclick=wrap(async()=>{const g=state.grammar;if(!g)return;$('save-grammar').disabled=true;try{const r=await api('/api/grammar/'+g.job+'/accept',{method:'POST',body:{reviewed:$('grammar-reviewed').checked,fixes:g.choices}});g.saved=r.version_id;state.grammar=null;$('grammar-reviewed').checked=false;renderGrammar();await refreshDocuments();await selectVersion(r.version_id);setTab('analyse');notify('Saved as a new version. Confirm its text before running checks.');}finally{updateGrammarSave();}});
$('reviewed-revision').onchange=updateSave;
$('acknowledge-changes').onchange=updateSave;
document.querySelectorAll('[data-tab]').forEach(n=>n.onclick=()=>setTab(n.dataset.tab));
let registration=false;
$('register-toggle').onclick=()=>{registration=!registration;$('invite-label').hidden=!registration;$('auth-title').textContent=registration?'Join the private pilot.':'Welcome back.';$('login-button').textContent=registration?'Create invited account':'Open workspace';$('register-toggle').textContent=registration?'Already have an account?':'Have an invitation?';};
$('login-form').onsubmit=async e=>{e.preventDefault();$('auth-error').textContent='';$('login-button').disabled=true;try{await api(state.me.setup_required?'/api/setup':registration?'/api/register':'/api/login',{method:'POST',body:{name:$('account-name').value,password:$('password').value,invite:$('invite-code').value}});$('password').value='';await boot();}catch(err){$('auth-error').textContent=err.message;}finally{$('login-button').disabled=false;}};
$('logout').onclick=wrap(async()=>{await api('/api/logout',{method:'POST'});location.reload();});
$('mobile-logout').onclick=$('logout').onclick;
for(const id of ['upload-open','upload-inline'])$(id).onclick=()=>$('upload-dialog').showModal();
$('upload-close').onclick=()=>$('upload-dialog').close();$('method-button').onclick=()=>$('method-dialog').showModal();$('method-close').onclick=()=>$('method-dialog').close();
$('upload-form').onsubmit=wrap(async e=>{e.preventDefault();const file=$('upload-file').files[0];if(!file)return;if(file.size>10*1024*1024)throw new Error('Maximum upload is 10 MB.');const data=new FormData();data.append('file',file);data.append('title',$('upload-title').value);$('upload-submit').disabled=true;try{const result=await api('/api/documents',{method:'POST',body:data});$('upload-dialog').close();$('upload-form').reset();await refreshDocuments();await selectVersion(result.version_id);setTab('analyse');await refreshJobs();notify('Uploaded. Extraction is queued.');}finally{$('upload-submit').disabled=false;}});
$('confirm-extraction').onclick=wrap(async()=>{if(!$('confirm-check').checked)throw new Error('Review the extracted text and tick the confirmation first.');await api('/api/versions/'+state.version+'/confirm',{method:'POST',body:{reviewed:true,english:true}});await selectVersion(state.version);notify('Extraction confirmed.');});
$('similarity-check').onchange=()=>{
  if(!$('similarity-check').checked)discardSearch();
  updateChecks();
};
$('detector-check').onchange=updateChecks;
$('search-clear').onclick=()=>{discardSearch();$('search-preview').focus();};
$('search-queries').oninput=()=>{$('search-consent').checked=false;updateChecks();};
$('search-consent').onchange=updateChecks;
$('reference-select').onchange=updateChecks;
$('source-urls').oninput=updateChecks;
$('protected-items').oninput=saveProtected;
$('search-preview').onclick=wrap(async()=>{
  discardSearch();
  const request=previewRequest;
  const data=await api('/api/versions/'+state.version+'/search-preview');
  if(request!==previewRequest)return;
  if(!data.queries.length){notify('No excerpts available for this document.');return;}
  $('search-queries').value=data.queries.map(q=>q.replace(/\s+/g,' ')).join('\n');
  $('search-box').hidden=false;
  $('search-preview').setAttribute('aria-expanded','true');
  $('search-queries').focus();
});
function lines(id){
  return $(id).value.split('\n').map(s=>s.trim()).filter(Boolean);
}
$('run-analysis').onclick=wrap(async()=>{
  const similarity=$('similarity-check').checked;
  const approved=similarity && state.me.web_search_configured && !$('search-box').hidden && $('search-consent').checked;
  const queries=approved ? lines('search-queries') : [];
  if(approved && !queries.length)throw new Error('Add an excerpt or discard the preview.');
  if(queries.length>8 || queries.some(q=>q.length>500))throw new Error('Use up to eight lines of 500 characters each.');
  const body={
    version_id:state.version, detector:$('detector-check').checked, similarity,
    reference_ids:similarity ? Array.from($('reference-select').selectedOptions,n=>n.value) : [],
    urls:similarity ? lines('source-urls') : [],
    search_queries:queries, search_consent:queries.length>0
  };
  const previewOpen=!$('search-box').hidden;
  sending=true;
  $('search-consent').checked=false;
  updateChecks();
  try{
    await api('/api/analyses',{method:'POST',body});
    if(previewOpen){
      discardSearch();
      searchNote=queries.length ? 'Excerpts were sent with that analysis only. Preview again to search in another one.'
        : 'Those excerpts were not approved, so that analysis did not search the web.';
    }
    await refreshJobs();
    notify('Analysis queued. Follow it in Activity.');
  }finally{sending=false;updateChecks();}
});
$('rewrite-document').onchange=wrap(loadPassages);$('passage-select').onchange=choosePassage;
$('generate-revision').onclick=wrap(async()=>{const p=state.passages[Number($('passage-select').value)];if(!p)throw new Error('Choose a passage.');await api('/api/revisions',{method:'POST',body:{version_id:$('rewrite-document').value,start:p.start,end:p.end,protected:$('protected-items').value.split('\n').map(s=>s.trim()).filter(Boolean)}});await refreshJobs();notify('Local revision queued. The original remains unchanged.');});
$('accept-revision').onclick=wrap(async()=>{const r=await api('/api/revisions/'+state.revisionJob+'/accept',{method:'POST',body:{reviewed:$('reviewed-revision').checked,acknowledge_changes:$('acknowledge-changes').checked}});state.revision=null;await refreshDocuments();await selectVersion(r.version_id);setTab('analyse');notify('Saved as a new version. Review its extraction before analysis.');});
$('refresh-jobs').onclick=wrap(refreshJobs);$('create-invite').onclick=wrap(async()=>{const r=await api('/api/invites',{method:'POST'});$('invite-output').textContent='Invitation (valid 24 hours, single use): '+r.invite;});
boot().catch(err=>notify(err.message));
setInterval(()=>{if(state.me?.authenticated)refreshJobs().catch(()=>{});},2500);
