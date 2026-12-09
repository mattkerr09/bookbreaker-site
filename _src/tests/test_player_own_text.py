"""Check the game-log copy and compare the rebuilt player pages offline."""
from __future__ import annotations

import html
import re
import sys
import unicodedata
import unittest
from collections import Counter
from itertools import combinations
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))

from build import CSS, og, page
from nfl_players import (OPPONENT_CAVEATS, SEASON_CAVEATS, WILSON_CAVEATS, english_list, player_body,
                         player_index_body, player_reports)
from page_rules import Document, clean
from pages import PLAYER_DATA_PAGES, PLAYER_INDEX, PLAYER_PAGES, PLAYER_PATHS
from player_data import read_2026_rows, read_player_rows

WATCH = .34
MAIN = re.compile(r'<main\b[^>]*>(.*?)</main>', re.S | re.I)


def player_trigrams(source: str) -> set[str]:
    # Apply the prose and shingle rules from the shared similarity check to each main.
    main = MAIN.search(source)[1]
    main = re.sub(r'<(script|style|head|nav|footer|header)[^>]*>.*?</\1>', ' ', main, flags=re.S | re.I)
    main = re.sub(r'<!--.*?-->', ' ', main, flags=re.S)
    text = html.unescape(re.sub(r'<[^>]+>', ' ', main))
    text = unicodedata.normalize('NFC', text.casefold())
    words = ''.join(c if c.isalnum() or unicodedata.category(c).startswith('M') else ' ' for c in text).split()
    return {' '.join(words[i:i + 3]) for i in range(len(words) - 2)}


def player_pairs(pages: dict[str, str]):
    sets = {path: player_trigrams(source) for path, source in pages.items()}
    for a, b in combinations(sets, 2):
        common = len(sets[a] & sets[b])
        union = len(sets[a]) + len(sets[b]) - common
        yield common / union if union else 0.0, a, b


class PlayerOwnTextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reports = player_reports()
        ground = og.palette(CSS)['bg']
        cls.pages = {}
        for config in PLAYER_DATA_PAGES:
            slug = config['slug']
            body = (player_index_body(cls.reports) if config == PLAYER_INDEX
                    else player_body(config, cls.reports[config['player_id']]))
            cls.pages[slug + '/index.html'] = page(f'/{slug}/', config['title'], config['description'], body,
                                                  'search', ground=ground)

    def test_all_rebuilt_player_pages_below_watch(self):
        def verify(pages):
            self.assertEqual(set(pages), set(PLAYER_PATHS))
            score, a, b = max(player_pairs(pages))
            self.assertLess(score, WATCH, f'{score:.6f} for {a} and {b}')

        verify(self.pages)
        first, second = PLAYER_PATHS[1:3]
        broken = dict(self.pages)
        copied = MAIN.search(self.pages[first])[0]
        broken[second] = MAIN.sub(lambda _: copied, broken[second])
        with self.assertRaisesRegex(AssertionError, r'1\.000000 for'):
            verify(broken)

    def test_two_sentences_from_the_log_belong_to_each_player(self):
        def verify(pages):
            notes = {}
            for path in PLAYER_PATHS[1:]:
                doc = Document(pages[path]).root
                lead = doc.classes('player-observation')[0]
                answers = doc.classes('search-faq')[0].all('p')
                notes[path] = {sentence.casefold() for p in [lead, *answers]
                               for sentence in re.split(r'(?<=\.)\s+', clean(p.text())) if sentence.endswith('.')}
            counts = Counter(sentence for sentences in notes.values() for sentence in sentences)
            for path, sentences in notes.items():
                self.assertGreaterEqual(sum(counts[s] == 1 for s in sentences), 2, path)

        verify(self.pages)
        first, second = PLAYER_PATHS[1:3]
        broken = dict(self.pages)
        for tag in (r'<p class="player-observation">.*?</p>', r'<section class="search-faq">.*?</section>'):
            copied = re.search(tag, self.pages[first], flags=re.S)[0]
            broken[second] = re.sub(tag, lambda _: copied, broken[second], flags=re.S)
        with self.assertRaisesRegex(AssertionError, '0 not greater than or equal to 2'):
            verify(broken)

    def test_notes_match_recounted_2025_logs(self):
        # These fixed facts were recounted from the 2025 weekly player CSV.
        expected = {
            'brock-purdy': ('6 weeks with no entry', '586 yards in 2 games', '1,581 in 7 after it'),
            'courtland-sutton': ('62-yard median began with 62 receiving yards', 'finished the 4-game run',
                                 '323 yards across it'),
            'joe-flacco': ('815 passing yards in 4 games with the Cleveland Browns',
                           '1,664 in 9 with the Cincinnati Bengals', 'Week 7 averaged 42.0 pass attempts',
                           '23.4 per game across his last 7'),
            'tanner-conner': ('30.8% of his 91 yards', '28 receiving yards against the Cleveland Browns in Week 7',
                             'changed by more than 10.5 yards between games 4 times out of 7', '22-yard drop'),
            'troy-franklin': ('Weeks 2 and 8 each gave him 89 receiving yards', '178 of his 709 yards, or 25.1%'),
        }

        def verify(pages):
            for slug, snippets in expected.items():
                doc = Document(pages[f'nfl-player-stats/{slug}/index.html']).root
                notes = doc.classes('player-observation') + doc.classes('search-faq')
                visible = ' '.join(clean(note.text()) for note in notes)
                for snippet in snippets:
                    self.assertIn(snippet, visible, slug)

        verify(self.pages)
        broken = dict(self.pages)
        path = 'nfl-player-stats/joe-flacco/index.html'
        broken[path] = broken[path].replace('815 passing yards in 4', '816 passing yards in 4')
        with self.assertRaisesRegex(AssertionError, '815 passing yards'):
            verify(broken)

    def test_week_lists_read_like_english(self):
        cases = [
            ('2 8', '2 and 8'),
            ('2 8 11', '2, 8 and 11'),
            ('2 8 11 14', '2, 8, 11 and 14'),
        ]

        def verify(joiner):
            for weeks, expected in cases:
                self.assertEqual(joiner(iter(weeks.split())), expected)

        verify(english_list)
        with self.assertRaisesRegex(AssertionError, '2 and 8'):
            verify(', '.join)

    def test_home_and_away_gaps_explain_the_opponents(self):
        def verify(pages):
            used = set()
            for p in PLAYER_PAGES:
                path = p['slug'] + '/index.html'
                doc = Document(pages[path]).root
                games = self.reports[p['player_id']]['games']
                home, away = ({g['opponent'] for g in games if g['site'] == side} for side in ('home', 'away'))
                if home and away:
                    notes = doc.classes('player-split')
                    self.assertEqual(len(notes), 1, path)
                    text = clean(notes[0].text())
                    if home == away:
                        self.assertIn('He faced the same teams at home and away.', text, path)
                    else:
                        matches = [note for note in OPPONENT_CAVEATS if note in text]
                        self.assertEqual(len(matches), 1, f'different opponents note missing for {path}')
                        used.update(matches)
            self.assertGreater(len(used), 1)

        verify(self.pages)
        path = PLAYER_PATHS[1]
        broken = dict(self.pages)
        for caveat in OPPONENT_CAVEATS:
            broken[path] = broken[path].replace(html.escape(caveat), '')
        with self.assertRaisesRegex(AssertionError, 'different opponents note missing'):
            verify(broken)

    def test_marks_and_bands_explain_that_2026_had_no_say(self):
        def verify(pages):
            used = set()
            for p in PLAYER_PAGES:
                path = p['slug'] + '/index.html'
                doc = Document(pages[path]).root
                report = self.reports[p['player_id']]
                held = doc.classes('held-card')[0]
                band_line = clean(held.all('p')[1].text()).casefold().split(' · ')[1]
                self.assertIn(report['later']['band'].lower(), band_line, path)
                self.assertRegex(band_line, r'\b(?:last|final|closing)\b')
                self.assertRegex(band_line, rf'\b{report["last"]["n"]}\b')
                self.assertIn('2025', band_line, path)
                cards = [held]
                if report['now_rate'] is not None:
                    cards.append(doc.classes('now-card')[0])
                for card in cards:
                    text = clean(card.text())
                    matches = [note for note in SEASON_CAVEATS if note in text]
                    self.assertEqual(len(matches), 1, f'2026 note missing for {path} in {card.attrs["class"]}')
                    used.update(matches)
            self.assertGreater(len(used), 1)

        verify(self.pages)
        p = next(p for p in PLAYER_PAGES if self.reports[p['player_id']]['now_rate'] is not None)
        path = p['slug'] + '/index.html'

        def remove_note(match):
            text = match[0]
            for caveat in SEASON_CAVEATS:
                text = text.replace(html.escape(caveat), '')
            return text

        for section in ('held-card', 'now-card'):
            broken = dict(self.pages)
            broken[path] = re.sub(rf'<section class="{section}">.*?</section>', remove_note, broken[path], flags=re.S)
            with self.assertRaisesRegex(AssertionError, f'2026 note missing .* in {section}'):
                verify(broken)
        broken = dict(self.pages)
        label = self.reports[p['player_id']]['later']['band'].lower()
        broken[path] = re.sub(r' · [^·]+ · Past spots with later games:',
                              f' · {label} band · Past spots with later games:', broken[path], count=1)
        with self.assertRaisesRegex(AssertionError, 'last'):
            verify(broken)

    def test_wilson_range_is_explained_on_every_player_page(self):
        def verify(pages):
            used = set()
            for path in PLAYER_PATHS[1:]:
                doc = Document(pages[path]).root
                notes = doc.classes('player-range-note')
                self.assertEqual(len(notes), 1, path)
                caveat = clean(notes[0].text())
                self.assertIn(caveat, WILSON_CAVEATS, f'Wilson range note missing for {path}')
                used.add(caveat)
            self.assertGreater(len(used), 1)

        verify(self.pages)
        path = PLAYER_PATHS[1]
        broken = dict(self.pages)
        broken[path] = re.sub(r'(<p class="player-range-note">).*?</p>', r'\1</p>', broken[path])
        with self.assertRaisesRegex(AssertionError, 'Wilson range note missing'):
            verify(broken)

    def test_sparse_and_zero_median_logs(self):
        p = next(p for p in PLAYER_PAGES if self.reports[p['player_id']]['now'])
        identity = p['player_id']
        rows = [row for row in read_player_rows() if row['player_id'] == identity and row['season'] == '2025'][:2]
        now = [row for row in read_2026_rows() if row['player_id'] == identity][:1]
        zero_rows = [dict(row, **{p['stat']: '0'}) for row in rows]

        def verify(source, log_size, lede):
            doc = Document(source).root
            self.assertIn(lede, clean(doc.classes('lede')[0].text()))
            self.assertEqual(len(doc.all('tbody')[0].all('tr')), log_size or len(now))
            self.assertEqual(len(doc.all('table')), 2 if log_size else 1)
            self.assertEqual(len(doc.classes('now-card')[0].all('tbody')[0].all('tr')), len(now))
            self.assertEqual(doc.classes('trend-card') + doc.classes('held-card'), [])
            self.assertNotRegex(clean(doc.text()), r'Wilson|Reached|(?<!\d)0%|infinite')

        cases = [
            (p, [], 'has no games'),
            (p, rows[:1], 'his only listed game'),
            (dict(p, median=0), zero_rows, '0 ' + p['stat'].replace('_', ' ') + ' across 2 recorded games'),
        ]
        for config, history, lede in cases:
            with self.subTest(games=len(history)):
                report = player_reports(history, [config], now)[identity]
                source = player_body(config, report)
                verify(source, len(history), lede)
                broken = source.replace(lede, lede + '. Wilson 95% range: 0% to 100%')
                with self.assertRaisesRegex(AssertionError, 'Wilson'):
                    verify(broken, len(history), lede)


if __name__ == '__main__':
    unittest.main()
