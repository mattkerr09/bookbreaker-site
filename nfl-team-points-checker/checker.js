(function () {
  'use strict';
  function rate(k, n, data) {
    var row = data.rates[n][k];
    return {k: k, n: n, pct: row[0], lo: row[1], hi: row[2]};
  }
  function rangeText(r) { return r.lo + '% to ' + r.hi + '%'; }
  function check(team, stat, threshold, window, data) {
    var marks = team.g.map(function (game) {
      return stat === 'scored' ? game[1] >= threshold : game[2] <= threshold;
    });
    var bars = marks.slice(-window), n = bars.length;
    var band = data.bands[n], result = rate(bars.filter(Boolean).length, n, data);
    var target = band[result.k], later = [];
    // Use only the games through each spot to choose it. Keep partial groups at the end.
    for (var d = n - 1; d < marks.length;) {
      var hits = marks.slice(d - n + 1, d + 1).filter(Boolean).length;
      if (band[hits] === target) {
        later = later.concat(marks.slice(d + 1, d + 1 + data.horizon));
        d += data.horizon;
      } else d++;
    }
    result.band = target;
    result.bars = bars;
    result.later_count = later.length;
    result.later = later.length >= data.min_later ? rate(later.filter(Boolean).length, later.length, data) : null;
    return result;
  }
  if (typeof module !== 'undefined') { module.exports = {check: check, rangeText: rangeText}; return; }

  var root = document.getElementById('team-checker');
  if (!root) return;
  var form = root.querySelector('form'), status = root.querySelector('[role="status"]');
  var who = root.querySelector('#team-code'), stat = root.querySelector('#team-stat');
  var mark = root.querySelector('#team-mark'), win = root.querySelector('#team-window');
  var data = null, pending = false;

  function put(name, value) { root.querySelector('[data-' + name + ']').textContent = value; }
  function render() {
    if (!form.reportValidity()) return;
    var team = data.teams[who.value], points = mark.valueAsNumber, window = Number(win.value);
    var result = check(team, stat.value, points, window, data), later = result.later;
    put('title', team.n + ', last ' + window);
    put('mark', stat.value === 'scored' ? 'Scored ' + points + ' points or more' : 'Allowed ' + points + ' points or fewer');
    put('count', result.k + ' of ' + result.n);
    put('range', 'Wilson 95% range ' + rangeText(result) + '.');
    put('band', result.band + ' band');
    put('later-count', later ? later.k + ' of ' + later.n : 'Too few past spots to tell');
    put('later-range', later ? 'Wilson 95% range ' + rangeText(later) + '.' :
      result.later_count + ' later games. This check needs ' + data.min_later + '.');
    var strip = root.querySelector('[data-bars]');
    strip.replaceChildren();
    result.bars.forEach(function (hit) {
      var bar = document.createElement('i');
      if (hit) bar.className = 'y';
      strip.appendChild(bar);
    });
    var caption = team.n + ', games counted';
    root.querySelector('caption').textContent = caption;
    root.querySelector('.scroll').setAttribute('aria-label', caption);
    var rows = root.querySelector('tbody');
    rows.replaceChildren();
    team.g.slice(-window).forEach(function (game, i) {
      var row = document.createElement('tr');
      [game[0], data.teams[game[4]].n, game[3] === 'H' ? 'Home' : 'Away', game[1], game[2],
        result.bars[i] ? 'Yes' : 'No'].forEach(function (value) {
        var cell = document.createElement('td');
        cell.textContent = value;
        row.appendChild(cell);
      });
      rows.appendChild(row);
    });
  }

  form.addEventListener('submit', function (event) {
    event.preventDefault();
    if (data) { render(); return; }
    if (pending) return;
    pending = true;
    status.textContent = 'Loading team games.';
    fetch(root.dataset.source).then(function (response) {
      if (!response.ok) throw new Error('Team data request failed');
      return response.json();
    }).then(function (loaded) {
      data = loaded;
      render();
      status.textContent = '';
    }).catch(function () {
      data = null;
      status.textContent = 'Could not load team games. Press Check to try again.';
    }).finally(function () { pending = false; });
  });
  form.querySelector('fieldset').disabled = false;
})();
