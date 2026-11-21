/* CalcWise back office: "are you sure?" questions and tabs for translations (no inline JavaScript). */
document.addEventListener('submit', e => {
  const btn = e.submitter, msg = (btn && btn.dataset.confirm) || e.target.dataset.confirm;
  if (msg && !confirm(msg)) e.preventDefault();
}, true);
