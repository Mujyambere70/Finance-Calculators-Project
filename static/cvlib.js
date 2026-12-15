/* CalcWise 1.6 - shared helpers for ScanIt, VisionLab and the EventPass door:
   loading OpenCV.js and Tesseract.js only when they are needed, the camera, QR codes, and pictures <-> canvas.
   Everything here runs in the browser; no picture is sent anywhere. */
(function () {
  'use strict';
  const T = window.T || (s => s);
  const once = {};

  function script(src) {
    if (once[src]) return once[src];
    once[src] = new Promise((ok, fail) => {
      const s = document.createElement('script');
      s.src = src; s.async = true;
      s.onload = ok; s.onerror = () => fail(new Error(T('Could not load {0}.', src)));
      document.head.appendChild(s);
    });
    return once[src];
  }

  // OpenCV.js is about 3.4 MB (compressed). The page shows a short message while it loads.
  async function loadCV() {
    if (window.cv && window.cv.Mat) return window.cv;
    await script('/vendor/opencv.js');
    let cv = window.cv;
    if (cv instanceof Promise) cv = await cv;
    else if (!cv.Mat) await new Promise(r => { cv.onRuntimeInitialized = r; });
    // The OpenCV module has its own .then(); a promise that resolves with such an object waits for it again and
    // again for ever. Remove it, so the module can be returned from an async function.
    try { delete cv.then; } catch (e) { cv.then = undefined; }
    window.cv = cv;
    return cv;
  }

  // Tesseract.js: the worker, the WebAssembly core and the language data all come from this site.
  const workers = {};
  async function ocrWorker(langs, onProgress) {
    await script('/vendor/tess/tesseract.min.js');
    const key = langs;
    if (!workers[key]) {
      workers[key] = window.Tesseract.createWorker(langs, 1, {
        workerPath: '/vendor/tess/worker.min.js', corePath: '/vendor/tess/core', langPath: '/vendor/tess/lang',
        workerBlobURL: false, gzip: true, cacheMethod: 'none',
        logger: m => { if (onProgress && m.status) onProgress(m.status, m.progress || 0); }
      });
    }
    return workers[key];
  }

  async function ocr(canvas, langs, onProgress) {
    const w = await ocrWorker(langs || 'eng', onProgress);
    const { data } = await w.recognize(canvas);
    return { text: data.text || '', confidence: Math.round(data.confidence || 0) };
  }

  // camera
  async function startCamera(video, facing) {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) throw new Error(T('This browser cannot use the camera. Take a photo instead.'));
    const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: facing || 'environment', width: { ideal: 1920 }, height: { ideal: 1080 } }, audio: false });
    video.srcObject = stream; video.setAttribute('playsinline', ''); video.muted = true;
    await video.play();
    return stream;
  }
  function stopCamera(video) {
    const s = video && video.srcObject;
    if (s) s.getTracks().forEach(t => t.stop());
    if (video) video.srcObject = null;
  }

  // QR codes: the browser's BarcodeDetector when it has one (also reads barcodes), otherwise jsQR
  let detector = null;
  async function readCodes(source) {
    if ('BarcodeDetector' in window) {
      try {
        if (!detector) detector = new window.BarcodeDetector();
        const found = await detector.detect(source);
        if (found.length) return found.map(f => ({ text: f.rawValue, format: f.format }));
      } catch (e) { detector = null; }
    }
    await script('/vendor/jsQR.js');
    const c = source instanceof HTMLCanvasElement ? source : toCanvas(source, 1000);
    const ctx = c.getContext('2d', { willReadFrequently: true });
    const img = ctx.getImageData(0, 0, c.width, c.height);
    const hit = window.jsQR(img.data, img.width, img.height, { inversionAttempts: 'attemptBoth' });
    return hit ? [{ text: hit.data, format: 'qr_code' }] : [];
  }

  // pictures
  function toCanvas(src, maxSide) {
    const w = src.videoWidth || src.naturalWidth || src.width, h = src.videoHeight || src.naturalHeight || src.height;
    const k = Math.min(1, (maxSide || 1600) / Math.max(w, h));
    const c = document.createElement('canvas');
    c.width = Math.round(w * k); c.height = Math.round(h * k);
    c.getContext('2d').drawImage(src, 0, 0, c.width, c.height);
    return c;
  }
  function fileToImage(file) {
    return new Promise((ok, fail) => {
      if (!file || !/^image\//.test(file.type)) return fail(new Error(T('Choose a picture (JPEG or PNG).')));
      const url = URL.createObjectURL(file);
      const img = new Image();
      img.onload = () => { URL.revokeObjectURL(url); ok(img); };
      img.onerror = () => { URL.revokeObjectURL(url); fail(new Error(T('This picture cannot be opened.'))); };
      img.src = url;
    });
  }
  const toBlob = (canvas, quality) => new Promise(ok => canvas.toBlob(ok, 'image/jpeg', quality || 0.85));
  const csrf = () => (document.querySelector('meta[name=csrf-token]') || {}).content || '';

  function copy(text, btn) {
    (navigator.clipboard ? navigator.clipboard.writeText(text) : Promise.reject()).then(() => {
      if (btn) { const old = btn.textContent; btn.textContent = T('Copied'); setTimeout(() => { btn.textContent = old; }, 1400); }
    }).catch(() => window.prompt(T('Copy this text:'), text));
  }

  window.CW = { loadCV, ocr, startCamera, stopCamera, readCodes, toCanvas, fileToImage, toBlob, csrf, copy, script };
})();
