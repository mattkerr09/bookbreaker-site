(function () {
  'use strict';
  var BANDS = ['under 40%', '40 to 59%', '60 to 69%', '70 to 79%', '80% and over'];
  var HORIZON = 5, MIN_LATER = 15;
  function band(k, n) {
    var limits = [40, 60, 70, 80];
    for (var i = 0; i < limits.length; i++) { if (100 * k < limits[i] * n) return i; }
    return 4;
  }
  function wilson(k, n) {
    var z = 1.96, p = k / n, d = 1 + z * z / n;
    var c = (p + z * z / (2 * n)) / d;
    var h = z * Math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d;
    return [Math.max(0, c - h), Math.min(1, c + h)];
  }
  function pct(x) { return Math.round(100 * x) + '%'; }
  function range(k, n) { var w = wilson(k, n); return pct(w[0]) + ' to ' + pct(w[1]); }
  // The same rule as the player pages: spots chosen from the window ending at each game, never from later games;
  // after a spot, the next one waits until its 5 later games have passed; partial groups at the end still count.
  function heldUp(values, threshold, window) {
    var recent = values.slice(-window), k = 0;
    recent.forEach(function (v) { if (v >= threshold) k++; });
    var target = band(k, recent.length), x = 0, y = 0, spots = 0, next = window - 1;
    for (var d = window - 1; d < values.length; d++) {
      if (d < next) continue;
      var hits = 0;
      for (var i = d - window + 1; i <= d; i++) { if (values[i] >= threshold) hits++; }
      if (band(hits, window) === target) {
        var later = values.slice(d + 1, d + 1 + HORIZON);
        if (later.length) spots++;
        later.forEach(function (v) { y++; if (v >= threshold) x++; });
        next = d + HORIZON;
      }
    }
    return {k: k, n: recent.length, band: target, x: x, y: y, spots: spots, tooFew: y < MIN_LATER};
  }
  function check(player, threshold, window) {
    return heldUp(player.g.map(function (g) { return g[2]; }), threshold, Math.min(window, player.g.length));
  }
  if (typeof module !== 'undefined') { module.exports = {band: band, wilson: wilson, heldUp: heldUp, check: check}; return; }

  function label(p) { return p.n + ' · ' + p.p + ' · ' + p.t; }
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]; }); }

  function renderCompact(p, t, r) {
    var bars = p.g.slice(-r.n).map(function (g) { return '<i class="' + (g[2] >= t ? 'y' : '') + '"></i>'; }).join('');
    var bandLabel = BANDS[r.band];
    bandLabel = bandLabel[0].toUpperCase() + bandLabel.slice(1);
    var later = r.tooFew ? 'Too few past spots to tell' : r.x + ' of ' + r.y;
    var laterRange = r.tooFew ? r.y + ' later games. This check needs ' + MIN_LATER + '.'
      : 'Range ' + range(r.x, r.y) + '.';
    return '<h3 class="home-result-title">' + esc(p.n) + ', ' + t + '+ ' + esc(p.s) + '</h3>' +
      '<div class="home-result-grid"><div><p>Recent games</p><strong class="home-result-count">' + r.k + ' of ' + r.n +
      '</strong><p>Range ' + range(r.k, r.n) + '.</p><div class="trend-bars home-result-bars" aria-hidden="true">' +
      bars + '</div></div><div><p>After similar past runs</p><strong class="home-result-later">' + later +
      '</strong><p>' + laterRange + '</p><p class="home-band">' + bandLabel + ' band</p></div></div>';
  }

  function renderFull(p, t, r, data) {
    function day(n) {
      var d = new Date(data.epoch + 'T00:00:00Z'); d.setUTCDate(d.getUTCDate() + n);
      return d.toISOString().slice(0, 10);
    }
    var rows = p.g.slice(-r.n).map(function (g) {
      return '<tr><td>' + day(g[0]) + '</td><td>' + esc(data.teams[g[1]]) + '</td><td>' + g[2] + '</td><td>' +
        (g[2] >= t ? 'Yes' : 'No') + '</td></tr>';
    }).join('');
    var held = r.tooFew
      ? '<p><strong>Too few past spots to tell.</strong> His past runs in the ' + BANDS[r.band] + ' band were followed by ' +
        r.y + ' later games; the check needs 15.</p>'
      : '<p>After past runs in the same band (' + BANDS[r.band] + '), he reached ' + t + '+ in <strong>' + r.x + ' of ' +
        r.y + '</strong> later games (up to 5 after each past run). Wilson 95% range: ' + range(r.x, r.y) + '. Past spots: ' + r.spots + '.</p>';
    return '<div class="checker-card"><h2>' + esc(p.n) + ', ' + t + '+ ' + esc(p.s) + '</h2>' +
      '<p class="checker-big">' + r.k + ' of ' + r.n + '</p><p>His latest ' + r.n + ' played games (data read ' +
      esc(data.read) + '). Wilson 95% range: ' + range(r.k, r.n) + '.</p><h3>Did runs like this hold?</h3>' + held +
      '<h3>The games counted</h3><table><caption>' + esc(p.n) + ': last ' + r.n + ' games</caption><thead><tr>' +
      '<th scope="col">Date</th><th scope="col">Opponent</th><th scope="col">Yards</th><th scope="col">Reached ' + t +
      '+</th></tr></thead><tbody>' + rows + '</tbody></table></div>';
  }

  function mount(root, compact) {
    var data = null;
    var pending = null, retry = null, needsResult = !compact;
    var form = root.querySelector('form');
    var who = root.querySelector(compact ? '[data-player]' : '#who');
    var line = root.querySelector(compact ? '[data-line]' : '#line');
    var win = root.querySelector(compact ? '[data-window]' : '#win');
    var out = root.querySelector(compact ? '[data-result]' : '#result');
    var list = form.querySelector('datalist');
    var status = root.querySelector(compact ? '.home-checker-status' : '.checker-status');
    function find() {
      var text = who.value.trim().toLowerCase();
      if (!data || !text) return null;
      var exact = data.players.filter(function (p) { return label(p).toLowerCase() === text; });
      if (exact.length) return exact[0];
      var named = data.players.filter(function (p) { return p.n.toLowerCase() === text; });
      return named.length ? named[named.length - 1] : null;
    }
    function showInputError(message) {
      if (compact) {
        out.innerHTML = '';
        status.textContent = message;
      } else out.innerHTML = '<p>' + message + '</p>';
    }
    function render() {
      var p = find();
      if (!p) { showInputError('Choose a player from the list.'); return; }
      if (document.activeElement !== line && !line.dataset.touched) line.value = p.m;
      var t = String(line.value).trim() === '' ? NaN : Number(line.value);
      if (!Number.isSafeInteger(t) || t < 0) { showInputError('Type a whole number of yards, 0 or more.'); return; }
      if (compact) {
        status.textContent = '';
        var read = root.querySelector('time');
        read.dateTime = data.read;
        read.textContent = data.read;
      }
      var r = check(p, t, Number(win.value));
      out.innerHTML = compact ? renderCompact(p, t, r) : renderFull(p, t, r, data);
    }
    function load() {
      if (data || pending) return;
      status.textContent = 'Loading players.';
      pending = fetch('/streak-checker/nfl.json').then(function (response) {
        if (!response.ok) throw new Error('Player data request failed');
        return response.json();
      }).then(function (d) {
        // Reject the whole response: skipping a bad game would change the window.
        function validGame(g) {
          return Array.isArray(g) && g.length === 3 && g.every(Number.isInteger) &&
            g[1] >= 0 && g[1] < d.teams.length;
        }
        if (!d || !Array.isArray(d.teams) || !Array.isArray(d.players) || !d.players.length ||
            !d.players.every(function (p) {
              return p && typeof p.n === 'string' && p.n.trim() && Array.isArray(p.g) &&
                p.g.length && p.g.every(validGame);
            })) throw new Error('Player list unavailable');
        list.innerHTML = d.players.map(function (p) { return '<option value="' + esc(label(p)) + '"></option>'; }).join('');
        data = d;
        status.textContent = compact ? '' : d.players.length + ' players loaded. Data read ' + d.read + '.';
        if (!compact && !who.value.trim()) {
          who.value = label(d.players.find(function (p) { return p.n === 'Justin Jefferson'; }) || d.players[0]);
        }
        if (retry) {
          if (document.activeElement === retry) who.focus();
          retry.remove();
          retry = null;
        }
        if (needsResult) render();
      }).catch(function () {
        data = null;
        list.innerHTML = '';
        if (needsResult) out.innerHTML = '';
        status.textContent = compact ? 'Could not load players. Press Check to try again.' : 'Could not load players.';
        if (!compact && !retry) {
          retry = document.createElement('button');
          retry.type = 'button';
          retry.className = 'btn primary';
          retry.textContent = 'Try again';
          retry.addEventListener('click', load);
          status.after(retry);
        }
      }).finally(function () { pending = null; });
    }
    function update() {
      needsResult = true;
      if (data) render();
      else {
        if (compact) out.innerHTML = '';
        load();
      }
    }
    line.addEventListener('input', function () { line.dataset.touched = '1'; update(); });
    who.addEventListener('change', function () { delete line.dataset.touched; update(); });
    win.addEventListener('change', update);
    form.addEventListener('submit', function (event) { event.preventDefault(); update(); });
    if (compact) {
      // Native validation can stop Check before a submit event is sent.
      form.addEventListener('invalid', function () {
        needsResult = false;
        out.innerHTML = '';
      }, true);
      form.addEventListener('focusin', load);
      form.addEventListener('pointerdown', load);
      form.querySelector('fieldset').disabled = false;
    } else load();
  }

  window.StreakChecker = {mount: mount};
  var full = document.getElementById('checker');
  if (full) mount(full, false);
})();
