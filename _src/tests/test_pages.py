from __future__ import annotations

import ast
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

SOURCE = Path(__file__).resolve().parents[1]
SITE = SOURCE.parent
sys.path.insert(0, str(SOURCE))

from articles import WINDOWS_PLAYER, cost_rows, later
from content import CLAIMS, FACTS, cta, e, table
from costs import annual_cost, planned_cost
import build
from old_urls import RESTORED
from alternatives import ALTERNATIVE_PATHS
from build import ADDED_PATHS, ORIGIN, PLAYER_SEARCH_PAGES, SEARCH_PAGES, SEARCH_UPDATED
from check import published_paths
from pages import REDIRECTS, DATA_PAGES, DATA_PATHS, NFL_INDEX, PLAYER_INDEX, PLAYER_PATHS, PLAYER_RUNS, SEARCH_PATHS
from player_data import PLAYER_2026_READ
from stats import NFL_READ, NFL_READ_2026, NFL_SOURCE, example, held_up, season_scores, wilson
from page_rules import Document, article_issues, clean, jaccard, registry_issues, shingles, words


PUBLISHED = published_paths()
STALE_DIMERS_SALE = '$99.99'
DIMERS_PRICE_READ = '2026-12-10T15:25:43Z'


def read(path: str) -> str:
    return (SITE / path).read_text()


class BuildAndPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = subprocess.run([sys.executable, str(SOURCE / 'build.py')], cwd=SITE, text=True, capture_output=True)

    def test_build_and_checker_are_real_subprocesses(self):
        self.assertEqual(self.build.returncode, 0, self.build.stdout + self.build.stderr)
        check = subprocess.run([sys.executable, str(SOURCE / 'check.py')], cwd=SITE, text=True, capture_output=True)
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
        self.assertIn('SITE GREEN', check.stdout)

    def test_built_pages_do_not_show_the_stale_dimers_sale_price(self):
        for path in PUBLISHED:
            if path.endswith('.html'):
                self.assertNotIn(STALE_DIMERS_SALE, read(path), path)

    def test_privacy_page_explains_current_and_future_click_counts(self):
        main, = Document(read('privacy/index.html')).root.all('main')
        self.assertIn('Plausible Analytics to count page visits, where visitors came from and their country. '
                      'It also counts clicks on the tagged Free checker links on the home page, including the link '
                      'to the full checker. For each click, it records the page the click was on and the link’s label. '
                      'It will count clicks on Download and Buy buttons when the site adds them. '
                      'Plausible sets no cookies and records nothing that identifies you.', clean(main.text()))

    def test_dimers_price_read_has_a_marked_utc_cell(self):
        doc = Document(read('nba-player-stats-app/index.html')).root
        date_cell, = [node for node in doc.all('td') if node.attrs.get('data-fact') == 'dimers-read']
        self.assertEqual(clean(date_cell.text()), DIMERS_PRICE_READ)

    def test_rival_table_dates_match_the_facts_in_each_row(self):
        for slug, columns in (
            ('nba-player-stats-app', [('Stated price', 'Price read at UTC', 'price'),
                                     ('Platform evidence', 'Platform read at UTC', 'platform')]),
            ('sports-stats-app-no-account', [('Platform evidence', 'Platform read at UTC', 'platform')]),
        ):
            doc = Document(read(f'{slug}/index.html')).root
            rival_table, = [node for node in doc.all('table')
                            if clean(node.all('caption')[0].text()) == 'Rival reads, with no ranking']
            headers = [clean(node.text()) for node in rival_table.all('thead')[0].all('th')]
            rows = rival_table.all('tbody')[0].all('tr')
            self.assertEqual(len(rows), 3)
            for rival, row in zip(('linemate', 'madness', 'dimers'), rows):
                cells = row.all('th') + row.all('td')
                self.assertEqual(cells[0].attrs['data-fact'], f'{rival}-name')
                for fact_header, date_header, kind in columns:
                    with self.subTest(page=slug, rival=rival, fact=kind):
                        key = cells[headers.index(fact_header)].attrs['data-fact']
                        self.assertEqual(key, f'{rival}-{kind}')
                        date_cell = cells[headers.index(date_header)]
                        if kind == 'platform':
                            self.assertEqual(date_cell.attrs['data-read-for'], key)
                        self.assertEqual(clean(date_cell.text()), FACTS[key]['readAt'])

    def test_inventory_sitemap_llms_and_no_extra_pages(self):
        self.assertEqual(len(SEARCH_PAGES), 10)
        self.assertEqual(len(set(SEARCH_PATHS)), 10)
        core = {'index.html', 'pricing/index.html', 'privacy/index.html', 'support/index.html', 'about/index.html',
                'streak-checker/index.html', 'nfl-team-points-checker/index.html', '404.html'}
        data = {*SEARCH_PATHS, *ALTERNATIVE_PATHS, *DATA_PATHS, *PLAYER_PATHS, *ADDED_PATHS, 'nfl-player-runs/index.html'}
        # 11fedf59:sitemap.xml restored 118 articles. Their forms load the script in archive.py.
        self.assertEqual(set(PUBLISHED), core | data | set(RESTORED) | {build.archive.SCRIPT,
                         'home.js', 'streak-checker/nfl.json',
                         'streak-checker/checker.js', 'nfl-team-points-checker/nfl.json',
                         'nfl-team-points-checker/checker.js', 'llms.txt', 'robots.txt', 'sitemap.xml', 'README.md'})
        actual = {str(p.relative_to(SITE)) for p in SITE.rglob('*.html')
                  if not any(part.startswith('.') for part in p.relative_to(SITE).parts)
                  and p.relative_to(SITE).parts[0] != '_src'}
        # 272aa076 before 5342e721: 118 articles and 56 aliases (see test_destinations).
        self.assertEqual(len(REDIRECTS), 56)
        self.assertEqual(len(RESTORED), 118)
        self.assertEqual(len(set(RESTORED) | set(REDIRECTS)), 174)
        self.assertFalse(set(RESTORED) & (core | data))
        self.assertFalse(set(REDIRECTS) & (core | data))
        self.assertEqual(actual, core | data | set(REDIRECTS) | set(RESTORED))
        sitemap = ET.fromstring(read('sitemap.xml'))
        ns = {'s': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
        entries = {u.find('s:loc', ns).text: u.find('s:lastmod', ns).text for u in sitemap}
        expected_urls = {ORIGIN + p for p in ('/', '/pricing/', '/privacy/', '/support/', '/about/', '/streak-checker/',
                                             '/nfl-team-points-checker/')} | {
            f'{ORIGIN}/{p["slug"]}/' for p in build.ARTICLE_PAGES}
        self.assertEqual(set(entries), expected_urls | {ORIGIN + path for path in RESTORED.values()})
        # b5c90469 added three dated worked counts on December 20.
        examples = {'ashton-jeanty', 'jahmyr-gibbs', 'patrick-mahomes'}
        for page in PLAYER_SEARCH_PAGES:
            day = '2026-12-20' if page['slug'].split('/')[-1] in examples else SEARCH_UPDATED
            self.assertEqual(entries[f'{ORIGIN}/{page["slug"]}/'], day)
        self.assertEqual(entries[f'{ORIGIN}/{PLAYER_RUNS["slug"]}/'], PLAYER_2026_READ)
        self.assertEqual({entries[f'{ORIGIN}/{p["slug"]}/'] for p in DATA_PAGES}, {NFL_READ_2026})
        self.assertEqual(entries[f'{ORIGIN}/streak-checker/'], PLAYER_2026_READ)
        self.assertEqual(entries[f'{ORIGIN}/'], SEARCH_UPDATED)
        self.assertEqual(entries[f'{ORIGIN}/support/'], '2026-11-30')
        self.assertEqual(entries[f'{ORIGIN}/about/'], '2026-11-30')
        for path in ('/', '/privacy/', '/pay-once-sports-stats-app/', '/nba-player-stats-app/',
                     '/dimers-alternative/', '/linemate-alternative/', '/sports-stats-app-no-account/'):
            self.assertEqual(entries[ORIGIN + path], '2026-12-10', path)
            fields = [json.loads(node.text()) for node in Document(read(path[1:] + 'index.html')).root.all('script')
                      if node.attrs.get('type') == 'application/ld+json']
            self.assertEqual([field['dateModified'] for field in fields if 'dateModified' in field],
                             ['2026-12-10'], path)
        unchanged = {f'{ORIGIN}/{p["slug"]}/' for p in SEARCH_PAGES if 'modified' not in p}
        unchanged.add(f'{ORIGIN}/pricing/')
        self.assertEqual({entries[url] for url in unchanged}, {build.CHECKED_ISO})
        llms = read('llms.txt').split('## Guides and answers\n')[1]
        for page in SEARCH_PAGES:
            self.assertIn(f'{ORIGIN}/{page["slug"]}/', llms)
            self.assertIn(page['note'], llms)
        # The only guide files now allowed are the exact retired URLs.
        self.assertEqual({str(p.relative_to(SITE)) for p in (SITE / 'guides').rglob('*') if p.is_file()},
                         {path for path in [*REDIRECTS, *RESTORED] if path.startswith('guides/')})

    def test_llms_urls_have_built_files(self):
        urls = re.findall(r'\]\(([^)\s]+)\)|((?:https?://|//)[^\s<>()\]]+)', read('llms.txt'))
        self.assertTrue(urls)
        for link, bare_url in urls:
            url = link or bare_url
            with self.subTest(url=url):
                parts = urlsplit(url)
                self.assertEqual(f'{parts.scheme}://{parts.netloc}', ORIGIN)
                path = parts.path.lstrip('/')
                if not path or parts.path.endswith('/'):
                    path += 'index.html'
                self.assertIn(path, PUBLISHED)
                self.assertTrue((SITE / path).is_file())

    def test_team_checker_is_listed_once_with_its_data_read_date(self):
        path = 'nfl-team-points-checker/index.html'
        url = f'{ORIGIN}/nfl-team-points-checker/'
        ns = '{http://www.sitemaps.org/schemas/sitemap/0.9}'
        data_read = json.loads(read('nfl-team-points-checker/nfl.json'))['read']['2026']

        def inventory(paths):
            self.assertEqual(paths.count(path), 1, 'published path')

        def sitemap(source):
            dates = [u.findtext(ns + 'lastmod') for u in ET.fromstring(source)
                     if u.findtext(ns + 'loc') == url]
            self.assertEqual(dates, [data_read], 'sitemap entry and read date')

        def llms(source):
            self.assertEqual(source.count(f']({url})'), 1, 'llms link')

        xml = read('sitemap.xml')
        txt = read('llms.txt')
        entry = f'<url><loc>{url}</loc><lastmod>{data_read}</lastmod></url>'
        for verify, source, broken in (
                (inventory, PUBLISHED, [*PUBLISHED, path]),
                (sitemap, xml, xml.replace(entry, entry + entry)),
                (sitemap, xml, xml.replace(entry, entry.replace(data_read, '2000-01-01'))),
                (llms, txt, txt.replace(f']({url})', ']', 1))):
            with self.subTest(check=verify.__name__):
                self.assertNotEqual(source, broken)
                with self.assertRaises(AssertionError):
                    verify(broken)
                verify(source)

    def test_template_guides_links_and_shared_early_cta(self):
        home = Document(read('index.html')).root
        self.assertEqual([clean(a.text()) for a in home.all('a', attr='data-focus-checker')], ['Try the free checker'] * 3)
        home_lists = [n for n in home.all('main')[0].all('ul') if n.attrs.get('aria-label') == 'Guides']
        self.assertEqual(len(home_lists), 1)
        self.assertEqual(len(home_lists[0].all('a')), 13 + len(ALTERNATIVE_PATHS))
        for path in ['index.html', 'pricing/index.html', 'privacy/index.html', '404.html', *SEARCH_PATHS, *DATA_PATHS, *PLAYER_PATHS]:
            source = read(path)
            doc = Document(source).root
            self.assertEqual(len(doc.all('header')), 1, path)
            self.assertEqual(len(doc.all('footer')), 1, path)
            # December 20 cross-site link restriction retains the maker credit as text.
            self.assertNotIn('href="https://kerrandcompanyholdings.com/"', source, path)
            self.assertEqual(source.count('<p>Made by Kerr &amp; Company</p>'), 1, path)
            footer = doc.all('footer')[0]
            lists = [n for n in footer.all('ul') if n.attrs.get('aria-label') == 'Guides']
            self.assertEqual(len(lists), 1, path)
            links = {n.attrs['href'] for n in lists[0].all('a')}
            self.assertEqual(links, {f'/{p["slug"]}/' for p in SEARCH_PAGES + [NFL_INDEX, PLAYER_INDEX]} | {'/streak-checker/'}, path)
        for path in SEARCH_PATHS + DATA_PATHS + PLAYER_PATHS:
            self.assertIn(cta(player_study=path == 'does-a-player-streak-hold-up/index.html' or path in PLAYER_PATHS), read(path))

    def test_article_metadata_structure_and_word_limits(self):
        for config in SEARCH_PAGES:
            path = f'{config["slug"]}/index.html'
            with self.subTest(path=path):
                self.assertEqual(article_issues(read(path), config), [])

    def test_no_twins_including_home(self):
        sets = [(path, shingles(read(path))) for path in ['index.html', *SEARCH_PATHS]]
        for i, (path, a) in enumerate(sets):
            for other, b in sets[i + 1:]:
                self.assertLess(jaccard(a, b), 0.3, f'{path} / {other}: {jaccard(a, b):.6f}')

    def test_fact_and_claim_registries_are_unique_and_planned(self):
        raw_facts = json.loads(read('_src/data/facts.json'))
        raw_claims = json.loads(read('_src/data/claims.json'))
        self.assertEqual(len(FACTS), len(raw_facts))
        self.assertEqual(len(CLAIMS), len(raw_claims))
        for entry in raw_facts:
            self.assertEqual(set(entry), {'id', 'subject', 'text', 'source', 'readAt'})
            self.assertTrue(entry['text'])
            if entry['id'] in {'dimers-price', 'dimers-annual-first', 'dimers-annual-later', 'dimers-read'}:
                self.assertEqual(entry['readAt'], DIMERS_PRICE_READ)
            else:
                self.assertRegex(entry['readAt'], r'^2026-11-(20|21|22)(T[0-9:]+Z)?$')
            expected_sources = {
                'Linemate': 'https://apps.apple.com/us/app/id1635246793',
                'PropsMadness': 'https://www.propsmadness.com/',
                'Dimers Pro': 'https://www.dimers.com/subscription',
                'Method': 'method',
                'NBA': 'browser-test',
                'NFL': 'browser-test',
            }
            self.assertIn(entry['subject'], expected_sources)
            self.assertEqual(entry['source'], expected_sources[entry['subject']])
        for entry in raw_claims:
            self.assertEqual(set(entry), {'id', 'text', 'status'})
            self.assertEqual(entry['status'], 'planned')
            self.assertRegex(entry['text'], r'\bwill\b')

    def test_every_marked_fact_and_claim_matches_its_registry(self):
        for path in [p for p in PUBLISHED if p.endswith('.html')]:
            self.assertEqual(registry_issues(read(path), FACTS, CLAIMS), [], path)

    def test_links_are_exact_fact_sources_or_existing_allowed_hosts(self):
        from check import ALLOWED_HOSTS, NFL_LICENSE
        approved_sources = {entry['source'] for entry in FACTS.values() if entry['source'].startswith('https://')}
        hosts = ALLOWED_HOSTS | {urlsplit(NFL_LICENSE).hostname}
        for path in [p for p in PUBLISHED if p.endswith('.html')]:
            for node in Document(read(path)).root.all('a'):
                href = node.attrs.get('href', '')
                if href.startswith('https://'):
                    url = urlsplit(href)
                    self.assertTrue(href in approved_sources or url.hostname in hosts or url.hostname == 'bookbreaker.bet', (path, href))

    def test_checker_allows_fact_hosts_and_rejects_other_hosts(self):
        import check
        with tempfile.TemporaryDirectory() as directory:
            site = Path(directory)
            (site / '_src/data').mkdir(parents=True)
            (site / '_src/data/facts.json').write_text(json.dumps(list(FACTS.values())))
            # This tiny fixture exercises the link rule. Full site fixtures exercise the technical checks.
            with patch.object(check, 'SITE', site), patch.object(check, 'published_paths', return_value=['index.html']), \
                    patch.object(check, 'REDIRECTS', {}), patch.object(check, 'floor_issues', return_value=[]):
                self.assertFalse({'apps.apple.com', 'www.propsmadness.com', 'www.dimers.com'} & check.allowed_hosts())
                for url, status in [('https://apps.apple.com/us/app/id1635246793', 1),
                                    ('https://github.com/nflverse/nflverse-data', 0),
                                    ('https://creativecommons.org/licenses/by/4.0/', 0),
                                    ('https://unlisted.example/page', 1), (build.COMPANY_URL, 1)]:
                    (site / 'index.html').write_text(f'<a href="{url}">Source</a>')
                    with redirect_stdout(io.StringIO()) as output:
                        self.assertEqual(check.main(), status)
                    self.assertIn('SITE GREEN' if status == 0 else
                                  f'outbound link to {urlsplit(url).hostname} is not allowed', output.getvalue())

    def test_league_patterns_are_code_text_without_placeholder_links(self):
        doc = Document(read('free-nba-player-game-logs/index.html')).root
        patterns = {'nba.com/stats/player/<id>/boxscores-traditional',
                    'nfl.com/players/<slug>/stats/logs/'}
        self.assertEqual({n.text() for n in doc.all('code')}, patterns)
        for node in doc.all('a'):
            self.assertNotIn('<id>', node.attrs.get('href', ''))
            self.assertNotIn('<slug>', node.attrs.get('href', ''))
        for key in ('nba-logs', 'nfl-logs'):
            self.assertIn('tested in a browser on 20 November 2026', FACTS[key]['text'])

    def test_windows_page_player_count_reproduces_from_the_player_log(self):
        from nfl import TEAM_BY_CODE
        from nfl_players import player_reports
        from pages import PLAYER_PAGES
        p = next(p for p in PLAYER_PAGES if p['slug'] == WINDOWS_PLAYER)
        r = player_reports(players=[p])[p['player_id']]
        source = read('nfl-nba-player-stats-on-windows/index.html')
        t, last, season = r['threshold'], r['last'], r['season']
        self.assertEqual(last['n'], 10)
        for g in r['games'][-10:]:
            self.assertIn(f'Week {g["week"]}</th><td>{g["date"]}</td><td>{e(TEAM_BY_CODE[g["opponent"]]["name"])}</td>'
                          f'<td>{g["yards"]}</td><td>{"Yes" if g["yards"] >= t else "No"}</td>', source)
        doc = Document(source).root
        text = clean(doc.all('main')[0].text())
        self.assertIn(f'He reached {t} yards in {last["k"]} of those {last["n"]} games, with a Wilson 95% range of '
                      f'{last["lo"]}% to {last["hi"]}%.', text)
        self.assertIn(f'the count was {season["k"]} of {season["n"]}, with a range of {season["lo"]}% to {season["hi"]}%.', text)
        self.assertIn(f'href="/{p["slug"]}/"', source)
        self.assertIn(f'href="/{PLAYER_INDEX["slug"]}/"', source)
        self.assertIn('stats_player_week_2025.csv', source)
        self.assertEqual({n.attrs['data-fact'] for n in doc.all(attr='data-fact')},
                         {'nba-logs', 'nfl-logs', 'linemate-platform', 'madness-platform', 'dimers-platform'})
        self.assertTrue({'desktop', 'leagues', 'counts', 'filters', 'held', 'price'}
                        <= {n.attrs['data-claim'] for n in doc.all(attr='data-claim')})

    def test_no_account_page_leaves_unread_account_rules_blank(self):
        source = read('sports-stats-app-no-account/index.html')
        doc = Document(source).root
        tables = doc.all('main')[0].all('table')
        self.assertEqual(len(tables), 3)
        self.assertEqual(clean(tables[2].all('thead')[0].all('th')[2].text()), 'Platform read at UTC')
        rival_rows = tables[2].all('tbody')[0].all('tr')
        self.assertEqual(len(rival_rows), 3)
        for row in rival_rows:
            self.assertEqual(clean(row.all('td')[-1].text()), 'Not recorded')
        self.assertTrue({'local', 'offline', 'privacy', 'keep', 'price'}
                        <= {n.attrs['data-claim'] for n in doc.all(attr='data-claim')})
        self.assertIn('href="/privacy/"', source)

    def test_plain_copy_and_no_retired_product_name(self):
        prohibited = re.compile(r'\b(?:best|beats|seamless|unlock|elevate|game.changer|supercharge|revolutioni[sz]e|effortless|empower|leverage|cutting.edge|streamline|revolutionary|unleash|game.changing)\b|#1\b|better than|unlike other apps|the only|not just[^.]*but', re.I)
        for path in ['index.html', 'pricing/index.html', 'privacy/index.html', '404.html', *SEARCH_PATHS]:
            source = read(path)
            self.assertNotRegex(Document(source).root.text(), prohibited, path)
            self.assertNotRegex(source, r'[\u2013\u2014]', path)
            self.assertNotRegex(source, r'(?i)outlier', path)

    def test_all_shipped_team_numbers_reproduce(self):
        x = example()
        source = read('how-often-did-a-player-clear-a-number/index.html')
        for label, k, n, lo, hi in [('Last 10 played', x['last_k'], x['last_n'], x['last_lo'], x['last_hi']),
                                   ('2025 regular season', x['k'], x['n'], x['lo'], x['hi'])]:
            self.assertIn(f'{label}</th><td>{k} of {n}</td>', source)
            self.assertIn(f'<td>{lo}% to {hi}%</td>', source)
        for game in x['games'][-10:]:
            self.assertIn(f'{game["date"]}</th><td>{game["site"]}</td><td>{game["opponent"]}</td><td>{game["points"]}</td>', source)
        source = read('is-a-10-game-trend-reliable/index.html')
        for n in (5, 10, 20):
            k = 3 * n // 5
            lo, hi = (round(100 * v) for v in wilson(k, n))
            self.assertIn(f'{k} of {n}</th><td>60%</td><td>{lo}% to {hi}%</td>', source)
        source = read('did-the-trend-hold-up/index.html')
        for row in held_up(season_scores()):
            self.assertIn(f'{e(row["band"])}</th><td>{row["spots"]}</td><td>{row["n"]}</td><td>{row["k"]} of {row["n"]} · {row["pct"]}%</td><td>{row["lo"]}% to {row["hi"]}%</td>', source)
        for path in SEARCH_PATHS:
            if path == 'does-a-player-streak-hold-up/index.html':
                continue  # This study cites the player CSVs, rather than schedules.
            self.assertIn(NFL_SOURCE, read(path))
            self.assertIn(NFL_READ, read(path))

    def test_later_table_suppresses_rates_and_ranges_for_tiny_samples(self):
        with patch('articles.season_scores', return_value={'A': [{'points': 24}] * 12}):
            source = later(example())
        rows = Document(source).root.all('tbody')[0].all('tr')
        self.assertEqual(len(rows), 5)
        for row in rows:
            cells = row.all('td')
            self.assertEqual(clean(cells[2].text()), 'Too few past spots to tell')
            self.assertEqual(clean(cells[3].text()), 'No score')
        self.assertEqual(clean(rows[-1].all('td')[1].text()), '2')

    def test_worked_costs_use_decimal_prices_and_keep_missing_plans_missing(self):
        self.assertEqual(annual_cost('$59.99', '$59.99', 3), '$179.97')
        self.assertEqual(annual_cost(STALE_DIMERS_SALE, '$199.99', 3), '$499.97')
        self.assertEqual(annual_cost(FACTS['dimers-annual-first']['text'], FACTS['dimers-annual-later']['text'], 3),
                         '$599.97')
        self.assertEqual(annual_cost('$250.00', '$250.00', 2), '$500.00')
        self.assertEqual([planned_cost(y, True) for y in (1, 2, 3)], ['$39.00', '$58.00', '$77.00'])
        self.assertEqual(planned_cost(3, False), '$39.00')
        with self.assertRaises(ValueError):
            annual_cost('$59.99', '$59.99', 0)
        self.assertIn(table(['App', 'Assumption', 'First annual price', '1 year total', '2 years total', '3 years total'], cost_rows(),
                            'Costs if the stated annual prices stay fixed'), read('pay-once-sports-stats-app/index.html'))
        self.assertEqual(len(cost_rows()), 6)
        doc = Document(read('pay-once-sports-stats-app/index.html')).root
        rows = doc.all('tbody')[0].all('tr')
        self.assertEqual({node.attrs['data-fact'] for row in rows[:4] for node in row.all('th')[0].all('span')},
                         {r + '-name' for r in ('linemate', 'madness', 'dimers')})
        for row in rows[:4]:
            for cell in (row.all('th')[0], row.all('td')[1]):
                marked, = cell.all(attr='data-fact')
                read_at, = cell.all('time')
                self.assertEqual(read_at.attrs['datetime'], FACTS[marked.attrs['data-fact']]['readAt'])

    def test_pay_once_table_labels_each_facts_own_read_date(self):
        doc = Document(read('pay-once-sports-stats-app/index.html')).root
        costs, = [node for node in doc.all('table')
                  if clean(node.all('caption')[0].text()) == 'Costs if the stated annual prices stay fixed']
        rows = costs.all('tbody')[0].all('tr')
        price_keys = ('linemate-annual-low', 'linemate-annual-high', 'madness-annual', 'dimers-annual-first')
        self.assertEqual(len(costs.all('time')), 2 * len(price_keys))
        for row, price_key in zip(rows, price_keys):
            name_key = price_key.split('-')[0] + '-name'
            for cell, key, label in ((row.all('th')[0], name_key, 'Name read'),
                                     (row.all('td')[1], price_key, 'Price read')):
                with self.subTest(fact=key):
                    marked, = cell.all(attr='data-fact')
                    time, = cell.all('time')
                    read_at = FACTS[key]['readAt']
                    day = date.fromisoformat(read_at[:10])
                    self.assertEqual(marked.attrs['data-fact'], key)
                    self.assertEqual(time.attrs['datetime'], read_at)
                    self.assertEqual(clean(time.text()), f'{day.day} {day:%B %Y}')
                    self.assertEqual(clean(cell.text()), f'{FACTS[key]["text"]} {label} {clean(time.text())}')

    def test_build_is_repeatable_and_does_not_write_forbidden_files(self):
        paths = ['CNAME', '1d72346274f3ba1a3957eb72beea0f75.txt', '046f838bd0f838e0697cabb6abc8d87d.txt',
                 'og.png', 'icon-192.png', *PUBLISHED, *REDIRECTS, *RESTORED, build.archive.SCRIPT]
        before = {path: hashlib.sha256((SITE / path).read_bytes()).hexdigest() for path in paths}
        result = subprocess.run([sys.executable, str(SOURCE / 'build.py')], cwd=SITE, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(before, {path: hashlib.sha256((SITE / path).read_bytes()).hexdigest() for path in paths})

    def test_source_parses_on_python_39(self):
        for path in SOURCE.rglob('*.py'):
            ast.parse(path.read_text(), filename=str(path), feature_version=9)


if __name__ == '__main__':
    unittest.main()
