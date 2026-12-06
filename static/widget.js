/* CalcWise widget (version 1.5): a calculator inside any website, without a frame.

   <div data-calcwise="loan" data-lang="en" data-currency="RWF" data-accent="#0d9488" data-theme="light"
        data-fields="amount,rate,months"></div>
   <script src="https://calcwise.fly.dev/widget.js" async></script>

   The calculator lives in a Shadow DOM, so the styles of the website and of the widget do not mix. It uses the public
   API (/api/v1) of CalcWise; no cookie is set and nothing about the visitor is kept.
   data-mode="frame" puts the full calculator (/embed/...) in a frame that grows with its content instead. */
(() => {
  const me = document.currentScript || [...document.querySelectorAll('script[src*="widget.js"]')].pop();
  const BASE = me ? new URL(me.src, location.href).origin : 'https://calcwise.fly.dev';
  const lists = {};
  const okColor = c => /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.test(c || '') ? c : null;
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function list(lang) {
    lists[lang] = lists[lang] || fetch(`${BASE}/api/v1/calculators?lang=${lang}`).then(r => r.json());
    return lists[lang];
  }

  function frame(el, kind) {
    const q = new URLSearchParams();
    for (const k of ['accent', 'bg', 'card', 'text']) { const c = okColor(el.dataset[k]); if (c) q.set(k, c.slice(1)); }
    if (el.dataset.theme === 'dark') q.set('theme', 'dark');
    if (el.dataset.font) q.set('font', el.dataset.font);
    const f = document.createElement('iframe');
    f.src = `${BASE}/embed/${encodeURIComponent(kind)}?${q}`;
    f.title = el.dataset.title || 'CalcWise calculator';
    f.loading = 'lazy';
    f.style.cssText = 'width:100%;border:0;min-height:520px;display:block';
    window.addEventListener('message', e => {
      if (e.origin === BASE && e.source === f.contentWindow && e.data && e.data.calcwise === 'height') f.style.height = e.data.height + 'px';
    });
    el.replaceChildren(f);
  }

  const STYLE = `
    :host { all: initial; display: block; font: 15px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
    .w { --a: #0d9488; --bg: #fff; --ink: #0f172a; --mut: #5f6b7c; --line: #e2e8f0; --soft: #f1f5f9;
         background: var(--bg); color: var(--ink); border: 1px solid var(--line); border-radius: 14px; padding: 18px; max-width: 640px; }
    .w.dark { --bg: #0f172a; --ink: #e2e8f0; --mut: #94a3b8; --line: #1e293b; --soft: #1e293b; }
    h3 { margin: 0 0 12px; font-size: 18px; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 10px 14px; }
    label { display: block; font-size: 13px; color: var(--mut); margin-bottom: 4px; }
    input, select, textarea { width: 100%; box-sizing: border-box; padding: 9px 10px; border: 1px solid var(--line); border-radius: 10px;
      background: var(--bg); color: var(--ink); font: inherit; }
    input:focus, select:focus, textarea:focus { outline: 2px solid var(--a); outline-offset: 1px; }
    .bad input, .bad select { border-color: #c81e1e; } .err { color: #c81e1e; font-size: 12px; min-height: 0; }
    .res { margin-top: 16px; padding: 14px; border-radius: 12px; background: var(--soft); }
    .res p { margin: 0 0 10px; } .nums { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 10px; }
    .nums small { display: block; color: var(--mut); font-size: 12px; } .nums b { font-size: 17px; }
    .nums div:first-child b { color: var(--a); font-size: 21px; }
    .foot { margin-top: 10px; font-size: 12px; color: var(--mut); } .foot a { color: var(--a); }`;

  function money(v, cur, lang) {
    try { return new Intl.NumberFormat(lang, { style: 'currency', currency: cur, maximumFractionDigits: 0 }).format(v); }
    catch (e) { return Math.round(v).toLocaleString(lang) + ' ' + cur; }
  }
  function show(v, unit, cur, lang) {
    if (v === null || v === undefined || typeof v === 'object') return '';
    if (unit === 'm') return money(+v, cur, lang);
    if (unit === '%') return (+v).toLocaleString(lang, { maximumFractionDigits: 2 }) + ' %';
    if (unit === 'x') return (+v).toLocaleString(lang, { maximumFractionDigits: 2 }) + '×';
    return typeof v === 'number' ? v.toLocaleString(lang) : String(v);
  }

  async function inline(el, kind) {
    const lang = ['en', 'ru', 'fr'].includes(el.dataset.lang) ? el.dataset.lang : 'en';
    const cur = /^[A-Z]{3}$/.test(el.dataset.currency || '') ? el.dataset.currency : 'USD';
    const root = el.shadowRoot || el.attachShadow({ mode: 'open' });
    let data;
    try { data = await list(lang); } catch (e) { root.innerHTML = '<p>CalcWise is not reachable right now.</p>'; return; }
    const c = (data.calculators || []).find(x => x.kind === kind);
    if (!c) { root.innerHTML = '<p>Unknown CalcWise calculator.</p>'; return; }
    const only = (el.dataset.fields || '').split(',').map(s => s.trim()).filter(Boolean);
    const fields = c.fields.filter(f => f.type !== 'hidden' && (!only.length || only.includes(f.name)));
    const hidden = c.fields.filter(f => !fields.includes(f) && f.default !== undefined);
    const accent = okColor(el.dataset.accent) || c.color || '#0d9488';
    root.innerHTML = `<style>${STYLE}</style><div class="w${el.dataset.theme === 'dark' ? ' dark' : ''}" style="--a:${accent}">
      <h3>${esc(c.title)}</h3><form class="grid" novalidate>${fields.map(f => {
        const id = 'cw-' + f.name;
        let input;
        if (f.options) input = `<select id="${id}" name="${esc(f.name)}">${f.options.map((o, i) =>
          `<option value="${esc(o)}"${o == f.default ? ' selected' : ''}>${esc((f.option_labels || [])[i] || o)}</option>`).join('')}</select>`;
        else if (f.type === 'textarea') input = `<textarea id="${id}" name="${esc(f.name)}" rows="3">${esc(f.default)}</textarea>`;
        else input = `<input id="${id}" name="${esc(f.name)}" value="${esc(f.default)}" inputmode="${f.type === 'month' ? 'text' : 'decimal'}"${f.type === 'month' ? ' type="month"' : ''}>`;
        return `<div data-f="${esc(f.name)}"><label for="${id}">${esc(f.label)}</label>${input}<div class="err"></div></div>`;
      }).join('')}</form><div class="res" aria-live="polite"></div>
      <div class="foot"><a href="${BASE}/calculator/${encodeURIComponent(kind)}" target="_blank" rel="noopener">${esc(c.title)} · CalcWise ↗</a></div></div>`;
    const form = root.querySelector('form'), res = root.querySelector('.res');
    let timer, seq = 0;
    async function calc() {
      const body = {};
      hidden.forEach(f => { body[f.name] = f.default; });
      new FormData(form).forEach((v, k) => { body[k] = v; });
      const my = ++seq;
      let r;
      try { r = await fetch(`${BASE}/api/v1/calc/${encodeURIComponent(kind)}?lang=${lang}`, { method: 'POST',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); } catch (e) { return; }
      if (my !== seq) return;
      const out = await r.json().catch(() => ({}));
      root.querySelectorAll('[data-f]').forEach(d => { d.classList.remove('bad'); d.querySelector('.err').textContent = ''; });
      if (!r.ok) {
        for (const [k, m] of Object.entries(out.errors || {})) {
          const d = root.querySelector(`[data-f="${window.CSS && CSS.escape ? CSS.escape(k) : k}"]`);
          if (d) { d.classList.add('bad'); d.querySelector('.err').textContent = m; }
        }
        res.style.opacity = .5;
        return;
      }
      res.style.opacity = 1;
      const s = out.summary || {};
      // a sentence can also name an input (e.g. {months}): then the value typed in the form is shown
      const sentence = (out.sentence || '').replace(/\{(\w+)\}/g, (_, k) => k in s ? show(s[k], (data.labels[k] || [])[1], cur, lang)
        : (body[k] !== undefined ? Number(String(body[k]).replace(/[ ,]/g, '')).toLocaleString(lang) : ''));
      const nums = Object.keys(s).filter(k => data.labels[k] && s[k] !== null && typeof s[k] !== 'object' && typeof s[k] !== 'boolean').slice(0, 4);
      res.innerHTML = `<p>${esc(sentence)}</p><div class="nums">${nums.map(k =>
        `<div><small>${esc(data.labels[k][0])}</small><b>${esc(show(s[k], data.labels[k][1], cur, lang))}</b></div>`).join('')}</div>`;
    }
    form.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(calc, 300); });
    form.addEventListener('submit', e => e.preventDefault());
    calc();
  }

  function start() {
    document.querySelectorAll('[data-calcwise]:not([data-cw-done])').forEach(el => {
      el.setAttribute('data-cw-done', '1');
      const kind = el.dataset.calcwise;
      if (!/^[a-z0-9-]{2,40}$/.test(kind || '')) return;
      (el.dataset.mode === 'frame' ? frame : inline)(el, kind);
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
  window.CalcWiseWidgets = { start };
})();
