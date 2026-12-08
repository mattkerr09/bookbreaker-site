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
from nfl_players import player_body, player_index_body, player_reports
from page_rules import Document, clean
from pages import PLAYER_DATA_PAGES, PLAYER_INDEX, PLAYER_PATHS

WATCH = .35
MAIN = re.compile(r'<main\b[^>]*>(.*?)</main>', re.S | re.I)


def player_trigrams(source: str) -> set[str]:
    # The prose and shingle rules from ops/bin/similarity-gate.py, on every main.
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
        reports = player_reports()
        ground = og.palette(CSS)['bg']
        cls.pages = {}
        for config in PLAYER_DATA_PAGES:
            slug = config['slug']
            body = (player_index_body(reports) if config == PLAYER_INDEX
                    else player_body(config, reports[config['player_id']]))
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
            'troy-franklin': ('Weeks 2, 8 each gave him 89 receiving yards', '178 of his 709 yards, or 25.1%'),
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


if __name__ == '__main__':
    unittest.main()
