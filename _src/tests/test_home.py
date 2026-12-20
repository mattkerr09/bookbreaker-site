"""Test the generated home and reject deliberate breaks in memory."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1]
SITE = SOURCE.parent
sys.path.insert(0, str(SOURCE))

import build
import checker
from content import CLAIMS, FACTS
from costs import annual_cost, planned_cost
from page_rules import archived_footer, ANALYTICS_INIT, ANALYTICS_SRC, Document, Node, clean
from pages import PLAYER_PAGES


def by_id(root, value):
    node, = [node for node in root.all(attr='id') if node.attrs['id'] == value]
    return node


class HomeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (SITE / 'index.html').read_text()
        cls.css = (SITE / 'style.css').read_text()
        cls.js = (SITE / 'home.js').read_text()
        cls.players = json.loads((SITE / checker.SLUG / 'nfl.json').read_text())['players']

    def assert_break_fails(self, check, original, broken):
        self.assertNotEqual(original, broken)
        with self.assertRaises(AssertionError):
            check(broken)
        check(original)

    def test_section_order_and_navigation(self):
        def verify(source):
            body, = Document(source).root.all('body')
            self.assertEqual(body.attrs['class'], 'home')
            self.assertEqual([node.tag for node in body.children if isinstance(node, Node)],
                             ['header', 'main', 'footer'])
            main, = body.all('main')
            self.assertEqual([node.attrs.get('id') for node in main.children if isinstance(node, Node)], [
                'hero', 'trust', 'examples', 'game-logs', 'what', 'how', 'proof', 'compare', 'limits',
                'price', 'faq', 'search-pages', 'final',
            ])
            self.assertIn(by_id(body, 'free-checker'), by_id(body, 'hero').all('section'))
            ids = [node.attrs['id'] for node in body.all(attr='id')]
            self.assertEqual(len(ids), len(set(ids)))
            nav, = body.all('header')[0].all('nav')
            wanted = [('How it works', '#how'), ('Free checker', '#free-checker'), ('Compare', '#compare'),
                      ('Price', '#price'), ('Questions', '#faq')]
            for name in ['home-nav-links', 'home-menu-links']:
                links = [(clean(node.text()), node.attrs['href']) for node in nav.classes(name)[0].all('a')]
                self.assertEqual(links, wanted)
            self.assertTrue(all(node.attrs['href'][1:] in ids for node in nav.all('a') if node.attrs['href'].startswith('#')))

        self.assert_break_fails(verify, self.html, self.html.replace('id="proof"', 'id="comparison"', 1))

    def test_one_h1_local_assets_and_byte_limits(self):
        def verify(source):
            doc = Document(source).root
            titles = doc.all('h1')
            self.assertEqual(len(titles), 1)
            self.assertEqual(clean(titles[0].text()), 'How often did it really happen? See the games behind any streak.')
            self.assertEqual(len(titles[0].all('br')), 1)
            for node in doc.all('svg') + doc.all('img'):
                self.assertTrue({'width', 'height'} <= node.attrs.keys())
            scripts = [node for node in doc.all('script') if node.attrs.get('type') != 'application/ld+json']
            self.assertEqual([s.attrs.get('src') for s in scripts],
                             ['/streak-checker/checker.js', '/home.js', ANALYTICS_SRC, None])
            self.assertTrue(all('defer' in s.attrs for s in scripts[:2]))
            self.assertIn('async', scripts[2].attrs)
            self.assertEqual(clean(scripts[3].text()).split()[-1], ANALYTICS_INIT)
            fonts = [link.attrs for link in doc.all('link') if link.attrs.get('as') == 'font']
            self.assertEqual([font['href'] for font in fonts], ['/fonts/geist.woff2', '/fonts/geist-mono.woff2'])
            self.assertTrue(all(font['rel'] == 'preload' and 'crossorigin' in font for font in fonts))
            self.assertLess(len(source.encode()), 90_000)
            self.assertLess(len(self.js.encode()), 12_000)

        self.assert_break_fails(verify, self.html, self.html.replace('</h1>', '</h1><h1>Extra title</h1>', 1))

    def test_static_example_matches_the_checker(self):
        def verify(source):
            panel = by_id(Document(source).root, 'free-checker')
            name = by_id(panel, 'home-player').attrs['value']
            self.assertIn(name, {p['name'] for p in PLAYER_PAGES})
            player = next(p for p in self.players if p['n'] == name)
            line, = panel.all('input', attr='data-line')
            threshold = int(line.attrs['value'])
            window, = panel.all('option', attr='selected')
            result = checker.check(player, threshold, int(window.attrs['value']))
            self.assertIsNotNone(result['later'])
            self.assertEqual(clean(panel.classes('home-result-title')[0].text()), f"{name}, {threshold}+ {player['s']}")
            self.assertEqual(clean(panel.classes('home-result-count')[0].text()), f"{result['k']} of {result['n']}")
            self.assertEqual(clean(panel.classes('home-result-later')[0].text()),
                             f"{result['later']['k']} of {result['later']['n']}")
            self.assertEqual([clean(p.text()) for p in panel.classes('home-result-grid')[0].all('p')],
                             ['Recent games', f"Range {result['lo']}% to {result['hi']}%.", 'After similar past runs',
                              f"Range {result['later']['lo']}% to {result['later']['hi']}%.", f"{result['band']} band"])
            self.assertEqual([i.attrs['class'] == 'y' for i in panel.classes('home-result-bars')[0].all('i')],
                             result['bars'])
            self.assertEqual(panel.classes('home-checker-result')[0].all('a')[0].attrs['href'], f'/{checker.SLUG}/')
            self.assertIn('disabled', panel.all('fieldset')[0].attrs)

        broken = re.sub(r'(<strong class="home-result-later">)\d+ of \d+', r'\g<1>0 of 1', self.html, count=1)
        self.assert_break_fails(verify, self.html, broken)

    def test_data_file_is_absent_from_page_load_tags(self):
        def verify(source):
            doc = Document(source).root
            starters = {'audio', 'embed', 'iframe', 'img', 'input', 'link', 'object', 'script', 'source', 'track', 'video'}
            for node in doc.all():
                if node.tag in starters:
                    self.assertFalse(any('nfl.json' in str(value) for value in node.attrs.values()), node.attrs)
            self.assertNotIn('nfl.json', source)
            self.assertNotIn('nfl.json', self.js)

        broken = self.html.replace('</head>', '<link rel="preload" as="fetch" href="/streak-checker/nfl.json"></head>')
        self.assert_break_fails(verify, self.html, broken)

    def test_reveal_defaults_to_visible(self):
        def verify(css):
            for selectors, rules in re.findall(r'([^{}]+)\{([^{}]+)\}', css):
                if any('.reveal' in s for s in selectors.split(',')) and re.search(
                        r'\b(?:animation|opacity|transform|visibility|display)\s*:', rules):
                    for selector in selectors.split(','):
                        self.assertRegex(selector.strip(), r'^(html\.home-motion body\.home|\.js)\s+\.reveal')

        self.assert_break_fails(verify, self.css, self.css + '\nbody.home .reveal{opacity:0}')

    def test_reduced_motion_rules_and_final_numbers(self):
        def verify(css):
            self.assertRegex(css, r'@media\s*\(prefers-reduced-motion:reduce\)\s*\{\s*body\.home')
            self.assertRegex(css, r'(?s)@media\s*\(prefers-reduced-motion:no-preference\)\s*\{\s*'
                                  r'html\.home-motion body\.home \.home-glow')
            self.assertIn("window.matchMedia('(prefers-reduced-motion: reduce)')", self.js)
            self.assertGreaterEqual(self.js.count('reduce.matches'), 3)
            proof = by_id(Document(self.html).root, 'proof')
            self.assertEqual(len(proof.all(attr='data-count')), 4)
            for number in proof.all(attr='data-count'):
                self.assertEqual(re.sub(r'%$', '', clean(number.text())), number.attrs['data-count'])

        broken = self.css.replace('@media (prefers-reduced-motion:reduce){\n  body.home',
                                  '@media (prefers-reduced-motion:no-preference){\n  body.home')
        self.assert_break_fails(verify, self.css, broken)

    def test_all_comparison_and_price_numbers_match_their_sources(self):
        def verify(source):
            doc = Document(source).root
            comparison = by_id(doc, 'compare')
            price = by_id(doc, 'price')
            fact = lambda name: FACTS[name]['text']
            rates = [
                ('Linemate', fact('linemate-annual-low'), fact('linemate-annual-low')),
                ('Linemate', fact('linemate-annual-high'), fact('linemate-annual-high')),
                ('PropsMadness', fact('madness-annual'), fact('madness-annual')),
                ('Dimers Pro', fact('dimers-annual-first'), fact('dimers-annual-later')),
            ]
            rival_totals = [[annual_cost(first, later, years) for _, first, later in rates] for years in (1, 2, 3)]
            rows = [row.all('td') for row in comparison.all('tbody')[0].all('tr')]
            self.assertTrue(8 <= len(rows) <= 12)
            for row, year in [(rows[0], 1), (rows[2], 2), (rows[3], 3)]:
                low, high, props, dimers = rival_totals[year - 1]
                expected = [[planned_cost(year, True)], [low, high], [props], [dimers]]
                self.assertEqual([re.findall(r'\$[\d.]+', node.text()) for node in row], expected)
            optional = Decimal(planned_cost(2, True)[1:]) - Decimal(planned_cost(1, True)[1:])
            self.assertEqual([re.findall(r'\$[\d.]+', node.text()) for node in rows[1]],
                             [[f'${optional:.2f}'], [rates[0][2], rates[1][2]], [rates[2][2]], [rates[3][2]]])
            self.assertEqual([re.findall(r'\$[\d.]+', node.text()) for node in rows[4]], [[planned_cost(1, False)], [], [], []])
            self.assertEqual([re.findall(r'\$[\d.]+', node.text()) for row in rows[5:] for node in row], [[]] * (4 * (len(rows) - 5)))
            annual_reads = [None, 'linemate-annual-low', 'madness-annual', 'dimers-annual-first']
            renewal_reads = [None, 'linemate-annual-low', 'madness-annual', 'dimers-annual-later']
            feature_reads = [None, None, 'madness-filters', None]
            expected_reads = [annual_reads, renewal_reads, annual_reads, annual_reads, [None] * 4,
                              [None, 'linemate-platform', 'madness-platform', 'dimers-platform'],
                              [None, None, 'madness-free', None], feature_reads, feature_reads, feature_reads]
            self.assertEqual(len(rows), len(expected_reads))
            self.assertEqual(len(comparison.all('time')), sum(key is not None for keys in expected_reads for key in keys))
            for row, keys in zip(rows, expected_reads):
                self.assertEqual(len(row), len(keys))
                for node, key in zip(row, keys):
                    times = node.all('time')
                    self.assertEqual([n.attrs['datetime'] for n in times], [FACTS[key]['readAt']] if key else [])
                    self.assertEqual([clean(n.text()) for n in times], [FACTS[key]['readAt'][:10]] if key else [])
            price_reads = [FACTS[f'{rival}-price']['readAt'] for rival in ('linemate', 'madness', 'dimers')]
            self.assertFalse(comparison.all('a'))

            claims = [(n.attrs['data-claim'], clean(n.classes('claim-text')[0].text()))
                      for n in price.all(attr='data-claim')]
            self.assertEqual(claims, [(key, CLAIMS[key]['text']) for key in ('price', 'keep')])
            blocks = doc.classes('home-button-block')
            self.assertEqual([clean(b.classes('claim-text')[0].text()) for b in blocks], [CLAIMS['price']['text']] * 2)
            self.assertEqual([n.attrs['datetime'] for n in price.all('time')], price_reads)
            note, = price.classes('home-note')
            for read in ('Linemate on 22 November 2026', 'PropsMadness on 22 November 2026',
                         'Dimers Pro on 10 December 2026'):
                self.assertIn(read, clean(note.text()))
            for year, group in enumerate(price.classes('home-cost-year'), 1):
                self.assertEqual(group.attrs['data-years'], str(year))
                costs = [planned_cost(year, False), planned_cost(year, True), *rival_totals[year - 1]]
                self.assertEqual([clean(n.text()) for n in group.all('b')], costs)
                self.assertEqual([clean(n.text()) for n in group.all('strong')], [build.NAME, build.NAME, *[r[0] for r in rates]])
                largest = max(Decimal(price[1:]) for prices in rival_totals for price in prices)
                self.assertEqual([n.attrs['style'] for n in group.all('i')],
                                 [f'--bar:{100 * Decimal(price[1:]) / largest:.2f}%' for price in costs])
            self.assertEqual(len(price.classes('home-cost-year')), 3)

        broken = self.html.replace(f'<b>{planned_cost(2, True)}</b>', '<b>$58.01</b>', 1)
        self.assert_break_fails(verify, self.html, broken)
        value = planned_cost(2, True)
        broken = self.html.replace(f'</span>{value}</td>', '</span>$58.01</td>', 1)
        self.assert_break_fails(verify, self.html, broken)

    def test_pages_and_assets_rebuild_to_baseline_bytes_for_the_same_read(self):
        baseline = json.loads((SOURCE / 'tests/fixtures/home-baseline.json').read_text())
        read_date = baseline['read']
        config = json.dumps({'dir': f'nflverse-{read_date}', 'read': read_date})
        # Import the build in a fresh process so all cached dates and paths come from the archived read.
        program = """
from pathlib import Path
import sys
from unittest.mock import patch

source, output, config = sys.argv[1:]
sys.path.insert(0, source)
config_path = Path(source) / 'data/nfl_2026.json'
read_text = Path.read_text
with patch.object(Path, 'read_text', lambda path, *args, **kwargs:
                  config if path == config_path else read_text(path, *args, **kwargs)):
    import build
build.SITE = Path(output)
build.main()
"""
        with tempfile.TemporaryDirectory() as folder:
            site = Path(folder)
            built = subprocess.run([sys.executable, '-c', program, str(SOURCE), folder, config],
                                   cwd=SITE, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)

            def verify(read):
                for path, digest in baseline['sha256'].items():
                    data = read(site / path)
                    if path.endswith('.html'):
                        data = archived_footer(data)
                    self.assertEqual(sha256(data).hexdigest(), digest, path)

            read = Path.read_bytes
            wrong = site / 'support/index.html'
            with patch.object(Path, 'read_bytes', lambda p: read(p) + b'\n' if p == wrong else read(p)):
                with self.assertRaisesRegex(AssertionError, 'support/index.html'):
                    verify(Path.read_bytes)
            verify(Path.read_bytes)


if __name__ == '__main__':
    unittest.main()
