/* CalcWise 1.6 - small helpers: copy buttons, the live numbers of an event, and the guest chat. */
(function () {
  'use strict';
  const T = window.T || (s => s);

  document.querySelectorAll('[data-copy]').forEach(b => b.addEventListener('click', () => {
    const text = b.dataset.copy;
    (navigator.clipboard ? navigator.clipboard.writeText(text) : Promise.reject()).then(() => {
      const old = b.textContent; b.textContent = T('Copied'); setTimeout(() => { b.textContent = old; }, 1400);
    }).catch(() => window.prompt(T('Copy this text:'), text));
  }));

  // organizer page: the arrivals every 10 seconds (only while the page is visible)
  const adm = document.getElementById('eventAdmin');
  if (adm) {
    const tick = async () => {
      if (document.hidden) return;
      try {
        const s = await (await fetch(adm.dataset.live, { headers: { Accept: 'application/json' } })).json();
        const k = document.getElementById('kArrived'); if (k) k.textContent = s.arrived;
        const box = document.getElementById('groups');
        if (box) {
          box.innerHTML = '';
          s.groups.forEach(gr => {
            const row = document.createElement('div');
            const a = document.createElement('span'); a.textContent = gr.group;
            const t = document.createElement('span'); t.className = 't'; const i = document.createElement('i'); i.style.width = (gr.total ? gr.arrived / gr.total * 100 : 0) + '%'; t.appendChild(i);
            const n = document.createElement('span'); n.textContent = gr.arrived + '/' + gr.total;
            row.append(a, t, n); box.appendChild(row);
          });
        }
      } catch (e) { /* offline for a moment */ }
    };
    setInterval(tick, 10000);
  }

  // ticket page: new chat messages every 6 seconds
  const ticket = document.getElementById('ticket');
  const chatBox = document.getElementById('chatBox');
  if (ticket && ticket.dataset.chat && chatBox) {
    chatBox.scrollTop = chatBox.scrollHeight;
    const last = () => Math.max(0, ...[...chatBox.querySelectorAll('[data-id]')].map(m => Number(m.dataset.id)));
    setInterval(async () => {
      if (document.hidden) return;
      try {
        const list = await (await fetch(ticket.dataset.chat + '?after=' + last())).json();
        list.forEach(m => {
          const d = document.createElement('div'); d.className = 'msg'; d.dataset.id = m.id;
          const b = document.createElement('b'); b.textContent = m.author;
          const s = document.createElement('small'); s.textContent = (m.created_at || '').slice(11, 16);
          const body = document.createElement('div'); body.textContent = m.body;
          d.append(b, s, body); chatBox.appendChild(d);
        });
        if (list.length) chatBox.scrollTop = chatBox.scrollHeight;
      } catch (e) { /* try again later */ }
    }, 6000);
  }
})();
