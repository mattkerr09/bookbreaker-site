"""Runs at each player's page mark across the 2024 to 2026 regular seasons."""
from __future__ import annotations

from collections import defaultdict

from content import cell, e, nfl_credit, table
from nfl import count_text
from nfl_players import join_games
from pages import PLAYER_PAGES
from player_data import read_2026_rows, read_player_rows, thresholds
from stats import current_season_scores, season_scores


def runs(games: list[dict], mark: int) -> dict:
    """Count runs in date order. Keep the first longest run if lengths tie."""
    current = longest = k = 0
    start = end = None
    for i, game in enumerate(games):
        if game['yards'] < mark:
            current = 0
            continue
        current += 1
        k += 1
        if current > longest:
            longest = current
            start = games[i - current + 1]['date']
            end = game['date']
    return dict(current=current, longest=longest, start=start, end=end, k=k, n=len(games))


def _current_order(row: dict) -> tuple[int, int, str]:
    return -row['current'], -row['longest'], row['name']


def report(players: list[dict] | None = None) -> list[dict]:
    """Use the build's player catalog and each player's newest recorded team."""
    schedule = {(code, game['id']): game
                for season in (season_scores(season=2024), season_scores(season=2025), current_season_scores())
                for code, games in season.items() for game in games}
    logs = defaultdict(list)
    for row in read_player_rows() + read_2026_rows():
        logs[row['player_id']].append(row)

    rows = []
    for p in PLAYER_PAGES if players is None else players:
        games = join_games(logs[p['player_id']], schedule, p)
        if len(games) < 8:
            continue
        mark = thresholds(p['median'])[1]
        newest = games[-1]
        rows.append(dict(name=p['name'], slug=p['slug'], team=newest['team'], position=p['position'],
                         stat=p['stat'], mark=mark, latest=newest['date'], **runs(games, mark)))
    return sorted(rows, key=_current_order)


def _with_ties(rows: list[dict], limit: int, key: str) -> list[dict]:
    if len(rows) <= limit:
        return rows
    cutoff = rows[limit - 1][key]
    return [row for row in rows if row[key] >= cutoff]


def _table_cells(row: dict) -> list[str]:
    player = f'<th scope="row"><a href="/{e(row["slug"])}/">{e(row["name"])}</a></th>'
    return [player, cell(row['team']), cell(row['stat'].replace('_', ' ')), cell(row['mark'])]


def body(rows: list[dict], read_date: str) -> str:
    current = sorted((row for row in rows if row['current'] >= 3), key=_current_order)
    longest = sorted((row for row in rows if row['longest']), key=lambda row: (-row['longest'], row['name']))
    current_cells = [_table_cells(row) + [cell(row['current']), cell(row['longest']), cell(count_text(row))]
                     for row in _with_ties(current, 40, 'current')]
    longest_cells = [_table_cells(row) + [cell(row['longest']), cell(row['start']), cell(row['end'])]
                     for row in _with_ties(longest, 20, 'longest')]
    headers = ['Player', 'Last team', 'Stat', 'Mark in yards']
    return ('<article><section class="hero search-hero"><h1>NFL players on a run</h1>'
            '<p class="lede">See who reached his yardage mark in the most games in a row. '
            "A current run counts back from each player's latest game. The longest run can fall anywhere "
            'in the 2024, 2025 and 2026 regular seasons.</p></section>'
            '<div class="search-body player-body"><h2>Current runs</h2>' +
            table(headers + ['Current run', 'Longest run', 'Games at mark'], current_cells,
                  'Top 40 current runs of 3 games or more, plus ties') +
            '<h2>Longest runs</h2>' +
            table(headers + ['Longest run', 'First game', 'Last game'], longest_cells,
                  'Top 20 longest runs across the three seasons, plus ties') +
            '<section id="method"><h2>How we counted</h2>'
            '<p>Each player keeps the rounded 2025 median mark from his page. '
            'Only recorded regular season games count. Weeks with no recorded game are skipped. '
            'A blank yardage value counts as zero. '
            'Games at or above the mark count toward a run. A game below the mark ends it.</p>'
            '<p>Runs can span seasons. The last team is the team in the latest recorded game. '
            'We show players with at least 8 games. If a player had two runs of the same longest length, '
            'we show the earlier dates.</p>'
            '<p>A run describes past games and does not say what comes next.</p>'
            f'<p>Data read on <time datetime="{e(read_date)}">{e(read_date)}</time>.</p></section>'
            '<section class="sources"><h2>Sources</h2><ul>' + nfl_credit() + '</ul></section></div></article>')
