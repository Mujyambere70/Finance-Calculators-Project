/* CalcWise service worker (version 4).
   Static files: from the cache first. Pages: from the network, the cache when offline, and the /offline page when a
   page was never opened before. The cache name changes with every version, so old files are removed. */
const CACHE = 'calcwise-v4';
const V = '?v=4.0';
const SHELL = ['/', '/offline', '/static/style.css' + V, '/static/app.js' + V, '/static/theme.js' + V, '/static/pwa.js' + V,
  '/static/conv.js' + V, '/static/sci.js' + V, '/static/gen.js' + V, '/static/compare.js' + V,
  '/static/img/logo.png' + V, '/static/img/favicon.png' + V];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin || url.pathname.startsWith('/api/')
      || url.pathname.startsWith('/admin') || url.pathname.startsWith('/account') || url.pathname.startsWith('/q/')
      || url.pathname.startsWith('/embed/')) return;
  if (url.pathname.startsWith('/static/')) {
    e.respondWith(caches.match(e.request).then(hit => hit || fetch(e.request).then(r => {
      if (r.ok) { const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy)); }
      return r;
    })));
    return;
  }
  e.respondWith(fetch(e.request).then(r => {
    if (r.ok && r.headers.get('content-type')?.includes('text/html')) {
      const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy));
    }
    return r;
  }).catch(() => caches.match(e.request).then(hit => hit || caches.match('/offline'))));
});
