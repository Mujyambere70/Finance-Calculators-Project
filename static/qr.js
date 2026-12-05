/* CalcWise QR code maker (version 1.3): live preview, downloads in 4 formats, logo, saving */
(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const csrf = $('meta[name=csrf-token]').content;
  const T = (window.CW && window.CW.T) || (s => s);
  const form = $('#qrForm');
  if (!form) return;
  const category = form.dataset.category;
  let logo = '', timer = null, counted = false, lastOk = false;

  const toast = m => { const t = $('#toast'); t.textContent = m; t.classList.add('show'); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove('show'), 2400); };

  // ---------------------------------------------------------------- find a kind in the list
  const find = $('#qrFind');
  find && find.addEventListener('input', () => {
    const q = find.value.trim().toLowerCase();
    $$('.qr-group').forEach(g => {
      let any = false;
      $$('a', g).forEach(a => { const ok = !q || a.dataset.name.includes(q); a.hidden = !ok; any = any || ok; });
      g.hidden = !any;
    });
  });

  // ---------------------------------------------------------------- read the form
  function body(extra = {}) {
    const data = {}, style = {};
    $$('.qr-fields [name]', form).forEach(el => {
      const inStyle = !!el.closest('.qr-style');
      const v = el.type === 'checkbox' ? (el.checked ? '1' : '') : el.value;
      (inStyle ? style : data)[el.name] = v;
    });
    if ($('#s_samefinder').checked) style.finder = '';
    return Object.assign({ category, data, style, logo }, extra);
  }

  function showErrors(field, msg) {
    $$('.field', form).forEach(f => { f.classList.remove('bad'); const e = $('.err', f); if (e) e.textContent = ''; });
    if (!msg) return;
    const f = $(`.field[data-field="${field}"]`, form);
    if (f) { f.classList.add('bad'); $('.err', f).textContent = msg; }
    else { $('#qrWait').hidden = false; $('#qrWait').textContent = msg; }
  }

  function setReady(ok) {
    lastOk = ok;
    $$('.qr-dl button').forEach(b => { b.disabled = !ok; });
    $('#qrSave button').disabled = !ok;
  }

  async function preview() {
    const r = await fetch('/api/qr/preview', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify(body({ count: counted ? 0 : 1 })) });
    const d = await r.json().catch(() => ({ error: T('Server error.') }));
    if (!r.ok) {
      showErrors(d.field, d.error); setReady(false);
      $('#qrImg').hidden = true; $('#qrInfo').textContent = '';
      return;
    }
    counted = true;
    showErrors();
    $('#qrImg').src = d.png; $('#qrImg').hidden = false; $('#qrWait').hidden = true;
    $('#qrText').textContent = d.text;
    $('#qrInfo').textContent = T('Version {0} · {1} × {1} dots · {2} characters · correction {3}', d.version, d.modules, d.characters, String(d.error).toUpperCase());
    setReady(true);
  }
  const later = () => { clearTimeout(timer); timer = setTimeout(preview, 300); };
  form.addEventListener('input', later);
  form.addEventListener('change', later);
  form.addEventListener('submit', e => { e.preventDefault(); preview(); });
  $('#s_samefinder').addEventListener('change', later);

  // ---------------------------------------------------------------- logo
  const logoIn = $('#qrLogo'), logoOff = $('#qrLogoOff');
  logoIn.addEventListener('change', () => {
    const f = logoIn.files[0];
    if (!f) return;
    if (f.size > 300000) { toast(T('The logo is too big (300 KB at most).')); logoIn.value = ''; return; }
    const rd = new FileReader();
    rd.onload = () => { logo = rd.result; logoOff.hidden = false; preview(); };
    rd.readAsDataURL(f);
  });
  logoOff.addEventListener('click', () => { logo = ''; logoIn.value = ''; logoOff.hidden = true; preview(); });

  // ---------------------------------------------------------------- downloads
  $$('.qr-dl button').forEach(b => b.addEventListener('click', async () => {
    if (!lastOk) return;
    const r = await fetch('/api/qr/download', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify(body({ format: b.dataset.fmt })) });
    if (!r.ok) { const d = await r.json().catch(() => ({})); toast(d.error || T('Server error.')); return; }
    const blob = await r.blob();
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = ($('#qrName').value.trim() || 'qr_' + category).replace(/[^\w.-]+/g, '_') + '.' + b.dataset.fmt;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  }));

  // ---------------------------------------------------------------- save
  $('#qrSave').addEventListener('submit', async e => {
    e.preventDefault();
    const r = await fetch('/api/qr/save', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify(body({ name: $('#qrName').value })) });
    const d = await r.json().catch(() => ({ error: T('Server error.') }));
    if (!r.ok) { toast(d.error); return; }
    toast(T('Saved. Find it under "My saved QR codes".'));
    setTimeout(() => location.reload(), 900);
  });

  preview();
})();
