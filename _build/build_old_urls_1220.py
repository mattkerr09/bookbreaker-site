"""Refresh redirect pages and examples without rebuilding unrelated content."""
import re

from check_old_urls_1220 import SITE, deleted_pages, sitemap_dates
from worked_examples import MODIFIED, PLAYERS, updated_player_page
from player_data import published_logs
from old_urls import ORIGIN, REDIRECTS, redirect_pages


def main():
    pages = redirect_pages()
    if list(pages) != deleted_pages():
        raise ValueError('Redirect inventory differs from the deleted files')
    dates = sitemap_dates()
    for rel, target in REDIRECTS.items():
        if ORIGIN + target not in dates or not (SITE / target[1:] / 'index.html').is_file():
            raise ValueError(f'{rel}: missing destination {target}')
    for rel, source in pages.items():
        path = SITE / rel
        if path.exists() and path.read_text() != source:
            raise ValueError(f'{rel}: refusing to overwrite a different page')
    players = {p['short_slug']: p for p in published_logs()}
    sitemap = (SITE / 'sitemap.xml').read_text()
    for slug in PLAYERS:
        player = players[slug]
        rel = player['slug'] + '/index.html'
        pages[rel] = updated_player_page((SITE / rel).read_text(), player)
        loc = f"<loc>{ORIGIN}/{player['slug']}/</loc><lastmod>"
        sitemap, changed = re.subn(re.escape(loc) + r"\d{4}-\d{2}-\d{2}", loc + MODIFIED, sitemap)
        if changed != 1:
            raise ValueError(f'{slug}: missing or repeated sitemap entry')
    pages['sitemap.xml'] = sitemap
    for rel, source in pages.items():
        path = SITE / rel
        if not path.exists() or path.read_text() != source:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source)
    print(f'Prepared {len(REDIRECTS)} moved pages and {len(PLAYERS)} worked examples')


if __name__ == '__main__':
    main()
