"""Recount the run tables and break the checks on in-memory copies."""
from __future__ import annotations

import io
import sys
import unittest
from collections import defaultdict
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1]
SITE = SOURCE.parent
sys.path.insert(0, str(SOURCE))

import check
import nfl_runs
from content import nfl_credit
from nfl_players import player_reports
from page_rules import Document, clean
from pages import PLAYER_INDEX, PLAYER_PAGES
from player_data import PLAYER_2026_READ, read_2026_rows, read_player_rows
from stats import current_season_scores, rate, season_scores


def day(number):
    return f'2025-09-{number:02}'


def cells(row):
    return [clean(node.text()) for node in row.children if getattr(node, 'tag', '') in ('th', 'td')]


def table_rows(table):
    return table.all('tbody')[0].all('tr')


def displayed(rows, limit, field):
    return [row for i, row in enumerate(rows) if i < limit or row[field] == rows[limit - 1][field]]


class NFLRunsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = nfl_runs.report()
        cls.history = read_player_rows()
        cls.now = read_2026_rows()
        cls.players = {p['slug']: p for p in PLAYER_PAGES}

    def test_runs_on_hand_made_logs(self):
        cases = [
            ('all reached', [21, 22, 23], (3, 3, day(1), day(3), 3, 3)),
            ('none reached', [0, -2], (0, 0, None, None, 0, 2)),
            ('newest missed', [21, 22, 19], (0, 2, day(1), day(2), 2, 3)),
            ('miss in the middle', [21, 19, 22, 23], (2, 2, day(3), day(4), 3, 4)),
            ('single game', [25], (1, 1, day(1), day(1), 1, 1)),
            ('empty log', [], (0, 0, None, None, 0, 0)),
            ('exactly on the mark', [20, 21], (2, 2, day(1), day(2), 2, 2)),
            ('two longest runs', [0, 21, 22, 0, 23, 24], (2, 2, day(2), day(3), 4, 6)),
        ]
        for label, values, expected in cases:
            with self.subTest(case=label):
                games = [dict(date=day(i), yards=value) for i, value in enumerate(values, 1)]
                fields = ('current', 'longest', 'start', 'end', 'k', 'n')
                self.assertEqual(nfl_runs.runs(games, 20), dict(zip(fields, expected)))

    def test_report_recounts_every_player(self):
        dates = {}
        for season in (season_scores(season=2024), season_scores(season=2025), current_season_scores()):
            for games in season.values():
                for game in games:
                    dates[game['id']] = game['date']
        logs = defaultdict(list)
        for raw in self.history + self.now:
            logs[raw['player_id']].append(raw)
        self.assertCountEqual([row['slug'] for row in self.rows], self.players.keys())
        for row in self.rows:
            with self.subTest(player=row['name']):
                p = self.players[row['slug']]
                log = sorted(logs[p['player_id']], key=lambda game: (dates[game['game_id']], game['game_id']))
                values = [int(float(game[p['stat']] or 0)) for game in log]
                mark = row['mark']
                current = 0
                for value in reversed(values):
                    if value < mark:
                        break
                    current += 1
                longest = next_start = 0
                start = end = None
                for i, value in enumerate(values):
                    if value < mark:
                        next_start = i + 1
                    elif i - next_start + 1 > longest:
                        longest = i - next_start + 1
                        start = dates[log[next_start]['game_id']]
                        end = dates[log[i]['game_id']]
                self.assertEqual((row['current'], row['longest'], row['start'], row['end']),
                                 (current, longest, start, end))
                self.assertLessEqual(row['current'], row['longest'])
                count = rate(values, mark)
                self.assertEqual((row['k'], row['n']), (count['k'], count['n']))
                self.assertEqual((row['name'], row['stat'], row['position']), (p['name'], p['stat'], p['position']))
                self.assertEqual((row['team'], row['latest']), (log[-1]['team'], dates[log[-1]['game_id']]))

    def test_report_order(self):
        order = [(row['current'], row['longest'], row['name']) for row in self.rows]
        expected = sorted(order, key=lambda entry: (-entry[0], -entry[1], entry[2]))
        self.assertEqual(order, expected)

    def test_report_uses_player_page_marks(self):
        pages = player_reports(self.history, rows_2026=self.now)
        for row in self.rows:
            identity = self.players[row['slug']]['player_id']
            self.assertEqual(row['mark'], pages[identity]['threshold'], row['name'])

    def test_report_leaves_out_players_with_fewer_than_eight_games(self):
        seven, eight = PLAYER_PAGES[:2]
        logs = []
        for p, size in ((seven, 7), (eight, 8)):
            logs.extend([r for r in self.history if r['player_id'] == p['player_id'] and r['season'] == '2025'][:size])
        with patch.object(nfl_runs, 'read_player_rows', return_value=logs), \
                patch.object(nfl_runs, 'read_2026_rows', return_value=[]):
            rows = nfl_runs.report([seven, eight])
        self.assertEqual([(row['slug'], row['n']) for row in rows], [(eight['slug'], 8)])

    def test_body_tables_match_report(self):
        tables = Document(nfl_runs.body(self.rows[::-1], PLAYER_2026_READ)).root.all('table')
        self.assertEqual(len(tables), 2)
        recent = [row for row in self.rows if row['current'] >= 3]
        longest = sorted((row for row in self.rows if row['longest']), key=lambda row: (-row['longest'], row['name']))
        current_rows = displayed(recent, 40, 'current')
        longest_rows = displayed(longest, 20, 'longest')
        n_fields = ['Player', 'Last team', 'Stat', 'Mark in yards']
        for i, expected in enumerate((current_rows, longest_rows)):
            with self.subTest(table=i):
                headers = (['Current run', 'Longest run', 'Games at mark'] if i == 0
                           else ['Longest run', 'First game', 'Last game'])
                self.assertEqual(cells(tables[i].all('thead')[0].all('tr')[0]), n_fields + headers)
                actual = table_rows(tables[i])
                self.assertEqual(len(actual), len(expected))
                for html_row, row in zip(actual, expected):
                    links = html_row.all('a')
                    href = f'/{row["slug"]}/'
                    self.assertEqual([a.attrs.get('href') for a in links], [href])
                    self.assertIn(row['slug'], self.players)
                    self.assertTrue((SITE / row['slug'] / 'index.html').is_file(), href)
                    common = [row['name'], row['team'], row['stat'].replace('_', ' '), str(row['mark'])]
                    self.assertEqual(cells(html_row), common + ([
                        str(row['current']), str(row['longest']), f'{row["k"]} of {row["n"]}'
                    ] if i == 0 else [str(row['longest']), row['start'], row['end']]))

    def test_body_keeps_cut_line_ties(self):
        rows = []
        for i, row in enumerate(sorted(self.rows, key=lambda r: r['name'])[:43]):
            current = 5 if i < 39 else 3 if i < 42 else 2
            longest = 10 if i < 19 else 9 if i < 22 else 8
            rows.append(dict(row, current=current, longest=longest, start=day(1), end=day(longest)))
        tables = Document(nfl_runs.body(rows[::-1], PLAYER_2026_READ)).root.all('table')
        for table, limit in zip(tables, (42, 22)):
            self.assertEqual([a.attrs['href'] for a in table.all('a')], [f'/{r["slug"]}/' for r in rows[:limit]])
        short = Document(nfl_runs.body(rows[-3:], PLAYER_2026_READ)).root.all('table')[0]
        self.assertEqual([a.attrs['href'] for a in short.all('a')], [f'/{r["slug"]}/' for r in rows[-3:-1]])

    def test_body_copy_and_credit(self):
        source = nfl_runs.body(self.rows, PLAYER_2026_READ)
        doc = Document(source).root
        self.assertEqual([h.text() for h in doc.all('h1')], ['NFL players on a run'])
        self.assertIn('How we counted', [h.text() for h in doc.all('h2')])
        sentence = 'A run describes past games and does not say what comes next.'
        self.assertEqual(clean(doc.text()).count(sentence), 1)
        self.assertEqual([t.text() for t in doc.all('time')], [PLAYER_2026_READ])
        self.assertIn(nfl_credit(), source)
        self.assertNotIn('–', source)
        self.assertNotIn('—', source)
        for tag in ('script', 'style', 'img', 'svg'):
            self.assertFalse(doc.all(tag))
        for node in doc.all():
            self.assertFalse(any(attr == 'style' or attr.startswith('on') for attr in node.attrs))
        credit_links = {a.attrs['href'] for a in Document(nfl_credit()).root.all('a')}
        page_links = {f'/{slug}/' for slug in self.players}
        self.assertEqual({a.attrs['href'] for a in doc.all('a')} - page_links, credit_links)

    def test_body_passes_site_checks(self):
        fragment = nfl_runs.body(self.rows, PLAYER_2026_READ)
        target = SITE / PLAYER_INDEX['slug'] / 'index.html'
        original_read = Path.read_text

        def read_with_fragment(path, *args, **kwargs):
            source = original_read(path, *args, **kwargs)
            if path == target:
                head = source.split('<main>', 1)[0]
                tail = source.split('</main>', 1)[1]
                return head + '<main>' + fragment + '</main>' + tail
            return source

        output = io.StringIO()
        with patch.object(Path, 'read_text', read_with_fragment), redirect_stdout(output):
            result = check.main()
        self.assertEqual(result, 0, output.getvalue())
        self.assertEqual(output.getvalue().strip(), 'SITE GREEN')


class NFLRunsMutationTests(unittest.TestCase):
    def test_each_check_fails_when_broken(self):
        NFLRunsTests.setUpClass()
        rows = NFLRunsTests.rows
        runs, report, body = nfl_runs.runs, nfl_runs.report, nfl_runs.body
        mutations = [
            ('test_runs_on_hand_made_logs',
             patch.object(nfl_runs, 'runs', side_effect=lambda games, mark: runs(games, mark + 1))),
            ('test_report_recounts_every_player',
             patch.object(NFLRunsTests, 'rows', [dict(rows[0], k=0), *rows[1:]])),
            ('test_report_order', patch.object(NFLRunsTests, 'rows', rows[::-1])),
            ('test_report_uses_player_page_marks',
             patch.object(NFLRunsTests, 'rows', [dict(rows[0], mark=rows[0]['mark'] + 5), *rows[1:]])),
            ('test_report_leaves_out_players_with_fewer_than_eight_games',
             patch.object(nfl_runs, 'report', side_effect=lambda players: report(players[:1]))),
            ('test_body_tables_match_report', patch.object(nfl_runs, 'body', side_effect=lambda rows, date:
                body(rows, date).replace(f'<td>{rows[-1]["current"]}</td>', '<td>0</td>', 1))),
            ('test_body_keeps_cut_line_ties',
             patch.object(nfl_runs, '_with_ties', side_effect=lambda rows, limit, key: rows[:limit])),
            ('test_body_copy_and_credit', patch.object(nfl_runs, 'body', side_effect=lambda rows, date:
                body(rows, date).replace('A run describes past games and does not say what comes next.', '', 1))),
            ('test_body_passes_site_checks', patch.object(nfl_runs, 'body', side_effect=lambda rows, date:
                body(rows, date).replace('</article>', '<p>Odds</p></article>', 1))),
        ]
        self.assertCountEqual([method for method, _ in mutations],
                              unittest.defaultTestLoader.getTestCaseNames(NFLRunsTests))
        for method, mutation in mutations:
            with self.subTest(test=method), mutation:
                result = unittest.TestResult()
                NFLRunsTests(method).run(result)
                self.assertFalse(result.errors, result.errors)
                self.assertTrue(result.failures, f'mutation survived: {method}')


if __name__ == '__main__':
    unittest.main()
