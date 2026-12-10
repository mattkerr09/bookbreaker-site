"""Check both team counts against a plain recount and exercise broken copies in memory."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from itertools import product
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import check as site_check
import stats
import team_checker
from nfl import TEAM_BY_CODE
from page_rules import ANALYTICS_SRC, Document, clean

SITE = Path(__file__).resolve().parents[2]
TEAM_PATH = '/nfl-team-points-checker/'
TEAM_FOLDER = SITE / TEAM_PATH.strip('/')


def reference(team, stat, threshold, window):
    """Count with direct comparisons and scan each past run in date order."""
    def rate_band(hits, n):
        pct = 100 * hits / n
        if pct < 40:
            return 'Under 40%'
        if pct < 60:
            return '40 to 59%'
        if pct < 70:
            return '60 to 69%'
        if pct < 80:
            return '70 to 79%'
        return '80% and over'

    marks = []
    for _, scored, allowed, _, _ in team['g']:
        marks.append(scored >= threshold if stat == 'scored' else allowed <= threshold)
    recent = marks[-window:]
    k, n = recent.count(True), len(recent)
    band = rate_band(k, n)
    start, later = 0, []
    while start + n < len(marks):
        end = start + n
        if rate_band(marks[start:end].count(True), n) == band:
            later.extend(marks[end:end + 5])
            start += 5
        else:
            start += 1
    return k, n, band, recent, len(later), later.count(True) if len(later) >= 15 else None


def cases(teams):
    for code, team in teams.items():
        for stat, col in (('scored', 1), ('allowed', 2)):
            mark = team['g'][-1][col]
            thresholds = (0 if mark else 1, mark, max(60, mark + 1))
            for threshold, window in product(thresholds, (5, 10)):
                yield code, stat, threshold, window


def node_run(program, script, data, **payload):
    return subprocess.run(['node', '-e', program], input=json.dumps(dict(script=script, data=data, **payload)),
                          capture_output=True, text=True)


def example_labels(team, stat, threshold, window, result):
    later = result['later']
    return {'title': f"{team['n']}, last {window}",
            'mark': f'{stat.capitalize()} {threshold} points or {"more" if stat == "scored" else "fewer"}',
            'count': f"{result['k']} of {result['n']}",
            'range': f"Wilson 95% range {result['lo']}% to {result['hi']}%.",
            'band': f"{result['band']} band",
            'later-count': f"{later['k']} of {later['n']}" if later else 'Too few past spots to tell',
            'later-range': f"Wilson 95% range {later['lo']}% to {later['hi']}%." if later else
            f"{result['later_count']} later games. This check needs {stats.MIN_FUTURE}."}


class TeamCheckerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = team_checker.team_data()
        cls.teams = cls.data['teams']

    def test_played_team_games_are_complete_ordered_and_reciprocal(self):
        prior, current = stats.season_scores(), stats.current_season_scores()

        def verify():
            self.assertEqual(len(self.teams), 32)
            self.assertEqual(set(self.teams), set(TEAM_BY_CODE))
            for code, team in self.teams.items():
                self.assertEqual(team['n'], TEAM_BY_CODE[code]['name'])
                games = team['g']
                dates = [g[0] for g in games]
                self.assertEqual(dates, sorted(set(dates)), 'date order')
                for day, scored, allowed, side, opponent in games:
                    self.assertTrue(type(scored) is int and scored >= 0, 'missing score')
                    self.assertTrue(type(allowed) is int and allowed >= 0, 'missing score')
                    self.assertIn(side, ('H', 'A'))
                    other_side = 'A' if side == 'H' else 'H'
                    self.assertIn([day, allowed, scored, other_side, code], self.teams[opponent]['g'], 'reciprocal score')
                self.assertEqual(len(prior[code]), 17)
                self.assertTrue(current[code])
                expected = [[g['date'], g['points'], g['allowed'], {'home': 'H', 'away': 'A'}[g['site']], g['opponent']]
                            for g in prior[code] + current[code]]
                self.assertEqual(games, expected, 'played games')

        team = self.teams['DET']
        first, second, *rest = team['g']
        breaks = {'date order': [second, first, *rest],
                  'missing score': [[first[0], None, *first[2:]], second, *rest],
                  'reciprocal score': [[first[0], first[1] + 1, *first[2:]], second, *rest],
                  'played games': [second, *rest]}
        for failure, games in breaks.items():
            with self.subTest(failure=failure), patch.dict(team, g=games):
                with self.assertRaisesRegex(AssertionError, failure):
                    verify()
        verify()

    def test_compact_json_is_under_60_kb(self):
        def verify():
            packed = json.dumps(self.data, separators=(',', ':')).encode('utf-8')
            self.assertLess(len(packed), 60_000, 'JSON size')

        with patch.dict(self.teams['DET'], n='D' * 60_000):
            with self.assertRaisesRegex(AssertionError, 'JSON size'):
                verify()
        verify()

    def test_python_matches_plain_inclusive_recount(self):
        def verify():
            for code, stat, threshold, window in cases(self.teams):
                team = self.teams[code]
                answer = team_checker.check(team, stat, threshold, window)
                later_k = answer['later']['k'] if answer['later'] else None
                got = answer['k'], answer['n'], answer['band'], answer['bars'], answer['later_count'], later_k
                self.assertEqual(got, reference(team, stat, threshold, window), (code, stat, threshold, window))

        original = team_checker.check

        def broken(team, stat, threshold, window):
            return original(team, stat, threshold - int(stat == 'allowed'), window)

        with patch.object(team_checker, 'check', side_effect=broken):
            with self.assertRaisesRegex(AssertionError, 'allowed'):
                verify()
        verify()

    @unittest.skipUnless(shutil.which('node'), 'node is not installed')
    def test_node_matches_python_for_both_stats_and_windows(self):
        program = r"""
const fs = require('node:fs');
const vm = require('node:vm');
const {script, data, cases} = JSON.parse(fs.readFileSync(0, 'utf8'));
const context = {module: {exports: {}}};
vm.runInNewContext(script, context);
const {check, rangeText} = context.module.exports;
console.log(JSON.stringify(cases.map(([code, stat, threshold, window]) => {
  const result = check(data.teams[code], stat, threshold, window, data);
  return [result, rangeText(result), result.later ? rangeText(result.later) : null];
})));
"""
        sampled = list(cases(self.teams))
        self.assertGreaterEqual(len(sampled), 200)

        def verify(script):
            run = node_run(program, script, self.data, cases=sampled)
            self.assertEqual(run.returncode, 0, run.stderr)
            answers = json.loads(run.stdout)
            self.assertEqual(len(answers), len(sampled))
            for (code, stat, threshold, window), got in zip(sampled, answers):
                expected = team_checker.check(self.teams[code], stat, threshold, window)
                later = expected['later']
                recent_range = f"{expected['lo']}% to {expected['hi']}%"
                later_range = f"{later['lo']}% to {later['hi']}%" if later else None
                self.assertEqual(got, [expected, recent_range, later_range], f'browser recount: {code} {stat} {threshold} {window}')
            self.assertEqual({a[0]['later'] is None for a in answers}, {True, False})

        script = team_checker.SCRIPT
        broken = script.replace('d += data.horizon;', 'd += data.horizon + 1;')
        self.assertNotEqual(broken, script)
        with self.assertRaisesRegex(AssertionError, 'browser recount'):
            verify(broken)
        verify(script)

    @unittest.skipUnless(shutil.which('node'), 'node is not installed')
    def test_form_preserves_example_on_failure_and_retries_on_submit(self):
        program = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {script, data, url, expected} = JSON.parse(fs.readFileSync(0, 'utf8'));
const wait = () => new Promise(resolve => setImmediate(resolve));
const requests = [];
const element = (init = {}) => ({
  children: [], attrs: {}, className: '', textContent: '',
  set innerHTML(value) { throw new Error('Use textContent'); },
  appendChild(node) { this.children.push(node); },
  replaceChildren() { this.children = []; },
  setAttribute(name, value) { this.attrs[name] = value; },
  ...init,
});
const fieldset = {disabled: true}, events = {};
const form = {
  querySelector: name => name === 'fieldset' ? fieldset : null,
  addEventListener(name, fn) { events[name] = fn; },
  reportValidity: () => true,
};
const nodes = {
  form, '[role="status"]': element(), '#team-code': {value: 'SEA'}, '#team-stat': {value: 'allowed'},
  '#team-mark': {valueAsNumber: 21}, '#team-window': {value: '5'}, caption: element(),
  '.scroll': element(), tbody: element(),
};
['title', 'mark', 'count', 'range', 'band', 'later-count', 'later-range', 'bars'].forEach(name => {
  nodes['[data-' + name + ']'] = element({textContent: 'Static example'});
});
const root = {querySelector: name => nodes[name], dataset: {source: url}};
vm.runInNewContext(script, {
  document: {getElementById: id => id === 'team-checker' ? root : null, createElement: () => element()},
  fetch(path) {
    requests.push(path);
    return Promise.resolve({ok: requests.length > 1, json: () => Promise.resolve(data)});
  },
});
let submits = 0;
const submit = () => events.submit({preventDefault() { submits++; }});
(async () => {
  assert.equal(fieldset.disabled, false, 'form enabled');
  assert.deepEqual(requests, []);
  submit();
  submit();
  await wait();
  assert.deepEqual(requests, [url]);
  assert.match(nodes['[role="status"]'].textContent, /Press Check to try again/);
  assert.equal(nodes['[data-count]'].textContent, 'Static example');
  submit();
  await wait();
  assert.deepEqual(requests, [url, url]);
  assert.equal(nodes['[role="status"]'].textContent, '');
  Object.entries(expected).forEach(([name, text]) => assert.equal(nodes['[data-' + name + ']'].textContent, text));
  assert.equal(nodes.tbody.children.length, 5);
  assert.equal(nodes['[data-bars]'].children.filter(bar => bar.className === 'y').length,
    Number(expected.count.split(' ')[0]));
  assert.equal(nodes.tbody.children[0].children[0].textContent, data.teams.SEA.g.slice(-5)[0][0]);
  nodes['#team-window'].value = '10';
  submit();
  assert.equal(nodes.tbody.children.length, 10);
  assert.deepEqual(requests, [url, url]);
  assert.equal(submits, 4);
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        body = Document(team_checker.checker_body(self.data, 'SEA', 'allowed', 21, 5)).root
        expected = {name: clean(body.all(attr=f'data-{name}')[0].text())
                    for name in ('title', 'mark', 'count', 'range', 'band', 'later-count', 'later-range')}
        url = body.all(attr='data-source')[0].attrs['data-source']
        script = team_checker.SCRIPT
        broken = script.replace("querySelector('fieldset').disabled = false", "querySelector('fieldset').disabled = true")
        self.assertNotEqual(broken, script)
        run = node_run(program, broken, self.data, url=url, expected=expected)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn('form enabled', run.stderr)
        run = node_run(program, script, self.data, url=url, expected=expected)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_bodies_render_check_results_and_one_past_games_sentence(self):
        sentence = 'The checker describes past games and does not say what comes next.'

        def verify(markup, code, stat, threshold, window, full):
            body = Document(markup).root
            team = self.teams[code]
            result = team_checker.check(team, stat, threshold, window)
            expected = example_labels(team, stat, threshold, window, result)
            for name, text in expected.items():
                self.assertEqual([clean(n.text()) for n in body.all(attr=f'data-{name}')], [text], f'example {name}')
            bars = body.all(attr='data-bars')[0]
            self.assertEqual([i.attrs.get('class') == 'y' for i in bars.all('i')], result['bars'])
            self.assertEqual(clean(body.text()).count(sentence), int(full), 'past games sentence')
            if full:
                self.assertEqual(body.all('h1')[0].text(), 'NFL team points checker')
                self.assertEqual([time.attrs.get('datetime') for time in body.all('time')],
                                 [stats.NFL_READ, stats.NFL_READ_2026])
                self.assertIn('CC BY 4.0', body.text())
                self.assertEqual(len(body.all('tbody')[0].all('tr')), result['n'])
                self.assertEqual(body.all(attr='aria-live')[0].attrs['aria-live'], 'polite')

        for code, stat, threshold, window in (('DET', 'scored', 24, 10), ('SEA', 'allowed', 21, 5), ('BUF', 'scored', 30, 5)):
            compact = team_checker.compact_body(self.teams[code], stat, threshold, window)
            with self.assertRaisesRegex(AssertionError, 'example count'):
                verify(compact.replace('data-count>', 'data-count>0 of 0 '), code, stat, threshold, window, False)
            verify(compact, code, stat, threshold, window, False)
            full = team_checker.checker_body(self.data, code, stat, threshold, window)
            with self.assertRaisesRegex(AssertionError, 'past games sentence'):
                verify(full.replace(sentence, ''), code, stat, threshold, window, True)
            verify(full, code, stat, threshold, window, True)

    def test_page_and_script_pass_the_site_word_and_link_checks(self):
        def verify(source):
            visible = site_check.RECORDED_NAMES.sub('', site_check.DOMAIN.sub('', source))
            self.assertEqual(site_check.BANNED.findall(visible), [], 'site word check')
            self.assertNotIn('\u2013', source)
            self.assertNotIn('\u2014', source)

        full = team_checker.checker_body(self.data)
        compact = team_checker.compact_body(self.teams['DET'], 'scored', 24, 10)
        for source in (full, compact, team_checker.SCRIPT):
            with self.assertRaisesRegex(AssertionError, 'site word check'):
                verify(source + '\nodds')
            verify(source)
        def verify_links(markup):
            hosts = {urlsplit(a.attrs['href']).hostname for a in Document(markup).root.all('a')}
            self.assertLessEqual(hosts, site_check.allowed_hosts(), 'site link check')

        with self.assertRaisesRegex(AssertionError, 'site link check'):
            verify_links(full + '<a href="https://example.invalid/">Source</a>')
        verify_links(full)


class PublishedTeamCheckerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = (TEAM_FOLDER / 'index.html').read_text()
        cls.player_page = (SITE / 'streak-checker/index.html').read_text()

    def assert_mutation_rejected(self, verify, source, broken):
        self.assertNotEqual(source, broken)
        with self.assertRaises(AssertionError):
            verify(broken)
        verify(source)

    def test_published_assets_match_the_team_module(self):
        data = (TEAM_FOLDER / 'nfl.json').read_text()
        script = (TEAM_FOLDER / 'checker.js').read_text()
        expected = team_checker.team_data()

        def verify_data(source):
            self.assertEqual(json.loads(source), expected)

        def verify_script(source):
            self.assertEqual(source, team_checker.SCRIPT)

        broken = json.loads(data)
        broken['teams']['DET']['g'][-1][1] += 1
        self.assert_mutation_rejected(verify_data, data, json.dumps(broken))
        self.assert_mutation_rejected(verify_script, script, script + '\n')

    def test_example_matches_the_selected_inputs(self):
        teams = team_checker.team_data()['teams']

        def verify(source):
            root = Document(source).root
            code, stat, window = [n.attrs['value'] for n in root.all('option', 'selected')]
            team = teams[code]
            threshold = int(root.all('input')[0].attrs['value'])
            window = int(window)
            result = team_checker.check(team, stat, threshold, window)
            expected = example_labels(team, stat, threshold, window, result)
            for name, text in expected.items():
                self.assertEqual([clean(n.text()) for n in root.all(attr=f'data-{name}')], [text], name)
            bars, = root.all(attr='data-bars')
            self.assertEqual([i.attrs.get('class') == 'y' for i in bars.all('i')], result['bars'])
            self.assertEqual(len(root.all('tbody')[0].all('tr')), result['n'])
            self.assertIn('disabled', root.all('fieldset')[0].attrs)

        self.assert_mutation_rejected(verify, self.page, self.page.replace('data-count>', 'data-count>0 of 0 ', 1))

    def test_head_breadcrumb_and_footer_match_the_site(self):
        url = site_check.build.ORIGIN + TEAM_PATH
        player_footer = self.player_page.split('<footer>', 1)[1].split('</footer>', 1)[0]

        def verify(source):
            root = Document(source).root
            self.assertEqual([clean(n.text()) for n in root.all('h1')], [team_checker.TITLE])
            titles = [clean(n.text()) for n in root.all('title')]
            self.assertEqual(len(titles), 1)
            self.assertLess(len(titles[0]), 60)
            self.assertEqual(titles, [team_checker.TITLE])
            descriptions = [n.attrs['content'] for n in root.all('meta') if n.attrs.get('name') == 'description']
            self.assertEqual(len(descriptions), 1)
            self.assertLess(len(descriptions[0]), 155)
            self.assertEqual(descriptions, [team_checker.DESCRIPTION])
            canonicals = [n.attrs['href'] for n in root.all('link') if n.attrs.get('rel') == 'canonical']
            self.assertEqual(canonicals, [url])
            breadcrumbs = [json.loads(n.text()) for n in root.all('script')
                           if n.attrs.get('type') == 'application/ld+json']
            self.assertEqual([schema['@type'] for schema in breadcrumbs], ['BreadcrumbList'])
            self.assertEqual([item['item'] for item in breadcrumbs[0]['itemListElement']],
                             [site_check.build.ORIGIN + '/', site_check.build.ORIGIN + '/nfl-team-scoring/', url])
            self.assertIn(f'<footer>{player_footer}</footer>', source)

        for original, broken in (
                ('<h1>', '<h1>Wrong '),
                (f'<title>{team_checker.TITLE}', '<title>' + 'x' * 60),
                (f'name="description" content="{team_checker.DESCRIPTION}', 'name="description" content="' + 'x' * 155),
                (f'rel="canonical" href="{url}', 'rel="canonical" href="https://example.invalid/'),
                ('BreadcrumbList', 'WrongType'),
                ('<footer>', '<footer><p>Different footer</p>')):
            with self.subTest(original=original):
                self.assert_mutation_rejected(verify, self.page, self.page.replace(original, broken, 1))

    def test_script_and_data_requests_stay_on_the_site(self):
        def verify(source):
            root = Document(source).root
            self.assertFalse(root.all('base'))
            # The site's own visit counter is the one script from another host, as on every page; the tool's script and data stay on the site.
            counter = ANALYTICS_SRC
            self.assertEqual([n.attrs['src'] for n in root.all('script', 'src')],
                             ['/home.js', counter, TEAM_PATH + 'checker.js'])
            self.assertEqual([n.attrs['data-source'] for n in root.all(attr='data-source')], [TEAM_PATH + 'nfl.json'])
            self.assertFalse([n for n in root.all('link') if n.attrs.get('as') in ('script', 'fetch')])

        for asset in ('checker.js', 'nfl.json'):
            with self.subTest(asset=asset):
                path = TEAM_PATH + asset
                self.assert_mutation_rejected(verify, self.page, self.page.replace(path, 'https://example.invalid' + path))

    def test_counts_describe_past_games_once(self):
        sentence = 'The checker describes past games and does not say what comes next.'

        def verify(source):
            self.assertEqual(clean(Document(source).root.all('main')[0].text()).count(sentence), 1)

        self.assert_mutation_rejected(verify, self.page, self.page.replace(sentence, sentence + ' ' + sentence))

    def test_index_and_player_tool_link_to_the_team_checker_once(self):
        def verify(source):
            links = [a for a in Document(source).root.all('a') if a.attrs.get('href') == TEAM_PATH]
            self.assertEqual([clean(a.text()) for a in links], ['NFL team points checker'])

        for source in ((SITE / 'nfl-team-scoring/index.html').read_text(), self.player_page):
            self.assert_mutation_rejected(verify, source, source.replace(f'href="{TEAM_PATH}"', 'href="/"', 1))


if __name__ == '__main__':
    unittest.main()
