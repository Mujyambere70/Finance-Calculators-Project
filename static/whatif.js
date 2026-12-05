/* CalcWise "What if?" (version 1.3): one value changes in 13 steps, the answer is drawn as a line */
(() => {
  const { $, $$, T, csrf, fmtMoney } = window.CW;
  const form = $('#wiForm');
  if (!form) return;
  const kind = form.dataset.kind, SUMMARY = JSON.parse(form.dataset.summary);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  let points = [];

  function guessRange() {
    const opt = $('#wiField').selectedOptions[0];
    const now = parseFloat(String($('#wv_' + opt.value).value).replace(/,/g, '')) || 0;
    const whole = /years|term|months|age/.test(opt.value);
    let lo = now * 0.5, hi = now * 1.5;
    if (now === 0) { lo = 0; hi = 10; }
    if (whole) { lo = Math.max(1, Math.round(lo)); hi = Math.max(lo + 2, Math.round(hi)); }
    $('#wiFrom').value = +lo.toFixed(2); $('#wiTo').value = +hi.toFixed(2);
  }
  $('#wiField').addEventListener('change', () => { guessRange(); run(); });
  guessRange();

  const fmt = (key, v) => {
    const t = (SUMMARY[key] || [key, 'n'])[1];
    if (t === 'm') return fmtMoney(v, 0);
    if (t === '%') return (+v).toFixed(2) + ' %';
    if (t === 'x') return (+v).toFixed(2) + '×';
    return new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 }).format(v);
  };

  function draw() {
    const key = $('#wiOut').value;
    if (!points.length || !key) return;
    const xs = points.map(p => p.x), ys = points.map(p => p.summary[key] ?? 0);
    const W = 640, H = 300, L = 70, R = 16, Tp = 16, B = 40;
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(0, ...ys), y1 = Math.max(...ys) || 1;
    const X = x => L + (x - x0) / ((x1 - x0) || 1) * (W - L - R), Y = y => H - B - (y - y0) / ((y1 - y0) || 1) * (H - Tp - B);
    const now = parseFloat($('#wv_' + $('#wiField').value).value.replace(/,/g, ''));
    let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(T((SUMMARY[key] || [key])[0]))}">`;
    for (let i = 0; i <= 4; i++) {
      const v = y0 + (y1 - y0) * i / 4;
      svg += `<line class="grid" x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" stroke="#e2e8f0"/><text x="${L - 6}" y="${Y(v) + 4}" text-anchor="end">${esc(fmt(key, v))}</text>`;
    }
    const num = v => new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 }).format(v);
    xs.forEach((x, i) => { if (i % 3 === 0 || i === xs.length - 1) svg += `<text x="${X(x)}" y="${H - 14}" text-anchor="middle">${esc(num(x))}</text>`; });
    svg += `<polyline class="ln" points="${xs.map((x, i) => X(x) + ',' + Y(ys[i])).join(' ')}"/>`;
    xs.forEach((x, i) => { svg += `<circle class="pt ${Math.abs(x - now) < 1e-9 ? 'now' : ''}" cx="${X(x)}" cy="${Y(ys[i])}" r="4"><title>${esc(+x.toFixed(2))}: ${esc(fmt(key, ys[i]))}</title></circle>`; });
    $('#wiChart').innerHTML = svg + '</svg>';
    $('#wiTitle').textContent = T((SUMMARY[key] || [key])[0]);
    const fl = $('#wiField').selectedOptions[0].textContent;
    $('#wiTable thead').innerHTML = `<tr><th scope="col">${esc(fl)}</th><th scope="col">${esc(T((SUMMARY[key] || [key])[0]))}</th></tr>`;
    $('#wiTable tbody').innerHTML = points.map((p, i) => `<tr><td>${esc(num(p.x))}</td><td class="num">${esc(fmt(key, ys[i]))}</td></tr>`).join('');
  }
  $('#wiOut').addEventListener('change', draw);
  document.addEventListener('cw:currency', draw);

  async function run() {
    $$('.field', form).forEach(f => f.classList.remove('bad'));
    const inputs = {};
    $$('[data-input]', form).forEach(el => { inputs[el.name] = el.value; });
    const r = await fetch('/api/whatif/' + kind, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify({ field: $('#wiField').value, from: $('#wiFrom').value.replace(/,/g, ''), to: $('#wiTo').value.replace(/,/g, ''), inputs }) });
    const d = await r.json().catch(() => ({ error: T('Server error.') }));
    if (!r.ok) {
      Object.entries(d.errors || {}).forEach(([k, m]) => { const f = $('#wi' + k[0].toUpperCase() + k.slice(1)).closest('.field'); f.classList.add('bad'); $('.err', f).textContent = m; });
      if (d.error) $('#wiChart').innerHTML = `<p class="alert">${esc(d.error)}</p>`;
      return;
    }
    points = d.points;
    const keys = Object.keys(points[0].summary).filter(k => SUMMARY[k]);
    const keep = $('#wiOut').value || form.dataset.main;
    $('#wiOut').innerHTML = keys.map(k => `<option value="${k}">${esc(T(SUMMARY[k][0]))}</option>`).join('');
    if (keys.includes(keep)) $('#wiOut').value = keep;
    draw();
  }
  form.addEventListener('submit', e => { e.preventDefault(); run(); });
  run();
})();
