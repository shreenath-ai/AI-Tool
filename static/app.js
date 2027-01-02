/* The app: one document moves through similarity, humanizer, grammar, AI detector and download.
   Nothing is saved until the student has looked at the changes and pressed Save. All text from documents goes through esc(). */
'use strict';
const app = document.getElementById('app');
const KEYS = ['sim', 'hum', 'gram', 'ai', 'fin'];
const NAMES = { sim: 'Similarity checker', hum: 'Humanizer', gram: 'Grammar checker', ai: 'AI detector', fin: 'Download' };
const LEVELS = ['Year 1', 'Year 2', 'Year 3', 'Year 4', 'Master’s', 'PhD', 'Lecturer'];
const STYLES = ['APA', 'Harvard', 'MLA', 'Chicago'];
const SPELLING = { 'en-GB': 'British', 'en-US': 'American', 'en-CA': 'Canadian', 'en-AU': 'Australian' };
const LIMIT = 5000;
const calm = matchMedia('(prefers-reduced-motion: reduce)');
let me = null, doc = null, view = null, timer = 0, visit = 0;

const esc = t => String(t ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const words = t => (t.match(/[\p{L}\p{N}]+(?:['’][\p{L}\p{N}]+)*/gu) || []).length;
const num = n => n.toLocaleString('en-GB');
const day = s => new Date(s * 1000).toLocaleDateString('en-GB', { day: 'numeric', month: 'long' });
const many = (n, one, more = one + 's') => num(n) + ' ' + (n === 1 ? one : more);
/* The server says "CODE: sentence"; the student needs the sentence. */
const plain = t => String(t || 'Something went wrong. Please try again.').replace(/^[A-Z_]{4,}: /, '');
const store = { get(k) { try { return JSON.parse(sessionStorage.getItem(k)); } catch { return null; } }, set(k, v) { try { sessionStorage.setItem(k, JSON.stringify(v)); } catch { /* storage is off */ } } };

async function api(path, body, method) {
  const options = { method: method || (body === undefined ? 'GET' : 'POST'), headers: {} };
  if (options.method !== 'GET') options.headers['X-CSRF-Token'] = me?.csrf || '';
  if (body instanceof FormData) options.body = body;
  else if (body !== undefined) { options.headers['Content-Type'] = 'application/json'; options.body = JSON.stringify(body); }
  let response;
  try { response = await fetch(path, options); } catch { throw new Error('We cannot reach Submitoo. Check your connection and try again.'); }
  const data = await response.json().catch(() => ({}));
  if (response.status === 401) { app.innerHTML = ''; try { sessionStorage.clear(); sessionStorage.setItem('wl-expired', '1'); } catch { /* storage is off */ } location.replace('/sign-in'); throw new Error('Your session expired.'); }
  if (!response.ok) throw new Error(plain(typeof data.detail === 'string' ? data.detail : 'Please check what you typed.'));
  return data;
}

/* ---------- shared pieces ---------- */
const initial = () => esc((me.profile?.name || me.name || '?')[0].toUpperCase());
const shown = () => esc(me.profile?.name || me.name);
const bar = () => `<header class="bar"><a class="nm" href="#/">Submitoo</a><a class="me" href="#/profile"><span>${shown()}</span><i aria-hidden="true">${initial()}</i><b class="sr">Your profile</b></a></header>`;
const q = s => app.querySelector(s);
const say = t => { const e = q('.say'); if (e) { e.textContent = t; if (t) e.scrollIntoView({ block: 'nearest' }); } };
function show(html, title) { clearTimeout(timer); app.innerHTML = html; document.title = (title ? title + ' · ' : '') + 'Submitoo'; }
const options = (list, now) => list.map(([v, t]) => `<option value="${esc(v)}"${v === now ? ' selected' : ''}>${esc(t)}</option>`).join('');

async function upload(file, extra = {}) {
  if (!/\.(docx|pdf)$/i.test(file.name) && !extra.pasted) throw new Error(/\.doc$/i.test(file.name) ? 'This is an old Word file (.doc). Open it in Word and save it as .docx.' : 'Choose a Word (.docx) or PDF file.');
  if (file.size > 10 * 1024 * 1024) throw new Error('This file is larger than 10 MB.');
  const form = new FormData();
  form.append('file', file); if (extra.title) form.append('title', extra.title); if (extra.source_for) form.append('source_for', extra.source_for);
  return api('/api/documents', form);
}

/* ---------- start ---------- */
async function home() {
  const mine = ++visit, list = await api('/api/documents');
  me = await api('/api/me'); if (mine !== visit) return;
  const left = me.words_left === null ? '' : `<p class="left">You can check ${num(me.words_left)} more words today. The limit is ${num(me.daily_words)} words in 24 hours, and each document counts once.</p>`;
  const where = { read: 'Check the text we read', sim: 'Next: Similarity checker', hum: 'Next: Humanizer', gram: 'Next: Grammar checker', fin: 'Ready to download' };
  show(`<main class="ap st"><div class="room"></div>${bar()}<div class="sw"><h1 class="big">Check your document</h1>${left}<p class="say" role="alert"></p><div class="pa two2"><section><h2><label for="pt">Paste your text</label></h2><textarea id="pt" placeholder="Paste your full assignment here"></textarea><div class="row"><button type="button" class="go off" id="paste" aria-disabled="true">Check this text</button><span class="soft" id="wc" role="status">0 of 5,000 words</span></div></section>
<section><h2>Upload a document</h2><label class="dz"><input type="file" class="sr" id="file" accept=".docx,.pdf"><b>Drop your file here</b><span>Word or PDF, up to 5,000 words</span><small>A Word file comes back with the changes in it. For a PDF, you get a new, simple Word file.</small></label><div class="row"><button type="button" class="go" id="pick">Choose a file</button></div></section></div>
${list.length ? `<section class="rec"><h2>Your documents</h2><ul>${list.map(d => `<li><a href="#/doc/${d.id}"><b>${esc(d.title)}</b><span>${where[d.next]}</span><small>We delete it on ${day(d.delete_on)}</small></a></li>`).join('')}</ul></section>` : ''}</div></main>`);
  const text = q('#pt'), button = q('#paste'), file = q('#file'), zone = q('.dz');
  const ok = () => { const n = words(text.value); return n > 0 && n <= LIMIT; };
  const send = async (f, extra) => { say(''); button.disabled = q('#pick').disabled = true; try { const r = await upload(f, extra); location.hash = '#/doc/' + r.document_id; } catch (e) { button.disabled = q('#pick').disabled = false; file.value = ''; say(e.message); } };
  text.addEventListener('input', () => { const n = words(text.value); q('#wc').textContent = num(n) + ' of 5,000 words' + (n > LIMIT ? '. Please shorten it.' : ''); button.classList.toggle('off', !ok()); button.setAttribute('aria-disabled', !ok()); });
  button.addEventListener('click', () => { if (!ok()) { text.focus(); return; } const first = text.value.trim().split('\n')[0].trim(); send(new File([text.value], 'pasted-text.txt', { type: 'text/plain' }), { pasted: true, title: first.length > 60 ? first.slice(0, 57).trimEnd() + '…' : first }); });
  q('#pick').addEventListener('click', () => file.click());
  file.addEventListener('change', () => file.files[0] && send(file.files[0]));
  for (const t of ['dragover', 'dragleave', 'drop']) zone.addEventListener(t, e => { e.preventDefault(); zone.classList.toggle('over', t === 'dragover'); if (t === 'drop' && e.dataTransfer.files[0]) send(e.dataTransfer.files[0]); });
}

/* ---------- the document on paper ---------- */
/* mark(block, text) returns the HTML of one block, so each step can draw its own marks. */
function paper(mark, h1, h2) {
  let out = '', table = 0, list = false, first = true, refs = false;
  for (const b of doc.blocks) {
    const t = doc.text.slice(b.start, b.end);
    if (b.kind === 'table') { if (!table) out += (list ? '</ul>' : '') + '<p class="gap">A table is here. We do not check tables.</p>'; table = 1; list = false; continue; }
    table = 0;
    const isRef = refs && !b.heading;
    if (isRef && !list) { out += '<ul class="refs">'; list = true; }
    if (!isRef && list) { out += '</ul>'; list = false; }
    const inner = mark(b, t).replace(/\n/g, '<br>');
    if (b.heading) { refs = /^\s*(references|reference list|bibliography|works cited|literature cited|sources)\s*:?\s*$/i.test(t); out += first ? `<${h1}>${inner}</${h1}>` : `<${h2}>${inner}</${h2}>`; } else out += isRef ? `<li>${inner}</li>` : `<p>${inner}</p>`;
    first = false;
  }
  return out + (list ? '</ul>' : '');
}
const withItalic = (b, t) => { const i = b.italic ? t.indexOf(b.italic) : -1; return i < 0 ? esc(t) : esc(t.slice(0, i)) + '<i>' + esc(b.italic) + '</i>' + esc(t.slice(i + b.italic.length)); };
/* Python counts characters, JavaScript counts 16-bit units: turn the server's offsets into ours once per load. */
function align() {
  if (!doc.text || !/[\ud800-\udfff]/.test(doc.text)) return;
  const at = []; let i = 0; for (const c of doc.text) { at.push(i); i += c.length; } at.push(i);
  const fix = x => { x.start = at[x.start]; x.end = at[x.end]; };
  doc.blocks.forEach(fix); for (const k of ['sim', 'hum', 'gram']) doc.steps[k].items?.forEach(fix);
}
async function fetchDoc(id) { const d = await api('/api/flow/' + id); doc = d; align(); return d; }

/* ---------- sources to compare with ---------- */
let find = true; // look for papers for sentences without a source; the student can switch it off
const finding = () => !!doc.finds && find;
const ABOUT = 'We look for real research papers for sentences that need a source, and write the citation for you.';
const finder = () => doc.finds ? `<label class="tick"><input type="checkbox" data-in="find"${find ? ' checked' : ''}><span>Find papers for me. Only key words from those sentences go to open paper databases (OpenAlex, Europe PMC, Crossref), never your text or your name.</span></label>` : '';
function sources() {
  const list = doc.sources.map(s => `<li${s.state === 'failed' ? ' class="bad"' : ''}><span>${esc(s.name)}${s.state === 'failed' ? ': we could not read this file' : s.state !== 'ready' ? ', reading' : ''}</span><button type="button" data-do="drop:${s.id}" aria-label="Remove ${esc(s.name)}">×</button></li>`).join('');
  return `${list ? `<ul class="chips">${list}</ul>` : ''}<div class="row"><button type="button" class="no" data-do="addfile">Add a file</button><button type="button" class="no" data-do="addlink">Add a link</button><input type="file" class="sr" id="srcfile" accept=".docx,.pdf" multiple tabindex="-1" aria-hidden="true"></div>${view.link ? '<form class="linkrow" id="linkform"><input type="url" id="link" aria-label="Link to a public web page" placeholder="https://" maxlength="2000" required><button class="no">Add</button></form>' : ''}`;
}
async function sourceAct(k, v) {
  if (k === 'addfile') { q('#srcfile').click(); return; }
  if (k === 'addlink') { view.link = true; redraw(); q('#link').focus(); return; }
  if (k === 'drop') { await api(`/api/flow/${doc.id}/sources/${v}`, undefined, 'DELETE'); await refresh(); }
}
async function addFiles(files) {
  for (const f of files) await upload(f, { source_for: doc.id });
  await refresh();
}
function wireSources() {
  app.onchange = e => { if (e.target.id === 'srcfile') guard(() => addFiles([...e.target.files])); };
  app.onsubmit = e => { if (e.target.id === 'linkform') { e.preventDefault(); guard(async () => { const url = q('#link').value.trim(); await api(`/api/flow/${doc.id}/links`, { url }); view.link = false; await refresh(); }); } };
}
const redraw = () => (view.name === 'read' ? drawRead() : draw());
async function guard(job) { const mine = visit; try { await job(); } catch (e) { if (mine !== visit) return; if (q('.toast')) toast(e.message); else say(e.message); } }
async function refresh() { const mine = visit, id = doc.id; await fetchDoc(id); if (mine === visit) redraw(); }
function poll(ms = 1500) { clearTimeout(timer); const mine = visit; timer = setTimeout(async () => { if (mine !== visit) return; try { await fetchDoc(doc.id); } catch { if (mine === visit) poll(5000); return; } if (mine === visit) redraw(); }, ms); }
const waiting = () => doc.sources.some(s => s.state === 'queued' || s.state === 'running');

/* ---------- is this your text? ---------- */
function drawRead() {
  const r = doc.reading;
  if (!doc.text) {
    const failed = r && r.state === 'failed';
    show(`<main class="ap rd"><div class="room"></div>${bar()}<div class="rw"><section class="ask"><h1 class="big">${failed ? 'We could not read this file' : 'Reading your document'}</h1><p role="status">${failed ? esc(plain(r.error)) : 'This takes a few seconds.'}</p>${failed ? '<div class="row"><button type="button" class="go" data-do="away">Use a different file</button></div>' : ''}</section></div></main>`, doc.title);
    if (!failed) poll(700);
    return;
  }
  const ticked = q('#ok')?.checked, top = q('.tx')?.scrollTop || 0;
  const notes = doc.warnings.filter(w => !/^A PDF does not/.test(w));
  show(`<main class="ap rd"><div class="room"></div>${bar()}<div class="rw"><article class="pa tx" tabindex="0" aria-label="The text we read">${paper(withItalic, 'h2', 'h3')}</article>
<section class="ask"><h1 class="big">Is this your text?</h1><p>We read ${many(doc.words, 'word')} in ${esc(doc.title)}. Check that nothing is missing before we start.</p>${notes.length ? `<ul class="warnl">${notes.map(w => `<li>${esc(w)}</li>`).join('')}</ul>` : ''}<p class="say" role="alert"></p><label class="tick"><input type="checkbox" id="ok"${ticked ? ' checked' : ''}><span>Yes, the text is complete, in order and in English</span></label>
<div class="src"><h2>${doc.finds ? 'Your sources' : 'Compare with your sources'}</h2>${doc.finds ? `<p>${ABOUT}</p>${finder()}<p>Did you copy or reword something? Add that source too, and we look for matching words.</p>` : '<p>Similarity looks for matching words in the sources you add here. It does not search the web.</p>'}${sources()}</div>
<div class="row"><button type="button" class="go${ticked ? '' : ' off'}" data-do="begin" aria-disabled="${!ticked}">Start the check</button><button type="button" class="lkb" data-do="away">Use a different file</button></div></section></div></main>`, doc.title);
  q('.tx').scrollTop = top;
  q('#ok').addEventListener('change', e => { const g = q('[data-do=begin]'); g.classList.toggle('off', !e.target.checked); g.setAttribute('aria-disabled', !e.target.checked); });
  if (waiting()) poll();
}
async function readAct(k, v) {
  if (k === 'away') { await api('/api/documents/' + doc.id, undefined, 'DELETE'); location.hash = '#/'; return; }
  if (k !== 'begin') return sourceAct(k, v);
  if (!q('#ok').checked) { q('#ok').focus(); return; }
  if (waiting()) { say('We are still reading your sources. Try again in a moment.'); return; }
  await api(`/api/versions/${doc.version}/confirm`, { reviewed: true, english: true });
  await fetchDoc(doc.id); work();
}

/* ---------- the steps ---------- */
function work() {
  const steps = doc.steps, next = KEYS.slice(0, 3).find(k => steps[k].state !== 'done') || 'fin';
  view = { name: 'work', tab: next, at: { sim: 0, hum: 0, gram: 0 }, pick: {}, link: false, edit: '', typed: '', tick: false, example: false, busy: false };
  const bead = (k, t) => `<li><button type="button" data-do="tab:${k}"><i aria-hidden="true"></i><b>${t}</b><small></small></button></li>`;
  show(`<main class="ap wk"><div class="room"></div><header class="bar"><a href="#/" class="dk">My documents</a><b class="tt">${esc(doc.title)}</b><span class="ver" role="status"></span><a class="me" href="#/profile"><span>${shown()}</span><i aria-hidden="true">${initial()}</i><b class="sr">Your profile</b></a></header>
<nav aria-label="Steps for this document"><ol class="th">${bead('sim', 'Similarity<span class="lg"> checker</span>')}${bead('hum', 'Humanizer')}${bead('gram', 'Grammar<span class="lg"> checker</span>')}${bead('ai', 'AI detector')}${bead('fin', 'Download')}</ol></nav>
<div class="two"><article class="sheet pa" tabindex="0" aria-label="Your document"><div class="essay"></div><div class="beam" aria-hidden="true"></div></article><section class="slip pa" tabindex="-1" aria-live="polite" aria-label="What we found"></section></div>
<svg class="thread" aria-hidden="true"><path pathLength="1"/><circle r="0"/></svg><div class="toast" role="status"></div></main>`, doc.title);
  q('.sheet').addEventListener('scroll', () => line(), { passive: true });
  view.watch = new ResizeObserver(() => line()); view.watch.observe(q('.wk')); document.fonts.ready.then(() => line());
  open(view.tab);
}
const step = k => doc.steps[k] || { state: 'off' };
/* Choices live in this browser tab until they are saved: {item id: {c: 'use' | 'keep', own, pick}}. */
const choiceKey = k => 'sb-' + step(k).job;
const chosen = k => view.pick[k + step(k).job] ||= store.get(choiceKey(k)) || {};
const keepChoices = k => store.set(choiceKey(k), chosen(k));
const using = k => step(k).state === 'review' ? Object.values(chosen(k)).filter(c => c.c === 'use').length : 0;
const option = i => i.options ? i.options.find(o => o.source === chosen('sim')[i.id]?.pick) || i.options[0] : i;
const result = (k, i) => { const c = chosen(k)[i.id]; return c?.own ?? (i.options ? option(i).to : c?.pick ?? i.to); };
const unsaved = k => ['sim', 'hum', 'gram'].find(x => x !== k && using(x));

async function open(k) {
  Object.assign(view, { tab: k, edit: '', tick: false, error: '' });
  draw(true);
  if (['sim', 'hum', 'gram'].includes(k) && step(k).state === 'new' && !unsaved(k) && !(k === 'sim' && !doc.sources.length && !finding())) await begin(k);
  if (k === 'fin') await recheck();
}
async function begin(k) {
  if (view.busy) return; view.busy = true; const mine = visit;
  try { await api(`/api/flow/${doc.id}/${k}/start`, k === 'sim' ? { find } : {}); await fetchDoc(doc.id); } catch (e) { view.error = e.message; }
  view.busy = false; if (mine === visit) draw(true);
}
async function recheck() {
  const s = step('sim'); if (s.state !== 'done' || s.skipped || s.share === null || doc.final) return;
  const mine = visit;
  try { await api(`/api/flow/${doc.id}/final/start`, {}); await fetchDoc(doc.id); } catch { return; /* the page then shows the first value only */ }
  if (mine === visit) draw();
}
function toast(t) { const e = q('.toast'); if (!e) return; e.textContent = t; e.classList.add('on'); clearTimeout(toast.t); toast.t = setTimeout(() => e.classList.remove('on'), 4200); }
const clash = (k, item) => step(k).items.some(o => o !== item && chosen(k)[o.id]?.c === 'use' && o.start < item.end && item.start < o.end);

async function workAct(k, v) {
  const t = view.tab, items = step(t).items || [], item = items[view.at[t]];
  if (k === 'tab') return open(v);
  if (k === 'at') { view.at[t] = +v; view.edit = ''; if (chosen(t)[items[+v].id]) { delete chosen(t)[items[+v].id]; keepChoices(t); view.tick = false; } }
  if (k === 'go') { view.at[t] = (view.at[t] + +v + items.length) % items.length; view.edit = ''; }
  if (k === 'pick') { chosen(t)[item.id] = { pick: item.options ? item.options[+v].source : item.replacements[+v] }; }
  if (k === 'use') { if (clash(t, item)) return toast('This overlaps a change you already chose.'); chosen(t)[item.id] = { c: 'use', ...(chosen(t)[item.id]?.pick ? { pick: chosen(t)[item.id].pick } : {}) }; keepChoices(t); next(); }
  if (k === 'keep') { chosen(t)[item.id] = { c: 'keep' }; keepChoices(t); next(); }
  if (k === 'own') { const own = view.typed.replace(/\s+/g, ' ').trim(); if (!own) return; chosen(t)[item.id] = { c: 'use', own, ...(item.options ? { pick: option(item).source } : {}) }; keepChoices(t); view.edit = ''; next(); }
  if (k === 'edit') { view.edit = v; view.typed = result(t, item) ?? item.original; }
  if (k === 'ask') view.edit = 'src';
  if (k === 'details') {
    const f = [...app.querySelectorAll('[data-in=det]')].map(x => x.value.trim());
    await api(`/api/flow/${doc.id}/details`, { source: item.source, place: item.place, author: f[0], year: f[1], title: f[2], page: f[3] });
    const places = { ...view.at }; await fetchDoc(doc.id); view.at = places; view.edit = '';
  }
  if (k === 'again') return begin(t);
  if (k === 'save' || k === 'skip') return save(t);
  if (k === 'example') view.example = !view.example;
  if (['addfile', 'addlink', 'drop'].includes(k)) return sourceAct(k, v);
  draw(true);
}
function next() { const t = view.tab, items = step(t).items, i = items.findIndex(x => !chosen(t)[x.id]?.c); if (i >= 0) view.at[t] = i; }
async function save(t) {
  if (view.busy) return; view.busy = true; draw();
  const body = { reviewed: view.tick, version_id: doc.version, choices: {} }, mine = visit;
  if (step(t).state === 'review') for (const i of step(t).items) { const c = chosen(t)[i.id]; if (c?.c === 'use') body.choices[i.id] = { ...(c.own !== undefined ? { own: c.own } : {}), ...(c.pick && (i.options || c.own === undefined) ? { pick: c.pick } : {}) }; }
  const key = choiceKey(t);
  try {
    const r = await api(`/api/flow/${doc.id}/${t}/save`, body); try { sessionStorage.removeItem(key); } catch { /* storage is off */ }
    await fetchDoc(doc.id); view.busy = false; if (mine !== visit) return;
    if (r.used) toast(`Saved as version ${doc.versions}. Your earlier version is kept until ${day(doc.delete_on)}.`);
    open(KEYS[KEYS.indexOf(t) + 1]);
  } catch (e) { view.busy = false; if (mine === visit) { draw(); toast(e.message); } }
}
/* The share of words still without a proper citation, with the choices made so far. Measured again on the final text. */
const share = () => { const s = step('sim'), used = s.items.filter(i => chosen('sim')[i.id]?.c === 'use').reduce((n, i) => n + i.words, 0); return Math.max(0, s.share - 100 * used / doc.words); };
const pct = n => n > 0 && n < .5 ? 'under 1%' : Math.round(n) + '%';
/* Sentences that need a source and did not get one are named, so that nobody thinks the text is complete. */
function without(f) {
  if (!f) return '';
  const why = f.unavailable === 'FIND_BUDGET' ? 'We ran out of time, so some sentences were not looked up.' : f.unavailable ? 'The search for papers did not work this time, so some sentences were not looked up. You can try again later.' : f.looked < f.total ? `We looked up the ${f.looked} clearest of ${f.total} sentences.` : '';
  return (why ? `<div class="warn">${why}</div>` : '') + (f.without.length ? `<details class="soft"><summary>${f.without.length === 1 ? '1 more sentence may need a source' : `${f.without.length} more sentences may need a source`}</summary><p>We found no paper that clearly says the same. Add a source yourself, or check that the sentence is right.</p><ul>${f.without.map(x => `<li>${esc(x)}</li>`).join('')}</ul></details>` : '');
}
/* What we could not read in the source is said, never guessed. */
function gaps(c) {
  const d = c.details || {}, no = [], m = d.missing || [];
  if (!d.found) return '';
  if (m.includes('author')) no.push('No author found, so we use the title.');
  if (m.includes('year')) no.push('No clear year found, so we write “n.d.” (no date).');
  if (c.kind === 'quote' && !d.page) no.push('No page number found.');
  return `<div class="warn"><b>Check it with your source.</b> We read these details from it.${d.by_site ? ' The page names no person, so the website stands as the author.' : ''}${no.map(x => ' ' + x).join('')}</div>`;
}
function warning(changes) {
  const lines = changes.slice(0, 4).map(c => c.action === 'removed' ? `“${esc(c.value)}” is gone.` : c.action === 'added' ? `“${esc(c.value)}” is new.` : esc(c.value));
  return lines.length ? `<div class="warn"><b>Check the meaning.</b> ${[...new Set(lines)].join(' ')}</div>` : '';
}

function panel() {
  const t = view.tab, s = step(t), B = (x, d, c = 'go', o = '') => `<button type="button" class="${c}" data-do="${d}"${o}>${x}</button>`, row = (...b) => '<div class="row">' + b.join('') + '</div>', H = (h, p = '') => '<h2>' + h + '</h2>' + (p ? '<p>' + p + '</p>' : '');
  const after = NAMES[KEYS[KEYS.indexOf(t) + 1]];
  if (t === 'ai') return view.example ? '<p class="tag">Example of how it could look</p>' + H('No passages marked', 'This is not a result for your text. A real check would read every sentence in your final version.') + '<p>A result like this would not prove who wrote the text, and other checkers can give a different result.</p>' + row(B('Continue to download', 'tab:fin'), B('Hide example', 'example', 'no')) + '<p class="soft foot">Experimental. Results on ChatGPT, Claude and Gemini text are unknown.</p>'
    : H('The AI detector is off for now', 'It is not trained yet. When it is ready, it will read your final version and mark passages that look like AI writing.') + row(B('Continue to download', 'tab:fin'), B('Show an example', 'example', 'no'));
  if (t === 'fin') {
    const open = KEYS.slice(0, 3).filter(k => step(k).state !== 'done'), r = (k, b) => `<li><b>${NAMES[k]}</b><span>${b}</span></li>`, f = doc.final, a = step('sim');
    const now = f?.state === 'succeeded' ? ', now ' + pct(f.share) : f && f.state !== 'failed' ? ', checking again' : '';
    const line2 = (k, what) => step(k).state === 'done' ? (step(k).total ? `${step(k).used} of ${step(k).total} ${what}` : 'Nothing found') : 'Not finished';
    return H(open.length ? 'Not finished yet' : 'Your document is ready', open.length ? 'You can download now, or go back to the steps you have not saved.' : 'Read it once more before you hand it in.') + (open.length ? row(...open.map(k => B(NAMES[k], 'tab:' + k, 'no'))) : '')
      + `<ul class="sum">${r('sim', a.state !== 'done' ? 'Not finished' : a.skipped ? 'Skipped, no sources added' : a.share === null ? line2('sim', 'sources added') : pct(a.share) + now)}${r('hum', line2('hum', 'changed'))}${r('gram', line2('gram', 'corrected'))}${r('ai', 'Off for now')}</ul>`
      + `<div class="row"><a class="go" href="/api/documents/${doc.id}/word" download>Download Word</a></div><p>${doc.word_file ? 'This is your own Word file with the changes in it.' : 'This is a new, simple Word file with your text and the changes.'}</p><p class="soft foot">${many(doc.versions, 'version')} ${doc.versions === 1 ? 'is' : 'are'} kept until ${day(doc.delete_on)}. Check your university’s rules on AI help, and say which tools you used if you have to.</p>`;
  }
  const other = unsaved(t);
  if (other && s.state === 'new') return H('Save your other changes first', `You chose changes in the ${NAMES[other]} that are not saved yet. The ${NAMES[t]} reads the newest saved version.`) + row(B('Go back to the ' + NAMES[other], 'tab:' + other));
  if (view.error) return H('This did not start', esc(view.error)) + row(B('Try again', 'again'), ...(t === 'fin' ? [] : [B('Go to ' + after, 'tab:' + KEYS[KEYS.indexOf(t) + 1], 'no')]));
  if (s.state === 'failed') return H('This check stopped', esc(plain(s.error))) + row(B('Try again', 'again'));
  if (t === 'sim' && s.state === 'new' && !view.busy) return (doc.finds ? H('Your sources', ABOUT) + finder() + '<p>You can also add the books, articles or pages you used. We look for words that match them.</p>' : H('Compare with your sources', 'Add the books, articles or pages you used. We look for words that match them. We do not search the web.')) + `<div class="src">${sources()}</div>` + row(...(doc.sources.length || finding() ? [B(waiting() ? 'Reading your sources' : 'Start the check', 'again', 'go', waiting() ? ' disabled' : '')] : []), B('Skip this step', 'skip', 'no'));
  if (s.state === 'new' || s.state === 'working') return H({ sim: finding() ? 'Looking for your sources' : 'Comparing with your sources', hum: 'Reading every sentence', gram: 'Checking grammar' }[t], 'We are reading the whole document' + (doc.versions > 1 ? ', with the changes you saved.' : '.')) + '<div class="bar2" aria-hidden="true"><i></i></div>' + (s.stage && !/^(Processing|Starting|Waiting for worker)/.test(s.stage) ? `<p>${esc(s.stage)}</p>` : '') + `<p class="soft">Step ${KEYS.indexOf(t) + 1} of 4${t === 'hum' ? ', the slowest one. We write a suggestion only for the sentences we point at.' : t === 'sim' && finding() ? '. Finding papers takes one to three minutes.' : '.'} You can leave this page and come back.</p>`;
  if (s.state === 'done') return H(NAMES[t] + ' is done', s.skipped ? 'You skipped this step.' : s.total ? `You used ${s.used} of ${many(s.total, 'suggestion')}.` : 'There was nothing to change.') + row(B('Continue to ' + after, 'tab:' + KEYS[KEYS.indexOf(t) + 1]));

  const items = s.items, pick = chosen(t), c = items[view.at[t]], left = items.filter(i => !pick[i.id]?.c).length, used = using(t);
  const miss = t === 'sim' && s.unread > 0 ? `<div class="warn">We could not read ${many(s.unread, 'source')}, so ${s.unread === 1 ? 'it was' : 'they were'} not compared.</div>` : '';
  if (t === 'sim' && !s.checked_sources && !s.found) return H('We could not read your sources', 'So nothing was compared, and there is no result. Add a file, or a link that opens without signing in.') + `<div class="src">${sources()}</div>` + row(B('Skip this step', 'skip', 'no'));
  const papers = t === 'sim' ? items.filter(i => i.options).length : 0, more = t === 'sim' ? without(s.found) : '';
  const head = t === 'sim' && s.share === null ? H(papers ? `We found a source for ${many(papers, 'sentence')}` : 'We found no source to add') : t === 'sim' ? `<div class="score"><b>${pct(share()).replace('under ', '<')}</b><span>of your words match a source without a proper citation</span></div>`.replace('<1%', '&lt;1%') : `<h2>${t === 'hum' ? (items.length === 1 ? 'This sentence might sound like AI' : `These ${items.length} sentences might sound like AI`) : many(items.length, 'possible mistake')}</h2>`;
  if (!items.length) return (t === 'sim' && s.share === null ? head + miss + (s.found.without.length || s.found.unavailable ? '' : '<p>We read every sentence and saw none that clearly needs one more source. We can miss some, so check your main claims yourself.</p>') + more : t === 'sim' ? head + miss + more + `<p>We compared your text with ${many(s.checked_sources, 'source')} and found nothing to fix. Text from anywhere else would not show here.</p>` : H(t === 'hum' ? 'No stock phrases found' : 'No mistakes found', t === 'hum' ? 'We did not find a sentence to point at. This does not say who wrote the text.' : 'The checker found nothing. It can miss mistakes, so read your text once more.')) + row(B('Continue to ' + after, 'save', 'go', view.busy ? ' disabled' : ''));
  if (!left) return head + miss + `<p><strong>${used ? `You changed ${used} of ${items.length}.` : 'You kept everything as it was.'}</strong> Tap a marked place in the text to decide again.</p>` + more + (used ? `<label class="tick"><input type="checkbox" data-in="tick"${view.tick ? ' checked' : ''}><span>I read these changes in the text</span></label>` : '') + row(B(view.busy ? 'Saving' : (used ? 'Save and continue to ' : 'Continue to ') + after, 'save', 'go need', view.busy || used && !view.tick ? ' disabled' : ''));
  const nav = `<div class="pgr"><span>${view.at[t] + 1} of ${items.length}</span>${B('Previous', 'go:-1', 'lk')}${B('Next', 'go:1', 'lk')}</div>`, top = head + miss + nav;
  const long = Math.max(700, 2 * c.original.length);
  if (view.edit === '1') return nav + H('Write it your way') + `<label class="f">${t === 'gram' ? 'Your words' : 'Your text'}<textarea data-in="own" rows="${t === 'gram' ? 2 : 6}" maxlength="${long}">${esc(view.typed)}</textarea></label>` + (t === 'sim' ? '<p class="soft">Reworded text from a source still needs its citation.</p>' : '') + row(B('Use my version', 'own', 'go need', view.typed.trim() ? '' : ' disabled'), B('Back', 'edit:', 'no'));
  if (pick[c.id]?.c) return top + `<p>${pick[c.id].c === 'use' ? 'You chose to change this.' : 'You kept this as it was.'}</p>` + row(B('Decide again', 'at:' + view.at[t], 'no'));
  if (t === 'gram') {
    const to = result(t, c), alts = c.replacements.length > 1 ? `<div class="picks" role="group" aria-label="Other suggestions">${c.replacements.map((r, i) => `<button type="button" data-do="pick:${i}" aria-pressed="${r === to}">${esc(r) || 'remove it'}</button>`).join('')}</div>` : '';
    return top + `<p class="swap"><s>${esc(c.original)}</s> <b>${to === null ? '' : esc(to) || 'remove it'}</b></p><p>${esc(c.message)}</p>` + alts + row(...(to === null ? [B('Write it yourself', 'edit:1')] : [B('Correct it', 'use')]), B('Keep mine', 'keep', 'no')) + '<p class="soft foot">The checker can be wrong, mostly with names and technical terms.</p>';
  }
  if (t === 'sim') {
    const src = `<div class="pair"><div><b>${esc(c.source_name)}</b><p>“${esc(c.source_excerpt)}”</p></div></div>` + (c.also.length ? `<p class="soft">Also similar to ${esc(c.also.join(', '))}.</p>` : '');
    if (c.needs === 'source' || view.edit === 'src') {
      const d = { ...c.details, year: c.details?.year === 'n.d.' ? '' : c.details?.year }, F = (l, k, h, m) => `<label class="f">${l}<input data-in="det" maxlength="${m}" value="${esc(d[k] || '')}" placeholder="${h}"></label>`;
      return top + `<h3>${c.needs === 'source' ? 'We need the title of this source' : 'Source details'}</h3><p>${c.needs === 'source' ? `We could not read it in <b>${esc(c.source_name)}</b>. Add what you know, and we write the citation and the reference.` : `Correct what is wrong for <b>${esc(c.source_name)}</b>. We write the citation again.`}</p><div class="dg">${F('Author', 'author', 'Surname, initials', 2000)}${F('Year', 'year', '', 5)}${F('Title', 'title', '', 300)}${F('Page', 'page', 'If known', 20)}</div>` + row(B('Show the citation', 'details', 'go need', d.title ? '' : ' disabled'), c.needs === 'source' ? B('Leave it', 'keep', 'no') : B('Back', 'edit:', 'no')) + B('Write it in your own words instead', 'edit:1', 'lk') + src;
    }
    if (c.options) {
      const o = option(c), list = c.options.length > 1 ? `<div class="picks" role="group" aria-label="Papers we found">${c.options.map((x, i) => `<button type="button" data-do="pick:${i}" aria-pressed="${x === o}">${esc(x.to.slice(x.to.lastIndexOf('(')).replace(/[.!?]+$/, '').slice(1, -1))}</button>`).join('')}</div>` : '';
      return top + `<h3>This sentence needs a source. We found ${c.options.length > 1 ? 'two' : 'one'}.</h3>${list}<blockquote class="dot">${esc(o.to)}</blockquote><div class="pair"><div><b>${esc(o.source_name)}</b><p>“${esc(o.source_excerpt)}”</p></div></div><div class="warn"><b>Read it before you use it.</b> We read only its summary. <a href="${esc(o.url)}" target="_blank" rel="noopener noreferrer">Open the paper</a></div><p class="soft"><b>For your reference list</b><br>${esc(o.reference)}</p>` + row(B('Use this', 'use'), B('Reword', 'edit:1', 'no'), B('Leave it', 'keep', 'no'));
    }
    if (c.kind === 'check') return top + '<h3>Only part of this is in quotation marks</h3><p>The words below match your source. Check where your quotation starts and ends.</p>' + src + row(B('Edit it', 'edit:1'), B('Leave it', 'keep', 'no'));
    return top + `<h3>${c.reference ? 'We wrote the citation for you' : 'We added the quotation marks for you'}</h3><blockquote class="dot">${esc(c.to)}</blockquote>${c.long ? '<div class="warn">This is a long quotation. Most styles want it as an indented block, and your own words are usually better.</div>' : ''}${c.reference ? `<p class="soft"><b>For your reference list</b><br>${esc(c.reference)}</p>${gaps(c)}<button type="button" class="lk" data-do="ask">Change the source details</button>` : '<p class="soft">The citation is already there.</p>'}` + src + row(B('Use this', 'use'), B('Reword', 'edit:1', 'no'), B('Leave it', 'keep', 'no'));
  }
  return top + (c.to === null ? '<h3>No safe suggestion</h3><p>We could not write a version that surely keeps your meaning. You can change it yourself.</p>' + `<p class="soft">${esc(c.reason)} People write like this too.</p>` + row(B('Edit it', 'edit:1'), B('Keep mine', 'keep', 'no'))
    : `<h3>A more natural way</h3><blockquote class="dot">${esc(c.to)}</blockquote>${warning(c.changes)}<p class="soft">${esc(c.reason)} People write like this too. Check that it still says what you mean.</p>` + row(B('Use this', 'use'), B('Edit it', 'edit:1', 'no'), B('Keep mine', 'keep', 'no')));
}

function draw(move) {
  const root = q('.wk'); if (!root) return;
  const t = view.tab, s = step(t), slip = q('.slip'), working = s.state === 'working' || view.busy && s.state === 'new', live = s.state === 'review', marks = live ? s.items : [];
  const focus = slip.contains(document.activeElement) ? document.activeElement.dataset.do || '' : null, typing = slip.contains(document.activeElement) && /INPUT|TEXTAREA/.test(document.activeElement.tagName) && !move;
  root.classList.toggle('scan', working);
  const cls = { sim: 'sm', hum: 'hm', gram: 'gm' }[t];
  const mark = (b, text) => {
    let out = '', at = b.start; const inside = marks.filter(i => i.start >= b.start && i.end <= b.end);
    if (!inside.length) return withItalic(b, text);
    for (const i of inside) {
      const c = chosen(t)[i.id]?.c, n = marks.indexOf(i), now = n === view.at[t] && !c, value = c === 'use' ? result(t, i) : i.original;
      out += esc(doc.text.slice(at, i.start)) + `<span class="${cls}${c === 'use' ? ' ink' : c ? ' kept' : ''}${now ? ' now' : ''}" role="button" tabindex="0" data-do="at:${n}">${esc(value)}</span>`; at = i.end;
    }
    return out + esc(doc.text.slice(at, b.end));
  };
  const sheet = q('.sheet'), keep = sheet.scrollTop;
  q('.essay').innerHTML = paper(mark, 'h1', 'h2'); sheet.scrollTop = keep;
  if (!typing) slip.innerHTML = panel();
  if (focus !== null && !typing) (focus && [...slip.querySelectorAll('[data-do]')].find(e => e.dataset.do === focus && !e.disabled) || slip).focus({ preventScroll: true });
  const info = k => { const x = step(k); if (k === 'ai') return 'Off for now'; if (k === 'fin') return 'Word file'; if (x.state === 'review') { const n = x.items.filter(i => !chosen(k)[i.id]?.c).length; return n ? n + ' to look at' : using(k) ? 'Ready to save' : 'Nothing to save'; } return { done: x.skipped ? 'Skipped' : 'Done', working: 'Reading', failed: 'Stopped' }[x.state] || 'Not started'; };
  app.querySelectorAll('.th button').forEach((b, i) => { const k = KEYS[i]; b.querySelector('small').textContent = info(k); b.className = (step(k).state === 'done' ? 'done ' : '') + (step(k).state === 'working' ? 'busy' : ''); if (k === t) b.setAttribute('aria-current', 'step'); else b.removeAttribute('aria-current'); });
  q('.ver').textContent = KEYS.some(k => using(k)) ? 'Changes not saved yet' : `Version ${doc.versions}, saved`;
  if (move) { const m = q('.essay .now'); if (m) { const a = m.getBoundingClientRect(), b = sheet.getBoundingClientRect(); if (a.top < b.top + 20 || a.bottom > b.bottom - 30) sheet.scrollTop += a.top - b.top - b.height * .3; } else if (working) sheet.scrollTop = 0; slip.scrollTop = 0; }
  line(move);
  const busy = ['sim', 'hum', 'gram'].some(k => step(k).state === 'working') || doc.final && ['queued', 'running'].includes(doc.final.state) || waiting();
  if (busy) poll(); else clearTimeout(timer);
}

/* One thread: from the chosen tool, to the card, to the place in the essay. */
function line(fresh) {
  const R = q('.wk'); if (!R || !R.clientWidth) return;
  const v = q('.thread'), P = v.querySelector('path'), E = v.querySelector('circle'), o = R.getBoundingClientRect(), at = e => { const b = e.getBoundingClientRect(); return { x: b.left - o.left, y: b.top - o.top, w: b.width, h: b.height }; };
  const bead = q('.th [aria-current] i'), sh = at(q('.sheet')), sl = at(q('.slip')), m = q('.essay .now');
  if (!bead || sl.y > sh.y + 40) { P.setAttribute('d', ''); E.setAttribute('r', 0); return; }
  const b = at(bead), gx = (sh.x + sh.w + sl.x) / 2, bx = b.x + b.w / 2, ty = sh.y - 17, side = gx > bx ? 12 : -12, sy = sl.y + 40;
  let d = `M${bx} ${b.y + b.h}V${ty - 12}Q${bx} ${ty} ${bx + side} ${ty}H${gx - side}Q${gx} ${ty} ${gx} ${ty + 12}`, r = 0;
  if (m) { const box = m.getClientRects()[0], ed = at(q('.essay')), x = ed.x + ed.w + 12, y = (box.top + box.bottom) / 2 - o.top; if (y > sh.y + 10 && y < sh.y + sh.h - 6) { d += `V${Math.max(y, sy)}M${gx} ${y}H${x}`; E.setAttribute('cx', x); E.setAttribute('cy', y); r = 5; } else d += 'V' + sy; } else d += 'V' + sy;
  P.setAttribute('d', d + `M${gx} ${sy}H${sl.x}`); E.setAttribute('r', r);
  if (fresh && !calm.matches) { P.style.animation = 'none'; P.getBoundingClientRect(); P.style.animation = ''; }
}

/* ---------- profile ---------- */
const blank = () => ({ name: '', level: '', style: 'APA', spelling: 'en-GB', protected: [] });
function welcome() {
  const pill = (n, a, on) => `<div class="ch">${a.map(t => `<label><input type="radio" name="${n}" class="sr" value="${esc(t)}"${t === on ? ' checked' : ''}><span>${esc(t)}</span></label>`).join('')}</div>`;
  show(`<main class="ap lp"><div class="room"></div><div class="cone" aria-hidden="true"></div><div class="table"></div><div class="lamp" aria-hidden="true"><img src="/static/lamp.svg" alt=""></div><header class="bar"><span class="nm">Submitoo</span></header><div class="mid"><h1 class="big">Set up your profile</h1><form class="pa wf"><label class="f">Your name<input id="pn" autocomplete="name" maxlength="40"></label><fieldset><legend>Where are you in your studies?</legend>${pill('level', LEVELS)}</fieldset><div class="g2"><fieldset><legend>Citation style</legend>${pill('style', STYLES, 'APA')}</fieldset><label class="f">English spelling<select id="ps">${options(Object.entries(SPELLING), 'en-GB')}</select></label></div><p class="say" role="alert"></p><div class="row"><button class="go">Continue</button><button type="button" class="lkb" id="skip">Skip for now</button></div></form></div></main>`, 'Set up your profile');
  const done = async data => { try { me.profile = await api('/api/profile', data, 'PUT'); go(); } catch (e) { say(e.message); } };
  q('form').addEventListener('submit', e => { e.preventDefault(); done({ ...blank(), name: q('#pn').value, level: q('[name=level]:checked')?.value || '', style: q('[name=style]:checked').value, spelling: q('#ps').value }); });
  q('#skip').addEventListener('click', () => done(blank()));
}
async function profile() {
  const mine = ++visit, list = await api('/api/documents'); if (mine !== visit) return;
  const p = me.profile || blank(), mail = s => 'mailto:submitoo.ai@gmail.com?subject=' + encodeURIComponent(s);
  show(`<main class="ap pf"><div class="room"></div><header class="bar"><a href="#/" class="dk">My documents</a><button type="button" class="me so lkb" id="out">Sign out</button></header><div class="pw"><div class="hd"><i aria-hidden="true">${initial()}</i><h1 class="big">${shown()}</h1><p>${p.level ? esc(p.level) + ', account ' : 'Account '}${esc(me.name)}</p></div>
<div class="pa bk"><section><h2>Your details</h2><form id="pf"><label class="f">Your name<input id="pn" maxlength="40" value="${esc(p.name)}" autocomplete="name"></label><div class="g2"><label class="f">Studies<select id="pl">${options([['', 'Not set'], ...LEVELS.map(x => [x, x])], p.level)}</select></label><label class="f">Citation style<select id="pc">${options(STYLES.map(x => [x, x]), p.style)}</select></label></div><label class="f">English spelling<select id="ps">${options(Object.entries(SPELLING), p.spelling)}</select></label><label class="f">Words that must never change<input id="pw" value="${esc(p.protected.join(', '))}" placeholder="Separate them with commas"></label><p class="soft">Names, technical terms or anything else the Humanizer must keep.</p><p class="say" role="alert"></p><div class="row"><button class="go">Save</button><span class="saved" role="status"></span></div></form></section>
<section><h2>What we keep</h2>${list.length ? `<ul class="fl">${list.map(d => `<li><span><b>${esc(d.title)}</b><small>We delete it on ${day(d.delete_on)}</small></span><button type="button" class="no" data-do="del:${d.id}">Delete now</button></li>`).join('')}</ul>` : '<p>You have no documents here.</p>'}<p>Documents are deleted seven days after you add them. We never use them to train our models.</p><p class="lk"><a href="/static/privacy.html">Read the privacy notice</a><a href="${mail('A copy of my data')}">Ask for a copy of my data</a><a href="${mail('Close my account')}">Close my account</a></p><p class="soft">To change your password, write to submitoo.ai@gmail.com.</p></section></div></div></main>`, 'Your profile');
  view = { name: 'profile' };
  q('#pf').addEventListener('submit', async e => { e.preventDefault(); say(''); try { me.profile = await api('/api/profile', { name: q('#pn').value, level: q('#pl').value, style: q('#pc').value, spelling: q('#ps').value, protected: q('#pw').value.split(',').map(x => x.trim()).filter(Boolean).slice(0, 30) }, 'PUT'); await profile(); q('.saved').textContent = 'Saved'; } catch (x) { say(x.message); } });
  q('#out').addEventListener('click', async () => { try { await api('/api/logout', {}); } catch { /* signed out anyway */ } try { sessionStorage.clear(); } catch { /* storage is off */ } location.replace('/'); });
}
async function profileAct(k, v, b) {
  if (k !== 'del') return;
  if (b.dataset.sure) { await api('/api/documents/' + v, undefined, 'DELETE'); await profile(); } else { b.dataset.sure = 1; b.textContent = 'Tap again to delete'; }
}

/* ---------- getting around ---------- */
async function go() {
  clearTimeout(timer); view?.watch?.disconnect(); view = null; app.onchange = app.onsubmit = null;
  if (!me.profile) return welcome();
  const [, page, id] = location.hash.split('/');
  try {
    if (page === 'profile') return await profile();
    if (page !== 'doc' || !/^[0-9a-f]{32}$/.test(id || '')) return await home();
    const mine = ++visit; await fetchDoc(id); if (mine !== visit) return;
    wireSources();
    if (doc.reviewed) work(); else { view = { name: 'read', link: false }; drawRead(); }
  } catch (e) { show(`<main class="ap st"><div class="room"></div>${bar()}<div class="sw"><h1 class="big">This page did not open</h1><p>${esc(e.message)}</p><div class="row"><a class="go" href="#/">My documents</a></div></div></main>`); }
}
app.addEventListener('click', e => {
  const b = e.target.closest('[data-do]'); if (!b || b.disabled || !view) return;
  const i = b.dataset.do.indexOf(':'), k = i < 0 ? b.dataset.do : b.dataset.do.slice(0, i), v = i < 0 ? '' : b.dataset.do.slice(i + 1);
  guard(() => ({ read: readAct, work: workAct, profile: profileAct }[view.name])(k, v, b));
});
app.addEventListener('keydown', e => { if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('span[data-do]')) { e.preventDefault(); e.target.click(); } });
app.addEventListener('input', e => {
  const k = e.target.dataset.in, need = q('.slip .need'); if (!k || !view) return;
  if (k === 'find') { find = e.target.checked; redraw(); q('[data-in=find]')?.focus(); }
  if (k === 'tick') { view.tick = e.target.checked; need.disabled = !view.tick; }
  if (k === 'own') { view.typed = e.target.value; need.disabled = !view.typed.trim(); }
  if (k === 'det') { const f = [...app.querySelectorAll('[data-in=det]')].map(x => x.value.trim()); need.disabled = !(/^((1[5-9]|20)\d\d[a-z]?|n\.d\.)?$/.test(f[1]) && f[2]); }
});
addEventListener('hashchange', go);
addEventListener('pageshow', e => { if (e.persisted) location.reload(); });
(async () => {
  try {
    me = await api('/api/me');
    if (!me.authenticated) { location.replace('/'); return; }
    await go();
  } catch (e) { app.innerHTML = `<p class="load" role="alert">${esc(e.message)}</p>`; }
})();
