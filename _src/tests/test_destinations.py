"""Astra 1188. Derive intent from the pre-pivot pages, independently of the TSV."""
import csv
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import re
import subprocess
import sys
import unittest
from unittest.mock import patch

SITE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(SITE / '_build'), str(SITE / '_src')]
import check_old_urls_1220 as recovery
import old_urls

COUNT = '/guides/how-many-bets-are-you-actually-making/'
LIVE = '/guides/how-much-of-your-bankroll-should-be-live/'
FEES = '/guides/kalshi-vs-polymarket-arbitrage-after-fees/'


class DestinationTests(unittest.TestCase):
    def setUp(self):
        with (SITE / '_build/old_url_destinations.tsv').open() as stream:
            self.rows = list(csv.DictReader(stream, delimiter='\t'))

    def test_no_homepage_substitutes(self):
        self.assertEqual([row['old_url'] for row in self.rows
                          if row['destination'] == recovery.ORIGIN + '/'], [])

    def test_six_unexplained_home_moves_are_rejected(self):
        for row in self.rows[:6]:
            row.update(destination=recovery.ORIGIN + '/', why='   ')
        with self.assertRaisesRegex(ValueError, '6 unexplained homepage'):
            old_urls.validate_destinations(self.rows)

    def test_restore_articles_and_keep_original_internal_aliases(self):
        dates = recovery.sitemap_dates()
        restored = internal = external = 0
        for row in self.rows:
            path = row['old_url'].removeprefix(recovery.ORIGIN)
            original = subprocess.check_output(['git', 'show', '272aa076:' + path[1:] + 'index.html'], cwd=SITE, text=True)
            with self.subTest(path=path):
                head = recovery.PageHead(recovery.public_file(path).read_text())
                if 'http-equiv="refresh"' not in original:
                    restored += 1
                    self.assertEqual(head.refresh, [])
                    self.assertEqual(row['destination'], row['old_url'])
                    self.assertEqual(head.canonicals, [row['old_url']])
                    self.assertEqual(dates.get(row['old_url']), '2026-12-20')
                    self.assertGreater(len(' '.join(head.main_text)), 200)
                else:
                    if path.startswith('/go/'):
                        external += 1
                        target = '/sportsbooks/#operator-' + path.split('/')[2]
                    else:
                        internal += 1
                        target = re.search('url=([^"]+)', original)[1]
                    self.assertEqual(head.links, [target])
                    self.assertEqual(head.refresh, ['0; url=' + target])
                    self.assertEqual(head.canonicals, [recovery.ORIGIN + target.split('#')[0]])
        self.assertEqual((restored, internal, external), (118, 33, 23))

    def test_direct_help(self):
        source = (SITE / 'responsible-gambling/index.html').read_text()
        for detail in ('tel:+18006973738', 'sms:+18006973738', '1-800-MY-RESET', 'self-exclusion'):
            self.assertIn(detail, source)

    def destination(self, path):
        head = recovery.PageHead(recovery.public_file(path).read_text())
        if head.refresh:
            target, = head.links
            return recovery.public_file(target)
        return recovery.public_file(path)

    def test_twelve_observations_at_destination(self):
        # d7603595:guides/how-many-bets-are-you-actually-making/index.html:55-68
        page = recovery.PageHead(self.destination(COUNT).read_text())
        text = ' '.join(page.main_text)
        self.assertIn('n / (1 + (n − 1) × r)', text)
        for r in (0.15, 0.45):
            self.assertIn(f'{r:.0%}', text)
            self.assertIn(f'{12 / (1 + 11 * r):.2f}', text)
        self.assertIn('/calculators/effective-bets/', page.links)

    def test_historical_exposure_at_destination(self):
        # d7603595:guides/how-much-of-your-bankroll-should-be-live/index.html:55-71
        text = ' '.join(recovery.PageHead(self.destination(LIVE).read_text()).main_text)
        for detail in ('single entry', 'total outstanding exposure', '17 October 2026',
                       '20,000', '5%', '1,000.00', '25%', '5,000', 'eleven correlated', '409.96'):
            self.assertIn(detail, text)

    def test_original_pair_after_both_fees(self):
        # 272aa076:guides/kalshi-vs-polymarket-arbitrage-after-fees/index.html:70-78
        text = ' '.join(recovery.PageHead(self.destination(FEES).read_text()).main_text)
        gap = 100 * (100 - 47 - 50)
        self.assertIn('47 cents on Kalshi', text)
        self.assertIn('50 cents on Polymarket US', text)
        for detail in ('100 pairs', f'${gap / 100:.2f}', '$1.75', '$1.74',
                       f'${(175 + 174 - gap) / 100:.2f} loss'):
            self.assertIn(detail, text)
        self.assertNotIn('48.73', text)

    def check_substitutions(self, replacements):
        read = Path.read_text

        def substitute(page, *args, **kwargs):
            if page in replacements:
                return replacements[page]
            return read(page, *args, **kwargs)

        with patch.object(Path, 'read_text', substitute), redirect_stdout(StringIO()):
            return recovery.check_moves(recovery.deleted_pages(), recovery.sitemap_dates())

    def test_recovery_rejects_pre_fix_answers_even_with_valid_routes(self):
        # Replay Astra 1244 against the checker, independent of the generator.
        before = {}
        for page in {self.destination(path) for path in (COUNT, LIVE, FEES)}:
            before[page] = subprocess.check_output(
                ['git', 'show', '11fedf59:' + str(page.relative_to(SITE))], cwd=SITE, text=True)
        problems = self.check_substitutions(before)
        for path in (COUNT, LIVE, FEES):
            with self.subTest(path=path):
                self.assertTrue(any(path in error for error in problems), problems)

    def test_recovery_detects_individual_answer_changes(self):
        for path, detail, wrong in ((COUNT, '2.02', '12.02'), (LIVE, '409.96', '490.96'),
                                    (LIVE, '5% cap', '25% cap'),
                                    (FEES, '$1.74', '$1.73'), (FEES, '$0.49 loss', '$0.49 gain')):
            with self.subTest(path=path, detail=detail):
                page = self.destination(path)
                source = page.read_text()
                changed = source.replace(detail, wrong, 1)
                self.assertNotEqual(source, changed)
                problems = self.check_substitutions({page: changed})
                self.assertEqual(len(problems), 1, problems)
                self.assertIn(path, problems[0])

    def test_nj_directory(self):
        text = ' '.join(recovery.PageHead((SITE / 'sportsbooks/nj/index.html').read_text()).main_text)
        for detail in ('New Jersey Division of Gaming Enforcement', '2026-09-24', '13', 'Borgata', 'FanDuel', 'Kalshi'):
            self.assertIn(detail, text)

    def test_kelly_worked_example_and_calculator(self):
        source = (SITE / 'calculators/kelly/index.html').read_text()
        for detail in ('Kelly', '<form', '57.34', '21.79%', '500.00'):
            self.assertIn(detail, source)

    def test_state_headcounts_and_archived_record(self):
        for path, item in recovery.archive.STATES.items():
            with self.subTest(state=path):
                source = recovery.public_file(path).read_text()
                original = subprocess.check_output(['git', 'show', '272aa076:' + path[1:] + 'index.html'],
                                                   cwd=SITE, text=True)
                count = int(re.search(r'class="lede">(\d+) licensed online', original)[1])
                self.assertIn(f'listed {count} online operator', source)
                self.assertIn(item['regulator'], source)
                self.assertIn('Local record', source)
                self.assertIn(item['state'], source)
                self.assertEqual(len(set(item['operators'])), len(item['operators']))

    def test_historical_dates_are_from_the_original_pages(self):
        import json
        original = json.loads(subprocess.check_output(['git', 'show', '272aa076:_build/page_dates.json'], cwd=SITE))
        for rel in recovery.RESTORED:
            self.assertIn(f'Original page <time datetime="{original[rel]["date"]}"', (SITE / rel).read_text(), rel)

    def test_registered_paths_do_not_exempt_visible_copy(self):
        import check
        for text in ('odds', 'betting', 'sportsbook', 'props', 'gambling', 'bonus'):
            sample = f'<a href="/sportsbooks/">{text}</a>'
            # _src/check.py deliberately matches the stem "gambl" (also covers gambling).
            matches = check.BANNED.findall(text)
            self.assertTrue(matches)
            self.assertEqual(check.BANNED.findall(check.scan_archive_fields('sportsbooks/index.html', sample)), matches)

    def test_calculations_against_worked_examples(self):
        # Exercise the values in public markup, including rounding and input order.
        import json
        expected = {
            'split': '37.35', 'qualify': '120.97', 'credit': '606.06', 'threshold': '52.38%',
            'closing': '7.56%', 'match': 'Remaining value 0.00', 'three': '290.03', 'effective': '2.02',
            'mean': '45.45%', 'balance': '-30.00', 'margin': '4.55%', 'kelly': '21.79%',
            'cost': '397.10', 'window': '10.53%', 'refund': '375.00', 'normalize': '57.34%',
            'convert': '1.909', 'product': '12.28', 'entry': '55.03%', 'poisson': '22.25%',
            'contract': '48.75%', 'increase': '250.00', 'groups': '16.12', 'football': '59.74%', 'totals': '9.19%',
        }
        cases = {}
        for page in (SITE / 'calculators').glob('*/index.html'):
            source = page.read_text()
            method, = re.findall(r'<form data-method="(\w+)"', source)
            self.assertNotIn('<form data-method="' + method + '" hidden', source)
            self.assertIn('src="/calculators/statistics.js"', source)
            cases[method] = [float(x) for x in re.findall(r'<input [^>]*value="([^"]+)"', source)]
        self.assertEqual(set(cases), set(expected))
        js = (SITE / 'calculators/statistics.js').read_text()
        output = subprocess.check_output(['node', '-'], text=True, input=js + """
const assert = require("node:assert/strict");
assert.match(calculate("kelly", [2.2,57.34,10000,25,5]), /500.00/);
assert.match(calculate("kelly", [2,40,1000,50,10]), /Amount 0.00/);
assert.throws(() => calculate("kelly", [1,90,1000,25,5]), RangeError);
assert.throws(() => calculate("poisson", [1,NaN]), RangeError);
assert.throws(() => calculate("football", [9]), RangeError);
assert.match(calculate("football", [7]), /74.14%/);
const cases = """ + json.dumps(cases) + """;
console.log(JSON.stringify(Object.keys(cases).map(key => calculate(key, cases[key]))));
""")
        for method, answer in zip(cases, json.loads(output)):
            self.assertIn(expected[method], answer, method)

    def test_operator_directory_includes_grouped_states_from_old_shortcuts(self):
        import json
        source = recovery.public_file('/sportsbooks/').read_text()
        for rel in recovery.deleted_pages():
            if not rel.startswith('go/'):
                continue
            key = rel.split('/')[1]
            original = subprocess.check_output(['git', 'show', '272aa076:' + rel], cwd=SITE, text=True)
            codes = json.loads(re.search(r'"l":(\[.*?\])', original)[1])
            section = source.split(f'id="operator-{key}">')[1].split('</section>')[0]
            with self.subTest(provider=key):
                self.assertEqual(sorted(re.findall('data-state="([A-Z]{2})"', section)), sorted(codes))

    def test_welcome_offer_history_preserves_each_states_sample(self):
        from collections import Counter
        original = subprocess.check_output(['git', 'show', '272aa076:offers/index.html'], cwd=SITE, text=True)
        coverage = Counter(state for group in re.findall('data-states="([A-Z ]+)"', original)
                           for state in group.split())
        self.assertEqual(coverage['NJ'], 11)
        self.assertEqual(coverage['MI'], 14)
        source = recovery.public_file('/offers/').read_text()
        for state, count in coverage.items():
            self.assertIn(f'data-region="{state}"', source)
            section = source.split(f'data-region="{state}">')[1].split('</details>')[0]
            self.assertEqual(section.count('<li>'), count, state)
