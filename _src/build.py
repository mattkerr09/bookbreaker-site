"""Build the home page, search answers and NFL scoring batch offline.

App claims are planned. Rival and league facts come from the dated registries.
Team scores and statistical ranges are computed from the local schedules file.
The shared page() shell supplies the existing header, footer and analytics tag.
"""
from __future__ import annotations

import html
import json
import re
from functools import partial
from pathlib import Path

import archive
import old_urls
import worked_examples
import alternatives
from articles import ARTICLE_BODIES, LINEMATE, linemate
import checker
import home_content
import nfl_runs
import og
import team_checker
from content import CLAIMS, FACTS, NFL_LICENSE_LABEL, cell, claim, cta, guide_links, nfl_credit, source_shown, table
from pages import (DATA_PAGES, NFL_INDEX, PLAYER_DATA_PAGES, PLAYER_INDEX, PLAYER_PAGES, PLAYER_RUNS, PUBLISHED_ISO,
                   SEARCH_PAGES as BASE_SEARCH_PAGES, SITE_CHECKED, SITE_CHECKED_ISO)
from nfl import POSITION_HUBS, index_body, player_counts, position_body, team_body, team_report
from nfl_2026 import long_date
from nfl_players import player_body, player_index_body, player_link, player_reports, team_players
from player_data import PLAYER_2026_READ, PLAYER_2026_SOURCE, PLAYER_READ, PLAYER_SOURCES
from player_study import study
from stats import NFL_READ, NFL_READ_2026, NFL_SOURCE, current_season_scores, example, season_scores

SITE = Path(__file__).resolve().parents[1]
CSS = SITE / "style.css"
ICON_SOURCE = SITE / "icon-512.png"
HOME_SCRIPT = SITE / "home.js"
BASE_NAME = "BookBreaker"
NAME = BASE_NAME
ORIGIN = "https://bookbreaker.bet"
CHECKED, CHECKED_ISO = SITE_CHECKED, SITE_CHECKED_ISO
SEARCH_UPDATED = "2026-12-10"
DIMERS_UPDATED = FACTS['dimers-price']['readAt'][:10]
HUB_PAGES = {
    pos: dict(hub, position=pos, title=f'NFL {hub["label"].removesuffix("s").lower()} stats',
              description=f'See how often NFL {hub["label"].lower()} reached {hub["marks"][1]} {hub["stat"]} '
                          'in the 2025 regular season, with games played and links to each player log.',
              modified=SEARCH_UPDATED, published=SEARCH_UPDATED)
    for pos, hub in POSITION_HUBS.items()
}
SEARCH_PAGE_UPDATES = {
    LINEMATE['slug']: dict(LINEMATE, modified=SEARCH_UPDATED, checked=long_date(FACTS['linemate-platform']['readAt'][:10])),
    'nba-player-stats-app': {'modified': DIMERS_UPDATED},
    'pay-once-sports-stats-app': {'modified': DIMERS_UPDATED},
    'sports-stats-app-no-account': {'modified': DIMERS_UPDATED},
}
SEARCH_PAGES = [dict(p, **SEARCH_PAGE_UPDATES.get(p['slug'], {})) for p in BASE_SEARCH_PAGES]
ADDED_PATHS = [f'{p["slug"]}/index.html' for p in HUB_PAGES.values()]
# Leave the launch date unset until testing shows the product is ready. A date we might miss is a claim.
LAUNCH = None
EMAIL = "matthew@kerrandcompanyholdings.com"
COMPANY_URL = "https://kerrandcompanyholdings.com/"
# The script from our Plausible server names the site, so it needs no data-domain attribute.
ANALYTICS_SCRIPT = "https://stats.kerrandcompanyholdings.com/js/pa-Sr_NO40JITys6wqFyAiaf.js"
ANALYTICS = ("<!-- Privacy-friendly analytics by Plausible -->\n"
             f'<script async src="{ANALYTICS_SCRIPT}"></script>\n'
             "<script>\n"
             "  window.plausible=window.plausible||function(){(plausible.q=plausible.q||[]).push(arguments)},"
             "plausible.init=plausible.init||function(i){plausible.o=i||{}};\n"
             "  plausible.init()\n"
             "</script>")
CRAWLERS = ("*", "Googlebot", "Bingbot", "Applebot", "GPTBot", "OAI-SearchBot", "ChatGPT-User",
            "ClaudeBot", "Claude-SearchBot", "Claude-User", "PerplexityBot")
# Dates are for changes to each page's own content.
CORE_MODIFIED = {"/": max(SEARCH_UPDATED, DIMERS_UPDATED), "/pricing/": CHECKED_ISO, "/privacy/": "2026-12-10",
                 f"/{checker.SLUG}/": PLAYER_2026_READ, f"/{team_checker.SLUG}/": NFL_READ_2026,
                 "/support/": "2026-11-30", "/about/": "2026-11-30"}


def e(s: str) -> str:
    return html.escape(str(s), quote=True)


def position_links() -> str:
    return ('<ul class="guide-links" aria-label="NFL player stats by position">'
            + ''.join(f'<li><a href="/{hub["slug"]}/">{hub["label"]}</a></li>' for hub in HUB_PAGES.values())
            + '</ul>')


def player_search_config(p: dict) -> dict:
    title = f'{p["name"]} stats with the game count behind every trend'
    modified = worked_examples.MODIFIED if p['short_slug'] in worked_examples.PLAYERS else SEARCH_UPDATED
    return dict(p, title=title, heading=p['title'], modified=modified,
                description=f'{title}. See games played and counts at common {p["stat"].replace("_", " ")} marks.')


PLAYER_SEARCH_PAGES = [dict(PLAYER_INDEX, modified=SEARCH_UPDATED), *map(player_search_config, PLAYER_PAGES)]
ARTICLE_PAGES = [*SEARCH_PAGES, *alternatives.ALTERNATIVE_PAGES, *DATA_PAGES, *PLAYER_SEARCH_PAGES,
                 *HUB_PAGES.values(), PLAYER_RUNS]


def player_search_body(p: dict, report: dict) -> str:
    hub = HUB_PAGES[p['position']]
    peers = sorted((other for other in PLAYER_PAGES if other['position'] == p['position']
                    and other['player_id'] != p['player_id']),
                   key=lambda other: (abs(other['median'] - p['median']), abs(other['games'] - p['games']),
                                      other['slug']))[:5]
    links = (f'<li><a href="/{hub["slug"]}/">{e(hub["title"])}</a></li>'
             + ''.join(f'<li>{player_link(other)} · {other["position"]}</li>' for other in peers))
    body = player_body(dict(p, title=p['heading']), report)
    if p['short_slug'] in worked_examples.PLAYERS:
        marker = worked_examples.PLAYER_BODY
        body = body.replace(marker, marker + worked_examples.worked_example(p, report), 1)
    # Extend the game-log template at its lede and replace its original teammate links.
    body = re.sub(r'<li><a href="/nfl-player-stats/[^/"]+/">[^<]+</a> · (?:QB|RB|WR|TE)</li>', '', body)
    return (body.replace('<p class="byline">', player_counts(p, report) + '<p class="byline">', 1)
            .replace('<li><a href="/does-a-player-streak-hold-up/">', links
                     + '<li><a href="/does-a-player-streak-hold-up/">', 1))


MARK = ('<svg class="mark" viewBox="0 0 64 64" aria-hidden="true"><defs><linearGradient id="bbTile" x1="0" y1="0" x2="1"'
        ' y2="1"><stop offset="0" stop-color="#8b89ff"/><stop offset="1" stop-color="#4341e6"/></linearGradient></defs>'
        '<rect width="64" height="64" rx="14" fill="url(#bbTile)"/><path d="M22 9h14a11 11 0 010 22H22z" fill="#fff"/>'
        '<path d="M17 34h17a11 11 0 010 22H17z" fill="#fff"/></svg>')


def sized_mark(mark: str) -> str:
    return mark.replace('<svg ', '<svg width="32" height="32" ', 1)


EXTRA_CSS = """
.trend{max-width:30rem;margin:2.2rem auto 0;text-align:left;background:var(--card);border:1px solid var(--rule);
  border-radius:var(--r);padding:1.25rem 1.35rem;box-shadow:0 20px 60px -30px var(--glow)}
.trend-top{display:flex;justify-content:space-between;align-items:baseline;gap:1rem}
.trend-q{font-weight:600;font-size:1.02rem;color:var(--ink)}
.trend-n{font-family:var(--mono);font-size:var(--t-2);color:var(--ink-3)}
.trend-big{font-size:2.6rem;font-weight:650;letter-spacing:-.03em;margin:.35rem 0 .1rem;color:var(--ink)}
.trend-big small{font-size:1rem;font-weight:500;color:var(--ink-2);margin-left:.4rem;letter-spacing:0}
.trend-range{font-size:var(--t-3);color:var(--ink-2)}
.trend-bars{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:4px;margin:1rem 0 .4rem}
.trend-bars i{display:block;height:28px;border-radius:4px;background:rgba(255,255,255,.08)}
.trend-bars i.y{background:linear-gradient(180deg,#8b89ff,#4f4dff)}
.trend-held{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:.9rem}
.trend-held div{background:var(--card-2);border-radius:var(--r-sm);padding:.7rem .8rem}
.trend-held small{display:block;font-size:var(--t-1);color:var(--ink-3);text-transform:uppercase;letter-spacing:.08em}
.trend-held b{font-size:1.15rem;color:var(--ink)}
.trend-src{font-size:var(--t-1);color:var(--ink-3);margin-top:.8rem}
.soon{display:inline-block;margin-bottom:1rem;padding:.35rem .8rem;border-radius:999px;font-size:.82rem;font-weight:600;
  color:var(--accent-hi);background:rgba(91,91,255,.12);border:1px solid rgba(139,137,255,.3)}
.price-plain{max-width:34rem;margin:1.4rem auto 0;font-size:1rem;color:var(--ink-2)}
.prose-page{max-width:var(--measure-page);margin:0 auto;padding:3rem 0}
.prose-page h1{font-size:clamp(2rem,4.6vw,3rem);letter-spacing:-.035em}
.prose-page h2{margin-top:2rem;font-size:1.3rem}
.checker-form{display:grid;grid-template-columns:auto 1fr;gap:.6rem 1rem;align-items:center;max-width:34rem;margin:1.5rem 0}
.checker-form input,.checker-form select{font:inherit;font-size:1rem;padding:.55rem .7rem;border-radius:var(--r-sm);
  border:1px solid var(--rule);background:var(--card);color:var(--ink);min-width:0}
.checker-status{font-size:var(--t-2);color:var(--ink-3)}
.checker-card{background:var(--card);border:1px solid var(--rule);border-radius:var(--r);padding:1.25rem 1.35rem;margin:1rem 0 2rem}
.checker-big{font-size:2.6rem;font-weight:650;letter-spacing:-.03em;margin:.2rem 0;color:var(--ink)}
"""

REVEAL = """<script>
/* Two-way scroll reveal; content is visible without JavaScript. */
(function () {
  var root = document.documentElement; root.classList.add('js');
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var els = document.querySelectorAll('.reveal');
  if (reduce || !('IntersectionObserver' in window)) { for (var i = 0; i < els.length; i++) els[i].classList.add('in'); return; }
  var io = new IntersectionObserver(function (entries) {
    entries.forEach(function (x) { x.target.classList.toggle('in', x.isIntersecting); });
  }, { rootMargin: '0px 0px -8% 0px', threshold: 0.08 });
  for (var j = 0; j < els.length; j++) io.observe(els[j]);
})();
</script>"""


def page(path: str, title: str, description: str, body: str, body_class: str = "", jsonld: list | None = None,
         index: bool = True, *, ground: str) -> str:
    url = ORIGIN + path
    desktop = ('<p>BookBreaker is a sports statistics app in development for Mac and Windows.</p>'
               if path in ('/does-a-player-streak-hold-up/', f"/{PLAYER_RUNS['slug']}/")
               or path.startswith('/nfl-player-stats/') else claim("desktop"))
    ld = "".join(f'<script type="application/ld+json">{json.dumps(x)}</script>\n' for x in (jsonld or []))
    robots = "" if index else '<meta name="robots" content="noindex">\n'
    is_home = body_class == "home"
    home_fonts = ('<link rel="preload" href="/fonts/geist-mono.woff2" as="font" type="font/woff2" crossorigin>\n'
                  if is_home else '')
    assets = (
        f'<script src="/{checker.SLUG}/checker.js" defer></script>\n'
        if is_home else f'<style>{EXTRA_CSS}</style>\n'
    ) + '<script src="/home.js" defer></script>\n' + ANALYTICS
    header = (home_header(NAME) if is_home else
              f'<header><nav><a class="brand" href="/">{MARK}BookBreaker</a><span class="links"><a href="/#what">The plan</a>'
              '<a href="/pricing/">Price</a><a href="/#questions">Questions</a></span></nav></header>')
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="msvalidate.01" content="34D102FD9C044A2BDA597B176842725B" />
{robots}<title>{e(title)}</title>
<meta name="description" content="{e(description)}">
<link rel="canonical" href="{e(url)}">
<meta property="og:type" content="{'article' if any(x.get('@type') == 'Article' for x in (jsonld or [])) else 'website'}">
<meta property="og:site_name" content="{e(NAME)}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(description)}">
<meta property="og:url" content="{e(url)}">
<meta property="og:image" content="{e(ORIGIN)}/og.png">
<meta property="og:image:width" content="{og.SIZE[0]}">
<meta property="og:image:height" content="{og.SIZE[1]}">
<meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="{ground}">
<link rel="icon" href="/favicon.ico" sizes="48x48">
<link rel="icon" href="/icon.svg" type="image/svg+xml">
<link rel="icon" href="/icon-192.png" type="image/png" sizes="192x192">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="preload" href="/fonts/geist.woff2" as="font" type="font/woff2" crossorigin>
{home_fonts}<link rel="stylesheet" href="/style.css">
{assets}
{ld}</head>
<body class="{e(body_class)}">
{header}
<main>
{body}
</main>
<footer>
<div class="foot-grid">
<div>
<p class="foot-brand">BookBreaker</p>
{desktop}
<p>Built by Matthew Kerr in Grand Rapids, MI &middot; <a href="mailto:{EMAIL}">Email</a></p>
</div>
<div>
<p class="foot-head">Site</p>
<p><a href="/">Home</a></p>
<p><a href="/pricing/">Price</a></p>
<p><a href="/streak-checker/">Streak checker</a></p>
<p><a href="/privacy/">Privacy</a></p>
<p><a href="/support/">Support</a></p>
</div>
<div>
<p class="foot-head">Guides</p>
{guide_links()}
</div>
{archive.footer() if is_home and ORIGIN == old_urls.ORIGIN else ''}<div>
<p class="foot-head">Company</p>
<p><a href="/about/">About</a></p>
<p>Made by Kerr &amp; Company</p>
</div>
</div>
<p class="foot-fine">Not affiliated with the NBA, NFL, MLB or NHL, or with any team. Names and statistics only. Checked
<time datetime="{CHECKED_ISO}">{CHECKED}</time>.</p>
</footer>
{'' if is_home else REVEAL}
</body>
</html>
"""

def home_header(name: str) -> str:
    links = ''.join(f'<a href="#{target}">{label}</a>' for target, label in (
        ('how', 'How it works'), ('free-checker', 'Free checker'), ('compare', 'Compare'),
        ('price', 'Price'), ('faq', 'Questions'),
    ))
    return f"""<header><nav aria-label="Main navigation">
<a class="brand" aria-label="{e(name)} home" href="/">{sized_mark(MARK)}<span>{e(name)}</span></a>
<div class="links home-nav-links">{links}</div>
<a class="btn primary cta-nav plausible-event-name=Free+checker+nav" href="#free-checker" data-focus-checker>Try the free checker</a>
<details class="home-menu"><summary aria-label="Menu">{home_content.icon('menu')}</summary>
<div class="home-menu-links">{links}</div></details>
</nav></header>"""


MAKER = "Matthew Kerr, a solo software maker in Grand Rapids, Michigan, through Kerr & Company."
APP_STATUS = "BookBreaker is in development."
NO_DOWNLOAD = "There is no download"
COMING_QUESTIONS = (
    ("Can I get BookBreaker now?", (f"Not yet. {APP_STATUS} {NO_DOWNLOAD} and no launch date.",)),
    ("Do I need an account?", (CLAIMS["local"]["text"],)),
    ("What does held up later mean?",
     ("It means counting later games after similar past rates, with rules that keep future scores out of the past spot choice.",
      CLAIMS["held"]["text"])),
    ("What happens after the first year?", (CLAIMS["price"]["text"], CLAIMS["keep"]["text"])),
    ("Are these player results?", (CLAIMS["player-data"]["text"],)),
    ("Who makes it?", (f"{MAKER} Email {EMAIL}.",)),
)


def home_faq_entries(name: str) -> list[tuple[str, tuple[str, ...], str, str]]:
    return (
        [(question.replace(BASE_NAME, name), tuple(p.replace(BASE_NAME, name) for p in answer), '', '')
         for question, answer in COMING_QUESTIONS] +
        [(p["title"].replace(BASE_NAME, name), (p["answer"].replace(BASE_NAME, name),),
          p["slug"], p.get("link_title", p["title"]).replace(BASE_NAME, name)) for p in SEARCH_PAGES]
    )


def home_faq(name: str) -> str:
    questions = []
    for title, answer, slug, link_title in home_faq_entries(name):
        paragraphs = ''.join(f'<p>{e(p)}</p>' for p in answer)
        paragraphs = paragraphs.replace(f'Email {EMAIL}.', f'Email <a href="mailto:{EMAIL}">{EMAIL}</a>.')
        link = f'<p class="home-faq-link"><a href="/{slug}/">{e(link_title)}</a></p>' if slug else ''
        questions.append(f'<details><summary>{e(title)}</summary><div class="home-faq-answer">'
                         f'{paragraphs}</div>{link}</details>')
    return ('<section class="sec" id="faq"><div class="sec-head"><h2 id="questions">Questions</h2></div>\n'
            '<div class="faq">\n' + '\n'.join(questions) + '\n</div>\n</section>')


def home_jsonld(origin: str, name: str) -> list[dict]:
    company = {"@type": "Organization", "name": "Kerr & Company", "url": COMPANY_URL}
    questions = [{"@type": "Question", "name": title,
                  "acceptedAnswer": {"@type": "Answer", "text": " ".join(answer)}}
                 for title, answer, _, _ in home_faq_entries(name)]
    return [{"@context": "https://schema.org", **item} for item in [
        company,
        {"@type": "WebSite", "name": name, "url": origin + "/"},
        {"@type": "WebPage", "url": origin + "/", "dateModified": CORE_MODIFIED["/"]},
        {"@type": "Person", "name": "Matthew Kerr", "worksFor": company},
        {"@type": "FAQPage", "mainEntity": questions},
    ]]


def home(x: dict, data: dict, game_count: int) -> str:
    players = data["players"]
    page_names = {p["name"] for p in PLAYER_PAGES}
    start = next((p for p in players if p['n'] == 'Josh Allen' and p['n'] in page_names),
                 next(p for p in players if p['n'] in page_names))
    checks = ''.join(f'<li>{home_content.icon("check", 18)}{label}</li>' for label in (
        'Game count on every result', 'A range beside each rate', 'Checks later games', 'Public data from nflverse',
    ))
    logs = next(p for p in SEARCH_PAGES if p["slug"] == "free-nba-player-game-logs")
    logs_fact = FACTS["nba-logs"]
    log_date = logs_fact["readAt"]
    buttons, button_block = home_content.buttons(), home_content.button_block(len(players))
    return f"""<section class="home-hero" id="hero">
<div class="home-glow" aria-hidden="true"></div>
<div class="home-hero-head">
<p class="home-pill">In development for Mac and Windows</p>
<p class="home-eyebrow">Sports statistics app for Mac and Windows</p>
<h1>How often did it really happen?<br><span>See the games behind any streak.</span></h1>
</div>
<div class="home-hero-grid">
<div class="home-hero-copy">
<p class="lede">Start with the games behind a rate. Read how often the number was reached, how many games were counted,
and how much doubt remains.</p>
<p>I’m {e(MAKER)}</p>
{buttons}
{button_block}
</div>
{checker.compact_body(start, start['m'], checker.WINDOWS[-1], data['read'])}
</div>
</section>
<section id="trust" aria-label="What the checker shows"><ul>{checks}</ul></section>
<section class="sec reveal" id="examples">
<div class="sec-head"><h2>See the counts behind the streaks</h2>
<p>These are results computed for this site from past games. They are not app screens.</p></div>
<div class="home-grid">
{home_content.team_example(x)}
{home_content.player_examples(players, data['read'])}
</div>
<div class="sources home-data-credit"><ul>{nfl_credit()}</ul></div>
</section>
<section class="sec reveal home-callout" id="game-logs">
<h2>Why not just read the league’s game log?</h2>
<p>{e(logs["answer"])}</p>
<p class="home-note">{e(source_shown(logs_fact['source']))}. Read <time datetime="{e(log_date)}">{e(log_date.split('T')[0])}</time>.
<a href="/{e(logs['slug'])}/">Read the game-log guide</a>.</p>
</section>
<section class="sec reveal" id="what">
<div class="sec-head"><h2>What’s planned for the app</h2></div>
<div class="home-grid">{home_content.features()}</div>
</section>
<section class="sec reveal" id="how">
<div class="sec-head"><h2>How the checker works</h2></div>
<ol class="home-grid home-steps">{home_content.steps()}</ol>
</section>
<section class="sec reveal" id="proof">
<div class="sec-head"><h2>Measured, not claimed</h2>
<p>We counted what the player runs showed, then counted the games that followed.</p></div>
<div class="home-grid home-metrics">{home_content.proof(study(), game_count)}</div>
{home_content.proof_method()}
</section>
<section class="sec reveal" id="compare">
<div class="sec-head"><h2>Compare prices and features</h2></div>
{home_content.comparison(NAME)}
</section>
<section class="sec reveal home-callout" id="limits">
<h2>Plain facts about {e(NAME)}</h2>
<ul class="home-limits">
<li>There is no download or launch date yet.</li>
<li>{claim('desktop')}</li>
<li>{claim('leagues')}</li>
<li>The counts describe past games. They do not say what happens next.</li>
</ul>
</section>
<section class="sec reveal" id="price">
<div class="sec-head"><h2>Pay once for the app</h2></div>
<article class="home-card home-price-card">
<h3>Planned price</h3>
{claim('price')}{claim('keep')}
<p>The browser checker is free today.</p>
</article>
<h3 class="home-cost-title">What it would cost over time</h3>
<p class="home-note">{home_content.cost_read_note()}
Totals assume the listed annual prices and renewals stay the same.</p>
<div class="home-grid home-costs">{home_content.cost_bars(NAME)}</div>
</section>
{home_faq(NAME)}
<section class="sec" id="search-pages"><div class="sec-head"><h2>Start from what you have</h2></div>
{alternatives.add_links(guide_links(cards=True), cards=True)}
<h3>NFL player stats by position</h3>
{position_links()}</section>
<section class="sec reveal home-final" id="final">
<h2>Count the games.</h2>
{buttons}
{button_block}
</section>"""


def privacy() -> str:
    return f"""<article class="prose-page">
<h1>Privacy</h1>
<p class="lede">This site counts visits without cookies, and the app, when it comes out, won't need an account.</p>
<h2>This website</h2>
<p>bookbreaker.bet uses Plausible Analytics to count page visits, where visitors came from and their country.
It also counts clicks on the tagged Free checker links on the home page, including the link to the full checker.
For each click, it records the page the click was on and the link’s label. It will count clicks on Download and Buy
buttons when the site adds them. Plausible sets no cookies and records nothing that identifies you.
The site has no forms and asks for nothing.</p>
<h2>The app</h2>
<p>BookBreaker is in development.</p>
{claim("privacy")}
<h2>Contact</h2>
<p>Questions go to Matthew Kerr at <a href="mailto:{EMAIL}">{EMAIL}</a>.</p>
<p class="trend-src">Updated {long_date(CORE_MODIFIED["/privacy/"])}.</p>
</article>"""


def pricing() -> str:
    """The planned price, kept to the claims registry. No checkout exists until the payment provider approves."""
    rows = [[cell('The app, at purchase', True), cell('$39 once'), cell('The app and 12 months of new games')],
            [cell('Each later year', True), cell('$19, optional'), cell('Another 12 months of new games')],
            [cell('If you stop', True), cell('$0'), cell('Every stat and tool you already have keeps working')]]
    totals = [[cell(f'{years} {"year" if years == 1 else "years"}', True), cell(f'${39}'),
               cell(f'${39 + 19 * (years - 1)}')] for years in (1, 2, 3)]
    return f"""<article class="prose-page">
<h1>BookBreaker price</h1>
<p class="lede">$39 once for the app, with 12 months of new games. After that, new games are an optional $19 a year.
BookBreaker is in development, so nothing is on sale yet.</p>
{claim('price')}{claim('keep')}
<h2>What you pay</h2>
{table(['When', 'Price', 'What it covers'], rows, 'The planned BookBreaker price')}
<h2>Totals over three years</h2>
{table(['Years of use', 'Without later updates', 'With every yearly update'], totals, 'Planned totals, before any sales tax')}
<p>For dated yearly prices of other apps, read <a href="/pay-once-sports-stats-app/">Can I pay once for a sports
stats app?</a></p>
<h2>What the licence is for</h2>
{claim('desktop')}{claim('counts')}{claim('held')}{claim('local')}{claim('offline')}
<h2>When you can buy it</h2>
<p>Not yet. There is no download and no launch date. The checkout opens only after the payment provider approves the
product in writing, and the refund terms are published with it.</p>
<p>Questions go to Matthew Kerr at <a href="mailto:{EMAIL}">{EMAIL}</a>.</p>
<p class="trend-src">Checked {CHECKED}.</p>
</article>"""


def not_found() -> str:
    return """<article class="prose-page">
<h1>That page has gone</h1>
<p class="lede">This page has gone. BookBreaker is in development.</p>
<p><a class="btn primary" href="/">See the BookBreaker plan</a></p>
</article>"""


def support(name: str) -> str:
    return f"""<article class="prose-page">
<h1>Support</h1>
<p>Email <a href="mailto:{EMAIL}">{EMAIL}</a> for help with the site.</p>
<p>Tell us which page or tool you used, what you typed, and which computer and browser you use.</p>
<p>{name} is still in development. There is nothing to download or activate.</p>
</article>"""


def about(name: str) -> str:
    return f"""<article class="prose-page">
<h1>About {e(name)}</h1>
<p>{e(MAKER)}</p>
<p>{e(APP_STATUS.replace(BASE_NAME, name))} {NO_DOWNLOAD}.</p>
<ul>{nfl_credit()}</ul>
<p>Email <a href="mailto:{EMAIL}">{EMAIL}</a>.</p>
<p><a href="/privacy/">Privacy</a> · <a href="/support/">Support</a></p>
</article>"""


def robots(origin: str) -> str:
    groups = "".join(f"User-agent: {bot}\nAllow: /\n\n" for bot in CRAWLERS)
    return groups + f"Sitemap: {origin}/sitemap.xml\n"


def sitemap(origin: str) -> str:
    dates = {**CORE_MODIFIED, **{f"/{p['slug']}/": p.get("modified", CHECKED_ISO)
                                for p in ARTICLE_PAGES}}
    if origin == old_urls.ORIGIN:
        dates.update(dict.fromkeys(archive.ARTICLES, archive.MODIFIED))
    entries = "".join(f"<url><loc>{origin}{path}</loc><lastmod>{modified}</lastmod></url>\n"
                      for path, modified in dates.items())
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + entries + "</urlset>\n")


def llms(x: dict, checker_players: int) -> str:
    plans = "\n".join(f"- {CLAIMS[key]['text']}" for key in ("counts", "filters", "held", "local", "offline", "leagues"))
    method = "\n".join(f"- {FACTS['method-' + key]['text']}" for key in ("bands", "spots", "horizon", "pool"))
    guide_pages = []
    for page in SEARCH_PAGES:
        guide_pages.append(page)
        if page['slug'] == 'linemate-alternative':
            guide_pages.extend(alternatives.ALTERNATIVE_PAGES)
    guides = "\n".join(f"### [{p['title']}]({ORIGIN}/{p['slug']}/)\n\n{p.get('llms_answer', p['answer'])}\n\n{p['note']}\n"
                       for p in guide_pages)
    hubs = "\n".join(f"- [{hub['title']}]({ORIGIN}/{hub['slug']}/) counts games at {hub['marks'][1]} or more "
                     f"{hub['stat']} in the 2025 regular season." for hub in HUB_PAGES.values())
    weekly_files = ", ".join(url.rsplit("/", 1)[-1] for url in (*PLAYER_SOURCES, PLAYER_2026_SOURCE))
    return f"""# {NAME}

> A planned desktop app for player and team statistics. In development for Mac and Windows.

{NAME} is for reading past games and seeing the counts behind a rate. There is no download or launch date. The examples on this site are built from data for the site. They describe games that were played. They do not say what will happen next or show a working desktop app.

## The app plan

{plans}

## Planned price

{CLAIMS['price']['text']}

{CLAIMS['keep']['text']}

## Free on the site today

The free [Streak checker]({ORIGIN}/{checker.SLUG}/) runs in your browser, on the home page and on its own page. It holds {checker_players} NFL quarterbacks, running backs, wide receivers and tight ends with recorded regular-season games from {checker.SEASONS[0]} to {checker.SEASONS[-1]}.

Choose a player, a yardage number and the last {checker.WINDOWS[0]} or {checker.WINDOWS[1]} games. The checker counts how often he reached the number, gives a Wilson range, and counts what came after similar runs in his own past games. It uses passing yards for quarterbacks, rushing yards for running backs and receiving yards for wide receivers and tight ends, based on the latest recorded position.

The page loads the data and does the counting in the browser. It does not send what you type. The player pages show game logs and counts at a fixed mark without JavaScript.

## How the counts and ranges work

Write down the player or team, the stat, the number and the window before counting. A result equal to the number counts as a reach. Missed games add no row and no zero. The denominator is every played game in that window, including games below the number.

Divide the reaches by the game count to find the observed share. Keep the raw count beside the rounded rate. If you filter by home or away, count again using only the games that pass the filter. If a player has played fewer games than the chosen window, show the games actually available.

For example, the site counts {x['team']} team points at or above {x['line']} in the {x['season']} regular season. The last {x['last_n']} played games give {x['last_k']} of {x['last_n']}, with a Wilson range of {x['last_lo']}% to {x['last_hi']}%. The full season gives {x['k']} of {x['n']}, with a range of {x['lo']}% to {x['hi']}%. Both windows use the same rule.

The Wilson range uses the count and the number of games to estimate how far the underlying rate might be from the observed share. Start with the share. The Wilson calculation adjusts its centre and works out how far to go on each side. The site rounds those two ends to whole percentages after the calculation.

Fewer games leave a wider range for the same observed share. Even a full season can mix different opponents, roles and conditions. The range assumes separate games with a steady underlying rate. It shows sampling doubt under that model. It gives no promise about the next game.

## How the later check works

{method}

The earlier rate puts the past spot in a band. The outcome counts games that reached the number after that spot, even if the later rate falls in a different band. The team study pools reaches and games across teams. A game can appear under more than one band because the bands are checked separately.

The individual player pages use their own logs for the later check. Their mark comes from the full {x['season']} season. That makes the results a description of stored games. The pooled player study sets its number from the earlier season, then checks similar runs in the following season. Read each study's counts and rules on its own.

## Page families

{len(CORE_MODIFIED)} main pages:

- [Home]({ORIGIN}/) shows the app plan, the free checker, computed examples, dated price comparisons and questions covered by the guides.
- [Price]({ORIGIN}/pricing/) gives the planned licence, optional updates and totals with and without those updates.
- Streak checker, linked above, is the free tool for entering a yardage number and checking recent and later games.
- The free [NFL team points checker]({ORIGIN}/{team_checker.SLUG}/) counts games at a points mark you choose.
- [Privacy]({ORIGIN}/privacy/) covers the site's visit counts and the app's planned account and privacy details.
- [Support]({ORIGIN}/support/) gives the email address and what to include when asking for help.
- [About]({ORIGIN}/about/) names the maker and credits the NFL data.

{len(guide_pages)} guide pages answer the questions below with examples, methods or dated comparisons.

{len(DATA_PAGES)} team scoring pages. The [NFL team scoring]({ORIGIN}/{NFL_INDEX['slug']}/) index compares 2025 and 2026 counts at the same 24-point mark. Its {len(DATA_PAGES) - 1} team pages give 2025 and 2026 game logs. The 2025 results include threshold cards, splits and a later-games check.

{len(PLAYER_DATA_PAGES)} player stats pages. The [NFL player stats]({ORIGIN}/{PLAYER_INDEX['slug']}/) index lists players by position and links to {len(PLAYER_DATA_PAGES) - 1} game logs. Each player page gives passing, rushing or receiving yards, recent and season counts, a range, splits, and a later check. The current season is shown separately where there are recorded games.

Each position page links to player logs and shows the game count at one shared yardage mark.

{hubs}

[NFL player runs]({ORIGIN}/{PLAYER_RUNS['slug']}/) shows the current and longest runs at each player's own yardage mark.

The [missing page]({ORIGIN}/404.html) links back to the app plan.

## Guides and answers

{guides}
## Data sources and credit

- Team scores, dates and opponents come from the nflverse schedules file, `{NFL_SOURCE.rsplit('/', 1)[-1]}`. Read {NFL_READ} for the earlier seasons and {NFL_READ_2026} for the current season.
- NFL player yards come from the nflverse weekly player statistics files: `{weekly_files}`. The earlier files were read {PLAYER_READ}. The current file was read {PLAYER_2026_READ}.
- NFL data: nflverse, licensed {NFL_LICENSE_LABEL}. Counts and ranges computed by {NAME}. The team, player and checker pages link to their data and the licence.
- The guide to free NBA player game logs points readers to the league's own game-log route. The Windows guide explains the NBA and NFL league routes.

Contact: {EMAIL}

Checked: {CHECKED}
"""


def article(config: dict, body: str) -> str:
    slug = config['slug']
    new_comparison = config in alternatives.ALTERNATIVE_PAGES
    if slug == LINEMATE['slug']:
        body = alternatives.add_links(body)
    checked = '' if new_comparison else f'Checked {config.get("checked", CHECKED)} · '
    return (f'<article><section class="hero search-hero"><h1>{e(config["title"])}</h1>'
            f'<p class="lede">{e(config["answer"])}</p>'
            f'<p class="byline">{checked}By Matthew Kerr, who makes BookBreaker</p>'
            + ('' if new_comparison else cta(player_study=slug == 'does-a-player-streak-hold-up'))
            + '</section><div class="search-body">' + body + '</div></article>')


def recovered_files():
    render = partial(page, ground=og.palette(CSS)["bg"])
    return {**archive.pages(render, ORIGIN), **old_urls.redirect_pages()}


def main() -> None:
    x = example()
    colours = og.palette(CSS)
    render = partial(page, ground=colours["bg"])
    current, previous = season_scores(), season_scores(season=2024)
    reports = {team: team_report(games, previous[team]) for team, games in current.items()}
    now = current_season_scores()
    players = player_reports()
    checker_data = checker.checker_data()
    checker_players = len(checker_data["players"])
    team_data = team_checker.team_data()
    team_path = f"/{team_checker.SLUG}/"
    team_breadcrumb = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{ORIGIN}/"},
        {"@type": "ListItem", "position": 2, "name": "NFL team scoring", "item": f"{ORIGIN}/{NFL_INDEX['slug']}/"},
        {"@type": "ListItem", "position": 3, "name": team_checker.TITLE, "item": ORIGIN + team_path},
    ]}
    game_count = len({game["id"] for games in current.values() for game in games})
    files = {
        "index.html": render("/", "BookBreaker: sports stats with the game count behind every trend",
                             f"{NAME} is in development for Mac and Windows. {CLAIMS['price']['text']} "
                             "Try the free NFL streak checker today.",
                             home(x, checker_data, game_count), "home", home_jsonld(ORIGIN, NAME)),
        "home.js": HOME_SCRIPT.read_text(),
        "pricing/index.html": render("/pricing/", "BookBreaker price: $39 once, then optional $19 a year",
                                     "BookBreaker's planned price: $39 once with 12 months of new games, then an optional "
                                     "$19 a year. In development; no checkout yet.", pricing()),
        f"{checker.SLUG}/index.html": render(f"/{checker.SLUG}/", checker.TITLE, checker.DESCRIPTION,
                                            checker.checker_body(checker_players), "search"),
        f"{checker.SLUG}/nfl.json": json.dumps(checker_data, separators=(",", ":")),
        f"{checker.SLUG}/checker.js": checker.SCRIPT,
        f"{team_checker.SLUG}/index.html": render(team_path, team_checker.TITLE, team_checker.DESCRIPTION,
                                                 team_checker.checker_body(team_data), "search", [team_breadcrumb]),
        f"{team_checker.SLUG}/nfl.json": json.dumps(team_data, separators=(",", ":")),
        f"{team_checker.SLUG}/checker.js": team_checker.SCRIPT,
        "privacy/index.html": render("/privacy/", "Privacy: BookBreaker",
                                     "What bookbreaker.bet counts and the planned app privacy details.", privacy(),
                                     jsonld=[{"@context": "https://schema.org", "@type": "WebPage",
                                              "url": f"{ORIGIN}/privacy/", "dateModified": CORE_MODIFIED["/privacy/"]}]),
        "support/index.html": render("/support/", f"Support: {NAME}", f"How to get help with {NAME}.", support(NAME)),
        "about/index.html": render("/about/", f"About {NAME}", f"Who makes {NAME} and where the NFL data comes from.",
                                   about(NAME)),
        "404.html": render("/404.html", "Page not found: BookBreaker",
                           "BookBreaker is in development.", not_found(), index=False),
        "llms.txt": llms(x, checker_players),
        "robots.txt": robots(ORIGIN),
        "sitemap.xml": sitemap(ORIGIN),
    }
    for config in ARTICLE_PAGES:
        slug = config['slug']
        url = f"{ORIGIN}/{slug}/"
        schema = {"@context": "https://schema.org", "@type": "Article", "headline": config['title'],
                  "description": config['description'], "mainEntityOfPage": url,
                  "author": {"@type": "Person", "name": "Matthew Kerr"},
                  "datePublished": config.get('published', PUBLISHED_ISO),
                  "dateModified": config.get('modified', CHECKED_ISO)}
        schemas = [schema]
        if config in alternatives.ALTERNATIVE_PAGES:
            body = article(config, alternatives.body(config))
            schema['datePublished'] = alternatives.PUBLISHED_ISO
            schemas.append(alternatives.jsonld(config))
        elif slug == LINEMATE['slug']:
            body = article(config, linemate(players, SEARCH_UPDATED))
        elif config in SEARCH_PAGES:
            body = article(config, ARTICLE_BODIES[slug](x))
        elif config in HUB_PAGES.values():
            body = position_body(config, players)
        elif config == NFL_INDEX:
            body = index_body(reports, now)
        elif slug == PLAYER_INDEX['slug']:
            body = player_index_body(players).replace('<nav class="position-nav"', position_links()
                                                      + '<nav class="position-nav"', 1)
        elif config == PLAYER_RUNS:
            body = nfl_runs.body(nfl_runs.report(), PLAYER_2026_READ)
            del schema["datePublished"]
            schemas.append({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{ORIGIN}/"},
                {"@type": "ListItem", "position": 2, "name": "NFL player stats", "item": f"{ORIGIN}/{PLAYER_INDEX['slug']}/"},
                {"@type": "ListItem", "position": 3, "name": "NFL player runs", "item": url},
            ]})
        elif 'player_id' in config:
            body = player_search_body(config, players[config['player_id']])
        else:
            code = config['abbreviation']
            body = team_body(config, reports[code], now.get(code, []), team_players(code))
        files[f"{config['slug']}/index.html"] = render(f"/{config['slug']}/", config['title'], config['description'],
                                                      body, "search", schemas)
    if ORIGIN == old_urls.ORIGIN:
        recovered = recovered_files()
        if set(files) & recovered.keys():
            raise ValueError('A recovered file would overwrite a content page')
        files.update(recovered)
    for rel, text in files.items():
        out = SITE / rel
        data = text.encode("utf-8")
        if not out.is_file() or out.read_bytes() != data:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
    og.draw_card(SITE / "og.png", NAME, colours)
    og.draw_icon(ICON_SOURCE, SITE / "icon-192.png")
    print(f"built {len(files) + 2} files; example {x['team']} {x['k']}/{x['n']} at {x['line']}+")


if __name__ == "__main__":
    main()
