/* CalcWise 1.6 - EventPass door: read the QR code of a ticket with the camera and check the guest in. */
(function () {
  'use strict';
  const door = document.getElementById('door');
  if (!door) return;
  const T = window.T || (s => s);
  const $ = id => document.getElementById(id);
  const video = $('doorVideo');
  let running = false, busy = false, lastText = '', lastAt = 0;

  const TEXTS = {
    welcome: g => [T('Welcome'), g.name + (g.table ? ' · ' + T('table {0}, seat {1}', g.table, g.seat) : '')],
    again: (g, r) => [T('Already inside since {0}', (r.since || '').slice(11, 16)), g.name],
    declined: g => [T('Checked in, but this guest said they would not come'), g.name],
    other_event: g => [T('This ticket is for another event'), g.name],
    unknown: () => [T('This is not a ticket of this event'), ''],
    slow: () => [T('Too many scans. Wait a moment.'), '']
  };

  async function send(text) {
    if (busy) return;
    busy = true;
    try {
      const r = await fetch(door.dataset.post, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CW.csrf() },
        body: JSON.stringify({ token: text, by: $('doorBy').value || 'door' }) });
      const res = await r.json();
      const [title, who] = (TEXTS[res.status] || TEXTS.unknown)(res.guest || {}, res);
      const box = document.createElement('div'); box.className = 'door-result ' + res.status;
      const t = document.createElement('span'); t.textContent = title;
      const b = document.createElement('b'); b.textContent = who;
      box.append(t, b);
      $('doorResult').replaceChildren(box);
      if (res.arrived != null) $('arrived').textContent = res.arrived;
      if (navigator.vibrate) navigator.vibrate(res.status === 'welcome' ? 80 : [60, 60, 60]);
    } catch (e) {
      $('doorResult').textContent = T('No connection. Try again.');
    }
    busy = false;
  }

  async function loop() {
    if (!running) return;
    if (video.readyState >= 2) {
      try {
        const codes = await CW.readCodes(video);
        const text = codes.length ? codes[0].text : '';
        if (text && (text !== lastText || Date.now() - lastAt > 15000)) { lastText = text; lastAt = Date.now(); await send(text); }
      } catch (e) { /* next frame */ }
    }
    setTimeout(loop, 300);
  }

  $('doorStart').addEventListener('click', async () => {
    if (running) { running = false; CW.stopCamera(video); video.hidden = true; $('doorStart').textContent = '📷 ' + T('Start the camera'); return; }
    try {
      await CW.startCamera(video); video.hidden = false; running = true;
      $('doorHint').textContent = T('Hold the ticket 15-30 cm from the camera.');
      $('doorStart').textContent = '⏹ ' + T('Stop the camera');
      loop();
    } catch (e) { $('doorHint').textContent = e.message || T('The camera is not allowed.'); }
  });
  $('doorManual').addEventListener('submit', ev => { ev.preventDefault(); const v = $('doorToken').value.trim(); if (v) send(v); $('doorToken').value = ''; });
})();
