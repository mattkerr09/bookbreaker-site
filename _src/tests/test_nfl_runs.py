"""Recount the run tables and break the checks on in-memory copies."""
from __future__ import annotations

import io
import json
import sys
import unittest
import xml.etree.ElementTree as ET
from collections import defaultdict
from contextlib import redirect_stdout
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1]
SITE = SOURCE.parent
sys.path.insert(0, str(SOURCE))

import build
import check
import nfl_runs
from content import nfl_credit
from nfl_players import player_reports
from page_rules import Document, clean
from pages import PLAYER_INDEX, PLAYER_PAGES, PUBLISHED
from player_data import PLAYER_2026_READ, read_2026_rows, read_player_rows
from stats import current_season_scores, rate, season_scores

RECENCY_DATE = date(2026, 1, 29)
RUNS_URL = '/nfl-player-runs/'
RUNS_PAGE = SITE / 'nfl-player-runs/index.html'
INDEX_PAGE = SITE / 'nfl-player-stats/index.html'
RUNS_HEADING = 'NFL players on a run: games in a row at their own yardage mark'
PAST_GAMES = 'A run describes past games and does not say what comes next.'
INTRO_RULE = ('A run counts as current only if the player last played in the newest season and no more than '
              '21 days before {}, the latest played game in the data.')
METHOD_RULE = ("We counted a run as current only if the player's last game was in the newest season and no more "
               'than 21 days before {}, the latest played game in the data.')


def day(number):
    return f'2025-09-{number:02}'


def cells(row):
    return [clean(node.text()) for node in row.children if getattr(node, 'tag', '') in ('th', 'td')]


def table_rows(table):
    return table.all('tbody')[0].all('tr')


def displayed(rows, limit, field):
    return [row for i, row in enumerate(rows) if i < limit or row[field] == rows[limit - 1][field]]


def changed_page(target, before, after):
    read_text = Path.read_text

    def read(path, *args, **kwargs):
        source = read_text(path, *args, **kwargs)
        return source.replace(before, after, 1) if path == target else source

    return patch.object(Path, 'read_text', read)


class NFLRunsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = nfl_runs.report()
        cls.history = read_player_rows()
        cls.now = read_2026_rows()
        cls.players = {p['slug']: p for p in PLAYER_PAGES}
        cls.dates = {}
        for season in (season_scores(season=2024), season_scores(season=2025), current_season_scores()):
            for games in season.values():
                for game in games:
                    cls.dates[game['id']] = game['date']
        cls.newest_date = max(cls.dates[row['game_id']] for row in cls.history + cls.now)
        cls.newest_season = max(row['season'] for row in cls.history + cls.now)

    def report_at_age(self, season, age):
        player = dict(player_id='test', name='Test Player', slug='test-player', position='RB',
                      stat='rushing_yards', median=20)
        schedules = {year: {'DET': []} for year in (2024, 2025, 2026)}
        logs = defaultdict(list)

        def add_game(year, week, when, identity=None):
            game_id = f'{year}_{week}'
            schedules[year]['DET'].append(dict(id=game_id, date=when.isoformat(), season=year,
                                               opponent='GB', week=week))
            if identity:
                logs[year].append(dict(player_id=identity, team='DET', opponent_team='GB', week=str(week),
                                       season=str(year), game_id=game_id, carries='8', rushing_yards='20',
                                       rushing_tds='0', receptions='0', receiving_yards='0', receiving_tds='0'))

        latest = RECENCY_DATE - timedelta(days=age)
        for week in range(1, 9):
            add_game(season, week, latest - timedelta(days=8 - week), player['player_id'])
        add_game(2026, 9, RECENCY_DATE, 'outside-catalog')
        add_game(2026, 10, RECENCY_DATE + timedelta(days=5))
        with patch.object(nfl_runs, 'season_scores', side_effect=lambda *, season: schedules[season]), \
                patch.object(nfl_runs, 'current_season_scores', return_value=schedules[2026]), \
                patch.object(nfl_runs, 'read_player_rows', return_value=logs[2025]), \
                patch.object(nfl_runs, 'read_2026_rows', return_value=logs[2026]):
            return nfl_runs.report([player])[0]

    def test_previous_season_run_is_not_current(self):
        row = self.report_at_age(2025, 1)
        self.assertEqual((row['current'], row['current_note']), (0, 'last played 2026-01-28'))
        self.assertEqual((row['longest'], row['k'], row['n']), (8, 8, 8))

    def test_22_days_is_too_old(self):
        row = self.report_at_age(2026, 22)
        self.assertEqual((row['current'], row['current_note']), (0, 'last played 2026-01-07'))
        self.assertEqual((row['longest'], row['k'], row['n']), (8, 8, 8))

    def test_21_days_is_current(self):
        row = self.report_at_age(2026, 21)
        self.assertEqual((row['current'], row['current_note']), (8, None))

    def test_runs_on_hand_made_logs(self):
        cases = [
            ('all reached', [21, 22, 23], (3, 3, day(1), day(3), 3, 3)),
            ('none reached', [0, -2], (0, 0, None, None, 0, 2)),
            ('newest missed', [21, 22, 19], (0, 2, day(1), day(2), 2, 3)),
            ('miss in the middle', [21, 19, 22, 23], (2, 2, day(3), day(4), 3, 4)),
            ('single game', [25], (1, 1, day(1), day(1), 1, 1)),
            ('empty log', [], (0, 0, None, None, 0, 0)),
            ('exactly on the mark', [20, 21], (2, 2, day(1), day(2), 2, 2)),
            ('two longest runs', [0, 21, 22, 0, 23, 24], (2, 2, day(5), day(6), 4, 6)),
        ]
        for label, values, expected in cases:
            with self.subTest(case=label):
                games = [dict(date=day(i), yards=value) for i, value in enumerate(values, 1)]
                fields = ('current', 'longest', 'start', 'end', 'k', 'n')
                self.assertEqual(nfl_runs.runs(games, 20), dict(zip(fields, expected)))

    def test_report_recounts_every_player(self):
        dates = self.dates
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
                latest = dates[log[-1]['game_id']]
                age = (date.fromisoformat(self.newest_date) - date.fromisoformat(latest)).days
                if log[-1]['season'] == self.newest_season and age <= 21:
                    for value in reversed(values):
                        if value < mark:
                            break
                        current += 1
                longest = next_start = 0
                start = end = None
                for i, value in enumerate(values):
                    if value < mark:
                        next_start = i + 1
                    elif i - next_start + 1 >= longest:
                        longest = i - next_start + 1
                        start = dates[log[next_start]['game_id']]
                        end = dates[log[i]['game_id']]
                self.assertEqual((row['current'], row['longest'], row['start'], row['end']),
                                 (current, longest, start, end))
                self.assertLessEqual(row['current'], row['longest'])
                count = rate(values, mark)
                self.assertEqual((row['k'], row['n']), (count['k'], count['n']))
                self.assertEqual((row['name'], row['stat'], row['position']), (p['name'], p['stat'], p['position']))
                self.assertEqual((row['team'], row['latest']), (log[-1]['team'], latest))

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
        self.verify_tables(nfl_runs.body(self.rows[::-1], PLAYER_2026_READ))

    def test_published_tables_match_report(self):
        self.verify_tables(RUNS_PAGE.read_text())

    def verify_tables(self, source):
        tables = Document(source).root.all('table')
        self.assertEqual(len(tables), 2)
        recent = [row for row in self.rows if row['current'] >= 3]
        longest = sorted((row for row in self.rows if row['longest']), key=lambda row: (-row['longest'], row['name']))
        current_rows = displayed(recent, 40, 'current')
        longest_rows = displayed(longest, 20, 'longest')
        n_fields = ['Player', 'Last team', 'Stat', 'Mark in yards']
        for i, expected in enumerate((current_rows, longest_rows)):
            with self.subTest(table=i):
                headers = (['Current run', 'Longest run', 'Games at mark'] if i == 0
                           else ['Longest run', 'First game', 'Last game', 'Run status'])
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
                    actual_cells = cells(html_row)
                    if i == 0:
                        self.assertEqual(actual_cells, common + [
                            str(row['current']), str(row['longest']), f'{row["k"]} of {row["n"]}'
                        ])
                    else:
                        status = ('Still going' if row['current'] == row['longest'] and row['latest'] == row['end']
                                  else f"Ended {row['end']}")
                        self.assertEqual(actual_cells, common + [str(row['longest']), row['start'], row['end'], status])

    def test_runs_is_published_once(self):
        self.assertEqual(PUBLISHED.count('nfl-player-runs/index.html'), 1)

    def test_runs_url_has_one_sitemap_entry_with_player_read_date(self):
        ns = {'s': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
        entries = ET.fromstring((SITE / 'sitemap.xml').read_text()).findall('s:url', ns)
        dates = [entry.findtext('s:lastmod', namespaces=ns) for entry in entries
                 if entry.findtext('s:loc', namespaces=ns) == build.ORIGIN + RUNS_URL]
        self.assertEqual(dates, [PLAYER_2026_READ])

    def test_llms_lists_runs_once(self):
        source = (SITE / 'llms.txt').read_text()
        url = build.ORIGIN + RUNS_URL
        self.assertEqual(source.count(url), 1)
        self.assertIn(f'[NFL player runs]({url})', source)

    def test_player_links_resolve_to_published_player_pages(self):
        links = [a.attrs.get('href') for table in Document(RUNS_PAGE.read_text()).root.all('table')
                 for a in table.all('a')]
        self.assertTrue(links)
        player_paths = {f'/{slug}/': f'{slug}/index.html' for slug in self.players}
        for href in links:
            self.assertIn(href, player_paths)
            path = player_paths[href]
            self.assertIn(path, PUBLISHED)
            self.assertTrue((SITE / path).is_file(), path)

    def test_player_index_links_to_runs_once_near_the_top(self):
        doc = Document(INDEX_PAGE.read_text()).root
        links = [a for a in doc.all('a') if a.attrs.get('href') == RUNS_URL]
        self.assertEqual(len(links), 1)
        self.assertIn(links[0], doc.classes('search-hero')[0].all('a'))

    def test_published_title_length(self):
        titles = Document(RUNS_PAGE.read_text()).root.all('title')
        self.assertEqual(len(titles), 1)
        self.assertTrue(0 < len(clean(titles[0].text())) < 60)

    def test_published_description_length(self):
        descriptions = [m.attrs.get('content', '') for m in Document(RUNS_PAGE.read_text()).root.all('meta')
                        if m.attrs.get('name') == 'description']
        self.assertEqual(len(descriptions), 1)
        self.assertTrue(0 < len(descriptions[0].strip()) < 155)

    def test_published_caveat_appears_once(self):
        doc = Document(RUNS_PAGE.read_text()).root
        self.assertEqual(clean(doc.text()).count(PAST_GAMES), 1)

    def test_published_page_uses_the_shared_shell_and_breadcrumb(self):
        source = RUNS_PAGE.read_text()
        doc = Document(source).root
        url = build.ORIGIN + RUNS_URL
        self.assertEqual([clean(h.text()) for h in doc.all('h1')], [RUNS_HEADING])
        self.assertEqual([n.attrs['href'] for n in doc.all('link') if n.attrs.get('rel') == 'canonical'], [url])
        self.assertEqual(source.split('<footer>')[1].split('</footer>')[0],
                         INDEX_PAGE.read_text().split('<footer>')[1].split('</footer>')[0])
        scripts = doc.all('script')
        index_scripts = Document(INDEX_PAGE.read_text()).root.all('script')
        self.assertEqual([(s.attrs, s.text()) for s in scripts if s.attrs.get('type') != 'application/ld+json'],
                         [(s.attrs, s.text()) for s in index_scripts if s.attrs.get('type') != 'application/ld+json'])
        schemas = [json.loads(s.text()) for s in scripts if s.attrs.get('type') == 'application/ld+json']
        self.assertEqual([s['@type'] for s in schemas], ['Article', 'BreadcrumbList'])
        self.assertEqual(schemas[0]['dateModified'], PLAYER_2026_READ)
        self.assertEqual([(item['position'], item['name'], item['item']) for item in schemas[1]['itemListElement']],
                         [(1, 'Home', build.ORIGIN + '/'),
                          (2, 'NFL player stats', build.ORIGIN + '/nfl-player-stats/'),
                          (3, 'NFL player runs', url)])
        self.assertEqual([t.attrs.get('datetime') for t in doc.all('main')[0].all('time')], [PLAYER_2026_READ])

    def test_current_table_rows_meet_rule(self):
        latest_by_player = {}
        newest_date, newest_season = '', ''
        for game in self.history + self.now:
            when = self.dates[game['game_id']]
            newest_date = max(newest_date, when)
            newest_season = max(newest_season, game['season'])
            identity = game['player_id']
            latest_by_player[identity] = max(latest_by_player.get(identity, ()), (when, game['season']))

        table = Document(nfl_runs.body(self.rows, PLAYER_2026_READ)).root.all('table')[0]
        actual = table_rows(table)
        self.assertTrue(actual)
        for html_row in actual:
            slug = html_row.all('a')[0].attrs['href'].strip('/')
            with self.subTest(player=slug):
                latest, season = latest_by_player[self.players[slug]['player_id']]
                self.assertEqual(season, newest_season)
                self.assertLessEqual((date.fromisoformat(newest_date) - date.fromisoformat(latest)).days, 21)

    def test_longest_run_status(self):
        by_slug = {row['slug']: row for row in self.rows}
        table = Document(nfl_runs.body(self.rows, PLAYER_2026_READ)).root.all('table')[1]
        going = set()
        for html_row in table_rows(table):
            slug = html_row.all('a')[0].attrs['href'].strip('/')
            with self.subTest(player=slug):
                row = by_slug[slug]
                still_going = row['current'] == row['longest'] and row['latest'] == row['end']
                going.add(still_going)
                self.assertEqual(cells(html_row)[-1], 'Still going' if still_going else f"Ended {row['end']}")
        self.assertEqual(going, {False, True})

    def test_equal_longest_runs_show_later_dates(self):
        values = [20, 20, 19, 20, 20, 19, 20]
        games = [dict(date=day(i), yards=value) for i, value in enumerate(values, 1)]
        row = dict(self.rows[0], latest=day(7), **nfl_runs.runs(games, 20))
        table = Document(nfl_runs.body([row], PLAYER_2026_READ)).root.all('table')[1]
        self.assertEqual(cells(table_rows(table)[0])[5:7], [day(4), day(5)])

    def test_intro_states_current_rule_once(self):
        doc = Document(nfl_runs.body(self.rows, PLAYER_2026_READ)).root
        rule = INTRO_RULE.format(self.newest_date)
        self.assertIn(rule, clean(doc.all('section')[0].text()))
        self.assertEqual(clean(doc.text()).count(rule), 1)

    def test_method_states_current_rule_once(self):
        doc = Document(nfl_runs.body(self.rows, PLAYER_2026_READ)).root
        rule = METHOD_RULE.format(self.newest_date)
        method = next(section for section in doc.all('section') if section.attrs.get('id') == 'method')
        self.assertIn(rule, clean(method.text()))
        self.assertEqual(clean(doc.text()).count(rule), 1)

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
        self.assertEqual([h.text() for h in doc.all('h1')], [RUNS_HEADING])
        self.assertIn('How we counted', [h.text() for h in doc.all('h2')])
        self.assertEqual(clean(doc.text()).count(PAST_GAMES), 1)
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
        join_games = nfl_runs.join_games
        stale = next(row for row in rows if row['current_note'])
        newest_date = NFLRunsTests.newest_date
        url = build.ORIGIN + RUNS_URL
        path = 'nfl-player-runs/index.html'
        first_mark = f'<td>{rows[0]["mark"]}</td>'
        mutations = [
            ('test_previous_season_run_is_not_current', patch.object(nfl_runs, 'join_games', side_effect=lambda *args:
                [dict(game, season=2026) for game in join_games(*args)])),
            ('test_22_days_is_too_old', patch.object(nfl_runs, 'CURRENT_DAYS', 22)),
            ('test_21_days_is_current', patch.object(nfl_runs, 'CURRENT_DAYS', 20)),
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
            ('test_published_tables_match_report', changed_page(RUNS_PAGE, first_mark, '<td>-1</td>')),
            ('test_runs_is_published_once', patch.object(sys.modules[__name__], 'PUBLISHED', [*PUBLISHED, path])),
            ('test_runs_url_has_one_sitemap_entry_with_player_read_date', changed_page(SITE / 'sitemap.xml',
                f'<loc>{url}</loc><lastmod>{PLAYER_2026_READ}', f'<loc>{url}</loc><lastmod>2026-01-01')),
            ('test_llms_lists_runs_once', changed_page(SITE / 'llms.txt', url, url + ' ' + url)),
            ('test_player_links_resolve_to_published_player_pages', changed_page(RUNS_PAGE,
                f'href="/{rows[0]["slug"]}/"', 'href="/about/"')),
            ('test_player_index_links_to_runs_once_near_the_top', changed_page(INDEX_PAGE,
                f'href="{RUNS_URL}"', 'href="/"')),
            ('test_published_title_length', changed_page(RUNS_PAGE, '<title>', '<title>' + 'x' * 60)),
            ('test_published_description_length', changed_page(RUNS_PAGE,
                '<meta name="description" content="', '<meta name="description" content="' + 'x' * 155)),
            ('test_published_caveat_appears_once', changed_page(RUNS_PAGE, PAST_GAMES, PAST_GAMES * 2)),
            ('test_published_page_uses_the_shared_shell_and_breadcrumb', changed_page(RUNS_PAGE,
                '"@type": "BreadcrumbList"', '"@type": "Thing"')),
            ('test_current_table_rows_meet_rule', patch.object(NFLRunsTests, 'rows',
                [dict(row, current=rows[0]['current'] + 1) if row is stale else row for row in rows])),
            ('test_longest_run_status', patch.object(nfl_runs, 'body', side_effect=lambda rows, date:
                body(rows, date).replace('Still going', 'Ended', 1))),
            ('test_equal_longest_runs_show_later_dates', patch.object(nfl_runs, 'runs', side_effect=lambda games, mark:
                dict(runs(games, mark), start=day(1), end=day(2)))),
            ('test_intro_states_current_rule_once', patch.object(nfl_runs, 'body', side_effect=lambda rows, date:
                body(rows, date).replace(INTRO_RULE.format(newest_date), INTRO_RULE.format(newest_date) * 2, 1))),
            ('test_method_states_current_rule_once', patch.object(nfl_runs, 'body', side_effect=lambda rows, date:
                body(rows, date).replace(METHOD_RULE.format(newest_date), '', 1))),
            ('test_body_keeps_cut_line_ties',
             patch.object(nfl_runs, '_with_ties', side_effect=lambda rows, limit, key: rows[:limit])),
            ('test_body_copy_and_credit', patch.object(nfl_runs, 'body', side_effect=lambda rows, date:
                body(rows, date).replace(PAST_GAMES, '', 1))),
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
