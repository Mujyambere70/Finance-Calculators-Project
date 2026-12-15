/* CalcWise service worker (version 1.5).
   Static files: from the cache first. Pages: from the network, the cache when offline, and the /offline page when a
   page was never opened before. The cache name changes with every version, so old files are removed.
   Version 1.4: the ten calculators that work without internet (static/offline_calc.js) are kept at install, so they
   open and calculate in the bus, on a plane or in a village without network, even if they were never opened.
   Version 1.5: the seven salary tax calculators and /tax-tables.json too.
   Version 1.6: the style of the super app pages (v16.css). The big browser libraries (/vendor/...) are not kept here:
   the browser keeps them itself for 30 days. */
const CACHE = 'calcwise-1.6.1';
const V = '?v=1.6.1';
const CALCS = ['/calculator/investment', '/calculator/bond', '/calculator/loan', '/calculator/savings-goal',
  '/calculator/retirement', '/calculator/inflation', '/calculator/debt-payoff', '/calculator/rent-vs-buy',
  '/calculator/budget', '/calculator/vat',
  // version 1.5: the salary tax calculators and their tables
  '/calculator/tax-rw', '/calculator/tax-ru', '/calculator/tax-ke', '/calculator/tax-ug', '/calculator/tax-in',
  '/calculator/tax-tz', '/calculator/tax-ng', '/tax-tables.json'];
const SHELL = ['/', '/offline', '/static/style.css' + V, '/static/v16.css' + V, '/static/site.css' + V, '/static/sections.js' + V, '/static/app.js' + V, '/static/theme.js' + V, '/static/pwa.js' + V,
  '/static/offline_calc.js' + V, '/static/conv.js' + V, '/static/sci.js' + V, '/static/gen.js' + V, '/static/compare.js' + V,
  '/static/img/logo.png' + V, '/static/img/favicon.png' + V];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)
    // a calculator page that cannot be fetched now must not stop the install; it is kept when it is opened later
    .then(() => Promise.all(CALCS.map(u => c.add(u).catch(() => null)))))
    .then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin || url.pathname.startsWith('/api/')
      || url.pathname.startsWith('/admin') || url.pathname.startsWith('/account') || url.pathname.startsWith('/q/')
      || url.pathname.startsWith('/embed/') || url.pathname.startsWith('/auth/') || url.pathname.startsWith('/passkeys/')
      || url.pathname.startsWith('/verify/') || url.pathname === '/widget.js'
      // version 1.6: big libraries (the browser keeps them), the door and the organizer pages are never kept here;
      // tickets (/t/...) are kept, so a guest can show the QR code without internet
      || url.pathname.startsWith('/vendor/') || url.pathname.startsWith('/checkin/') || url.pathname.startsWith('/events/')) return;
  if (url.pathname.startsWith('/static/')) {
    e.respondWith(caches.match(e.request).then(hit => hit || fetch(e.request).then(r => {
      if (r.ok) { const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy)); }
      return r;
    })));
    return;
  }
  const keep = url.pathname.startsWith('/i18n/') || url.pathname === '/tax-tables.json';   // translations, tax tables (1.5)
  e.respondWith(fetch(e.request).then(r => {
    if (r.ok && (keep || r.headers.get('content-type')?.includes('text/html'))) {
      const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy));
    }
    return r;
  }).catch(() => caches.match(e.request, { ignoreSearch: keep }).then(hit => hit || (keep ? new Response('window.I18N={};', { headers: { 'Content-Type': 'application/javascript' } }) : caches.match('/offline')))));
});
