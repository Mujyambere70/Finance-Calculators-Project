/* CalcWise service worker: static files from the cache, pages from the network (cache as fallback). */
const CACHE = 'calcwise-v2';
const SHELL = ['/', '/static/style.css', '/static/app.js', '/static/conv.js', '/static/sci.js', '/static/gen.js',
  '/static/compare.js', '/static/img/logo.png', '/static/img/favicon.png'];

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
      || url.pathname.startsWith('/admin') || url.pathname.startsWith('/account')) return;
  if (url.pathname.startsWith('/static/')) {
    e.respondWith(caches.match(e.request).then(hit => hit || fetch(e.request).then(r => {
      const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy)); return r;
    })));
    return;
  }
  e.respondWith(fetch(e.request).then(r => {
    if (r.ok && r.headers.get('content-type')?.includes('text/html')) {
      const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy));
    }
    return r;
  }).catch(() => caches.match(e.request).then(hit => hit || caches.match('/'))));
});
