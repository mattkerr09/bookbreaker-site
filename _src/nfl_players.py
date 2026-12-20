"""Player game logs, measured observations and HTML for the NFL player batch."""
from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable
from hashlib import sha256
from itertools import groupby
from statistics import mean, median

from content import cell, cta, e, faq, nfl_credit, table
from nfl import TEAM_BY_CODE, count_text, interval, team_link
from worked_examples import PLAYERS as EXAMPLE_PLAYERS
from pages import PLAYER_INDEX, PLAYER_PAGES, PLAYER_RUNS
from nfl_2026 import long_date
from player_data import (PLAYER_2026_READ, PLAYER_2026_SOURCE, PLAYER_READ, PLAYER_SOURCES, read_2026_rows,
                         read_player_rows, thresholds)
from stats import (BANDS, NFL_READ, NFL_READ_2026, NFL_SOURCE, band, current_season_scores, held_up, rate,
                   season_scores)

POSITION_FIELDS = {
    'QB': (('completions', 'Completions'), ('attempts', 'Attempts'), ('passing_yards', 'Passing yards'),
           ('passing_tds', 'Passing TDs'), ('passing_interceptions', 'Interceptions'), ('rushing_yards', 'Rushing yards')),
    'RB': (('carries', 'Carries'), ('rushing_yards', 'Rushing yards'), ('rushing_tds', 'Rushing TDs'),
           ('receptions', 'Receptions'), ('receiving_yards', 'Receiving yards')),
    'WR': (('targets', 'Targets'), ('receptions', 'Receptions'), ('receiving_yards', 'Receiving yards'),
           ('receiving_tds', 'Receiving TDs')),
}
POSITION_FIELDS['TE'] = POSITION_FIELDS['WR']
ROLE_FIELD = {'QB': 'attempts', 'RB': 'carries', 'WR': 'targets', 'TE': 'targets'}
ROLE_LABEL = {'QB': 'pass attempts', 'RB': 'carries', 'WR': 'targets', 'TE': 'targets'}
ROLE_SINGULAR = {'QB': 'pass attempt', 'RB': 'carry', 'WR': 'target', 'TE': 'target'}

OPPONENT_CAVEATS = (
    'The mix of opponents differed at home and away.',
    'His home and away games came against different sets of teams.',
    'He saw a different mix of teams on the road than he did at home.',
    'The opponents in his home games were a different mix from those in his away games.',
    'The two groups played a different mix of opponents.',
    'Who he played at home differed from who he played away.',
    'The away games had a different set of opponents from the home games.',
    'Some teams appear in one group only.',
)
SEASON_CAVEATS = (
    'Only 2025 games set the mark and the band.',
    'The mark and band come from his 2025 log alone.',
    'Both values, the band and the mark, use 2025 results only.',
    'His 2025 mark and band stayed fixed when the 2026 games were added.',
    'His games in 2025 fixed both the mark and the band for 2026.',
    'Nothing from 2026 went into his 2025 mark or band.',
    'The band and mark were set before 2026 play began, using only his 2025 games.',
    'The 2025 log is the only source for the mark and its band.',
)
WILSON_CAVEATS = (
    'The Wilson range shows which rates fit the count if each game had the same chance of reaching the mark. '
    'A few games can leave a wide range.',
    'With so few games, the share that reached the mark gives only a rough idea of the rate. '
    'The Wilson range shows that doubt, using the same chance for each game.',
    'Read the Wilson range as a span of rates that could fit the game count. '
    'It uses the idea that the chance of reaching the mark stays the same from game to game.',
    'A count from a short log leaves room for a higher or lower rate. '
    'The Wilson range shows how much room there is if the games share one rate.',
    'The rate could be quite a bit above or below the share in the table. '
    'The Wilson range shows how far it might be if each game has the same chance.',
    'A few game results leave doubt about how often the mark is reached. '
    'The Wilson range gives a span of rates that fit those results when each game has the same chance.',
    'Think of the Wilson range as the rates the count leaves open. '
    'It can be wide with a small log and treats the chance of reaching the mark as steady across games.',
    'The Wilson range puts limits on which rates fit this small set of games. '
    'The math uses one chance of reaching the mark for every game.',
)


def english_list(items: Iterable[str]) -> str:
    words = list(items)
    if len(words) < 2:
        return ''.join(words)
    return ', '.join(words[:-1]) + ' and ' + words[-1]


def note_variant(slug: str, note: str, variants: tuple[str, ...]) -> str:
    key = sha256(f'{slug}:{note}'.encode()).digest()
    return variants[int.from_bytes(key, 'big') % len(variants)]


def join_games(rows: list[dict], schedule: dict, p: dict) -> list[dict]:
    joined = []
    for row in rows:
        game = schedule.get((row['team'], row['game_id']))
        if game is None or game['opponent'] != row['opponent_team'] or game['week'] != int(row['week']):
            raise ValueError(f"unmatched player game: {row['game_id']}")
        fields = {key: int(float(row[key] or 0)) for key, label in POSITION_FIELDS[p['position']]}
        joined.append(dict(game, **fields, team=row['team'], yards=int(float(row[p['stat']] or 0))))
    joined.sort(key=lambda g: (g['date'], g['id']))
    if len({g['id'] for g in joined}) != len(joined):
        raise ValueError('duplicate player game')
    return joined


def player_reports(rows: list[dict] | None = None, players: list[dict] = PLAYER_PAGES,
                   rows_2026: list[dict] | None = None) -> dict:
    schedules = {season: {(code, g['id']): g for code, games in season_scores(season=season).items()
                          for g in games} for season in (2024, 2025)}
    schedule_2026 = {(code, g['id']): g for code, games in current_season_scores().items() for g in games}
    through = max(g['date'] for g in schedule_2026.values())
    logs, logs_2026 = defaultdict(list), defaultdict(list)
    for row in read_player_rows() if rows is None else rows:
        if row['season_type'] == 'REG' and row['season'] in ('2024', '2025'):
            logs[row['player_id']].append(row)
    for row in read_2026_rows() if rows_2026 is None else rows_2026:
        if row['season_type'] == 'REG' and row['season'] == '2026':
            logs_2026[row['player_id']].append(row)
    reports = {}
    for p in players:
        joined = []
        for season in (2024, 2025):
            joined += join_games([row for row in logs[p['player_id']] if row['season'] == str(season)],
                                 schedules[season], p)
        joined.sort(key=lambda g: (g['date'], g['id']))
        now = join_games(logs_2026[p['player_id']], schedule_2026, p)
        current = [g for g in joined if g['season'] == 2025]
        scores = [g['yards'] for g in current]
        lines = thresholds(p['median']) if len(scores) > 1 and p['median'] > 0 else ()
        t = lines[1] if lines else None
        last = rate(scores[-10:], t) if t is not None else None
        later = (held_up({'player': [dict(points=g['yards']) for g in joined]}, t, 10)[band(last['k'], last['n'])]
                 if last is not None else None)
        split_groups = [('Home', [g for g in current if g['site'] == 'home']),
                        ('Away', [g for g in current if g['site'] == 'away']),
                        ('Division', [g for g in current if g['division']]),
                        ('Other opponents', [g for g in current if not g['division']])]
        splits = {label: rate([g['yards'] for g in games], t) if games and t is not None else None
                  for label, games in split_groups}
        longest = running = 0
        for value in scores:
            running = running + 1 if t is not None and value >= t else 0
            longest = max(longest, running)
        reports[p['player_id']] = dict(games=current, scores=scores, threshold=t, thresholds=lines,
                                       last=last, season=rate(scores, t) if t is not None else None,
                                       later=later, splits=splits,
                                       longest=longest, total=sum(scores), now=now, through=through,
                                       now_rate=rate([g['yards'] for g in now], t) if now and t is not None else None)
    return reports


def player_link(p: dict) -> str:
    return f'<a href="/{p["slug"]}/">{e(p["name"])}</a>'


def team_players(code: str, players: list[dict] = PLAYER_PAGES) -> str:
    matches = [p for p in players if code in p['teams']]
    return ('<section class="team-players"><h2>Players</h2><ul>' + ''.join(
        f'<li>{player_link(p)} · {p["position"]}</li>' for p in matches) + '</ul></section>')


def player_answer(p: dict, r: dict) -> str:
    stat = p['stat'].replace('_', ' ')
    name, games, last, t = p['name'], r['games'], r['last'], r['threshold']
    if not games:
        return f"The 2025 regular season log has no games for {name}."
    if len(games) == 1:
        game = games[0]
        return f"{name} had {game['yards']:,} {stat} {game_at(game)} in his only listed game of 2025."
    if last is None:
        return f"{name} had {r['total']:,} {stat} across {len(games)} recorded games in 2025."
    if len(games) <= 10:
        return (f"{name} opened his 2025 log with {games[0]['yards']:,} {stat} {game_at(games[0])}. "
                f"He finished with {games[-1]['yards']:,} {game_at(games[-1])} and {r['total']:,} across the season. "
                f"He reached {t} yards in {count_text(last)} games, with a Wilson 95% range of {interval(last)}.")
    recent = sum(r['scores'][-10:])
    earlier = len(games) - 10
    start = (r['total'] - recent) / earlier
    finish = recent / 10
    if finish >= start:
        opening = (f"{name} closed 2025 with {recent:,} {stat} in 10 games, averaging {finish:.1f}. "
                   f"His first {earlier} averaged {start:.1f}, and he finished with {r['total']:,} yards.")
        comparison = f"He hit {t} yards in {count_text(last)} down the stretch and {count_text(r['season'])} overall."
    else:
        opening = (f"Of the {r['total']:,} {stat} {name} had in 2025, {recent:,} came in his final 10 games. "
                   f"That was {finish:.1f} per game, down from {start:.1f} in the first {earlier}.")
        comparison = f"At {t} yards, the season count was {count_text(r['season'])} and the last 10 gave {last['k']}."
    return f"{opening} {comparison} The last 10 Wilson 95% range was {interval(last)}."


def game_at(g: dict) -> str:
    return f"against the {TEAM_BY_CODE[g['opponent']]['name']} in Week {g['week']}"


def peak_note(games: list[dict], stat: str, total: int) -> tuple[float, str, str]:
    high = max(g['yards'] for g in games)
    peaks = [g for g in games if g['yards'] == high]
    share = high / total if total > 0 else 0
    if total <= 0:
        where = (game_at(peaks[0]) if len(peaks) == 1
                 else 'in Weeks ' + english_list(str(g['week']) for g in peaks))
        return (0, 'Where did he set his season high?',
                f'His season high was {high:,} {stat} {where}. '
                f'His total across {len(games)} games was {total:,} yards.')
    if len(peaks) == 1:
        best = peaks[0]
        other = max((g for g in games if g is not best), key=lambda g: g['yards'])
        if share >= .25:
            text = (f"One game accounted for {share:.1%} of his {total:,} yards in 2025. "
                    f"He had {high:,} {stat} {game_at(best)}, {high - other['yards']:,} more than "
                    f"his next best game {game_at(other)}.")
        else:
            text = (f"He set his 2025 high of {high:,} {stat} {game_at(best)}, good for {share:.1%} of his "
                    f"{total:,} yards. His next best was {other['yards']:,} {game_at(other)}.")
    else:
        weeks = english_list(str(g['week']) for g in peaks)
        text = (f"Weeks {weeks} each gave him {high:,} {stat}, tied for his 2025 high. "
                f"Together they supplied {len(peaks) * high:,} of his {total:,} yards, "
                f"or {len(peaks) * share:.1%}.")
    question = (f'How much of his season came in Week {peaks[0]["week"]}?' if len(peaks) == 1 else
                f'How often did he reach his {high:,}-yard high?')
    return 3 * share, question, text


def run_note(games: list[dict], mid: float, stat: str) -> tuple[float, str, str]:
    runs = [list(group) for reached, group in groupby(games, key=lambda g: g['yards'] >= mid) if reached]
    best = max(runs, key=len)
    first, last = best[0], best[-1]
    tied = sum(len(run) == len(best) for run in runs)
    if len(best) == 1:
        text = (f"He never reached his {mid:g}-yard median in two straight played games. "
                f"The first of his {tied} games at that mark or higher was {game_at(first)}, "
                f"when he had {first['yards']:,} {stat}.")
    else:
        lead = 'His longest run' if tied == 1 else f'The first of {tied} runs this long'
        text = (f"{lead} at or above his {mid:g}-yard median began with {first['yards']:,} {stat} {game_at(first)}. "
                f"He finished the {len(best)}-game run with {last['yards']:,} {game_at(last)} and "
                f"{sum(g['yards'] for g in best):,} yards across it.")
    question = (f'Where did his {len(best)}-game run begin?' if len(best) > 1 else
                f'Did he reach {mid:g} yards in back-to-back games?')
    return 2 * len(best) / len(games), question, text


def role_note(games: list[dict], position: str, stat: str) -> tuple[float, str, str]:
    field, label = ROLE_FIELD[position], ROLE_LABEL[position]
    cut = len(games) // 2
    first, last = games[:cut], games[cut:]
    opening, closing = (mean(g[field] for g in half) for half in (first, last))
    if f'{opening:.1f}' == f'{closing:.1f}':
        text = (f"He averaged {opening:.1f} {label} per game both in his first {len(first)} games "
                f"through Week {first[-1]['week']} and in his last {len(last)} games.")
    elif closing > opening:
        text = (f"From Week {last[0]['week']} on he averaged {closing:.1f} {label} per game, up from "
                f"{opening:.1f} across his first {len(first)} games.")
    else:
        text = (f"His first {len(first)} games through Week {first[-1]['week']} averaged {opening:.1f} {label}. "
                f"That fell to {closing:.1f} per game across his last {len(last)}.")
    most = max(games, key=lambda g: g[field])
    text += f" He had {most['yards']:,} {stat} on a season high of {most[field]} {label} {game_at(most)}."
    change = abs(opening - closing) / max(opening, closing, 1)
    return change, f'How did his {label} change after Week {first[-1]["week"]}?', text


def change_note(games: list[dict], mid: float, stat: str) -> tuple[float, str, str]:
    pairs = list(zip(games, games[1:]))
    shifts = [b['yards'] - a['yards'] for a, b in pairs]
    typical = median(abs(shift) for shift in shifts)
    index = max(range(len(shifts)), key=lambda i: abs(shifts[i]))
    before, after = pairs[index]
    direction = 'jump' if shifts[index] > 0 else 'drop'
    if not any(shifts):
        text = (f"Every game in his log had {before['yards']:,} {stat}. "
                f"That held from {game_at(games[0])} to Week {games[-1]['week']} "
                f"against the {TEAM_BY_CODE[games[-1]['opponent']]['name']}.")
    else:
        jump = (f"His largest change was a {abs(shifts[index]):,}-yard {direction}, "
                f"from {before['yards']:,} {game_at(before)} to {after['yards']:,} {game_at(after)}.")
        count = sum(abs(shift) > mid for shift in shifts)
        if count:
            text = (f"His yardage changed by more than {mid:g} yards between games {count} times out of "
                    f"{len(shifts)}. {jump}")
        else:
            text = f"{jump} Half of his {len(shifts)} changes were {typical:g} yards or less."
    return abs(typical / mid - .5), 'How much did his yardage change from game to game?', text


def log_notes(p: dict, r: dict) -> list[tuple[str, str]]:
    """Lead with a team change or the strongest contrast relative to this log."""
    games, mid = r['games'], p['median']
    stat = p['stat'].replace('_', ' ')
    if len(games) < 2:
        return []
    notes = [peak_note(games, stat, r['total'])]
    if any(g['yards'] >= mid for g in games):
        notes.append(run_note(games, mid, stat))
    notes.append(role_note(games, p['position'], stat))
    if mid > 0:
        notes.append(change_note(games, mid, stat))
    stints = [list(group) for team, group in groupby(games, key=lambda g: g['team'])]
    if len(stints) > 1:
        earlier, later = stints[-2:]
        old = TEAM_BY_CODE[earlier[0]['team']]['name']
        new = TEAM_BY_CODE[later[0]['team']]['name']
        notes.append((2, 'What changed when he played for a different team?',
                      f"His games with the {old} ended in Week {earlier[-1]['week']}, "
                      f"and his first with the {new} came in Week {later[0]['week']}. "
                      f"He had {sum(g['yards'] for g in earlier):,} {stat} in {len(earlier)} games with the {old} "
                      f"and {sum(g['yards'] for g in later):,} in {len(later)} with the {new}."))
    else:
        cut = max(range(1, len(games)), key=lambda i: games[i]['week'] - games[i - 1]['week'])
        before, after = games[cut - 1], games[cut]
        gap = after['week'] - before['week'] - 1
        if gap >= 2:
            notes.append((gap / 4, 'Where was the longest gap in his log?',
                          f"There are {gap} weeks with no entry between {before['yards']:,} {stat} {game_at(before)} "
                          f"and his return {game_at(after)}, when he had {after['yards']:,}. "
                          f"He logged {sum(r['scores'][:cut]):,} yards in {cut} games before that gap "
                          f"and {sum(r['scores'][cut:]):,} in {len(games) - cut} after it."))
    # Team changes and long gaps rank first. Yardage and usage contrasts
    # use shares of that player's season so different positions can lead.
    return [(question, text) for _, question, text in sorted(notes, key=lambda note: -note[0])[:4]]


def opponent_note(games: list[dict], stat: str, position: str) -> str:
    opponents = defaultdict(list)
    for g in games:
        opponents[g['opponent']].append(g)
    rematches = [(rows[0], rows[-1]) for rows in opponents.values() if len(rows) > 1]
    field, label = ROLE_FIELD[position], ROLE_LABEL[position]
    if not rematches:
        most = max(games, key=lambda g: g[field])
        few = [g for g in games if g[field] < most[field]]
        many = [g for g in games if g[field] == most[field]]
        if not few:
            return ''
        yards = sum(g['yards'] for g in many)
        if len(many) == 1:
            text = (f"He had {most[field]} {label} {game_at(most)}, his most in a single game, and gained "
                    f"{most['yards']:,} {stat}. With fewer than {most[field]}, his other {len(few)} games "
                    f"produced {sum(g['yards'] for g in few):,} yards, or {mean(g['yards'] for g in few):.1f} per game.")
        else:
            weeks = english_list(str(g['week']) for g in many)
            text = (f"Weeks {weeks} each brought {most[field]} {label}, his most in a game. "
                    f"Those {len(many)} games gave him {yards:,} {stat}, and the other {len(few)} games "
                    f"gave him {sum(g['yards'] for g in few):,}. The averages were {yards / len(many):.1f} "
                    f"and {mean(g['yards'] for g in few):.1f} yards per game.")
        return f'<p>{e(text)}</p>'
    first, last = max(rematches, key=lambda pair: abs(pair[1]['yards'] - pair[0]['yards']))
    opponent = TEAM_BY_CODE[first['opponent']]['name']
    if last['yards'] > first['yards']:
        text = (f"He went from {first['yards']:,} {stat} on {first[field]} {label} against the {opponent} in "
                f"Week {first['week']} to {last['yards']:,} on {last[field]} in their Week {last['week']} game.")
    else:
        text = (f"The {opponent} games accounted for {first['yards'] + last['yards']:,} {stat}. He had "
                f"{first['yards']:,} on {first[field]} {label} in Week {first['week']} and {last['yards']:,} "
                f"on {last[field]} in Week {last['week']}.")
    return f'<p>{e(text)}</p>'


def marks_note(p: dict, r: dict) -> str:
    lower, middle, upper = r['thresholds']
    below = [g for g in r['games'] if lower <= g['yards'] < middle]
    above = [g for g in r['games'] if middle <= g['yards'] < upper]
    if not (below or above):
        text = f"All three marks from {lower} to {upper} yards counted the same {r['season']['k']} games."
    elif len(above) >= len(below):
        sample = above[-1]
        text = note_variant(p['slug'], 'higher mark', (
            f"Moving from {middle} to {upper} yards drops {len(above)} of {r['season']['k']} games. "
            f"The latest to drop was his {sample['yards']:,} yards {game_at(sample)}.",
            f"Of the {r['season']['k']} games that reached {middle} yards, {len(above)} fell short of {upper}. "
            f"The latest was {sample['yards']:,} yards {game_at(sample)}.",
            f"Take his {sample['yards']:,} yards {game_at(sample)}. "
            f"It was the latest of {len(above)} in his count of {r['season']['k']} at {middle} that missed {upper}.",
        ))
    else:
        sample = below[-1]
        text = note_variant(p['slug'], 'lower mark', (
            f"At {lower} yards he adds {len(below)} games to his {r['season']['k']} at {middle}. "
            f"That includes his {sample['yards']:,} yards {game_at(sample)}.",
            f"His {sample['yards']:,} yards {game_at(sample)} cleared {lower} but fell short of {middle}. "
            f"The lower mark adds {len(below)} to his count of {r['season']['k']}.",
            f"His count of {r['season']['k']} at {middle} yards grows by {len(below)} if the mark is {lower}. "
            f"Among the added games is {sample['yards']:,} yards {game_at(sample)}.",
        ))
    return f'<p>{e(text)}</p>'


def player_chart(p: dict, r: dict) -> str:
    top = max(10, math.ceil(max(r['scores'] + [p['median']]) / 50) * 50)
    x = lambda week: 40 + (week - 1) * 30
    y = lambda value: 178 - value / top * 140
    grid = ''.join(f'<line x1="40" x2="550" y1="{y(v):.1f}" y2="{y(v):.1f}"/>'
                   f'<text x="30" y="{y(v) + 4:.1f}" text-anchor="end">{v:g}</text>' for v in (0, top / 2, top))
    ticks = ''.join(f'<text x="{x(w)}" y="200" text-anchor="middle">{w}</text>' for w in (1, 5, 10, 15, 18))
    points = ' '.join(f"{x(g['week'])},{y(g['yards']):.1f}" for g in r['games'])
    field, label = ROLE_FIELD[p['position']], ROLE_LABEL[p['position']]
    singular = ROLE_SINGULAR[p['position']]
    # Compact chart labels leave room for the worked count without dropping workload data.
    separator = ', ' if p.get('short_slug') in EXAMPLE_PLAYERS else ' on '
    dots = ''.join(f'<circle cx="{x(g["week"])}" cy="{y(g["yards"]):.1f}" r="3">'
                   f'<title>Week {g["week"]}: {g["yards"]} yards{separator}{g[field]} '
                   f'{singular if g[field] == 1 else label}</title>'
                   '</circle>' for g in r['games'])
    return (f'<figure class="score-chart player-chart"><svg viewBox="0 0 580 224" role="img" '
            'aria-labelledby="player-title player-desc">'
            f'<title id="player-title">{e(p["name"])} {p["stat"].replace("_", " ")} by week</title>'
            f'<desc id="player-desc">{p["median"]:g}-yard median across {len(r["games"])} games.</desc>'
            '<g class="chart-grid">' + grid + ticks +
            '<text x="295" y="220" text-anchor="middle">Week</text></g>'
            f'<line class="median-line" x1="40" x2="550" y1="{y(p["median"]):.1f}" y2="{y(p["median"]):.1f}"/>'
            f'<polyline points="{points}"/>{dots}</svg><figcaption>{e(p["name"])} · '
            f'{p["stat"].replace("_", " ").capitalize()} · Dashed median: {p["median"]:g} yards</figcaption></figure>')


def now_section(p: dict, r: dict) -> str:
    """The 2026 games so far, measured against the mark and band fixed at the end of 2025."""
    name, stat, t, now = p['name'], p['stat'].replace('_', ' '), r['threshold'], r['now']
    through = long_date(r['through'])
    head = f'<section class="now-card"><h2>{e(name)} in 2026 so far</h2>'
    if not now:
        return (head + f'<p>No 2026 regular-season game appears for {e(name)} in the logs for games completed '
                f'by {through}.</p></section>')
    last, now_rate = r['last'], r['now_rate']
    latest = now[-1]
    total = sum(g['yards'] for g in now)
    high = max(now, key=lambda g: g['yards'])
    context = (f'{e(name)} logged {total:,} {stat}, with up to {high["yards"]:,} {e(game_at(high))}.' if len(now) > 1
               else f'{e(name)} had {total:,} {stat} {e(game_at(latest))} in his only listed game.')
    if latest != high:
        context += f' His latest brought {latest["yards"]:,} {e(game_at(latest))}.'
    headers = ['Week', 'Date', 'Opponent', 'Home or away', stat.capitalize()]
    rows = [[cell(g['week'], True), cell(g['date']), cell(TEAM_BY_CODE[g['opponent']]['name']),
             cell(g['site'].capitalize()), cell(g['yards'])] for g in now]
    caption = f'{name}: 2026 log through Week {latest["week"]}'
    if now_rate is None:
        return head + f'<p>For games completed by {through}, {context}</p>' + table(headers, rows, caption) + '</section>'
    if len(now) > 1 and not now_rate['k']:
        context += f' His high was {t - high["yards"]:,} yards short of {t}.'
    elif now_rate['k'] > 1 and p['position'] != 'QB':
        reaches = [g for g in now if g['yards'] >= t]
        if high == reaches[0]:
            recent = reaches[-1]
            context += (f' After that high he got back to {t} yards {len(reaches) - 1} more times, '
                        f'last doing so with {recent["yards"]:,} {e(game_at(recent))}.')
        else:
            first = reaches[0]
            context += (f' His first reach was {first["yards"]:,} {e(game_at(first))}, '
                        f'{high["yards"] - first["yards"]:,} yards below his high.')
    band_label = BANDS[band(last['k'], last['n'])].lower()
    change = now_rate['k'] * last['n'] - last['k'] * now_rate['n']
    prior = f'{count_text(last)} in his final {last["n"]} of 2025, the {band_label} band.'
    if change > 0:
        comparison = f'That share rose from {prior}'
    elif change < 0:
        comparison = f'That share fell from {prior}'
    else:
        comparison = f'That share matches {prior}'
    for row, g in zip(rows, now):
        row.append(cell('Yes' if g['yards'] >= t else 'No'))
    caveat = note_variant(p['slug'], '2026', SEASON_CAVEATS)
    return (head + f'<p>For games completed by {through}, {context} '
            f'He reached {t}+ {stat} in {count_text(now_rate)}. '
            f'Wilson 95% range: {interval(now_rate)}. {comparison} {e(caveat)}</p>' +
            table([*headers, f'Reached {t}+'], rows, caption) + '</section>')


def player_sources() -> str:
    weekly = english_list(f'<a href="{e(url)}">{year}</a>' for year, url in zip((2024, 2025), PLAYER_SOURCES))
    return ('<section class="sources"><h2>Sources</h2><ul>'
        f'<li>nflverse player logs: {weekly} read {PLAYER_READ}. '
        f'<a href="{e(PLAYER_2026_SOURCE)}">2026</a> read {PLAYER_2026_READ}.</li>'
        f'<li><a href="{e(NFL_SOURCE)}">Schedule CSV</a>: {NFL_READ} and {NFL_READ_2026} reads.</li>'
        '<li><a href="/nfl-player-stats/#method">Player page method</a>.</li>' + nfl_credit() + '</ul></section>')


def marks_section(p: dict, r: dict) -> str:
    name, stat, t = p['name'], p['stat'].replace('_', ' '), r['threshold']
    games = r['games']
    home, away = ([g for g in games if g['site'] == site] for site in ('home', 'away'))
    split_note = ''
    if home and away:
        home_avg, away_avg = (mean(g['yards'] for g in group) for group in (home, away))
        if home_avg >= away_avg:
            best = max(away, key=lambda g: g['yards'])
            averages = note_variant(p['slug'], 'home average', (
                f'His home games averaged {home_avg:.1f} {stat}, compared with {away_avg:.1f} away.',
                f'On the road he averaged {away_avg:.1f} {stat} per game. His average at home was {home_avg:.1f}.',
                f'He had {home_avg:.1f} {stat} per home game and {away_avg:.1f} per away game.',
                f'Away from home he averaged {away_avg:.1f} {stat}. In his home games the figure was {home_avg:.1f}.',
            ))
            best_game = note_variant(p['slug'], 'away high', (
                f'His best away game was {best["yards"]:,} {game_at(best)}.',
                f'He topped out at {best["yards"]:,} away from home, {game_at(best)}.',
                f'On the road, his high came {game_at(best)}. He had {best["yards"]:,} yards.',
                f'The most he had in any away game was {best["yards"]:,} yards, {game_at(best)}.',
            ))
        else:
            best = max(home, key=lambda g: g['yards'])
            averages = note_variant(p['slug'], 'away average', (
                f'In {len(away)} away games he averaged {away_avg:.1f} {stat}. He averaged {home_avg:.1f} at home.',
                f'His home average was {home_avg:.1f} {stat}. Across {len(away)} games away he averaged {away_avg:.1f}.',
                f'He averaged {home_avg:.1f} {stat} per home game and {away_avg:.1f} over {len(away)} away games.',
                f'He had {away_avg:.1f} {stat} per game in {len(away)} games away. At home he averaged {home_avg:.1f}.',
            ))
            best_game = note_variant(p['slug'], 'home high', (
                f'At home he had up to {best["yards"]:,} {game_at(best)}.',
                f'His best at home came {game_at(best)}, with {best["yards"]:,} yards.',
                f'He posted his home high of {best["yards"]:,} yards {game_at(best)}.',
                f'He had {best["yards"]:,} yards {game_at(best)}, his most in a home game.',
            ))
        if {g['opponent'] for g in home} != {g['opponent'] for g in away}:
            caveat = note_variant(p['slug'], 'opponents', OPPONENT_CAVEATS)
        else:
            caveat = 'He faced the same teams at home and away.'
        split_note = f'<p class="player-split">{e(averages)} {e(best_game)} {e(caveat)}</p>'
    if t is None:
        return f'<h2>{e(name)} at home and away</h2>{split_note}' if split_note else ''
    cards = []
    for label, line in zip(('Lower', 'Median', 'Upper'), r['thresholds']):
        counts = []
        for window, values in (('Last 5', r['scores'][-5:]), ('Last 10', r['scores'][-10:]), ('Season', r['scores'])):
            result = rate(values, line)
            counts.append([cell(window, True), cell(count_text(result)), cell(result['n']), cell(interval(result))])
        cards.append(f'<section class="ex trend-card" data-threshold="{line}"><h3>{label}: {line}+ yards</h3>' +
                     table(['Window', 'Reached', 'Games', 'Wilson 95% range'], counts,
                           f'{name}: {line}+ {stat}') + '</section>')
    split_rows = [[cell(label, True), cell(count_text(row) if row else 'No played games'),
                   cell(interval(row) if row else 'No range')] for label, row in r['splits'].items()]
    later = r['later']
    held = ('<strong>Too few past spots to tell</strong>. The check needs 15 later games.' if later['too_few'] else
            f'He reached {t}+ yards in <strong>{count_text(later)}</strong> later games. Wilson 95% range: {interval(later)}.')
    n, label = r['last']['n'], later['band'].lower()
    band_text = note_variant(p['slug'], 'band label', (
        f'Band for his last {n} games of 2025: {label}',
        f'Final {n} games of 2025: {label} band',
        f'{label} band from his final {n} games in 2025',
        f'{label} band across his last {n} played games of 2025',
        f'He ended 2025 in the {label} band for his last {n} games',
        f'The {label} band covers his last {n} games from 2025',
        f'His closing {n} games in 2025 fell in the {label} band',
        f'The last {n} games of 2025 put him in the {label} band',
    ))
    wilson = note_variant(p['slug'], 'wilson', WILSON_CAVEATS)
    season = note_variant(p['slug'], 'held', SEASON_CAVEATS)
    return (f'<h2>{e(name)} at three yardage marks</h2>' + marks_note(p, r) +
            f'<p class="player-range-note">{e(wilson)}</p>' +
            '<div class="threshold-grid">' + ''.join(cards) + '</div>' +
            f'<h2>{e(name)} splits at {t}+ yards</h2>' + split_note +
            table(['2025 split', f'Reached {t}+', 'Wilson 95% range'], split_rows,
                  f'{name}: splits across {len(home)} home and {len(away)} away games') +
            f'<section class="held-card"><h2>Held up later for {e(name)}</h2><p>{held}</p>'
            f'<p>{t}+ {stat} · {e(band_text)} · '
            f'Past spots with later games: {later["spots"]} · Later games: {later["n"]}. '
            f'Horizon: 5 played games.</p><p>{e(season)} '
            '<a href="/nfl-player-stats/#later">2024 and 2025 method</a>.</p></section>')


def player_body(p: dict, r: dict) -> str:
    name, stat, games = p['name'], p['stat'].replace('_', ' '), r['games']
    teams = sorted({g['team'] for g in games})
    notes = log_notes(p, r)
    log = ''
    if games:
        fields = POSITION_FIELDS[p['position']]
        rows = [[cell(g['week'], True), cell(g['date']), cell(TEAM_BY_CODE[g['opponent']]['name']),
                 cell(g['site'].capitalize()), *[cell(g[key]) for key, label in fields]] for g in games]
        team_links = english_list(team_link(code) for code in teams)
        log = f'<p class="player-team">{e(name)} · {p["position"]} · 2025 teams: {team_links}.</p>'
        if len(games) == 1:
            caption = f'{name}: 2025 log for Week {games[0]["week"]}'
        else:
            caption = f'{name}: 2025 log from Week {games[0]["week"]} through Week {games[-1]["week"]}'
            log += player_chart(p, r)
        if notes:
            log += f'<p class="player-observation">{e(notes[0][1])}</p>'
        log += (f'<h2>{e(name)} game log</h2>' +
                table(['Week', 'Date', 'Opponent', 'Home or away', *[label for key, label in fields]], rows, caption) +
                opponent_note(games, stat, p['position']))
    peers = [other for other in PLAYER_PAGES if other['player_id'] != p['player_id']
             and other['position'] == p['position'] and set(teams) & set(other['teams'])][:2]
    faqs = [(question, f'<p>{e(text)}</p>') for question, text in notes[1:]]
    return (f'<article><section class="hero search-hero"><h1>{e(p["title"])}</h1>'
            f'<p class="lede">{e(player_answer(p, r))}</p>'
            f'<p class="byline">Checked {p["checked"]} · By Matthew Kerr, who makes BookBreaker</p>' + cta(True) +
            '</section><div class="search-body player-body">' +
            log + marks_section(p, r) + now_section(p, r) +
            (faq(faqs) if faqs else '') + player_sources() +
            '<section class="onward"><h2>More player stats</h2><ul>'
            '<li><a href="/nfl-player-stats/">All eligible NFL player logs</a></li>' +
            ''.join(f'<li>{team_link(code)} scoring</li>' for code in teams) +
            ''.join(f'<li>{player_link(other)} · {other["position"]}</li>' for other in peers) +
            '<li><a href="/does-a-player-streak-hold-up/">Player yards shown versus later</a></li>'
            '<li><a href="/is-a-10-game-trend-reliable/">Reading a short-window range</a></li>'
            '</ul></section></div></article>')


def carry_rows(reports: dict) -> list[dict]:
    """Pool 2026 games by each player's final 2025 last-10 band at his own 2025 mark."""
    pooled = [dict(band=label, players=0, shown_k=0, shown_n=0, k=0, n=0) for label in BANDS]
    for p in PLAYER_PAGES:
        r = reports[p['player_id']]
        if r['now_rate'] is None:
            continue
        row = pooled[band(r['last']['k'], r['last']['n'])]
        row['players'] += 1
        row['shown_k'] += r['last']['k']
        row['shown_n'] += r['last']['n']
        row['k'] += r['now_rate']['k']
        row['n'] += r['now_rate']['n']
    return [row for row in pooled if row['n']]


def carry_section(reports: dict) -> str:
    rows = [[cell(row['band'], True), cell(row['players']), cell(f"{round(100 * row['shown_k'] / row['shown_n'])}%"),
             cell(f"{row['k']} of {row['n']}"), cell(interval(rate([1] * row['k'] + [0] * (row['n'] - row['k']), 1)))]
            for row in carry_rows(reports)]
    through = long_date(next(iter(reports.values()))['through'])
    return ('<h2 id="carry">Did the 2025 rate carry into 2026?</h2>'
            '<p>Each player keeps his own 2025 mark and the band of his last 10 games of 2025. The 2026 columns count '
            f'his regular-season games completed by {through} at that same mark. Players with no 2026 game are left out. '
            'Nothing from 2026 chose a mark or a band.</p>' +
            table(['Last 10 of 2025', 'Players', 'Average 2025 last-10 rate', 'Reached in 2026', 'Wilson 95% range'], rows,
                  '2025 last-10 bands and the same marks in 2026'))


def player_index_body(reports: dict) -> str:
    sections = []
    for position, label in (('QB', 'Quarterbacks'), ('RB', 'Running backs'), ('WR', 'Wide receivers'), ('TE', 'Tight ends')):
        players = [p for p in PLAYER_PAGES if p['position'] == position]
        rows = []
        for p in players:
            r = reports[p['player_id']]
            last = r['last']
            summary = ([f'{p["median"]:g}', r['threshold'], count_text(last), interval(last)]
                       if last is not None else ['No median shown', 'No mark', 'No count', 'No range'])
            rows.append([f'<th scope="row">{player_link(p)}</th>', cell(english_list(p['teams'])), cell(len(r['games'])),
                         *[cell(value) for value in summary]])
        sections.append(f'<h2 id="{position.lower()}">{label}: {len(players)} players</h2>' +
                        table(['Player', '2025 team', 'Games', 'Median yards', 'Rounded mark', 'Last 10 at mark',
                               'Wilson 95% range'], rows, f'2025 {label.lower()}: main yards stat'))
    return (f'<article><section class="hero search-hero"><h1>{PLAYER_INDEX["title"]}</h1>'
            f'<p class="lede">These {len(PLAYER_PAGES)} NFL player logs show passing, rushing or receiving yards from the '
            '2025 regular season. Read each played game, the last 10 count and its Wilson range. Each player page adds '
            'three yardage marks, home and away splits, a count of later games after similar past rates, and his 2026 '
            'games so far at the same mark.</p>'
            f'<p>Compare games in a row at each yardage mark in <a href="/{PLAYER_RUNS["slug"]}/">NFL player runs</a>.</p>'
            f'<p class="byline">Checked {PLAYER_INDEX["checked"]} · By Matthew Kerr, who makes BookBreaker</p>' + cta(True) +
            '</section><div class="search-body player-body"><nav class="position-nav" aria-label="Player positions">'
            '<a href="#qb">QB</a><a href="#rb">RB</a><a href="#wr">WR</a><a href="#te">TE</a></nav>' + ''.join(sections) + carry_section(reports) +
            '<h2 id="method">Which players and games are here?</h2>'
            '<p>I kept quarterbacks, running backs, wide receivers and tight ends with at least 8 recorded games '
            'in the 2025 regular season and an exact median of at least 10 yards in their main stat. '
            'That stat is passing yards for QB, rushing yards for RB, and receiving yards for WR and TE. '
            'The median averages the two middle values when the game count is even.</p>'
            '<p>A CSV row means a game played. Missing weeks add no game and no zero. A blank stat within a recorded '
            'row counts as zero. Only regular-season rows enter the calculations. January 2026 dates in these tables '
            'belong to the 2025 season. 2026 rows appear only in the 2026 sections and the carry table, and never '
            'change a 2025 mark, count or later check.</p>'
            '<p>The last 5 and last 10 mean the final played games, with fewer than 10 when the log is shorter. '
            'Each count includes a value equal to the mark. Games column n and reaches k appear together. '
            'For the three card thresholds, take the exact 2025 median, round upward to a whole yard, then multiply '
            'by 0.75, 1 and 1.25. Round each result to the nearest 5 yards, with halfway values rounded upward. '
            'Small medians can give two cards the same threshold. The middle card is the rounded median mark used '
            'by splits and the later check. The chart line marks the exact median.</p>'
            '<p>The longest runs in the game log notes use the exact median and count consecutive played games. '
            'Notes on carries, pass attempts and targets split the recorded games in half. The second half gets '
            'the extra game when the count is odd. A gap counts weeks with no row and can include a bye.</p>'
            '<p>Home and away mean designated sides from games.csv, including neutral venues. Division means the '
            'opponents were division rivals in that recorded game. A player with more than one team keeps all his '
            'recorded games. Team lists name every team in his 2025 log. Empty split groups have no rate or range.</p>'
            '<p>Wilson 95% ranges use z = 1.96 and endpoints rounded to whole percentages. They describe sampling '
            'doubt under a model of separate trials with a common rate. Shared opponents and changing conditions '
            'limit that model. <a href="/is-a-10-game-trend-reliable/">Read the range calculation</a>.</p>'
            '<h2 id="later">What held up later counts</h2>'
            '<p>The rounded 2025 median mark and the final last-10 rate band set each player’s question. '
            'Across his 2024 and 2025 regular-season games in date order, each past spot uses only the 10 played '
            'games ending there. The bands are under 40%, 40 to 59%, 60 to 69%, 70 to 79%, and 80% and over. '
            'A spot in the same band contributes up to 5 games played after it. The next spot is at least '
            '5 played games later. Those later groups never overlap within a player’s check. Partial groups '
            'at the end stay in the count.</p>'
            '<p>With fewer than 15 later games, the page says “too few past spots to tell” and hides the score '
            'and range. Otherwise it gives x of y and the Wilson range. The mark comes from the full 2025 season. '
            'This describes stored results; it is not a test of a number fixed before 2025.</p>'
            '<p><a href="/does-a-player-streak-hold-up/">The pooled player study</a> uses a different question: '
            'a 2024 mark, 2025 spots and outcomes, and a six-game step between spots in the same band. '
            'Its group results are separate from these individual checks.</p>' + faq([
                ('Why are some players absent?', '<p>They had fewer than 8 recorded 2025 games, a main-stat median below 10 yards, or a position outside QB, RB, WR and TE.</p>'),
                ('Do missed games count as zero?', '<p>No. Only recorded played games count. A player with 8 games has a last-10 count out of 8.</p>'),
                ('What does each index row compare?', '<p>Each row uses that player’s own rounded median mark. Players have different marks, listed beside the counts.</p>'),
            ]) + player_sources() + '</div></article>')
