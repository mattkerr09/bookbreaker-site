"""The Streakgauge launch build: same pages, new name and origin, nothing of the old name left, and its gate bites."""
from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageChops

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))

import launch  # noqa: E402
import og  # noqa: E402
from build import NAME as CURRENT_NAME, ORIGIN  # noqa: E402
from pages import PUBLISHED  # noqa: E402
from page_rules import Document, clean  # noqa: E402


class LaunchBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        cls.out = Path(cls.directory.name) / 'site'
        with contextlib.redirect_stdout(io.StringIO()):
            launch.make(cls.out)

    def test_gate_is_green_and_every_page_is_built(self):
        self.assertEqual(launch.gate(self.out), [])
        for rel in PUBLISHED:
            self.assertTrue((self.out / rel).exists(), rel)
        self.assertEqual((self.out / 'CNAME').read_text(), 'streakgauge.com\n')
        self.assertIn('Sitemap: https://streakgauge.com/sitemap.xml', (self.out / 'robots.txt').read_text())

    def test_player_runs_page_is_built_once(self):
        target = self.out / 'nfl-player-runs/index.html'
        canonical = f'<link rel="canonical" href="{launch.NEW_ORIGIN}/nfl-player-runs/">'
        pages = {p: p.read_text() for p in self.out.rglob('*.html')}

        def verify(sources):
            matches = [p for p, source in sources.items() for _ in range(source.count(canonical))]
            self.assertEqual(matches, [target])

        with self.assertRaises(AssertionError):
            verify({p: source for p, source in pages.items() if p != target})
        verify(pages)

    def test_team_checker_page_is_built_once(self):
        target = self.out / 'nfl-team-points-checker/index.html'
        canonical = f'<link rel="canonical" href="{launch.NEW_ORIGIN}/nfl-team-points-checker/">'
        pages = {p: p.read_text() for p in self.out.rglob('*.html')}

        def verify(sources):
            matches = [p for p, source in sources.items() for _ in range(source.count(canonical))]
            self.assertEqual(matches, [target])

        with self.assertRaises(AssertionError):
            verify({p: source for p, source in pages.items() if p != target})
        verify(pages)

    def test_name_origin_and_analytics_moved(self):
        page = self.out / 'index.html'
        home = page.read_text()
        self.assertIn('<link rel="canonical" href="https://streakgauge.com/">', home)
        # bookbreaker.bet's analytics script must not travel; streakgauge.com gets its own when the domain exists.
        for path in (page, self.out / 'support/index.html'):
            self.assertNotIn('pa-Sr_NO40JITys6wqFyAiaf', path.read_text())
            self.assertNotIn('plausible', path.read_text())
        brand, = Document(home).root.classes('brand')
        self.assertEqual(clean(brand.text()), launch.NAME)
        self.assertNotIn('msvalidate.01', home)
        self.assertIn(launch.build.sized_mark(launch.MARK), home)
        self.assertIn(f'Plain facts about {launch.NAME}', home)
        self.assertIn(f'Can I get {launch.NAME} now?', home)
        self.assertEqual((self.out / 'home.js').read_text(), launch.build.HOME_SCRIPT.read_text())
        llms = (self.out / 'llms.txt').read_text()
        self.assertTrue(llms.startswith('# Streakgauge'))
        self.assertIn('(https://streakgauge.com/pricing/)', llms)
        read_text = Path.read_text

        def old_home_name(path, *args, **kwargs):
            if path == page:
                return home.replace(f'Plain facts about {launch.NAME}', f'Plain facts about {CURRENT_NAME}')
            return read_text(path, *args, **kwargs)

        with patch.object(Path, 'read_text', old_home_name):
            self.assertTrue(any(f.startswith('index.html: old name') for f in launch.gate(self.out)))
        self.assertEqual(launch.gate(self.out), [])

    def test_about_uses_the_launch_name_and_origin(self):
        path = self.out / 'about/index.html'
        original = path.read_text()
        url = launch.NEW_ORIGIN + '/about/'

        def verify(source):
            doc = Document(source).root
            main, = doc.all('main')
            self.assertEqual([clean(h.text()) for h in main.all('h1')], [f'About {launch.NAME}'])
            self.assertIn(f'{launch.NAME} is in development.', clean(main.text()))
            self.assertIn(f'Counts and ranges computed by {launch.NAME}.', clean(main.text()))
            self.assertIn(f'<link rel="canonical" href="{url}">', source)
            self.assertIn(f'<loc>{url}</loc>', (self.out / 'sitemap.xml').read_text())
            self.assertIn(f'[About]({url})', (self.out / 'llms.txt').read_text())
            self.assertIsNone(launch.OLD.search(source))

        with self.assertRaises(AssertionError):
            verify(original.replace(launch.NAME, CURRENT_NAME))
        verify(original)
        self.assertEqual(launch.gate(self.out), [])

    def test_crawler_and_card_use_the_launch_brand(self):
        robots = self.out / 'robots.txt'
        live = (SOURCE.parent / 'robots.txt').read_text()
        self.assertEqual(robots.read_text(), live.replace(ORIGIN, launch.NEW_ORIGIN))
        self.assertIn(f'content="{launch.NEW_ORIGIN}/og.png"', (self.out / 'index.html').read_text())
        card = self.out / 'og.png'
        colours = og.palette(self.out / 'style.css')
        with Image.open(card) as image, Image.open(SOURCE.parent / 'og.png') as old:
            self.assertEqual(image.size, (1200, 630))
            self.assertNotEqual(image.crop((60, 60, 500, 130)).tobytes(), old.crop((60, 60, 500, 130)).tobytes())
            self.assertIsNone(ImageChops.difference(image.crop((0, 130, 1200, 630)), old.crop((0, 130, 1200, 630))).getbbox())
        with tempfile.TemporaryDirectory() as folder:
            expected = Path(folder) / 'expected.png'
            og.draw_card(expected, CURRENT_NAME, colours)
            self.assertNotEqual(card.read_bytes(), expected.read_bytes())
            og.draw_card(expected, launch.NAME, colours)
            self.assertEqual(card.read_bytes(), expected.read_bytes())
        with Image.open(self.out / 'icon-192.png') as icon, Image.open(self.out / 'icon-512.png') as original:
            self.assertEqual(icon.tobytes(), original.resize((192, 192), Image.Resampling.LANCZOS).tobytes())

        read_text = Path.read_text

        def wrong_origin(path, *args, **kwargs):
            return live if path == robots else read_text(path, *args, **kwargs)

        with patch.object(Path, 'read_text', wrong_origin):
            self.assertTrue(any('robots.txt: crawler groups or sitemap URL' in failure for failure in launch.gate(self.out)))
        self.assertEqual(launch.gate(self.out), [])

    def test_gate_catches_a_leftover_name_and_a_missing_icon(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / 'site'
            with contextlib.redirect_stdout(io.StringIO()):
                launch.make(out)
            page = out / 'pricing' / 'index.html'
            page.write_text(page.read_text().replace('Streakgauge price', 'BookBreaker price', 1))
            (out / 'favicon.ico').unlink()
            script = out / 'streak-checker' / 'checker.js'
            script.write_text(script.read_text() + '\n// bookbreaker.bet\n')
            fails = launch.gate(out)
            self.assertTrue(any('old name' in f and 'pricing' in f for f in fails), fails)
            self.assertIn('missing favicon.ico', fails)
            self.assertTrue(any('old name' in f and 'checker.js' in f for f in fails), fails)

    def test_refuses_a_non_empty_folder(self):
        with self.assertRaises(SystemExit):
            launch.make(self.out)


if __name__ == '__main__':
    unittest.main()
