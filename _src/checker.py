"""The free "did the streak hold?" checker: one data file of NFL player yards and a small script that runs in the browser.

Every QB, RB, WR and TE with at least 5 regular-season games from 2024 to the current 2026 read. The visitor chooses a
player, a yardage number and the last 5 or 10 games. The script counts reaches in that window with a Wilson range, then
walks the player's own past games for spots in the same rate band and counts the next 5 games after each, the same rule
as the player pages (stats.spots, horizon 5, under 15 later games shows "too few past spots to tell").
The inputs stay in the browser.
"""
from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import date

from content import cta, e, faq, nfl_credit
from nfl import TEAM_BY_CODE
from pages import TEAM_CHECKER_SLUG
from player_data import (MAIN_STAT, PLAYER_2026_READ, PLAYER_2026_SOURCE, PLAYER_READ, PLAYER_SOURCES, read_2026_rows,
                         read_player_rows)
from stats import (BANDS, HORIZON, MIN_FUTURE, NFL_READ, NFL_READ_2026, NFL_SOURCE, band, current_season_scores,
                   rate, season_scores, spots)

SLUG = 'streak-checker'
TITLE = 'Did the streak hold? A free NFL player streak checker'
DESCRIPTION = ('Choose an NFL player and a yardage number. See how often he reached it in his last 5 or 10 games, with a '
               'range, and how his similar past runs did in the next 5 games.')
SEASONS = (2024, 2025, 2026)
WINDOWS = (5, 10)
EPOCH = date(SEASONS[0], 1, 1)
MIN_GAMES = 5


def checker_data(rows: list[dict] | None = None, rows_2026: list[dict] | None = None) -> dict:
    """Players with their main-stat values in date order, as compact [day, opponent index, value] triples."""
    schedule = {}
    for season in SEASONS[:-1]:
        for code, games in season_scores(season=season).items():
            for g in games:
                schedule[(code, g['id'])] = g
    for code, games in current_season_scores().items():
        for g in games:
            schedule[(code, g['id'])] = g
    logs = defaultdict(list)
    for row in [*(read_player_rows() if rows is None else rows), *(read_2026_rows() if rows_2026 is None else rows_2026)]:
        if row['season_type'] == 'REG' and row['position'] in MAIN_STAT:
            logs[row['player_id']].append(row)
    teams = sorted(TEAM_BY_CODE)
    players = []
    for identity, log in logs.items():
        log.sort(key=lambda r: (int(r['season']), int(r['week'])))
        last = log[-1]
        stat = MAIN_STAT[last['position']]
        games = []
        for row in log:
            game = schedule.get((row['team'], row['game_id']))
            if game is None or game['opponent'] != row['opponent_team'] or game['week'] != int(row['week']):
                raise ValueError(f"unmatched player game: {row['game_id']}")
            day = (date.fromisoformat(game['date']) - EPOCH).days
            games.append([day, teams.index(row['opponent_team']), int(float(row[stat] or 0))])
        games.sort()
        if len({g[0] for g in games}) != len(games):
            raise ValueError(f'two games on one day for {identity}')
        if len(games) < MIN_GAMES:
            continue
        values = sorted(g[2] for g in games[-17:])
        mid = (values[(len(values) - 1) // 2] + values[len(values) // 2]) / 2
        players.append({'n': last['player_display_name'], 'p': last['position'], 't': last['team'],
                        's': stat.replace('_', ' '), 'm': max(5, 5 * round(math.ceil(mid) / 5)), 'g': games})
    players.sort(key=lambda p: (p['n'], p['p'], p['t']))
    return {'epoch': EPOCH.isoformat(), 'teams': [TEAM_BY_CODE[code]['name'] for code in teams],
            'read': PLAYER_2026_READ, 'players': players}


def check(player: dict, threshold: int, window: int) -> dict:
    """Build-time result using the same rules as the browser checker."""
    values = [game[2] for game in player['g']]
    recent = values[-window:]
    result = rate(recent, threshold)
    target = band(result['k'], result['n'])
    groups = [values[d + 1:d + 1 + HORIZON] for d in spots(values, threshold, len(recent), target)]
    later = [yards for group in groups for yards in group]
    return {**result, 'band': BANDS[target], 'bars': [yards >= threshold for yards in recent],
            'later_count': len(later), 'later': rate(later, threshold) if len(later) >= MIN_FUTURE else None}


def compact_result(player: dict, threshold: int, result: dict) -> str:
    later = result['later']
    if later:
        later_count = f"{later['k']} of {later['n']}"
        later_range = f"Range {later['lo']}% to {later['hi']}%."
    else:
        later_count = 'Too few past spots to tell'
        later_range = f"{result['later_count']} later games. This check needs {MIN_FUTURE}."
    bars = ''.join(f'<i class="{"y" if hit else ""}"></i>' for hit in result['bars'])
    return f"""<h3 class="home-result-title">{e(player['n'])}, {threshold}+ {e(player['s'])}</h3>
<div class="home-result-grid">
<div><p>Recent games</p><strong class="home-result-count">{result['k']} of {result['n']}</strong>
<p>Range {result['lo']}% to {result['hi']}%.</p>
<div class="trend-bars home-result-bars" aria-hidden="true">{bars}</div></div>
<div><p>After similar past runs</p><strong class="home-result-later">{later_count}</strong>
<p>{later_range}</p><p class="home-band">{e(result['band'])} band</p></div>
</div>"""


def compact_body(player: dict, threshold: int, window: int, read: str) -> str:
    options = ''.join(f'<option value="{w}"{" selected" if w == window else ""}>Last {w}</option>' for w in WINDOWS)
    return f"""<section class="home-checker" id="free-checker" aria-labelledby="checker-title">
<div class="home-checker-head"><h2 id="checker-title">Free NFL streak checker</h2><span>Data read <time datetime="{e(read)}">{e(read)}</time></span></div>
<form autocomplete="off">
<fieldset disabled aria-label="Choose a player, yards and games">
<label>Player<input id="home-player" data-player list="home-players" value="{e(player['n'])}" required></label>
<datalist id="home-players"></datalist>
<label>Yards<input data-line type="number" min="0" step="1" inputmode="numeric" value="{threshold}" required></label>
<label>Games<select data-window>{options}</select></label>
<button class="btn primary" type="submit">Check</button>
</fieldset>
</form>
<p class="home-checker-status" role="status"></p>
<div class="home-checker-result">
<div data-result aria-live="polite">
{compact_result(player, threshold, check(player, threshold, window))}
</div>
<a class="plausible-event-name=Full+checker" href="/{SLUG}/">Open the full checker</a>
</div>
<p class="home-checker-privacy">Names you type stay in your browser. The checker loads one public data file when you use it.</p>
<noscript><p class="home-checker-privacy">Turn on JavaScript to try another result.</p></noscript>
</section>"""


SCRIPT = r"""(function () {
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
"""


def checker_body(player_count: int) -> str:
    faqs = [
        ('Where do the numbers come from?',
         '<p>From nflverse weekly player statistics for the 2024, 2025 and 2026 regular seasons, joined to the nflverse '
         f'schedules file for dates and opponents. The 2026 file was read {PLAYER_2026_READ} and is read again each '
         'Tuesday during the season.</p>'),
        ('Which number does each player use?',
         '<p>Passing yards for quarterbacks, rushing yards for running backs, and receiving yards for wide receivers and '
         'tight ends, by the position on his latest recorded game. The box starts at his median over his latest 17 games, '
         'rounded to the nearest 5 yards. Type any number you like.</p>'),
        ('What counts as a game?',
         '<p>A recorded regular-season game. Missed weeks add no game and no zero. A game equal to the number counts as '
         'reaching it. Postseason games are left out.</p>'),
        ('Is anything I type sent anywhere?',
         '<p>No. The page loads one data file and does the counting in your browser. There is no form to submit and '
         'nothing is stored.</p>'),
    ]
    return (f'<article><section class="hero search-hero"><h1>{e(TITLE)}</h1>'
            '<p class="lede">Choose a player and a yardage number. The checker counts how often he reached it in his last '
            '5 or 10 games, with a range, then looks back at his own past runs at the same rate and counts what came in '
            'the next 5 games.</p>'
            f'<p>It holds {player_count} NFL quarterbacks, running backs, wide receivers and tight ends, '
            'with their regular-season games from 2024 to 2026. The range is the Wilson 95% range: how far the true rate '
            'could plausibly be from this count, given so few games.</p>' + cta(True) + '</section>'
            '<div class="search-body" id="checker">'
            '<form class="checker-form" autocomplete="off">'
            '<label for="who">Player</label><input id="who" list="players" placeholder="Start typing a name">'
            '<datalist id="players"></datalist>'
            '<label for="line">Yards</label><input id="line" type="number" min="0" step="1" inputmode="numeric">'
            f'<label for="win">Games</label><select id="win"><option value="{WINDOWS[0]}">Last {WINDOWS[0]}</option>'
            f'<option value="{WINDOWS[1]}" selected>Last {WINDOWS[1]}</option></select></form>'
            '<p class="checker-status" aria-live="polite">Loading players.</p>'
            '<div id="result" aria-live="polite"><noscript><p>The checker needs JavaScript. Each player page under '
            '<a href="/nfl-player-stats/">NFL player stats</a> shows 2025 and 2026 counts at a fixed mark without it.</p></noscript></div>'
            f'<p>Use the <a href="/{TEAM_CHECKER_SLUG}/">NFL team points checker</a> to count team points.</p>'
            '<h2>How the later check works</h2>'
            '<p>The rate in your window falls in one of five bands: under 40%, 40 to 59%, 60 to 69%, 70 to 79%, and 80% '
            'and over. The checker walks through the player\'s games in date order. At each game it reads only the window '
            'ending there. When that rate falls in your band, it counts the next 5 games he played, then skips ahead '
            'past them, so no later game counts twice. Under 15 later games, it says so instead of showing a rate.</p>'
            '<p>Across every NFL player we checked, high recent rates came back toward the middle in the games after. '
            'Read <a href="/does-a-player-streak-hold-up/">the pooled player study</a> and the '
            '<a href="/nfl-player-stats/#carry">2025 to 2026 carry table</a>.</p>' +
            faq(faqs) +
            '<section class="sources"><h2>Sources</h2><ul>' + ''.join(
                f'<li><a href="{e(url)}">nflverse weekly player statistics, {year} CSV</a>. Read '
                f'{PLAYER_2026_READ if year == SEASONS[-1] else PLAYER_READ}.</li>'
            for year, url in zip(SEASONS, (*PLAYER_SOURCES, PLAYER_2026_SOURCE))) +
            f'<li><a href="{e(NFL_SOURCE)}">nflverse games.csv</a>. Read {NFL_READ} for 2024 and 2025, and '
            f'{NFL_READ_2026} for 2026.</li>' + nfl_credit() + '</ul></section>'
            '</div></article><script src="/streak-checker/checker.js" defer></script>')
