'use strict';
/* The library room behind the landing and sign-in pages, drawn on a canvas. Shared by landing.js and sign-in.js. */
class LibraryScene {
  /* the lit table under the hanging lamp; part 1 = still parts, 2 = dust only, 0 = everything */
  scene(c, W, HH, t, on, ly, v, big, lw = Math.min(400, W * .62), part = 0) {
    const dy = HH - (big ? 128 : 96) + (1 - v) * 260, lx = W / 2, rw = lw * .44, bw = Math.min(W * .62, 560); let g; if (part < 2) {
      /* the dark room, and the warm pool of light on the shelves */
      c.fillStyle = 'rgba(10,4,30,' + (.72 - .4 * on) * v + ')'; c.fillRect(0, 0, W, HH);
      g = c.createRadialGradient(lx, ly + 90, 0, lx, ly + 90, Math.max(W * .5, 420)); g.addColorStop(0, 'rgba(255,190,130,' + .42 * on + ')'); g.addColorStop(.4, 'rgba(190,110,220,' + .2 * on + ')'); g.addColorStop(1, 'rgba(60,20,120,0)'); c.fillStyle = g; c.fillRect(0, 0, W, HH);
      /* the library table */
      g = c.createLinearGradient(0, dy, 0, HH); g.addColorStop(0, '#4A2E9C'); g.addColorStop(1, '#1E0F50'); c.fillStyle = g; c.fillRect(0, dy, W, HH - dy); c.fillStyle = '#8E78FF'; c.fillRect(0, dy, W, 4);
      c.strokeStyle = 'rgba(200,180,255,.1)'; c.lineWidth = 2; for (let i = 1; i < 4; i++) { c.beginPath(); c.moveTo(0, dy + i * 32); c.bezierCurveTo(W * .3, dy + i * 32 - 7, W * .6, dy + i * 32 + 8, W, dy + i * 32); c.stroke(); }
      c.fillStyle = 'rgba(8,3,26,' + .62 * (1 - on) + ')'; c.fillRect(0, dy, W, HH - dy);
      /* the cone of light */
      g = c.createLinearGradient(0, ly, 0, HH); g.addColorStop(0, 'rgba(255,226,178,' + .62 * on + ')'); g.addColorStop(.6, 'rgba(255,200,150,' + .2 * on + ')'); g.addColorStop(1, 'rgba(255,190,140,' + .1 * on + ')'); c.fillStyle = g; c.beginPath(); c.moveTo(lx - rw, ly); c.lineTo(lx + rw, ly); c.lineTo(lx + bw, HH); c.lineTo(lx - bw, HH); c.fill(); }
      if (part !== 1) for (let i = 0; i < 40; i++) { const p = this.dust[i], n = (p[1] + t * .012 * (1 + p[2])) % 1, Y = ly + n * (dy - ly), w = rw + (bw - rw) * n, X = lx + (p[0] * 2 - 1) * w * .92 + Math.sin(t * .5 + i) * 9; c.globalAlpha = on * .75 * Math.sin(n * 3.14); c.fillStyle = '#FFF1D0'; c.beginPath(); c.arc(X, Y, 1 + p[2] * 1.7, 0, 7); c.fill(); } c.globalAlpha = 1;
      /* what lies on the table; the sign-in page keeps it clear */
      if (part) return;
      c.globalAlpha = .35 + .65 * on;
      if (big) { const x = Math.max(36, W / 2 - 590), b = dy + 46, bk = (X, Y, w, h, col, tape) => { c.fillStyle = 'rgba(8,2,30,.35)'; c.fillRect(X + 6, Y + h, w - 6, 7); c.fillStyle = col; c.beginPath(); c.roundRect(X, Y, w, h, 5); c.fill(); c.fillStyle = 'rgba(255,255,255,.18)'; c.fillRect(X + 3, Y + 2, w - 6, 4); c.fillStyle = tape; c.fillRect(X + 22, Y, 8, h); c.fillRect(X + w - 30, Y, 8, h); };
        bk(x, b - 40, 290, 40, '#5A3FC4', '#CFC0FF'); bk(x + 26, b - 78, 246, 38, '#C2410C', '#FFB48C'); bk(x + 8, b - 112, 256, 34, '#A68DFF', '#4A34A8'); this.cap(c, x + 136, b - 176, 190, -.06, Math.sin(t * 1.3) * 5);
        const r = W - x - 262; bk(r, b - 38, 262, 38, '#7C5CE0', '#FF8A4C'); c.fillStyle = '#F4EFFF'; c.beginPath(); c.roundRect(r + 40, b - 100, 84, 62, [4, 4, 16, 16]); c.fill(); c.strokeStyle = '#F4EFFF'; c.lineWidth = 8; c.beginPath(); c.arc(r + 126, b - 72, 15, -1.5, 1.5); c.stroke(); c.fillStyle = '#6A48EA'; c.fillRect(r + 40, b - 74, 84, 9); this.pencil(c, r + 18, b + 38, -.05, 120); }
      if (big) { const b = dy + 46, r = W - Math.max(36, W / 2 - 590) - 262;
        c.strokeStyle = 'rgba(255,255,255,.5)'; c.lineWidth = 4; c.lineCap = 'round'; for (const k of [0, 1]) { const X = r + 68 + k * 28, s = Math.sin(t * 1.4 + k * 2) * 6; c.beginPath(); c.moveTo(X, b - 112); c.bezierCurveTo(X - 9 + s, b - 126, X + 9 - s, b - 138, X + s, b - 154); c.stroke(); } }
      this.openBook(c, lx, HH - (big ? 92 : 62) + (1 - v) * 260, Math.min(big ? 780 : 470, W * 1.12), 1); c.globalAlpha = 1;
  }
  /* the library wall, drawn once: an arched window, then shelves of books */
  makeWall(W, HH, d) {
    const q = this.q = HH / 820, tw = this.tw = Math.round(1180 * q), cv = this.wall = document.createElement('canvas'), D = Math.min(d, 1.5); cv.width = tw * D; cv.height = HH * D; const g = cv.getContext('2d'); g.scale(D * q, D * q);
    let s = 11; const rnd = () => (s = (s * 16807) % 2147483647) / 2147483647;
    const wg = g.createLinearGradient(0, 0, 0, 820); wg.addColorStop(0, '#120930'); wg.addColorStop(.6, '#1B0F42'); wg.addColorStop(1, '#0E0724'); g.fillStyle = wg; g.fillRect(0, 0, 1180, 820);
    const arch = (i) => { g.beginPath(); g.moveTo(60 + i, 660 - i); g.lineTo(60 + i, 260); g.arc(250, 260, 190 - i, 3.1416, 0); g.lineTo(440 - i, 660 - i); g.closePath(); };
    arch(-18); g.fillStyle = '#2C1A66'; g.fill(); arch(-6); g.fillStyle = '#160B38'; g.fill(); g.globalCompositeOperation = 'destination-out'; arch(0); g.fill(); g.globalCompositeOperation = 'source-over';
    g.strokeStyle = '#1D1048'; g.lineWidth = 9; g.beginPath(); for (const x of [155, 250, 345]) { g.moveTo(x, 660); g.lineTo(x, x === 250 ? 70 : 262); } for (const y of [262, 395, 528]) { g.moveTo(60, y); g.lineTo(440, y); } g.stroke(); g.beginPath(); g.arc(250, 262, 95, 3.1416, 0); g.stroke();
    g.fillStyle = '#2C1A66'; g.fillRect(28, 660, 444, 16); g.fillStyle = '#0C0620'; g.fillRect(520, 40, 610, 780);
    const C = ['#2E1F6B', '#3A2786', '#271960', '#4A34A8', '#382370', '#5E2F52', '#8A4430', '#6A55C4'];
    for (let r = 0; r < 6; r++) { const y = 160 + r * 124; let x = 534; while (x < 1106) { const w = 13 + rnd() * 20, h = 66 + rnd() * 34; if (rnd() < .07) { x += 26; continue; } if (x + w > 1116) break; g.fillStyle = C[Math.floor(rnd() * rnd() * 8)]; g.fillRect(x, y - h, w - 1.5, h); g.fillStyle = 'rgba(214,200,255,.2)'; g.fillRect(x + 1, y - h + 9, w - 4, 2); g.fillRect(x + 1, y - 16, w - 4, 2); g.fillStyle = 'rgba(255,255,255,.07)'; g.fillRect(x, y - h, 2, h); x += w; } g.fillStyle = '#34207A'; g.fillRect(520, y, 610, 8); g.fillStyle = 'rgba(0,0,0,.35)'; g.fillRect(520, y + 8, 610, 9); }
    g.fillStyle = '#2C1A66'; g.fillRect(508, 30, 14, 790); g.fillRect(1128, 30, 14, 790); g.fillRect(500, 22, 650, 14);
  }
  /* an open book */
  openBook(c, x, y, w, lift) {
    const h = w * .36; c.save(); c.translate(x, y);
    for (const m of [-1, 1]) { c.save(); c.scale(m, 1);
      c.fillStyle = '#C2410C'; c.beginPath(); c.moveTo(0, h * .5); c.lineTo(w * .54, h * .34); c.lineTo(w * .52, -h * .14); c.lineTo(0, 0); c.fill();
      for (let i = 3; i >= 0; i--) { const u = i * 3, g = c.createLinearGradient(0, 0, w * .5, 0); g.addColorStop(0, '#B9ABE8'); g.addColorStop(.22, '#F4EFFF'); g.addColorStop(1, i ? '#DCD2F8' : '#FFFFFF'); c.fillStyle = g; c.beginPath(); c.moveTo(0, u); c.bezierCurveTo(w * .1, -h * .36 * lift + u, w * .34, -h * .42 * lift + u, w * .49, -h * .16 + u); c.lineTo(w * .51, h * .27 + u); c.bezierCurveTo(w * .36, h * .02 + u, w * .12, h * .06 + u, 0, h * .42 + u); c.fill(); }
      c.strokeStyle = 'rgba(74,52,168,.35)'; c.lineWidth = Math.max(1.2, w * .006); for (let i = 0; i < 4; i++) { const v = h * (.02 + i * .085); c.beginPath(); c.moveTo(w * .07, v - h * .1); c.bezierCurveTo(w * .18, v - h * .27 * lift, w * .33, v - h * .27 * lift, w * .44, v - h * .09); c.stroke(); }
      c.restore(); }
    c.restore();
  }
  /* a pencil; x, y is the tip */
  pencil(c, x, y, a, L) {
    c.save(); c.translate(x, y); c.rotate(a); c.shadowColor = 'rgba(8,2,30,.45)'; c.shadowBlur = 16; c.shadowOffsetY = 10;
    c.fillStyle = '#FFE0C4'; c.beginPath(); c.moveTo(0, 0); c.lineTo(30, -11); c.lineTo(30, 11); c.fill(); c.shadowColor = 'transparent';
    c.fillStyle = '#FF8A4C'; c.fillRect(29, -11, L, 22); c.fillStyle = '#FFB48C'; c.fillRect(29, -11, L, 7); c.fillStyle = '#D9541A'; c.fillRect(29, 4, L, 7);
    c.fillStyle = '#CFC0FF'; c.fillRect(29 + L, -11, 16, 22); c.fillStyle = '#8E78FF'; c.fillRect(33 + L, -11, 3, 22); c.fillRect(39 + L, -11, 3, 22);
    c.fillStyle = '#6A48EA'; c.beginPath(); c.moveTo(45 + L, -11); c.lineTo(56 + L, -11); c.quadraticCurveTo(66 + L, 0, 56 + L, 11); c.lineTo(45 + L, 11); c.fill();
    c.fillStyle = '#231733'; c.beginPath(); c.moveTo(0, 0); c.lineTo(10, -3.7); c.lineTo(10, 3.7); c.fill(); c.restore();
  }
  /* a graduation cap */
  cap(c, x, y, w, a, sw) {
    c.save(); c.translate(x, y); c.rotate(a); c.scale(w / 200, w / 200); c.shadowColor = 'rgba(8,2,30,.5)'; c.shadowBlur = 24; c.shadowOffsetY = 14;
    c.fillStyle = '#1C1046'; c.beginPath(); c.moveTo(-54, 4); c.lineTo(-54, 46); c.quadraticCurveTo(0, 74, 54, 46); c.lineTo(54, 4); c.fill(); c.shadowColor = 'transparent';
    const g = c.createLinearGradient(-100, -40, 100, 40); g.addColorStop(0, '#4A34A8'); g.addColorStop(1, '#22124F'); c.fillStyle = g; c.beginPath(); c.moveTo(0, -42); c.lineTo(104, 0); c.lineTo(0, 42); c.lineTo(-104, 0); c.closePath(); c.fill(); c.strokeStyle = 'rgba(214,200,255,.75)'; c.lineWidth = 2; c.stroke();
    c.strokeStyle = '#FF8A4C'; c.lineWidth = 4; c.lineCap = 'round'; c.beginPath(); c.moveTo(0, 0); c.lineTo(74, 14); c.quadraticCurveTo(80 + sw * .5, 34, 78 + sw, 58); c.stroke(); c.fillStyle = '#FF8A4C'; c.beginPath(); c.moveTo(72 + sw, 56); c.lineTo(84 + sw, 56); c.lineTo(88 + sw * 1.4, 84); c.lineTo(67 + sw * 1.4, 84); c.fill(); c.beginPath(); c.arc(0, 0, 6, 0, 7); c.fill(); c.restore();
  }
  /* the sky, the campus and the library */
  library(c, W, HH, t, S, cam, al, dawn) {
    const q = this.q; c.save(); c.globalAlpha = al;
    const sky = (A, a) => { const g = c.createLinearGradient(0, 60 * q, 0, 660 * q); A.forEach((x, i) => g.addColorStop(i / (A.length - 1), x)); c.globalAlpha = al * a; c.fillStyle = g; c.fillRect(0, 0, W, HH); };
    sky(['#140A3C', '#2A1A78', '#5A3FC4'], 1); if (dawn > 0) sky(['#7A3CA8', '#F0705C', '#FFB070', '#FFE0A0', '#FFD08A'], dawn);
    for (const p of this.dust) { c.globalAlpha = al * (1 - dawn) * (.3 + .6 * Math.abs(Math.sin(t * .8 + p[3] * 30))); c.fillStyle = '#FFF'; c.fillRect(((p[0] * W * 1.3 - cam * .04) % W + W) % W, 50 * q + p[1] * 420 * q, 1 + p[2] * 1.6, 1 + p[2] * 1.6); }
    c.globalAlpha = al; const mx = W * (.3 + .3 * S), my = 200 * q; c.fillStyle = 'rgba(244,239,255,' + (1 - dawn) + ')'; c.beginPath(); c.arc(mx, my, 34 * q, 0, 7); c.fill();
    if (dawn > 0) { const sy = (620 - 360 * dawn) * q, g = c.createRadialGradient(W / 2, sy, 0, W / 2, sy, 260 * q); g.addColorStop(0, 'rgba(255,244,214,' + dawn + ')'); g.addColorStop(.25, 'rgba(255,214,150,' + .7 * dawn + ')'); g.addColorStop(1, 'rgba(255,170,110,0)'); c.fillStyle = g; c.fillRect(0, 0, W, HH); }
    /* campus: halls, a dome and a clock tower */
    const cw = 760 * q; c.fillStyle = dawn > .5 ? '#3A1F78' : '#1B0F4A'; for (let X = -((cam * .2) % cw) - cw; X < W + cw; X += cw) { c.save(); c.translate(X, 660 * q); c.scale(q, q); c.beginPath(); c.rect(0, -90, 190, 90); c.moveTo(0, -90); c.lineTo(95, -140); c.lineTo(190, -90); c.rect(220, -240, 62, 240); c.moveTo(212, -240); c.lineTo(251, -320); c.lineTo(290, -240); c.rect(310, -120, 210, 120); c.moveTo(480, -120); c.arc(415, -120, 65, 0, 3.1416, true); c.rect(409, -208, 12, 30); c.rect(550, -76, 180, 76); c.fill(); c.fillStyle = '#FFC98E'; c.beginPath(); c.arc(251, -206, 17, 0, 7); c.fill(); for (let i = 0; i < 5; i++) { c.fillRect(24 + i * 32, -58, 10, 22); c.fillRect(334 + i * 36, -74, 10, 26); } c.restore(); }
    const off = ((cam * .5 + this.wo) % this.tw + this.tw) % this.tw; for (let X = -off; X < W; X += this.tw) c.drawImage(this.wall, X, 0, this.tw, HH);
    if (dawn > 0) { c.globalCompositeOperation = 'lighter'; const g = c.createRadialGradient(W / 2, 300 * q, 80 * q, W / 2, 300 * q, W * .62); g.addColorStop(0, 'rgba(255,150,96,' + .5 * dawn + ')'); g.addColorStop(.5, 'rgba(226,96,110,' + .2 * dawn + ')'); g.addColorStop(1, 'rgba(120,60,200,0)'); c.fillStyle = g; c.fillRect(0, 0, W, HH); for (let i = 0; i < 9; i++) { const a = -.2 + i * .44 + Math.sin(t * .1 + i) * .05, L = W * .7; c.fillStyle = 'rgba(255,180,120,' + (.045 + .025 * Math.sin(t * .6 + i * 2)) * dawn + ')'; c.beginPath(); c.moveTo(W / 2, 290 * q); c.lineTo(W / 2 + Math.cos(a) * L, 290 * q + Math.sin(a) * L); c.lineTo(W / 2 + Math.cos(a + .16) * L, 290 * q + Math.sin(a + .16) * L); c.fill(); } c.globalCompositeOperation = 'source-over'; }
    /* light from the windows falls across the floor */
    for (let X = -off + 250 * q - this.tw; X < W + this.tw; X += this.tw) { const g = c.createLinearGradient(0, 660 * q, 0, HH); g.addColorStop(0, dawn > .5 ? 'rgba(255,176,116,.34)' : 'rgba(132,98,255,.3)'); g.addColorStop(1, 'rgba(132,98,255,0)'); c.fillStyle = g; c.beginPath(); c.moveTo(X - 190 * q, 676 * q); c.lineTo(X + 190 * q, 676 * q); c.lineTo(X + 330 * q, HH); c.lineTo(X - 330 * q, HH); c.fill(); }
    c.restore();
  }
}
