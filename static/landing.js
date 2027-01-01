'use strict';
/* The landing page: one pinned scene, moved by the scroll position. Needs landing-hands.js and library-scene.js. */
const $ = id => document.getElementById(id);
async function unpack(z) { const b = Uint8Array.from(atob(z), (c) => c.charCodeAt(0)); return new Uint8Array(await new Response(new Blob([b]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).arrayBuffer()); }
function drawAI(g, A, s, x, y, u) {
  const F = HANDS.nx * HANDS.ny, f = Math.max(0, Math.min(.9999, s)) * (HANDS.n - 1), i = Math.floor(f), m = f - i, a = i * F, b = Math.min(HANDS.n - 1, i + 1) * F, k = HANDS.c * u, X = x + (HANDS.x1 - HANDS.nx * HANDS.c) * u, Y = y - HANDS.y1 * u;
  const L = [[], [], [], [], [], []];
  for (let r = 0; r < HANDS.ny; r++) for (let q = 0; q < HANDS.nx; q++) { const j = r * HANDS.nx + q, v = (A[a + j] * (1 - m) + A[b + j] * m) / 255; if (v > .035) L[Math.min(5, Math.floor(v * 6))].push(X + (q + .5) * k, Y + (r + .5) * k, v); }
  const C = ['#4B3A94', '#6A55C4', '#8B78E6', '#AC9DF8', '#CFC6FF', '#F3F0FF'];
  L.forEach((p, n) => { g.fillStyle = C[n]; g.beginPath(); for (let z = 0; z < p.length; z += 3) { const R = k * (.14 + .36 * Math.sqrt(p[z + 2])); g.moveTo(p[z] + R, p[z + 1]); g.arc(p[z], p[z + 1], R, 0, 6.3); } g.fill(); });
}
function drawMe(g, A, s, x, y, u) {
  const F = HANDS.nx * HANDS.ny, D = F * HANDS.n, f = Math.max(0, Math.min(.9999, s)) * (HANDS.n - 1), i = Math.floor(f), m = f - i, a = i * F, b = Math.min(HANDS.n - 1, i + 1) * F, k = HANDS.c * u, X = x - (HANDS.x1 - HANDS.nx * HANDS.c) * u, Y = y - HANDS.y1 * u;
  const C = ['#8A3A1C', '#C4582A', '#F07F45', '#FFAE7C', '#FFDCC0'], P = C.map(() => []);
  for (let h = 0; h < HANDS.nx * 2 - 1; h++) { const q = h >> 1, o = h & 1; let pr = null;
    for (let r = 0; r < HANDS.ny; r++) { const j = r * HANDS.nx + q, at = (z) => o ? (A[z] && A[z + 1] ? (A[z] + A[z + 1]) / 2 : 0) : A[z], v = (at(a + j) * (1 - m) + at(b + j) * m) / 255; if (v < .03) { pr = null; continue; }
      const da = at(D + a + j), db = at(D + b + j), d = (da && db ? da * (1 - m) + db * m : da || db) / 15 - 8, w = k * (.05 + .165 * v), px = X - (h / 2 + .5) * k + d * u * .16, py = Y + (r + .5) * k;
      if (pr && Math.abs(pr[3] - d) < 1.6) { const e = P[Math.min(4, Math.floor((v + pr[4]) / 2 * 5))]; e.push(pr[0] - pr[2], pr[1], pr[0] + pr[2], px + w, py + .4, px - w); }
      pr = [px, py, w, d, v]; } }
  P.forEach((p, n) => { g.fillStyle = C[n]; g.beginPath(); for (let z = 0; z < p.length; z += 6) { g.moveTo(p[z], p[z + 1]); g.lineTo(p[z + 2], p[z + 1]); g.lineTo(p[z + 3], p[z + 4]); g.lineTo(p[z + 5], p[z + 4]); } g.fill(); });
}
/* keeps each hand as a picture and redraws it only when the fingers move */
function makeHand(draw, data, u, d) {
  const w = (HANDS.nx * HANDS.c + 4) * u, h = (HANDS.ny * HANDS.c + 2) * u, cv = document.createElement('canvas'); cv.width = w * d; cv.height = h * d; const g = cv.getContext('2d'); let last = -1;
  const me = draw === drawMe, ox = me ? (HANDS.x1 + 1) * u : w - (HANDS.x1 + 1) * u, oy = (HANDS.y1 + 1) * u;
  return (c, s, x, y) => { s = Math.round(Math.max(0, Math.min(1, s)) * 120) / 120; if (s !== last) { last = s; g.setTransform(d, 0, 0, d, 0, 0); g.clearRect(0, 0, w, h); draw(g, data, s, ox, oy, u); } c.drawImage(cv, x - ox, y - oy, w, h); };
}

class Landing extends LibraryScene {
  constructor() {
    super();
    this.paused = false; this.fixed = new Set(); this.STILL = 40;
    this.t = this.last = this.mx = this.my = this.px = this.py = 0;
    this.sc = $('story'); this.cv = $('scene'); this.mq = matchMedia('(prefers-reduced-motion: reduce)');
    const ctx = this.cv.getContext('2d'), stage = this.cv.parentElement;
    this.repaint = () => this.paint(ctx, this.mq.matches ? this.STILL : this.t);
    const fit = () => {
      const W = stage.clientWidth, HH = stage.clientHeight, d = Math.min(devicePixelRatio || 1, 2);
      if (!W || !HH) return;
      this.W = W; this.H = HH; this.d = d; this.cv.width = W * d; this.cv.height = HH * d;
      this.build(W, HH, d); this.repaint();
    };
    new ResizeObserver(fit).observe(stage);
    document.fonts.ready.then(fit);
    stage.addEventListener('pointermove', e => { const b = this.cv.getBoundingClientRect(); this.mx = (e.clientX - b.left) / b.width - .5; this.my = (e.clientY - b.top) / b.height - .5; });
    /* a paused page, or one with reduced motion, still follows the scroll */
    this.sc.addEventListener('scroll', () => { if (this.W && (this.paused || this.mq.matches)) { this.sp = null; this.repaint(); } }, { passive: true });
    $('motion').onclick = () => { this.paused = !this.paused; $('motion').textContent = this.paused ? 'Play animation' : 'Pause animation'; };
    document.querySelectorAll('[data-go]').forEach(b => { b.onclick = () => this.sc.scrollTo({ top: b.dataset.go * (this.sc.scrollHeight - this.sc.clientHeight), behavior: this.mq.matches ? 'auto' : 'smooth' }); });
    document.querySelectorAll('[data-fix]').forEach(b => { b.onclick = () => this.fix(b); });
    document.querySelectorAll('[data-pick]').forEach(b => { b.onclick = () => this.pick(Number(b.dataset.pick)); });
    const loop = now => {
      const dt = Math.min(50, now - (this.last || now)) / 1000; this.last = now;
      if (!this.paused && !this.mq.matches && this.W) { this.t += dt; this.px += (this.mx - this.px) * .06; this.py += (this.my - this.py) * .06; this.repaint(); }
      requestAnimationFrame(loop);
    };
    requestAnimationFrame(loop);
  }
  note(group, name) { document.querySelectorAll('[data-note^="' + group + '"]').forEach(n => { n.hidden = n.dataset.note !== name; }); }
  /* the visitor corrects one of the three mistakes */
  fix(button) {
    const word = document.createElement('span'); word.className = 'w ok'; word.textContent = button.dataset.good; word.tabIndex = -1;
    button.replaceWith(word); word.focus({ preventScroll: true }); this.fixed.add(button.dataset.fix);
    this.note('w', this.fixed.size === 3 ? 'w4' : 'w' + button.dataset.fix); this.find(); this.repaint();
  }
  /* the visitor takes the suggestion (1) or keeps the sentence (2) */
  pick(choice) {
    const words = choice === 1 ? ['A', 'solve', 'this.'] : ['One', 'change', 'that.'];
    words.forEach((w, i) => { document.querySelector('[data-choice=h' + (i + 1) + ']').textContent = w; });
    this.note('p', 'p' + choice); document.querySelector('[data-note=p' + choice + '] button').focus({ preventScroll: true }); this.repaint();
  }
  paint(ctx, t) { if (!this.W) return; ctx.setTransform(this.d, 0, 0, this.d, 0, 0); ctx.clearRect(0, 0, this.W, this.H); this.draw(ctx, this.W, this.H, t); }
  load() {
    if (this.loaded) return; this.loaded = true;
    Promise.all([unpack(HANDS.ai.z), unpack(HANDS.me.z)]).then(([a, b]) => { this.A = a; this.M = b; this.build(this.W, this.H, this.d); this.repaint(); })
      .catch(() => {});  // very old browsers show the page without the hands
  }
  build(W, HH, d) {
    const box = this.cv.parentElement, B = this.cv.getBoundingClientRect(), zz = B.width / W || 1, q = (s) => box.querySelector(s), at = (s) => { const r = q(s).getBoundingClientRect(); return { x: (r.left - B.left) / zz, y: (r.top - B.top) / zz, w: r.width / zz, h: r.height / zz }; };
    const E = this.E = { hero: q('.hero'), card: q('.card'), sheet: q('.sheet'), bg: q('.bg'), es: q('.essay'), t1: q('.t1'), tt: [1, 2, 3, 4].map((i) => q('.tt' + i)), nn: [1, 2, 3, 4].map((i) => q('.n' + i)), nav: q('.nav'), nb: [...box.querySelectorAll('.nav button')], fb: q('.fb'), ff: q('.ff'), end: q('.fin'), hang: q('.hang'), top: q('.top'), ink: q('.ink rect') };
    E.hero.style.transform = E.card.style.transform = 'none'; E.sheet.style.transform = 'none';
    const r = this.r = at('.card'), nar = this.nar = W < 900, es = this.es = at('.essay'); this.fd = at('.fb');
    this.u = nar ? Math.max(6.2, W / 50) : Math.min(21, W / 66);
    this.y = nar ? r.y - 5.6 * this.u - 8 : r.y + r.h * .5; this.cy = nar ? this.y - 1.6 * this.u : r.y + 6; const h1 = at('.hero h1'); this.k = Math.min(nar ? .5 : .56, (this.cy - h1.y - h1.h - 4) / 430); this.load();
    this.bk = nar ? { x: W / 2, y: HH - 52, w: Math.min(300, W * .7) } : { x: es.x + es.w / 2, y: HH - 88, w: 400 }; if (this.A) { this.ai = makeHand(drawAI, this.A, this.u, d); this.me = makeHand(drawMe, this.M, this.u, d); }
    const g = document.createElement('canvas').getContext('2d');
    const up = new Path2D('M0,0 C10,-60 50,-150 118,-168 C156,-172 156,-112 128,-70 C102,-34 50,-8 0,0Z'), lo = new Path2D('M0,0 C50,-12 112,-10 120,32 C125,72 92,104 66,92 C34,76 12,34 0,0Z');
    this.wing = [];
    for (let y = -176; y < 110; y += 6.2) for (let x = 2 + (Math.round(y / 6.2) % 2) * 3.1; x < 160; x += 6.2) {
      const a = g.isPointInPath(up, x, y), b = g.isPointInPath(lo, x, y); if (!a && !b) continue;
      g.lineWidth = 26; const rim = a ? g.isPointInStroke(up, x, y) && x > 40 : g.isPointInStroke(lo, x, y) && x > 40;
      const spot = rim && (Math.hypot(x - 128, y + 128) < 8 || Math.hypot(x - 112, y + 154) < 7 || Math.hypot(x - 128, y + 96) < 7 || Math.hypot(x - 106, y - 44) < 8 || Math.hypot(x - 84, y - 84) < 7);
      const vein = Math.abs(Math.sin(Math.atan2(y, x) * 9)) < .17;
      this.wing.push([x, y, spot ? '#FFFFFF' : rim ? '#2A1458' : vein ? '#B8370A' : b ? '#F06A1D' : '#E24E0C', rim ? 2.7 : 2.5]);
    }

    let s = 7; const rnd = () => (s = (s * 16807) % 2147483647) / 2147483647;
    this.dust = Array.from({ length: nar ? 46 : 90 }, () => [rnd(), rnd(), rnd(), rnd()]);
    for (const p of this.wing) p.push(rnd() * 6.283, 40 + rnd() * 230, rnd());
    this.cv2 = q('.cv2'); this.cv2.width = W * d; this.cv2.height = HH * d; this.o = this.cv2.getContext('2d'); this.zz = zz; this.makeWall(W, HH, d); this.makeWing();
    this.step = W * .92; this.wo = 250 * this.q - W / 2 - this.step * 3; const n2 = this.n2 = at('.n2'), n3 = this.n3 = at('.n3'), n4 = at('.n4'), fd0 = this.fd;
    this.lw = E.hang.offsetWidth; this.ly = E.hang.offsetTop + E.hang.offsetHeight * 300 / 330; this.soft = null; { const a = at('.act'), m = new DOMMatrix(getComputedStyle(E.end).transform).m42; this.ey = a.y - m + a.h + (nar ? 26 : 30); } this.ez = Math.min(1, nar ? .84 : .9, (HH - this.ey - (nar ? 40 : 56)) / es.h); this.ey = Math.max(this.ey, HH - (nar ? 66 : 56) - es.h * this.ez); const t0 = at('.tt2'); this.tx0 = { x: t0.x - 12, y: t0.y - 14, w: Math.min(t0.w, nar ? W : 460) + 24, h: nar ? t0.h + 22 : 250 };
    /* the desk things only appear where there is room for them */
    const ly = HH - (nar ? 74 : 84), lh = nar ? Math.min(190, ly - n4.y - n4.h - 16) : Math.min(205, ly - HH / 2 - 76); this.lp = { x: nar ? W * .42 : W * .25, y: ly, h: lh, ok: lh > 90 };
    const hw = HANDS.nx * HANDS.c * this.u, gy = nar ? n3.y + n3.h + 74 : n3.y + n3.h / 2, gap = nar ? 9 : n3.w / 2 + 12; this.hd = { y: gy, gap, k: (W / 2 - gap) / hw * 1.04, ok: !nar || HH - 70 - gy > 30 };
    const cw = Math.min(190, fd0.w * .46); this.cp = { x: W / 2 + es.w * this.ez / 2 - 26, y: this.ey - 4, w: 108 };
    const lk = this.lp.h / 210; this.P = [[W / 2 - 4 * this.k, this.cy - 288 * this.k], nar ? [W * .52, 40] : [es.x - 120, es.y - 54], nar ? [W - 44, es.y - 2] : [es.x + es.w - 40, es.y - 16], nar ? [W - 50, n2.y + n2.h + 30] : [n2.x + n2.w - 36, n2.y - 40], nar ? [W - 44, es.y - 2] : [n3.x + n3.w - 14, n3.y - 34], this.lp.ok ? [this.lp.x + 34 * lk, this.lp.y - 214 * lk] : [W - 44, es.y - 2], [W / 2 - this.lw * .36, this.ly - this.lw * .17]];
    /* every word starts somewhere loose around the page and ends in its own place in the essay */
    this.find(); const n = this.w.length, cols = nar ? 4 : 5, rows = Math.ceil(n / cols), ax = nar ? 6 : W * .4, aw = W - ax - (nar ? 6 : 24), ay = nar ? es.y - 4 : 84, ah = HH - ay - (nar ? (HH < 740 ? 34 : 120) : 190), slot = Array.from({ length: n }, (_, i) => i);
    for (let i = n - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [slot[i], slot[j]] = [slot[j], slot[i]]; }
    this.g = this.w.map((m, i) => { const w = m.offsetWidth, x = es.x + m.offsetLeft + w / 2, y = es.y + m.offsetTop + m.offsetHeight / 2, g = slot[i], X = Math.max(w / 2 + 8, Math.min(W - w / 2 - 8, ax + aw * (g % cols + .5 + (rnd() - .5) * .25) / cols)), Y = ay + ah * (Math.floor(g / cols) + .5 + (rnd() - .5) * .35) / rows;
      return { dx: X - x, dy: Y - y, X, Y, x, y, hw: w / 2 + 8, ox: this.bk.x - x, oy: this.bk.y - 40 - y, a: (rnd() - .5) * (w > 90 ? 14 : 34), p: rnd() * 6.28, d: i / n * .85 + rnd() * .15 }; });
    /* nudge the loose words apart until none overlap */
    for (let z = 0; z < 40; z++) for (let i = 0; i < n; i++) for (let j = 0; j < i; j++) { const a = this.g[i], b = this.g[j], px = a.hw + b.hw - Math.abs(a.X - b.X), py = 40 - Math.abs(a.Y - b.Y); if (px > 0 && py > 0) { const m = px < py ? [(a.X < b.X ? -1 : 1) * px / 2, 0] : [0, (a.Y < b.Y ? -1 : 1) * py / 2]; a.X += m[0]; b.X -= m[0]; a.Y += m[1]; b.Y -= m[1]; for (const v of [a, b]) { v.X = Math.max(v.hw + 2, Math.min(W - v.hw - 2, v.X)); v.Y = Math.max(ay + 14, Math.min(HH - (nar ? (HH < 740 ? 24 : 110) : 180), v.Y)); } } }
    for (const v of this.g) { v.dx = v.X - v.x; v.dy = v.Y - v.y; }
  }
  /* a small book that flaps like a bird */
  birdBook(c, x, y, s, f, a) {
    c.save(); c.translate(x, y); c.rotate(a); c.scale(s, s);
    for (const m of [-1, 1]) { c.fillStyle = m < 0 ? '#5A42C0' : '#7C66F0'; c.beginPath(); c.moveTo(0, 5); c.lineTo(m * 38, -24 * f + 7); c.lineTo(m * 44, -24 * f + 29); c.lineTo(0, 30); c.fill(); c.fillStyle = m < 0 ? '#D8CDFA' : '#FFFFFF'; c.beginPath(); c.moveTo(0, 2); c.quadraticCurveTo(m * 18, -20 * f - 5, m * 36, -24 * f + 2); c.lineTo(m * 41, -24 * f + 22); c.quadraticCurveTo(m * 20, -14 * f + 16, 0, 25); c.fill(); }
    c.restore();
  }
  /* a desk lamp; on = how bright it is */
  lamp(c, x, y, h, on, rise) {
    const k = h / 210; c.save(); c.translate(x, y + (1 - rise) * h * 1.3); c.scale(k, k); c.lineCap = 'round'; c.lineJoin = 'round';
    c.save(); c.translate(42, -176); c.rotate(-.5);
    if (on > .01) { const g = c.createLinearGradient(40, 0, 560, 0); g.addColorStop(0, 'rgba(255,214,150,' + .62 * on + ')'); g.addColorStop(1, 'rgba(255,190,120,0)'); c.fillStyle = g; c.beginPath(); c.moveTo(40, -34); c.lineTo(560, -210); c.lineTo(560, 210); c.lineTo(40, 34); c.fill(); }
    c.fillStyle = on > .3 ? '#FFE9C4' : '#55428F'; c.beginPath(); c.arc(40, 0, 15, 0, 7); c.fill();
    const s = c.createLinearGradient(0, -36, 0, 36); s.addColorStop(0, '#A68DFF'); s.addColorStop(.5, '#6A48EA'); s.addColorStop(1, '#3A1CA8'); c.fillStyle = s; c.beginPath(); c.moveTo(42, -38); c.quadraticCurveTo(-4, -30, -22, -11); c.lineTo(-22, 11); c.quadraticCurveTo(-4, 30, 42, 38); c.closePath(); c.fill(); c.restore();
    c.strokeStyle = '#8E78FF'; c.lineWidth = 9; c.beginPath(); c.moveTo(0, -14); c.lineTo(-46, -96); c.lineTo(28, -168); c.stroke(); c.fillStyle = '#FF8A4C'; for (const p of [[-46, -96], [28, -168]]) { c.beginPath(); c.arc(p[0], p[1], 9, 0, 7); c.fill(); }
    c.fillStyle = '#6A48EA'; c.beginPath(); c.moveTo(-58, 0); c.quadraticCurveTo(-52, -20, 0, -20); c.quadraticCurveTo(52, -20, 58, 0); c.fill(); c.restore();
  }
  /* one wing kept as a picture, so the butterfly is cheap to draw */
  makeWing() { const v = this.wc = document.createElement('canvas'); v.width = 340; v.height = 600; const g = v.getContext('2d'); g.scale(2, 2); for (const p of this.wing) { g.fillStyle = p[2] === '#2A1458' ? '#FFD0B0' : p[2]; g.fillRect(p[0] + 2, p[1] + 181, 5.8, 5.8); } }
  /* the butterfly */
  butterfly(c, x, y, z, fl, rot) {
    c.save(); c.translate(x, y); c.rotate(rot); c.scale(z, z);
    for (const m of [-1, 1]) { c.save(); c.scale(m * fl * (m < 0 ? .86 : 1), 1); c.drawImage(this.wc, 0, -184, 170, 300); c.restore(); }
    c.fillStyle = '#FFE9D6'; c.beginPath(); c.ellipse(0, 12, 5.5, 46, 0, 0, 7); c.fill(); c.strokeStyle = '#FFE2C4'; c.lineWidth = 3; for (const m of [-1, 1]) { c.beginPath(); c.moveTo(0, -30); c.quadraticCurveTo(m * 10, -74, m * 36, -92); c.stroke(); } c.restore();
  }
  /* where the butterfly is at step u (0 = first screen, 6 = the last), in the long world */
  at(u) {
    const i = Math.max(0, Math.min(5, Math.floor(u))), v = Math.max(0, Math.min(1, u - i)), a = this.P[i], b = this.P[i + 1], C = this.step, l = Math.sin(v * 3.1416);
    return [a[0] + i * C + (b[0] + C - a[0]) * v + Math.sin(v * 6.283) * this.W * .07, a[1] + (b[1] - a[1]) * v - l * this.H * (i % 2 ? -.1 : .12) + Math.sin(v * 6.283) * this.H * .05];
  }
  /* the thread it flies along */
  thread(c, u, cam, al) {
    c.save(); c.lineCap = 'round'; c.lineJoin = 'round'; const n = 90, back = Math.max(0, u - 1.5);
    c.globalAlpha = al; c.setLineDash([2, 13]); c.strokeStyle = 'rgba(255,214,180,.5)'; c.lineWidth = 3; c.beginPath(); for (let i = 0; i <= 50; i++) { const p = this.at(Math.min(6, u + i / 50 * 1.1)); c[i ? 'lineTo' : 'moveTo'](p[0] - cam, p[1]); } c.stroke(); c.setLineDash([]);
    const pts = []; for (let i = 0; i <= n; i++) { const p = this.at(back + (u - back) * i / n); pts.push([p[0] - cam, p[1]]); }
    const g = c.createLinearGradient(pts[0][0], 0, pts[n][0] + .1, 0); g.addColorStop(0, 'rgba(142,120,255,.35)'); g.addColorStop(.6, '#B9ABFF'); g.addColorStop(1, '#FFB48C'); c.strokeStyle = g;
    for (const [w, a] of [[16, .13], [8, .25], [3, 1]]) { c.globalAlpha = a * al; c.lineWidth = w; c.beginPath(); pts.forEach((p, i) => c[i ? 'lineTo' : 'moveTo'](p[0], p[1])); c.stroke(); } c.restore();
  }
  /* one flower petal */
  petal(c, x, y, a, L, w, fill, ink) {
    c.save(); c.translate(x, y); c.rotate(a);
    const shape = (f) => { c.moveTo(0, 0); c.bezierCurveTo(w * f * .9, -L * .25, w * f * 1.25, -L * .72, 0, -L); };
    c.beginPath(); shape(1); c.bezierCurveTo(-w * 1.25, -L * .72, -w * .9, -L * .25, 0, 0); c.fillStyle = fill; c.fill();
    c.strokeStyle = ink; c.lineWidth = 2.4; c.stroke(); c.lineWidth = .9; c.globalAlpha = .75;
    for (let i = -6; i <= 6; i++) { c.beginPath(); shape(i / 7); c.stroke(); } c.globalAlpha = 1; c.restore();
  }
  find() { this.mk = [...this.E.hero.parentElement.querySelectorAll('.n2 .m')]; this.s2 = [...this.E.es.querySelectorAll('.s2')]; this.w = [...this.E.es.querySelectorAll('.w')]; }
  draw(c, W, HH, t) {
    const e = (x) => { x = x < 0 ? 0 : x > 1 ? 1 : x; return x * x * (3 - 2 * x); }, { E, r, es, k, cy, y, fd } = this, nar = this.nar, sc = this.sc, max = sc.scrollHeight - sc.clientHeight;
    let to = max > 0 ? Math.min(1, sc.scrollTop / max) : 0; if (this.mq.matches) to = [0, .19, .43, .57, .7, .82, 1].reduce((a, b) => Math.abs(b - to) < Math.abs(a - to) ? b : a);
    this.sp = this.sp == null || this.mq.matches ? to : Math.abs(to - this.sp) < .0004 ? to : this.sp + (to - this.sp) * .13; const S = this.sp, on = (a, b) => e((S - a) / (b - a));
    const show = (el, o, tf) => { el.style.opacity = o; el.style.visibility = o < .01 ? 'hidden' : 'visible'; if (tf != null) el.style.transform = tf; };
    const A = on(0, .115), m = on(.015, .095), F = on(.875, .94), drop = on(.935, .98), T = on(.965, .995);
    const cx = W / 2, mid = cx, u = t, back = 0, hit = t - 2.15, lit = e(hit / .5), mx = this.px * 10;
    const o = this.o; o.setTransform(this.d, 0, 0, this.d, 0, 0); o.clearRect(0, 0, W, HH);
    /* one camera move through the library: u counts the steps of the story */
    const u6 = on(.015, .15) + on(.235, .36) + on(.485, .545) + on(.615, .675) + on(.74, .8) + on(.865, .975), cam = u6 * this.step, dawn = on(.84, .96) * .12, wa = on(.03, .12);
    if (wa > 0) { this.library(c, W, HH, t, S, cam, wa, dawn);
      const sh = c.createLinearGradient(0, 0, nar ? 0 : W * .62, nar ? HH * .5 : 0), sa = wa * (1 - on(.87, .93) * .75); sh.addColorStop(0, 'rgba(13,7,30,' + .86 * sa + ')'); sh.addColorStop(nar ? .5 : .55, 'rgba(13,7,30,' + .72 * sa + ')'); sh.addColorStop(1, 'rgba(13,7,30,' + .3 * sa + ')'); c.fillStyle = sh; c.fillRect(0, 0, W, HH);
      for (let i = 0; i < 7; i++) { if (nar && !(i % 2 === 0)) continue; const p = this.dust[i], dp = .55 + p[2] * .7, R = W + 260, X = ((p[0] * R + i * R / 7 - cam * dp + t * 14 * dp) % R + R) % R - 130, Y = HH * (i % 2 ? .1 + p[1] * .1 : .74 + p[1] * .16) + Math.sin(t * .9 + i * 2) * 14; c.globalAlpha = wa * .75 * (1 - F); this.birdBook(c, X, Y, .45 + dp * .45, Math.sin(t * 3.2 + i * 1.7) * .8 + .25, Math.sin(t * .7 + i) * .12); } c.globalAlpha = 1;
      /* the thread dims where it passes behind words */
      const Tt = this.tx0; c.save(); c.beginPath(); c.rect(0, 0, W, HH); c.rect(Tt.x, Tt.y, Tt.w, Tt.h); c.clip('evenodd'); this.thread(c, u6, cam, 1); c.restore(); c.save(); c.beginPath(); c.rect(Tt.x, Tt.y, Tt.w, Tt.h); c.clip(); this.thread(c, u6, cam, F > .5 ? 1 : .16); c.restore(); }
    /* the brief falls into an open book, and the words come out of it */
    const bo = on(.05, .1) * (1 - on(.27, .33)); if (bo > 0) { const B = this.bk, by = B.y + (1 - bo) * 260, g = c.createLinearGradient(0, by, 0, by - HH * .75); g.addColorStop(0, 'rgba(255,214,150,' + .6 * bo + ')'); g.addColorStop(1, 'rgba(166,141,255,0)'); c.fillStyle = g; c.beginPath(); c.moveTo(B.x - B.w * .3, by); c.lineTo(B.x - B.w * .95, by - HH * .75); c.lineTo(B.x + B.w * .95, by - HH * .75); c.lineTo(B.x + B.w * .3, by); c.fill(); this.openBook(c, B.x, by, B.w, 1); }
    /* humanizer: the two hands from the first screen come back. One offers, the other decides */
    const hp = on(.645, .69) * (1 - on(.74, .765)); if (hp > 0 && this.ai && this.hd.ok) { const D = this.hd, off = (1 - hp) * W * .5, bob = Math.sin(t * 1.2) * 2; for (const m of [-1, 1]) { const gx = W / 2 + m * D.gap, R = 90, g = c.createRadialGradient(gx, D.y, 0, gx, D.y, R); g.addColorStop(0, m < 0 ? 'rgba(150,124,255,.8)' : 'rgba(255,138,76,.8)'); g.addColorStop(1, 'rgba(60,34,160,0)'); c.globalAlpha = hp; c.fillStyle = g; c.fillRect(gx - R, D.y - R, 2 * R, 2 * R); c.globalAlpha = 1; c.save(); c.translate(gx + m * (off + 4 + bob), D.y + (m > 0 ? 6 : 0)); c.scale(D.k, D.k); (m < 0 ? this.ai : this.me)(c, .95, 0, 0); c.restore(); } }
    /* AI check: the desk lamp flickers once and stays off, because this tool is off */
    const lp = on(.768, .8) * (1 - on(.862, .885)); if (lp > 0 && this.lp.ok) { const f = S < .8 ? 1 : S > .822 ? 0 : Math.sin(S * 2600) > 0 ? .8 : .15; this.lamp(c, this.lp.x, this.lp.y, this.lp.h, f, lp); }
    if (F > 0) { const g = c.createLinearGradient(0, 0, 0, HH); g.addColorStop(0, 'rgba(20,8,48,' + .58 * F + ')'); g.addColorStop(.3, 'rgba(20,8,48,' + .42 * F + ')'); g.addColorStop(.48, 'rgba(20,8,48,0)'); g.addColorStop(.62, 'rgba(20,8,48,' + .2 * F + ')'); g.addColorStop(.74, 'rgba(20,8,48,' + .8 * F + ')'); g.addColorStop(1, 'rgba(20,8,48,' + .7 * F + ')'); c.fillStyle = g; c.fillRect(0, 0, W, HH); }
    /* petals from the first flower fall at the end */
    if (T > 0) for (const p of this.dust.slice(0, 34)) { const z = (p[1] + t * (.03 + p[2] * .03)) % 1; c.save(); c.globalAlpha = T * .9; c.translate(p[0] * W + Math.sin(t + p[3] * 9) * 24, z * (HH + 40) - 20); c.rotate(t * .5 + p[3] * 6); c.fillStyle = p[3] > .5 ? '#FFB48C' : '#B9ABFF'; c.beginPath(); c.ellipse(0, 0, 4 + p[2] * 4, 9 + p[2] * 7, 0, 0, 7); c.fill(); c.restore(); }
    if (A < 1) {
      c.save(); c.globalAlpha = 1 - e((A - .7) / .3);
      const R = Math.max(W * .42, 320), gy = nar ? cy : r.y, GA = .2 + .42 * lit, g = c.createRadialGradient(cx, gy, 0, cx, gy, R); g.addColorStop(0, 'rgba(255,170,110,' + GA + ')'); g.addColorStop(.42, 'rgba(112,82,224,' + GA * .6 + ')'); g.addColorStop(1, 'rgba(112,82,224,0)'); c.fillStyle = g; c.fillRect(cx - R, gy - R, 2 * R, 2 * R);
      /* dust at different depths: near specks move more with the pointer */
      for (const p of this.dust) { const dp = .3 + p[2], X = ((p[0] * W + t * 5 * dp + this.px * 46 * dp) % W + W) % W, Y = ((p[1] * HH - t * 4 * dp + this.py * 30 * dp - A * HH * dp * .6) % HH + HH) % HH; c.globalAlpha = (1 - e((A - .7) / .3)) * (.25 + .45 * (.5 + .5 * Math.sin(t * 1.3 + p[3] * 30))) * e(t / 2); c.fillStyle = X < cx ? '#B9ABFF' : '#FFB48A'; c.beginPath(); c.arc(X, Y, .7 + p[2] * 1.6, 0, 7); c.fill(); } c.globalAlpha = 1 - e((A - .7) / .3);
      /* the flower folds back into the page */
      c.save(); c.translate(cx, cy); c.scale(1 - A * .9, 1 - A * .9); c.translate(-cx, -cy); {
      /* slow beams of light, and a wide ring of back petals */
      const gl = e((t - 2.2) / 2.5); for (let i = 0; i < 14; i++) { const an = -3.1416 * (i + .5) / 14 + Math.sin(t * .12 + i) * .07, w = .035 + .02 * Math.sin(t * .5 + i * 2), L2 = 620 * k, al = .13 * gl * (.55 + .45 * Math.sin(t * .6 + i * 1.7)), lg = c.createRadialGradient(cx, cy, 60 * k, cx, cy, L2); lg.addColorStop(0, 'rgba(255,196,150,' + al * 2 + ')'); lg.addColorStop(1, 'rgba(160,130,255,0)'); c.fillStyle = lg; c.beginPath(); c.moveTo(cx, cy); c.lineTo(cx + Math.cos(an - w) * L2, cy + Math.sin(an - w) * L2); c.lineTo(cx + Math.cos(an + w) * L2, cy + Math.sin(an + w) * L2); c.fill(); }
      const g0 = e((t - 2.3) / 1.9); if (g0 > .01) for (let i = 0; i < 8; i++) { const j = i % 2 ? i : 7 - i, v = j / 7 * 2 - 1; this.petal(c, cx - mx * .5, cy, v * 1.42 * e((t - 3) / 2.6) + Math.sin(t * .6) * .02 * v, 372 * k * g0 * (1 - Math.abs(v) * .02), 62 * k * g0, '#3E2599', '#150A38'); }
    /* flower grows from the touch */
    const grow = e((t - 2.3) / 1.6), o = .22 + .78 * e((t - 3) / 2.2), sway = Math.sin(t * .8) * .018;
    if (grow > .01) for (const [n, sp, L, w, f] of [[7, 1.16, 350, 64, '#5A3AD6'], [6, .94, 318, 62, '#7654EC'], [5, .7, 262, 58, '#9C82F8'], [3, .4, 190, 46, '#C3B2FF']])
      for (let i = 0; i < n; i++) { const j = i % 2 ? i : n - 1 - i, v = j / (n - 1) * 2 - 1; this.petal(c, cx + mx * (1.9 - n * .2), cy, v * sp * o + sway * (1 + Math.abs(v)), L * k * grow * (1 - Math.abs(v) * .1), w * k * grow * (.7 + .3 * o), f, '#1C1046'); }

      const hg = c.createRadialGradient(cx, cy - 60 * k, 0, cx, cy - 60 * k, 210 * k), pu = .5 + .12 * Math.sin(t * 1.1); hg.addColorStop(0, 'rgba(255,214,150,' + pu * gl + ')'); hg.addColorStop(.4, 'rgba(255,140,80,' + pu * .4 * gl + ')'); hg.addColorStop(1, 'rgba(255,140,80,0)'); c.fillStyle = hg; c.fillRect(cx - 210 * k, cy - 270 * k, 420 * k, 270 * k);
      for (const p of this.dust.slice(0, 26)) { const z = (t * (.05 + p[2] * .05) + p[3]) % 1, sx0 = cx + (p[0] - .5) * 360 * k * (.4 + z); c.globalAlpha = gl * Math.sin(z * 3.1416) * .9; c.fillStyle = p[3] > .5 ? '#FFE0B8' : '#FF9A5C'; c.beginPath(); c.arc(sx0 + Math.sin(t + p[3] * 20) * 8, cy - z * 470 * k, 1 + p[2] * 1.5, 0, 7); c.fill(); } c.globalAlpha = 1;
      }
      c.restore(); c.globalAlpha = 1 - e(A * 3); {   /* the edge of the brief: dots from the AI side, ink from the student's side */
    if (lit > 0) { const q = e((u - 2.3) / 1.5) * (1 - back), x0 = r.x - 9, x1 = r.x + r.w + 9, y0 = r.y - 9, y1 = r.y + r.h + 9, k = 16, half = (sx) => { const p = new Path2D(), X = sx < 0 ? x0 : x1, my = this.nar ? y0 : y; if (this.nar) { p.moveTo(mid, y0); p.lineTo(X - sx * k, y0); p.quadraticCurveTo(X, y0, X, y0 + k); p.lineTo(X, y1 - k); p.quadraticCurveTo(X, y1, X - sx * k, y1); p.lineTo(mid, y1); } return p; };
      const arm = (sx, up) => { const p = new Path2D(), X = sx < 0 ? x0 : x1, E = up ? y0 : y1, v = up ? 1 : -1; p.moveTo(X, y); p.lineTo(X, E + v * k); p.quadraticCurveTo(X, E, X - sx * k, E); p.lineTo(mid, E); return p; };
      for (const sx of [-1, 1]) { const paths = this.nar ? [half(sx)] : [arm(sx, 1), arm(sx, 0)], len = this.nar ? r.w + r.h + 20 : r.h * .6 + r.w / 2 + 10; c.lineCap = 'round'; c.lineWidth = 4;
        for (const p of paths) { c.save(); if (sx < 0) { c.beginPath(); const reach = q * len; if (this.nar) c.rect(mid - r.w, y0 - 6, r.w, reach); else c.rect(0, y - reach, mid, reach * 2); c.clip(); c.strokeStyle = '#B9ABFF'; c.setLineDash([.1, 10]); c.stroke(p); } else { c.strokeStyle = '#FF8A4C'; c.setLineDash([q * len, 9999]); c.stroke(p); } c.restore(); } } }
   } c.globalAlpha = 1 - e((A - .7) / .3);
      const s = e(t / 2.5), over = Math.sin(Math.max(0, Math.min(1, (t - 2.2) / .9)) * 3.1416) * 5, off = (1 - s) * (nar ? 90 : 210) + over + Math.sin(t * 1.2) * 1.5 * s + Math.pow(A, 1.5) * W * .6, G = nar ? 5 + 16 * e((t - 3) / 2) : r.w / 2 + 13, f = (.12 + .88 * s - .05 * (1 - Math.cos(t * .7)) * e((t - 4) / 2)) * (1 - A * .8);
      /* light where each fingertip meets the brief, and a spark running along its edge */
      for (const [gx, col] of [[cx - G - off + 6, '150,124,255'], [cx + G + off - 6, '255,138,76']]) { const q0 = (.55 + .2 * Math.sin(t * 2)) * lit * (1 - A), R2 = nar ? 46 : 92, g2 = c.createRadialGradient(gx, y, 0, gx, y, R2); g2.addColorStop(0, 'rgba(' + col + ',' + q0 + ')'); g2.addColorStop(1, 'rgba(' + col + ',0)'); c.fillStyle = g2; c.fillRect(gx - R2, y - R2, R2 * 2, R2 * 2); }
      if (t > 4 && A < .3) for (const o of [0, .5]) for (let i = 0; i < 16; i++) { const PW = r.w + 18, PH = r.h + 18, P2 = 2 * (PW + PH); let d0 = ((t * .07 + o - i * .004) % 1) * P2, X = r.x - 9, Y = r.y - 9; if (d0 < PW) X += d0; else if (d0 < PW + PH) { X += PW; Y += d0 - PW; } else if (d0 < 2 * PW + PH) { X += PW - (d0 - PW - PH); Y += PH; } else Y += PH - (d0 - 2 * PW - PH); c.globalAlpha = (1 - i / 16) * (1 - A * 3); c.fillStyle = '#FFF3E2'; c.beginPath(); c.arc(X, Y, 3.4 * (1 - i / 18), 0, 7); c.fill(); } c.globalAlpha = 1 - e((A - .7) / .3);
      const pl = this.px * (nar ? 6 : 26), pt = this.py * (nar ? 4 : 14); if (this.ai) { c.save(); c.translate(pl, pt); this.ai(c, f, cx - G - off - Math.abs(pl), y + (1 - s) * 34 + A * 60); c.translate(-2 * pl, -2 * pt); this.me(c, f, cx + G + off + Math.abs(pl), y + 6 + (1 - s) * 50 - A * 60); c.restore(); }
      if (A < .002) {   /* dots from the AI hand gather into the butterfly, which lands on the flower */
    if (hit > 0) {
      const fly = e((t - 4.9) / 1.9), hx = cx + mx * .4 - 4 * k, hy = cy - 288 * k, sx = cx - 350 * k, sy = cy - 225 * k;
      const bx = sx + (hx - sx) * fly, by = sy + (hy - sy) * fly - Math.sin(fly * 3.1416) * 14 * k, fl = fly > .99 ? 1.14 + .15 * Math.sin(t * 2.1) : .5 + .8 * Math.abs(Math.cos(t * 8)), rot = -.35 + .66 * fly, cs = Math.cos(rot), sn = Math.sin(rot), z = k * .84;
      const dot = (px, py, r, col, a, dd, q0) => { const q = e((hit - .1 - q0 * 1.1) / 1.7), X = bx + (px * cs - py * sn) * z, Y = by + (px * sn + py * cs) * z, out = Math.min(1, hit * 1.6), ux = cx - 20 + Math.cos(a) * dd * k * out * 1.2, uy = cy - 60 * k * out + Math.sin(a) * dd * k * out; c.fillStyle = q < .7 ? '#B9ABFF' : col; c.beginPath(); c.arc(ux + (X - ux) * q, uy + (Y - uy) * q, r, 0, 7); c.fill(); };
      for (const m of [-1, 1]) for (const p of this.wing) dot(m * (p[0] * fl * (m < 0 ? .86 : 1) + 5), p[1], Math.max(1, p[3] * z * 1.06), p[2] === '#2A1458' ? '#1C1046' : p[2], p[4] + m, p[5], p[6]);
      for (let i = -30; i < 60; i += 6) dot(0, i, (i < -14 ? 6 : 5 - i * .035) * z, '#1C1046', i, 90, .5);
      for (const m of [-1, 1]) for (let i = 1; i < 11; i++) dot(m * i * i * .36, -34 - i * 5.4, 1.7 * z, '#FFE2C4', i * m, 120, .6);
    }
   } c.restore();
      const bl = Math.sin(on(.03, .13) * 3.1416); if (bl > .01) { const g1 = c.createRadialGradient(cx, r.y + r.h / 2, 0, cx, r.y + r.h / 2, W * .6); g1.addColorStop(0, 'rgba(255,236,214,' + .8 * bl + ')'); g1.addColorStop(.3, 'rgba(166,141,255,' + .5 * bl + ')'); g1.addColorStop(1, 'rgba(106,72,234,0)'); c.fillStyle = g1; c.fillRect(0, 0, W, HH); }
    }
    const lit0 = S < .945 ? 0 : S < .95 ? .7 : S < .956 ? .1 : S < .96 ? .85 : S < .964 ? .3 : 1; this.lon = this.lon == null || this.mq.matches || this.paused ? lit0 : this.lon + (lit0 - this.lon) * .4; E.hang.style.setProperty('--on', this.lon.toFixed(3)); show(E.hang, F > 0 ? 1 : 0, 'translateY(' + -(1 - F) * 110 + '%) rotate(' + Math.sin(t * .9) * 1.6 + 'deg)');
    const bz = on(.945, .98); if (bz > 0) { if (!this.soft) { const z = 1 / 7, v = this.soft = document.createElement('canvas'); v.width = Math.ceil(W * z); v.height = Math.ceil(HH * z); const b = v.getContext('2d'); b.setTransform(z, 0, 0, z, 0, 0); this.library(b, W, HH, 3, 4, this.step * 6, 1, .12); } c.globalAlpha = bz; c.imageSmoothingQuality = 'high'; c.drawImage(this.soft, 0, 0, this.soft.width * 7, this.soft.height * 7); const g = c.createRadialGradient(W / 2, HH * .5, Math.min(W, HH) * .3, W / 2, HH * .5, Math.max(W, HH) * .62); g.addColorStop(0, 'rgba(13,5,38,.1)'); g.addColorStop(1, 'rgba(13,5,38,.78)'); c.fillStyle = g; c.fillRect(0, 0, W, HH); c.globalAlpha = 1; }
    if (F > 0) { this.scene(c, W, HH, t, this.lon * F, this.ly, F, W > 999, this.lw, 1); this.scene(c, W, HH, t, this.lon * F, this.ly, F, W > 999, this.lw, 2); }
    if (F < 0) { const fx = fd.x + fd.w / 2, fy = fd.y + fd.h * .5, R = fd.w * 1.25, g = c.createRadialGradient(0, 0, 0, 0, 0, R); c.save(); c.globalAlpha = F * (.75 + .25 * T); c.translate(fx, fy); c.scale(1.35, .72); g.addColorStop(0, 'rgba(132,98,255,.9)'); g.addColorStop(.45, 'rgba(84,52,200,.42)'); g.addColorStop(1, 'rgba(60,34,160,0)'); c.fillStyle = g; c.fillRect(-R, -R, 2 * R, 2 * R); c.restore(); }
    show(E.hero, 1 - e(A * 1.6), 'translateY(' + -A * 90 + 'px)'); show(E.card, 1 - e(A * 2.4), 'translateY(' + A * 90 + 'px)');
    /* one sheet of paper: first the brief, then the essay, then a page in the folder */
    const B = this.bk, nn = on(.2, .262), L = (a, k, b) => { const v = a + (k - a) * m; return v + (b - v) * nn; }, b = E.bg.style; b.left = L(r.x, B.x - 60, es.x) + 'px'; b.top = L(r.y, B.y - 90, es.y) + 'px'; b.width = L(r.w, 120, es.w) + 'px'; b.height = L(r.h, 70, es.h) + 'px'; b.opacity = Math.max(1 - on(.07, .092), on(.2, .218));
    const z = this.ez, sx = es.x + es.w / 2, sy = es.y + es.h / 2, hh = es.h * z / 2, yUp = this.ey - 40 + hh, yIn = this.ey + hh, q = F * (1 - z); 
    E.sheet.style.transformOrigin = sx + 'px ' + sy + 'px'; E.sheet.style.transform = 'translate(' + (fd.x + fd.w / 2 - sx) * F + 'px,' + ((yUp - sy) * F + (yIn - yUp) * drop) + 'px) rotate(' + (-3 * F * (1 - drop) - drop) + 'deg) scale(' + (1 - q) + ')';
    /* words */
    if (!this.w[0].isConnected || this.w.some((x) => !x.isConnected)) this.find();
    const out = on(.07, .17), sc2 = .35 + .65 * out, seen = on(.07, .095); E.es.style.visibility = seen < .01 ? 'hidden' : 'visible'; E.es.style.opacity = seen;
    this.w.forEach((w, i) => { const g = this.g[i]; if (!g) return; const v = e((S - .235 - g.d * .1) / .05); const lo = v < .9; if (w.lo !== lo) { w.lo = lo; w.classList.toggle('lo', lo); } if (v >= 1) { if (w.style.transform) w.style.transform = ''; return; }
      const X = (g.ox + (g.dx - g.ox) * sc2 + Math.sin(t * .6 + g.p) * 6 * out) * (1 - v), Y = (g.oy + (g.dy - g.oy) * sc2 + Math.cos(t * .5 + g.p) * 6 * out) * (1 - v) - Math.sin(v * 3.1416) * 26; w.style.transform = 'translate(' + X.toFixed(1) + 'px,' + Y.toFixed(1) + 'px) rotate(' + (g.a * out * (1 - v)).toFixed(1) + 'deg)'; });
    E.es.classList.toggle('live', S > .375 && S < .505);
    /* ink closes around the page as the words settle */
    E.ink.style.strokeDashoffset = 1 - on(.27, .385); E.ink.parentNode.style.opacity = on(.265, .28) * (1 - on(.87, .895));
    const inn = on(.085, .125), gone = on(.355, .38); show(E.t1, inn * (1 - gone), 'translateY(' + ((1 - inn) * 46 - gone * 46) + 'px)');
    /* the four real tools, one after the other, on the same essay */
    const K = [.375, .51, .64, .765, .88]; let cur = 0;
    for (let i = 0; i < 4; i++) { const a = on(K[i], K[i] + .025), z = on(K[i + 1] - .022, K[i + 1]), o = a * (1 - z), ty = (1 - a) * 46 - z * 46; if (S > K[i] + .008 && S < K[i + 1] - .006) cur = i + 1; show(E.tt[i], o, 'translateY(' + ty + 'px)'); show(E.nn[i], o, 'translateY(' + (1 - a) * 30 + 'px)'); }
    if (cur !== this.cur) { this.cur = cur; E.es.dataset.tool = cur; E.nb.forEach((b, i) => { b.setAttribute('aria-current', i + 1 === cur ? 'step' : 'false'); }); } show(E.nav, on(.375, .4) * (1 - on(.86, .88)));
    const up = (1 - F) * (HH - fd.y + 40), give = Math.sin(Math.max(0, Math.min(1, (S - .965) / .03)) * 3.1416) * 7, ft = 'translateY(' + (up + give) + 'px)'; show(E.fb, F > 0 ? 1 : 0, ft); show(E.ff, F > 0 ? 1 : 0, ft + ' perspective(900px) rotateX(' + -24 * F * (1 - on(.96, .99)) + 'deg)');
    /* the pencil points at the next mistake, then ticks the finished page */
    const pp = on(.385, .42) * (1 - on(.485, .51)); if (pp > 0) { const nx = this.w.find((w) => w.classList.contains('fix')), ty = nx ? es.y + nx.offsetTop + nx.offsetHeight * .6 : es.y + es.h - 46, tx = nx ? es.x + (nar ? 15 : 34) : es.x + es.w - 46; this.ty = this.ty == null ? ty : this.ty + (ty - this.ty) * .14; this.tx = this.tx == null ? tx : this.tx + (tx - this.tx) * .14; if (this.mq.matches || this.paused) { this.ty = ty; this.tx = tx; }
      if (!nx) { const g = Math.min(1, Math.max(0, 1 - Math.abs(tx - this.tx) / 120)), X = es.x + es.w - 84, Y = es.y + es.h - 52; o.strokeStyle = '#D9541A'; o.lineWidth = 6; o.lineCap = o.lineJoin = 'round'; o.globalAlpha = pp; o.beginPath(); o.moveTo(X, Y); o.lineTo(X + 14 * Math.min(1, g * 2), Y + 16 * Math.min(1, g * 2)); if (g > .5) o.lineTo(X + 14 + 34 * (g * 2 - 1), Y + 16 - 42 * (g * 2 - 1)); o.stroke(); o.globalAlpha = 1; }
      this.pencil(o, this.tx - (1 - pp) * 260 + Math.sin(t * 2.4) * 3, this.ty + (1 - pp) * 200, nx ? 2.27 : 1.1, nar ? 110 : 150); }
    /* each matching word in the source is tied to the same word in the essay */
    const tp = on(.535, .585) * (1 - on(.612, .632)); if (tp > 0 && this.mk.length) { const R0 = this.cv.getBoundingClientRect(), Z = this.zz, bx = (el) => { const q0 = el.getBoundingClientRect(); return [(q0.left - R0.left) / Z, (q0.top - R0.top) / Z, q0.width / Z, q0.height / Z]; }; o.lineCap = 'round';
      for (let i = 0; i < 14; i += 3) { const a = bx(this.mk[i]), d1 = bx(this.s2[i]), v = e(tp * 1.7 - i * .05), x0 = a[0] + a[2] / 2, y0 = a[1] + 2, x1 = d1[0] + d1[2] / 2, y1 = d1[1] + d1[3] - 5, c0 = y0 - (nar ? 30 : 120), c1 = y1 + (nar ? 30 : 110), pt = (v) => { const w = 1 - v; return [w * w * w * x0 + 3 * w * w * v * x0 + 3 * w * v * v * x1 + v * v * v * x1, w * w * w * y0 + 3 * w * w * v * c0 + 3 * w * v * v * c1 + v * v * v * y1]; };
        o.beginPath(); for (let j = 0; j <= 26; j++) { const p = pt(j / 26 * v); o[j ? 'lineTo' : 'moveTo'](p[0], p[1]); } o.globalAlpha = Math.min(1, tp * 2) * .8; o.strokeStyle = i % 2 ? '#8E78FF' : '#FF8A4C'; o.lineWidth = 2.5; o.stroke(); if (v > .98) { const p = pt((t * .35 + i * .13) % 1); o.globalAlpha = tp; o.fillStyle = '#FFF3E2'; o.beginPath(); o.arc(p[0], p[1], 3.2, 0, 7); o.fill(); } } o.globalAlpha = 1; }
    /* the cap lands on the finished folder */
    const ca = on(.962, .996); if (ca < 0) { const P = this.cp; this.cap(o, P.x, P.y - (1 - ca) * HH * .6 - Math.abs(Math.sin(ca * 9.42)) * (1 - ca) * 40, P.w, .14 - (1 - ca) * .9, Math.sin(t * 1.6) * 5); }
    /* the butterfly leads from the first screen to the last */
    if (A >= .002) { const p = this.at(u6), q1 = this.at(Math.min(6, u6 + .02)), mv = Math.abs(u6 - Math.round(u6)) > .02, z1 = nar ? .2 : .3, zb = this.k * .84 + (z1 - this.k * .84) * Math.min(1, u6 * 1.6); this.butterfly(o, p[0] - cam, p[1] + Math.sin(t * 1.7) * 3, zb, mv ? .35 + .75 * Math.abs(Math.cos(t * 9)) : 1 + .16 * Math.sin(t * 2.1), mv ? Math.max(-.2, Math.min(.9, Math.atan2(q1[1] - p[1], q1[0] - p[0]) + .7)) : .3); }
    show(E.end, T, 'translateY(' + (1 - T) * 30 + 'px)');
  }
}
new Landing();
/* Someone already signed in goes straight to the app, also when they arrive from a link on another site. */
fetch('/api/me').then(r => r.json()).then(me => { if (me.authenticated) location.replace('/'); }).catch(() => {});
