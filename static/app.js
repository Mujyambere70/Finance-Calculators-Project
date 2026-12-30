/* CalcWise - front end. Sends the form to the Python API, then draws the answer, chart and table. */
(() => {
  'use strict';
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const csrf = $('meta[name=csrf-token]').content;
  // translations (version 1.2): window.I18N comes from /i18n/<lang>.js; T('{0} months', 5) fills the gaps
  const I18N = window.I18N || {};
  const T = (text, ...args) => args.reduce((o, a, i) => o.split('{' + i + '}').join(a), I18N[text] || text);
  window.T = T;
  // "Are you sure?" for forms with data-confirm (no inline JavaScript, so the CSP can forbid it)
  document.addEventListener('submit', e => {
    const msg = e.target.dataset && e.target.dataset.confirm;
    if (msg && !confirm(msg)) e.preventDefault();
  }, true);
  $$('[data-print]').forEach(b => b.addEventListener('click', () => window.print()));

  // ------------------------------------------------------------------ currency
  const LOCALES = JSON.parse(document.getElementById('currency')?.dataset.locales || '{}');
  const store = {
    get(k, d) { try { return localStorage.getItem(k) || d; } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* private mode */ } },
  };
  const siteDefault = document.body.dataset.currency || 'RWF';
  let currency = store.get('cw_currency', siteDefault);
  if (!LOCALES[currency]) currency = LOCALES[siteDefault] ? siteDefault : 'RWF';
  // version 1.3: a tax calculator always works in the currency of its tax table (KES for Kenya, INR for India ...)
  const fixedCur = document.querySelector('#calcForm')?.dataset.fixedCurrency;
  if (fixedCur && LOCALES[fixedCur]) currency = fixedCur;
  // shillings, francs etc. have no cents: use the currency's own number of decimals
  const decimals = () => { try { return new Intl.NumberFormat('en', { style: 'currency', currency }).resolvedOptions().maximumFractionDigits; } catch (e) { return 2; } };
  const fmtMoney = (v, digits = 2) => {
    if (v === null || v === undefined || isNaN(v)) return '—';
    digits = Math.min(digits, decimals());
    try {
      return new Intl.NumberFormat(LOCALES[currency] || 'en', {
        style: 'currency', currency, maximumFractionDigits: digits, minimumFractionDigits: digits,
      }).format(v);
    } catch (e) {                                   // e.g. USDT is not an ISO code
      return new Intl.NumberFormat('en-US', { maximumFractionDigits: digits }).format(v) + ' ' + currency;
    }
  };
  const fmtShort = v => {
    const a = Math.abs(v);
    const n = a >= 1e9 ? (v / 1e9).toFixed(1) + 'B' : a >= 1e6 ? (v / 1e6).toFixed(1) + 'M' : a >= 1e3 ? (v / 1e3).toFixed(0) + 'K' : Math.round(v);
    return symbol() + n;
  };
  const symbol = () => {
    try {
      return (0).toLocaleString(LOCALES[currency] || 'en', { style: 'currency', currency, currencyDisplay: 'narrowSymbol', maximumFractionDigits: 0 })
        .replace(/[\d\s.,\u00a0]/g, '') || currency;
    } catch (e) { return currency; }
  };
  // inputs always use ',' for thousands and '.' for decimals, so typing is never ambiguous
  const fmtNum = v => new Intl.NumberFormat(currency === 'INR' ? 'en-IN' : 'en-US', { maximumFractionDigits: 2 }).format(v);
  const LANG = document.documentElement.lang || 'en';
  const fmtDate = s => s ? new Date(s + 'T00:00').toLocaleDateString(LANG === 'en' ? 'en-GB' : LANG, { month: 'short', year: 'numeric' }) : '—';

  const curSelect = $('#currency');
  curSelect.value = currency;
  if (fixedCur && LOCALES[fixedCur]) { curSelect.disabled = true; curSelect.title = T('The tax table is in {0}.', fixedCur); }
  curSelect.addEventListener('change', () => {
    currency = curSelect.value;
    store.set('cw_currency', currency);
    applyCurrency();
    if (window.lastResult && typeof render === 'function') render(window.lastResult);
    document.dispatchEvent(new CustomEvent('cw:currency'));
  });
  function applyCurrency() {
    $$('.cur-symbol').forEach(s => s.textContent = symbol());
    $$('.saved-item').forEach(card => {
      $$('.money', card).forEach(b => b.textContent = fmtMoney(+b.dataset.value, 0));
      $$('.pct', card).forEach(b => b.textContent = (+b.dataset.value).toFixed(2) + ' %');
    });
    $$('.money-input').forEach(i => { if (document.activeElement !== i) prettify(i); });
  }

  // ------------------------------------------------------------------ small UI helpers
  $('#menuBtn')?.addEventListener('click', () => $('#nav').classList.toggle('open'));
  const toast = msg => {
    const t = $('#toast'); if (!t) return;
    t.textContent = msg; t.classList.add('show');
    clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove('show'), 2600);
  };
  const raw = v => String(v).replace(/[^\d.\-]/g, '');
  function prettify(input) {
    const v = raw(input.value);
    if (v !== '' && !isNaN(v)) input.value = fmtNum(+v);
  }

  applyCurrency();
  window.CW = { $, $$, T, csrf, fmtMoney, fmtShort, fmtDate, raw, prettify, toast, cur: () => currency };

  // ------------------------------------------------------------------ version 1.4: dark mode, embed code, saved search
  const themeBtn = $('#themeBtn');
  const showTheme = () => { if (themeBtn) themeBtn.textContent = document.documentElement.dataset.theme === 'dark' ? '☀' : '🌙'; };
  themeBtn?.addEventListener('click', () => {
    const t = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = t; store.set('cw_theme', t); showTheme();
  });
  showTheme();
  $$('textarea[data-select]').forEach(t => t.addEventListener('focus', () => t.select()));
  const search = $('#savedSearch');
  if (search) {
    let tag = '';
    const filter = () => {
      const q = search.value.trim().toLowerCase();
      $$('.saved-item[data-search]').forEach(card => {
        const tags = (card.dataset.tags || '').split(',').map(x => x.trim());
        card.hidden = (q && !card.dataset.search.includes(q)) || (tag && !tags.includes(tag));
      });
    };
    search.addEventListener('input', filter);
    $$('.tag-row .tag').forEach(b => b.addEventListener('click', () => {
      tag = b.dataset.tag; $$('.tag-row .tag').forEach(x => x.classList.toggle('on', x === b)); filter();
    }));
  }
  const form = $('#calcForm');
  if (!form) return;                        // pages without a calculator stop here

  const kind = form.dataset.kind;
  const defaults = Object.fromEntries(new FormData(form));

  $$('.money-input').forEach(i => {
    i.addEventListener('focus', () => { i.value = raw(i.value); });
    i.addEventListener('blur', () => prettify(i));
  });
  $$('.range').forEach(r => {
    const input = document.getElementById(r.dataset.for);
    r.addEventListener('input', () => { input.value = r.value; schedule(); });
    input.addEventListener('input', () => { r.value = input.value; });
  });
  $$('.presets button').forEach(b => b.addEventListener('click', () => {
    document.getElementById(b.dataset.set).value = b.dataset.value; schedule();
  }));
  $$('.unit-toggle').forEach(t => {
    const hidden = form.elements[t.dataset.unit];
    const set = v => { hidden.value = v; $$('button', t).forEach(b => b.classList.toggle('on', b.dataset.v === v)); };
    set(hidden.value || 'years');
    $$('button', t).forEach(b => b.addEventListener('click', () => {
      const input = $('input', t.parentElement);
      if (hidden.value !== b.dataset.v) {           // convert the number so the meaning stays the same
        input.value = b.dataset.v === 'months' ? input.value * 12 : Math.max(1, Math.round(input.value / 12));
      }
      set(b.dataset.v); schedule();
    }));
  });
  function conditions() {
    $$('[data-show-if]').forEach(f => {
      const [name, val] = f.dataset.showIf.split('=');
      f.hidden = (form.elements[name].value !== val);
    });
  }

  const readForm = () => {
    const data = {};
    for (const [k, v] of new FormData(form)) data[k] = form.elements[k]?.classList?.contains('money-input') ? raw(v) : v;
    if (kind === 'tax-rw' && data.payroll_year === 'current')
      data.payroll_year = String(new Date(Date.now() + 2 * 3600000).getUTCFullYear());
    return data;
  };

  // ------------------------------------------------------------------ talk to the API
  let timer, seq = 0;
  const schedule = () => { clearTimeout(timer); timer = setTimeout(calc, 250); };
  form.addEventListener('input', schedule);
  form.addEventListener('change', () => { conditions(); schedule(); });
  form.addEventListener('submit', e => { e.preventDefault(); calc(); });
  $('#resetBtn').addEventListener('click', () => {
    for (const [k, v] of Object.entries(defaults)) {
      const el = form.elements[k];
      if (el instanceof RadioNodeList) el.value = v; else if (el) el.value = v;
    }
    $$('.range').forEach(r => r.value = document.getElementById(r.dataset.for).value);
    $$('.unit-toggle button').forEach(b => b.classList.toggle('on', b.dataset.v === 'years'));
    $$('.money-input').forEach(prettify); conditions(); calc();
  });

  async function calc() {
    const my = ++seq;
    $$('.field').forEach(f => f.classList.remove('bad'));
    let r;
    try {
      // version 1.4: an embedded calculator (on another website) uses the public API - it has no CalcWise session there
      const url = form.dataset.api === 'v1' ? `/api/v1/calc/${kind}` : `/api/calc/${kind}`;
      r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, 'X-Count': my === 1 ? '1' : '0' }, body: JSON.stringify(readForm()) });
    } catch (e) { r = null; }
    if (my !== seq) return;                         // an older answer came late - ignore it
    // version 1.4: no internet (or the server is down) - the same maths runs on this device (static/offline_calc.js)
    if (!r || r.status >= 500) { await calcHere(my); return; }
    const data = await r.json();
    if (!r.ok) {
      for (const [field, msg] of Object.entries(data.errors || {})) {
        const f = $(`.field[data-field="${field}"]`) || $(`.field[data-field="term"]`);
        if (f) { f.classList.add('bad'); $('.err', f).textContent = msg; }
      }
      if (data.error) toast(data.error);
      $('#results').classList.add('stale');
      return;
    }
    $('#results').classList.remove('stale');
    window.lastResult = data;
    render(data);
  }

  // version 1.4: a message of calculators.py in the visitor's language ("{0} must be at least {1}." and its gaps)
  const TP = msg => {
    if (I18N[msg]) return I18N[msg];
    for (const [k, v] of Object.entries(I18N)) {
      if (!k.includes('{0}')) continue;
      const re = new RegExp('^' + k.replace(/[.*+?^$()|[\]\\]/g, '\\$&').replace(/\{(\d)\}/g, '(.+?)') + '$');
      const m = re.exec(msg);
      if (m) return m.slice(1).reduce((o, a, i) => o.split('{' + i + '}').join(I18N[a] || a), v);
    }
    return msg;
  };
  let toldOffline = false, taxTablesReady = Promise.resolve();
  // version 1.5: the tax tables for the tax calculators without internet (the service worker keeps /tax-tables.json)
  if (kind && kind.startsWith('tax-') && window.OfflineCalc && OfflineCalc.setTaxTables) {
    taxTablesReady = fetch('/tax-tables.json').then(r => r.ok ? r.json() : Promise.reject(r.status))
      .then(d => { OfflineCalc.setTaxTables(d); store.set('cw_tax_tables', JSON.stringify(d)); })
      .catch(() => { try { OfflineCalc.setTaxTables(JSON.parse(store.get('cw_tax_tables') || 'null')); } catch (e) { /* none yet */ } });
  }
  async function calcHere(my) {
    await taxTablesReady;
    if (my !== seq) return;
    if (!window.OfflineCalc || !OfflineCalc.supports(kind) || form.dataset.api === 'v1') {
      toast(T('No connection to the server.')); return;
    }
    $$('.field').forEach(f => f.classList.remove('bad'));
    let data;
    try { data = OfflineCalc.calculate(kind, readForm()); } catch (e) {
      const f = e.field && ($(`.field[data-field="${e.field}"]`) || $(`.field[data-field="term"]`));
      if (f) { f.classList.add('bad'); $('.err', f).textContent = TP(e.message); } else toast(TP(e.message));
      $('#results').classList.add('stale');
      return;
    }
    data.sentence = T(data.sentence);
    data.offline = true;
    $('#results').classList.remove('stale');
    window.lastResult = data;
    render(data);
    if (!toldOffline) { toldOffline = true; toast(T('No internet: the answer was worked out on this device.')); }
  }

  // ------------------------------------------------------------------ what each calculator shows
  // interest is orange, except on the loan page where orange is already the page colour
  const C1 = 'var(--accent)', C2 = kind === 'loan' ? '#6366f1' : '#f59e0b', C3 = '#94a3b8', C4 = '#0f172a';
  const pct = v => (v === null || v === undefined) ? '—' : (+v).toLocaleString(LANG, { maximumFractionDigits: 2 }) + ' %';
  const CONFIG = {
    investment: {
      big: 'final_value', label: 'Final value',
      kpis: s => [
        ['Total deposited', fmtMoney(s.total_deposited)], ['Interest earned', fmtMoney(s.total_interest), 'good'],
        ['Worth in today\'s money', fmtMoney(s.real_value), '', T('After inflation')],
        s.tax ? ['After tax on interest', fmtMoney(s.after_tax), '', T('{0} tax', fmtMoney(s.tax))] : null,
        ['Effective yearly rate', pct(s.effective_rate)], ['Money multiplied by', '×' + s.growth_multiple],
        s.other_type ? [T('With {0} interest', T(s.other_type.type)), fmtMoney(s.other_type.final_value), '',
          T('{0} difference', (s.final_value - s.other_type.final_value >= 0 ? '+' : '') + fmtMoney(s.final_value - s.other_type.final_value))] : null,
        s.range ? ['Bad case (1 in 10)', fmtMoney(s.range.low), 'warn', T('{0} % chance to end below your deposits', s.range.loss_chance)] : null,
        s.range ? ['Good case (1 in 10)', fmtMoney(s.range.high), 'good', T('middle case {0}', fmtMoney(s.range.mid))] : null,
        s.history && s.history.periods ? ['Worst real period', fmtMoney(s.history.worst), 'warn', T('starting in {0}', s.history.worst_start)] : null,
        s.history && s.history.periods ? ['Best real period', fmtMoney(s.history.best), 'good', T('starting in {0}', s.history.best_start)] : null,
        s.history && s.history.periods ? ['Real periods below the deposits', pct(s.history.below_deposits), '', T('{0} periods of {1}-{2}', s.history.periods, s.history.first, s.history.last)] : null,
      ],
      alert: s => s.history ? ['info', T('Real past years of {0}: on average the money grew {1} % a year ({2}-{3}). The past does not promise the future.',
        s.history.name, s.history.geo_mean, s.history.first, s.history.last)] : null,
      chart: d => ({
        title: 'Growth year by year', labels: d.schedule.map(r => T('Y') + r.year),
        series: [{ name: 'Deposits', color: C1, values: d.schedule.map(r => r.deposited) },
                 { name: 'Interest', color: C2, values: d.schedule.map(r => r.interest) }],
        line: { name: 'Value in today\'s money', color: C4, values: d.schedule.map(r => r.real_value) },
      }),
      table: d => ({ title: 'Year-by-year growth', cols: [['year', 'Year'], ['deposited', 'Deposited', 'm'], ['interest', 'Interest', 'm'], ['balance', 'Balance', 'm'], ['real_value', "Today's money", 'm']], rows: d.schedule }),
    },
    bond: {
      big: 'monthly_payment', label: 'Monthly repayment',
      kpis: s => [
        ['Loan amount', fmtMoney(s.loan_amount), '', T('{0} % deposit', s.deposit_percent)],
        s.monthly_total !== s.monthly_payment ? ['Total monthly cost', fmtMoney(s.monthly_total), '', T('incl. extra, tax, insurance')] : null,
        ['Total interest', fmtMoney(s.total_interest), 'bad'], ['Total repaid', fmtMoney(s.total_paid)],
        ['Loan paid off', fmtDate(s.payoff_date), '', T('{0} y {1} m', Math.floor(s.payoff_months / 12), s.payoff_months % 12)],
        s.months_saved ? ['Saved with extra payments', fmtMoney(s.interest_saved), 'good', T('{0} months earlier', s.months_saved)] : null,
        s.income_ratio !== null ? ['Share of your income', pct(s.income_ratio), { good: 'good', stretch: 'warn', risky: 'bad' }[s.affordability]] : null,
      ],
      alert: s => s.affordability === 'risky' ? ['bad', T('The home costs {0} % of your income. Above 36 % is risky - try a bigger deposit or a longer period.', s.income_ratio)]
        : s.affordability === 'stretch' ? ['warn', T('The home costs {0} % of your income - affordable but tight. 28 % or less is comfortable.', s.income_ratio)]
        : s.affordability === 'good' ? ['good', T('Good: the home costs {0} % of your income (28 % or less is comfortable).', s.income_ratio)] : null,
      chart: d => ({
        title: 'What you pay each year', labels: d.yearly.map(r => T('Y') + r.year),
        series: [{ name: 'Capital (loan) repaid', color: C1, values: d.yearly.map(r => r.principal) },
                 { name: 'Interest', color: C2, values: d.yearly.map(r => r.interest) }],
        line: { name: 'Loan balance', color: C4, values: d.yearly.map(r => r.balance), ownScale: true },
      }),
      table: d => loanTable(d),
    },
    loan: {
      big: 'monthly_payment', label: 'Monthly EMI',
      kpis: s => [
        ['Total interest', fmtMoney(s.total_interest), 'bad'], ['Processing fee', fmtMoney(s.fee)],
        ['Total you repay', fmtMoney(s.total_paid)], ['Real rate (APR)', pct(s.apr), 'warn', T('incl. the fee')],
        ['Interest share of repayments', pct(s.interest_share)],
      ],
      chart: d => ({ title: 'Where your money goes', donut: [
        { name: 'Loan amount', color: C1, value: d.schedule.reduce((a, r) => a + r.principal, 0) },
        { name: 'Interest', color: C2, value: d.summary.total_interest },
        { name: 'Fee', color: C3, value: d.summary.fee }] }),
      table: d => loanTable(d),
    },
    'savings-goal': {
      big: 'monthly_saving', label: 'Save every month',
      kpis: s => [
        ['Per week', fmtMoney(s.weekly_saving)], ['Your total deposits', fmtMoney(s.total_deposits)],
        ['Interest earned', fmtMoney(s.interest_earned), 'good'], ['Goal reached', fmtDate(s.goal_date), '', T('{0} months', s.months)],
      ],
      alert: s => s.already_reached ? ['good', T('Great news: your current savings already reach the goal with interest.')] : null,
      chart: d => ({
        title: 'Your savings over time', labels: d.schedule.map(r => d.summary.months <= 36 ? T('M') + r.month : r.month % 12 ? r.year + 'y' : T('Y') + r.month / 12),
        series: [{ name: 'Deposits', color: C1, values: d.schedule.map(r => r.deposited) },
                 { name: 'Interest', color: C2, values: d.schedule.map(r => Math.max(r.balance - r.deposited, 0)) }],
      }),
      table: d => ({ title: 'Progress', cols: [['month', 'Month'], ['deposited', 'Deposited', 'm'], ['balance', 'Savings', 'm']], rows: d.schedule }),
    },
    retirement: {
      big: 'at_retirement', label: 'Savings at retirement',
      kpis: s => [
        ['Monthly income it can pay', fmtMoney(s.monthly_income), 'good'], ['…in today\'s money', fmtMoney(s.monthly_income_today)],
        s.needed_pot !== null ? ['Savings needed', fmtMoney(s.needed_pot), '', T('for the income you want')] : null,
        s.gap !== null ? (s.gap > 0 ? ['Shortfall', fmtMoney(s.gap), 'bad', T('save {0} more a month', fmtMoney(s.extra_monthly))] : ['Surplus', fmtMoney(-s.gap), 'good']) : null,
        ['Years of saving · retired', s.years_saving + ' · ' + s.years_retired],
      ],
      alert: s => s.on_track === null ? null : s.on_track ? ['good', T('You are on track: your savings can pay the income you want for the whole plan.')]
        : ['bad', T('Not enough: at this income the money runs out at age {0}. Save {1} more every month, retire later or plan a smaller income.', s.money_lasts_until, fmtMoney(s.extra_monthly))],
      chart: d => ({
        title: 'Your savings by age', labels: d.schedule.map(r => r.age),
        series: [{ name: 'Saving years', color: C1, values: d.schedule.map(r => r.phase === 'saving' ? r.balance : 0) },
                 { name: 'Retired (spending)', color: C2, values: d.schedule.map(r => r.phase === 'retired' ? r.balance : 0) }],
      }),
      table: d => ({ title: 'Savings at each age', cols: [['age', 'Age'], ['phase', 'Phase', 't'], ['balance', 'Savings at year end', 'm']], rows: d.schedule }),
    },
    inflation: {
      big: 'future_price', label: 'Future price',
      kpis: s => [
        ['What the money will buy', fmtMoney(s.purchasing_power), 'bad', T('in today\'s prices')],
        ['Value lost', fmtMoney(s.loss), 'bad', pct(s.loss_percent)],
        ['Prices rise by', pct(s.total_rise)],
        s.doubling_years ? ['Prices double in', T('{0} years', s.doubling_years)] : null,
      ],
      chart: d => ({
        title: 'Price year by year', labels: d.schedule.map(r => T('Y') + r.year),
        series: [{ name: 'Future price', color: C1, values: d.schedule.map(r => r.price) }],
        line: { name: 'What the money buys', color: C4, values: d.schedule.map(r => r.buys) },
      }),
      table: d => ({ title: 'Year by year', cols: [['year', 'Year'], ['price', 'Price', 'm'], ['buys', 'What the money buys', 'm']], rows: d.schedule }),
    },
    // ---------------------------------------------------------------- version 1.4
    'debt-payoff': {
      big: 'payoff_months', label: 'Debt-free in', fmt: s => T('{0} months', s.payoff_months),
      kpis: s => [
        ['Debt-free date', fmtDate(s.payoff_date), 'good'], ['Total interest', fmtMoney(s.total_interest), 'bad'],
        ['Total you repay', fmtMoney(s.total_paid)], ['Paid every month', fmtMoney(s.monthly_budget), '', T('minimums + extra')],
        [T('With the {0} order', T(s.other_method.method)), T('{0} months', s.other_method.months), s.other_method.total_interest < s.total_interest ? 'warn' : '',
          T('{0} interest', fmtMoney(s.other_method.total_interest))],
        s.interest_saved ? ['Saved by the extra money', fmtMoney(s.interest_saved), 'good', T('{0} months earlier', s.months_saved)] : null,
      ],
      alert: (s, d) => ['good', T('Pay in this order: {0}.', d.order.map(o => `${o.name} (${fmtDate(o.date)})`).join(' → '))],
      chart: d => {
        const names = d.order.map(o => o.name), colors = [C1, C2, '#6366f1', '#0ea5e9', '#f43f5e', '#84cc16', C3, '#a855f7'];
        return { title: 'Debt left at the end of each year', labels: d.schedule.map(r => r.year ? T('Y') + r.year : T('Today')),
          series: names.map((n, i) => ({ name: n, color: colors[i % colors.length], values: d.schedule.map(r => r.debts[n] || 0) })) };
      },
      table: d => ({ title: 'Year by year', cols: [['year', 'Year'], ['paid', 'Paid', 'm'], ['interest', 'Interest', 'm'], ['balance', 'Debt left', 'm']], rows: d.schedule.slice(1) }),
    },
    'rent-vs-buy': {
      big: 'difference', label: s => s.better === 'buy' ? 'Buying leaves you more by' : 'Renting leaves you more by',
      kpis: s => [
        ['Net worth if you buy', fmtMoney(s.buy_worth), s.better === 'buy' ? 'good' : ''], ['Net worth if you rent', fmtMoney(s.rent_worth), s.better === 'rent' ? 'good' : ''],
        ['Monthly loan repayment', fmtMoney(s.monthly_payment), '', T('loan {0}', fmtMoney(s.loan_amount))],
        ['Owner costs in year 1', fmtMoney(s.first_year_cost), '', T('rent in year 1: {0}', fmtMoney(s.first_year_rent))],
        ['Buying wins from year', s.breakeven_year ? s.breakeven_year : T('not in {0} years', s.horizon), s.breakeven_year ? 'good' : 'warn'],
        ['Home value at the end', fmtMoney(s.home_value)],
      ],
      alert: s => s.better === 'buy' ? ['good', T('If you stay {0} years, buying makes you {1} richer than renting and investing the difference.', s.horizon, fmtMoney(s.difference))]
        : ['warn', T('If you stay {0} years, renting and investing the difference makes you {1} richer than buying.', s.horizon, fmtMoney(s.difference))],
      chart: d => ({ title: 'Net worth year by year', labels: d.schedule.map(r => T('Y') + r.year),
        series: [{ name: 'Net worth if you buy', color: C1, values: d.schedule.map(r => Math.max(0, r.buy_worth)) }],
        line: { name: 'Net worth if you rent', color: C4, values: d.schedule.map(r => r.rent_worth) } }),
      table: d => ({ title: 'Year by year', cols: [['year', 'Year'], ['home_value', 'Home value', 'm'], ['loan_left', 'Loan left', 'm'], ['buy_worth', 'If you buy', 'm'], ['rent_worth', 'If you rent', 'm'], ['rent', 'Rent a month', 'm']], rows: d.schedule }),
    },
    budget: {
      big: 'savings_pct', label: 'You save', fmt: s => pct(s.savings_pct),
      kpis: s => [
        ['Needs', pct(s.needs_pct), s.needs_pct > 50 ? 'warn' : 'good', T('50 % = {0}', fmtMoney(s.ideal_needs))],
        ['Wants', pct(s.wants_pct), s.wants_pct > 30 ? 'warn' : 'good', T('30 % = {0}', fmtMoney(s.ideal_wants))],
        ['Savings and debt', pct(s.savings_pct), s.savings_pct < 20 ? 'warn' : 'good', T('20 % = {0}', fmtMoney(s.ideal_savings))],
        ['Not planned', fmtMoney(s.left_over), s.left_over < 0 ? 'bad' : ''], ['Saved in a year', fmtMoney(s.savings_year), 'good'],
      ],
      alert: s => ({ over: ['bad', T('You plan {0} more than you earn. Lower the wants first.', fmtMoney(-s.left_over))],
        needs_high: ['warn', T('Needs take {0} % (the guide is 50 %). Look at rent, transport and phone plans.', s.needs_pct)],
        save_more: ['warn', T('You save {0} %. Try to reach 20 %: {1} a month.', s.savings_pct, fmtMoney(s.ideal_savings))],
        good: ['good', T('Well done: your budget fits the 50/30/20 rule.')] })[s.verdict],
      chart: d => ({ title: 'Where the money goes', center: 'take-home pay', donut: [
        { name: 'Needs', color: C1, value: d.schedule[0].amount }, { name: 'Wants', color: C2, value: d.schedule[1].amount },
        { name: 'Savings and debt', color: '#6366f1', value: d.schedule[2].amount },
        ...(d.summary.left_over > 0 ? [{ name: 'Not planned', color: C3, value: d.summary.left_over }] : [])] }),
      table: d => ({ title: 'You and the 50/30/20 rule', cols: [['part', 'Part', 't'], ['amount', 'You', 'm'], ['share', 'Share', '%'], ['target', 'Guide', '%'], ['ideal', 'Guide amount', 'm'], ['difference', 'Difference', 'm']], rows: d.schedule }),
    },
    vat: {
      big: 'gross_price', label: s => s.mode === 'add' ? 'Price with VAT' : 'Price without VAT', fmt: s => fmtMoney(s.mode === 'add' ? s.gross_price : s.net_price),
      kpis: s => [
        ['VAT', fmtMoney(s.vat), 'warn', pct(s.rate)], ['Price without VAT', fmtMoney(s.net_price)], ['Price with VAT', fmtMoney(s.gross_price)],
        s.quantity > 1 ? [T('Total for {0}', s.quantity), fmtMoney(s.gross_total), 'good', T('of which VAT {0}', fmtMoney(s.vat_total))] : null,
      ],
      chart: d => ({ title: 'Price and VAT', center: 'price with VAT', donut: [
        { name: 'Price without VAT', color: C1, value: d.summary.net_price }, { name: 'VAT', color: C2, value: d.summary.vat }] }),
      table: d => ({ title: 'The same price at other VAT rates', cols: [['rate', 'Rate', '%'], ['net', 'Without VAT', 'm'], ['vat', 'VAT', 'm'], ['gross', 'With VAT', 'm']], rows: d.schedule }),
    },
  };
  const TAX = {
    big: 'net', label: 'Net salary',
    kpis: s => [
      ['Gross salary', fmtMoney(s.gross)], ['Income tax', fmtMoney(s.tax), 'bad', T('{0} a year', fmtMoney(s.tax_year))],
      s.employee_contributions ? ['Your contributions', fmtMoney(s.employee_contributions), 'warn'] : null,
      s.before_tax ? ['Taken off before tax', fmtMoney(s.before_tax), '', T('contributions that lower the taxable income')] : null,
      s.deduction ? ['Standard deduction', fmtMoney(s.deduction)] : null,
      s.taxable != null ? ['Taxable income', fmtMoney(s.taxable)] : null,
      s.relief ? ['Personal relief', fmtMoney(s.relief), 'good', T('taken off the tax')] : null,
      s.rebate ? ['Rebate (87A)', fmtMoney(s.rebate), 'good'] : null,
      s.cess ? ['Cess', fmtMoney(s.cess), '', T('included in the income tax')] : null,
      s.surcharge ? ['Surcharge', fmtMoney(s.surcharge), 'warn', T('included in the income tax')] : null,
      s.allowances ? ['Cash allowances', fmtMoney(s.allowances), '', T('taxed, no pension on them')] : null,
      s.benefits_taxed != null ? ['Taxed benefits in kind', fmtMoney(s.benefits_taxed)] : null,
      s.rent_relief ? ['Rent relief', fmtMoney(s.rent_relief), 'good', T('not taxed')] : null,
      s.own_deductions ? ['Your deductions', fmtMoney(s.own_deductions), 'good'] : null,
      ['Average tax rate', pct(s.effective_rate)], ['Top band (marginal rate)', pct(s.marginal_rate), '', T('of the next {0} you earn', fmtMoney(100, 0))],
      ['Net a year', fmtMoney(s.net_year), 'good'],
      s.employer_contributions ? ['Cost for the employer', fmtMoney(s.employer_cost), '', T('incl. {0} employer contributions', fmtMoney(s.employer_contributions))] : null,
    ],
    alert: s => s.other_regime ? (s.other_regime.better === 'this'
      ? ['good', T('The {0} regime is better for you: {1} more net than the {2} regime.', T(s.regime), fmtMoney(s.net - s.other_regime.net), T(s.other_regime.regime))]
      : ['warn', T('The {0} regime would leave you {1} more: net {2}, tax {3}.', T(s.other_regime.regime), fmtMoney(s.other_regime.net - s.net), fmtMoney(s.other_regime.net), fmtMoney(s.other_regime.tax))]) : null,
    chart: d => ({ title: 'Where the gross salary goes', donut: [
      { name: 'Net salary', color: C1, value: d.summary.net },
      { name: 'Income tax', color: C2, value: d.summary.tax },
      ...d.contributions.map((c, i) => ({ name: c.name, color: [C3, '#64748b', '#cbd5e1'][i % 3], value: c.employee }))] }),
    table: d => ({ title: d.table.period === 'year' ? 'Tax bands (yearly income)' : 'Tax bands (monthly income)',
      cols: [['from', 'Band from', 'm'], ['to', 'Band to', 'm'], ['rate', 'Rate', '%'], ['taxed', 'Income in the band', 'm'], ['tax', 'Tax', 'm']], rows: d.schedule }),
  };
  if (kind && kind.startsWith('tax-')) CONFIG[kind] = TAX;

  let tableMode = 'year';
  function loanTable(d) {
    $('#tableMode').hidden = false;
    return tableMode === 'year'
      ? { title: 'Repayment schedule (yearly)', cols: [['year', 'Year'], ['paid', 'Paid', 'm'], ['principal', 'Capital', 'm'], ['interest', 'Interest', 'm'], ['balance', 'Balance left', 'm']], rows: d.yearly }
      : { title: 'Repayment schedule (monthly)', cols: [['month', '#'], ['date', 'Month', 'd'], ['payment', 'Payment', 'm'], ['principal', 'Capital', 'm'], ['interest', 'Interest', 'm'], ['balance', 'Balance left', 'm']], rows: d.schedule };
  }
  $$('#tableMode button').forEach(b => b.addEventListener('click', () => {
    tableMode = b.dataset.mode;
    $$('#tableMode button').forEach(x => x.classList.toggle('on', x === b));
    render(window.lastResult);
  }));

  // ------------------------------------------------------------------ render
  let currentTable;
  function render(d) {
    const cfg = CONFIG[kind], s = d.summary, inputs = readForm();
    $('#answerLabel').textContent = T(typeof cfg.label === 'function' ? cfg.label(s) : cfg.label);
    $('#answerBig').textContent = cfg.fmt ? cfg.fmt(s) : fmtMoney(s[cfg.big]);
    if (cfg.fmt && !['vat'].includes(kind)) $('#fxLine').hidden = true; else showFx(cfg.fmt ? (s.mode === 'add' ? s.gross_price : s.net_price) : s[cfg.big]);
    const isMoneyInput = k => form.elements[k]?.classList?.contains('money-input');
    $('#answerText').textContent = d.sentence.replace(/\{(\w+)\}/g, (_, k) =>
      k in s ? (typeof s[k] === 'number' && !/rate|apr|age|years|months|horizon|pct|quantity|count|year/.test(k) ? fmtMoney(s[k]) : k === 'apr' ? s[k] + ' %' : typeof s[k] === 'string' ? T(s[k]) : s[k])
        : k === 'extra' ? fmtMoney(d.extra) : isMoneyInput(k) ? fmtMoney(+inputs[k]) : T(inputs[k] ?? ''));
    const kp = cfg.kpis(s).filter(Boolean);
    const esc = v => String(v).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
    $('#kpis').innerHTML = kp.map(([label, value, tone = '', note = '']) =>
      `<div class="kpi ${tone}"><small>${esc(T(label))}</small><b>${esc(value)}</b>${note ? `<em>${esc(note)}</em>` : ''}</div>`).join('');
    const al = cfg.alert ? cfg.alert(s, d) : null, box = $('#alertBox');
    box.className = 'alert' + (al ? ' ' + al[0] : ' hidden'); box.textContent = al ? al[1] : '';
    if (d.table && $('#taxInfo')) {
      $('#taxInfo').innerHTML = `${esc(T('Tax table'))}: <b>${esc(d.table.name)}</b> · ${esc(T('valid from {0}', d.table.valid_from))}` +
        (d.table.source ? ` · <a href="${esc(d.table.source)}" target="_blank" rel="noopener">${esc(T('official source'))}</a>` : '') +
        (d.table.payroll_year ? ` · ${esc(T('Payroll year'))}: ${esc(d.table.payroll_year)}` : '') +
        (d.table.pension_rate !== undefined ? ` · RSSB: ${esc(d.table.pension_rate)}% + ${esc(d.table.pension_rate)}% · <a href="${esc(d.table.pension_source)}" target="_blank" rel="noopener">${esc(T('Pension rate source'))}</a>` : '') +
        (d.table.pension_editor_managed ? ` · ${esc(T('Editor-managed pension rates; verify the selected year.'))}` : '');
    }

    const ch = cfg.chart(d);
    $('#chartTitle').textContent = T(ch.title);
    if (ch.donut) donut($('#chart'), ch.donut, T(ch.title), ch.center); else bars($('#chart'), { ...ch, title: T(ch.title) });
    const legendItems = ch.donut || [...ch.series, ...(ch.line ? [{ ...ch.line, isLine: true }] : [])];
    $('#legend').innerHTML = legendItems.map(x => `<span><i class="${x.isLine ? 'ln' : ''}" style="background:${x.color}"></i>${esc(T(x.name))}</span>`).join('');
    rangeCard(d);

    currentTable = cfg.table(d);
    $('#tableTitle').textContent = T(currentTable.title);
    const cell = (v, t) => v === null && t === 'm' ? T('and above') : t === 'm' ? fmtMoney(v) : t === 'd' ? fmtDate(v) : t === '%' ? pct(v) : t === 't' ? T(String(v)) : v;
    $('#table').innerHTML = `<thead><tr>${currentTable.cols.map(c => `<th scope="col">${esc(T(c[1]))}</th>`).join('')}</tr></thead><tbody>` +
      currentTable.rows.map(r => `<tr>${currentTable.cols.map(c => `<td class="${c[2] === 'm' ? 'num' : ''}">${esc(cell(r[c[0]], c[2]))}</td>`).join('')}</tr>`).join('') + '</tbody>';
  }

  // ------------------------------------------------------------------ range of outcomes (Monte Carlo, version 1.2)
  function rangeCard(d) {
    const card = $('#rangeCard');
    if (!card) return;
    if (!d.spread) { card.hidden = true; return; }
    card.hidden = false;
    const box = $('#rangeChart'); box.innerHTML = '';
    const W = 720, H = 280, L = 64, R = 14, T0 = 14, B = 34, rows = d.spread;
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': T('Range of outcomes') }, box);
    const max = niceMax(Math.max(...rows.map(r => r.high), ...d.schedule.map(r => r.balance)));
    const x = i => L + (W - L - R) * (rows.length === 1 ? 0.5 : i / (rows.length - 1));
    const y = v => T0 + (H - T0 - B) * (1 - v / max);
    for (let k = 0; k <= 4; k++) {
      svgEl('line', { x1: L, x2: W - R, y1: y(max * k / 4), y2: y(max * k / 4), class: 'grid' }, svg);
      svgEl('text', { x: L - 8, y: y(max * k / 4) + 4, class: 'axis', 'text-anchor': 'end' }, svg).textContent = fmtShort(max * k / 4);
    }
    const band = rows.map((r, i) => `${x(i)},${y(r.high)}`).concat(rows.map((r, i) => `${x(i)},${y(r.low)}`).reverse()).join(' ');
    svgEl('polygon', { points: band, fill: 'var(--accent)', opacity: 0.16 }, svg);
    const line = (vals, attrs) => svgEl('polyline', { points: vals.map((v, i) => `${x(i)},${y(v)}`).join(' '), fill: 'none', 'stroke-width': 2.5, ...attrs }, svg);
    line(rows.map(r => r.mid), { stroke: 'var(--accent)' });
    line(d.schedule.map(r => r.balance), { stroke: C4, 'stroke-dasharray': '6 4' });
    const every = Math.ceil(rows.length / 12);
    rows.forEach((r, i) => {
      if (i % every === 0 || i === rows.length - 1) svgEl('text', { x: x(i), y: H - 12, class: 'axis', 'text-anchor': 'middle' }, svg).textContent = T('Y') + r.year;
      const c = svgEl('circle', { cx: x(i), cy: y(r.mid), r: rows.length > 30 ? 0 : 3, fill: 'var(--accent)' }, svg);
      svgEl('title', {}, c).textContent = `${T('Y')}${r.year}: ${fmtMoney(r.low)} – ${fmtMoney(r.high)}`;
    });
    const s = d.summary.range;
    $('#rangeText').textContent = T('In 8 of 10 simulated futures you end between {0} and {1}. The middle result is {2}; the plain calculation (no ups and downs) gives {3}.',
      fmtMoney(s.low), fmtMoney(s.high), fmtMoney(s.mid), fmtMoney(d.summary.final_value));
  }

  // ------------------------------------------------------------------ the answer in a second currency (live rate)
  let fxRates = null, fxLoading = null;
  const fxTo = $('#fxTo');
  if (fxTo) {
    fxTo.value = store.get('cw_fx_to', currency === 'USD' ? 'EUR' : 'USD');
    fxTo.addEventListener('change', () => { store.set('cw_fx_to', fxTo.value); if (window.lastResult) render(window.lastResult); });
  }
  function showFx(value) {
    if (!fxTo) return;
    if (!fxRates) {
      fxLoading = fxLoading || fetch('/api/rates').then(r => r.ok ? r.json() : null).then(d => { fxRates = d; return d; }).catch(() => null);
      fxLoading.then(d => { if (d) showFx(value); });
      return;
    }
    const a = fxRates.rates[currency], b = fxRates.rates[fxTo.value];
    if (!a || !b || fxTo.value === currency) { $('#fxLine').hidden = true; return; }
    const v = value * b / a, saved = currency;
    currency = fxTo.value;                 // format in the second currency
    $('#fxValue').textContent = fmtMoney(v);
    currency = saved;
    $('#fxLine').hidden = false;
  }

  // ------------------------------------------------------------------ SVG charts (no library)
  const NS = 'http://www.w3.org/2000/svg';
  function svgEl(tag, attrs, parent) {
    const e = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
    if (parent) parent.appendChild(e);
    return e;
  }
  function niceMax(v) {
    if (v <= 0) return 1;
    const p = 10 ** Math.floor(Math.log10(v)), n = v / p;
    return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
  }
  function bars(box, ch) {
    box.innerHTML = '';
    const W = 720, H = 300, L = 64, R = ch.line?.ownScale ? 64 : 14, TOP = 14, B = 34;
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': ch.title }, box);
    const totals = ch.labels.map((_, i) => ch.series.reduce((a, s) => a + s.values[i], 0));
    const lineMax = ch.line ? Math.max(...ch.line.values) : 0;
    const max = niceMax(Math.max(...totals, ch.line && !ch.line.ownScale ? lineMax : 0));
    const lmax = ch.line?.ownScale ? niceMax(lineMax) : max;
    const y = v => TOP + (H - TOP - B) * (1 - v / max), yl = v => TOP + (H - TOP - B) * (1 - v / lmax);
    for (let k = 0; k <= 4; k++) {
      const v = max * k / 4;
      svgEl('line', { x1: L, x2: W - R, y1: y(v), y2: y(v), class: 'grid' }, svg);
      svgEl('text', { x: L - 8, y: y(v) + 4, class: 'axis', 'text-anchor': 'end' }, svg).textContent = fmtShort(v);
      if (ch.line?.ownScale) svgEl('text', { x: W - R + 8, y: yl(lmax * k / 4) + 4, class: 'axis' }, svg).textContent = fmtShort(lmax * k / 4);
    }
    const n = ch.labels.length, step = (W - L - R) / n, bw = Math.max(2, Math.min(34, step * 0.66));
    const every = Math.ceil(n / 14);
    ch.labels.forEach((lab, i) => {
      let acc = 0;
      const x = L + step * i + (step - bw) / 2;
      ch.series.forEach(s => {
        const v = s.values[i];
        if (v > 0) {
          const r = svgEl('rect', { x, y: y(acc + v), width: bw, height: Math.max(0, y(acc) - y(acc + v)), rx: Math.min(4, bw / 4), fill: s.color, class: 'bar' }, svg);
          svgEl('title', {}, r).textContent = `${lab} · ${T(s.name)}: ${fmtMoney(v)}`;
        }
        acc += v;
      });
      if (i % every === 0 || i === n - 1) svgEl('text', { x: x + bw / 2, y: H - 12, class: 'axis', 'text-anchor': 'middle' }, svg).textContent = lab;
    });
    if (ch.line) {
      const pts = ch.line.values.map((v, i) => `${L + step * i + step / 2},${yl(v)}`).join(' ');
      svgEl('polyline', { points: pts, fill: 'none', stroke: ch.line.color, 'stroke-width': 2.5, 'stroke-linejoin': 'round', 'stroke-dasharray': '6 4' }, svg);
      ch.line.values.forEach((v, i) => {
        const c = svgEl('circle', { cx: L + step * i + step / 2, cy: yl(v), r: n > 30 ? 0 : 3, fill: ch.line.color }, svg);
        svgEl('title', {}, c).textContent = `${ch.labels[i]} · ${T(ch.line.name)}: ${fmtMoney(v)}`;
      });
    }
  }
  function donut(box, parts, title, center) {
    box.innerHTML = '';
    const total = parts.reduce((a, p) => a + p.value, 0) || 1;
    const svg = svgEl('svg', { viewBox: '0 0 720 300', role: 'img', 'aria-label': title }, box);
    const cx = 190, cy = 150, r = 110, w = 38;
    let a0 = -Math.PI / 2;
    parts.filter(p => p.value > 0).forEach(p => {
      const a1 = a0 + p.value / total * Math.PI * 2 - 0.0001;
      const large = a1 - a0 > Math.PI ? 1 : 0;
      const pt = a => `${cx + r * Math.cos(a)},${cy + r * Math.sin(a)}`;
      const path = svgEl('path', { d: `M${pt(a0)} A${r},${r} 0 ${large} 1 ${pt(a1)}`, fill: 'none', stroke: p.color, 'stroke-width': w }, svg);
      svgEl('title', {}, path).textContent = `${T(p.name)}: ${fmtMoney(p.value)}`;
      a0 = a1 + 0.0001;
    });
    svgEl('text', { x: cx, y: cy - 4, class: 'donut-big', 'text-anchor': 'middle' }, svg).textContent = fmtShort(total);
    svgEl('text', { x: cx, y: cy + 20, class: 'axis', 'text-anchor': 'middle' }, svg).textContent = T(center || (kind.startsWith('tax-') ? 'gross salary' : 'total repaid'));
    parts.forEach((p, i) => {
      const yy = 80 + i * 62;
      svgEl('rect', { x: 380, y: yy - 14, width: 16, height: 16, rx: 4, fill: p.color }, svg);
      svgEl('text', { x: 406, y: yy, class: 'dl' }, svg).textContent = T(p.name);
      svgEl('text', { x: 406, y: yy + 24, class: 'dv' }, svg).textContent = `${fmtMoney(p.value)}  ·  ${(p.value / total * 100).toFixed(1)} %`;
    });
  }

  // ------------------------------------------------------------------ CSV, share, save
  $('#csvBtn').addEventListener('click', () => {
    if (!currentTable) return;
    const esc = v => `"${String(v).replace(/"/g, '""')}"`;
    const lines = [currentTable.cols.map(c => esc(T(c[1]) + (c[2] === 'm' ? ` (${currency})` : ''))).join(',')]
      .concat(currentTable.rows.map(r => currentTable.cols.map(c => esc(r[c[0]])).join(',')));
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob(['﻿' + lines.join('\n')], { type: 'text/csv' }));
    a.download = `calcwise_${kind}_${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
  });
  $('#shareBtn')?.addEventListener('click', async () => {
    const url = location.origin + location.pathname + '?' + new URLSearchParams(readForm());
    try { await navigator.clipboard.writeText(url); toast(T('Share link copied.')); }
    catch (e) { prompt(T('Copy this link:'), url); }
  });
  const dlg = $('#saveDialog'), savedId = form.dataset.savedId;
  $('#saveBtn')?.addEventListener('click', () => {
    $('#saveName').value = form.dataset.savedName || '';
    $('#saveAsNewWrap').hidden = !savedId;
    dlg.showModal(); $('#saveName').focus();
  });
  dlg?.addEventListener('close', async () => {
    if (dlg.returnValue !== 'ok') return;
    const body = { kind, name: $('#saveName').value, inputs: readForm(), currency };
    if (savedId && !$('#saveAsNew').checked) body.id = savedId;
    const r = await fetch('/api/saved', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(body) });
    const data = await r.json();
    if (!r.ok) { toast(data.error || Object.values(data.errors || {})[0] || T('Could not save.')); return; }
    toast(data.updated ? T('Updated “{0}”.', data.name) : T('Saved as “{0}”. See My calculations.', data.name));
    if (!data.updated) setTimeout(() => location.href = `${location.pathname}?saved=${data.id}`, 900);
  });

  // ------------------------------------------------------------------ PDF report made on the server (version 1.2)
  $('#pdfBtn')?.addEventListener('click', () => {
    const f = document.createElement('form');
    f.method = 'post'; f.action = `/api/pdf/${kind}`; f.hidden = true;
    const add = (k, v) => { const i = document.createElement('input'); i.type = 'hidden'; i.name = k; i.value = v; f.appendChild(i); };
    Object.entries(readForm()).forEach(([k, v]) => add(k, v));
    add('currency', currency); add('csrf_token', csrf);
    document.body.appendChild(f); f.submit(); f.remove();
  });

  conditions();
  $$('.money-input').forEach(prettify);
  calc();
})();

/* version 1.5: an embedded calculator tells the page around it how tall it is, so widget.js can size the frame */
(() => {
  if (!document.body.classList.contains('embed') || window.parent === window || !window.ResizeObserver) return;
  let last = 0;
  new ResizeObserver(() => {
    const h = Math.ceil(document.documentElement.scrollHeight);
    if (Math.abs(h - last) > 2) { last = h; window.parent.postMessage({ calcwise: 'height', height: h, path: location.pathname }, '*'); }
  }).observe(document.body);
})();
