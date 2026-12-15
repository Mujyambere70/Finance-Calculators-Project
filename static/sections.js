/* CalcWise 1.6 - finding a service (home and "All services") and the main menu. */
(function () {
  'use strict';
  const T = window.T || (s => s);
  const norm = s => (s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');
  const words = q => norm(q).split(/\s+/).filter(Boolean);
  const hit = (hay, ws) => ws.every(w => hay.includes(w));

  // ---------------------------------------------------------- one menu open at a time; Escape or a click outside closes it
  const drops = [...document.querySelectorAll('.nav details.drop, details.lang-drop')];
  drops.forEach(d => d.addEventListener('toggle', () => { if (d.open) drops.forEach(o => { if (o !== d) o.open = false; }); }));
  document.addEventListener('click', e => drops.forEach(d => { if (d.open && !d.contains(e.target)) d.open = false; }));
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') drops.forEach(d => { if (d.open) { d.open = false; d.querySelector('summary').focus(); } });
  });

  // ---------------------------------------------------------- home: results under the search box
  const form = document.querySelector('[data-find]');
  const dataEl = document.getElementById('svcData');
  if (form && dataEl) {
    let data = [];
    try { data = JSON.parse(dataEl.textContent); } catch (e) { data = []; }
    data.forEach(d => { d.hay = norm([d.t, d.x, d.w, d.s].join(' ')); });
    const input = form.querySelector('[data-find-input]'), box = form.querySelector('[data-find-results]');
    let active = -1;
    const render = () => {
      const ws = words(input.value);
      box.innerHTML = '';
      active = -1;
      if (!ws.length) { box.hidden = true; return; }
      const found = data.filter(d => hit(d.hay, ws)).slice(0, 8);
      if (!found.length) {
        const p = document.createElement('p'); p.textContent = T('Nothing found. Try another word, or open a section.'); box.appendChild(p);
      }
      found.forEach(d => {
        const a = document.createElement('a'); a.href = d.u;
        const ic = document.createElement('span'); ic.className = 'fr-ic'; ic.style.setProperty('--sc', d.c); ic.textContent = d.i; ic.setAttribute('aria-hidden', 'true');
        const tx = document.createElement('span'); const b = document.createElement('b'); b.textContent = d.t;
        const sm = document.createElement('small'); sm.textContent = d.s + ' · ' + d.x; tx.append(b, sm);
        a.append(ic, tx); box.appendChild(a);
      });
      box.hidden = false;
    };
    input.addEventListener('input', render);
    input.addEventListener('keydown', e => {
      const links = [...box.querySelectorAll('a')];
      if (!links.length) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        active = (active + (e.key === 'ArrowDown' ? 1 : -1) + links.length) % links.length;
        links.forEach((l, i) => l.classList.toggle('active', i === active));
      } else if (e.key === 'Enter' && active >= 0) {
        e.preventDefault(); location.href = links[active].href;
      }
    });
    document.addEventListener('click', e => { if (!form.contains(e.target)) box.hidden = true; });
  }

  // ---------------------------------------------------------- all services: filter the cards while typing
  const filter = document.querySelector('[data-filter]');
  if (filter) {
    const input = filter.querySelector('[data-filter-input]');
    const cards = [...document.querySelectorAll('[data-svc]')];
    cards.forEach(c => { c.hay = norm(c.textContent + ' ' + (c.dataset.words || '') + ' ' + c.closest('[data-sec]').querySelector('h2').textContent); });
    const none = document.querySelector('[data-none]');
    const apply = () => {
      const ws = words(input.value);
      let shown = 0;
      cards.forEach(c => { c.hidden = ws.length > 0 && !hit(c.hay, ws); if (!c.hidden) shown++; });
      document.querySelectorAll('[data-sec]').forEach(s => { s.hidden = ![...s.querySelectorAll('[data-svc]')].some(c => !c.hidden); });
      if (none) none.hidden = shown > 0;
    };
    input.addEventListener('input', apply);
    filter.addEventListener('submit', e => { e.preventDefault(); apply(); });
    apply();
  }
})();
