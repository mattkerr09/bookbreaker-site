"""Dated comparisons for the new rival guides."""
from __future__ import annotations

from datetime import date

from content import CLAIMS, FACTS, cell, claim, cta, e, fact, faq, onward, sources, table


PUBLISHED_ISO = '2026-12-10'
ALTERNATIVE_PAGES = (
    {
        'slug': 'propsmadness-alternative',
        'rival': 'madness',
        'title': 'PropsMadness alternative for sports stats',
        'description': 'PropsMadness phone access, rate filters and dated prices beside the planned BookBreaker desktop app.',
        'answer': 'The PropsMadness site listed a phone app and filters for minutes, opponent and lineup. '
                  'BookBreaker is in development for Mac and Windows. It will show the game counts behind each rate.',
        'llms_answer': 'Compare the filters PropsMadness listed for minutes, opponent and lineup with the game counts '
                       'BookBreaker plans to show on Mac and Windows.',
        'note': 'Phone access, stats filters and prices from a dated read.',
        'source_label': 'PropsMadness website',
        'stats_fact': 'madness-filters',
        'fit': 'PropsMadness fits if you want to look up stats on your phone or narrow a rate by minutes played '
               'or who was in the lineup. Its site also listed a free tier. Check what that tier includes before choosing a plan.',
        'price_note': 'These are the prices listed when the site was read. Check the plan page for today’s prices.',
        'questions': (
            ('What filters did PropsMadness list?', FACTS['madness-filters']['text']),
            ('Did PropsMadness list a free tier?', FACTS['madness-free']['text']),
            ('Will I need a BookBreaker account?', CLAIMS['local']['text']),
        ),
        'modified': PUBLISHED_ISO,
    },
    {
        'slug': 'dimers-alternative',
        'rival': 'dimers',
        'title': 'Dimers Pro alternative for sports stats',
        'description': 'Dimers Pro web and phone access and dated plan prices beside BookBreaker’s planned desktop app for past-game stats.',
        'answer': 'Dimers Pro listed access on the web, iOS and Android. BookBreaker is in development for Mac and Windows. '
                  'Its plan is to show how often a number was reached and how many past games went into the count.',
        'llms_answer': 'Dimers Pro listed a browser and phone option. BookBreaker is being built for Mac and Windows '
                       'to count how often past games reached a number you choose.',
        'note': 'Web and phone access, past game counts and prices from a dated read.',
        'source_label': 'Dimers Pro subscription page',
        'stats_fact': 'dimers-analysis',
        'fit': 'Dimers Pro fits if you want to open a tool in your browser or use it on iOS or Android. '
               'BookBreaker is being built for people who want to work through past game counts on a Mac or Windows computer.',
        'price_note': 'The price row shows the stated prices on the read date. Check the subscription page for today’s prices.',
        'questions': (
            ('Where can I use Dimers Pro?', FACTS['dimers-platform']['text']),
            ('Which plan periods did Dimers Pro list?', 'The subscription page listed monthly, six-month and annual plans.'),
            ('Is BookBreaker ready to download?', 'BookBreaker is still in development. There is no download or launch date.'),
        ),
        'modified': PUBLISHED_ISO,
    },
)
ALTERNATIVE_PATHS = [f"{p['slug']}/index.html" for p in ALTERNATIVE_PAGES]


def add_links(list_html: str, *, cards: bool = False) -> str:
    """Append only the two list items, keeping the existing list and links."""
    before, end, after = list_html.rpartition('</ul>')
    item_class = ' class="card"' if cards else ''
    items = ''.join(f'\n<li{item_class}><a href="/{p["slug"]}/">{e(p["title"])}</a></li>'
                    for p in ALTERNATIVE_PAGES)
    return before + items + end + after


def read_cell(key: str, label: str) -> str:
    read_at = FACTS[key]['readAt']
    day = date.fromisoformat(read_at.split('T')[0])
    return f'<td>{e(label)}. Read <time datetime="{e(read_at)}">{day.day} {day:%B %Y}</time>.</td>'


def body(config: dict) -> str:
    rival = config['rival']
    name = FACTS[f'{rival}-name']['text']
    checks = [
        ('Where it runs', f'{rival}-platform', 'desktop'),
        ('What it shows', config['stats_fact'], 'threshold'),
        ('Price', f'{rival}-price', 'price'),
    ]
    rows = [[cell(label, True), fact(key, 'td'), claim(plan, 'td'), read_cell(key, config['source_label'])]
            for label, key, plan in checks]
    rows.append([cell('Game data', True), cell('The saved reads give no source for the game data.'),
                 cell('The free NFL checker on this site uses public NFL data from nflverse.'), cell('See sources below.')])
    return f'''<h2>Device, stats and price</h2>
{table(['Check', name, 'BookBreaker plan', 'Rival source and read date'], rows, name + ' and BookBreaker side by side')}
<p>{e(config['price_note'])}</p>
<h2>When to use {e(name)}</h2>
<p>{e(config['fit'])}</p>
<h2>What BookBreaker is for</h2>
<p>I’m building BookBreaker to answer questions about past games. Each rate will show how many games reached your number
and how many games were counted. The app will leave predictions out.</p>
{claim('local')}
<p>BookBreaker is in development. There is no download or launch date.</p>
{cta()}
{faq([(question, f'<p>{e(answer)}</p>') for question, answer in config['questions']])}
{sources([key for _, key, _ in checks] + (['madness-free'] if rival == 'madness' else []))}
{onward(['linemate-alternative', 'free-nba-player-game-logs'])}'''


def jsonld(config: dict) -> dict:
    return {'@context': 'https://schema.org', '@type': 'FAQPage', 'mainEntity': [
        {'@type': 'Question', 'name': question, 'acceptedAnswer': {'@type': 'Answer', 'text': answer}}
        for question, answer in config['questions']
    ]}
