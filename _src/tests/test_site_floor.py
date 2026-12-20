"""Check the generated files and reject broken copies without changing the site."""
from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

SOURCE = Path(__file__).resolve().parents[1]
SITE = SOURCE.parent
sys.path.insert(0, str(SOURCE))

import build
import check
import og
from content import CLAIMS, FACTS, NFL_LICENSE_LABEL
from old_urls import RESTORED
from page_rules import Document, Node, clean
from alternatives import ALTERNATIVE_PAGES, ALTERNATIVE_PATHS
from build import SEARCH_PAGES
from pages import DATA_PAGES, PLAYER_DATA_PAGES


def sitemap_dates(text):
    ns = {'s': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
    return {u.find('s:loc', ns).text: u.find('s:lastmod', ns).text for u in ET.fromstring(text)}


def text_content(node):
    return ''.join(text_content(child) if isinstance(child, Node) else child for child in node.children)


class SiteFloorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.published = {rel: (SITE / rel).read_text() for rel in check.published_paths()}

    def assert_rejected(self, rel, broken, issue):
        original = self.published[rel]
        self.assertNotEqual(original, broken)
        with patch.dict(self.published, {rel: broken}):
            self.assertTrue(any(f.startswith(rel + ':') and issue in f for f in check.floor_issues(self.published)))
        self.assertEqual(self.published[rel], original)
        self.assertEqual(check.floor_issues(self.published), [])

    def test_only_the_plausible_options_line_in_home_js_may_use_props(self):
        options = '      const options = { props: { page: location.pathname, button } };\n'
        home = self.published['home.js']
        self.assertIn(options, home)
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(check.main(), 0, output.getvalue())
        self.assertEqual(output.getvalue().strip(), 'SITE GREEN')

        page = 'privacy/index.html'
        script = 'streak-checker/checker.js'
        read = Path.read_text
        for rel, changed in (
                ('home.js', home + '// props\n'),
                ('home.js', home + 'const copy = { props: {} };\n'),
                ('home.js', home + options),
                (page, self.published[page].replace('</main>', '<p>props</p></main>', 1)),
                (script, self.published[script] + options)):
            with self.subTest(file=rel), patch.object(
                    Path, 'read_text', lambda p: changed if p == SITE / rel else read(p)):
                with redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(check.main(), 1)
                self.assertRegex(output.getvalue(), rf"(?m)^FAIL {re.escape(rel)}:\d+: banned word 'props'$")

    def test_robots_has_a_separate_allow_group_for_each_bot(self):
        robots = self.published['robots.txt']
        bots = ['*', 'Googlebot', 'Bingbot', 'Applebot', 'GPTBot', 'OAI-SearchBot', 'ChatGPT-User',
                'ClaudeBot', 'Claude-SearchBot', 'Claude-User', 'PerplexityBot']
        *groups, sitemap = robots.strip().split('\n\n')
        self.assertEqual([g.splitlines() for g in groups], [[f'User-agent: {bot}', 'Allow: /'] for bot in bots])
        self.assertEqual(sitemap, f'Sitemap: {build.ORIGIN}/sitemap.xml')
        self.assertNotIn('disallow', robots.lower())
        for broken in (robots.replace('User-agent: Applebot\nAllow: /\n\n', ''),
                       robots.replace('Allow: /', 'Disallow: /', 1),
                       robots.replace(build.ORIGIN, 'https://wrong.example')):
            self.assert_rejected('robots.txt', broken, 'crawler groups or sitemap URL')

    def test_social_card_has_safe_margins_and_is_repeatable(self):
        from PIL import Image, ImageChops
        source = SITE / 'og.png'
        data = source.read_bytes()
        self.assertLess(len(data), 300_000)
        with Image.open(source) as card:
            self.assertEqual((card.format, card.size), ('PNG', (1200, 630)))
            background = Image.new('RGB', card.size, card.getpixel((0, 0)))
            left, top, right, bottom = ImageChops.difference(card, background).getbbox()
            self.assertTrue(left >= 60 and top >= 60 and right <= 1140 and bottom <= 570)
        with tempfile.TemporaryDirectory() as directory:
            copy = Path(directory) / 'og.png'
            colours = og.palette(SITE / 'style.css')
            for _ in range(2):
                og.draw_card(copy, build.NAME, colours)
                self.assertEqual(copy.read_bytes(), data)
        with io.BytesIO() as wrong:
            Image.new('RGB', (1200, 629)).save(wrong, format='PNG')
            self.assertEqual(check.image_issues('og.png', wrong.getvalue(), og.SIZE, og.MAX_BYTES),
                             ['og.png: expected a 1200x630 PNG'])
        self.assertEqual(check.image_issues('og.png', data.ljust(300_000, b'\0'), og.SIZE, og.MAX_BYTES),
                         ['og.png: must be under 300000 bytes'])
        self.assertEqual(check.image_issues('og.png', data, og.SIZE, og.MAX_BYTES), [])

    def test_icon_is_resized_from_the_existing_mark(self):
        from PIL import Image
        data = (SITE / 'icon-192.png').read_bytes()
        with Image.open(SITE / 'icon-512.png') as original, Image.open(io.BytesIO(data)) as icon:
            self.assertEqual((icon.format, icon.size), ('PNG', (192, 192)))
            expected = original.resize((192, 192), Image.Resampling.LANCZOS)
            self.assertEqual(icon.tobytes(), expected.tobytes())
        self.assertEqual(check.image_issues('icon-192.png', (SITE / 'icon-512.png').read_bytes(), (192, 192)),
                         ['icon-192.png: expected a 192x192 PNG'])
        self.assertEqual(check.image_issues('icon-192.png', data, (192, 192)), [])

    def test_every_head_has_social_metadata_theme_colour_and_icons(self):
        bg = re.search(r'--bg:\s*(#[0-9a-f]{6})', (SITE / 'style.css').read_text())[1]
        for rel, source in self.published.items():
            if not rel.endswith('.html'):
                continue
            with self.subTest(page=rel):
                head, = Document(source).root.all('head')
                meta = {m.attrs.get('property', m.attrs.get('name')): m.attrs.get('content') for m in head.all('meta')}
                links = {n.attrs['href']: n.attrs for n in head.all('link')}
                is_article = (rel.split('/')[0] in {p['slug'] for p in SEARCH_PAGES}
                              or rel.startswith(('nfl-team-scoring/', 'nfl-player-stats/'))
                              # 11fedf59:_src/archive.py renders the recovered pages as Articles.
                              or rel in ALTERNATIVE_PATHS or rel in RESTORED
                              or rel == 'nfl-player-runs/index.html')
                expected_type = 'article' if is_article else 'website'
                self.assertEqual(meta['og:type'], expected_type)
                self.assertEqual(meta['og:title'], clean(head.all('title')[0].text()))
                self.assertEqual(meta['og:description'], meta['description'])
                self.assertEqual(meta['og:url'], build.ORIGIN + '/' + rel.removesuffix('index.html'))
                self.assertEqual(meta['og:image'], build.ORIGIN + '/og.png')
                self.assertEqual((meta['og:image:width'], meta['og:image:height']), ('1200', '630'))
                self.assertEqual(meta['twitter:card'], 'summary_large_image')
                self.assertEqual(meta['theme-color'], bg)
                self.assertEqual(links['/icon-192.png']['sizes'], '192x192')
                self.assertEqual(links['/icon-192.png']['type'], 'image/png')
                self.assertTrue({'/favicon.ico', '/icon.svg', '/apple-touch-icon.png'} <= links.keys())
        home = self.published['index.html']
        for good, bad, issue in [('og.png', 'wrong.png', 'og:image'),
                                 ('summary_large_image', 'summary', 'twitter:card'),
                                 (f'content="{bg}"', 'content="#ffffff"', 'theme-color'),
                                 ('sizes="192x192"', 'sizes="512x512"', '192x192 icon link')]:
            self.assert_rejected('index.html', home.replace(good, bad, 1), issue)
        runs = 'nfl-player-runs/index.html'
        self.assert_rejected(runs, self.published[runs].replace('content="article"', 'content="website"', 1), 'og:type')

    def test_single_home_faq_matches_the_schema_and_links(self):
        home = self.published['index.html']
        doc = Document(home).root
        main, = doc.all('main')
        sections = [s.attrs.get('id') for s in main.all('section')]
        self.assertEqual(sections.index('faq') + 1, sections.index('search-pages'))
        faq, = [s for s in main.all('section') if s.attrs.get('id') in ('faq', 'questions', 'search-faq')]
        rows = []
        for detail in faq.all('details'):
            title, = detail.all('summary')
            answer, = detail.classes('home-faq-answer')
            links = [a.attrs['href'] for p in detail.classes('home-faq-link') for a in p.all('a')]
            text = ' '.join(clean(text_content(p)) for p in answer.all('p'))
            rows.append((clean(title.text()), text, links))
        self.assertEqual(rows, [
            ('Can I get BookBreaker now?', 'Not yet. BookBreaker is in development. There is no download and no launch date.', []),
            ('Do I need an account?', CLAIMS['local']['text'], []),
            ('What does held up later mean?',
             'It means counting later games after similar past rates, with rules that keep future scores out of the past spot choice. '
             + CLAIMS['held']['text'], []),
            ('What happens after the first year?', CLAIMS['price']['text'] + ' ' + CLAIMS['keep']['text'], []),
            ('Are these player results?', CLAIMS['player-data']['text'], []),
            ('Who makes it?', 'Matthew Kerr, a solo software maker in Grand Rapids, Michigan, through Kerr & Company. '
             f'Email {build.EMAIL}.', []),
            *[(p['title'], p['answer'], [f'/{p["slug"]}/']) for p in SEARCH_PAGES],
        ])
        schemas = [json.loads(s.text()) for s in doc.all('script') if s.attrs.get('type') == 'application/ld+json']
        company = {'@type': 'Organization', 'name': 'Kerr & Company', 'url': 'https://kerrandcompanyholdings.com/'}
        context = {'@context': 'https://schema.org'}
        self.assertEqual(schemas, [
            {**context, **company},
            {**context, '@type': 'WebSite', 'name': 'BookBreaker', 'url': build.ORIGIN + '/'},
            {**context, '@type': 'WebPage', 'url': build.ORIGIN + '/', 'dateModified': '2026-12-10'},
            {**context, '@type': 'Person', 'name': 'Matthew Kerr', 'worksFor': company},
            {**context, '@type': 'FAQPage', 'mainEntity': [
                {'@type': 'Question', 'name': title, 'acceptedAnswer': {'@type': 'Answer', 'text': answer}}
                for title, answer, _ in rows
            ]},
        ])
        # The December 20 link restriction keeps the Organization identity but no outbound anchor.
        self.assertNotIn(company['url'], [a.attrs['href'] for a in doc.all('a')])
        self.assertEqual(home.count('<p>Made by Kerr &amp; Company</p>'), 1)
        answer = SEARCH_PAGES[0]['answer']
        self.assert_rejected('index.html', home.replace(json.dumps(answer), '"Different answer."', 1), 'JSON-LD')
        self.assert_rejected('index.html', home.replace(f'<p>{answer}</p>', '<p>Different answer.</p>', 1), 'FAQ count')
        faq_source = build.home_faq(build.NAME)
        self.assert_rejected('index.html', home.replace(faq_source, faq_source + '\n' + faq_source), 'FAQ count')
        extra = '<section><h2>More questions</h2><div class="faq"><details><summary>Why?</summary></details></div></section>'
        self.assert_rejected('index.html', home.replace('</main>', extra + '</main>'), 'FAQ count')
        moved = home.replace(faq_source, '').replace('<section class="sec reveal home-final"', faq_source +
                                                     '\n<section class="sec reveal home-final"')
        self.assert_rejected('index.html', moved, 'position')

    def test_llms_covers_the_guides_plans_tool_methods_and_sources(self):
        text = self.published['llms.txt']
        self.assertGreaterEqual(len(text.encode('utf-8')), 8000)
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        self.assertEqual(len(set(lines)), len(lines))
        for p in [*SEARCH_PAGES, *ALTERNATIVE_PAGES]:
            answer = p.get('llms_answer', p['answer'])
            self.assertIn(f'[{p["title"]}]({build.ORIGIN}/{p["slug"]}/)\n\n{answer}', text)
        for key in ('price', 'keep', 'local', 'counts'):
            self.assertIn(CLAIMS[key]['text'], text)
        for key in ('bands', 'spots', 'horizon', 'pool'):
            self.assertIn(FACTS[f'method-{key}']['text'], text)
        players = json.loads(self.published['streak-checker/nfl.json'])['players']
        for snippet in (f'{len(players)} NFL quarterbacks', f'{len(SEARCH_PAGES) + len(ALTERNATIVE_PAGES)} guide pages',
                        f'{len(DATA_PAGES)} team scoring pages', f'{len(PLAYER_DATA_PAGES)} player stats pages',
                        'Mac and Windows', 'no download or launch date', 'Wilson calculation', 'nflverse',
                        NFL_LICENSE_LABEL, f'Contact: {build.EMAIL}', f'Checked: {build.CHECKED}'):
            self.assertIn(snippet, text)
        for broken in (text.encode('utf-8')[:7990].decode('utf-8', errors='ignore'), text + lines[-1] + '\n'):
            self.assert_rejected('llms.txt', broken, 'no repeated content lines')

    def test_support_has_the_contact_instructions_and_sitewide_links(self):
        rel = 'support/index.html'
        support = self.published[rel]
        body, = Document(support).root.all('main')
        email, = body.all('a')
        self.assertEqual(email.attrs['href'], f'mailto:{build.EMAIL}')
        for phrase in ('page or tool', 'what you typed', 'computer and browser', 'still in development',
                       'nothing to download or activate'):
            self.assertIn(phrase, clean(body.text()))
        for path, source in self.published.items():
            if path.endswith('.html'):
                footer, = Document(source).root.all('footer')
                self.assertEqual([clean(a.text()) for a in footer.all('a') if a.attrs['href'] == '/support/'],
                                 ['Support'], path)
        self.assertIn(f'[Support]({build.ORIGIN}/support/)', self.published['llms.txt'])
        self.assert_rejected(rel, support.replace(build.EMAIL, 'wrong@example.com', 1), 'support details')
        self.assert_rejected('404.html', self.published['404.html'].replace('<p><a href="/support/">Support</a></p>', ''),
                             'support link in footer')

    def test_about_has_only_the_existing_facts_and_links(self):
        rel = 'about/index.html'
        original = self.published[rel]
        home = Document(self.published['index.html']).root
        answers = {clean(d.all('summary')[0].text()): clean(text_content(d.classes('home-faq-answer')[0]))
                   for d in home.classes('faq')[0].all('details')}
        maker, email = answers['Who makes it?'].split(' Email ')
        credit, = home.classes('home-data-credit')[0].all('li')
        status = answers[f'Can I get {build.NAME} now?'].removeprefix('Not yet. ').replace(' and no launch date.', '.')
        privacy_support = 'Privacy · Support'

        def verify(source):
            body, = Document(source).root.all('main')
            article, = body.all('article')
            self.assertEqual(clean(text_content(body)), clean(text_content(article)))
            elements = [node for node in article.children if isinstance(node, Node)]
            self.assertEqual([(n.tag, clean(text_content(n))) for n in elements],
                             [('h1', f'About {build.NAME}'), ('p', maker), ('p', status),
                              ('ul', clean(text_content(credit))), ('p', 'Email ' + email), ('p', privacy_support)])
            self.assertEqual([a.attrs['href'] for a in article.all('a')],
                             [*(a.attrs['href'] for a in credit.all('a')), f'mailto:{build.EMAIL}', '/privacy/', '/support/'])
            self.assertEqual(body.all('img') + body.all('svg'), [])

        with self.assertRaises(AssertionError):
            verify(original.replace('</article>', '<p>Extra fact.</p></article>'))
        verify(original)

    def test_about_is_listed_once_and_in_each_company_footer(self):
        def verify():
            url = build.ORIGIN + '/about/'
            sitemap = self.published['sitemap.xml']
            self.assertEqual(sitemap.count(f'<loc>{url}</loc>'), 1)
            self.assertEqual(self.published['llms.txt'].count(f'[About]({url})'), 1)
            for path, source in self.published.items():
                if not path.endswith('.html'):
                    continue
                footer, = Document(source).root.all('footer')
                company, = [head for head in footer.classes('foot-head') if clean(head.text()) == 'Company']
                company_group, = [group for group in footer.classes('foot-grid')[0].children
                                  if isinstance(group, Node) and company in group.children]
                links = [a for a in footer.all('a') if a.attrs['href'] == '/about/']
                self.assertEqual([clean(a.text()) for a in links], ['About'], path)
                self.assertIn(links[0], company_group.all('a'), path)
                self.assertNotIn(build.COMPANY_URL, [a.attrs['href'] for a in footer.all('a')], path)
                self.assertEqual(clean(company_group.text()).count('Made by Kerr & Company'), 1, path)

        broken = self.published['404.html'].replace('<p><a href="/about/">About</a></p>', '')
        with patch.dict(self.published, {'404.html': broken}), self.assertRaises(AssertionError):
            verify()
        verify()

    def test_lastmod_moves_only_for_the_changed_page(self):
        before = sitemap_dates(self.published['sitemap.xml'])
        url = build.ORIGIN + '/support/'
        self.assertEqual(before[url], '2026-11-30')
        changed = {**build.CORE_MODIFIED, '/support/': '2026-12-01'}
        updated_support = build.support(build.NAME).replace('which page or tool', 'which tool or page')
        with tempfile.TemporaryDirectory() as folder:
            site = Path(folder)
            with patch.object(build, 'SITE', site), patch.object(build, 'CORE_MODIFIED', changed), \
                    patch.object(build, 'support', return_value=updated_support), redirect_stdout(io.StringIO()):
                build.main()
            self.assertIn(updated_support, (site / 'support/index.html').read_text())
            self.assertEqual((site / 'pricing/index.html').read_text(), self.published['pricing/index.html'])
            after = sitemap_dates((site / 'sitemap.xml').read_text())
        self.assertEqual(after, {**before, url: '2026-12-01'})
        self.assert_rejected('sitemap.xml', self.published['sitemap.xml'].replace(
            f'<loc>{url}</loc><lastmod>{before[url]}</lastmod>', f'<loc>{url}</loc>'), 'lastmod dates')


if __name__ == '__main__':
    unittest.main()
