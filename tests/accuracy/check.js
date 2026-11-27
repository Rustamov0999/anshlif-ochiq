// Точность определения минералов на зёрнах, отмеченных минералогом.
// node check.js <index.html> <папка с .bin> <truth.json>  -> печатает результат, выход 1, если верных меньше порога.
const fs = require('fs'), vm = require('vm'), path = require('path');
const [html, binDir, truthFile, minOk] = process.argv.slice(2);
const page = fs.readFileSync(html, 'utf8');
let src = [...page.matchAll(/<script>([\s\S]*?)<\/script>/g)].pop()[1];
const k = src.lastIndexOf('})();');
src = src.slice(0, k) + 'window.__t={countFinish,state,V};\n' + src.slice(k);
function El() { const t = { value: '', textContent: '', innerHTML: '', dataset: {}, style: {}, classList: { add() {}, remove() {}, toggle() {} }, checked: true };
  return new Proxy(t, { get(o, p) { if (p in o) return o[p]; if (p === 'getContext') return () => new Proxy({}, { get: (o2, q) => q === 'createImageData' ? (w, h) => ({ data: new Uint8ClampedArray(w * h * 4) }) : () => ({ data: new Uint8ClampedArray(4), width: 1 }) }); if (p === 'querySelectorAll') return () => []; return () => El(); }, set(o, p, v) { o[p] = v; return true; } }); }
const els = {};
const doc = { addEventListener() {}, getElementById(id) { if (!els[id]) { els[id] = El(); if (id === 'c-dep') els[id].value = 'porph'; if (id === 'c-gap') els[id].value = '3'; if (id === 'c-dl') els[id].value = '0'; } return els[id]; }, createElement: () => El(), querySelectorAll: () => [], querySelector: () => null, body: El() };
const ctx = { document: doc, console, performance: { now: () => 0 }, setTimeout, clearTimeout, localStorage: { getItem: () => null, setItem() {} }, TextEncoder, TextDecoder, Blob: class {}, URL: { createObjectURL() {} }, addEventListener() {}, innerHeight: 800, matchMedia: () => ({ matches: false }), Image: class {}, PointerEvent: class {}, requestAnimationFrame() {}, navigator: {}, MutationObserver: class { observe() {} disconnect() {} } };
console.log('загрузка скрипта…'); ctx.window = ctx; vm.createContext(ctx); vm.runInContext(src, ctx); console.log('скрипт загружен');
const T = ctx.__t, truth = JSON.parse(fs.readFileSync(truthFile, 'utf8'));
let ok = 0, tot = 0;
for (const t of truth.images) {
  const b = fs.readFileSync(path.join(binDir, t.f + '.bin')), n = b.readUInt32LE(4), r = JSON.parse(b.slice(8, 8 + n).toString());
  r.comp = new Int32Array(b.buffer.slice(b.byteOffset + 8 + n, b.byteOffset + 8 + n + 4 * r.w * r.h));
  T.V.kind = 'ppl'; T.state.ppl = { canvas: { width: r.w, height: r.h } }; T.state.xpl = null;
  T.countFinish(r);
  const s = r.w / t.w0;
  for (const [x, y, m] of t.pts) {
    const X = Math.round(x * s), Y = Math.round(y * s), RAD = m === 'ковеллин' ? 5 : 12; let id = -1;
    for (let rr = 0; rr <= RAD && id < 0; rr++) for (let dy = -rr; dy <= rr && id < 0; dy++) for (let dx = -rr; dx <= rr; dx++) { const q = r.comp[(Y + dy) * r.w + X + dx]; if (q >= 0 && !r.grains[q].del) { id = q; break; } }
    tot++; const g = id >= 0 ? r.grains[id] : null, good = g && g.group === m; if (good) ok++;
    console.log((good ? 'OK   ' : 'XATO ') + t.f + ': ' + m + ' -> ' + (g ? g.group + ' ' + Math.round(g.conf * 100) + '%' : 'topilmadi'));
  }
}
console.log('NATIJA ' + ok + '/' + tot);
process.exit(ok >= +(minOk || 15) ? 0 : 1);
