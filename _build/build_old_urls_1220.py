"""Refresh archived articles, aliases and examples without rebuilding unrelated content."""
import re

from check_old_urls_1220 import SITE, deleted_pages, originals, sitemap_dates
import build
import archive
from worked_examples import MODIFIED, PLAYERS, updated_player_page
from player_data import published_logs
from old_urls import ORIGIN, REDIRECTS, RESTORED


def main():
    pages = build.recovered_files()
    files = deleted_pages()
    if sorted(file for file in pages if file.endswith('.html')) != files:
        raise ValueError('Recovery inventory differs from the deleted files')
    dates = sitemap_dates()
    for file, previous in originals(files, 'f6d06797'):
        path = SITE / file
        if path.exists() and path.read_text() not in (previous, pages[file]):
            raise ValueError(f'{file}: refusing to overwrite a different page')
    for rel, target in REDIRECTS.items():
        if target.partition('#')[0] not in archive.ARTICLES:
            raise ValueError(f'{rel}: missing destination {target}')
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
    entries = []
    for path in RESTORED.values():
        if ORIGIN + path not in dates:
            entries.append(f'<url><loc>{ORIGIN}{path}</loc><lastmod>{archive.MODIFIED}</lastmod></url>\n')
    pages['sitemap.xml'] = sitemap.replace('</urlset>', ''.join(entries) + '</urlset>')
    if pages['sitemap.xml'] != build.sitemap(ORIGIN):
        raise ValueError('Unexpected sitemap change')
    for rel, source in pages.items():
        path = SITE / rel
        if not path.exists() or path.read_text() != source:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source)
    print(f'Prepared {len(RESTORED)} articles, {len(REDIRECTS)} moved pages and {len(PLAYERS)} worked examples')


if __name__ == '__main__':
    main()
