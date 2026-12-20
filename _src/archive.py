"""Statistical examples and dated directory records adapted from 272aa076.

Source dates are the old page_dates.json dates, separate from the date these
editions were written. Never copy affiliate routes, offers as current, old
installers, tracking code or the third-party calculator runtime.
"""
from html import escape
import json
from pathlib import Path


DATA = Path(__file__).parent / 'data'
ARTICLES = json.loads((DATA / 'archive.json').read_text())
OPERATORS = json.loads((DATA / 'operators.json').read_text())
MODIFIED = '2026-12-20'
SCRIPT = 'calculators/statistics.js'
DIRECTORY = '/sportsbooks/'
HELP = '/responsible-gambling/'
STATES = {path: item for path, item in ARTICLES.items() if 'state' in item}
EXCHANGES = {'kalshi', 'polymarket_us'}
# 272aa076:promo-codes/michigan/index.html, individual operator sections.
MICHIGAN = {
    'bet365': ('bet365', 'One credit of 200, valid for seven days.', False),
    'betmgm': ('BetMGM', 'Six credits of 25 after a qualifying win, each valid for seven days.', True),
    'betparx': ('betPARX', 'One credit of 50, valid for seven days.', False),
    'betrivers': ('BetRivers', 'One refund capped at 500, valid for seven days.', True),
    'caesars': ('Caesars', 'Ten increases, each valid for fourteen days.', True),
    'draftkings': ('DraftKings', 'Four credits of 50, each valid for seven days.', False),
    'eagle-casino': ('Eagle Casino & Sports', 'Ten refunds, each valid for fourteen days.', False),
    'fanatics': ('Fanatics', 'Ten credits of up to 100, each valid for seven days.', True),
    'fanduel': ('FanDuel', 'Four credits of 50, each valid for seven days.', False),
    'firekeepers': ('FireKeepers', 'On October 9 the reviewer could not obtain published terms.', None),
    'hard-rock': ('Hard Rock', 'Ten refunds, each valid for seven days.', True),
    'thescore': ('theScore', 'Five credits of 20 after a qualifying win, each valid for seven days.', True),
}
CODES = {True: 'The source mentioned a code.', False: 'No code was documented.', None: 'Code status unknown.'}
INDEXES = {
    '/guides/': ('/guides/', '/for/', '/what-your-record-proves/', '/how-it-works/', '/ask/',
                 '/ai-assistants/', '/how-we-are-paid/', '/download/', '/terms/'),
    '/calculators/': ('/calculators/',),
    '/vs/': ('/vs/', '/best/'),
    '/offers/': ('/promo-codes/',),
    DIRECTORY: (DIRECTORY,),
}


def link(path):
    return f'<a href="{path}">{escape(ARTICLES[path]["title"])}</a>'


def footer():
    return f"""<div>
<p class="foot-head">Archive</p>
<p><a href="/calculators/">Probability calculators</a></p>
<p><a href="/guides/">Guides by topic and audience</a></p>
<p><a href="{DIRECTORY}">Gaming directory by state</a></p>
<p><a href="/vs/">Tool comparisons</a></p>
<p><a href="/offers/">Welcome credit history</a></p>
</div>
"""


# 272aa076:go/* carried state codes even for jurisdictions with no
# individual directory page. These are source records, not current licences.
SINGLE = {'DE': 'Delaware', 'MT': 'Montana', 'NH': 'New Hampshire', 'OR': 'Oregon', 'RI': 'Rhode Island'}
IN_PERSON = {'MS': 'Mississippi', 'ND': 'North Dakota', 'NE': 'Nebraska', 'NM': 'New Mexico',
             'SD': 'South Dakota', 'WI': 'Wisconsin'}
UNLISTED = {'AK': 'Alaska', 'AL': 'Alabama', 'CA': 'California', 'GA': 'Georgia', 'HI': 'Hawaii',
            'ID': 'Idaho', 'MN': 'Minnesota', 'OK': 'Oklahoma', 'SC': 'South Carolina', 'TX': 'Texas', 'UT': 'Utah'}


def operator_states(key):
    links = {path.split('/')[2].upper(): (path, item['state']) for path, item in STATES.items()
             if key in item['operators']}
    groups = {'betrivers': ['DE'], 'dk': ['NH', 'OR'], 'sportsbook-ri': ['RI']}
    codes = SINGLE if key in EXCHANGES else groups.get(key, [])
    for code in codes:
        links[code] = ('/sportsbooks/one-book-states/', SINGLE[code])
    if key in EXCHANGES:
        links.update({code: ('#in-person-only', name) for code, name in IN_PERSON.items()})
        links.update({code: ('/sportsbooks/no-legal-sportsbook/', name) for code, name in UNLISTED.items()})
    return ', '.join(f'<a data-state="{code}" href="{path}">{name}</a>'
                     for code, (path, name) in sorted(links.items(), key=lambda row: row[1][1]))


def directory():
    parts = ['<h2 id="in-person-only">In person only</h2>',
             '<p>The snapshot listed Mississippi, North Dakota, Nebraska, New Mexico, South Dakota, '
             'Washington and Wisconsin in this group. It recorded physical locations only.</p>',
             '<h2>Operator index</h2><p>These former shortcuts now show the entries in the state '
             'directory. No link opens a provider account. Coverage is historical.</p>']
    for key, name in OPERATORS.items():
        coverage = operator_states(key) or (
            'The old shortcut had no states listed. Its presence in the index did not establish local availability.')
        kind = 'Prediction exchange, recorded separately from state licences' if key in EXCHANGES else 'Provider'
        parts.append(f'<section id="operator-{key}"><h3>{escape(name)}</h3><p>{kind}. {coverage}</p></section>')
    return ''.join(parts)


def offer_history(path):
    # Historical cards at 272aa076:offers/index.html. Group identical terms
    # across states without reissuing codes, live offers or sign-up links.
    records = ARTICLES['/offers/']['records']
    parts = ['<h2>Offer structures in the November review</h2>',
             '<p>Each entry describes one set of terms in the old comparison. '
             'The same provider could have several entries. This archive does not establish current availability.</p>']
    for state_path, state in STATES.items():
        code = state_path.split('/')[2].upper()
        if path != '/offers/' and code != ('MI' if path.endswith('/michigan/') else 'NJ'):
            continue
        rows = [f'<li><strong>{escape(row["provider"])}</strong>. {escape(row["structure"])}.</li>'
                for row in records if code in row['states'].split()]
        if not rows:
            continue
        listing = '<ul>' + ''.join(rows) + '</ul>'
        if path == '/offers/':
            listing = (f'<details data-region="{code}"><summary>{state["state"]} ({len(rows)})</summary>'
                       + listing + '</details>')
        parts.append(listing)
    return ''.join(parts)


def state_record(item):
    names = [OPERATORS[key] for key in item['operators'] if key not in EXCHANGES]
    other = [OPERATORS[key] for key in item['operators'] if key in EXCHANGES]
    if len(names) != item['count']:
        raise ValueError(item['state'])
    lead = (f'The 2026-09-24 directory listed {len(names)} online '
            f'{"operators" if len(names) != 1 else "operator"} in {item["state"]}. '
            f'The record named the {item["regulator"]} as the state authority.')
    state = escape(item['state'])
    body = f'<h2>Online operators in {state}</h2><p>' + escape(', '.join(names)) + '.</p>'
    if other:
        body += ('<h2>Separate exchange listings</h2><p>' + ' and '.join(other) +
                 f' brought the total for {state} to '
                 f'{len(names) + len(other)}. The licence count excludes exchanges.</p>')
    body += '<h2>Local record</h2><p>' + escape(item['local']) + '</p>'
    body += '<p>Check with the state authority for current licensing, restrictions and self-exclusion information.</p>'
    return lead, body


def form(item):
    fields = ''.join(f'<label>{escape(label)}<input type="number" required step="any" value="{value:.12g}"></label>'
                     for label, value in item['inputs'].items())
    return f"""<form data-method="{item['calculation']}">
<h2>Try your numbers</h2><div class="fields">{fields}</div>
<button class="btn primary" type="submit" disabled>Calculate</button>
<output aria-live="polite">Use the worked example above if scripts are unavailable.</output></form>
<script defer src="/{SCRIPT}"></script>"""


STYLE = """<style>
.archive p,.archive li{line-height:1.65;margin:.8rem 0}
.archive summary{cursor:pointer;padding:.8rem 0;border-bottom:1px solid var(--rule);font-weight:600}
.archive h3,.archive section{margin-top:1.5rem;scroll-margin-top:6rem}
.archive .dates{font-size:.9rem;color:var(--ink-2)}
.archive form{margin:2rem 0;padding:1.2rem;background:var(--card);border:1px solid var(--rule);border-radius:var(--r)}
.archive form h2{margin:0}
.archive .fields{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,15rem),1fr));gap:1rem;margin:1rem 0}
.archive input{display:block;width:100%;margin-top:.3rem;background:var(--bg);color:var(--ink);font:inherit;padding:.6rem;border:1px solid var(--ink-3);border-radius:var(--r-sm)}
.archive output{display:block;min-height:4rem;margin-top:1rem;line-height:1.65;font-weight:600;overflow-wrap:anywhere}
</style>"""


def article(path, item):
    if path in STATES:
        lead, details = state_record(item)
    else:
        lead = item['lead']
        heading = 'Worked example' if 'calculation' in item else 'What the record shows'
        details = f'<h2>{heading}</h2><p>{escape(item["body"])}</p>'
        for section in item.get('sections', []):
            details += f'\n<h2>{escape(section["heading"])}</h2><p>{escape(section["body"])}</p>'
            if 'link' in section:
                details += f'<p>{link(section["link"])}</p>'
    if path == HELP:
        details = ('<p><a href="tel:+18006973738">Call 1-800-MY-RESET</a> or '
                   '<a href="sms:+18006973738">text 1-800-697-3738</a>.</p>'
                   '<p>The original guide also listed chat at 1800myreset.org. Contact information '
                   'was recorded on 2026-09-24.</p>' +
                   details.replace('What the record shows', 'Limits and self-exclusion'))
    if 'calculation' in item:
        details += form(item)
    if path in ('/guides/nfl-key-numbers/', '/calculators/spread-to-moneyline/'):
        from content import nfl_credit
        details += '<section class="sources"><h2>Sources</h2><ul>' + nfl_credit() + '</ul></section>'
    if path == DIRECTORY:
        details += directory()
    if path in ('/offers/', '/promo-codes/michigan/', '/promo-codes/new-jersey/'):
        details += offer_history(path)
    if path == '/promo-codes/michigan/':
        for key, (name, terms, code) in MICHIGAN.items():
            details += (f'<section id="{key}"><h2>{escape(name)}</h2>'
                        f'<p>{terms} {CODES[code]}</p></section>')
    if path == '/download/':
        details += '<p><a href="/streak-checker/">Open the NFL streak checker</a></p>'
    if path == '/how-we-are-paid/':
        details += '<p><a href="/pricing/">Current plans and pricing</a></p>'
    if path in ('/sportsbooks/mi/', '/sportsbooks/nj/'):
        details += '<p>' + link('/promo-codes/' + ('michigan' if path.endswith('/mi/') else 'new-jersey') + '/') + '</p>'
    if path in INDEXES:
        links = ''.join(f'<li>{link(other)}</li>' for other in ARTICLES
                        if other != path and other.startswith(INDEXES[path]))
        details += f'<h2>In this section</h2><ul>{links}</ul>'
    parts = [link(index) for index in INDEXES if index != path]
    if path != HELP:
        parts.append(link(HELP))
    source = item['source_date']
    body = f"""<article class="prose-page archive">
<h1>{escape(item['title'])}</h1>
<p class="dates">BookBreaker archive · Original page <time datetime="{source}">{source}</time>
· Adapted <time datetime="{MODIFIED}">{MODIFIED}</time></p>
<p>{escape(lead)}</p>
{details}
<h2>More from the archive</h2>
<p>{' · '.join(parts)}</p>
</article>"""
    return lead, body


def pages(render, origin):
    files = {SCRIPT: (Path(__file__).parent / 'statistics.js').read_text()}
    for path, item in ARTICLES.items():
        lead, body = article(path, item)
        schema = {'@context': 'https://schema.org', '@type': 'Article', 'headline': item['title'],
                  'dateModified': MODIFIED, 'mainEntityOfPage': origin + path}
        source = render(path, item['title'] + ' | BookBreaker', lead, body, 'search', [schema])
        files[path[1:] + 'index.html'] = source.replace('</head>', STYLE + '\n</head>')
    return files
