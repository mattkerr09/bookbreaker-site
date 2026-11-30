"""The NFL team points checker, built from the local 2025 and 2026 schedules."""
from __future__ import annotations

from content import cell, e, nfl_credit, table
from nfl import TEAM_BY_CODE, count_text, interval
from pages import TEAM_CHECKER_SLUG as SLUG
from stats import (BANDS, HORIZON, MIN_FUTURE, NFL_READ, NFL_READ_2026, NFL_SOURCE, band, current_season_scores,
                   rate, season_scores, spots)

TITLE = 'NFL team points checker'
DESCRIPTION = ('Choose an NFL team and see how often it scored or allowed your chosen number of points in its last '
               '5 or 10 games. See what followed similar past runs.')
WINDOWS = (5, 10)
STAT_INDEX = {'scored': 1, 'allowed': 2}


def team_data() -> dict:
    """Each game is [ISO date, points scored, points allowed, H or A, opponent code]."""
    prior, current = season_scores(), current_season_scores()
    teams = {}
    for code, team in sorted(TEAM_BY_CODE.items(), key=lambda item: item[1]['name']):
        games = sorted(prior[code] + current.get(code, []), key=lambda game: (game['date'], game['id']))
        teams[code] = {'n': team['name'], 'g': [[g['date'], g['points'], g['allowed'], g['site'][0].upper(), g['opponent']]
                                               for g in games]}

    # Look up the same rounded percentages and bands in the browser as in Python.
    rates = [[]]
    for n in range(1, max(len(team['g']) for team in teams.values()) + 1):
        row = [rate([1] * k + [0] * (n - k), 1) for k in range(n + 1)]
        rates.append([[r['pct'], r['lo'], r['hi']] for r in row])
    bands = [[]] + [[BANDS[band(k, n)] for k in range(n + 1)] for n in range(1, max(WINDOWS) + 1)]
    return {'teams': teams, 'read': {'2025': NFL_READ, '2026': NFL_READ_2026},
            'rates': rates, 'bands': bands, 'horizon': HORIZON, 'min_later': MIN_FUTURE}


def check(team: dict, stat: str, threshold: int, window: int) -> dict:
    """Count one team's games using the shared at-or-above rules for both stats."""
    index = STAT_INDEX[stat]
    direction = -1 if stat == 'allowed' else 1
    values = [direction * game[index] for game in team['g']]
    mark = direction * threshold
    recent = values[-window:]
    result = rate(recent, mark)
    target = band(result['k'], result['n'])
    later = [value for d in spots(values, mark, len(recent), target) for value in values[d + 1:d + 1 + HORIZON]]
    return {**result, 'band': BANDS[target], 'bars': [value >= mark for value in recent],
            'later_count': len(later), 'later': rate(later, mark) if len(later) >= MIN_FUTURE else None}


def compact_body(team: dict, stat: str, threshold: int, window: int) -> str:
    """Render a result card that can be read before the browser script runs."""
    result = check(team, stat, threshold, window)
    later = result['later']
    later_count = count_text(later) if later else 'Too few past spots to tell'
    later_range = (f'Wilson 95% range {interval(later)}.' if later else
                   f"{result['later_count']} later games. This check needs {MIN_FUTURE}.")
    direction = 'more' if stat == 'scored' else 'fewer'
    bars = ''.join(f'<i class="{"y" if hit else ""}"></i>' for hit in result['bars'])
    return f"""<div class="checker-card" aria-live="polite" aria-atomic="true">
<h2 data-title>{e(team['n'])}, last {window}</h2>
<p data-mark>{stat.capitalize()} {threshold} points or {direction}</p>
<p class="checker-big" data-count>{count_text(result)}</p>
<p data-range>Wilson 95% range {interval(result)}.</p>
<div class="trend-bars" data-bars aria-hidden="true">{bars}</div>
<h3>After similar past runs</h3>
<p data-band>{e(result['band'])} band</p>
<p><strong data-later-count>{later_count}</strong></p>
<p data-later-range>{later_range}</p>
</div>"""


def checker_body(data: dict, code: str = 'DET', stat: str = 'scored', threshold: int = 24, window: int = 10) -> str:
    teams = data['teams']
    team = teams[code]
    result = check(team, stat, threshold, window)
    team_options = ''.join(f'<option value="{e(key)}"{" selected" if key == code else ""}>{e(item["n"])}</option>'
                           for key, item in teams.items())
    stat_options = ''.join(f'<option value="{key}"{" selected" if key == stat else ""}>{label}</option>'
                           for key, label in (('scored', 'Points scored'), ('allowed', 'Points allowed')))
    window_options = ''.join(f'<option value="{n}"{" selected" if n == window else ""}>Last {n}</option>' for n in WINDOWS)
    caption = f"{team['n']}, games counted"
    rows = [[cell(day), cell(teams[opponent]['n']), cell('Home' if side == 'H' else 'Away'), cell(scored), cell(allowed),
             cell('Yes' if hit else 'No')]
            for (day, scored, allowed, side, opponent), hit in zip(team['g'][-window:], result['bars'])]
    games = table(['Date', 'Opponent', 'Home or away', 'Points scored', 'Points allowed', 'Met the mark'], rows, caption)
    return (f'<article><section class="hero search-hero"><h1>{e(TITLE)}</h1>'
            '<p class="lede">Choose a team, a points mark and the last 5 or 10 games. Count how often the team scored '
            'at least that many points or allowed that many or fewer.</p></section>'
            f'<div class="search-body" id="team-checker" data-source="/{SLUG}/nfl.json">'
            '<form autocomplete="off"><fieldset class="checker-form" disabled><legend>Choose games to count</legend>'
            f'<label for="team-code">Team</label><select id="team-code">{team_options}</select>'
            f'<label for="team-stat">Stat</label><select id="team-stat">{stat_options}</select>'
            '<label for="team-mark">Points</label><input id="team-mark" type="number" min="0" step="1" '
            f'inputmode="numeric" value="{threshold}" required>'
            f'<label for="team-window">Games</label><select id="team-window">{window_options}</select>'
            '<button class="btn primary" type="submit">Check</button></fieldset></form>'
            '<p class="checker-status" role="status"></p>'
            '<noscript><p>Turn on JavaScript to try another result.</p></noscript>' +
            compact_body(team, stat, threshold, window) + games +
            '<h2>How we counted</h2>'
            '<p>We used played regular-season games from 2025 and 2026. A score equal to your mark counts for either stat. '
            'The Wilson 95% range shows how much uncertainty comes with a short count.</p>'
            '<p>We look back through the same team’s games, using the same mark and window. When a past window lands in '
            f'the same rate band, we count up to {HORIZON} games played after it. Each later game counts once. '
            f'We show a later result when there are at least {MIN_FUTURE} later games.</p>'
            '<p>The checker describes past games and does not say what comes next.</p>'
            '<section class="sources"><h2>Sources</h2><ul>'
            f'<li><a href="{e(NFL_SOURCE)}">nflverse schedules</a>. '
            f'2025 data read <time datetime="{e(data["read"]["2025"])}">{e(data["read"]["2025"])}</time>. '
            f'2026 data read <time datetime="{e(data["read"]["2026"])}">{e(data["read"]["2026"])}</time>.</li>' +
            nfl_credit() + f'</ul></section></div></article><script src="/{SLUG}/checker.js" defer></script>')


SCRIPT = r"""(function () {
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
"""
