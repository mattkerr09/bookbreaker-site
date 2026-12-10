from __future__ import annotations

from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

import pytest

SOURCE = Path(__file__).resolve().parents[1]
SITE = SOURCE.parent
sys.path.insert(0, str(SOURCE))

from build import COMPANY_URL, EMAIL, ORIGIN
from check import BANNED, DOMAIN, published_paths
from content import CLAIMS, FACTS, NFL_LICENSE
from page_rules import Document, clean, jaccard, registry_issues, shingles
from stats import NFL_SOURCE


RIVALS = (
    ('propsmadness-alternative', 'madness', 'madness-filters', 'PropsMadness website', 'PropsMadness'),
    ('dimers-alternative', 'dimers', 'dimers-analysis', 'Dimers Pro subscription page', 'Dimers Pro'),
)
PRICE = re.compile(r'\$\d+(?:,\d{3})*(?:\.\d+)?')


@pytest.mark.parametrize('slug,rival,stats_fact,source_label,name', RIVALS)
def test_comparison_page(slug, rival, stats_fact, source_label, name):
    source = (SITE / slug / 'index.html').read_text()
    doc = Document(source).root
    canonical = [link.attrs['href'] for link in doc.all('link') if link.attrs.get('rel') == 'canonical']
    assert canonical == [f'{ORIGIN}/{slug}/']
    assert [clean(h.text()) for h in doc.all('h1')] == [f'{name} alternative for sports stats']
    assert not BANNED.search(DOMAIN.sub('', doc.text()))
    assert registry_issues(source, FACTS, CLAIMS) == []

    comparison, = doc.all('table')
    checks = comparison.all('tbody')[0].all('tr')
    keys = [f'{rival}-platform', stats_fact, f'{rival}-price']
    assert [clean(col.text()) for col in comparison.all('thead')[0].all('th')] == [
        'Check', name, 'BookBreaker plan', 'Rival source and read date']
    for row, key, plan in zip(checks, keys, ('desktop', 'threshold', 'price')):
        rival_cell, app_cell, citation = row.all('td')
        assert rival_cell.attrs.get('data-fact') == key
        assert app_cell.attrs.get('data-claim') == plan
        assert source_label in clean(citation.text())
        read, = citation.all('time')
        assert read.attrs['datetime'] == FACTS[key]['readAt']
        day = date.fromisoformat(FACTS[key]['readAt'].split('T')[0])
        assert clean(read.text()) == f'{day.day} {day:%B %Y}'
        assert not citation.all('a')
    assert len(checks) == 4

    actual_prices = set(PRICE.findall(source))
    rival_prices = set(PRICE.findall(FACTS[f'{rival}-price']['text']))
    planned_prices = set(PRICE.findall(CLAIMS['price']['text']))
    assert actual_prices == rival_prices | planned_prices
    assert not doc.all('del') and not doc.all('s')
    outbound = [a.attrs['href'] for a in doc.all('a') if not a.attrs['href'].startswith(('/', '#'))
                or a.attrs['href'].startswith('//')]
    assert outbound.count(COMPANY_URL) == 1
    assert set(outbound) <= {COMPANY_URL, f'mailto:{EMAIL}', NFL_SOURCE, NFL_LICENSE,
                             'https://github.com/nflverse/nflverse-data'}

    faq, = doc.classes('search-faq')
    entries = []
    for question in faq.all('details'):
        heading, = question.all('summary')
        answer, = question.all('p')
        entries.append({'@type': 'Question', 'name': clean(heading.text()),
                        'acceptedAnswer': {'@type': 'Answer', 'text': clean(answer.text())}})
    schemas = [json.loads(script.text()) for script in doc.all('script')
               if script.attrs.get('type') == 'application/ld+json']
    assert len(entries) == 3
    assert [schema for schema in schemas if schema['@type'] == 'FAQPage'] == [
        {'@context': 'https://schema.org', '@type': 'FAQPage', 'mainEntity': entries}]


def test_comparison_links_and_dates():
    sitemap = ET.parse(SITE / 'sitemap.xml').getroot()
    ns = '{http://www.sitemaps.org/schemas/sitemap/0.9}'
    home = Document((SITE / 'index.html').read_text()).root
    guides, = [node for node in home.all('main')[0].all('ul') if node.attrs.get('aria-label') == 'Guides']
    linemate = Document((SITE / 'linemate-alternative/index.html').read_text()).root
    onward, = linemate.classes('onward')
    llms = (SITE / 'llms.txt').read_text().split('\n\n')
    linemate_entry = next(i for i, block in enumerate(llms) if f'{ORIGIN}/linemate-alternative/' in block)
    comparison_entry = linemate_entry + 3
    for slug, _, _, _, name in RIVALS:
        path, title = f'/{slug}/', f'{name} alternative for sports stats'
        assert published_paths().count(f'{slug}/index.html') == 1
        assert [entry.findtext(ns + 'lastmod') for entry in sitemap
                if entry.findtext(ns + 'loc') == ORIGIN + path] == ['2026-12-10']
        for document, links in ((home, guides), (linemate, onward)):
            assert [clean(a.text()) for a in links.all('a') if a.attrs['href'] == path] == [title]
            assert [a.attrs['href'] for a in document.all('a')].count(path) == 1
        heading = f'### [{title}]({ORIGIN}{path})'
        assert [block for block in llms if ORIGIN + path in block] == [heading]
        assert llms[comparison_entry] == heading
        answer, note = llms[comparison_entry + 1:comparison_entry + 3]
        for block in (answer, note):
            assert block and '\n' not in block and not block.startswith('#')
        comparison_entry += 3


def test_linemate_bytes_except_the_two_new_links():
    source = (SITE / 'linemate-alternative/index.html').read_bytes()
    for slug, _, _, _, name in RIVALS:
        link = f'\n<li><a href="/{slug}/">{name} alternative for sports stats</a></li>'.encode()
        assert source.count(link) == 1
        source = source.replace(link, b'', 1)
    # The search job and click-event change intentionally changed the page on 2026-12-10. The hash includes the home.js script line and omits the two onward links.
    assert sha256(source).hexdigest() == '7465c2c268020905c32c1eb88687301e0718e61f075991d3269d6987fe87ddb7'


def test_alternatives_have_their_own_text():
    pages = {path: shingles((SITE / path).read_text()) for path in published_paths() if path.endswith('.html')}
    for slug, *_ in RIVALS:
        path = f'{slug}/index.html'
        for other, other_shingles in pages.items():
            if other != path:
                score = jaccard(pages[path], other_shingles)
                assert score < 0.5, (path, other, score)
