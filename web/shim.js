/* Anshlif — связь интерфейса с программой (Python-сервер на 127.0.0.1).
   Даёт странице то же, что она получает в claude.ai: window.claude.use("db" | "user" | "downloads"),
   плюс ядро подсчёта (window.ANSHLIF_BACKEND), библиотеку минералов и раздел «Библиотека». */
(function () {
  'use strict';
  var q = new URLSearchParams(location.search), T = q.get('t') || '';
  try { if (T) sessionStorage.setItem('anshlif_t', T); else T = sessionStorage.getItem('anshlif_t') || ''; } catch (e) { /* без памяти */ }
  var SMOKE = q.get('smoke') === '1';
  window.__errs = [];
  window.addEventListener('error', function (e) { window.__errs.push(String(e.message)); post('/api/log', 'JS: ' + e.message + ' @' + (e.filename || '') + ':' + (e.lineno || '')); });

  function api(path, o) {
    o = o || {}; o.headers = Object.assign({ 'X-Anshlif-Token': T }, o.headers || {});
    return fetch(path, o).then(function (r) {
      if (!r.ok) return r.text().then(function (t) { var m = t; try { m = JSON.parse(t).error || t; } catch (e) { /* текст */ } throw new Error(m || ('HTTP ' + r.status)); });
      return r;
    });
  }
  function post(path, body) { return api(path, { method: 'POST', body: body }).catch(function () {}); }

  // ---- сердцебиение: программа закрывается вместе с окном ----
  function ping() { api('/api/ping').catch(function () {}); }
  ping(); setInterval(ping, 5000);
  window.addEventListener('pagehide', function () { try { navigator.sendBeacon('/api/bye?t=' + encodeURIComponent(T)); } catch (e) { /* нет */ } });

  // ---- база (коллекции документов) ----
  var cache = {}, subs = {};
  function load(c, fresh) {
    if (!cache[c] || fresh) cache[c] = api('/api/db/' + c).then(function (r) { return r.json(); }).then(function (a) { var m = {}; a.forEach(function (d) { m[d.id] = d.data; }); return m; });
    return cache[c];
  }
  function emit(c) { load(c).then(function (m) { (subs[c] || []).forEach(function (s) { s.fire(m); }); }); }
  function clone(v) { return JSON.parse(JSON.stringify(v)); }
  function DocRef(c, id) { this.c = c; this.id = id; }
  DocRef.prototype.set = function (data) {
    var c = this.c, id = this.id, body = JSON.stringify(data);
    return api('/api/db/' + c + '/' + encodeURIComponent(id), { method: 'PUT', body: body, headers: { 'Content-Type': 'application/json' } })
      .then(function () { return load(c); }).then(function (m) { m[id] = JSON.parse(body); emit(c); });
  };
  DocRef.prototype.update = function (part) { var self = this; return load(this.c).then(function (m) { return self.set(Object.assign({}, m[self.id] || {}, part)); }); };
  DocRef.prototype.delete = function () {
    var c = this.c, id = this.id;
    return api('/api/db/' + c + '/' + encodeURIComponent(id), { method: 'DELETE' }).then(function () { return load(c); }).then(function (m) { delete m[id]; emit(c); });
  };
  DocRef.prototype.get = function () { var id = this.id; return load(this.c).then(function (m) { return { id: id, exists: id in m, data: function () { return m[id] ? clone(m[id]) : undefined; } }; }); };
  function Query(c) { this.c = c; this.ord = null; this.lim = 1e9; this.flt = []; }
  Query.prototype.orderBy = function (f, dir) { var x = this.copy(); x.ord = [f, dir === 'desc' ? -1 : 1]; return x; };
  Query.prototype.limit = function (n) { var x = this.copy(); x.lim = n; return x; };
  Query.prototype.where = function (f, op, v) { var x = this.copy(); x.flt.push([f, op, v]); return x; };
  Query.prototype.copy = function () { var x = new Query(this.c); x.ord = this.ord; x.lim = this.lim; x.flt = this.flt.slice(); return x; };
  Query.prototype.doc = function (id) { return new DocRef(this.c, id); };
  Query.prototype.snap = function (m) {
    var self = this, docs = Object.keys(m).map(function (id) { return { id: id, d: m[id] }; });
    self.flt.forEach(function (f) { docs = docs.filter(function (x) { var v = x.d && x.d[f[0]]; return f[1] === '==' ? v === f[2] : f[1] === '>' ? v > f[2] : f[1] === '<' ? v < f[2] : f[1] === '>=' ? v >= f[2] : f[1] === '<=' ? v <= f[2] : true; }); });
    if (self.ord) docs.sort(function (a, b) { var x = a.d && a.d[self.ord[0]], y = b.d && b.d[self.ord[0]]; return (x > y ? 1 : x < y ? -1 : 0) * self.ord[1]; });
    docs = docs.slice(0, self.lim).map(function (x) { return { id: x.id, data: function () { return clone(x.d); } }; });
    return { docs: docs, size: docs.length, empty: !docs.length, metadata: { fromCache: false } };
  };
  Query.prototype.get = function () { var self = this; return load(this.c).then(function (m) { return self.snap(m); }); };
  Query.prototype.onSnapshot = function (cb, err) {
    var self = this, s = { fire: function (m) { try { cb(self.snap(m)); } catch (e) { console.error(e); } } };
    (subs[self.c] = subs[self.c] || []).push(s);
    load(self.c).then(s.fire).catch(function (e) { if (err) err({ code: 'unavailable', message: String(e) }); });
    return function () { subs[self.c] = (subs[self.c] || []).filter(function (x) { return x !== s; }); };
  };
  var db = {
    collection: function (c) { return new Query(c); },
    doc: function (path) { var p = String(path).split('/'); return new DocRef(p[0], p[1]); }
  };
  var user = { can: function () { return Promise.resolve(true); }, id: function () { return Promise.resolve('local'); }, name: function () { return Promise.resolve(''); } };
  var downloads = {
    save: function (o) {
      var data = o.data, body = data instanceof Blob ? data : new Blob([data]);
      return api('/api/save?name=' + encodeURIComponent(o.filename || 'file'), { method: 'POST', body: body })
        .then(function (r) { return r.json(); })
        .then(function (j) { if (!j.ok) throw { code: j.declined ? 'declined' : 'unavailable', message: j.error || '' }; note('Сохранено: ' + j.path); return { status: 'saved', path: j.path }; });
    }
  };
  window.claude = { use: function (name) { return Promise.resolve({ db: db, user: user, downloads: downloads }[name] || null); } };

  function note(t) {
    var n = document.getElementById('an-toast');
    if (!n) { n = document.createElement('div'); n.id = 'an-toast'; n.setAttribute('role', 'status'); n.style.cssText = 'position:fixed;right:16px;bottom:16px;max-width:520px;padding:10px 14px;border-radius:10px;background:var(--fg);color:var(--bg);font-size:13px;box-shadow:0 8px 24px rgba(0,0,0,.25);z-index:99;overflow-wrap:anywhere'; document.body.append(n); }
    n.textContent = t; n.hidden = false; clearTimeout(n._t); n._t = setTimeout(function () { n.hidden = true; }, 6000);
  }

  // ---- ядро подсчёта программы (Python · OpenCV, отдельный процесс) ----
  function toBlob(c) { return new Promise(function (res, rej) { c.toBlob(function (b) { b ? res(b) : rej(new Error('PNG')); }, 'image/png'); }); }
  window.ANSHLIF_BACKEND = {
    count: function (src, opt, st, prog) {
      var useOrig = st && st.orig, t0 = performance.now(), tick = setInterval(function () { prog && prog('Считаю в ядре программы (Python · OpenCV)… ' + ((performance.now() - t0) / 1000).toFixed(0) + ' с', 50); }, 500);
      var body = useOrig ? Promise.resolve(st.orig) : toBlob(src);
      var qs = '?opt=' + encodeURIComponent(JSON.stringify(opt)) + (useOrig ? '&maxw=4000&maxpx=9000000' : '&w=' + src.width + '&h=' + src.height);
      return body.then(function (b) { return api('/api/count' + qs, { method: 'POST', body: b }); })
        .then(function (r) { return r.arrayBuffer(); })
        .then(function (buf) {
          var dv = new DataView(buf);
          if (String.fromCharCode(dv.getUint8(0), dv.getUint8(1), dv.getUint8(2), dv.getUint8(3)) !== 'ANS1') throw new Error('неверный ответ ядра');
          var n = dv.getUint32(4, true), r = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 8, n)));
          r.comp = new Int32Array(buf, 8 + n, r.w * r.h);
          r.ms = performance.now() - t0;
          if (useOrig && !st.full) st.full = src;
          return r;
        })
        .finally(function () { clearInterval(tick); });
    },
    decode: function (file) { return api('/api/decode', { method: 'POST', body: file }).then(function (r) { return r.blob(); }); }
  };

  // ---- библиотека минералов ----
  var LIB = null;
  window.anshlifApi = function (path, o) { return api(path, o); };
  window.anshlifReloadLibrary = function () { return loadLib(); };
  function loadLib() {
    return api('/api/library').then(function (r) { return r.json(); }).then(function (lib) {
      LIB = lib; if (window.anshlifApplyLibrary) window.anshlifApplyLibrary(lib); renderLib(); return lib;
    }).catch(function (e) { console.warn('библиотека', e); });
  }
  function el(t, cls, txt) { var e = document.createElement(t); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }
  function renderLib() {
    var box = document.getElementById('an-lib'); if (!box || !LIB) return;
    box.textContent = '';
    var TIPS = {
      B: 'Яркость минерала относительно халькопирита этого же снимка (халькопирит = 1). Используется при определении.',
      RG: 'Отношение красного канала к зелёному (R/G), делённое на R/G халькопирита этого же снимка. Используется при определении.',
      BG: 'Отношение синего канала к зелёному (B/G), делённое на B/G халькопирита этого же снимка. Используется при определении.',
      sB: 'Допуск по яркости (σ, в натуральных логарифмах): насколько яркость зерна может отличаться от эталона. Используется при определении.',
      an: 'Анизотропия в скрещённых николях (ln отношения XPL/PPL к пириту). Используется, только если загружен XPL того же поля.',
      density: 'Плотность, г/см³. На определение минерала НЕ влияет — только на пересчёт площади в массовые проценты и на химический состав пробы.'
    };
    var how = el('details', 'lib-how'); how.open = false;
    how.innerHTML = '<summary><b>Как это работает: параметры, формулы, что на что влияет</b> (нажмите, чтобы раскрыть)</summary>' +
      '<p><b>Обозначения.</b> <b>Ccp</b> — халькопирит CuFeS₂ (общепринятое сокращение; Py — пирит, Bn — борнит, Cv — ковеллин, Mo — молибденит). <b>R, G, B</b> — красный, зелёный и синий каналы снимка, переведённые в линейную яркость (без гамма-коррекции камеры). <b>Y = 0,2126·R + 0,7152·G + 0,0722·B</b> — яркость.</p>' +
      '<p><b>Как измеряется зерно.</b> Берётся более яркая половина пикселей зерна (края и трещины не искажают цвет), из неё вычитается фон кольца шириной 3 px вокруг зерна. Халькопирит снимка находится автоматически (жёлтые зёрна, отделённые от пирита по яркости); при неравномерном освещении кадр выравнивается по пириту и халькопириту.</p>' +
      '<p><b>Формулы.</b> Яркость (Ccp = 1) = Y<sub>зерна</sub> / Y<sub>Ccp</sub>; R/G (Ccp = 1) = (R/G)<sub>зерна</sub> / (R/G)<sub>Ccp</sub>; B/G (Ccp = 1) = (B/G)<sub>зерна</sub> / (B/G)<sub>Ccp</sub>. Деление на халькопирит того же снимка убирает влияние экспозиции, лампы и баланса белого.</p>' +
      '<p><b>Определение минерала.</b> Для каждого минерала считается расстояние d² = ((ln Ярк − ln Ярк<sub>м</sub>)/σ<sub>ярк</sub>)² + ((ln R/G − ln R/G<sub>м</sub>)/σ<sub>цв</sub>)² + ((ln B/G − ln B/G<sub>м</sub>)/σ<sub>цв</sub>)² + поправки за форму, неоднородность и анизотропию (если есть XPL). Вероятность ∝ доля минерала в выбранном типе руды × e<sup>−d²/2</sup> + 2 × вклад ваших меток. σ<sub>цв</sub> = 0,10 (×2 для мелких зёрен, ×3 для пересвеченных).</p>' +
      '<p><b>Откуда значения.</b> «BX51» — измерены по вашим снимкам Olympus BX51 (отмеченные экспертом зёрна). «UPM» — спектры отражения базы Мадридского политехнического университета (%R 450–650 нм), пересчитанные на каналы камеры моделью, подогнанной по тем же отмеченным зёрнам. «оценка» — приближение. Значения зависят от спектральной чувствительности камеры: с другой камерой или фильтром точность падает — тогда помогают метки (раздел «Обучение программы») или правка этой таблицы.</p>' +
      '<p><b>Что влияет на определение:</b> яркость, R/G, B/G, допуск σ, анизотропия. <b>Не влияет:</b> плотность (только массовые % и химический состав пробы), химический состав (только расчёт содержания элементов), формула, источник, описание (справка).</p>' +
      '<p><b>«Сохранить»</b> записывает строку в базу программы (папка data) и сразу пересчитывает открытый снимок. Ваши значения хранятся отдельно от исходной библиотеки: строка помечается звёздочкой, исходное значение показывается под полем, обновление программы их не затирает. <b>«Вернуть исходную библиотеку»</b> (два нажатия) восстанавливает поставочные значения; метки зёрен при этом сохраняются.</p>' +
      '<p><b>Совет.</b> Менять параметры распознавания стоит, только если вы уверены в значениях. Надёжнее отмечать зёрна: метка влияет на похожие зёрна, а правка таблицы — на описание минерала на всех снимках.</p>';
    box.append(how);
    var wrap = el('div'); wrap.style.overflowX = 'auto';
    var t = el('table', 'ctab libtab'); t.style.fontSize = '13px';
    var g0 = el('tr', 'lib-grp');
    [['', 3, ''], ['Параметры распознавания — влияют на определение', 5, 'g-rec'], ['Физические свойства и расчёт — на определение не влияют', 2, 'g-phys'], ['Справка', 2, 'g-ref'], ['', 1, '']].forEach(function (h) { var th = el('th', h[2], h[0]); th.colSpan = h[1]; g0.append(th); });
    t.append(g0);
    var hr = el('tr');
    [['', ''], ['Минерал', ''], ['Формула', ''], ['Яркость (Ccp = 1)', TIPS.B], ['R/G (Ccp = 1)', TIPS.RG], ['B/G (Ccp = 1)', TIPS.BG], ['Допуск яркости σ', TIPS.sB], ['Анизотропия XPL', TIPS.an],
     ['Плотность, г/см³', TIPS.density], ['Состав, мас. %', 'Содержание элементов по идеальной (или средней) формуле. Используется для расчёта химического состава пробы.'],
     ['Источник', 'BX51 — измерено по вашим снимкам; UPM — спектры отражения базы Мадридского политехнического университета, пересчитанные на камеру; оценка — приближение.'], ['Вид в отражённом свете', ''], ['', '']].forEach(function (h) {
      var th = el('th', null, h[0]); if (h[1]) { th.title = h[1]; th.style.cursor = 'help'; th.style.textDecoration = 'underline dotted'; } th.style.whiteSpace = 'normal'; hr.append(th);
    });
    t.append(hr);
    var LIB_DEF = {"пирит":{"B":2.4,"RG":0.82,"BG":1.45,"sB":0.35,"an":0,"density":5.0},"халькопирит":{"B":1,"RG":1,"BG":1,"sB":0.2,"an":0,"density":4.2},"борнит":{"B":0.34,"RG":1.08,"BG":1.33,"sB":0.25,"an":0.1,"density":5.1},"ковеллин":{"B":0.14,"RG":0.47,"BG":2.18,"sB":0.35,"an":0.9,"density":4.7},"халькозин":{"B":0.5,"RG":0.6,"BG":1.9,"sB":0.22,"an":0.1,"density":5.6},"дигенит":{"B":0.36,"RG":0.54,"BG":1.83,"sB":0.25,"an":0,"density":5.6},"молибденит":{"B":0.45,"RG":0.72,"BG":1.38,"sB":0.3,"an":0.75,"density":4.73},"сфалерит":{"B":0.2,"RG":0.67,"BG":1.87,"sB":0.2,"an":0.7,"density":4.0},"галенит":{"B":0.82,"RG":0.71,"BG":1.67,"sB":0.2,"an":0,"density":7.5},"магнетит":{"B":0.33,"RG":0.75,"BG":1.56,"sB":0.2,"an":0,"density":5.2},"гематит":{"B":0.61,"RG":0.75,"BG":1.57,"sB":0.2,"an":0.5,"density":5.3},"гётит":{"B":0.17,"RG":0.65,"BG":1.73,"sB":0.22,"an":0.5,"density":4.3},"гидроокислы Fe":{"B":0.14,"RG":0.75,"BG":1.6,"sB":0.3,"an":0.5,"density":3.6},"куприт":{"B":0.42,"RG":0.6,"BG":1.78,"sB":0.22,"an":0.6,"density":6.1},"арсенопирит":{"B":2.33,"RG":0.75,"BG":1.5,"sB":0.35,"an":0.7,"density":6.07},"энаргит":{"B":0.42,"RG":0.74,"BG":1.59,"sB":0.3,"an":0.7,"density":4.45},"блёклая руда":{"B":0.48,"RG":0.72,"BG":1.53,"sB":0.3,"an":0,"density":4.8},"золото":{"B":4.19,"RG":1.11,"BG":0.75,"sB":0.4,"an":0,"density":17.5},"медь самородная":{"B":3.39,"RG":1.31,"BG":1.22,"sB":0.4,"an":0,"density":8.9},"марказит":{"B":1.98,"RG":0.73,"BG":1.42,"sB":0.35,"an":0.7,"density":4.89},"пирротин":{"B":0.71,"RG":0.87,"BG":1.34,"sB":0.3,"an":0.7,"density":4.6},"ильменит":{"B":0.26,"RG":0.72,"BG":1.65,"sB":0.3,"an":0.3,"density":4.72},"рутил":{"B":0.35,"RG":0.71,"BG":1.65,"sB":0.3,"an":0.7,"density":4.23},"пентландит":{"B":1.44,"RG":0.86,"BG":1.31,"sB":0.3,"an":0,"density":4.8},"кубанит":{"B":0.71,"RG":0.84,"BG":1.27,"sB":0.3,"an":0.7,"density":4.7},"антимонит":{"B":0.63,"RG":0.73,"BG":1.6,"sB":0.3,"an":0.9,"density":4.63},"киноварь":{"B":0.4,"RG":0.72,"BG":1.67,"sB":0.3,"an":0.7,"density":8.1},"касситерит":{"B":0.14,"RG":0.71,"BG":1.59,"sB":0.3,"an":0.5,"density":6.95},"вольфрамит":{"B":0.19,"RG":0.73,"BG":1.57,"sB":0.3,"an":0.5,"density":7.3},"хромит":{"B":0.14,"RG":0.71,"BG":1.6,"sB":0.3,"an":0,"density":4.8},"никелин":{"B":1.75,"RG":0.99,"BG":1.26,"sB":0.3,"an":0.9,"density":7.8},"кобальтин":{"B":1.89,"RG":0.83,"BG":1.46,"sB":0.3,"an":0.2,"density":6.3},"лёллингит":{"B":2.41,"RG":0.73,"BG":1.56,"sB":0.3,"an":0.8,"density":7.4},"висмут самородный":{"B":3.37,"RG":0.83,"BG":1.43,"sB":0.3,"an":0.5,"density":9.8},"висмутин":{"B":0.9,"RG":0.71,"BG":1.57,"sB":0.3,"an":0.8,"density":6.8},"миллерит":{"B":2.43,"RG":0.86,"BG":1.23,"sB":0.3,"an":0.7,"density":5.4},"герсдорфит":{"B":0.93,"RG":0.73,"BG":1.58,"sB":0.3,"an":0,"density":5.9},"скуттерудит":{"B":2.42,"RG":0.72,"BG":1.55,"sB":0.3,"an":0,"density":6.5},"шеелит":{"B":0.12,"RG":0.71,"BG":1.57,"sB":0.3,"an":0,"density":6.1},"электрум":{"B":4.6,"RG":0.96,"BG":1.04,"sB":0.3,"an":0,"density":15.0}};
    LIB.minerals.forEach(function (m) {
      var tr = el('tr'), dot = el('span', 'dot'); dot.style.background = 'rgb(' + (m.color || [128, 128, 128]).join(',') + ')';
      var c0 = el('td'); c0.append(window.anshlifCrystal ? window.anshlifCrystal(m.name, 28) : dot); tr.append(c0, el('td', null, m.name + (m.user_modified ? ' *' : '')), el('td', null, m.formula || ''));
      var inp = {}, def = m['default'] || (m.user_modified && (LIB_DEF[m.k] || LIB_DEF[m.name])) || {};
      function cell(f, cls) {
        var td = el('td', cls), i = el('input'); i.type = 'number'; i.step = 'any'; i.min = f === 'an' ? '-5' : '0'; i.value = m[f] != null ? m[f] : ''; i.style.width = '5.2em'; i.style.padding = '4px 6px';
        i.setAttribute('aria-label', m.name + ' ' + f); i.title = TIPS[f]; inp[f] = i; td.append(i);
        if (def[f] != null && def[f] !== m[f]) { var o = el('div', 'lib-orig', 'исходное: ' + String(def[f]).replace('.', ',')); td.append(o); }
        tr.append(td);
      }
      ['B', 'RG', 'BG', 'sB', 'an'].forEach(function (f) { cell(f, 'g-rec'); });
      cell('density', 'g-phys');
      var el0 = m.el || {}, comp = Object.keys(el0).sort(function (p, q) { return el0[q] - el0[p]; }).map(function (k) { return k + ' ' + (el0[k] * 100).toFixed(1).replace('.', ','); }).join('; ');
      var tc = el('td', 'g-phys lib-comp', comp || '—'); tr.append(tc);
      tr.append(el('td', 'g-ref', m.src || ''));
      var lk = el('td', 'g-ref', (m.look || '') + (m.tell ? ' ' + m.tell : '')); lk.style.whiteSpace = 'normal'; lk.style.minWidth = '260px'; lk.style.textAlign = 'left'; tr.append(lk);
      var bt = el('button', null, 'Сохранить'); bt.type = 'button'; bt.style.padding = '4px 10px';
      bt.addEventListener('click', function () {
        var ch = {}; Object.keys(inp).forEach(function (f) { var v = parseFloat(inp[f].value); if (isFinite(v)) ch[f] = v; });
        api('/api/library/' + encodeURIComponent(m.k), { method: 'PUT', body: JSON.stringify(ch) }).then(function () { note('Библиотека: ' + m.name + ' сохранён'); return loadLib(); })
          .catch(function (e) { note('Не сохранено: ' + e.message); });
      });
      var tdb = el('td'); tdb.append(bt); tr.append(tdb);
      t.append(tr);
    });
    wrap.append(t); box.append(wrap);
  }
  function buildLibSection() {
    var main = document.querySelector('main.wrap'); if (!main || document.getElementById('libsec')) return;
    var s = el('section', 'step'); s.id = 'libsec';
    var h = el('div', 'step-h'), n = el('span', 'step-n', '4'), h2 = el('h2', null, 'Библиотека минералов и данные программы'); h.append(n, h2);
    var p = el('p', 'lede', 'Значения цвета даны относительно халькопирита того же снимка. Изменённые записи отмечены звёздочкой и не перезаписываются обновлением программы. Метки зёрен (эталоны), образцы и библиотека хранятся в собственной базе программы.');
    var info = el('p', 'note'); info.id = 'an-info';
    var row = el('div', 'row');
    var b1 = el('button', null, 'Открыть папку данных'); b1.type = 'button'; b1.addEventListener('click', function () { post('/api/open-data'); });
    var b2 = el('button', null, 'Вернуть исходную библиотеку'); b2.type = 'button';
    b2.addEventListener('click', function () { if (!b2.dataset.arm) { b2.dataset.arm = 1; b2.textContent = 'Точно вернуть?'; setTimeout(function () { delete b2.dataset.arm; b2.textContent = 'Вернуть исходную библиотеку'; }, 4000); return; } api('/api/library-reset', { method: 'POST' }).then(loadLib); delete b2.dataset.arm; b2.textContent = 'Вернуть исходную библиотеку'; });
    row.append(b1, b2);
    var box = el('div'); box.id = 'an-lib';
    s.append(h, p, info, row, box);
    main.append(s);
    api('/api/info').then(function (r) { return r.json(); }).then(function (i) {
      var c = i.counts || {};
      // запуск прямо из архива или временной папки: всё, что программа запомнит (метки, склейки), пропадёт после закрытия
      var dp = String(i.data || '');
      if (/\\Temp\\|Rar\$|7z[A-Z0-9]{4}|\.zip\\|\\Temporary Internet Files\\|\\INetCache\\/i.test(dp) && !document.getElementById('an-tmpwarn')) {
        var w = el('div'); w.id = 'an-tmpwarn';
        w.style.cssText = 'position:fixed;left:50%;top:12px;transform:translateX(-50%);z-index:9999;max-width:760px;background:#7a1d12;color:#fff;padding:12px 16px;border-radius:12px;box-shadow:0 8px 30px rgba(0,0,0,.35);font-size:14px;line-height:1.45';
        w.innerHTML = '<b>Программа запущена из архива или временной папки.</b> Метки минералов и склейки зёрен сохраняются в <code style="color:#ffd9a0">' + dp.replace(/[<>&]/g, '') + '</code> и пропадут после закрытия программы. Распакуйте архив целиком (правой кнопкой → «Извлечь всё…») в постоянную папку, например «Документы», и запускайте Anshlif.exe оттуда. <button type="button" style="margin-left:8px">Понятно</button>';
        w.querySelector('button').addEventListener('click', function () { w.remove(); });
        document.body.append(w);
      }
      info.textContent = 'Версия ' + i.version + ' · база: ' + i.db + ' (' + i.db_mb + ' МБ) · образцов: ' + (c.samples || 0) + ' · эталонов: ' + (c.refs || 0) + ' · Python ' + i.python;
      var v = document.getElementById('app-ver'); if (v) v.textContent = i.version; var av = document.getElementById('aboutVer'); if (av) av.textContent = i.version + ' · Python ' + i.python;
    }).catch(function () {});
  }

  // ---- самопроверка (CI): демо-образец -> подсчёт ядром программы -> ответ серверу ----
  function smoke() {
    var t0 = Date.now(), clicked = false;
    var iv = setInterval(function () {
      try {
        if (!clicked && document.getElementById('demo')) { document.getElementById('demo').click(); clicked = true; }
        var r = window.anshlifState && window.anshlifState();
        var ok = r && r.engine === 'python' && r.grains && r.grains.length >= 1 && document.querySelector('#c-out .ckpi') && document.getElementById('an-lib') && document.getElementById('an-lib').children.length;
        if (ok || Date.now() - t0 > 90000) {
          clearInterval(iv);
          var res = ok && !window.__errs.length ? 'True' : 'FAIL engine=' + (r && r.engine) + ' grains=' + (r && r.grains && r.grains.length) + ' errs=' + JSON.stringify(window.__errs).slice(0, 300);
          post('/api/smoke', res);
        }
      } catch (e) { window.__errs.push(String(e)); }
    }, 700);
  }

  document.addEventListener('DOMContentLoaded', function () {
    buildLibSection(); loadLib();
    if (SMOKE) smoke();
  });
})();
