/* CalcWise 1.6 - ScanIt: find a page in a photo, straighten it, clean it, read its text and its QR codes.
   OpenCV.js does the image work and Tesseract.js reads the text, both in the browser. Only the finished pages
   go to the server, and only when the person asks for one PDF. */
(function () {
  'use strict';
  const app = document.getElementById('scanApp');
  if (!app) return;
  const T = window.T || (s => s);
  const $ = id => document.getElementById(id);
  const stage = $('stage'), view = $('view'), video = $('video'), cornersBox = $('corners'), hint = $('hint'), state = $('cvState');
  let mode = app.dataset.mode || 'document';
  let src = null;          // the photo (canvas, at most 1600 px)
  let corners = null;      // 4 points on the photo: top-left, top-right, bottom-right, bottom-left
  let flat = null;         // the straightened page before the look (canvas)
  let out = null;          // what is shown and saved (canvas)
  let editing = false, live = false, qrTimer = null;
  const pages = [];
  const seen = new Set();

  function say(text) { state.textContent = text || ''; }
  function showHint(text) { hint.hidden = !text; hint.textContent = text || ''; }

  // ------------------------------------------------------------ modes
  function setMode(m) {
    mode = m;
    document.querySelectorAll('[role=tab][data-mode]').forEach(b => b.setAttribute('aria-selected', String(b.dataset.mode === m)));
    $('receiptCard').hidden = m !== 'receipt';
    $('qrCard').hidden = m !== 'qr';
    $('pagesCard').hidden = m === 'qr';
    $('ocrCard').hidden = m === 'qr';
    if (m === 'receipt') $('ocrLang').value = (document.documentElement.lang === 'ru') ? 'eng+rus' : (document.documentElement.lang === 'fr' ? 'eng+fra' : 'eng');
    if (m === 'qr' && src) readQR(out || src);
  }
  document.querySelectorAll('[role=tab][data-mode]').forEach(b => b.addEventListener('click', () => setMode(b.dataset.mode)));

  // ------------------------------------------------------------ getting a picture
  async function usePicture(source) {
    stopLive();
    src = CW.toCanvas(source, 1600);
    flat = out = null;
    stage.classList.remove('empty'); stage.classList.add('has');
    view.hidden = false;
    $('editTools').hidden = mode === 'qr';
    $('addPage').disabled = $('ocrBtn').disabled = $('jpgBtn').disabled = false;
    if (mode === 'qr') { draw(src); readQR(src); return; }
    corners = null;
    await findPage();
  }
  ['takePhoto', 'pickPhoto'].forEach(id => $(id).addEventListener('change', async e => {
    const f = e.target.files[0];
    e.target.value = '';
    if (!f) return;
    try { await usePicture(await CW.fileToImage(f)); } catch (err) { say(err.message); }
  }));

  $('liveBtn').addEventListener('click', async () => {
    try {
      await CW.startCamera(video);
      live = true; video.hidden = false; view.hidden = true; cornersBox.innerHTML = '';
      stage.classList.remove('empty'); $('liveTools').hidden = false; $('editTools').hidden = true;
      showHint(mode === 'qr' ? T('Point the camera at the code.') : T('Hold the phone straight above the page, then capture.'));
      if (mode === 'qr') qrTimer = setInterval(() => readQR(video), 350);
    } catch (err) { say(err.message || T('The camera is not allowed. Take a photo instead.')); }
  });
  $('snapBtn').addEventListener('click', () => { if (live) usePicture(video); });
  $('stopBtn').addEventListener('click', stopLive);
  function stopLive() {
    if (qrTimer) { clearInterval(qrTimer); qrTimer = null; }
    if (!live) return;
    CW.stopCamera(video); live = false; video.hidden = true; $('liveTools').hidden = true; showHint('');
  }

  // ------------------------------------------------------------ drawing and the four corners
  function draw(canvas) {
    view.width = canvas.width; view.height = canvas.height;
    const ctx = view.getContext('2d');
    ctx.drawImage(canvas, 0, 0);
    if (editing && corners) {
      ctx.strokeStyle = '#14b8a6'; ctx.lineWidth = Math.max(3, canvas.width / 300); ctx.fillStyle = 'rgba(20,184,166,.12)';
      ctx.beginPath(); corners.forEach((p, i) => (i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y))); ctx.closePath(); ctx.fill(); ctx.stroke();
    }
    placeHandles();
  }
  function placeHandles() {
    cornersBox.innerHTML = '';
    if (!editing || !corners) return;
    const r = view.getBoundingClientRect(), s = stage.getBoundingClientRect();
    corners.forEach((p, i) => {
      const h = document.createElement('span');
      h.className = 'corner'; h.setAttribute('role', 'slider'); h.tabIndex = 0;
      h.setAttribute('aria-label', [T('Top left corner'), T('Top right corner'), T('Bottom right corner'), T('Bottom left corner')][i]);
      h.style.left = (r.left - s.left + p.x / src.width * r.width) + 'px';
      h.style.top = (r.top - s.top + p.y / src.height * r.height) + 'px';
      h.addEventListener('pointerdown', ev => drag(ev, i));
      h.addEventListener('keydown', ev => {
        const step = src.width / 100, d = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[ev.key];
        if (!d) return;
        ev.preventDefault(); move(i, p.x + d[0], p.y + d[1]); h.focus();
      });
      cornersBox.appendChild(h);
    });
  }
  function move(i, x, y) {
    corners[i] = { x: Math.max(0, Math.min(src.width, x)), y: Math.max(0, Math.min(src.height, y)) };
    draw(src);
    const h = cornersBox.children[i]; if (h) h.focus({ preventScroll: true });
  }
  function drag(ev, i) {
    ev.preventDefault();
    const r = view.getBoundingClientRect();
    const onMove = e => {
      const r2 = view.getBoundingClientRect();
      const x = (e.clientX - r2.left) / r2.width * src.width, y = (e.clientY - r2.top) / r2.height * src.height;
      corners[i] = { x: Math.max(0, Math.min(src.width, x)), y: Math.max(0, Math.min(src.height, y)) };
      draw(src);
    };
    const up = () => { window.removeEventListener('pointermove', onMove); window.removeEventListener('pointerup', up); };
    window.addEventListener('pointermove', onMove); window.addEventListener('pointerup', up);
    void r;
  }
  window.addEventListener('resize', () => placeHandles());

  // ------------------------------------------------------------ OpenCV: find the page
  async function cv() {
    if (!(window.cv && window.cv.Mat)) say(T('Loading OpenCV.js (about 3.4 MB, only the first time)…'));
    const c = await CW.loadCV();
    say('');
    return c;
  }

  function order(pts) {
    // top-left has the smallest x+y, bottom-right the biggest; top-right the smallest y-x, bottom-left the biggest
    const s = pts.map(p => p.x + p.y), d = pts.map(p => p.y - p.x);
    return [pts[s.indexOf(Math.min(...s))], pts[d.indexOf(Math.min(...d))], pts[s.indexOf(Math.max(...s))], pts[d.indexOf(Math.max(...d))]];
  }

  async function findPage() {
    const cvx = await cv();
    const img = cvx.imread(src), gray = new cvx.Mat(), edges = new cvx.Mat(), contours = new cvx.MatVector(), hier = new cvx.Mat();
    let best = null, bestArea = src.width * src.height * 0.15;
    try {
      cvx.cvtColor(img, gray, cvx.COLOR_RGBA2GRAY);
      cvx.GaussianBlur(gray, gray, new cvx.Size(5, 5), 0);
      cvx.Canny(gray, edges, 50, 150);
      const k = cvx.getStructuringElement(cvx.MORPH_RECT, new cvx.Size(3, 3));
      cvx.dilate(edges, edges, k, new cvx.Point(-1, -1), 2); k.delete();
      cvx.findContours(edges, contours, hier, cvx.RETR_LIST, cvx.CHAIN_APPROX_SIMPLE);
      for (let i = 0; i < contours.size(); i++) {
        const c = contours.get(i), approx = new cvx.Mat();
        const area = cvx.contourArea(c);
        if (area > bestArea) {
          cvx.approxPolyDP(c, approx, 0.02 * cvx.arcLength(c, true), true);
          if (approx.rows === 4 && cvx.isContourConvex(approx)) {
            bestArea = area;
            best = [];
            for (let j = 0; j < 4; j++) best.push({ x: approx.data32S[j * 2], y: approx.data32S[j * 2 + 1] });
          }
        }
        approx.delete(); c.delete();
      }
    } finally { img.delete(); gray.delete(); edges.delete(); contours.delete(); hier.delete(); }
    const m = Math.round(Math.min(src.width, src.height) * 0.04);
    corners = best ? order(best) : [{ x: m, y: m }, { x: src.width - m, y: m }, { x: src.width - m, y: src.height - m }, { x: m, y: src.height - m }];
    editing = true;
    draw(src);
    showHint(best ? T('Page found. Move the corners if needed, then press Straighten.') : T('No page found. Move the four corners to the page, then press Straighten.'));
  }
  $('findBtn').addEventListener('click', () => { if (src) { flat = out = null; findPage(); } });

  // ------------------------------------------------------------ straighten and the look
  const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
  async function straighten() {
    const cvx = await cv();
    const [tl, tr, br, bl] = corners;
    const w = Math.round(Math.max(dist(tl, tr), dist(bl, br))), h = Math.round(Math.max(dist(tl, bl), dist(tr, br)));
    const img = cvx.imread(src), dst = new cvx.Mat();
    const a = cvx.matFromArray(4, 1, cvx.CV_32FC2, [tl.x, tl.y, tr.x, tr.y, br.x, br.y, bl.x, bl.y]);
    const b = cvx.matFromArray(4, 1, cvx.CV_32FC2, [0, 0, w, 0, w, h, 0, h]);
    const M = cvx.getPerspectiveTransform(a, b);
    cvx.warpPerspective(img, dst, M, new cvx.Size(w, h), cvx.INTER_LINEAR, cvx.BORDER_REPLICATE, new cvx.Scalar());
    flat = document.createElement('canvas');
    cvx.imshow(flat, dst);
    [img, dst, a, b, M].forEach(x => x.delete());
    editing = false; cornersBox.innerHTML = ''; showHint('');
    applyLook();
  }
  $('warpBtn').addEventListener('click', () => { if (src && corners) straighten(); });

  async function applyLook() {
    if (!flat) return;
    const cvx = await cv();
    const img = cvx.imread(flat), dst = new cvx.Mat();
    const look = $('filter').value;
    if (look === 'gray' || look === 'bw') {
      cvx.cvtColor(img, dst, cvx.COLOR_RGBA2GRAY);
      if (look === 'bw') {
        cvx.medianBlur(dst, dst, 3);
        cvx.adaptiveThreshold(dst, dst, 255, cvx.ADAPTIVE_THRESH_GAUSSIAN_C, cvx.THRESH_BINARY, 25, 12);
      }
    } else if (look === 'bright') {
      img.convertTo(dst, -1, 1.25, 18);
    } else {
      img.copyTo(dst);
    }
    out = document.createElement('canvas');
    cvx.imshow(out, dst);
    img.delete(); dst.delete();
    draw(out);
    if (mode === 'qr') readQR(out);
  }
  $('filter').addEventListener('change', applyLook);

  $('rotBtn').addEventListener('click', async () => {
    const base = flat || src;
    if (!base) return;
    const c = document.createElement('canvas');
    c.width = base.height; c.height = base.width;
    const ctx = c.getContext('2d');
    ctx.translate(c.width, 0); ctx.rotate(Math.PI / 2); ctx.drawImage(base, 0, 0);
    if (flat) { flat = c; applyLook(); } else { src = c; await findPage(); }
  });

  const current = () => out || flat || src;

  // ------------------------------------------------------------ pages and the PDF
  $('quality').addEventListener('input', e => { $('qVal').textContent = e.target.value; });
  $('addPage').addEventListener('click', async () => {
    if (!current()) return;
    if (editing && corners) await straighten();
    const blob = await CW.toBlob(current(), $('quality').value / 100);
    if (pages.length >= 20) { say(T('At most 20 pages.')); return; }
    pages.push({ blob, url: URL.createObjectURL(blob) });
    renderPages();
    say(T('Page {0} added ({1} KB).', pages.length, Math.round(blob.size / 1024)));
  });
  function renderPages() {
    const box = $('pages');
    box.innerHTML = '';
    pages.forEach((p, i) => {
      const f = document.createElement('figure');
      const img = document.createElement('img'); img.src = p.url; img.alt = T('Page {0}', i + 1);
      const del = document.createElement('button'); del.type = 'button'; del.textContent = '✕'; del.setAttribute('aria-label', T('Remove page {0}', i + 1));
      del.addEventListener('click', () => { URL.revokeObjectURL(p.url); pages.splice(i, 1); renderPages(); });
      const cap = document.createElement('figcaption'); cap.textContent = String(i + 1);
      f.append(img, del, cap); box.appendChild(f);
    });
    $('pageCount').textContent = String(pages.length);
    $('pdfBtn').disabled = !pages.length;
  }
  function download(blob, name) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
  }
  $('jpgBtn').addEventListener('click', async () => { if (current()) download(await CW.toBlob(current(), $('quality').value / 100), ($('pdfTitle').value || 'scan') + '.jpg'); });
  $('pdfBtn').addEventListener('click', async () => {
    const fd = new FormData();
    pages.forEach((p, i) => fd.append('pages', p.blob, `page${i + 1}.jpg`));
    fd.append('title', $('pdfTitle').value); fd.append('size', $('pdfSize').value);
    fd.append('watermark', $('pdfMark').value); fd.append('password', $('pdfPw').value);
    say(T('Making the PDF…'));
    try {
      const r = await fetch('/scan/pdf', { method: 'POST', body: fd, headers: { 'X-CSRF-Token': CW.csrf() } });
      if (!r.ok) { const j = await r.json().catch(() => ({})); say(j.error || T('The PDF could not be made.')); return; }
      download(await r.blob(), ($('pdfTitle').value || 'scan').replace(/[^\w-]+/g, '-') + '.pdf');
      say(T('The PDF is ready.'));
    } catch (e) { say(T('No connection. Try again.')); }
  });

  // ------------------------------------------------------------ OCR
  $('ocrBtn').addEventListener('click', async () => {
    if (!current()) return;
    if (editing && corners) await straighten();
    const bar = $('ocrProg'), fill = bar.querySelector('i');
    bar.hidden = false; fill.style.width = '2%';
    say(T('Reading the text… the first time the language data (1-3 MB) is loaded.'));
    try {
      const res = await CW.ocr(current(), $('ocrLang').value, (status, p) => { if (/recogniz/.test(status)) fill.style.width = Math.round(p * 100) + '%'; });
      $('ocrText').value = res.text.trim();
      say(T('Done. Confidence {0} %. Check the text: OCR makes mistakes.', res.confidence));
      if (mode === 'receipt') readReceipt(res.text);
    } catch (e) { say(e.message || T('The text could not be read.')); }
    bar.hidden = true;
  });
  $('copyText').addEventListener('click', e => CW.copy($('ocrText').value, e.target));
  $('txtBtn').addEventListener('click', () => download(new Blob([$('ocrText').value], { type: 'text/plain;charset=utf-8' }), ($('pdfTitle').value || 'scan') + '.txt'));
  $('speak').addEventListener('click', () => {
    if (!('speechSynthesis' in window)) { say(T('This browser cannot read aloud.')); return; }
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance($('ocrText').value.slice(0, 4000));
    u.lang = { rus: 'ru-RU', fra: 'fr-FR' }[$('ocrLang').value.split('+').pop()] || 'en-US';
    speechSynthesis.speak(u);
  });

  // ------------------------------------------------------------ receipts
  async function readReceipt(text) {
    try {
      const r = await fetch('/money/receipt', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CW.csrf() }, body: JSON.stringify({ text }) });
      const j = await r.json();
      $('rTotal').value = j.total != null ? j.total : '';
      $('rCur').value = j.currency || '';
      $('rDay').value = j.date || new Date().toISOString().slice(0, 10);
      $('rShop').value = j.merchant || '';
      $('rCat').value = j.category || 'other';
      if (j.total == null) say(T('No total was found. Type it from the receipt.'));
    } catch (e) { say(T('No connection. Try again.')); }
  }
  const toMoney = $('toMoney');
  if (toMoney) toMoney.addEventListener('click', () => {
    const q = new URLSearchParams({ amount: $('rTotal').value, currency: $('rCur').value, day: $('rDay').value, category: $('rCat').value, note: $('rShop').value, source: 'receipt' });
    location.href = '/money?' + q.toString() + '#add';
  });

  // ------------------------------------------------------------ QR codes
  async function readQR(source) {
    let found = [];
    try { found = await CW.readCodes(source); } catch (e) { return; }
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
        let host = ''; try { host = new URL(f.text).host; } catch (e) { host = '?'; }
        const a = document.createElement('a'); a.className = 'btn btn-light'; a.href = f.text; a.rel = 'noopener noreferrer nofollow'; a.target = '_blank';
        a.textContent = T('Open {0}', host); row.appendChild(a);
      }
      div.append(b, txt, row); box.prepend(div);
      if (navigator.vibrate) navigator.vibrate(60);
    });
    if (!found.length && !(source instanceof HTMLVideoElement)) say(T('No code found in this picture.'));
  }

  setMode(mode);
})();
