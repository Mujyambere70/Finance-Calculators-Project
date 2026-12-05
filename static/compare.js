/* CalcWise 1.2 - compare two plans of the same calculator (POST /api/compare/<kind>). */
(() => {
  const { $, $$, T, csrf, fmtMoney, fmtDate, raw, prettify, toast } = window.CW;
  const box = $('#compare'); if (!box) return;
  const kind = box.dataset.kind, LABELS = JSON.parse(box.dataset.labels);
  const forms = { a: $('.cmp-form.a'), b: $('.cmp-form.b') };
  const read = f => Object.fromEntries([...new FormData(f)].map(([k, v]) => [k, f.elements[k]?.classList?.contains('money-input') ? raw(v) : v]));
  const show = (v, t) => v === null || v === undefined ? '—' : t === 'm' ? fmtMoney(v) : t === '%' ? (+v).toFixed(2) + ' %'
    : t === 'd' ? fmtDate(v) : t === 'x' ? '×' + v : (+v).toLocaleString();
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const conditions = () => $$('[data-show-if]', box).forEach(el => {
    const [name, val] = el.dataset.showIf.split('='); el.hidden = el.closest('form').elements[name].value !== val;
  });
  let timer, seq = 0, first = true;
  const schedule = () => { clearTimeout(timer); timer = setTimeout(run, 300); };
  async function run() {
    const my = ++seq;
    $$('.field', box).forEach(f => f.classList.remove('bad'));
    const r = await fetch(`/api/compare/${kind}`, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, 'X-Count': first ? '1' : '0' },
      body: JSON.stringify({ a: read(forms.a), b: read(forms.b) }) }).catch(() => null);
    first = false;
    if (!r || my !== seq) return;
    const d = await r.json();
    if (!r.ok) {
      Object.entries(d.errors || {}).forEach(([k, msg]) => { const f = $(`.field[data-field="${k}"]`, box); if (f) { f.classList.add('bad'); $('.err', f).textContent = msg; } });
      return;
    }
    const rows = d.rows.filter(x => LABELS[x.key]);
    let wa = 0, wb = 0;
    $('#cmpTable').innerHTML = `<thead><tr><th scope="col">${esc(T('Result'))}</th><th scope="col" class="num">${esc(T('Plan A'))}</th><th scope="col" class="num">${esc(T('Plan B'))}</th><th scope="col" class="num">${esc(T('B − A'))}</th></tr></thead><tbody>` +
      rows.map(x => {
        const [label, t] = LABELS[x.key];
        if (x.better === 'a') wa++; if (x.better === 'b') wb++;
        const diff = t === 'd' ? '' : (x.diff > 0 ? '+' : '') + show(x.diff, t === 'x' ? 'n' : t);
        return `<tr><td>${esc(T(label))}</td><td class="num ${x.better === 'a' ? 'win' : ''}">${esc(show(x.a, t))}</td>` +
          `<td class="num ${x.better === 'b' ? 'win' : ''}">${esc(show(x.b, t))}</td><td class="num">${esc(x.diff ? diff : '=')}</td></tr>`;
      }).join('') + '</tbody>';
    $('#cmpVerdict').textContent = wa === wb ? T('The two plans are equal on most numbers.')
      : T('Plan {0} is better on {1} of {2} numbers (green).', wa > wb ? 'A' : 'B', Math.max(wa, wb), rows.length);
  }
  Object.values(forms).forEach(f => {
    f.addEventListener('input', schedule);
    f.addEventListener('change', () => { conditions(); schedule(); });
    f.addEventListener('submit', e => { e.preventDefault(); run(); });
    $$('.money-input', f).forEach(i => { i.addEventListener('focus', () => { i.value = raw(i.value); }); i.addEventListener('blur', () => prettify(i)); prettify(i); });
  });
  document.addEventListener('cw:currency', run);
  $('#cmpShare').addEventListener('click', async () => {
    const q = new URLSearchParams();
    Object.entries(read(forms.a)).forEach(([k, v]) => q.set('a_' + k, v));
    Object.entries(read(forms.b)).forEach(([k, v]) => q.set('b_' + k, v));
    const url = location.origin + location.pathname + '?' + q;
    try { await navigator.clipboard.writeText(url); toast(T('Share link copied.')); } catch (e) { prompt(T('Copy this link:'), url); }
  });
  conditions(); run();
})();
