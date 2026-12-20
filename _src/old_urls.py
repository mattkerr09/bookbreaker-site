"""The old domain's static redirects are separate from indexable articles."""
from __future__ import annotations

import csv
from html import escape
from pathlib import Path
import re

RECORDS = Path(__file__).resolve().parents[1] / '_build'
HOST = 'bookbreaker.bet'
ORIGIN = 'https://' + HOST
MOVED_TEXT = 'This page moved: BookBreaker is now a player-stats checker'
LABELS = {
    '/': 'BookBreaker sports stats',
    '/nfl-player-stats/': 'NFL player stats',
    '/streak-checker/': 'NFL player streak checker',
    '/nfl-team-points-checker/': 'NFL team points checker',
    '/how-often-did-a-player-clear-a-number/': 'Counting games at a chosen number',
    '/is-a-10-game-trend-reliable/': 'How reliable is a 10-game trend?',
    '/did-the-trend-hold-up/': 'Checking a trend in later games',
    '/does-a-player-streak-hold-up/': 'Checking a player streak in later games',
    '/nba-player-stats-app/': 'Comparing player stats apps',
    '/nfl-nba-player-stats-on-windows/': 'Working with player game logs',
    '/sports-stats-app-no-account/': 'Sports stats without an account',
    '/pay-once-sports-stats-app/': 'Comparing stats app costs',
    '/pricing/': 'BookBreaker pricing and availability',
    '/support/': 'BookBreaker support',
}


def inventory():
    old = (RECORDS / 'old_urls_1220.txt').read_text().splitlines()
    with (RECORDS / 'old_url_destinations.tsv').open() as stream:
        rows = list(csv.DictReader(stream, delimiter='\t'))
    if len(set(old)) != 174 or len(old) != 174 or [row['old_url'] for row in rows] != old:
        raise ValueError('Expected one destination for each of the 174 deleted pages')
    moves = {}
    for row in rows:
        path = row['old_url'].removeprefix(ORIGIN)
        target = row['destination'].removeprefix(ORIGIN)
        if (not re.fullmatch(r'/([a-z0-9_-]+/)+', path) or target not in LABELS
                or row['destination'] != ORIGIN + target or row['destination'] in old or not row['why'].strip()):
            raise ValueError(f'Invalid move: {row}')
        moves[path[1:] + 'index.html'] = target
    return moves


REDIRECTS = inventory()


def moved_page(target):
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Page moved | BookBreaker</title>
  <link rel="canonical" href="{ORIGIN}{target}">
  <meta http-equiv="refresh" content="0; url={target}">
</head>
<body>
  <main>
    <h1>Page moved</h1>
    <p>{MOVED_TEXT}.</p>
    <p><a href="{target}">{escape(LABELS[target])}</a></p>
  </main>
</body>
</html>
"""


def redirect_pages():
    return {rel: moved_page(target) for rel, target in REDIRECTS.items()}


def tree_issues(site, pages):
    """Only exact stubs and their parent directories may occupy the retired roots."""
    issues = []
    allowed = {site / rel for rel in pages}
    for rel, source in pages.items():
        page = site / rel
        if not page.is_file() or page.is_symlink() or page.read_text() != source:
            issues.append(f'{rel}: missing or invalid redirect')
        allowed.update(site / parent for parent in Path(rel).parents)
    for root in {site / rel.split('/')[0] for rel in pages}:
        for item in [root, *root.rglob('*')]:
            if item.is_symlink() or item not in allowed:
                issues.append(f'leftover from the old product: {item.relative_to(site)}')
    return issues
