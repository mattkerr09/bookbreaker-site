"""Offline checks for the December recovery, including the staged tree boundaries."""
import csv
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

SITE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(SITE / '_build'), str(SITE / '_src')]
import check_old_urls_1220 as recovery


class RecoveryTests(unittest.TestCase):
    def test_all_deleted_urls_have_one_final_destination(self):
        files = recovery.deleted_pages()
        self.assertEqual(len(files), 174)
        dates = recovery.sitemap_dates()
        # 272aa076: 118 of the 174 had their own content. See also
        # 224761e5:CHECK-VERDICT.md for the 331 pre-existing entries.
        self.assertEqual(len(dates), 331 + 118)
        self.assertEqual(len(ET.parse(SITE / 'sitemap.xml').getroot()), 331 + 118)
        self.assertEqual([rel for rel in files if not recovery.public_file(recovery.url_path(rel))], [])
        self.assertEqual(recovery.check_moves(files, dates), [])

    def test_redirect_canonical_is_destination_even_for_first_batch(self):
        # 272aa076:calculators/index.html was a real index. Its Kelly guide was an alias.
        source = (SITE / 'guides/how-to-use-the-kelly-criterion/index.html').read_text()
        head = recovery.PageHead(source)
        self.assertEqual(head.canonicals, [recovery.ORIGIN + head.links[0]])
        self.assertEqual(head.links, ['/calculators/kelly/'])

    def test_audit_table_matches_history_and_each_link(self):
        with (SITE / '_build/old_url_destinations.tsv').open() as stream:
            rows = list(csv.DictReader(stream, delimiter='\t'))
        self.assertEqual([row['old_url'] for row in rows],
                         [recovery.ORIGIN + recovery.url_path(rel) for rel in recovery.deleted_pages()])
        for row in rows:
            old = urlsplit(row['old_url']).path
            head = recovery.PageHead(recovery.public_file(old).read_text())
            if row['destination'] == row['old_url']:
                self.assertEqual(head.canonicals, [row['old_url']])
                self.assertEqual(head.refresh, [])
            else:
                self.assertEqual([recovery.ORIGIN + link for link in head.links], [row['destination']])
            self.assertTrue(row['why'].strip())
        targets = {urlsplit(row['old_url']).path: urlsplit(row['destination']).path for row in rows}
        # At 272aa076 these three were articles and the fourth was an alias.
        self.assertEqual(targets['/guides/nfl-key-numbers/'], '/guides/nfl-key-numbers/')
        self.assertEqual(targets['/guides/why-your-best-sport-is-probably-noise/'], '/guides/why-your-best-sport-is-probably-noise/')
        self.assertEqual(targets['/terms/'], '/terms/')
        self.assertEqual(targets['/account-longevity/'], '/guides/how-to-avoid-getting-limited/')

    def test_bad_or_extra_legacy_files_are_rejected(self):
        import old_urls
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            rel = 'calculators/index.html'
            page = root / rel
            page.parent.mkdir()
            source = (SITE / rel).read_text()
            pages = {rel: source}
            page.write_text(source)
            self.assertEqual(old_urls.tree_issues(root, pages), [])
            for bad in ('noindex', '<script>', '<a href="//elsewhere.example/">link</a>', 'odds'):
                page.write_text(source.replace('</main>', bad + '</main>'))
                self.assertTrue(old_urls.tree_issues(root, pages))
            page.write_text(source)
            for name in ('other.html', 'old.js', 'extra.json'):
                extra = page.with_name(name)
                extra.write_text('old')
                self.assertTrue(old_urls.tree_issues(root, pages))
                extra.unlink()
            page.unlink()
            self.assertTrue(old_urls.tree_issues(root, pages))

    def test_examples_fit_and_match_both_recorded_windows(self):
        from page_rules import Document, words
        for slug in recovery.selected_players():
            source = (SITE / 'nfl-player-stats' / slug / 'index.html').read_text()
            main, = Document(source).root.all('main')
            self.assertLessEqual(len(words(main.text())), 1500, slug)
            body, = main.classes('player-body')
            self.assertLessEqual(len(words(body.text())) - len(words(body.all('svg')[0].text())), 1200, slug)
        self.assertEqual(recovery.check_examples(recovery.sitemap_dates()), [])

    def test_no_cross_site_footer(self):
        for path in SITE.rglob('*.html'):
            if path.relative_to(SITE).parts[0].startswith(('_', '.')):
                continue
            self.assertNotRegex(path.read_text(), r'href="https?://(?:[^/"]+\.)?kerrandcompanyholdings\.com/',
                                str(path))

    def test_site_checker_runs_with_only_the_published_logs(self):
        import os
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([sys.executable, '-B', '_src/check.py'], cwd=SITE, text=True,
                                    capture_output=True, env=dict(os.environ, HOME=directory,
                                                                  BOOKBREAKER_NFL_DATA_DIR=directory))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), 'SITE GREEN')

    def test_offline_inventory_agrees_with_scoring_pages(self):
        from player_data import published_logs
        players = published_logs()
        self.assertEqual(len(players), 273)
        self.assertEqual({p['slug'] for p in players},
                         {str(path.parent.relative_to(SITE)) for path in (SITE / 'nfl-player-stats').glob('*/index.html')
                          if path.parent.name not in {'qb', 'rb', 'te', 'wr'}})
        gibbs, = [p for p in players if p['name'] == 'Jahmyr Gibbs']
        self.assertEqual(gibbs['scores'][-10:], [25, 142, 39, 219, 68, 43, 38, 2, 41, 80])

    @patch.dict(sys.modules, {'PIL': None})
    def test_png_verification_rejects_corruption_without_pillow(self):
        import check
        for name, size in [('og.png', (1200, 630)), ('icon-192.png', (192, 192))]:
            png = (SITE / name).read_bytes()
            self.assertEqual(check.image_issues(name, png, size), [])
            self.assertTrue(check.image_issues(name, png, (100, 100)))
            self.assertTrue(check.image_issues(name, png, size, len(png)))
            for bad in [png[:-1], png[1:], png[:120] + bytes([png[120] ^ 1]) + png[121:]]:
                self.assertTrue(check.image_issues(name, bad, size))

    def test_old_guide_aliases_use_the_same_final_calculator(self):
        # These guides were already zero-delay moves in the parent of 5342e721.
        from old_urls import REDIRECTS, RESTORED
        for guide, calculator in [
            ('how-to-convert-a-bonus-bet', 'bonus-bet-conversion'),
            ('how-to-hedge-a-bet', 'hedge'),
            ('how-to-use-the-kelly-criterion', 'kelly'),
            ('what-is-a-deposit-match-worth', 'deposit-match'),
            ('what-is-a-no-sweat-bet-worth', 'no-sweat-bet'),
            ('what-is-a-parlay-really-worth', 'parlay'),
            ('what-is-a-profit-boost-worth', 'profit-boost'),
        ]:
            self.assertEqual(REDIRECTS[f'guides/{guide}/index.html'],
                             RESTORED[f'calculators/{calculator}/index.html'], guide)

    def test_worked_example_regeneration_is_idempotent(self):
        from worked_examples import updated_player_page
        from player_data import published_logs
        for p in published_logs():
            if p['short_slug'] not in recovery.KNOWN_PLAYERS:
                continue
            source = (SITE / p['slug'] / 'index.html').read_text()
            stripped = re.sub(r'<section id="worked-hit-rate-example".*?</section>', '', source)
            self.assertNotEqual(source, stripped)
            for version in (source, stripped):
                self.assertEqual(updated_player_page(version, p), source)

    def test_changed_game_and_misleading_example_are_rejected(self):
        path = SITE / 'nfl-player-stats/ashton-jeanty/index.html'
        source = path.read_text()
        read = Path.read_text
        for original, replacement in [('2025-09-07</td>', '2025-09-08</td>'),
                                      ('<td>38</td>', '<td>39</td>'), ('42, 60, 7, 50', '42, 60, 7, 51'),
                                      ('5 of 10 games (50%)', '5 of 10 games (51%)')]:
            wrong = source.replace(original, replacement, 1)
            self.assertNotEqual(wrong, source)
            with patch.object(Path, 'read_text', lambda p, *a, **kw: wrong if p == path else read(p, *a, **kw)):
                self.assertTrue(recovery.check_examples(recovery.sitemap_dates()))

    def test_public_logs_match_every_dated_game_in_examples(self):
        from player_data import published_logs
        for p in published_logs():
            if p['short_slug'] in recovery.KNOWN_PLAYERS:
                self.assertEqual(len(p['dates']), len(p['scores']))
                self.assertEqual(sorted(set(p['dates'])), p['dates'])
                self.assertTrue(all('2025-09' <= day < '2026-02' for day in p['dates']))

    def test_static_directory_requests_return_200_without_network(self):
        from http.server import SimpleHTTPRequestHandler
        import io

        class LocalRequest(SimpleHTTPRequestHandler):
            def log_message(self, *args):
                pass

        # Exercise real directory-index handling with in-memory HTTP streams.
        # No listening server, DNS lookup or client connection.
        for rel in recovery.deleted_pages():
            path = recovery.url_path(rel)
            request = LocalRequest.__new__(LocalRequest)
            request.directory = str(SITE)
            request.rfile = io.BytesIO(f'GET {path} HTTP/1.0\r\n\r\n'.encode())
            request.wfile = io.BytesIO()
            request.handle_one_request()
            headers, body = request.wfile.getvalue().split(b'\r\n\r\n', 1)
            self.assertTrue(headers.startswith(b'HTTP/1.0 200 '), path)
            self.assertEqual(body, recovery.public_file(path).read_bytes(), path)

    def test_site_rejects_invalid_redirects_and_stray_assets(self):
        import check
        import io
        from contextlib import redirect_stdout
        original = Path.read_text
        stub = SITE / 'account-longevity/index.html'
        for wrong in (stub.read_text().replace('0; url=', '1; url='),
                      stub.read_text().replace('<a href=', '<a hidden href='),
                      stub.read_text().replace('</head>', '<meta name="robots" content="noindex"></head>')):
            with patch.object(Path, 'read_text', lambda p, *a, **kw: wrong if p == stub else original(p, *a, **kw)):
                with redirect_stdout(io.StringIO()) as log:
                    self.assertEqual(check.main(), 1)
                self.assertIn('account-longevity/index.html: missing or invalid redirect', log.getvalue())

    def test_all_ten_selection_slots_must_be_accounted_for(self):
        from worked_examples import read_selection
        names, unknown = read_selection()
        self.assertEqual(set(names), recovery.KNOWN_PLAYERS)
        self.assertEqual(unknown, 7)
        self.assertEqual(len(names) + unknown, 10)
        with tempfile.TemporaryDirectory() as folder:
            record = Path(folder) / 'selection.txt'
            for lines in (names, (*names, names[0]), (*names, 'unrecorded')):
                record.write_text('\n'.join(lines))
                with self.assertRaises(ValueError):
                    read_selection(record)
