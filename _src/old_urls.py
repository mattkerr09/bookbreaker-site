"""Reconcile historical articles and one-step aliases on the old host."""
from __future__ import annotations

import csv
from html import escape
from pathlib import Path
import re

import archive

RECORDS = Path(__file__).resolve().parents[1] / '_build'
HOST = 'bookbreaker.bet'
ORIGIN = 'https://' + HOST
MOVED_TEXT = 'This page moved: BookBreaker is now a player-stats checker'
RESTORED = {path[1:] + 'index.html': path for path in archive.ARTICLES}


def label(target):
    path, _, anchor = target.partition('#')
    if anchor.startswith('operator-'):
        return archive.OPERATORS[anchor.removeprefix('operator-')] + ' directory entry'
    if anchor == 'in-person-only':
        return 'States with in-person locations only'
    if anchor:
        return archive.MICHIGAN[anchor][0] + ' in Michigan'
    return archive.ARTICLES[path]['title']


def validate_destinations(rows):
    unexplained = sum(row['destination'] == ORIGIN + '/' and not row['why'].strip() for row in rows)
    if unexplained > 5:
        raise ValueError(f'{unexplained} unexplained homepage moves')
    # 272aa076 has no homepage duplicates. No arbitrary explanation can
    # turn a real article into an alias or change an alias to a homepage.
    moves = {}
    for row in rows:
        path = row['old_url'].removeprefix(ORIGIN)
        target = row['destination'].removeprefix(ORIGIN)
        if (not re.fullmatch(r'/([a-z0-9_-]+/)+', path)
                or not re.fullmatch(r'/([a-z0-9_-]+/)+(#[a-z0-9_-]+)?', target)
                or target.partition('#')[0] not in archive.ARTICLES
                or row['destination'] != ORIGIN + target or not row['why'].strip()):
            raise ValueError(f'Invalid destination: {row}')
        if path in archive.ARTICLES:
            if path != target:
                raise ValueError(f'Article must remain at {path}')
        else:
            moves[path[1:] + 'index.html'] = target
    if len(moves) != 56 or len(RESTORED) != 118:
        raise ValueError('Expected 118 original articles and 56 historical aliases')
    return moves


def inventory():
    old = (RECORDS / 'old_urls_1220.txt').read_text().splitlines()
    with (RECORDS / 'old_url_destinations.tsv').open() as stream:
        rows = list(csv.DictReader(stream, delimiter='\t'))
    if len(set(old)) != 174 or len(old) != 174 or [row['old_url'] for row in rows] != old:
        raise ValueError('Expected one destination for each of the 174 deleted pages')
    return validate_destinations(rows)


REDIRECTS = inventory()


def moved_page(target):
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Page moved | BookBreaker</title>
  <link rel="canonical" href="{ORIGIN}{target.partition('#')[0]}">
  <meta http-equiv="refresh" content="0; url={target}">
</head>
<body>
  <main>
    <h1>Page moved</h1>
    <p>{MOVED_TEXT}.</p>
    <p><a href="{target}">{escape(label(target))}</a></p>
  </main>
</body>
</html>
"""


def redirect_pages():
    return {rel: moved_page(target) for rel, target in REDIRECTS.items()}


def tree_issues(site, pages):
    """Only exact generated files and their parent directories may occupy the retired roots."""
    issues = []
    allowed = {site / rel for rel in pages}
    for rel, source in pages.items():
        page = site / rel
        if not page.is_file() or page.is_symlink() or page.read_text() != source:
            kind = 'archive file' if rel in RESTORED or rel == archive.SCRIPT else 'redirect'
            issues.append(f'{rel}: missing or invalid {kind}')
        allowed.update(site / parent for parent in Path(rel).parents)
    for root in {site / rel.split('/')[0] for rel in pages}:
        for item in [root, *root.rglob('*')]:
            if item.is_symlink() or item not in allowed:
                issues.append(f'leftover from the old product: {item.relative_to(site)}')
    return issues
