"""Worked counts for the specifically identified player pages."""
from html import escape
from pathlib import Path

RECORD = Path(__file__).resolve().parents[1] / '_build/player_examples_1220.txt'


def read_selection(record=RECORD):
    lines = [line.strip() for line in record.read_text().splitlines()]
    players = tuple(line for line in lines if line and not line.startswith('#'))
    missing = [int(line.split(':')[1]) for line in lines if line.startswith('# Unidentified selections:')]
    unknown = missing[0] if missing else 0
    if (len(missing) > 1 or not 0 <= unknown <= 7 or len(players) + unknown != 10
            or len(set(players)) != len(players)):
        raise ValueError('Expected ten selections with distinct names or a documented shortfall')
    return players, unknown


PLAYERS, UNIDENTIFIED = read_selection()
MODIFIED = '2026-12-20'
BYLINE = 'Added 20 December 2026 by Kerr & Company'
EXAMPLE_ID = 'id="worked-hit-rate-example"'
PLAYER_BODY = '<div class="search-body player-body">'


def worked_example(player, report):
    recent, season = report['last'], report['season']
    stat = player['stat'].replace('_', ' ')
    yards = ', '.join(f'{value:,}' for value in report['scores'][-10:])
    return (
        f'<section {EXAMPLE_ID} aria-labelledby="worked-hit-rate-heading">'
        '<h2 id="worked-hit-rate-heading">Worked hit-rate example</h2>'
        f'<p>2025 regular season, {report["threshold"]:,} {stat} or more. '
        f'Final {recent["n"]} recorded games (oldest first): {yards}. '
        f'That’s {recent["k"]} of {recent["n"]} games ({recent["pct"]}%). '
        f'Full season: {season["k"]} of {season["n"]} games ({season["pct"]}%).</p>'
        f'<p class="byline">{escape(BYLINE)}</p></section>'
    )


def updated_player_page(source, player):
    """Refresh an already rendered example from its local 2025 game log."""
    import re
    from player_data import thresholds
    from stats import rate

    if source.count(PLAYER_BODY) != 1:
        raise ValueError('Missing or repeated player body')
    previous = rf'{re.escape(PLAYER_BODY)}<section {EXAMPLE_ID}[^>]*>.*?</section>'
    source = re.sub(previous, PLAYER_BODY, source, flags=re.S)
    if EXAMPLE_ID in source:
        raise ValueError('Unexpected worked example location')
    source, changed = re.subn(r'"dateModified": "\d{4}-\d{2}-\d{2}"',
                              f'"dateModified": "{MODIFIED}"', source)
    if changed != 1:
        raise ValueError('Missing or repeated article date')
    scores = player['scores']
    mark = thresholds(player['median'])[1]
    report = dict(threshold=mark, scores=scores, last=rate(scores[-10:], mark), season=rate(scores, mark))
    return source.replace(PLAYER_BODY, PLAYER_BODY + worked_example(player, report), 1)
