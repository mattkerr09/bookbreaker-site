// Local, unit-based reproductions of the worked examples in 272aa076.
"use strict";
function calculate(method, values) {
  function requireValue(ok, message) {
    if (!ok) throw new RangeError(message);
  }
  function count(n, max = 1000000) {
    requireValue(Number.isInteger(n) && n >= 1 && n <= max, "Enter a whole count from 1 to " + max + ".");
    return n;
  }
  function chance(p) {
    requireValue(p >= 0 && p <= 100, "Enter percentages between 0 and 100.");
    return p / 100;
  }
  function factor(x) {
    requireValue(x > 1, "Decimal multipliers must exceed one.");
    return x;
  }
  function fixed(x, digits = 2) {
    requireValue(Number.isFinite(x), "These inputs do not give a finite result.");
    return x.toFixed(digits);
  }
  const pct = x => fixed(100 * x) + "%";
  const [a, b, c, d, e] = values;
  requireValue(values.every(x => Number.isFinite(x) && Math.abs(x) <= 1e9), "Enter finite values up to one billion.");
  requireValue(method === "convert" || values.every(x => x >= 0), "Enter nonnegative values.");
  switch (method) {
    case "split":
    case "three": {
      const total = method === "split" ? c : d;
      const weights = values.slice(0, -1).map(x => 1 / factor(x));
      const gross = total / weights.reduce((x, y) => x + y);
      return "Allocation " + weights.map(w => fixed(w * gross)).join(" / ") +
        ". Gross " + fixed(gross) + ". Net before rounding " + fixed(gross - total) + ".";
    }
    case "qualify": return "Mean after costs " + fixed(a * chance(b) * chance(d) - c);
    case "credit":
    case "balance": {
      const gross = a * (factor(b) - (method === "credit" ? 1 : 0));
      const other = gross / factor(c);
      return "Opposite amount " + fixed(other) + ". Net " + fixed(gross - other - (method === "credit" ? 0 : a));
    }
    case "threshold": return "Break-even rate " + pct(b / (a + b));
    case "closing": return "Change against close " + pct(factor(a) / factor(b) - 1);
    case "match": {
      const volume = (a + b) * c;
      return "Turnover " + fixed(volume) + ". Remaining value " + fixed(b - volume * chance(d));
    }
    case "effective": return "Independent equivalent " + fixed(count(a) / (1 + (a - 1) * chance(b)));
    case "mean": return "Expected gain " + pct(factor(a) * chance(b) - 1) + ". Break-even " + pct(1 / a);
    case "margin": {
      const sum = 1 / factor(a) + 1 / factor(b);
      return "Implied total " + fixed(sum, 4) + ". Margin " + pct(1 - 1 / sum);
    }
    case "kelly": {
      const full = (factor(a) * chance(b) - 1) / (a - 1);
      const share = Math.min(chance(e), Math.max(0, full * chance(d)));
      return "Full Kelly " + pct(full) + ". Constrained share " + pct(share) + ". Amount " + fixed(c * share);
    }
    case "cost": return "Combined " + fixed(a * chance(b)) + ". Single " + fixed(a * chance(c)) +
      ". Difference " + fixed(a * (c - b) / 100);
    case "window": return "Break-even " + pct(2 / factor(a) - 1) + ". Mean gain " + pct(a * (1 + chance(b)) / 2 - 1);
    case "refund": return "Mean refund value " + fixed(a * chance(b) * chance(c));
    case "normalize": {
      const x = 1 / factor(a), y = 1 / factor(b);
      let lo = 0, hi = 1;
      while (x ** hi + y ** hi > 1) hi *= 2;
      for (let i = 0; i < 60; i++) {
        const k = (lo + hi) / 2;
        if (x ** k + y ** k > 1) lo = k;
        else hi = k;
      }
      const propScale = x / (x + y), add = (1 + x - y) / 2, power = x ** hi;
      return "First outcome. Proportional " + pct(propScale) + ". Additive and Shin " + pct(add) +
        ". Power " + pct(power) + ". Four-method mean " + pct((propScale + 2 * add + power) / 4);
    }
    case "convert": {
      requireValue(Math.abs(a) >= 100, "Enter −100 or less, or 100 or more.");
      const multiplier = 1 + (a > 0 ? a / 100 : -100 / a);
      return "Decimal " + fixed(multiplier, 3) + ". Implied chance " + pct(1 / multiplier);
    }
    case "product": return "Net on success " + fixed(factor(b) ** count(a, 50) - 1) +
      ". Joint probability " + pct(chance(c) ** a);
    case "entry": return "Required per selection " + pct(factor(b) ** (-1 / count(a, 50))) +
      ". Mean net " + fixed(d * (b * chance(c) ** a - 1));
    case "poisson": {
      requireValue(Math.max(a, b) <= 30, "Use means up to 30 goals.");
      // At means up to 30, omitted mass past 119 goals is below display precision.
      let home = 0, draw = 0, over = 0, three = 0, mode = 0, score = "";
      for (let i = 0, p = Math.exp(-a); i < 120; p *= a / ++i) {
        for (let j = 0, q = Math.exp(-b); j < 120; q *= b / ++j) {
          const mass = p * q;
          if (i > j) home += mass;
          if (i === j) draw += mass;
          if (i + j >= 3) over += mass;
          if (i + j === 3) three += mass;
          if (mass > mode) { mode = mass; score = i + " to " + j; }
        }
      }
      return "Home " + pct(home) + ". Draw " + pct(draw) + ". Away " + pct(1 - home - draw) +
        ". Above 2.5 " + pct(over) + ". Exactly three " + pct(three) + ". Modal score " + score + " (" + pct(mode) + ").";
    }
    case "contract": {
      const cost = a + c / count(b);
      requireValue(a > 0 && a < 100, "Enter a cost between 0 and 100 cents, excluding both endpoints.");
      return "Cost per contract " + fixed(cost) + " cents. Break-even " + pct(cost / 100) +
        ". Gross multiple " + fixed(100 / cost, 3);
    }
    case "increase": return "Extra " + fixed(c * (factor(a) - 1) * b / 100) +
      ". Gross " + fixed(c * (a + (a - 1) * b / 100));
    case "groups": {
      count(b, count(a, 50));
      requireValue(Number.isInteger(c) && c <= a, "Correct selections must be a whole count within the total.");
      function choose(n) {
        let result = 1;
        for (let i = 1; i <= b; i++) result = result * (n - i + 1) / i;
        return Math.round(result);
      }
      const cost = choose(a) * d, returned = choose(c) * d * factor(e) ** b;
      return choose(a) + " groups. Cost " + fixed(cost) + ". Gross " + fixed(returned) + ". Net " + fixed(returned - cost);
    }
    case "football": {
      // nflverse, 2015 to 2025, groups with at least 40 games in the archived table.
      const rows = {1:[51.85,108],1.5:[53.06,113],2:[54.32,119],2.5:[56.53,130],3:[59.74,148],
        3.5:[63.12,171],4:[65.14,187],4.5:[66.59,199],5:[67.78,210],5.5:[68.89,221],
        6:[70.25,236],6.5:[71.97,257],7:[74.14,287],7.5:[75.97,316],8:[77.51,345],
        8.5:[78.21,359],9.5:[79.33,384],10:[79.82,396],10.5:[81.07,428],14:[87.62,708]};
      requireValue(rows[a], "Available margins include 1 through 8.5 in half points, 9.5, 10, 10.5 and 14.");
      return "Estimated chance " + rows[a][0] + "%. American equivalent −" + rows[a][1] + ".";
    }
    case "totals": {
      requireValue(a < b && a % 1 === 0.5 && b % 1 === 0.5 && d > 0, "Use increasing half points and a positive deviation.");
      // Simpson's rule on the standard normal density, truncated at ten deviations.
      const start = Math.max(-10, (a - c) / d), stop = Math.min(10, (b - c) / d);
      const step = Math.max(0, stop - start) / 1000;
      let sum = 0;
      for (let i = 0; i <= 1000; i++) {
        const z = start + i * step;
        sum += (i === 0 || i === 1000 ? 1 : i % 2 ? 4 : 2) * Math.exp(-z * z / 2);
      }
      const area = sum * step / (3 * Math.sqrt(2 * Math.PI));
      return "Window " + pct(area) + ". Break-even " + pct(2 / factor(e) - 1) + ". Mean gain " + pct(e * (1 + area) / 2 - 1);
    }
    default: throw new RangeError("Unknown calculation.");
  }
}

if (typeof document !== "undefined") {
  const form = document.querySelector("form[data-method]");
  const output = form.querySelector("output");
  function update() {
    const values = Array.from(form.querySelectorAll("input"), field => field.valueAsNumber);
    try { output.textContent = calculate(form.dataset.method, values); }
    catch (error) { output.textContent = error.message; }
  }
  form.addEventListener("input", () => { output.textContent = ""; });
  form.addEventListener("submit", event => { event.preventDefault(); update(); });
  update();
  form.querySelector("button").disabled = false;
}
