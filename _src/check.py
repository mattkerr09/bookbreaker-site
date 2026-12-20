"""The gate for bookbreaker.bet as a sports STATISTICS site. Exit 0 only when every check passes.

Why each check exists:
- BANNED: Dodo reviews the site before deciding on the product form. BookBreaker does not show wagers, sportsbook
  prices, tips or prizes, or link to sportsbooks. The banned words cover betting terms such as odds, picks, bets,
  edge, +EV and arbitrage. The domain name is the one allowed use of ".bet".
- LINKS: every internal link must resolve to a built file. Only analytics and cited data sources may link out. Links to sportsbooks fail.
- LEFTOVERS: only exact registered articles, scripts and redirect stubs may occupy the old routes.
"""
from __future__ import annotations

import html
import io
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

import archive
import build
import old_urls
import og
from alternatives import ALTERNATIVE_PATHS
from pages import PUBLISHED, REDIRECTS

SITE = Path(__file__).resolve().parents[1]
from content import NFL_LICENSE, NO_LINK_HOSTS
# README.md is listed because GitHub Pages copies it to /README.md as it is.
BANNED = re.compile(
    r"\bodds\b|\bpicks?\b|\bbets?\b|\bbetting\b|\bbettors?\b|\bedge\b|\+\s*EV\b|\bEV\b|\barbitrage\b|\barbs?\b|\bwagers?\b"
    r"|\bwagering\b|sportsbook|\bgambl|\bparlays?\b|\bprops?\b|\blocks?\b|\bbonus|\bpromo|\bpayouts?\b|\bjuice\b|\bvig\b"
    r"|\bspreads?\b|\bmoneyline|\bunderdog|\bfavou?rites?\b|\bhandicap|\btouts?\b|\bwin more\b|\bguarantee", re.I)
# Plausible's own option name, not visible text
PLAUSIBLE_OPTIONS = "\n      const options = { props: { page: location.pathname, button } };\n"
DOMAIN = re.compile(r"bookbreaker\.bet", re.I)
# Recorded player display names that collide with a banned word. They are names in the data, never the word itself.
RECORDED_NAMES = re.compile(r"\bDrew Lock\b")
OWN_HOST = "bookbreaker.bet"
NAME = build.NAME
ALLOWED_HOSTS = {"plausible.io", "github.com", "schema.org", "www.sitemaps.org"}
LEFTOVERS = ["guides", "sportsbooks", "calculators", "go", "promo-codes", "vs", "for", "best", "what-your-record-proves",
             "responsible-gambling", "offers", "how-we-are-paid", "how-it-works", "download", "ask", "ai-assistants",
             "account-longevity", "releases", "data", "media", "terms", "updater.json", "calc.js", "calc.py",
             "_build", "_data", "_drafts"]


def published_paths() -> list[str]:
    paths = [*PUBLISHED, *ALTERNATIVE_PATHS, *build.ADDED_PATHS]
    if OWN_HOST == old_urls.HOST:
        paths.extend(old_urls.RESTORED)
        paths.append(archive.SCRIPT)
    return paths


def allowed_hosts() -> set[str]:
    facts = json.loads((SITE / "_src/data/facts.json").read_text())
    return ALLOWED_HOSTS | {urlsplit(fact["source"]).hostname for fact in [*facts, {"source": NFL_LICENSE}]
                            if urlsplit(fact["source"]).scheme in ("http", "https")
                            and urlsplit(fact["source"]).hostname} - NO_LINK_HOSTS


def image_issues(name: str, data: bytes, size: tuple[int, int], max_bytes: int | None = None) -> list[str]:
    try:
        from PIL import Image
    except ModuleNotFoundError as error:
        if error.name != 'PIL':
            raise
        # In an export-only checkout accept ONLY the two byte-identical PNGs
        # verified by the archived build, never a new or unrecognised image.
        from hashlib import sha256
        baseline = Path(__file__).parent / 'tests/fixtures/home-baseline.json'
        expected = json.loads(baseline.read_text())['sha256']
        if name not in ('og.png', 'icon-192.png') or sha256(data).hexdigest() != expected[name]:
            return [f"{name}: invalid PNG or changed image requires Pillow"]
        if data[16:24] != b''.join(n.to_bytes(4, 'big') for n in size):
            return [f"{name}: expected a {size[0]}x{size[1]} PNG"]
    else:
        try:
            with Image.open(io.BytesIO(data)) as image:
                if image.format != "PNG" or image.size != size:
                    return [f"{name}: expected a {size[0]}x{size[1]} PNG"]
                image.verify()
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
            return [f"{name}: invalid PNG"]
    if max_bytes is not None and len(data) >= max_bytes:
        return [f"{name}: must be under {max_bytes} bytes"]
    return []


def head_issues(source: str, url: str, origin: str, ground: str, page_type: str) -> list[str]:
    match = re.search(r"<head>(.*?)</head>", source, re.S)
    if not match:
        return ["missing head"]
    head = match[1]
    titles = [html.unescape(t) for t in re.findall(r"<title>([^<]+)</title>", head)]
    values = {}
    for key, value in re.findall(r'<meta (?:name|property)="([^"]+)" content="([^"]*)">', head):
        values.setdefault(key, []).append(html.unescape(value))
    expected = {"og:title": titles, "og:description": values.get("description", []), "og:url": [url],
                "og:type": [page_type], "og:image": [origin + "/og.png"],
                "og:image:width": [str(og.SIZE[0])], "og:image:height": [str(og.SIZE[1])],
                "twitter:card": ["summary_large_image"], "theme-color": [ground]}
    fails = [f"wrong or missing {key}" for key, want in expected.items()
             if len(want) != 1 or not want[0] or values.get(key) != want]
    if head.count('<link rel="icon" href="/icon-192.png" type="image/png" sizes="192x192">') != 1:
        fails.append("wrong or missing 192x192 icon link")
    return fails


def floor_issues(published: dict[str, str]) -> list[str]:
    origin = "https://" + OWN_HOST
    css = SITE / "style.css"
    if not css.is_file():
        return ["missing style.css"]
    ground = og.palette(css)["bg"]
    fails = []
    for rel, source in published.items():
        if rel.endswith(".html"):
            path = "/" + rel.removesuffix("index.html")
            page_type = "website" if path in build.CORE_MODIFIED or path == "/404.html" else "article"
            fails.extend(f"{rel}: {issue}" for issue in head_issues(source, origin + path, origin, ground, page_type))
            footer = re.search(r"<footer>(.*?)</footer>", source, re.S)
            if not footer or footer[1].count('<a href="/support/">Support</a>') != 1:
                fails.append(f"{rel}: missing or repeated support link in footer")

    home = published.get("index.html", "")
    faq_sections = re.findall(r'<section\b[^>]*\bid="(?:faq|questions|search-faq)"', home)
    faq_lists = sum("faq" in classes.split() for classes in re.findall(r'<[^>]+\sclass="([^"]*)"', home))
    if (len(faq_sections) != 1 or faq_lists != 1
            or (build.home_faq(NAME) + '\n<section class="sec" id="search-pages">') not in home):
        fails.append("index.html: FAQ count, content or position is wrong")
    try:
        schemas = [json.loads(s) for s in re.findall(r'<script type="application/ld\+json">(.*?)</script>', home, re.S)]
    except ValueError:
        schemas = []
    if schemas != build.home_jsonld(origin, NAME):
        fails.append("index.html: home JSON-LD or FAQ answers are wrong")
    if build.support(NAME) not in published.get("support/index.html", ""):
        fails.append("support/index.html: support details are wrong")
    if published.get("robots.txt") != build.robots(origin):
        fails.append("robots.txt: crawler groups or sitemap URL are wrong")
    if published.get("sitemap.xml") != build.sitemap(origin):
        fails.append("sitemap.xml: page URLs or lastmod dates are wrong")

    llms = published.get("llms.txt", "")
    lines = [line.strip() for line in llms.splitlines() if line.strip()]
    if len(llms.encode("utf-8")) < 8000 or len(set(lines)) != len(lines):
        fails.append("llms.txt: expected at least 8000 bytes and no repeated content lines")
    if f"[Support]({origin}/support/)" not in llms:
        fails.append("llms.txt: missing support page")

    for name, size, max_bytes in (("og.png", og.SIZE, og.MAX_BYTES), ("icon-192.png", (192, 192), None)):
        path = SITE / name
        if path.is_file():
            fails.extend(image_issues(name, path.read_bytes(), size, max_bytes))
        else:
            fails.append(f"missing {name}")
    return fails


# 272aa076: these strings are required in the original URL fields. Keep
# scanning the text, including any occurrences outside registered fields.
ROUTE_FIELDS = re.compile(
    r'(?P<prefix>href="|content="(?:0; url=)?|"mainEntityOfPage": "|<loc>)'
    r'(?P<url>(?:https://bookbreaker\.bet)?/[a-z0-9_/-]+(?:#[a-z0-9_-]+)?)(?="|</loc>)')
REGISTERED = set(archive.ARTICLES) | set(REDIRECTS.values())
# Like Drew Lock, these are exact proper names, confined to their own records.
NAMES_BY_FILE = {
    "sportsbooks/me/index.html": "Gambling Control Unit, Maine Department of Public Safety",
    "sportsbooks/tn/index.html": "Tennessee Sports Wagering Council",
    "sportsbooks/index.html": "<h3>Underdog Sports</h3>",
    "go/underdog/index.html": ">Underdog Sports directory entry</a>",
}


def scan_archive_fields(rel, text):
    if rel == 'index.html':
        # The home footer links only to the directory index. Still scan the label.
        return text.replace(f'<a href="{archive.DIRECTORY}">', '<a href="">')

    def replace(match):
        path = match['url'].removeprefix(old_urls.ORIGIN)
        return match['prefix'] if path in REGISTERED else match[0]

    if rel in NAMES_BY_FILE:
        text = text.replace(NAMES_BY_FILE[rel], '')
    # Fragment identifiers are inherited from the shortcut filenames.
    if rel == 'sportsbooks/index.html':
        for key in archive.OPERATORS:
            text = text.replace(f'id="operator-{key}"', '')
    return ROUTE_FIELDS.sub(replace, text)


def main() -> int:
    fails: list[str] = []
    hosts = allowed_hosts()
    published = {}
    paths = published_paths()
    # Indexable content keeps every head and footer rule. A redirect must
    # match the entire minimal template as well as the word and link rules.
    redirects = {rel: old_urls.moved_page(target) for rel, target in REDIRECTS.items()} if OWN_HOST == old_urls.HOST else {}
    recovered = build.recovered_files() if redirects else {}
    fails.extend(old_urls.tree_issues(SITE, recovered))
    for rel in [*paths, *redirects]:
        p = SITE / rel
        if not p.exists():
            fails.append(f"missing {rel}")
            continue
        text = p.read_text()
        if rel not in redirects:
            published[rel] = text
        visible = text.replace(PLAUSIBLE_OPTIONS, "\n\n", 1) if rel == "home.js" else text
        if rel in recovered or (recovered and rel in ('sitemap.xml', 'index.html')):
            visible = scan_archive_fields(rel, visible)
        visible = RECORDED_NAMES.sub("", DOMAIN.sub("", re.sub(r"<script[^>]*src=\"[^\"]*\"", "", visible)))
        for m in BANNED.finditer(visible):
            line = visible.count("\n", 0, m.start()) + 1
            fails.append(f"{rel}:{line}: banned word {m.group(0)!r}")
        if rel.endswith(".html"):
            for href in re.findall(r'href="([^"]+)"', text):
                if rel == 'responsible-gambling/index.html' and href in ('tel:+18006973738', 'sms:+18006973738'):
                    continue
                if href.startswith(("mailto:", "#")):
                    continue
                if href.startswith("/"):
                    path = href.split("#")[0].split("?")[0]
                    target = SITE / path.lstrip("/")
                    if path.endswith("/"):
                        target = target / "index.html"
                    if not (target.exists() or (SITE / (path.lstrip("/") or "index.html")).exists()):
                        fails.append(f"{rel}: internal link {href} has no file")
                    continue
                host = re.sub(r"^https?://", "", href).split("/")[0].lower()
                if host == OWN_HOST:
                    continue
                if host not in hosts:
                    fails.append(f"{rel}: outbound link to {host} is not allowed")
            # Only the Organization identity in the home JSON-LD is retained.
            if text.count(build.COMPANY_URL) != text.count(f'"url": "{build.COMPANY_URL}"'):
                fails.append(f"{rel}: unexpected company link")
    fails.extend(floor_issues(published))
    roots = {rel.split('/')[0] for rel in recovered}
    for name in LEFTOVERS:
        if name in roots:
            continue  # tree_issues checked every entry, including non-HTML files.
        if name == '_build' and redirects and (SITE / name).is_dir() and not (SITE / name).is_symlink():
            # 5342e721 removed the old generator. Only the private recovery
            # sources and records are permitted here, never public assets.
            private = {'build_old_urls_1220.py', 'check_old_urls_1220.py', 'old_url_destinations.tsv',
                       'old_urls_1220.txt', 'player_examples_1220.txt'}
            for entry in (SITE / name).rglob('*'):
                rel = entry.relative_to(SITE / name).as_posix()
                if entry.is_symlink() or not (
                        (entry.is_file() and rel in private) or (entry.is_dir() and rel == '__pycache__')
                        or re.fullmatch(r'__pycache__/(?:build|check)_old_urls_1220\.cpython-\d+\.pyc', rel)):
                    fails.append(f"leftover from the old product: {name}/{rel}")
            continue
        if (SITE / name).exists():
            fails.append(f"leftover from the old product: {name}")
    expected_paths = set(paths) | set(redirects)
    for p in SITE.rglob("*.html"):
        rel = str(p.relative_to(SITE))
        if not rel.startswith("_src") and not any(part.startswith(".") for part in p.relative_to(SITE).parts) \
                and rel not in expected_paths:
            fails.append(f"unexpected page in the published tree: {rel}")
    for f in fails:
        print("FAIL", f)
    print("SITE GREEN" if not fails else f"{len(fails)} problem(s)")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
