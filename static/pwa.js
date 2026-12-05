/* CalcWise can be installed on a phone or computer (PWA, version 1.2; version 1.4 adds the install button and an
   offline page). The service worker keeps the styles and scripts, so pages you opened before still load with a
   weak connection. */
if ('serviceWorker' in navigator && location.protocol === 'https:') {
  navigator.serviceWorker.register('/sw.js').catch(() => { /* not important */ });
}
(() => {
  const btn = document.getElementById('installBtn');
  let prompt = null;
  window.addEventListener('beforeinstallprompt', e => { e.preventDefault(); prompt = e; if (btn) btn.hidden = false; });
  btn?.addEventListener('click', async () => {
    if (!prompt) return;
    prompt.prompt();
    await prompt.userChoice.catch(() => null);
    prompt = null; btn.hidden = true;
  });
  window.addEventListener('appinstalled', () => { if (btn) btn.hidden = true; });
})();
