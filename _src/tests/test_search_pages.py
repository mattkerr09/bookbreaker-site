"""Verify the search pages against the recorded games and the built site."""
from collections import defaultdict
from itertools import combinations
from pathlib import Path
import re
import sys
import unittest
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

SOURCE = Path(__file__).resolve().parents[1]
SITE = SOURCE.parent
sys.path.insert(0, str(SOURCE))

from build import ORIGIN
from check import published_paths
from content import CLAIMS, FACTS
from page_rules import Document, clean, jaccard, shingles
from pages import PLAYER_PAGES
from player_data import PLAYER_SOURCES, read_2026_rows, read_player_rows


MARKS = {'QB': (200, 250, 300), 'RB': (40, 60, 80), 'WR': (25, 50, 75), 'TE': (20, 40, 60)}
POSITION_URLS = {pos: f'/nfl-player-stats/{pos.lower()}/' for pos in MARKS}
NS = '{http://www.sitemaps.org/schemas/sitemap/0.9}'


def links(node):
    return [anchor.attrs['href'] for anchor in node.all('a', 'href')]


def game_count(values, mark):
    return f'{len([yards for yards in values if yards >= mark])} of {len(values)} games'


class SearchPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources = {f'/{path.removesuffix("index.html")}': (SITE / path).read_text()
                       for path in published_paths() if path.endswith('.html')}
        cls.pages = {url: Document(source).root for url, source in cls.sources.items()}

    @classmethod
    def raw_logs(cls):
        # The sitemap and similarity checks above the CSV boundary must also
        # run against a static export. Recounts still require both raw reads.
        if not hasattr(cls, 'logs'):
            rows = [*read_player_rows(), *read_2026_rows()]
            stats = {p['player_id']: p['stat'] for p in PLAYER_PAGES}
            cls.logs = defaultdict(list)
            for row in rows:
                player_id = row['player_id']
                if player_id in stats:
                    cls.logs[player_id, row['season']].append(int(float(row[stats[player_id]] or 0)))
        return cls.logs

    def test_player_counts_metadata_and_nearest_links(self):
        logs = self.raw_logs()
        player_urls = {f'/{p["slug"]}/' for p in PLAYER_PAGES}
        for p in PLAYER_PAGES:
            with self.subTest(player=p['name']):
                url = f'/{p["slug"]}/'
                doc = self.pages[url]
                title = f'{p["name"]} stats with the game count behind every trend'
                self.assertEqual(clean(doc.all('title')[0].text()), title)
                description, = [m.attrs['content'] for m in doc.all('meta') if m.attrs.get('name') == 'description']
                self.assertTrue(description.startswith(title))
                hero, = doc.classes('search-hero')
                summary, = hero.classes('player-counts')
                self.assertLess(hero.children.index(hero.all('h1')[0]), hero.children.index(summary))
                past = logs[p['player_id'], '2025']
                current = logs[p['player_id'], '2026']
                rows = summary.all('tbody')[0].all('tr')
                marks = MARKS[p['position']]
                self.assertEqual(len(rows), len(marks))
                for mark, row in zip(marks, rows):
                    self.assertEqual(clean(row.all('th')[0].text()), f'{mark}+ {p["stat"].replace("_", " ")}')
                    self.assertEqual([clean(n.text()) for n in row.all('td')],
                                     [game_count(past, mark)] + ([game_count(current, mark)] if current else []))
                self.assertIn(f'{len(past)} games played in the 2025 regular season and {len(current)} in the '
                              '2026 regular season', clean(summary.text()))
                self.assertIn(f'in {game_count(past, marks[1])} in 2025.', clean(summary.text()))

                onward, = doc.classes('onward')
                same_position = [other for other in PLAYER_PAGES if other['position'] == p['position']
                                 and other['slug'] != p['slug']]
                same_position.sort(key=lambda other: (abs(other['median'] - p['median']),
                                                      abs(other['games'] - p['games']), other['slug']))
                player_links = [href for href in links(onward) if href in player_urls]
                self.assertEqual(player_links, [f'/{other["slug"]}/' for other in same_position[:5]])
                self.assertIn(POSITION_URLS[p['position']], links(onward))

    def test_hubs_list_every_player_at_the_same_mark(self):
        logs = self.raw_logs()
        llms = (SITE / 'llms.txt').read_text()
        home, = self.pages['/'].all('main')
        index, = self.pages['/nfl-player-stats/'].all('main')
        for position, url in POSITION_URLS.items():
            self.assertIn(url, links(home))
            self.assertIn(url, links(index))
            self.assertEqual(llms.count(f']({ORIGIN}{url})'), 1)
            rows = self.pages[url].all('tbody')[0].all('tr')
            expected = {}
            for p in PLAYER_PAGES:
                if p['position'] == position:
                    scores = logs[p['player_id'], '2025']
                    expected[f'/{p["slug"]}/'] = [str(len(scores)), game_count(scores, MARKS[position][1])]
            self.assertEqual(len(rows), len(expected))
            self.assertEqual({links(row)[0]: [clean(n.text()) for n in row.all('td')] for row in rows}, expected)
        self.assertIn(f'free [Streak checker]({ORIGIN}/streak-checker/)', llms)

    def test_comparison_checks_have_results_dates_and_sources(self):
        logs = self.raw_logs()
        main, = self.pages['/linemate-alternative/'].all('main')
        rows = main.all('tbody')[0].all('tr')
        rival_keys = ('linemate-platform', 'linemate-rating', 'linemate-price')
        self.assertEqual(len(rows), len(rival_keys) + 1)
        for row, key in zip(rows, rival_keys):
            entry = FACTS[key]
            time, = row.all('time')
            self.assertEqual(time.attrs['datetime'], entry['readAt'][:10])
            self.assertEqual(clean(time.text()), '22 November 2026')
            self.assertEqual(clean(row.all('td')[-1].text()), entry['source'].removeprefix('https://'))
            self.assertNotIn(entry['source'], links(main))
            marked, = row.all(attr='data-fact')
            self.assertEqual(marked.attrs['data-fact'], key)
            self.assertEqual(clean(marked.text()), entry['text'])
        byline, = main.classes('byline')
        self.assertEqual(clean(byline.text()), 'Checked 22 November 2026 · By Matthew Kerr, who makes BookBreaker')
        price = FACTS['linemate-price']['text']
        price_cell = rows[-2].all('td')[0]
        price_claim, = price_cell.all(attr='data-claim')
        self.assertEqual(price_claim.attrs['data-claim'], 'price')
        self.assertEqual(clean(price_cell.text()), f'{price} Coming {CLAIMS["price"]["text"]}')
        self.assertEqual(re.findall(r'\$\d+(?:\.\d+)?', main.text()),
                         re.findall(r'\$\d+(?:\.\d+)?', price) + ['$39', '$19'])
        slug = 'nfl-player-stats/amon-ra-st-brown'
        p = next(p for p in PLAYER_PAGES if p['slug'] == slug)
        self.assertIn(f'/{slug}/', links(rows[-1]))
        instructions, = [p for p in main.all('p') if 'read the receiving yards column' in clean(p.text())]
        self.assertEqual(links(instructions), [f'/{slug}/'])
        self.assertIn('use the dates to choose the same last ten games in the log and in the checker',
                      clean(instructions.text()))
        desktop, = [n for n in main.all(attr='data-claim') if n.attrs['data-claim'] == 'desktop']
        self.assertIn(desktop, main.all('aside')[0].all(attr='data-claim'))
        self.assertIn(PLAYER_SOURCES[1], links(rows[-1]))
        self.assertEqual(rows[-1].all('time')[0].attrs['datetime'], '2026-12-10')
        self.assertEqual(clean(rows[-1].all('td')[0].text()),
                         game_count(logs[p['player_id'], '2025'], 75))

    def test_every_sitemap_page_is_reachable_from_home(self):
        sitemap = ET.parse(SITE / 'sitemap.xml')
        entries = [(urlsplit(node.findtext(NS + 'loc')).path, node.findtext(NS + 'lastmod'))
                   for node in sitemap.getroot()]
        days = dict(entries)
        self.assertEqual(len(entries), len(days))
        self.assertEqual(set(days), self.pages.keys() - {'/404.html'})
        for url in [*POSITION_URLS.values(), '/linemate-alternative/']:
            self.assertEqual(days[url], '2026-12-10')

        reachable = {'/'}
        pending = ['/']
        while pending:
            for href in links(self.pages[pending.pop()]):
                target = urlsplit(href)
                if target.netloc not in ('', urlsplit(ORIGIN).netloc):
                    continue
                if target.path in self.pages and target.path not in reachable:
                    reachable.add(target.path)
                    pending.append(target.path)
        self.assertEqual(set(days) - reachable, set())

    def test_every_generated_page_pair_stays_below_half(self):
        page_shingles = {url: shingles(source) for url, source in self.sources.items()}
        for (left, a), (right, b) in combinations(page_shingles.items(), 2):
            score = jaccard(a, b)
            self.assertLess(score, 0.5, f'{left} and {right}: {score:.6f}')
