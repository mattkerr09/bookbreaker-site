"""Check the event tags on the published checker links."""
from pathlib import Path
import sys
import unittest

SOURCE = Path(__file__).resolve().parents[1]
SITE = SOURCE.parent
sys.path.insert(0, str(SOURCE))

from page_rules import Document
from pages import PUBLISHED

EVENT_PREFIX = 'plausible-event-name='


class CountedCheckerLinksTests(unittest.TestCase):
    def test_home_has_exactly_four_tagged_checker_links(self):
        html = (SITE / 'index.html').read_text()
        root = Document(html).root
        self.assertEqual(html.count(EVENT_PREFIX), 4)
        for event, count, href in [
                ('Free+checker+nav', 1, '#free-checker'),
                ('Free+checker+button', 2, '#free-checker'),
                ('Full+checker', 1, '/streak-checker/')]:
            with self.subTest(event=event):
                links = root.classes(EVENT_PREFIX + event)
                self.assertEqual([(node.tag, node.attrs.get('href')) for node in links], [('a', href)] * count)

    def test_other_published_pages_have_no_event_tags(self):
        for page in PUBLISHED:
            if page.endswith('.html') and page != 'index.html':
                self.assertNotIn(EVENT_PREFIX, (SITE / page).read_text(), page)


if __name__ == '__main__':
    unittest.main()
