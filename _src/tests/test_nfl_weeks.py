"""Recount scores by week and break each check on an in-memory copy."""
from __future__ import annotations

import csv
import io
import sys
import unittest
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import date
from pathlib import Path
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))

import check
import nfl_weeks
from content import NFL_LICENSE, NFL_LICENSE_LABEL
from nfl import TEAM_BY_CODE
from page_rules import Document, clean
from stats import NFL_FILE_2026, NFL_READ_2026, NFL_SOURCE


def cells(row):
    return [clean(node.text()) for node in row.children if getattr(node, 'tag', '') in ('th', 'td')]


def table_rows(node):
    return [cells(row) for row in node.all('tbody')[0].all('tr')]


def final(row):
    return all(row[side] not in ('', 'NA') for side in ('away_score', 'home_score'))


class NFLWeeksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with NFL_FILE_2026.open(newline='') as source:
            cls.schedule = [row for row in csv.DictReader(source)
                            if row['season'] == '2026' and row['game_type'] == 'REG']
        cls.weeks = nfl_weeks.weeks()

    def test_weeks_and_games_match_schedule(self):
        unfinished = {int(row['week']) for row in self.schedule if not final(row)}
        expected = {row['game_id']: (int(row['week']), row['gameday'], row['away_team'],
                                     int(row['away_score']), row['home_team'], int(row['home_score']))
                    for row in self.schedule if int(row['week']) not in unfinished}
        self.assertTrue(expected)
        seen = {}
        weeks = nfl_weeks.weeks()
        self.assertEqual([week.number for week in weeks], sorted({game[0] for game in expected.values()}))
        for week in weeks:
            doc = Document(nfl_weeks.week_table(week)).root
            game_table, = doc.all('table')
            self.assertEqual(cells(game_table.all('thead')[0].all('tr')[0]),
                             ['Date', 'Away team', 'Away points', 'Home team', 'Home points'])
            self.assertEqual([(g.date, g.id) for g in week.games], sorted((g.date, g.id) for g in week.games))
            self.assertEqual(table_rows(game_table),
                             [[g.date, TEAM_BY_CODE[g.away]['name'], str(g.away_points),
                               TEAM_BY_CODE[g.home]['name'], str(g.home_points)] for g in week.games])
            for g in week.games:
                self.assertNotIn(g.id, seen)
                seen[g.id] = week.number, g.date, g.away, g.away_points, g.home, g.home_points
        self.assertEqual(seen, expected)

    def test_week_needs_both_scores_in_every_game(self):
        # Week 2 is missing a home score. Week 3 has a final game and a missing away score.
        # Week 4 deliberately shares dates with week 3.
        data = [
            'season,game_type,week,game_id,gameday,away_team,away_score,home_team,home_score',
            '2026,REG,4,five,2026-09-20,DET,16,GB,3',
            '2026,REG,3,two,2026-09-20,DET,18,GB,0',
            '2026,REG,3,three,2026-09-20,BUF,,MIA,28',
            '2026,REG,2,four,2026-09-17,CHI,7,MIN,NA',
            '2026,REG,1,one,2026-09-11,DET,14,GB,6',
            '2025,REG,3,older,2025-09-20,DET,55,GB,56',
            '2026,WC,1,postseason,2027-01-11,DET,,GB,',
        ]
        with patch.object(nfl_weeks, 'NFL_FILE_2026') as path:
            path.open.return_value = io.StringIO('\n'.join(data))
            weeks = nfl_weeks.weeks()
        self.assertEqual([(week.number, [g.id for g in week.games]) for week in weeks], [(1, ['one']), (4, ['five'])])
        det = next(row for row in nfl_weeks.team_rows(weeks[-1]) if row['team'] == 'DET')
        self.assertEqual((det['avg_scored'], det['avg_allowed']), (16, 3))
        self.assertEqual((det['scored_vs_avg'], det['allowed_vs_avg']), ('Equal', 'Equal'))

    def test_teams_play_once_or_have_a_bye(self):
        all_teams = set(TEAM_BY_CODE)
        for week in self.weeks:
            played = [code for g in week.games for code in (g.away, g.home)]
            self.assertEqual(len(played), len(set(played)))
            self.assertLessEqual(set(played), all_teams)
            byes = all_teams - set(played)
            self.assertEqual(len(played) + len(byes), 32)
            names = ', '.join(sorted(TEAM_BY_CODE[code]['name'] for code in byes))
            expected = f'Teams on a bye this week were {names}.' if byes else 'No teams had a bye this week.'
            doc = Document(nfl_weeks.page_body(week)).root
            self.assertIn(expected, [clean(p.text()) for p in doc.all('p')])

    def test_team_rows_and_averages_recount(self):
        for week in self.weeks:
            earlier = defaultdict(list)
            scores = {}
            for row in self.schedule:
                number = int(row['week'])
                if number > week.number or not final(row):
                    continue
                away, home = int(row['away_score']), int(row['home_score'])
                if number == week.number:
                    scores[row['away_team']] = away, home
                    scores[row['home_team']] = home, away
                else:
                    earlier[row['away_team']].append((away, home))
                    earlier[row['home_team']].append((home, away))

            rows = nfl_weeks.team_rows(week)
            self.assertCountEqual([row['team'] for row in rows], scores.keys())
            rendered = []
            for row in rows:
                code = row['team']
                scored, allowed = scores[code]
                self.assertEqual((row['scored'], row['allowed']), (scored, allowed))
                history = earlier[code]
                shown = [TEAM_BY_CODE[code]['name'], str(scored), str(allowed)]
                for j, (name, points) in enumerate((('scored', scored), ('allowed', allowed))):
                    if history:
                        total = sum(pair[j] for pair in history)
                        self.assertEqual(row['avg_' + name], total / len(history))
                        difference = points * len(history) - total
                        expected = 'Equal' if difference == 0 else ('Above' if difference > 0 else 'Below')
                        shown.extend([f'{total / len(history):.1f}', expected])
                    else:
                        self.assertIsNone(row['avg_' + name])
                        expected = '-'
                        shown.extend(['-', '-'])
                    self.assertEqual(row[name + '_vs_avg'], expected)
                rendered.append(shown)
            game_table, team_table = Document(nfl_weeks.page_body(week)).root.all('table')
            self.assertEqual(table_rows(game_table), table_rows(Document(nfl_weeks.week_table(week)).root))
            self.assertEqual(table_rows(team_table), rendered)

    def test_facts_recount_from_game_rows(self):
        for week in self.weeks:
            doc = Document(nfl_weeks.page_body(week)).root
            games = table_rows(doc.all('table')[0])
            scores = {}
            outcomes = Counter()
            for _, away, away_score, home, home_score in games:
                scores[away], scores[home] = int(away_score), int(home_score)
                outcomes[scores[home] - scores[away]] += 1
            high, low = max(scores.values()), min(scores.values())
            high_names = ', '.join(sorted(name for name in scores if scores[name] == high))
            low_names = ', '.join(sorted(name for name in scores if scores[name] == low))
            home_ahead = sum(count for difference, count in outcomes.items() if difference > 0)
            expected = [f'The highest team score was {high}, by {high_names}.',
                        f'The lowest team score was {low}, by {low_names}.',
                        f'Home teams scored more in {home_ahead} of {len(games)} games.',
                        f'In {outcomes[0]} of {len(games)} games, the two teams scored the same number of points.']
            self.assertEqual(nfl_weeks.week_facts(week), expected)
            self.assertEqual([clean(li.text()) for li in doc.all('li')], expected)

    def test_week_links_go_to_team_pages(self):
        published = {f'/{team["slug"]}/' for team in TEAM_BY_CODE.values()}
        for week in self.weeks:
            doc = Document(nfl_weeks.page_body(week)).root
            self.assertLessEqual({link.attrs['href'] for link in doc.all('a')}, published)
            for table, expected in zip(doc.all('table'), (
                [code for game in week.games for code in (game.away, game.home)],
                [row['team'] for row in nfl_weeks.team_rows(week)],
            )):
                self.assertEqual([(link.attrs['href'], clean(link.text())) for link in table.all('a')],
                                 [(f'/{TEAM_BY_CODE[code]["slug"]}/', TEAM_BY_CODE[code]['name']) for code in expected])

    def test_metadata(self):
        titles = [nfl_weeks.title(week) for week in self.weeks]
        self.assertEqual(len(titles), len(set(titles)))
        for week in self.weeks:
            description = nfl_weeks.description(week)
            self.assertLess(len(description), 155)
            self.assertIn('2026', description)
            self.assertRegex(description, rf'\bWeek {week.number}\b')
            self.assertRegex(nfl_weeks.slug(week), r'^2026-week-[0-9]+$')
            self.assertEqual(nfl_weeks.slug(week), f'2026-week-{week.number}')

    def test_index_newest_first_with_counts_and_dates(self):
        def display(day):
            parsed = date.fromisoformat(day)
            return f'{parsed.day} {parsed:%B %Y}'

        dates_by_week = defaultdict(list)
        for row in self.schedule:
            dates_by_week[int(row['week'])].append(row['gameday'])
        expected = []
        for week in sorted(self.weeks, key=lambda week: week.number, reverse=True):
            dates = dates_by_week[week.number]
            endpoints = list(dict.fromkeys((min(dates), max(dates))))
            period = ' to '.join(map(display, endpoints))
            games = 'game' if len(dates) == 1 else 'games'
            expected.append((f'/2026-week-{week.number}/', f'Week {week.number}', f', {len(dates)} {games}, {period}'))
        actual = []
        for item in Document(nfl_weeks.index_body()).root.all('li'):
            link, = item.all('a')
            after_link = ''.join(part for part in item.children if isinstance(part, str))
            actual.append((link.attrs['href'], link.text(), after_link))
        self.assertEqual(actual, expected)

    def test_week_method_and_credit(self):
        for week in self.weeks:
            doc = Document(nfl_weeks.page_body(week)).root
            self.assertEqual([h.text() for h in doc.all('h1')], [nfl_weeks.title(week)])
            self.assertIn('How we counted', [h.text() for h in doc.all('h2')])
            self.assertEqual([time.attrs['datetime'] for time in doc.all('time')], [NFL_READ_2026])
            source, = doc.classes('sources')
            for credit in (NFL_SOURCE, NFL_LICENSE, NFL_LICENSE_LABEL):
                self.assertIn(credit, source.text())

    def test_bodies_pass_site_word_rules(self):
        # check.main checks published files. BANNED is its body text pattern.
        fragments = [nfl_weeks.index_body()] + [nfl_weeks.page_body(week) for week in self.weeks]
        for body in fragments:
            self.assertEqual(check.BANNED.findall(body), [])
            self.assertNotIn('–', body)
            self.assertNotIn('—', body)

    def test_team_names_are_escaped(self):
        game = nfl_weeks.Game('test', '2026-09-11', 'DET', 25, 'GB', 3)
        week = nfl_weeks.Week(1, (game,), ())
        played_name, bye_name = 'Detroit <East & West>', 'Buffalo <North & South>'
        with patch.dict(TEAM_BY_CODE, DET=dict(TEAM_BY_CODE['DET'], name=played_name),
                        BUF=dict(TEAM_BY_CODE['BUF'], name=bye_name)):
            body = nfl_weeks.page_body(week)
        self.assertEqual(body.count('Detroit &lt;East &amp; West&gt;'), 3)
        self.assertIn('Buffalo &lt;North &amp; South&gt;', body)
        self.assertNotIn(played_name, body)
        self.assertNotIn(bye_name, body)
        doc = Document(body).root
        self.assertEqual([a.text() for a in doc.all('a') if a.attrs['href'].endswith('/detroit-lions/')],
                         [played_name, played_name])


class NFLWeeksMutationTests(unittest.TestCase):
    def test_each_check_fails_when_broken(self):
        NFLWeeksTests.setUpClass()
        current = NFLWeeksTests.weeks
        weeks, team_rows, week_facts = nfl_weeks.weeks, nfl_weeks.team_rows, nfl_weeks.week_facts
        page_body, index_body = nfl_weeks.page_body, nfl_weeks.index_body
        game = current[0].games[0]
        path = f'/{TEAM_BY_CODE[game.away]["slug"]}/'

        def include_partial_week():
            first, fourth = weeks()
            partial = nfl_weeks.Week(3, (fourth.earlier[-1],), first.games)
            return [first, partial, fourth]

        mutations = [
            ('test_weeks_and_games_match_schedule',
             patch.object(nfl_weeks, 'weeks', return_value=[replace(current[0], games=current[0].games[1:]), *current[1:]])),
            ('test_week_needs_both_scores_in_every_game',
             patch.object(nfl_weeks, 'weeks', side_effect=include_partial_week)),
            ('test_teams_play_once_or_have_a_bye',
             patch.object(NFLWeeksTests, 'weeks', [replace(current[0], games=(*current[0].games, game)), *current[1:]])),
            ('test_team_rows_and_averages_recount',
             patch.object(nfl_weeks, 'team_rows', side_effect=lambda w: team_rows(replace(w, earlier=w.earlier + w.games)))),
            ('test_facts_recount_from_game_rows',
             patch.object(nfl_weeks, 'week_facts', side_effect=lambda w: [
                 'The highest team score was 999.', *week_facts(w)[1:]])),
            ('test_week_links_go_to_team_pages',
             patch.object(nfl_weeks, 'page_body', side_effect=lambda w: page_body(w).replace(path, '/wrong-team/', 1))),
            ('test_metadata', patch.object(nfl_weeks, 'slug', return_value='week-7')),
            ('test_index_newest_first_with_counts_and_dates',
             patch.object(nfl_weeks, 'index_body', side_effect=lambda: index_body().replace(
                 f', {len(current[-1].games)} games, ', ', 99 games, ', 1))),
            ('test_week_method_and_credit',
             patch.object(nfl_weeks, 'page_body', side_effect=lambda w: page_body(w).replace(NFL_LICENSE_LABEL, ''))),
            ('test_bodies_pass_site_word_rules',
             patch.object(nfl_weeks, 'index_body', side_effect=lambda: index_body().replace('</article>', '<p>Odds</p></article>'))),
            ('test_team_names_are_escaped', patch.object(nfl_weeks, 'e', side_effect=str)),
        ]
        self.assertCountEqual([method for method, _ in mutations],
                              unittest.defaultTestLoader.getTestCaseNames(NFLWeeksTests))
        for method, mutation in mutations:
            with self.subTest(test=method), mutation:
                result = unittest.TestResult()
                NFLWeeksTests(method).run(result)
                self.assertFalse(result.errors, result.errors)
                self.assertTrue(result.failures, f'mutation survived: {method}')


if __name__ == '__main__':
    unittest.main()
