/* CalcWise 1.6 - VisionLab: a computer-vision playground with OpenCV.js.
   Every tool takes the input picture (cv.Mat, RGBA), writes the result into `dst` and may return a short text.
   The picture never leaves the browser. */
(function () {
  'use strict';
  const app = document.getElementById('visionApp');
  if (!app) return;
  const T = window.T || (s => s);
  const $ = id => document.getElementById(id);
  const out = $('vlOut'), video = $('vlVideo'), stateEl = $('vlState');
  let cv = null, input = null, tool = null, params = {}, clicks = [], live = false, busy = false, cascades = {};

  const odd = v => (v % 2 ? v : v + 1);
  const gray = (src) => { const g = new cv.Mat(); cv.cvtColor(src, g, cv.COLOR_RGBA2GRAY); return g; };
  const hex = (r, g, b) => '#' + [r, g, b].map(v => Math.round(v).toString(16).padStart(2, '0')).join('');

  const TOOLS = [
    {
      id: 'basics', icon: '🧪', title: 'Five basic functions',
      explain: 'Grey: one brightness value per pixel. Blur: each pixel becomes the average of its neighbours, so noise goes away. Edges (Canny): places where the brightness changes fast. Dilate makes white lines thicker, erode makes them thinner.',
      fns: 'cvtColor, GaussianBlur, Canny, dilate, erode',
      controls: [{ id: 'op', label: 'Function', type: 'select', options: [['gray', 'Grey'], ['blur', 'Blur'], ['canny', 'Edges (Canny)'], ['dilate', 'Edges + dilate'], ['erode', 'Edges + dilate + erode']], value: 'canny' },
        { id: 'k', label: 'Blur size', min: 1, max: 31, value: 7 }, { id: 't1', label: 'Edge threshold 1', min: 0, max: 255, value: 60 }, { id: 't2', label: 'Edge threshold 2', min: 0, max: 255, value: 160 }],
      run(src, dst, p) {
        const g = gray(src);
        if (p.op === 'gray') { g.copyTo(dst); g.delete(); return; }
        cv.GaussianBlur(g, g, new cv.Size(odd(p.k), odd(p.k)), 0);
        if (p.op === 'blur') { g.copyTo(dst); g.delete(); return; }
        cv.Canny(g, dst, p.t1, p.t2);
        const k = cv.Mat.ones(5, 5, cv.CV_8U);
        if (p.op === 'dilate' || p.op === 'erode') cv.dilate(dst, dst, k, new cv.Point(-1, -1), 1);
        if (p.op === 'erode') cv.erode(dst, dst, k, new cv.Point(-1, -1), 1);
        k.delete(); g.delete();
        return T('White pixels are edges: {0} % of the picture.', (cv.countNonZero(dst) / (dst.rows * dst.cols) * 100).toFixed(1));
      }
    },
    {
      id: 'color', icon: '🎨', title: 'Find a colour',
      explain: 'The picture is changed from RGB to HSV: H is the colour itself (0-179 in OpenCV), S how strong it is, V how bright. Only pixels inside the six limits stay. Click on the picture to take the colour under your finger.',
      fns: 'cvtColor (RGB→HSV), inRange, bitwise_and',
      controls: [{ id: 'hmin', label: 'Hue from', min: 0, max: 179, value: 100 }, { id: 'hmax', label: 'Hue to', min: 0, max: 179, value: 130 },
        { id: 'smin', label: 'Saturation from', min: 0, max: 255, value: 80 }, { id: 'smax', label: 'Saturation to', min: 0, max: 255, value: 255 },
        { id: 'vmin', label: 'Brightness from', min: 0, max: 255, value: 60 }, { id: 'vmax', label: 'Brightness to', min: 0, max: 255, value: 255 }],
      click(x, y) {
        const rgb = new cv.Mat(); cv.cvtColor(input, rgb, cv.COLOR_RGBA2RGB);
        const hsv = new cv.Mat(); cv.cvtColor(rgb, hsv, cv.COLOR_RGB2HSV);
        const px = hsv.ucharPtr(Math.min(hsv.rows - 1, y), Math.min(hsv.cols - 1, x));
        setParam('hmin', Math.max(0, px[0] - 10)); setParam('hmax', Math.min(179, px[0] + 10));
        setParam('smin', Math.max(0, px[1] - 70)); setParam('smax', 255); setParam('vmin', Math.max(0, px[2] - 80)); setParam('vmax', 255);
        rgb.delete(); hsv.delete();
      },
      run(src, dst, p) {
        const rgb = new cv.Mat(), hsv = new cv.Mat(), mask = new cv.Mat();
        cv.cvtColor(src, rgb, cv.COLOR_RGBA2RGB); cv.cvtColor(rgb, hsv, cv.COLOR_RGB2HSV);
        const lo = new cv.Mat(hsv.rows, hsv.cols, hsv.type(), [p.hmin, p.smin, p.vmin, 0]);
        const hi = new cv.Mat(hsv.rows, hsv.cols, hsv.type(), [p.hmax, p.smax, p.vmax, 255]);
        cv.inRange(hsv, lo, hi, mask);
        dst.create(src.rows, src.cols, src.type()); dst.setTo(new cv.Scalar(15, 23, 42, 255));
        src.copyTo(dst, mask);
        const share = cv.countNonZero(mask) / (mask.rows * mask.cols) * 100;
        [rgb, hsv, mask, lo, hi].forEach(m => m.delete());
        return T('{0} % of the picture has this colour.', share.toFixed(1));
      }
    },
    {
      id: 'shapes', icon: '🔷', title: 'Shapes and corners',
      explain: 'Edges are joined into outlines (contours). Each outline is made simpler with approxPolyDP: the number of corners left tells the shape. A shape with many corners and a round outline is a circle.',
      fns: 'Canny, dilate, findContours, contourArea, arcLength, approxPolyDP, boundingRect',
      controls: [{ id: 'min', label: 'Smallest shape (pixels)', min: 100, max: 20000, value: 1500 }, { id: 't1', label: 'Edge threshold', min: 0, max: 255, value: 50 }],
      run(src, dst, p) {
        const g = gray(src), e = new cv.Mat(), cs = new cv.MatVector(), h = new cv.Mat();
        cv.GaussianBlur(g, g, new cv.Size(7, 7), 1); cv.Canny(g, e, p.t1, p.t1 * 3);
        const k = cv.Mat.ones(5, 5, cv.CV_8U); cv.dilate(e, e, k); k.delete();
        // RETR_LIST gives every outline (also the ones inside a sheet of paper). A thick edge gives two outlines,
        // an outer and an inner one, so outlines with the same middle are counted once.
        cv.findContours(e, cs, h, cv.RETR_LIST, cv.CHAIN_APPROX_SIMPLE);
        src.copyTo(dst);
        const found = {}, kept = [], total = src.rows * src.cols;
        const list = [];
        for (let i = 0; i < cs.size(); i++) { const c = cs.get(i); const a = cv.contourArea(c); if (a >= p.min && a < total * 0.4) list.push({ i, a }); c.delete(); }
        list.sort((x, y) => y.a - x.a);
        for (const it of list) {
          const c = cs.get(it.i), r = cv.boundingRect(c), cx = r.x + r.width / 2, cy = r.y + r.height / 2;
          if (kept.some(q => Math.hypot(q.x - cx, q.y - cy) < Math.max(12, Math.min(r.width, r.height) * 0.2))) { c.delete(); continue; }
          kept.push({ x: cx, y: cy });
          const ap = new cv.Mat(), peri = cv.arcLength(c, true);
          cv.approxPolyDP(c, ap, 0.02 * peri, true);
          const n = ap.rows, round = 4 * Math.PI * it.a / (peri * peri);
          const rr = cv.minAreaRect(c), ratio = Math.max(rr.size.width, rr.size.height) / Math.max(1, Math.min(rr.size.width, rr.size.height));
          const name = n === 3 ? T('triangle') : n === 4 ? (ratio < 1.12 ? T('square') : T('rectangle')) : n === 5 ? T('pentagon') : n === 6 ? T('hexagon')
            : (round > 0.8 ? (ratio < 1.15 ? T('circle') : T('oval')) : T('{0} corners', n));
          found[name] = (found[name] || 0) + 1;
          const v = new cv.MatVector(); v.push_back(ap);
          cv.drawContours(dst, v, 0, new cv.Scalar(124, 58, 237, 255), 4);
          cv.putText(dst, name, new cv.Point(r.x, Math.max(18, r.y - 8)), cv.FONT_HERSHEY_SIMPLEX, 0.8, new cv.Scalar(124, 58, 237, 255), 2);
          v.delete(); ap.delete(); c.delete();
        }
        [g, e, cs, h].forEach(m => m.delete());
        const listText = Object.entries(found).map(([k2, v]) => `${v} × ${k2}`).join(', ');
        return listText ? T('Found: {0}.', listText) : T('No shape big enough. Make the smallest size lower.');
      }
    },
    {
      id: 'warp', icon: '🗺️', title: 'Bird view (perspective)',
      explain: 'Click the four corners of something flat: top-left, top-right, bottom-right, bottom-left. getPerspectiveTransform finds the 3×3 matrix that moves these points to a rectangle, and warpPerspective moves every pixel with it. ScanIt straightens pages this way.',
      fns: 'getPerspectiveTransform, warpPerspective', controls: [{ id: 'w', label: 'Width of the result', min: 200, max: 1200, value: 600 }, { id: 'h', label: 'Height of the result', min: 200, max: 1600, value: 800 }],
      click(x, y) { clicks.push({ x, y }); if (clicks.length > 4) clicks = [{ x, y }]; render(); },
      run(src, dst, p) {
        if (clicks.length < 4) {
          src.copyTo(dst);
          clicks.forEach((c, i) => { cv.circle(dst, new cv.Point(c.x, c.y), 9, new cv.Scalar(219, 39, 119, 255), -1); cv.putText(dst, String(i + 1), new cv.Point(c.x + 12, c.y), cv.FONT_HERSHEY_SIMPLEX, 0.9, new cv.Scalar(219, 39, 119, 255), 2); });
          return T('Click corner {0} of 4.', clicks.length + 1);
        }
        const a = cv.matFromArray(4, 1, cv.CV_32FC2, clicks.flatMap(c => [c.x, c.y]));
        const b = cv.matFromArray(4, 1, cv.CV_32FC2, [0, 0, p.w, 0, p.w, p.h, 0, p.h]);
        const M = cv.getPerspectiveTransform(a, b);
        cv.warpPerspective(src, dst, M, new cv.Size(p.w, p.h));
        [a, b, M].forEach(m => m.delete());
        return T('Done. Click again to start over.');
      }
    },
    {
      id: 'measure', icon: '📏', title: 'Measure objects (A4 paper)',
      explain: 'Put the objects on a white A4 sheet (210 × 297 mm) and take the photo from above. The sheet is found and straightened to 3 pixels per millimetre; then each object on it is measured with minAreaRect. The sheet is the ruler.',
      fns: 'findContours, approxPolyDP, warpPerspective, minAreaRect', controls: [{ id: 'min', label: 'Smallest object (mm²)', min: 50, max: 5000, value: 300 }],
      run(src, dst, p) {
        const page = biggestQuad(src);
        if (!page) { src.copyTo(dst); return T('No A4 sheet found. The sheet must be fully in the photo, on a darker table.'); }
        const S = 3, W = 210 * S, H = 297 * S;
        const portrait = Math.hypot(page[0].x - page[3].x, page[0].y - page[3].y) >= Math.hypot(page[0].x - page[1].x, page[0].y - page[1].y);
        const w = portrait ? W : H, h = portrait ? H : W;
        const a = cv.matFromArray(4, 1, cv.CV_32FC2, page.flatMap(c => [c.x, c.y]));
        const b = cv.matFromArray(4, 1, cv.CV_32FC2, [0, 0, w, 0, w, h, 0, h]);
        const M = cv.getPerspectiveTransform(a, b);
        cv.warpPerspective(src, dst, M, new cv.Size(w, h));
        // on white paper an object is "strong colour or dark": saturation above 45 or brightness below 150 (HSV)
        const rgb = new cv.Mat(), hsv = new cv.Mat(), e = new cv.Mat(), cs = new cv.MatVector(), hi = new cv.Mat();
        cv.cvtColor(dst, rgb, cv.COLOR_RGBA2RGB); cv.cvtColor(rgb, hsv, cv.COLOR_RGB2HSV);
        const lo1 = new cv.Mat(hsv.rows, hsv.cols, hsv.type(), [0, 45, 0, 0]), hi1 = new cv.Mat(hsv.rows, hsv.cols, hsv.type(), [179, 255, 255, 0]);
        const lo2 = new cv.Mat(hsv.rows, hsv.cols, hsv.type(), [0, 0, 0, 0]), hi2 = new cv.Mat(hsv.rows, hsv.cols, hsv.type(), [179, 255, 150, 0]);
        const m2 = new cv.Mat();
        cv.inRange(hsv, lo1, hi1, e); cv.inRange(hsv, lo2, hi2, m2); cv.bitwise_or(e, m2, e);
        cv.rectangle(e, new cv.Point(0, 0), new cv.Point(w - 1, h - 1), new cv.Scalar(0), 12);      // the edge of the sheet is not an object
        const k = cv.Mat.ones(5, 5, cv.CV_8U); cv.morphologyEx(e, e, cv.MORPH_OPEN, k); k.delete();
        cv.findContours(e, cs, hi, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE);
        [rgb, hsv, lo1, hi1, lo2, hi2, m2].forEach(x => x.delete());
        const items = [];
        for (let i = 0; i < cs.size(); i++) {
          const c = cs.get(i), area = cv.contourArea(c) / (S * S);
          const r = cv.boundingRect(c);
          if (area >= p.min) {
            const rr = cv.minAreaRect(c), pts = cv.RotatedRect.points(rr);
            for (let j = 0; j < 4; j++) cv.line(dst, pts[j], pts[(j + 1) % 4], new cv.Scalar(219, 39, 119, 255), 3);
            const mmW = Math.max(rr.size.width, rr.size.height) / S / 10, mmH = Math.min(rr.size.width, rr.size.height) / S / 10;
            const label = `${mmW.toFixed(1)} x ${mmH.toFixed(1)} cm`;
            cv.putText(dst, label, new cv.Point(r.x, Math.max(20, r.y - 8)), cv.FONT_HERSHEY_SIMPLEX, 0.75, new cv.Scalar(219, 39, 119, 255), 2);
            items.push(label);
          }
          c.delete();
        }
        [a, b, M, e, cs, hi].forEach(m => m.delete());
        return items.length ? T('{0} objects: {1}. Expect about ±2 mm.', items.length, items.join('; ')) : T('The sheet was found, but no object on it.');
      }
    },
    {
      id: 'faces', icon: '🙂', title: 'Faces and eyes',
      explain: 'A Haar cascade is a model trained (with AdaBoost) on thousands of face pictures. It slides a window over the picture at many sizes and keeps the places that look like a face; then it looks for eyes inside each face. Nothing is saved or sent.',
      fns: 'CascadeClassifier.detectMultiScale, equalizeHist', controls: [{ id: 'n', label: 'How sure (neighbours)', min: 1, max: 12, value: 5 }, { id: 'eyes', label: 'Find the eyes too', type: 'select', options: [['1', 'Yes'], ['0', 'No']], value: '1' }],
      async prepare() { await cascade('haarcascade_frontalface_default.xml'); await cascade('haarcascade_eye.xml'); },
      run(src, dst, p) {
        const g = gray(src); cv.equalizeHist(g, g);
        src.copyTo(dst);
        const faces = new cv.RectVector(), eyes = new cv.RectVector();
        cascades['haarcascade_frontalface_default.xml'].detectMultiScale(g, faces, 1.1, p.n, 0, new cv.Size(40, 40));
        for (let i = 0; i < faces.size(); i++) {
          const f = faces.get(i);
          cv.rectangle(dst, new cv.Point(f.x, f.y), new cv.Point(f.x + f.width, f.y + f.height), new cv.Scalar(124, 58, 237, 255), 3);
          if (p.eyes === '1') {
            const roi = g.roi(new cv.Rect(f.x, f.y, f.width, Math.round(f.height * 0.6)));
            cascades['haarcascade_eye.xml'].detectMultiScale(roi, eyes, 1.1, 6);
            for (let j = 0; j < eyes.size(); j++) { const e = eyes.get(j); cv.circle(dst, new cv.Point(f.x + e.x + e.width / 2, f.y + e.y + e.height / 2), e.width / 2, new cv.Scalar(16, 185, 129, 255), 2); }
            roi.delete();
          }
        }
        const n = faces.size();
        [g, faces, eyes].forEach(m => m.delete());
        return n ? T('{0} faces found.', n) : T('No face found. Try a photo with a face looking at the camera.');
      }
    },
    {
      id: 'cartoon', icon: '🖍️', title: 'Cartoon and pencil sketch',
      explain: 'Cartoon: a bilateral filter makes colours flat but keeps edges sharp, and adaptiveThreshold draws thick black lines. Sketch: the grey picture is divided by a blurred, inverted copy of itself ("colour dodge").',
      fns: 'bilateralFilter, medianBlur, adaptiveThreshold, divide, GaussianBlur', controls: [{ id: 'style', label: 'Style', type: 'select', options: [['cartoon', 'Cartoon'], ['sketch', 'Pencil sketch']], value: 'cartoon' }, { id: 'lines', label: 'Line strength', min: 3, max: 21, value: 9 }],
      run(src, dst, p) {
        const g = gray(src);
        if (p.style === 'sketch') {
          const inv = new cv.Mat(), blur = new cv.Mat();
          cv.bitwise_not(g, inv); cv.GaussianBlur(inv, blur, new cv.Size(21, 21), 0); cv.bitwise_not(blur, blur);
          cv.divide(g, blur, dst, 256); [inv, blur, g].forEach(m => m.delete()); return;
        }
        const rgb = new cv.Mat(), smooth = new cv.Mat(), edges = new cv.Mat();
        cv.cvtColor(src, rgb, cv.COLOR_RGBA2RGB);
        cv.bilateralFilter(rgb, smooth, 9, 75, 75);
        cv.medianBlur(g, g, 7);
        cv.adaptiveThreshold(g, edges, 255, cv.ADAPTIVE_THRESH_MEAN_C, cv.THRESH_BINARY, odd(p.lines), 2);
        cv.cvtColor(edges, edges, cv.COLOR_GRAY2RGB);
        cv.bitwise_and(smooth, edges, dst);
        [g, rgb, smooth, edges].forEach(m => m.delete());
      }
    },
    {
      id: 'colors', icon: '🌈', title: 'Main colours (k-means)',
      explain: 'k-means puts every pixel into one of k groups so that the pixels of a group have colours close to each other. The middle of each group is one main colour, and the size of the group is its share of the picture.',
      fns: 'resize, kmeans', controls: [{ id: 'k', label: 'Number of colours (k)', min: 2, max: 8, value: 5 }],
      run(src, dst, p) {
        const small = new cv.Mat(); const scale = Math.min(1, 120 / Math.max(src.cols, src.rows));
        cv.resize(src, small, new cv.Size(Math.max(1, Math.round(src.cols * scale)), Math.max(1, Math.round(src.rows * scale))), 0, 0, cv.INTER_AREA);
        const n = small.rows * small.cols, data = new cv.Mat(n, 3, cv.CV_32F);
        for (let i = 0; i < n; i++) for (let c = 0; c < 3; c++) data.floatPtr(i, c)[0] = small.data[i * 4 + c];
        const labels = new cv.Mat(), centers = new cv.Mat();
        cv.kmeans(data, p.k, labels, new cv.TermCriteria(cv.TermCriteria_EPS + cv.TermCriteria_MAX_ITER, 20, 1.0), 3, cv.KMEANS_PP_CENTERS, centers);
        const counts = new Array(p.k).fill(0);
        for (let i = 0; i < n; i++) counts[labels.intAt(i, 0)]++;
        const cols = []; for (let j = 0; j < p.k; j++) cols.push({ c: [centers.floatAt(j, 0), centers.floatAt(j, 1), centers.floatAt(j, 2)], share: counts[j] / n });
        cols.sort((a, b) => b.share - a.share);
        src.copyTo(dst);
        let x = 0; const barH = Math.max(30, Math.round(dst.rows * 0.1));
        cols.forEach(col => { const w = Math.round(col.share * dst.cols); cv.rectangle(dst, new cv.Point(x, dst.rows - barH), new cv.Point(x + w, dst.rows), new cv.Scalar(col.c[0], col.c[1], col.c[2], 255), -1); x += w; });
        [small, data, labels, centers].forEach(m => m.delete());
        const sw = document.createElement('div'); sw.className = 'swatches';
        cols.forEach(col => { const s = document.createElement('span'); s.style.background = hex(...col.c); s.textContent = hex(...col.c) + ' ' + Math.round(col.share * 100) + '%'; sw.appendChild(s); });
        return sw;
      }
    },
    {
      id: 'upscale', icon: '🔍', title: 'Bigger and sharper',
      explain: 'resize with INTER_CUBIC makes new pixels from the 16 pixels around them; then an "unsharp mask" adds back some of the difference between the picture and a blurred copy. It looks sharper, but it cannot invent details that the photo never had (that needs a trained AI model).',
      fns: 'resize (INTER_CUBIC), GaussianBlur, addWeighted', controls: [{ id: 's', label: 'Times bigger', min: 1, max: 4, value: 2 }, { id: 'amount', label: 'Sharpening', min: 0, max: 20, value: 6 }],
      run(src, dst, p) {
        const big = new cv.Mat(), blur = new cv.Mat();
        const s = Math.min(p.s, Math.floor(3000 / Math.max(src.cols, src.rows)) || 1);
        cv.resize(src, big, new cv.Size(src.cols * s, src.rows * s), 0, 0, cv.INTER_CUBIC);
        cv.GaussianBlur(big, blur, new cv.Size(0, 0), 2.0);
        const a = p.amount / 10; cv.addWeighted(big, 1 + a, blur, -a, 0, dst);
        big.delete(); blur.delete();
        return T('{0} × {1} pixels now (was {2} × {3}).', dst.cols, dst.rows, src.cols, src.rows);
      }
    }
  ];

  function biggestQuad(src) {
    const g = gray(src), e = new cv.Mat(), cs = new cv.MatVector(), h = new cv.Mat();
    cv.GaussianBlur(g, g, new cv.Size(5, 5), 0); cv.Canny(g, e, 50, 150);
    const k = cv.Mat.ones(3, 3, cv.CV_8U); cv.dilate(e, e, k, new cv.Point(-1, -1), 2); k.delete();
    cv.findContours(e, cs, h, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE);
    let best = null, bestA = src.cols * src.rows * 0.15;
    for (let i = 0; i < cs.size(); i++) {
      const c = cs.get(i), a = cv.contourArea(c);
      if (a > bestA) {
        const ap = new cv.Mat(); cv.approxPolyDP(c, ap, 0.02 * cv.arcLength(c, true), true);
        if (ap.rows === 4) { bestA = a; best = []; for (let j = 0; j < 4; j++) best.push({ x: ap.data32S[j * 2], y: ap.data32S[j * 2 + 1] }); }
        ap.delete();
      }
      c.delete();
    }
    [g, e, cs, h].forEach(m => m.delete());
    if (!best) return null;
    const s = best.map(p => p.x + p.y), d = best.map(p => p.y - p.x);
    return [best[s.indexOf(Math.min(...s))], best[d.indexOf(Math.min(...d))], best[s.indexOf(Math.max(...s))], best[d.indexOf(Math.max(...d))]];
  }

  async function cascade(name) {
    if (cascades[name]) return;
    const r = await fetch('/vendor/haar/' + name);
    const data = new Uint8Array(await r.arrayBuffer());
    try { cv.FS_unlink('/' + name); } catch (e) { /* not there yet */ }
    cv.FS_createDataFile('/', name, data, true, false, false);
    const c = new cv.CascadeClassifier();
    c.load(name);
    cascades[name] = c;
  }

  // ------------------------------------------------------------ the page
  function setParam(id, v) { params[id] = v; const el = $('p_' + id); if (el) { el.value = v; const o = $('o_' + id); if (o) o.textContent = v; } render(); }

  function buildTabs() {
    const box = $('vlTabs');
    TOOLS.forEach(t => {
      const b = document.createElement('button');
      b.type = 'button'; b.setAttribute('role', 'tab'); b.dataset.tool = t.id; b.textContent = t.icon + ' ' + T(t.title);
      b.addEventListener('click', () => choose(t.id));
      box.appendChild(b);
    });
  }

  async function choose(id) {
    tool = TOOLS.find(t => t.id === id) || TOOLS[0];
    document.querySelectorAll('#vlTabs [role=tab]').forEach(b => b.setAttribute('aria-selected', String(b.dataset.tool === tool.id)));
    $('vlTitle').textContent = tool.icon + ' ' + T(tool.title);
    $('vlExplain').textContent = T(tool.explain);
    $('vlFns').textContent = tool.fns;
    clicks = [];
    params = {};
    const box = $('vlControls'); box.innerHTML = '';
    (tool.controls || []).forEach(c => {
      params[c.id] = c.type === 'select' ? c.value : Number(c.value);
      const lab = document.createElement('label');
      const span = document.createElement('span'); span.textContent = T(c.label);
      let input;
      if (c.type === 'select') {
        input = document.createElement('select');
        c.options.forEach(([v, l]) => { const o = document.createElement('option'); o.value = v; o.textContent = T(l); input.appendChild(o); });
        input.value = c.value;
        input.addEventListener('change', () => { params[c.id] = input.value; render(); });
      } else {
        input = document.createElement('input'); input.type = 'range'; input.min = c.min; input.max = c.max; input.value = c.value;
        const o = document.createElement('output'); o.id = 'o_' + c.id; o.textContent = c.value; span.append(' ', o);
        input.addEventListener('input', () => { params[c.id] = Number(input.value); o.textContent = input.value; render(); });
      }
      input.id = 'p_' + c.id;
      lab.append(span, input); box.appendChild(lab);
    });
    if (tool.prepare && cv) { say(T('Loading the model…')); try { await tool.prepare(); say(''); } catch (e) { say(T('The model could not be loaded.')); } }
    history.replaceState(null, '', '#' + tool.id);
    render();
  }

  function say(text) { stateEl.textContent = text || ''; }

  function render() {
    if (!cv || !input || !tool || busy) return;
    if (tool.prepare && tool.id === 'faces' && !cascades['haarcascade_frontalface_default.xml']) return;
    busy = true;
    const dst = new cv.Mat();
    let info;
    try {
      info = tool.run(input, dst, params);
      cv.imshow(out, dst);
    } catch (e) { info = T('This tool failed on this picture.'); console.error(e); }
    dst.delete();
    busy = false;
    const box = $('vlInfo');
    box.hidden = !info; box.innerHTML = '';
    if (info instanceof HTMLElement) box.appendChild(info); else if (info) box.textContent = info;
    $('vlSave').disabled = false;
  }

  function setInput(source) {
    const c = CW.toCanvas(source, live ? 640 : 1200);
    if (input) input.delete();
    input = cv.imread(c);
    clicks = [];
    render();
  }

  out.addEventListener('click', ev => {
    if (!tool || !tool.click || !input) return;
    const r = out.getBoundingClientRect();
    const sx = input.cols / r.width, sy = input.rows / r.height;
    if (tool.id === 'warp' && clicks.length >= 4) clicks = [];
    tool.click(Math.round((ev.clientX - r.left) * sx), Math.round((ev.clientY - r.top) * sy));
  });

  $('vlSample').addEventListener('click', () => { stopLive(); setInput($('vlSampleImg')); });
  $('vlFile').addEventListener('change', async e => {
    const f = e.target.files[0]; e.target.value = '';
    if (!f) return;
    try { stopLive(); setInput(await CW.fileToImage(f)); } catch (err) { say(err.message); }
  });
  $('vlCam').addEventListener('click', async () => {
    if (live) { stopLive(); return; }
    try {
      await CW.startCamera(video, 'user'); live = true; $('vlCam').textContent = '⏹ ' + T('Stop the camera');
      const loop = () => { if (!live) return; if (video.readyState >= 2) setInput(video); setTimeout(() => requestAnimationFrame(loop), 120); };
      loop();
    } catch (err) { say(err.message || T('The camera is not allowed.')); }
  });
  function stopLive() { if (!live) return; live = false; CW.stopCamera(video); $('vlCam').textContent = '🎥 ' + T('Live camera'); }
  $('vlSave').addEventListener('click', () => out.toBlob(b => { const a = document.createElement('a'); a.href = URL.createObjectURL(b); a.download = 'visionlab-' + (tool ? tool.id : 'result') + '.png'; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000); }, 'image/png'));

  buildTabs();
  CW.loadCV().then(async c => {
    cv = c; say('');
    const img = $('vlSampleImg');
    if (!img.complete) await new Promise(r => { img.onload = r; img.onerror = r; });
    const first = (location.hash || '').slice(1);
    setInput(img);
    await choose(TOOLS.some(t => t.id === first) ? first : 'shapes');
  }).catch(e => say(e.message || T('OpenCV.js could not be loaded.')));
})();
