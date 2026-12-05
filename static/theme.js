/* CalcWise version 1.4 - choose light or dark before the page is drawn (no flash). The moon button in the header
   switches it; without a choice the setting of the phone or computer is used. */
(function () {
  var t = null;
  try { t = localStorage.getItem('cw_theme'); } catch (e) { /* private mode */ }
  if (t !== 'dark' && t !== 'light') t = window.matchMedia && matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  document.documentElement.setAttribute('data-theme', t);
})();
