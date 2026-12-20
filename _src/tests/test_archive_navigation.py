"""The archive must be browsable from the static home page without redirects."""
from itertools import combinations
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

SITE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SITE / '_src'))

import archive
import build
import check
from old_urls import REDIRECTS, RESTORED
from page_rules import Document, clean, jaccard, shingles


def links(path, tag):
    page = Document((SITE / path.lstrip('/') / 'index.html').read_text()).root
    section, = page.all(tag)
    return {a.attrs['href'] for a in section.all('a', 'href') if clean(a.text())}


class ArchiveNavigationTests(unittest.TestCase):
    def test_published_articles_match_the_host_and_exclude_aliases(self):
        published = check.published_paths()
        self.assertEqual(len(published), len(set(published)))
        self.assertEqual(set(published) & (RESTORED.keys() | REDIRECTS.keys()), set(RESTORED))
        with patch.object(check, 'OWN_HOST', 'other.example'):
            self.assertFalse(set(check.published_paths()) & (RESTORED.keys() | REDIRECTS.keys()))

    def test_home_footer_reaches_every_article_through_its_section(self):
        footer = links('/', 'footer')
        indexes = {'/calculators/', '/guides/', '/sportsbooks/', '/vs/', '/offers/'}
        self.assertFalse(indexes - footer)
        targets = {index: links(index, 'main') for index in indexes}
        reached = indexes.union(*targets.values())
        self.assertFalse(set(RESTORED.values()) - reached)
        self.assertFalse({'/' + rel.removesuffix('index.html') for rel in REDIRECTS} & reached)
        for prefix, index in (('/for/', '/guides/'), ('/best/', '/vs/'), ('/promo-codes/', '/offers/')):
            self.assertTrue({url for url in RESTORED.values() if url.startswith(prefix)} <= targets[index])

    def test_footer_only_links_to_indexes_built_for_this_origin(self):
        def render():
            return build.page('/', 'Test', 'Test', '', 'home', ground='#000000').split('<footer>')[1]

        self.assertEqual(render(), (SITE / 'index.html').read_text().split('<footer>')[1])
        with patch.object(build, 'ORIGIN', 'https://other.example'):
            footer = render()
            for index in archive.INDEXES:
                self.assertNotIn(f'href="{index}"', footer)

    def test_only_the_directory_href_is_exempt_from_the_home_word_scan(self):
        def matches(html):
            return check.BANNED.findall(check.scan_archive_fields('index.html', html))

        self.assertEqual(matches('<a href="/sportsbooks/">Gaming directory by state</a>'), [])
        self.assertEqual(matches('<a href="/sportsbooks/">sportsbook</a>'), ['sportsbook'])
        self.assertEqual(matches('<a href="/sportsbooks/nj/">New Jersey</a>'), ['sportsbook'])
        self.assertEqual(matches('<meta content="/sportsbooks/">'), ['sportsbook'])

    def test_state_records_have_distinct_text(self):
        records = {url: shingles((SITE / url[1:] / 'index.html').read_text()) for url in archive.STATES}
        for left, right in combinations(records, 2):
            with self.subTest(left=left, right=right):
                self.assertLess(jaccard(records[left], records[right]), 0.5)
