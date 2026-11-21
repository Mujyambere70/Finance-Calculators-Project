/* CalcWise can be installed on a phone (PWA, version 2). The service worker keeps the styles and scripts,
   so pages you opened before still load with a weak connection. */
if ('serviceWorker' in navigator && location.protocol === 'https:') {
  navigator.serviceWorker.register('/sw.js').catch(() => { /* not important */ });
}
