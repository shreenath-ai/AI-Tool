'use strict';
/* Sign in, join with an invitation, or create the first (owner) account. Needs library-scene.js. */
const $ = id => document.getElementById(id);

/* The lamp in the library. It only decorates: the form works without it. */
class SignInRoom extends LibraryScene {
  constructor() {
    super();
    const cv = this.cv = $('scene'), room = this.room = $('room'), c = cv.getContext('2d');
    this.mq = matchMedia('(prefers-reduced-motion: reduce)'); this.paused = this.off = this.open = this.join = false; this.p = 0;
    let t = 0, last = 0, px = 0, W, HH; this.mx = 0; this.on = 0; this.dw = .12;
    const quiet = () => this.paused || this.mq.matches;
    /* the lamp flickers on once; after that the cord decides */
    const flick = (u) => u < .9 ? 0 : u < 1 ? .75 : u < 1.3 ? .08 : u < 1.42 ? .9 : u < 1.6 ? .3 : 1;
    const step = () => { const s = this, to = s.off ? 0 : quiet() ? 1 : flick(t), d = s.open ? 1 : .12 + .5 * s.p; if (quiet()) { this.on = to; this.dw = d; } else { this.on += (to - this.on) * (t < 1.7 ? .6 : .16); this.dw += (d - this.dw) * .045; } if (Math.abs(this.on - to) < .004) this.on = to; if (Math.abs(this.dw - d) < .004) this.dw = d; const o = this.on.toFixed(2); if (o !== this.lastOn) { this.lastOn = o; room.style.setProperty('--on', o); } };
    /* the room is painted once and kept; each frame only adds the dust in the light */
    const still = document.createElement('canvas'), sc = still.getContext('2d'), soft = document.createElement('canvas'), bc = soft.getContext('2d'), hang = room.querySelector('.hang'); let key = '', ly = 0, lw = 0;
    const paint = () => { if (!W) return; step(); const on = this.on, big = W > 999; px += (this.mx - px) * .05;
      const k = [W, HH, this.join, on.toFixed(2), this.dw.toFixed(2)].join(); if (k !== key) { key = k; lw = hang.offsetWidth; ly = hang.offsetTop + hang.offsetHeight * 300 / 330; sc.setTransform(this.d, 0, 0, this.d, 0, 0); sc.clearRect(0, 0, W, HH); /* drawn very small and then enlarged, the shelves go softly out of focus */ const z = 1 / 7; soft.width = Math.ceil(W * z); soft.height = Math.ceil(HH * z); bc.imageSmoothingQuality = 'high'; bc.setTransform(z, 0, 0, z, 0, 0); this.library(bc, W, HH, 3, 4, 0, 1, this.dw); sc.imageSmoothingQuality = 'high'; sc.drawImage(soft, 0, 0, soft.width / z, soft.height / z); const g = sc.createRadialGradient(W / 2, HH * .5, Math.min(W, HH) * .3, W / 2, HH * .5, Math.max(W, HH) * .62); g.addColorStop(0, 'rgba(13,5,38,.1)'); g.addColorStop(1, 'rgba(13,5,38,.78)'); sc.fillStyle = g; sc.fillRect(0, 0, W, HH); this.scene(sc, W, HH, 0, on, ly, 1, big, lw, 1); }
      c.setTransform(1, 0, 0, 1, 0, 0); c.drawImage(still, 0, 0); c.setTransform(this.d, 0, 0, this.d, 0, 0); this.scene(c, W, HH, t, on, ly, 1, big, lw, 2); };
    this.paint = paint;
    const fit = () => { const b = cv.parentElement; if (!b.clientWidth) return; W = this.W = b.clientWidth; HH = this.H = b.clientHeight; this.d = Math.min(window.devicePixelRatio || 1, 1.5); cv.width = still.width = W * this.d; cv.height = still.height = HH * this.d; key = ''; let s = 7; const rnd = () => (s = (s * 16807) % 2147483647) / 2147483647; this.dust = Array.from({ length: 70 }, () => [rnd(), rnd(), rnd(), rnd()]); this.makeWall(W, HH, this.d); this.wo = 250 * this.q - W / 2; paint(); };

    new ResizeObserver(fit).observe(cv.parentElement);
    const loop = now => { if (!quiet() && now - last > 30) { t += Math.min(t < 2 ? 250 : 60, now - last) / 1000; last = now; paint(); } requestAnimationFrame(loop); };
    requestAnimationFrame(loop);
    $('auth').addEventListener('pointermove', e => { if (e.pointerType !== 'mouse' || quiet()) return; const b = $('auth').getBoundingClientRect(); this.mx = (e.clientX - b.left) / b.width - .5; room.style.setProperty('--x', (this.mx * 2).toFixed(3)); });
    $('motion').onclick = () => { this.paused = !this.paused; $('motion-word').textContent = this.paused ? 'Play' : 'Pause'; $('auth').style.setProperty('--run', this.paused ? 'paused' : 'running'); };
    $('cord').onclick = () => { this.off = !this.off; $('cord-word').textContent = this.off ? 'Turn the lamp on' : 'Turn the lamp off'; this.refresh(); };
    this.refresh = () => { try { if (quiet()) paint(); } catch { /* decoration must never stop the form */ } };
  }
}
let room = null;
try { room = new SignInRoom(); } catch { /* no canvas: the form still works */ }

let mode = 'login';
const NAME = /^[A-Za-z0-9_.-]*$/;
const WORDS = {
  login: { title: 'Welcome back', form: 'Sign in', button: 'Sign in', busy: 'Opening your work' },
  register: { title: 'Hello there', form: 'Create your account', button: 'Create my account', busy: 'Making your account' },
  setup: { title: 'Hello there', form: 'Create the owner account on this computer', button: 'Create owner account', busy: 'Making your account' },
};
function showError(message) { $('auth-error').textContent = message; }
function progress() {
  const name = $('account-name').value, password = $('password').value, fresh = mode !== 'login';
  const done = [NAME.test(name) && name.length > 1, fresh ? password.length > 11 : password.length > 0];
  if (mode === 'register') done.push($('invite-code').value.trim().length > 0);
  $('password-help').textContent = password.length > 11 ? 'Long enough' : password.length ? 12 - password.length + ' more to go' : 'At least 12 characters';
  if (room) { room.p = done.filter(Boolean).length / done.length; room.refresh(); }
}
function setMode(next) {
  mode = next; const w = WORDS[mode], fresh = mode !== 'login';
  $('auth-title').textContent = w.title; $('form-title').textContent = w.form; $('login-button').textContent = w.button;
  $('form-title').classList.toggle('sr', mode !== 'setup');
  $('auth').classList.toggle('joining', fresh); $('auth').classList.toggle('back', !fresh);
  $('invite-row').hidden = mode !== 'register'; $('password-help').hidden = !fresh; $('forgot').hidden = fresh;
  $('privacy-lead').hidden = mode !== 'register'; $('swap-row').hidden = mode === 'setup';
  $('swap-lead').textContent = fresh ? 'Already have an account? ' : 'Have an invitation? '; $('register-toggle').textContent = fresh ? 'Sign in' : 'Create your account';
  $('password').autocomplete = fresh ? 'new-password' : 'current-password'; peek(false); showError('');
  if (room) room.join = fresh;
  progress();
}
function peek(show) { $('password').type = show ? 'text' : 'password'; $('peek').textContent = show ? 'Hide' : 'Show'; $('peek').setAttribute('aria-label', show ? 'Hide password' : 'Show password'); }
/* The first thing still missing, in plain words. The server checks everything again. */
function missing() {
  const name = $('account-name').value, password = $('password').value;
  if (name.length < 2) return ['account-name', 'Type your account name.'];
  if (!NAME.test(name)) return ['account-name', 'Use only letters, numbers, dots, dashes or underscores in your name.'];
  if (mode === 'register' && !$('invite-code').value.trim()) return ['invite-code', 'Add the invitation code we sent you.'];
  if (!password) return ['password', mode === 'login' ? 'Type your password.' : 'Your password needs at least 12 characters.'];
  if (password.length < 12) return ['password', mode === 'login' ? 'Your password has at least 12 characters. Check it and try again.' : 'Your password needs at least 12 characters.'];
  return null;
}
async function send() {
  const response = await fetch('/api/' + mode, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: $('account-name').value, password: $('password').value, invite: mode === 'register' ? $('invite-code').value.trim() : '' }) });
  const body = await response.json().catch(() => ({}));
  if (response.ok) return;
  const detail = Array.isArray(body.detail) ? body.detail.map(x => x.msg).join('; ') : body.detail;
  throw new Error(detail || 'Something went wrong. Please try again.');
}
let busy = false;
$('login-form').onsubmit = async event => {
  event.preventDefault(); if (busy) return; showError('');
  const problem = missing(); if (problem) { showError(problem[1]); $(problem[0]).focus(); return; }
  busy = true; $('login-button').disabled = true;
  try {
    await send();
  } catch (error) {
    $('password').value = ''; progress(); showError(error instanceof TypeError ? 'We could not reach Submitoo. Check your connection and try again.' : error.message);
    busy = false; $('login-button').disabled = false; $('password').focus(); return;
  }
  /* only now, with the sign-in accepted, the page opens into the app */
  $('password').value = ''; $('login-button').textContent = WORDS[mode].busy; $('auth').classList.add('open');
  if (room) room.open = true;
  const still = !room || room.paused || room.mq.matches;
  setTimeout(() => location.replace('/'), still ? 0 : 1500);
};
$('login-form').addEventListener('input', () => {
  const bad = !NAME.test($('account-name').value); showError(bad ? 'Use letters, numbers, dots, dashes or underscores in your name. No spaces.' : ''); progress();
});
$('register-toggle').onclick = () => { setMode(mode === 'login' ? 'register' : 'login'); $('account-name').focus(); };
$('peek').onclick = () => peek($('password').type === 'password');

async function start() {
  setMode(location.hash === '#join' ? 'register' : 'login');
  let me = {}; try { me = await (await fetch('/api/me')).json(); } catch { /* the form reports connection problems */ }
  if (me.authenticated) { location.replace('/'); return; }
  if (me.setup_required) setMode('setup');
  let expired = false; try { expired = sessionStorage.getItem('wl-expired') === '1'; sessionStorage.removeItem('wl-expired'); } catch { /* storage is off */ }
  if (expired) showError('Your session expired, so the page was cleared. Sign in again to continue.');
}
start();
/* a page kept by the browser's Back button may be out of date */
addEventListener('pageshow', event => { if (event.persisted) location.reload(); });
