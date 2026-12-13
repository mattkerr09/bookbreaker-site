"""The streak checker: its data matches the player pages, and its browser script matches an independent recount."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
SITE = SOURCE.parent
sys.path.insert(0, str(SOURCE))

import checker  # noqa: E402
from nfl_players import player_reports  # noqa: E402
from pages import PLAYER_PAGES  # noqa: E402


def reference(values, t, window):
    """Written apart from checker.SCRIPT: band by integer percent, spots from the trailing window, 5 later games each."""
    window = min(window, len(values))
    def band_of(k, n):
        pct = 100 * k / n
        return 0 if pct < 40 else 1 if pct < 60 else 2 if pct < 70 else 3 if pct < 80 else 4
    k = sum(v >= t for v in values[-window:])
    target = band_of(k, window)
    x = y = spots = 0
    d = window - 1
    while d < len(values):
        if band_of(sum(v >= t for v in values[d - window + 1:d + 1]), window) == target:
            later = values[d + 1:d + 6]
            spots += bool(later)
            x += sum(v >= t for v in later)
            y += len(later)
            d += 5
        else:
            d += 1
    return {'k': k, 'n': window, 'band': target, 'x': x, 'y': y, 'spots': spots, 'tooFew': y < 15}


class CheckerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((SITE / 'streak-checker' / 'nfl.json').read_text())
        cls.by_name = {}
        for p in cls.data['players']:
            cls.by_name.setdefault(p['n'], []).append(p)

    def test_published_data_is_the_built_data(self):
        self.assertEqual(self.data, json.loads(json.dumps(checker.checker_data())))
        self.assertEqual((SITE / 'streak-checker' / 'checker.js').read_text(), checker.SCRIPT)

    def test_every_player_page_log_matches_the_checker_data(self):
        reports = player_reports()
        for p in PLAYER_PAGES:
            r = reports[p['player_id']]
            matches = [c for c in self.by_name.get(p['name'], []) if c['s'] == p['stat'].replace('_', ' ')]
            self.assertTrue(matches, p['name'])
            values = [g[2] for g in matches[0]['g']]
            # The 2025 season and the 2026 games sit inside the checker's log in the same order.
            season = r['scores'] + [g['yards'] for g in r['now']]
            text = ','.join(map(str, values))
            self.assertIn(','.join(map(str, season)), text, p['name'])

    def test_shape_and_rules(self):
        self.assertGreater(len(self.data['players']), 600)
        for p in self.data['players']:
            self.assertGreaterEqual(len(p['g']), checker.MIN_GAMES)
            self.assertEqual(p['g'], sorted(p['g']))
            self.assertTrue(all(0 <= g[1] < len(self.data['teams']) and isinstance(g[2], int) for g in p['g']))
            self.assertIn(p['p'], ('QB', 'RB', 'WR', 'TE'))
            self.assertEqual(p['m'] % 5, 0)

    @unittest.skipUnless(shutil.which('node'), 'node is not installed')
    def test_browser_script_matches_independent_recount(self):
        cases = []
        for i, p in enumerate(self.data['players'][::7]):
            for t in (p['m'], p['m'] + 15, max(0, p['m'] - 20)):
                for window in (5, 10):
                    cases.append((self.data['players'].index(p), t, window))
        program = ("const c = require(process.argv[1]); const d = require(process.argv[2]);"
                   "const cases = JSON.parse(process.argv[3]);"
                   "console.log(JSON.stringify(cases.map(([i, t, w]) => c.check(d.players[i], t, w))));")
        result = subprocess.run(['node', '-e', program, str(SITE / 'streak-checker' / 'checker.js'),
                                 str(SITE / 'streak-checker' / 'nfl.json'), json.dumps(cases)],
                                capture_output=True, text=True, check=True)
        got = json.loads(result.stdout)
        self.assertGreater(len(cases), 500)
        for (i, t, window), answer in zip(cases, got):
            player = self.data['players'][i]
            values = [g[2] for g in player['g']]
            self.assertEqual(answer, reference(values, t, window), (player['n'], t, window))
            built = checker.check(player, t, window)
            self.assertEqual((built['k'], built['n'], built['later_count']), (answer['k'], answer['n'], answer['y']))
            self.assertEqual(built['later'] is None, answer['tooFew'])
            if built['later']:
                self.assertEqual(built['later']['k'], answer['x'])
        self.assertTrue(any(not a['tooFew'] for a in got) and any(a['tooFew'] for a in got))

    @unittest.skipUnless(shutil.which('node'), 'node is not installed')
    def test_full_checker_retries_without_replacing_the_player(self):
        self.check_full_retry('http')

    @unittest.skipUnless(shutil.which('node'), 'node is not installed')
    def test_full_checker_retries_an_empty_player_list(self):
        self.check_full_retry('empty')

    def check_full_retry(self, failure):
        program = r"""
const assert = require('node:assert/strict');
const data = require(process.argv[1]);
const wait = () => new Promise(resolve => setImmediate(resolve));
const control = (value = '') => ({
  value, dataset: {}, events: {},
  addEventListener(name, fn) { this.events[name] = fn; },
  focus() { document.activeElement = this; },
  remove() { this.removed = true; },
});
const empty = process.argv[3] === 'empty';
let attempts = 0, retry;
const who = control(), line = control('250'), win = control('5'), result = {};
const status = {after(button) { assert.ok(!retry); retry = button; }};
const form = control();
form.querySelector = () => ({});
const root = {querySelector: name => ({
  form, '#who': who, '#line': line, '#win': win, '#result': result, '.checker-status': status,
})[name]};
const document = {getElementById: () => root, createElement: tag => {
  assert.equal(tag, 'button');
  return control();
}};
const fetch = async url => {
  assert.equal(url, '/streak-checker/nfl.json');
  attempts++;
  if (empty && attempts === 1) return {ok: true, json: async () => ({...data, players: []})};
  return {ok: empty || attempts > 2, json: async () => data};
};
const source = require('node:fs').readFileSync(process.argv[2], 'utf8');
require('node:vm').runInNewContext(source, {window: {}, document, fetch});
(async () => {
  await wait();
  assert.match(status.textContent, /Could not load players/);
  assert.equal(retry.textContent, 'Try again');
  retry.events.click();
  retry.events.click();
  await wait();
  assert.equal(attempts, 2);
  if (empty) {
    assert.ok(retry.removed);
    assert.match(status.textContent, /players loaded/);
    assert.match(result.innerHTML, /Justin Jefferson/);
    assert.match(result.innerHTML, /last 5 games/);
    return;
  }
  assert.match(status.textContent, /Could not load players/);
  retry.events.click();
  who.value = 'Josh Allen';
  line.events.input();
  retry.focus();
  await wait();
  assert.equal(attempts, 3);
  assert.ok(retry.removed);
  assert.equal(document.activeElement, who);
  assert.match(result.innerHTML, /Josh Allen, 250\+ passing yards/);
  assert.match(result.innerHTML, /last 5 games/);
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        result = subprocess.run(['node', '-e', program, str(SITE / 'streak-checker/nfl.json'),
                                 str(SITE / 'streak-checker/checker.js'), failure], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which('node'), 'node is not installed')
    def test_yardage_validation_and_retry_in_both_modes(self):
        program = r"""
const assert = require('node:assert/strict');
const source = require('node:fs').readFileSync(process.argv[1], 'utf8');
const wait = () => new Promise(resolve => setImmediate(resolve));
const field = (value = '') => ({
  value, dataset: {}, events: {}, innerHTML: '',
  get valueAsNumber() { return Number(this.value); },
  addEventListener(name, fn) { this.events[name] = fn; },
  remove() { this.removed = true; },
});
async function run(compact) {
  const form = field(), list = field(), status = field(), out = field();
  const who = field('Justin Jefferson'), line = field('60'), win = field('10');
  if (compact) out.innerHTML = 'Previous example';
  let attempts = 0, retry;
  status.after = button => { assert.ok(!retry); retry = button; };
  form.querySelector = name => name === 'datalist' ? list : field();
  const root = {querySelector: name => ({
    form, time: field(), '#who': who, '#line': line, '#win': win, '#result': out, '.checker-status': status,
    '[data-player]': who, '[data-line]': line, '[data-window]': win, '[data-result]': out, '.home-checker-status': status,
  })[name]};
  const window = {};
  const document = {getElementById: () => compact ? null : root, createElement: () => field()};
  const bad = [[9, 0], [9, 0, null], [9, 0, 59.5], [9, 0, '219'], null, [9, 1, 219], [null, 0, 219]];
  const fetch = async url => {
    assert.equal(url, '/streak-checker/nfl.json');
    if (++attempts === 1) return {ok: false, status: 503};
    const games = [0, -3, 79, 44, 33, 58, 74, 86, 74, 219].map((yards, day) => [day, 0, yards]);
    if (attempts <= bad.length + 1) games[9] = bad[attempts - 2];
    return {ok: true, json: async () => ({
      epoch: '2026-01-01', read: '2026-01-10', teams: ['Opponent'],
      players: [{n: 'Justin Jefferson', p: 'WR', t: 'MIN', s: 'receiving yards', m: 60, g: games}],
    })};
  };
  const submit = () => form.events.submit({preventDefault() {}});
  require('node:vm').runInNewContext(source, {window, document, fetch});
  if (compact) {
    window.StreakChecker.mount(root, true);
    submit();
  }
  for (let i = 1; i <= bad.length + 1; i++) {
    await wait();
    assert.equal(attempts, i);
    assert.match(status.textContent, /Could not load players/);
    assert.equal(list.innerHTML, '');
    assert.equal(out.innerHTML, '');
    if (compact) assert.match(status.textContent, /Press Check/);
    else assert.equal(retry.textContent, 'Try again');
    const again = compact ? submit : retry.events.click;
    again();
    again();
  }
  await wait();
  assert.equal(attempts, bad.length + 2);
  assert.doesNotMatch(status.textContent, /Could not load/);
  assert.match(list.innerHTML, /Justin Jefferson/);
  assert.match(out.innerHTML, /Justin Jefferson, 60\+ receiving yards/);
  assert.match(out.innerHTML, />5 of 10</);
  if (!compact) {
    assert.ok(retry.removed);
    for (const yards of [0, -3]) assert.ok(out.innerHTML.includes('<td>' + yards + '</td><td>No</td>'));
    assert.ok(out.innerHTML.includes('<td>219</td><td>Yes</td>'));
  }
  for (const input of ['74.9', '', '   ', '-1', '9007199254740992', '1e309']) {
    line.value = input;
    line.events.input();
    assert.match(compact ? status.textContent : out.innerHTML, /whole number/, input);
    assert.doesNotMatch(out.innerHTML, /receiving yards|of 10/);
  }
  for (const [input, yards, count] of [['1e2', 100, 1], ['0', 0, 9], ['74', 74, 5],
                                       ['9007199254740991', Number.MAX_SAFE_INTEGER, 0]]) {
    line.value = input;
    line.events.input();
    assert.ok(out.innerHTML.includes('Justin Jefferson, ' + yards + '+ receiving yards'), input);
    assert.ok(out.innerHTML.includes('>' + count + ' of 10<'), input);
  }
  submit();
  assert.equal(attempts, bad.length + 2);
}
run(false).then(() => run(true)).catch(error => { console.error(error); process.exitCode = 1; });
"""
        result = subprocess.run(['node', '-e', program, str(SITE / 'streak-checker/checker.js')],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which('node'), 'node is not installed')
    def test_home_clears_stale_results_on_check_and_invalid_input(self):
        program = r"""
const assert = require('node:assert/strict');
const source = require('node:fs').readFileSync(process.argv[1], 'utf8');
const wait = () => new Promise(resolve => setImmediate(resolve));
const field = value => ({
  value, dataset: {}, events: {}, get valueAsNumber() { return Number(this.value); },
  addEventListener(name, fn) { this.events[name] = fn; },
});
const player = {n: 'Justin Jefferson', p: 'WR', t: 'MIN', s: 'receiving yards', m: 60,
  g: [0, -3, 79, 44, 33, 58, 74, 86, 74, 219].map((yards, day) => [day, 0, yards])};
async function run(prefetch, scenario) {
  const form = field(), who = field('Josh Allen'), line = field('235'), win = field('10');
  const status = {}, result = {innerHTML: 'Josh Allen, 4 of 10'};
  form.querySelector = () => ({});
  const root = {querySelector: name => ({
    form, '[data-player]': who, '[data-line]': line, '[data-window]': win,
    '[data-result]': result, '.home-checker-status': status, time: {},
  })[name]};
  const window = {}, document = {getElementById: () => null};
  let release, requests = 0;
  const fetch = () => new Promise(resolve => { requests++; release = resolve; });
  require('node:vm').runInNewContext(source, {window, document, fetch});
  window.StreakChecker.mount(root, true);
  if (prefetch) form.events.focusin();
  assert.equal(requests, prefetch ? 1 : 0);
  assert.equal(result.innerHTML, 'Josh Allen, 4 of 10');
  const submit = () => form.events.submit({preventDefault() {}});
  who.value = player.n;
  submit();
  if (scenario === 'pending') {
    assert.equal(result.innerHTML, '');
    assert.equal(status.textContent, 'Loading players.');
    await wait();
    assert.equal(result.innerHTML, '');
  }
  assert.equal(requests, 1);
  release({ok: true, json: async () => ({players: [player], teams: ['Opponent'], read: '2026-01-10'})});
  await wait();
  assert.match(result.innerHTML, /Justin Jefferson, 60\+ receiving yards/);
  assert.match(result.innerHTML, />5 of 10</);
  if (scenario === 'player') {
    who.value = 'Unknown';
    submit();
    assert.match(status.textContent, /Choose a player/);
    assert.equal(result.innerHTML, '');
    who.value = player.n;
  } else if (scenario === 'line') {
    line.value = '59.5';
    line.events.input();
    assert.match(status.textContent, /whole number/);
    assert.equal(result.innerHTML, '');
    line.value = '60';
  } else if (scenario === 'native') {
    who.value = '';
    form.events.invalid({target: who});
    assert.equal(result.innerHTML, '');
    who.value = player.n;
  }
  submit();
  assert.equal(status.textContent, '');
  assert.match(result.innerHTML, />5 of 10</);
  assert.equal(requests, 1);
}
run(process.argv[2] === 'prefetch', process.argv[3]).catch(error => { console.error(error); process.exitCode = 1; });
"""
        for mode, case in [('prefetch', 'pending'), ('fresh', 'pending'), ('fresh', 'player'),
                           ('fresh', 'line'), ('fresh', 'native')]:
            with self.subTest(mode=mode, case=case):
                result = subprocess.run(['node', '-e', program, str(SITE / 'streak-checker/checker.js'), mode, case],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which('node'), 'node is not installed')
    def test_home_loads_only_on_interaction_and_retries_a_failed_request(self):
        player = next(p for p in self.by_name['Josh Allen'] if p['s'] == 'passing yards')
        expected = reference([g[2] for g in player['g']], 250, 10)
        program = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const data = require(process.argv[1]);
const expected = JSON.parse(process.argv[3]);
const requests = [];
const wait = () => new Promise(resolve => setImmediate(resolve));
const element = (init = {}) => ({
  events: {}, dataset: {},
  addEventListener(name, fn) { this.events[name] = fn; },
  ...init,
});
const fieldset = {disabled: true};
const list = {innerHTML: ''};
const form = element({querySelector: name => ({fieldset, datalist: list})[name]});
const who = element({value: 'Josh Allen', focus() {
  document.activeElement = this;
  form.events.focusin();
}});
const line = element({value: '250'});
const win = element({value: '10'});
const status = element({textContent: ''});
const result = {innerHTML: 'Static result'};
const time = {};
const root = {scrollIntoView() {}, querySelector: name => ({
  form, '[data-player]': who, '[data-line]': line, '[data-window]': win, '[data-result]': result,
  '.home-checker-status': status, time,
})[name]};
const link = element({hash: '#free-checker'});
const menu = element();
const window = {matchMedia: () => ({matches: true, addEventListener() {}})};
const document = {
  getElementById: id => ({'free-checker': root, 'home-player': who})[id] || null,
  querySelectorAll: () => [link],
  querySelector: () => menu,
  documentElement: {classList: {toggle() {}}},
  activeElement: null,
};
const source = fs.readFileSync(0, 'utf8');
const context = vm.createContext({
  document, window, location: {hash: ''}, history: {pushState() {}},
  fetch(url) {
    requests.push(url);
    return Promise.resolve({ok: requests.length > 1, json: () => Promise.resolve(data)});
  },
});
vm.runInContext(source, context);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), context);
(async () => {
  await wait();
  assert.equal(requests.length, 0);
  assert.equal(fieldset.disabled, false);
  link.events.click({preventDefault() {}});
  assert.equal(document.activeElement, who);
  form.events.pointerdown();
  assert.deepEqual(requests, ['/streak-checker/nfl.json']);
  await wait();
  assert.equal(result.innerHTML, 'Static result');
  assert.match(status.textContent, /Press Check to try again/);
  form.events.submit({preventDefault() {}});
  line.events.input();
  await wait();
  assert.equal(requests.length, 2);
  assert.match(list.innerHTML, /Josh Allen/);
  assert.match(result.innerHTML, /Josh Allen, 250\+ passing yards/);
  assert.ok(result.innerHTML.includes(`${expected.k} of ${expected.n}`));
  const later = expected.tooFew ? 'Too few past spots to tell' : `${expected.x} of ${expected.y}`;
  assert.ok(result.innerHTML.includes(later));
  win.value = '5';
  win.events.change();
  assert.match(result.innerHTML, /of 5/);
  assert.equal(requests.length, 2);
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        command = ['node', '-e', program, str(SITE / 'streak-checker/nfl.json'), str(SITE / 'home.js'),
                   json.dumps(expected)]
        script = (SITE / 'streak-checker/checker.js').read_text()
        broken = script.replace("form.querySelector('fieldset').disabled = false;",
                                "form.querySelector('fieldset').disabled = false; load();")
        self.assertNotEqual(broken, script)
        result = subprocess.run(command, input=broken, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('1 !== 0', result.stderr)
        result = subprocess.run(command, input=script, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
