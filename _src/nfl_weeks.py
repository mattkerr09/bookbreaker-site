"""Scores by completed week of the 2026 NFL regular season."""
from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass
from statistics import mean

from content import NFL_LICENSE, NFL_LICENSE_LABEL, cell, e, table
from nfl import TEAM_BY_CODE
from nfl_2026 import long_date
from stats import NFL_FILE_2026, NFL_READ_2026, NFL_SOURCE

FIELDS = ('season', 'game_type', 'week', 'game_id', 'gameday', 'away_team', 'away_score', 'home_team', 'home_score')


@dataclass(frozen=True)
class Game:
    id: str
    date: str
    away: str
    away_points: int
    home: str
    home_points: int


@dataclass(frozen=True)
class Week:
    number: int
    games: tuple[Game, ...]
    earlier: tuple[Game, ...]


def weeks() -> list[Week]:
    """Read the schedule, keeping a week only when both scores are set in every game."""
    schedule = defaultdict(list)
    # Keep unfinished schedule rows here so a week with missing scores stays out.
    with NFL_FILE_2026.open(newline='') as source:
        reader = csv.reader(source)
        header = next(reader)
        positions = [(key, header.index(key)) for key in FIELDS]
        for cells in reader:
            row = {key: cells[index] for key, index in positions}
            if row['season'] == '2026' and row['game_type'] == 'REG':
                schedule[int(row['week'])].append(row)

    played, earlier = [], []
    for number, rows in sorted(schedule.items()):
        games = tuple(Game(r['game_id'], r['gameday'], r['away_team'], int(r['away_score']),
                           r['home_team'], int(r['home_score']))
                      for r in sorted(rows, key=lambda r: (r['gameday'], r['game_id']))
                      if r['away_score'] not in ('', 'NA') and r['home_score'] not in ('', 'NA'))
        if len(games) == len(rows):
            played.append(Week(number, games, tuple(earlier)))
        earlier.extend(games)
    return played


def _team_link(code: str) -> str:
    team = TEAM_BY_CODE[code]
    return f'<a href="/{e(team["slug"])}/">{e(team["name"])}</a>'


def week_table(week: Week) -> str:
    rows = [[cell(g.date, True), f'<td>{_team_link(g.away)}</td>', cell(g.away_points),
             f'<td>{_team_link(g.home)}</td>', cell(g.home_points)] for g in week.games]
    return table(['Date', 'Away team', 'Away points', 'Home team', 'Home points'], rows,
                 f'Week {week.number} game scores')


def _points_by_team(game: Game) -> tuple[tuple[str, int, int], tuple[str, int, int]]:
    return ((game.away, game.away_points, game.home_points), (game.home, game.home_points, game.away_points))


def _comparison(points: int, average: float | None) -> str:
    if average is None:
        return '-'
    if points == average:
        return 'Equal'
    return 'Above' if points > average else 'Below'


def team_rows(week: Week) -> list[dict]:
    past = defaultdict(list)
    for game in week.earlier:
        for code, scored, allowed in _points_by_team(game):
            past[code].append((scored, allowed))
    rows = []
    for game in week.games:
        for code, scored, allowed in _points_by_team(game):
            history = past[code]
            avg_scored, avg_allowed = (map(mean, zip(*history)) if history else (None, None))
            rows.append(dict(team=code, scored=scored, allowed=allowed, avg_scored=avg_scored,
                             avg_allowed=avg_allowed, scored_vs_avg=_comparison(scored, avg_scored),
                             allowed_vs_avg=_comparison(allowed, avg_allowed)))
    return sorted(rows, key=lambda row: TEAM_BY_CODE[row['team']]['name'])


def week_facts(week: Week) -> list[str]:
    scores = [(points, TEAM_BY_CODE[code]['name']) for game in week.games
              for code, points, _ in _points_by_team(game)]
    facts = []
    for label, points in (('highest', max(scores)[0]), ('lowest', min(scores)[0])):
        names = ', '.join(sorted(name for score, name in scores if score == points))
        facts.append(f'The {label} team score was {points}, by {names}.')
    home_more = sum(g.home_points > g.away_points for g in week.games)
    ties = sum(g.home_points == g.away_points for g in week.games)
    count = len(week.games)
    return facts + [f'Home teams scored more in {home_more} of {count} games.',
                    f'In {ties} of {count} games, the two teams scored the same number of points.']


def slug(week: Week) -> str:
    return f'2026-week-{week.number}'


def title(week: Week) -> str:
    return f'NFL Week {week.number} scores, 2026'


def description(week: Week) -> str:
    return f'2026 NFL Week {week.number} game scores and each team’s points scored and allowed beside its earlier season averages.'


def _average_cell(value: float | None) -> str:
    return cell('-' if value is None else f'{value:.1f}')


def page_body(week: Week) -> str:
    teams = team_rows(week)
    byes = sorted(TEAM_BY_CODE[code]['name'] for code in TEAM_BY_CODE.keys() - {row['team'] for row in teams})
    bye_text = f'Teams on a bye this week were {", ".join(byes)}.' if byes else 'No teams had a bye this week.'
    rows = [[f'<th scope="row">{_team_link(row["team"])}</th>', cell(row['scored']), cell(row['allowed']),
             _average_cell(row['avg_scored']), cell(row['scored_vs_avg']),
             _average_cell(row['avg_allowed']), cell(row['allowed_vs_avg'])] for row in teams]
    headers = ['Team', 'Points scored', 'Points allowed', 'Earlier average scored', 'Scored vs. average',
               'Earlier average allowed', 'Allowed vs. average']
    facts = ''.join(f'<li>{e(fact)}</li>' for fact in week_facts(week))
    return (f'<article><section class="hero search-hero"><h1>{e(title(week))}</h1>'
            f'<p class="lede">{e(description(week))}</p></section><div class="search-body">'
            '<h2>Game scores</h2>' + week_table(week) + '<h2>Team points</h2>' +
            table(headers, rows, f'Week {week.number} points and earlier 2026 averages') +
            f'<p>{e(bye_text)}</p><h2>Week facts</h2><ul>{facts}</ul>'
            '<section id="method"><h2>How we counted</h2>'
            '<p>We used the week numbers in the 2026 regular season schedule. '
            'We show a week once every game in it has two final scores. '
            'Home and away are the sides listed in the schedule.</p>'
            '<p>Each team’s averages use its completed games from earlier weeks. '
            'We show a dash if it had played no earlier game. '
            'We show averages to one decimal place and compare this week’s points with the full averages.</p>'
            '</section><section class="sources"><h2>Sources</h2>'
            f'<p>We read the nflverse schedule on <time datetime="{e(NFL_READ_2026)}">'
            f'{e(long_date(NFL_READ_2026))}</time>. {e(NFL_SOURCE)}</p>'
            f'<p>nflverse publishes this data under {e(NFL_LICENSE_LABEL)}. {e(NFL_LICENSE)} '
            'BookBreaker counted the games and worked out the averages.</p></section></div></article>')


def index_body() -> str:
    items = []
    for week in reversed(weeks()):
        start, end = week.games[0].date, week.games[-1].date
        date_range = long_date(start) if start == end else f'{long_date(start)} to {long_date(end)}'
        count = len(week.games)
        games = 'game' if count == 1 else 'games'
        items.append(f'<li><a href="/{e(slug(week))}/">Week {e(week.number)}</a>, '
                     f'{e(count)} {games}, {e(date_range)}</li>')
    listing = '<ul>' + ''.join(items) + '</ul>' if items else '<p>The data has no full weeks of scores.</p>'
    return ('<article><section class="hero search-hero"><h1>2026 NFL scores by week</h1></section>'
            '<div class="search-body">' + listing + '</div></article>')
