"""Home page components assembled from the site's existing counts and facts."""
from __future__ import annotations

from decimal import Decimal

import checker
from content import CLAIMS, FACTS, cell, claim, e, table
from costs import annual_cost, planned_cost
from nfl_2026 import long_date
from player_data import PLAYER_READ
from stats import BANDS, HORIZON, NFL_READ, NFL_SOURCE

RIVALS = ('linemate', 'madness', 'dimers')

ICONS = {
    'check': 'M5 12l4 4L19 6',
    'cross': 'M7 7l10 10M17 7L7 17',
    'count': 'M4 19h16M6 15v-4m4 4V8m4 7V5m4 10V9',
    'filter': 'M4 6h16M4 12h16M4 18h16M8 4v4m8 2v4m-6 2v4',
    'later': 'M4 6v5h5M4 11a8 8 0 1 1 1.5 6M12 8v5l3 2',
    'device': 'M4 5h16v11H4zM2 19h20',
    'offline': 'M4 9l4-2m4-1a13 13 0 0 1 8 3M7 13a8 8 0 0 1 4-2m5 1 1 1m-7 4a3 3 0 0 1 4 0m-2 3h.01M3 3l18 18',
    'target': 'M12 3a9 9 0 1 0 9 9m-9-5a5 5 0 1 0 5 5m-5 0 8-8m-4 0h4v4',
    'menu': 'M4 6h16M4 12h16M4 18h16',
}


def icon(name: str, size: int = 24) -> str:
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" aria-hidden="true" fill="none" '
            f'stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">'
            f'<path d="{ICONS[name]}"/></svg>')


def buttons() -> str:
    return ('<div class="cta home-actions"><a class="btn primary plausible-event-name=Free+checker+button" '
            'href="#free-checker" data-focus-checker>'
            'Try the free checker</a><a class="btn ghost" href="#price">See the planned price</a></div>')


def button_block(player_count: int) -> str:
    return (f'<div class="home-button-block">{claim("price")}'
            '<p><strong>No download yet.</strong></p>'
            f'<p>Free checker: {player_count} NFL players, {checker.SEASONS[0]} to {checker.SEASONS[-1]} '
            'regular seasons.</p></div>')


def team_example(x: dict) -> str:
    bars = ''.join(f'<i class="{"y" if hit else ""}"></i>' for hit in x["bars"])
    return f"""<article class="home-card home-example" id="detroit-example">
<h3 class="home-result-title">{x['team']}, {x['line']} or more points</h3>
<div class="home-result-grid">
<div><p>Full season</p><strong class="home-result-count">{x['k']} of {x['n']}</strong>
<p>Range {x['lo']}% to {x['hi']}%.</p>
<div class="trend-bars home-result-bars" aria-hidden="true">{bars}</div></div>
<div><p>Last {x['last_n']} games</p><strong class="home-result-later">{x['last_k']} of {x['last_n']}</strong>
<p>Range {x['last_lo']}% to {x['last_hi']}%.</p></div>
</div>
<p class="home-example-split">First {x['first_n']} games: {x['first_k']} of {x['first_n']}. The {x['after_n']} after:
{x['after_k']} of {x['after_n']}.</p>
<p class="home-note">Computed for this site from the {x['season']} regular season. This split compares two parts of
the season. See the <a href="/how-often-did-a-player-clear-a-number/">Detroit game count</a>.</p>
<p class="home-note"><a href="{e(NFL_SOURCE)}">nflverse schedules</a>, read {NFL_READ}.</p>
</article>"""


def player_examples(players: list[dict], read: str) -> str:
    """Use a high and a low band, with enough later games where the logs allow it."""
    cards = []
    window = checker.WINDOWS[-1]
    for name, target, label in (('Jahmyr Gibbs', BANDS[-1], 'High band'), ('Amon-Ra St. Brown', BANDS[0], 'Low band')):
        player = next(p for p in players if p['n'] == name)
        yards = {game[2] for game in player['g'] if game[2] >= 0}
        thresholds = sorted(yards | {0, max(yards, default=0) + 1}, key=lambda t: (abs(t - player['m']), t))
        matches = [(t, checker.check(player, t, window)) for t in thresholds]
        matches = [(t, result) for t, result in matches if result['band'] == target]
        threshold, result = next((pair for pair in matches if pair[1]['later']), matches[0])
        cards.append(f'<article class="home-card home-example" data-band="{e(label)}">'
                     f'<p class="home-example-kind">{e(label)}</p>{checker.compact_result(player, threshold, result)}'
                     f'<p class="home-note">Computed for this site from nflverse player games, read {e(read)}.</p></article>')
    return '\n'.join(cards)


def features() -> str:
    items = (
        ('count', 'A count and range', 'counts'),
        ('filter', 'Choose games to count', 'filters'),
        ('later', 'Check what came after', 'held'),
        ('device', 'Keep history on device', 'local'),
        ('offline', 'Read stats while offline', 'offline'),
        ('target', 'Set your own number', 'threshold'),
    )
    return '\n'.join(f'<article class="home-card">{icon(symbol)}<h3>{title}</h3>{claim(key)}</article>'
                     for symbol, title, key in items)


def steps() -> str:
    items = (
        ('Choose a player', 'Start with a name. The checker uses the yardage stat for that player’s position.',
         '<rect x="12" y="12" width="152" height="56" rx="10"/><circle cx="41" cy="31" r="7"/>'
         '<path d="M29 51a12 12 0 0 1 24 0m15-18h53m-53 15h35m34-10 5 5 5-5"/>'),
        ('Type a yardage number', f'Choose the last {checker.WINDOWS[0]} or {checker.WINDOWS[1]} games. '
         'A game counts as a reach if the player met or passed your number.',
         '<rect x="12" y="12" width="152" height="56" rx="10"/>'
         '<path d="M40 49V31h11v9H40m19-9h11v18H59zm20 0h11v18H79zm23-6v30m32-19 5-5 5 5m-10 8 5 5 5-5"/>'),
        ('Read the result', 'Look at the count, the range and what happened in the games after similar past runs.',
         '<rect x="12" y="12" width="152" height="56" rx="10"/><path d="M31 41h114M55 31v20m64-20v20"/>'
         '<rect x="55" y="35" width="64" height="12" rx="5" fill="currentColor" opacity=".3"/>'
         '<circle cx="87" cy="41" r="4" fill="currentColor"/>'),
    )
    return '\n'.join(f'<li class="home-card"><svg width="176" height="80" viewBox="0 0 176 80" '
                     f'aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.75" '
                     f'stroke-linecap="round" stroke-linejoin="round">{diagram}</svg><h3>{title}</h3><p>{copy}</p></li>'
                     for title, copy, diagram in items)


def proof(study: dict, game_count: int) -> str:
    window = checker.WINDOWS[0]
    row = study[window]['bands'][-1]
    shown = round(100 * row['shown'])
    later = round(100 * row['later'])
    lo, hi = (round(100 * value) for value in row['range'])
    tiles = (
        (shown, '%', 'Average rate in past runs', f'Player yards study, last {window} games in the {BANDS[-1]} band.'),
        (later, '%', 'Rate in later games', f'Player yards study, {row["k"]} of {row["n"]} games. Range {lo}% to {hi}%.'),
        (study[window]['players'], '', 'Player logs in the study', f'nflverse weekly stats, read {PLAYER_READ}.'),
        (game_count, '', 'NFL regular-season games in 2025', f'nflverse schedules, read {NFL_READ}.'),
    )
    return '\n'.join(f'<article class="home-card home-metric"><p class="home-metric-value">'
                     f'<span class="home-visually-hidden">{value}{suffix}</span>'
                     f'<span aria-hidden="true" data-count="{value}">{value}{suffix}</span></p>'
                     f'<h3>{title}</h3><p class="home-note">{source}</p></article>'
                     for value, suffix, title, source in tiles)


def proof_method() -> str:
    return f"""<details class="home-method"><summary>How we measured</summary>
<p>The player study set each yardage number using that player’s rounded-up 2024 median. It found runs in 2025 and
counted up to {HORIZON} played games after each. Within each band, a later game counted only once. The game count comes
from completed games in the 2025 regular-season schedule, with each game counted once.</p>
<p><a href="/does-a-player-streak-hold-up/">Read the player yards study</a>.</p>
</details>"""


def fact_text(key: str) -> str:
    return FACTS[key]['text']


def price_read_dates() -> list[tuple[str, str]]:
    return [(fact_text(f'{rival}-name'), FACTS[f'{rival}-price']['readAt']) for rival in RIVALS]


def cost_read_note() -> str:
    reads = [f'{e(name)} on <time datetime="{e(read_at)}">{e(long_date(read_at[:10]))}</time>'
             for name, read_at in price_read_dates()]
    return f'We read prices for {", ".join(reads[:-1])}, and {reads[-1]}.'


def annual_prices() -> tuple[tuple[str, str, str, str], ...]:
    return (
        (fact_text('linemate-name'), 'Lower annual price', fact_text('linemate-annual-low'), fact_text('linemate-annual-low')),
        (fact_text('linemate-name'), 'Higher annual price', fact_text('linemate-annual-high'), fact_text('linemate-annual-high')),
        (fact_text('madness-name'), 'Pro annual price', fact_text('madness-annual'), fact_text('madness-annual')),
        (fact_text('dimers-name'), f"Stated price when read {FACTS['dimers-price']['readAt'].split('T')[0]}",
         fact_text('dimers-annual-first'), fact_text('dimers-annual-later')),
    )


def comparison(name: str) -> str:
    def listed(key: str, words: str) -> bool | None:
        return True if words in fact_text(key).lower() else None

    def money(years: int) -> list[str]:
        low, high, madness, dimers = [annual_cost(first, later, years) for _, _, first, later in annual_prices()]
        return [planned_cost(years, True), f'{low} to {high}', madness, dimers]

    def entry(product: str, value, key: str | None) -> str:
        if value is True or value is False:
            symbol, word = ('check', 'Yes') if value else ('cross', 'No')
            value = f'<span class="home-compare-{symbol}">{icon(symbol, 16)}{word}</span>'
        else:
            value = e(value if value is not None else 'Unclear')
        if key:
            read_at = FACTS[key]['readAt']
            value += f'<br><small>Read <time datetime="{e(read_at)}">{e(read_at[:10])}</time></small>'
        return (f'<td role="cell"><span class="home-compare-label" aria-hidden="true">{e(product)}</span>{value}</td>')

    headers = ['App', f'{name} plan', *[fact_text(rival + '-name') for rival in RIVALS]]
    first = money(1)
    later = money(2)
    linemate_low, linemate_high, madness, dimers = [renewal for _, _, _, renewal in annual_prices()]
    optional = Decimal(later[0][1:]) - Decimal(first[0][1:])
    minute_limit = False if listed('method-missing', 'minutes and snaps are outside the first version') else None
    # Our own column never says Unclear: each cell is the plan as the claims and method facts give it.
    own_platform = 'Mac and Windows' if 'for mac and windows' in CLAIMS['desktop']['text'].lower() else None
    no_lineup = 'Not in the plan' if listed('method-trend', 'split by home, away or opponent') else None
    annual_keys = [None, 'linemate-annual-low', 'madness-annual', 'dimers-annual-first']
    later_keys = [None, 'linemate-annual-low', 'madness-annual', 'dimers-annual-later']
    filter_keys = [None, None, 'madness-filters', None]
    rows = [
        ('First year', first, annual_keys),
        ('Each later year', [f'${optional:.2f} optional', f'{linemate_low} to {linemate_high}', madness, dimers], later_keys),
        ('Two years at these prices', later, annual_keys),
        ('Three years at these prices', money(3), annual_keys),
        ('One-time price without later updates', [planned_cost(1, False), None, None, None], [None] * 4),
        ('Phone app', [own_platform, listed('linemate-platform', 'has a phone app'),
                       listed('madness-platform', 'has a phone app'), listed('dimers-platform', 'ios and android')],
         [None, *[rival + '-platform' for rival in RIVALS]]),
        ('Free tier listed', ['Free browser checker', None, listed('madness-free', 'listed a free tier'), None],
         [None, None, 'madness-free', None]),
        ('Opponent filter', [listed('method-trend', 'home, away or opponent'), None,
                             listed('madness-filters', 'minutes, opponent'), None], filter_keys),
        ('Player minutes filter', [minute_limit, None, listed('madness-filters', 'filters for minutes'), None], filter_keys),
        ('Lineup filter', [no_lineup, None, listed('madness-filters', 'who is in the lineup'), None], filter_keys),
    ]
    grid = table(headers, [[cell(label, True), *map(entry, headers[1:], values, keys)] for label, values, keys in rows],
                 'Published prices and features')
    # Preserve table semantics for browsers that drop native roles when rows are stacked.
    for tag, role in (('table', 'table'), ('thead', 'rowgroup'), ('tbody', 'rowgroup'), ('tr', 'row')):
        grid = grid.replace(f'<{tag}>', f'<{tag} role="{role}">')
    grid = grid.replace('<th scope="col"', '<th role="columnheader" scope="col"')
    grid = grid.replace('<th scope="row"', '<th role="rowheader" scope="row"')
    return (grid +
            '<p class="home-note">Unclear means the saved reads did not answer the question.</p>'
            '<p><strong>For phone use, Linemate already has an app.</strong> '
            'PropsMadness also lists filters for minutes and who is in the lineup.</p>')


def cost_bars(name: str) -> str:
    plans = [(name, 'Without later updates', [planned_cost(y, False) for y in (1, 2, 3)]),
             (name, 'With later updates', [planned_cost(y, True) for y in (1, 2, 3)])]
    plans.extend((rival, label, [annual_cost(first, later, y) for y in (1, 2, 3)])
                 for rival, label, first, later in annual_prices())
    largest = max(Decimal(price[1:]) for _, _, prices in plans for price in prices)
    groups = []
    for i, year in enumerate((1, 2, 3)):
        bars = []
        for product, label, prices in plans:
            price = prices[i]
            width = 100 * Decimal(price[1:]) / largest
            bars.append(f'<li class="{"home-cost-own" if product == name else "home-cost-rival"}">'
                        f'<span><strong>{e(product)}</strong><small>{e(label)}</small></span>'
                        f'<b>{price}</b><span class="home-cost-track" aria-hidden="true">'
                        f'<i style="--bar:{width:.2f}%"></i></span></li>')
        title = 'One year' if year == 1 else 'Two years' if year == 2 else 'Three years'
        groups.append(f'<article class="home-card home-cost-year" data-years="{year}">'
                      f'<h3>{title}</h3><ul>{"".join(bars)}</ul></article>')
    return '\n'.join(groups)
