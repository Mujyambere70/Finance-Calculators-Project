/* CalcWise 1.6 - read QR codes and barcodes with the camera or a photo (the QR section). */
(function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const T = window.T || (s => s);
  if (!$('qrOut')) return;
  const video = $('qrVideo'), view = $('qrView'), stage = $('qrStage'), seen = new Set();
  let timer = null;
  const say = t => { $('qrState').textContent = t || ''; };

  function show(found) {
    const box = $('qrOut');
    found.forEach(f => {
      if (seen.has(f.text)) return;
      seen.add(f.text);
      if (box.querySelector('p.muted')) box.innerHTML = '';
      const div = document.createElement('div'); div.className = 'note';
      const b = document.createElement('b'); b.textContent = (f.format || 'code').replace(/_/g, ' ');
      const txt = document.createElement('div'); txt.className = 'mono'; txt.style.wordBreak = 'break-all'; txt.textContent = f.text;
      const row = document.createElement('div'); row.className = 'tool-row';
      const cp = document.createElement('button'); cp.type = 'button'; cp.className = 'btn btn-light'; cp.textContent = T('Copy');
      cp.addEventListener('click', () => CW.copy(f.text, cp)); row.appendChild(cp);
      if (/^https?:\/\//i.test(f.text)) {
        let host = '?'; try { host = new URL(f.text).host; } catch (e) { /* not a real address */ }
        const a = document.createElement('a'); a.className = 'btn btn-light'; a.href = f.text; a.rel = 'noopener noreferrer nofollow'; a.target = '_blank';
        a.textContent = T('Open {0}', host); row.appendChild(a);
      }
      div.append(b, txt, row); box.prepend(div);
      if (navigator.vibrate) navigator.vibrate(60);
    });
  }

  async function read(source, quiet) {
    let found = [];
    try { found = await CW.readCodes(source); } catch (e) { found = []; }
    show(found);
    if (!found.length && !quiet) say(T('No code found in this picture.'));
    else if (found.length) say('');
  }

  function stop() {
    clearInterval(timer); timer = null;
    CW.stopCamera(video); video.hidden = true;
    $('qrStop').hidden = true; $('qrLive').hidden = false;
  }

  $('qrLive').addEventListener('click', async () => {
    try {
      await CW.startCamera(video);
      view.hidden = true; video.hidden = false; stage.classList.remove('empty'); stage.classList.add('has');
      $('qrLive').hidden = true; $('qrStop').hidden = false;
      say(T('Point the camera at the code.'));
      timer = setInterval(() => read(video, true), 350);
    } catch (e) { say(e.message || T('The camera is not allowed.')); }
  });
  $('qrStop').addEventListener('click', stop);
  $('qrPhoto').addEventListener('change', async ev => {
    const file = ev.target.files[0];
    if (!file) return;
    stop();
    const img = await CW.fileToImage(file);
    const c = CW.toCanvas(img, 1400);
    view.width = c.width; view.height = c.height; view.getContext('2d').drawImage(c, 0, 0);
    view.hidden = false; stage.classList.remove('empty'); stage.classList.add('has');
    read(c);
  });
})();
