/* CalcWise version 1.4 (taxes: 1.5) - the calculators without internet.
   The same maths as calculators.py, line by line, so a phone in the bus or in the village still gets the answer when the
   server cannot be reached. tests/test_v1_4.py runs this file in Node.js and checks it against calculators.py with
   hundreds of inputs (the same numbers to the cent, the same error messages).
   Version 1.5: the salary tax calculators too, with the tables of /tax-tables.json (kept by the service worker).
   Not here: the range of outcomes (it needs the
   server's random numbers) and the real past returns (the data sets live in the database). */
(function (root) {
  'use strict';

  class CalcError extends Error {
    constructor(field, message) { super(message); this.field = field; this.message = message; }
  }

  // ------------------------------------------------------------------ Python's number habits
  // round(x, 2) of Python: the exact value of the float, and a tie (only x = n/8) goes to the even cent
  function r2(x) {
    x = x + 0;
    if (Number.isInteger(x * 8) && !Number.isInteger(x * 4)) {
      const y = x * 100, lo = Math.floor(y);
      return (lo % 2 === 0 ? lo : lo + 1) / 100;
    }
    const v = parseFloat(x.toFixed(2));
    return v === 0 ? 0 : v;
  }
  // round(x) of Python for whole numbers: a tie goes to the even number
  function pyRound(x) {
    const lo = Math.floor(x), d = x - lo;
    if (d > 0.5) return lo + 1;
    if (d < 0.5) return lo;
    return lo % 2 === 0 ? lo : lo + 1;
  }
  // f"{x:,g}" of Python (6 significant digits, thousands separated by commas)
  function fmtG(x) {
    if (x === 0) return '0';
    const exp = Math.floor(Math.log10(Math.abs(x)));
    let s = Number(x.toPrecision(6));
    if (exp < -4 || exp >= 6) {
      let [m, e] = s.toExponential(5).split('e');
      if (m.includes('.')) m = m.replace(/0+$/, '').replace(/\.$/, '');
      const n = parseInt(e, 10);
      return m + 'e' + (n < 0 ? '-' : '+') + String(Math.abs(n)).padStart(2, '0');
    }
    let [ip, fp] = String(s).split('.');
    const neg = ip.startsWith('-');
    if (neg) ip = ip.slice(1);
    ip = ip.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    return (neg ? '-' : '') + ip + (fp ? '.' + fp : '');
  }
  const FLOAT = /^[+-]?((\d+(_\d+)*)(\.(\d+(_\d+)*)?)?|\.\d+(_\d+)*)([eE][+-]?\d+(_\d+)*)?$/;
  function pyFloat(text) {
    const t = text.trim().toLowerCase();
    if (/^[+-]?(inf|infinity|nan)$/.test(t)) return NaN;      // float() takes them, but they are not finite
    if (!FLOAT.test(t)) return null;
    return Number(t.replace(/_/g, ''));
  }
  const has = (data, k) => Object.prototype.hasOwnProperty.call(data, k);

  function number(data, field, label, minimum, maximum, dflt, integer) {
    const raw = has(data, field) ? data[field] : dflt;
    if (raw === null || raw === undefined || raw === '') {
      if (dflt !== undefined && dflt !== null) return dflt;
      throw new CalcError(field, `${label} is required.`);
    }
    let value = typeof raw === 'number' ? raw : (typeof raw === 'string' ? pyFloat(raw.replace(/,/g, '').replace(/ /g, '')) : null);
    if (value === null) throw new CalcError(field, `${label} must be a number.`);
    if (!Number.isFinite(value)) throw new CalcError(field, `${label} must be a number.`);
    if (integer) {
      if (value !== Math.trunc(value)) throw new CalcError(field, `${label} must be a whole number.`);
      value = Math.trunc(value);
    }
    if (minimum !== undefined && minimum !== null && value < minimum) throw new CalcError(field, `${label} must be at least ${fmtG(minimum)}.`);
    if (maximum !== undefined && maximum !== null && value > maximum) throw new CalcError(field, `${label} must be at most ${fmtG(maximum)}.`);
    return value;
  }
  function choice(data, field, label, options, dflt) {
    const raw = has(data, field) ? data[field] : dflt;
    const value = String(raw || '').toLowerCase();
    if (!options.includes(value)) throw new CalcError(field, `Please choose a valid ${label.toLowerCase()}.`);
    return value;
  }

  // ------------------------------------------------------------------ dates (date.today() of the device)
  const iso = d => `${String(d.y).padStart(4, '0')}-${String(d.m).padStart(2, '0')}-${String(d.d).padStart(2, '0')}`;
  function today() { const n = new Date(); return { y: n.getFullYear(), m: n.getMonth() + 1, d: n.getDate() }; }
  function addMonths(start, months) {
    const t = start.m - 1 + months, y = Math.floor(t / 12), m = t - y * 12;
    return { y: start.y + y, m: m + 1, d: Math.min(start.d, 28) };
  }
  function realDate(text) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text);
    if (!m) return null;
    const d = { y: +m[1], m: +m[2], d: +m[3] };
    const days = new Date(d.y, d.m, 0).getDate();
    return d.y >= 1 && d.m >= 1 && d.m <= 12 && d.d >= 1 && d.d <= days ? d : null;
  }
  function monthValue(data, field) {
    const parts = String(data[field] || '').split('-').slice(0, 2);
    if (parts.length === 2 && /^\s*[+-]?\d+\s*$/.test(parts[0]) && /^\s*[+-]?\d+\s*$/.test(parts[1])) {
      const y = parseInt(parts[0], 10), m = parseInt(parts[1], 10);
      if (y >= 1 && y <= 9999 && m >= 1 && m <= 12) return { y, m, d: 1 };
    }
    const t = today();
    return { y: t.y, m: t.m, d: 1 };
  }

  const COMPOUNDING = { annually: 1, 'semi-annually': 2, quarterly: 4, monthly: 12, daily: 365 };
  const MAX_MONEY = 1e12;

  // ------------------------------------------------------------------ 1. investment
  function investment(data) {
    const principal = number(data, 'principal', 'Initial deposit', 0, MAX_MONEY);
    const rate = number(data, 'rate', 'Interest rate', 0, 100) / 100;
    const years = number(data, 'years', 'Number of years', 1, 100, undefined, true);
    const kind = choice(data, 'interest_type', 'Interest type', ['simple', 'compound'], 'compound');
    const freq = choice(data, 'compounding', 'Compounding', Object.keys(COMPOUNDING), 'annually');
    const monthly = number(data, 'monthly_deposit', 'Monthly deposit', 0, MAX_MONEY, 0);
    const inflation = number(data, 'inflation', 'Inflation', 0, 50, 0) / 100;
    const taxRate = number(data, 'tax_rate', 'Tax on interest', 0, 60, 0) / 100;
    number(data, 'volatility', 'Ups and downs (volatility)', 0, 60, 0);
    if (principal === 0 && monthly === 0) throw new CalcError('principal', 'Enter an initial deposit or a monthly deposit.');
    const n = COMPOUNDING[freq];
    const monthRate = Math.pow(1 + rate / n, n / 12) - 1;
    let balance = principal, deposited = principal, simpleInterest = 0;
    const rows = [];
    for (let month = 1; month <= years * 12; month++) {
      if (kind === 'simple') simpleInterest += deposited * rate / 12;
      else balance *= 1 + monthRate;
      balance += monthly;
      deposited += monthly;
      if (month % 12 === 0) {
        const value = kind === 'simple' ? deposited + simpleInterest : balance;
        rows.push({ year: month / 12, deposited: r2(deposited), interest: r2(value - deposited), balance: r2(value),
          real_value: r2(value / Math.pow(1 + inflation, month / 12)) });
      }
    }
    const last = rows[rows.length - 1], final = last.balance;
    const tax = Math.max(last.interest, 0) * taxRate;
    const effective = kind === 'compound' ? Math.pow(1 + rate / n, n) - 1 : rate;
    const model = choice(data, 'model', 'Kind of ups and downs', ['normal', 'fat', 'history'], 'normal');
    number(data, 'tail_df', 'Fat-tail degrees of freedom', 3, 30, 4, true);
    if (model === 'history' && kind === 'compound' && !data._compare) {
      throw new CalcError('model', 'Real past years need the internet. Choose another kind of ups and downs.');
    }
    const other = data._compare ? null : investment(Object.assign({}, data, { interest_type: kind === 'compound' ? 'simple' : 'compound', _compare: '1' }));
    return {
      summary: {
        final_value: final, total_deposited: last.deposited, total_interest: last.interest, real_value: last.real_value,
        effective_rate: r2(effective * 100), growth_multiple: last.deposited ? r2(final / last.deposited) : 0,
        other_type: other === null ? null : { type: kind === 'compound' ? 'simple' : 'compound', final_value: other.summary.final_value },
        tax: r2(tax), after_tax: r2(final - tax), range: null, history: null,
      },
      spread: null,
      sentence: 'After {years} years with {interest_type} interest at {rate}% a year you will have {final_value}: you put in {total_deposited} and earn {total_interest} interest.',
      schedule: rows,
    };
  }

  // ------------------------------------------------------------------ 2. home loan (bond)
  function payment(principal, annualRate, months) {
    const i = annualRate / 12;
    if (principal <= 0) return 0;
    if (i === 0) return principal / months;
    return (i * principal) / (1 - Math.pow(1 + i, -months));
  }
  function amortize(principal, annualRate, months, extra, start) {
    extra = extra || 0;
    const i = annualRate / 12, pay = payment(principal, annualRate, months);
    let balance = principal, totalInterest = 0, m = 0;
    const rows = [];
    if (!start) { const t = today(); start = { y: t.y, m: t.m, d: 1 }; }
    while (balance > 0.005 && m < months) {
      m += 1;
      const interest = balance * i;
      const part = Math.min(pay + extra - interest, balance);
      if (part <= 0) throw new CalcError('rate', 'The repayment does not even cover the interest.');
      balance -= part;
      totalInterest += interest;
      rows.push({ month: m, date: iso(addMonths(start, m - 1)), payment: r2(interest + part), interest: r2(interest),
        principal: r2(part), balance: r2(Math.max(balance, 0)) });
    }
    return [pay, rows, totalInterest];
  }
  function yearly(rows) {
    const out = new Map();
    for (const r of rows) {
      const y = Math.floor((r.month - 1) / 12) + 1;
      if (!out.has(y)) out.set(y, { year: y, paid: 0, interest: 0, principal: 0, balance: 0 });
      const o = out.get(y);
      o.paid += r.payment; o.interest += r.interest; o.principal += r.principal; o.balance = r.balance;
    }
    return [...out.values()].map(o => ({ year: o.year, paid: r2(o.paid), interest: r2(o.interest), principal: r2(o.principal), balance: r2(o.balance) }));
  }
  function bond(data) {
    const price = number(data, 'price', 'House price', 1, MAX_MONEY);
    const deposit = number(data, 'deposit', 'Deposit', 0, MAX_MONEY, 0);
    if (deposit >= price) throw new CalcError('deposit', 'The deposit must be smaller than the house price.');
    const rate = number(data, 'rate', 'Interest rate', 0, 50) / 100;
    const unit = choice(data, 'term_unit', 'Term unit', ['years', 'months'], 'years');
    const term = number(data, 'term', 'Repayment period', 1, unit === 'months' ? 600 : 50, undefined, true);
    const months = unit === 'years' ? term * 12 : term;
    const extra = number(data, 'extra', 'Extra monthly payment', 0, MAX_MONEY, 0);
    const tax = number(data, 'property_tax', 'Property tax per year', 0, MAX_MONEY, 0);
    const insurance = number(data, 'insurance', 'Home insurance per year', 0, MAX_MONEY, 0);
    const income = number(data, 'income', 'Monthly income', 0, MAX_MONEY, 0);
    let rawStart = String(data.start || '');
    if (rawStart.length === 7) rawStart += '-01';
    const t = today();
    const start = rawStart ? realDate(rawStart) : { y: t.y, m: t.m, d: 1 };
    if (!start) throw new CalcError('start', 'Please enter a valid start date.');
    const loanAmount = price - deposit;
    const [pay, rows, interest] = amortize(loanAmount, rate, months, extra, start);
    const baseInterest = extra ? amortize(loanAmount, rate, months)[2] : interest;
    const monthlyCost = pay + extra + (tax + insurance) / 12;
    const ratio = income ? monthlyCost / income * 100 : null;
    const s = {
      loan_amount: r2(loanAmount), deposit_percent: r2(deposit / price * 100), monthly_payment: r2(pay),
      monthly_total: r2(monthlyCost), total_interest: r2(interest), total_paid: r2(loanAmount + interest), months,
      payoff_months: rows.length, payoff_date: rows[rows.length - 1].date, interest_saved: r2(baseInterest - interest),
      months_saved: months - rows.length, income_ratio: ratio !== null ? r2(ratio) : null,
      affordability: ratio === null ? null : (ratio <= 28 ? 'good' : ratio <= 36 ? 'stretch' : 'risky'),
    };
    let sentence = 'Your monthly bond repayment is {monthly_payment}. Over the loan you pay {total_interest} in interest.';
    if (extra) sentence += ' Paying {extra} extra a month finishes the loan {months_saved} months early.';
    return { summary: s, sentence, schedule: rows, yearly: yearly(rows), extra: r2(extra) };
  }

  // ------------------------------------------------------------------ 3. personal / car loan
  function apr(received, pay, months) {
    if (received <= 0) return 0;
    let lo = 0, hi = 5;
    for (let k = 0; k < 200; k++) {
      const mid = (lo + hi) / 2, i = mid / 12;
      const pv = i === 0 ? pay * months : pay * (1 - Math.pow(1 + i, -months)) / i;
      if (pv > received) lo = mid; else hi = mid;
    }
    return (lo + hi) / 2;
  }
  function loan(data) {
    const amount = number(data, 'amount', 'Loan amount', 1, MAX_MONEY);
    const rate = number(data, 'rate', 'Interest rate', 0, 60) / 100;
    const months = number(data, 'months', 'Loan period', 1, 480, undefined, true);
    const feePct = number(data, 'fee', 'Processing fee', 0, 10, 0) / 100;
    const [pay, rows, interest] = amortize(amount, rate, months);
    const fee = amount * feePct;
    const real = apr(amount - fee, pay, months) * 100;
    return {
      summary: { monthly_payment: r2(pay), total_interest: r2(interest), fee: r2(fee), total_cost: r2(interest + fee),
        total_paid: r2(amount + interest + fee), apr: r2(real), interest_share: amount ? r2(interest / (amount + interest) * 100) : 0 },
      sentence: 'Your EMI is {monthly_payment} for {months} months. The loan costs {total_cost} in interest and fees - a real yearly rate (APR) of {apr}.',
      schedule: rows, yearly: yearly(rows),
    };
  }

  // ------------------------------------------------------------------ 4. savings goal
  function savingsGoal(data) {
    const target = number(data, 'target', 'Goal amount', 1, MAX_MONEY);
    const current = number(data, 'current', 'Money you already have', 0, MAX_MONEY, 0);
    const years = number(data, 'years', 'Years', 0.25, 60);
    const rate = number(data, 'rate', 'Interest rate', 0, 50, 0) / 100;
    const months = Math.max(1, pyRound(years * 12));
    const i = rate / 12;
    const grown = current * Math.pow(1 + i, months);
    let need;
    if (grown >= target) need = 0;
    else if (i === 0) need = (target - grown) / months;
    else need = (target - grown) * i / (Math.pow(1 + i, months) - 1);
    let balance = current;
    const rows = [];
    for (let m = 1; m <= months; m++) {
      balance = balance * (1 + i) + need;
      if (months <= 36 || m % 12 === 0 || m === months) rows.push({ month: m, year: r2(m / 12), deposited: r2(current + need * m), balance: r2(balance) });
    }
    const deposits = need * months;
    return {
      summary: { monthly_saving: r2(need), weekly_saving: r2(need * 12 / 52), total_deposits: r2(deposits),
        interest_earned: r2(Math.max(balance - current - deposits, 0)), months, goal_date: iso(addMonths(today(), months)),
        already_reached: need === 0 },
      sentence: need === 0 ? 'Your current savings already reach the goal - no extra saving needed.'
        : 'Save {monthly_saving} every month (about {weekly_saving} a week) to reach your goal.',
      schedule: rows,
    };
  }

  // ------------------------------------------------------------------ 5. retirement
  function retirement(data) {
    const age = number(data, 'age', 'Current age', 15, 90, undefined, true);
    const retire = number(data, 'retire_age', 'Retirement age', age + 1, 100, undefined, true);
    const life = number(data, 'life_expectancy', 'Plan until age', retire + 1, 120, undefined, true);
    const savings = number(data, 'savings', 'Current savings', 0, MAX_MONEY, 0);
    const monthly = number(data, 'monthly', 'Monthly contribution', 0, MAX_MONEY, 0);
    const growRate = number(data, 'return_before', 'Return before retirement', 0, 30) / 100;
    const afterRate = number(data, 'return_after', 'Return after retirement', 0, 30) / 100;
    const inflation = number(data, 'inflation', 'Inflation', 0, 30, 0) / 100;
    const want = number(data, 'income_wanted', "Monthly income wanted (today's money)", 0, MAX_MONEY, 0);
    const mSave = (retire - age) * 12, mDraw = (life - retire) * 12;
    const i = growRate / 12, j = afterRate / 12;
    let balance = savings;
    const rows = [];
    for (let m = 1; m <= mSave; m++) {
      balance = balance * (1 + i) + monthly;
      if (m % 12 === 0) rows.push({ age: age + m / 12, balance: r2(balance), phase: 'saving' });
    }
    const atRetirement = balance;
    const inflFactor = Math.pow(1 + inflation, retire - age);
    const income = j === 0 ? atRetirement / mDraw : atRetirement * j / (1 - Math.pow(1 + j, -mDraw));
    const wantFuture = want * inflFactor;
    const neededPot = j === 0 ? wantFuture * mDraw : wantFuture * (1 - Math.pow(1 + j, -mDraw)) / j;
    const gap = neededPot - atRetirement;
    let extra = 0;
    if (gap > 0) extra = i === 0 ? gap / mSave : gap * i / (Math.pow(1 + i, mSave) - 1);
    const payOut = want ? wantFuture : income;
    for (let m = 1; m <= mDraw; m++) {
      balance = balance * (1 + j) - payOut;
      if (m % 12 === 0) rows.push({ age: retire + m / 12, balance: r2(Math.max(balance, 0)), phase: 'retired' });
    }
    const out = rows.find(r => r.phase === 'retired' && r.balance <= 0);
    return {
      summary: { at_retirement: r2(atRetirement), monthly_income: r2(income), monthly_income_today: r2(income / inflFactor),
        needed_pot: want ? r2(neededPot) : null, gap: want ? r2(gap) : null, extra_monthly: want ? r2(extra) : null,
        on_track: want ? gap <= 0 : null, money_lasts_until: out ? out.age : null, years_saving: retire - age, years_retired: life - retire },
      sentence: "At {retire_age} you will have {at_retirement}. It can pay {monthly_income} a month (worth {monthly_income_today} in today's money) until age {life_expectancy}.",
      schedule: rows,
    };
  }

  // ------------------------------------------------------------------ 6. inflation
  function inflation(data) {
    const amount = number(data, 'amount', 'Amount', 0.01, MAX_MONEY);
    const rate = number(data, 'rate', 'Inflation per year', -20, 100) / 100;
    const years = number(data, 'years', 'Number of years', 1, 100, undefined, true);
    if (rate <= -1) throw new CalcError('rate', 'Inflation must be above -100 %.');
    const rows = [];
    for (let y = 1; y <= years; y++) {
      const f = Math.pow(1 + rate, y);
      rows.push({ year: y, price: r2(amount * f), buys: r2(amount / f) });
    }
    const future = rows[rows.length - 1].price, buys = rows[rows.length - 1].buys;
    const dbl = rate > 0 ? Math.log(2) / Math.log(1 + rate) : null;
    return {
      summary: { future_price: future, purchasing_power: buys, loss: r2(amount - buys), loss_percent: r2((1 - buys / amount) * 100),
        total_rise: r2((future / amount - 1) * 100), doubling_years: dbl ? r2(dbl) : null },
      sentence: 'With {rate}% inflation a year, what costs {amount} today will cost {future_price} after {years} years, and {amount} will buy only what {purchasing_power} buys today.',
      schedule: rows,
    };
  }

  // ------------------------------------------------------------------ 7. debt payoff
  function parseDebts(text) {
    const debts = [];
    const lines = String(text || '').replace(/\r/g, '').split('\n').map(l => l.trim());
    lines.forEach((line, i) => {
      if (!line) return;
      const parts = line.replace(/;/g, ',').replace(/\|/g, ',').split(',').map(p => p.trim());
      if (parts.length !== 4) throw new CalcError('debts', `Line ${i + 1}: write 'name, balance, rate %, minimum payment'.`);
      const nums = parts.slice(1).map(p => pyFloat(p.replace(/%/g, '').replace(/ /g, '')));
      if (nums.some(v => v === null)) throw new CalcError('debts', `Line ${i + 1}: balance, rate and minimum payment must be numbers.`);
      const [bal, rate, minimum] = nums;
      if (!(bal > 0 && bal <= MAX_MONEY && rate >= 0 && rate <= 200 && minimum > 0 && minimum <= MAX_MONEY)) {
        throw new CalcError('debts', `Line ${i + 1}: the numbers are not possible.`);
      }
      let name = [...(parts[0] || `Debt ${i + 1}`)].slice(0, 40).join('');
      while (debts.some(d => d.name === name)) name = [...name].slice(0, 36).join('') + ` ${debts.length + 1}`;
      debts.push({ name, balance: bal, rate, minimum });
    });
    if (!debts.length) throw new CalcError('debts', 'Write at least one debt.');
    if (debts.length > 15) throw new CalcError('debts', 'At most 15 debts.');
    return debts;
  }
  function payoff(debts, extra, method, maxMonths) {
    maxMonths = maxMonths || 600;
    const ds = debts.map(d => Object.assign({}, d, { paid_month: null }));
    const budget = ds.reduce((a, d) => a + d.minimum, 0) + extra;
    let month = 0, totalInterest = 0, totalPaid = 0;
    const named = () => Object.fromEntries(ds.map(d => [d.name, r2(d.balance)]));
    const rows = [{ year: 0, month: 0, paid: 0, interest: 0, balance: r2(ds.reduce((a, d) => a + d.balance, 0)), debts: named() }];
    let year = { interest: 0, paid: 0 };
    const cmp = method === 'avalanche'
      ? (a, b) => (b.rate - a.rate) || (a.balance - b.balance)
      : (a, b) => (a.balance - b.balance) || (b.rate - a.rate);
    while (ds.some(d => d.balance > 0.005)) {
      month += 1;
      if (month > maxMonths) throw new CalcError('extra', 'With these payments the debts are not paid off in 50 years. Pay more each month.');
      for (const d of ds) {
        if (d.balance > 0.005) { const it = d.balance * d.rate / 1200; d.balance += it; totalInterest += it; year.interest += it; }
      }
      let money = budget;
      for (const d of ds) {
        if (d.balance > 0.005) { const pay = Math.min(d.minimum, d.balance, money); d.balance -= pay; money -= pay; }
      }
      for (const d of ds.filter(x => x.balance > 0.005).sort(cmp)) {
        if (money <= 0) break;
        const pay = Math.min(money, d.balance);
        d.balance -= pay; money -= pay;
      }
      const spent = budget - money;
      totalPaid += spent; year.paid += spent;
      for (const d of ds) if (d.balance <= 0.005 && d.paid_month === null) { d.balance = 0; d.paid_month = month; }
      if (month % 12 === 0 || ds.every(d => d.balance <= 0.005)) {
        rows.push({ year: Math.floor((month - 1) / 12) + 1, month, paid: r2(year.paid), interest: r2(year.interest),
          balance: r2(ds.reduce((a, d) => a + d.balance, 0)), debts: named() });
        year = { interest: 0, paid: 0 };
      }
    }
    return [month, totalInterest, totalPaid, ds, rows];
  }
  function debtPayoff(data) {
    const debts = parseDebts(data.debts);
    const extra = number(data, 'extra', 'Extra payment per month', 0, MAX_MONEY, 0);
    const method = choice(data, 'method', 'Method', ['avalanche', 'snowball'], 'avalanche');
    const start = monthValue(data, 'start');
    for (const d of debts) {
      if (d.minimum <= d.balance * d.rate / 1200 && extra === 0) throw new CalcError('debts', `${d.name}: the minimum payment does not even cover the interest.`);
    }
    const [months, interest, paid, ds, rows] = payoff(debts, extra, method);
    const other = method === 'avalanche' ? 'snowball' : 'avalanche';
    const [oMonths, oInterest] = payoff(debts, extra, other);
    let bMonths, bInterest;
    try {
      [bMonths, bInterest] = extra ? payoff(debts, 0, method) : [months, interest];
    } catch (e) {
      if (!(e instanceof CalcError)) throw e;
      bMonths = null; bInterest = null;
    }
    const order = ds.map((d, k) => ({ name: d.name, month: d.paid_month, date: iso(addMonths(start, d.paid_month - 1)),
      balance: r2(debts[k].balance), rate: d.rate })).sort((a, b) => a.month - b.month);
    return {
      summary: {
        payoff_months: months, payoff_date: iso(addMonths(start, months - 1)), total_interest: r2(interest), total_paid: r2(paid),
        total_debt: r2(debts.reduce((a, d) => a + d.balance, 0)), monthly_budget: r2(debts.reduce((a, d) => a + d.minimum, 0) + extra),
        debt_count: debts.length, method, other_method: { method: other, months: oMonths, total_interest: r2(oInterest) },
        interest_saved: bInterest === null ? null : r2(bInterest - interest), months_saved: bMonths === null ? null : bMonths - months,
      },
      sentence: 'With {monthly_budget} a month and the {method} order you are debt-free in {payoff_months} months and pay {total_interest} interest.',
      order, schedule: rows,
    };
  }

  // ------------------------------------------------------------------ 8. rent or buy
  function rentVsBuy(data) {
    const price = number(data, 'price', 'Home price', 1, MAX_MONEY);
    const depositPct = number(data, 'deposit_pct', 'Deposit', 0, 100, 20);
    const rate = number(data, 'rate', 'Loan interest rate', 0, 50) / 100;
    const term = number(data, 'term', 'Loan period', 1, 40, undefined, true);
    const rent = number(data, 'rent', 'Monthly rent', 0, MAX_MONEY);
    const rentGrowth = number(data, 'rent_growth', 'Rent increase', 0, 50, 0) / 100;
    const priceGrowth = number(data, 'price_growth', 'Home value growth', -20, 50, 0) / 100;
    const invest = number(data, 'invest_return', 'Return on investments', 0, 50, 0) / 100;
    const ownerCosts = number(data, 'owner_costs', 'Owner costs', 0, 20, 0) / 100;
    const buyCosts = number(data, 'buy_costs', 'Buying costs', 0, 30, 0) / 100;
    const sellCosts = number(data, 'sell_costs', 'Selling costs', 0, 30, 0) / 100;
    const horizon = number(data, 'horizon', 'Years you stay', 1, 50, undefined, true);
    const loanAmt = price * (1 - depositPct / 100);
    const pay = payment(loanAmt, rate, term * 12);
    const mi = rate / 12, ri = Math.pow(1 + invest, 1 / 12) - 1;
    let balance = loanAmt, value = price, curRent = rent;
    let renter = price * depositPct / 100 + price * buyCosts, buyerSide = 0, breakeven = null, firstYearCost = 0;
    const rows = [];
    for (let m = 1; m <= horizon * 12; m++) {
      const interest = balance * mi;
      const p = balance > 0.005 ? Math.min(pay, balance + interest) : 0;
      balance = Math.max(0, balance + interest - p);
      const ownCost = p + value * ownerCosts / 12;
      if (m <= 12) firstYearCost += ownCost;
      renter *= 1 + ri;
      buyerSide *= 1 + ri;
      const diff = ownCost - curRent;
      if (diff > 0) renter += diff; else buyerSide += -diff;
      value *= Math.pow(1 + priceGrowth, 1 / 12);
      if (m % 12 === 0) {
        const y = m / 12;
        const buyWorth = value * (1 - sellCosts) - balance + buyerSide;
        rows.push({ year: y, home_value: r2(value), loan_left: r2(balance), buy_worth: r2(buyWorth), rent_worth: r2(renter),
          rent: r2(curRent), difference: r2(buyWorth - renter) });
        if (breakeven === null && buyWorth >= renter) breakeven = y;
        curRent *= 1 + rentGrowth;
      }
    }
    const last = rows[rows.length - 1];
    return {
      summary: { buy_worth: last.buy_worth, rent_worth: last.rent_worth, difference: r2(Math.abs(last.difference)),
        better: last.difference >= 0 ? 'buy' : 'rent', breakeven_year: breakeven, monthly_payment: r2(pay), loan_amount: r2(loanAmt),
        first_year_cost: r2(firstYearCost), first_year_rent: r2(rent * 12), home_value: last.home_value, horizon },
      sentence: 'After {horizon} years buying leaves you {buy_worth} and renting {rent_worth}.',
      schedule: rows,
    };
  }

  // ------------------------------------------------------------------ 9. budget 50/30/20
  function budget(data) {
    const income = number(data, 'income', 'Monthly take-home pay', 1, MAX_MONEY);
    const needs = number(data, 'needs', 'Needs', 0, MAX_MONEY, 0);
    const wants = number(data, 'wants', 'Wants', 0, MAX_MONEY, 0);
    const savings = number(data, 'savings', 'Savings and extra debt payments', 0, MAX_MONEY, 0);
    const spent = needs + wants + savings, left = income - spent;
    const rows = [['Needs', needs, 50], ['Wants', wants, 30], ['Savings and debt', savings, 20]].map(([part, amount, target]) => ({
      part, amount: r2(amount), share: r2(amount / income * 100), target, ideal: r2(income * target / 100),
      difference: r2(amount - income * target / 100) }));
    const verdict = left < 0 ? 'over' : needs / income > 0.5 ? 'needs_high' : savings / income < 0.2 ? 'save_more' : 'good';
    return {
      summary: { income: r2(income), needs_pct: rows[0].share, wants_pct: rows[1].share, savings_pct: rows[2].share,
        left_over: r2(left), spent: r2(spent), ideal_needs: rows[0].ideal, ideal_wants: rows[1].ideal, ideal_savings: rows[2].ideal,
        verdict, savings_year: r2(savings * 12) },
      sentence: 'Of {income} you spend {needs_pct} % on needs, {wants_pct} % on wants and save {savings_pct} %.',
      schedule: rows,
    };
  }

  // ------------------------------------------------------------------ 10. VAT / GST
  function vat(data) {
    const amount = number(data, 'amount', 'Amount', 0, MAX_MONEY);
    const rate = number(data, 'rate', 'VAT rate', 0, 100);
    const mode = choice(data, 'mode', 'Mode', ['add', 'remove'], 'add');
    const qty = number(data, 'quantity', 'Quantity', 1, 1e6, 1, true);
    let net, tax;
    if (mode === 'add') { net = amount; tax = amount * rate / 100; } else { net = amount / (1 + rate / 100); tax = amount - net; }
    const rates = [...new Set([0, 5, 7.5, 16, 18, 20, 22, rate])].sort((a, b) => a - b);
    return {
      summary: { net_price: r2(net), vat: r2(tax), gross_price: r2(net + tax), rate, mode, quantity: qty,
        net_total: r2(net * qty), vat_total: r2(tax * qty), gross_total: r2((net + tax) * qty) },
      sentence: 'Without VAT {net_price} + VAT {vat} = {gross_price}.',
      schedule: rates.map(r => ({ rate: r, net: r2(net), vat: r2(net * r / 100), gross: r2(net * (1 + r / 100)) })),
    };
  }


  // ------------------------------------------------------------------ version 1.5: the salary tax calculators (taxes.py)
  // The tables come from /tax-tables.json (the service worker keeps it), so a change by the editor reaches the phone
  // with the next visit. Line by line the same as taxes.py; tests/test_v1_5.py compares both on many salaries.
  let TAX = null;                                    // {tables: {code: table}, calcs: {kind: {tax, regimes}}}
  const MAXT = 1e12;
  function progressive(income, bands) {
    let tax = 0, lower = 0;
    const rows = [];
    for (const [upper, rate] of bands) {
      const top = upper === null || upper === undefined ? income : Math.min(income, upper);
      const part = Math.max(0, top - lower);
      rows.push({ from: lower, to: upper === undefined ? null : upper, rate, taxed: r2(part), tax: r2(part * rate / 100) });
      tax += part * rate / 100;
      if (upper === null || upper === undefined || income <= upper) break;
      lower = upper;
    }
    return [tax, rows];
  }
  function marginalRate(income, bands) {
    for (const [upper, rate] of bands) if (upper === null || upper === undefined || income <= upper) return rate;
    return bands[bands.length - 1][1];
  }
  function surchargeRate(taxable, steps) {
    let rate = 0;
    for (const [limit, r] of steps || []) if (taxable > limit) rate = r;
    return rate;
  }
  const num0 = v => (v === null || v === undefined || v === '' || v === false) ? 0 : Number(v);
  function taxOn(taxable, table) {
    const rules = table.rules || {};
    let [tax, rows] = progressive(taxable, table.bands);
    let rebate = 0;
    const limit = rules.rebate_limit;
    if (limit) {
      if (taxable <= limit) rebate = tax;
      else if (rules.marginal_relief && tax > taxable - limit) rebate = tax - (taxable - limit);
    }
    tax -= rebate;
    let surcharge = 0;
    const steps = rules.surcharge || [];
    const rate = surchargeRate(taxable, steps);
    if (rate) {
      surcharge = tax * rate / 100;
      const threshold = Math.max(...steps.filter(([l]) => taxable > l).map(([l]) => l));
      const [atT, , , sT] = taxOn(threshold, table);
      const over = (tax + surcharge) - (atT + sT);
      if (over > taxable - threshold) {
        surcharge -= over - (taxable - threshold);
        surcharge = Math.max(0, surcharge);
      }
    }
    return [tax, rows, rebate, surcharge];
  }
  function taxOne(gross, table, perYear, x) {
    const rules = table.rules || {};
    x = x || {};
    let k;
    if (table.period === 'year' && perYear === 12) k = 12;
    else if (table.period === 'month' && perYear === 1) k = 1 / 12;
    else k = 1;
    const employee = [], employer = [];
    let beforeTax = 0;
    for (const row of table.contributions) {
      const [name, a, b] = row;
      const cap = row.length > 3 ? row[3] : null;
      const before = row.length > 4 ? row[4] : false;
      const capHere = cap === null || cap === undefined ? null : cap / k;
      let e = gross * a / 100, r = gross * b / 100;
      if (capHere !== null) { e = Math.min(e, capHere); r = Math.min(r, capHere); }
      employee.push([name, e]); employer.push([name, r]);
      if (before) beforeTax += e;
    }
    const allowances = num0(x.allowances), benefits = num0(x.benefits);
    const free = num0(rules.benefits_free) / k;
    const benefitsTaxed = Math.max(0, benefits - free);
    const income = (gross + allowances + benefitsTaxed) * k;
    const deduction = Math.min(income, num0(rules.deduction));
    let rentRelief = 0;
    if (rules.rent_relief_pct) {
      rentRelief = num0(x.rent) * k * Number(rules.rent_relief_pct) / 100;
      if (rules.rent_relief_cap) rentRelief = Math.min(rentRelief, Number(rules.rent_relief_cap));
    }
    let own = rules.own_allowed ? num0(x.own_deductions) * k : 0;
    if (rules.deduction_cap !== null && rules.deduction_cap !== undefined && rules.deduction_cap !== '') own = Math.min(own, Number(rules.deduction_cap));
    const taxable = Math.max(0, income - beforeTax * k - deduction - rentRelief - own);
    let [taxT, rows, rebate, surcharge] = taxOn(taxable, table);
    taxT += surcharge;
    const relief = Math.min(taxT, num0(rules.relief));
    taxT -= relief;
    const cess = taxT * num0(rules.cess) / 100;
    taxT += cess;
    const tax = taxT / k;
    const net = gross + allowances - tax - employee.reduce((s, [, v]) => s + v, 0);
    const extra = { taxable: taxable / k, deduction: deduction / k, before_tax: beforeTax, relief: relief / k, rebate: rebate / k,
      cess: cess / k, surcharge: surcharge / k, rent_relief: rentRelief / k, own_deductions: own / k, allowances,
      benefits_taxed: benefitsTaxed, benefits };
    return [tax, rows, employee, employer, net, extra];
  }
  function usedRules(table, extra) {
    const rules = table.rules || {};
    const before = (table.contributions || []).some(c => c.length > 4 && c[4]);
    const out = {};
    if (before || rules.deduction) out.taxable = r2(extra.taxable);
    if (rules.deduction) out.deduction = r2(extra.deduction);
    if (before) out.before_tax = r2(extra.before_tax);
    if (rules.relief) out.relief = r2(extra.relief);
    if (rules.rebate_limit) out.rebate = r2(extra.rebate);
    if (rules.cess) out.cess = r2(extra.cess);
    if (rules.surcharge && rules.surcharge.length) out.surcharge = r2(extra.surcharge);
    if (extra.allowances) out.allowances = r2(extra.allowances);
    if (extra.benefits) { out.benefits_taxed = r2(extra.benefits_taxed); out.taxable = r2(extra.taxable); }
    if (rules.rent_relief_pct) { out.rent_relief = r2(extra.rent_relief); out.taxable = r2(extra.taxable); }
    if (extra.own_deductions) { out.own_deductions = r2(extra.own_deductions); out.taxable = r2(extra.taxable); }
    return out;
  }
  // Same published schedule as taxes.py, also usable with a cached legacy 6/6 table.
  const RW_RATES = {'2025': 6, '2026': 6, '2027': 7, '2028': 8, '2029': 9, '2030': 10};
  const RW_SOURCE = 'https://www.minijust.gov.rw/index.php?eID=dumpFile&f=112028&t=f&token=724ff6ab97acd76df79957470a21cd370d1f1632#page=4';
  function rwCurrentYear() {
    return String(new Date(Date.now() + 2 * 3600000).getUTCFullYear());
  }
  function rwTableForYear(data, table) {
    let year = String(data.payroll_year || 'current');
    if (year === 'current') year = rwCurrentYear();
    if (!Object.prototype.hasOwnProperty.call(RW_RATES, year))
      throw new CalcError('payroll_year', 'Choose a payroll year from 2025 to 2030.');
    const isBase = row => row[0] === 'RSSB pension' && row[1] === 6 && row[2] === 6;
    if ((table.valid_from || '').slice(0, 4) > year)
      throw new CalcError('payroll_year', 'No verified tax table is available for this payroll year.');
    if ((table.valid_from || '') >= '2027-01-01' || table.contributions.filter(isBase).length !== 1) {
      return [table, {payroll_year: year, pension_editor_managed: true}];
    }
    const rate = RW_RATES[year];
    const contributions = table.contributions.map(row => isBase(row) ? [row[0], rate, rate, ...row.slice(3)] : [...row]);
    return [{...table, contributions}, {payroll_year: year, pension_rate: rate,
      pension_valid_from: (year === '2026' ? '2025' : year) + '-01-01', pension_source: RW_SOURCE}];
  }
  function incomeTax(data, table) {
    let pensionMeta = {};
    if (table.country === 'RW' || (!table.country && table.currency === 'RWF')) [table, pensionMeta] = rwTableForYear(data, table);
    const amount = number(data, 'amount', 'Salary', 0, MAXT);
    const kind = choice(data, 'amount_type', 'Amount type', ['gross', 'net'], 'gross');
    const period = choice(data, 'period', 'Period', ['month', 'year'], table.period);
    const perYear = period === 'month' ? 12 : 1;
    const x = { allowances: number(data, 'allowances', 'Allowances', 0, MAXT, 0), benefits: number(data, 'benefits', 'Benefits in kind', 0, MAXT, 0),
      rent: number(data, 'rent', 'Rent you pay', 0, MAXT, 0), own_deductions: number(data, 'own_deductions', 'Your deductions', 0, MAXT, 0) };
    let gross;
    if (kind === 'net') {
      let lo = 0, hi = amount * 3 + 1;
      for (let i = 0; i < 200; i++) {
        const mid = (lo + hi) / 2;
        if (taxOne(mid, table, perYear, x)[4] < amount) lo = mid; else hi = mid;
      }
      gross = r2(hi);
    } else gross = amount;
    const [tax, rows, employee, employer, net, extra] = taxOne(gross, table, perYear, x);
    const yearly = period === 'month' ? 12 : 1;
    const k = table.period === 'year' && period === 'month' ? 12 : (table.period === 'month' && period === 'year' ? 1 / 12 : 1);
    const bandIncome = extra.taxable * k;
    const sumE = employee.reduce((s, [, v]) => s + v, 0), sumR = employer.reduce((s, [, v]) => s + v, 0);
    const contributions = employee.map(([n, e], i) => ({ name: n, employee: r2(e), employer: r2(employer[i][1]),
      before_tax: table.contributions[i].length > 4 ? !!table.contributions[i][4] : false }));
    return {
      summary: Object.assign({ gross: r2(gross), tax: r2(tax), net: r2(net), employee_contributions: r2(sumE),
        employer_contributions: r2(sumR), employer_cost: r2(gross + sumR),
        effective_rate: gross ? r2(tax / (gross + extra.allowances + extra.benefits) * 100) : 0,
        marginal_rate: marginalRate(bandIncome, table.bands), net_year: r2(net * yearly), tax_year: r2(tax * yearly),
        gross_year: r2(gross * yearly), period }, pensionMeta.payroll_year ? {payroll_year: Number(pensionMeta.payroll_year)} : {}, usedRules(table, extra)),
      sentence: 'From a gross salary of {gross} you pay {tax} income tax and receive {net}.',
      schedule: rows,
      contributions,
      table: { name: table.name, valid_from: table.valid_from, source: table.source, period: table.period, currency: table.currency,
        rules: table.rules || {}, ...pensionMeta },
    };
  }
  function taxResult(kind, data) {
    const calc = TAX.calcs[kind], tables = TAX.tables;
    const regimes = Object.entries(calc.regimes || {}).filter(([, v]) => tables[v]);
    if (!regimes.length) return incomeTax(data, tables[calc.tax]);
    const names = regimes.map(([n]) => n);
    const regime = names.includes(data.regime) ? data.regime : names[0];
    const res = incomeTax(data, tables[Object.fromEntries(regimes)[regime]]);
    res.summary.regime = regime;
    for (const [name, code] of regimes) {
      if (name !== regime) {
        const other = incomeTax(Object.assign({}, data, { amount: res.summary.gross, amount_type: 'gross' }), tables[code]).summary;
        res.summary.other_regime = { regime: name, tax: other.tax, net: other.net, better: res.summary.net >= other.net ? 'this' : name };
      }
    }
    return res;
  }
  const isTax = kind => !!(TAX && TAX.calcs && TAX.calcs[kind] && TAX.tables[TAX.calcs[kind].tax]);

  const CALCULATORS = { investment, bond, loan, 'savings-goal': savingsGoal, retirement, inflation, 'debt-payoff': debtPayoff,
    'rent-vs-buy': rentVsBuy, budget, vat };

  function calculate(kind, data) {
    if (isTax(kind)) return taxResult(kind, Object.assign({}, data || {}));
    if (!CALCULATORS[kind]) throw new Error('This calculator needs the internet.');
    return CALCULATORS[kind](Object.assign({}, data || {}));
  }
  function setTaxTables(data) { TAX = data && data.tables && data.calcs ? data : null; return !!TAX; }

  const api = { calculate, supports: kind => !!CALCULATORS[kind] || isTax(kind), setTaxTables, CalcError, r2, fmtG };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.OfflineCalc = api;
})(typeof self !== 'undefined' ? self : this);
