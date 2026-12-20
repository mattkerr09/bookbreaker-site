"""Verify the 20 December recovery in the static Pages output, offline."""

from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from io import BytesIO
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

SITE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(SITE / "_src"), str(SITE / "scripts")]
from stage_public import public
import archive
from old_urls import RESTORED, REDIRECTS, MOVED_TEXT, ORIGIN, moved_page
from worked_examples import BYLINE, EXAMPLE_ID, MODIFIED, PLAYERS, UNIDENTIFIED

PIVOT = "5342e721"
KNOWN_PLAYERS = {"jahmyr-gibbs", "ashton-jeanty", "patrick-mahomes"}


def deleted_pages():
    result = subprocess.run(
        ["git", "-C", str(SITE), "show", "--format=", "--diff-filter=D", "--name-only", "-z", PIVOT],
        check=True, capture_output=True, text=True,
    )
    return sorted(path for path in result.stdout.split("\0") if path.endswith(".html"))


def url_path(file):
    return "/" + file.removesuffix("index.html") if file.endswith("/index.html") else "/" + file


def public_file(path):
    file = path.lstrip("/")
    if path.endswith("/"):
        file += "index.html"
    return SITE / file if public(file) and (SITE / file).is_file() else None


class PageHead(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.canonicals = []
        self.refresh = []
        self.links = []
        self.main_text = []
        self.sections = []
        self.in_prose = False
        self.in_head = False
        self.in_main = False
        self.has_base = False
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "head":
            self.in_head = True
        if tag == "main":
            self.in_main = True
        if tag == "base":
            self.has_base = True
        if self.in_head:
            if tag == "link" and "canonical" in attrs.get("rel", "").lower().split():
                self.canonicals.append(attrs.get("href"))
            if tag == "meta" and attrs.get("http-equiv", "").lower() == "refresh":
                self.refresh.append(attrs.get("content", ""))
        if self.in_main and tag == "a":
            self.links.append(attrs.get("href"))
        if self.in_main and tag in ("h2", "p"):
            if tag == "h2":
                self.sections.append([])
            self.in_prose = "hidden" not in attrs and attrs.get("aria-hidden") != "true"

    def handle_endtag(self, tag):
        if tag in ("h2", "p"):
            self.in_prose = False
        if tag == "head":
            self.in_head = False
        if tag == "main":
            self.in_main = False

    def handle_data(self, data):
        if self.in_main:
            self.main_text.append(data)
            if self.in_prose and self.sections:
                self.sections[-1].append(data)


def sitemap_dates():
    namespace = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    tree = ET.parse(SITE / "sitemap.xml")
    return {entry.findtext(namespace + "loc"): entry.findtext(namespace + "lastmod")
            for entry in tree.findall(namespace + "url")}


def originals(files, revision="272aa076"):
    # Read only the deleted public HTML. Never trust the new TSV as evidence
    # of the old page's purpose (224761e5:CHECK-VERDICT.md, findings 1-2).
    result = subprocess.run(["git", "-C", str(SITE), "cat-file", "--batch"],
                            input="".join(f"{revision}:{file}\n" for file in files).encode(),
                            check=True, capture_output=True)
    stream = BytesIO(result.stdout)
    for file in files:
        _, kind, size = stream.readline().split()
        if kind != b"blob":
            raise ValueError(file)
        yield file, stream.read(int(size)).decode()
        if stream.read(1) != b"\n":
            raise ValueError(file)


def historical_target(file, original):
    head = PageHead(original)
    if not head.refresh:
        return url_path(file)
    if file.startswith("go/"):
        return "/sportsbooks/#operator-" + file.split("/")[1]
    refresh, = head.refresh
    return refresh.split("url=")[1]


# The two refreshes in 272aa076 share a target. Check each answer separately
# against d7603595's full guides, and the fee row against 272aa076:70-78.
GUIDE_ANSWERS = {
    "/guides/how-many-bets-are-you-actually-making/": (
        "How many independent observations do twelve entries represent?",
        "n / (1 + (n − 1) × r)", "45% correlation, 12 / 5.95 gives about 2.02 independent observations",
        "15% correlation, 12 / 2.65 gives about 4.53",
    ),
    "/guides/how-much-of-your-bankroll-should-be-live/": (
        "One entry and total outstanding exposure",
        "single entry", "Total outstanding exposure is the sum committed across all open entries",
        "17 October 2026", "balance of 20,000", "5% cap on one entry was 1,000.00",
        "5,000 at once", "25% threshold for total exposure", "eleven correlated entries",
        "next entry from 1,000.00 to 409.96",
    ),
    "/guides/kalshi-vs-polymarket-arbitrage-after-fees/": (
        "What the record shows",
        "47 cents on Kalshi", "50 cents on Polymarket US", "100 pairs", "$3.00 gap",
        "Kalshi charged $1.75", "Polymarket US charged $1.74", "$3.49 in fees left a $0.49 loss",
    ),
}


def has_answer(path, page):
    if path not in GUIDE_ANSWERS:
        return True
    heading, *details = GUIDE_ANSWERS[path]
    for section in page.sections:
        text = " ".join(" ".join(section).split())
        # A 25% threshold must never satisfy the separate 5% cap.
        if text.startswith(heading + " ") and all(
                re.search(r"(?<!\w)" + re.escape(detail) + r"(?!\w)", text) for detail in details):
            return True
    return False


def check_moves(files, dates):
    problems = []
    absent = []
    listed_paths = {urlsplit(url).path.rstrip("/").removesuffix("/index.html")
                    for url in dates}
    if files != sorted([*RESTORED, *REDIRECTS]) or len(files) != 174:
        problems.append("Recovery inventory differs from the deleted HTML files")
    # 272aa076 contained 118 real pages in addition to the 331 current URLs.
    if len(dates) != 449 or len(ET.parse(SITE / "sitemap.xml").getroot()) != 449:
        problems.append("Expected 449 distinct sitemap entries")
    checked = 0
    for file, original in originals(files):
        path = url_path(file)
        expected = historical_target(file, original)
        page = public_file(path)
        if page is None:
            absent.append(file)
            continue
        source = page.read_text(encoding="utf-8")
        head = PageHead(source)
        if expected == path:
            schemas = [json.loads(value) for value in
                       re.findall(r'<script type="application/ld\+json">(.*?)</script>', source, re.S)]
            modified = [obj.get("dateModified") for obj in schemas if obj.get("@type") == "Article"]
            old_date = re.search(r'<time datetime="(\d{4}-\d{2}-\d{2})"', original)
            if (not old_date or f'Original page <time datetime="{old_date[1]}">' not in source
                    or file not in RESTORED or head.refresh or head.has_base or "noindex" in source.lower()
                    or head.canonicals != [ORIGIN + path] or modified != [archive.MODIFIED]
                    or dates.get(ORIGIN + path) != archive.MODIFIED or source.count("<h1>") != 1
                    or len(" ".join(head.main_text)) < 200
                    or ('data-calc="' in original and '<form data-method="' not in source)
                    or (path == "/responsible-gambling/" and not all(
                        item in source for item in ('tel:+18006973738', 'sms:+18006973738', 'self-exclusion')))):
                problems.append(f"{path} needs its own dated, indexable article")
                continue
            if not has_answer(path, head):
                problems.append(f"{path} needs its original worked example under {GUIDE_ANSWERS[path][0]}")
                continue
            checked += 1
            continue
        if path.rstrip("/") in listed_paths:
            problems.append(f"{path} is in the sitemap")
        refresh = re.fullmatch(r"0\s*;\s*url=(/(?:[a-z0-9_-]+/)*(?:#[a-z0-9_-]+)?)", head.refresh[0], re.I) \
            if len(head.refresh) == 1 else None
        if not refresh or head.links != [refresh[1]]:
            problems.append(f"{path} needs one zero-delay refresh and a matching link")
            continue
        target = refresh[1]
        canonical, _, anchor = target.partition("#")
        # 287cb3b2 uses an anchor for navigation and the page URL for indexing.
        # The old-domain move must agree with the final page, just as in
        # _src/redirects.py. A self-canonical contradicts the zero-delay move.
        if (target != expected or target != REDIRECTS.get(file) or head.canonicals != [ORIGIN + canonical]
                or head.has_base or "noindex" in source.lower()
                or MOVED_TEXT not in " ".join(" ".join(head.main_text).split())
                or source != moved_page(target)):
            problems.append(f"{path} needs the registered destination canonical, visible link and moved notice")
            continue
        target_file = public_file(canonical)
        if ORIGIN + canonical not in dates or target_file is None:
            problems.append(f"{path} points to {target}, which is not a built sitemap page")
            continue
        final = target_file.read_text(encoding="utf-8")
        target_head = PageHead(final)
        if anchor and final.count(f' id="{anchor}"') != 1:
            problems.append(f"{path} needs a unique destination section {anchor}")
            continue
        if target_head.canonicals != [ORIGIN + canonical] or target_head.refresh or "noindex" in final.lower():
            problems.append(f"{path} points to {target}, which is not a final canonical page")
            continue
        if not has_answer(path, target_head):
            problems.append(f"{path} needs its answer at {target} under {GUIDE_ANSWERS[path][0]}")
            continue
        checked += 1
    if absent:
        problems.append(f"{len(absent)} historical pages missing: " + ", ".join(map(url_path, absent)))
    print(f"Verified {checked}/{len(files)} deleted HTML routes in the static Pages output")
    return problems


def selected_players():
    return list(PLAYERS)


def check_examples(dates):
    from player_data import PLAYER_DATA, published_logs, thresholds
    from stats import rate

    requested = selected_players()
    selection = set(requested)
    problems = []
    # b5c90469 records exactly three names. The remaining seven slots have
    # no identities in the saved selection. Do not guess from page order.
    if (not KNOWN_PLAYERS <= selection or len(requested) != len(selection)
            or len(selection) + UNIDENTIFIED != 10):
        problems.append("Worked examples must match the distinct recorded player names")
    players = {p["short_slug"]: p for p in published_logs()}
    if selection - players.keys():
        problems.append("Unknown player slugs: " + ", ".join(sorted(selection - players.keys())))

    reports = {}
    if PLAYER_DATA.exists():
        from nfl_players import player_reports
        from pages import PLAYER_PAGES
        named = [p for p in PLAYER_PAGES if p["short_slug"] in selection]
        raw = player_reports(players=named)
        reports = {p["short_slug"]: raw[p["player_id"]] for p in named}
        if reports.keys() != selection:
            problems.append("Missing raw player report")
    checked = 0
    example = re.compile(r'<section id="worked-hit-rate-example"[^>]*>(.*?)</section>', re.S)
    for slug, player in players.items():
        path = f"/{player['slug']}/"
        page = public_file(path)
        if not page:
            if slug in selection:
                problems.append(f"{path} missing from the static Pages output")
            continue
        source = page.read_text(encoding="utf-8")
        if slug not in selection:
            if EXAMPLE_ID in source:
                problems.append(f"{path} has an example but is outside the recorded selection")
            continue
        sections = example.findall(source)
        if len(sections) != 1 or source.count(EXAMPLE_ID) != 1:
            problems.append(f"{path} needs exactly one worked example")
            continue
        from html import unescape
        visible = unescape(re.sub(r"<[^>]+>", " ", sections[0]))
        visible = " ".join(visible.split())
        scores = player["scores"]
        threshold = thresholds(player["median"])[1]
        report = dict(scores=scores, threshold=threshold, last=rate(scores[-10:], threshold),
                      season=rate(scores, threshold))
        if slug in reports and any(reports[slug][key] != value for key, value in report.items()):
            problems.append(f"{path} differs from the source player report")
        # Check every 2025 row too. The public checker uses day offsets and the
        # page uses a week/date table, so a shifted game must fail either way.
        table = re.search(r'<table><caption>[^<]*: 2025 log .*?</table>', source, re.S)
        cells = re.findall(r'<tr>(.*?)</tr>', table[0], re.S) if table else []
        rows = [re.findall(r'<t[hd][^>]*>(.*?)</t[hd]>', row) for row in cells]
        column = player["stat"].replace("_", " ").capitalize()
        if (not rows or rows[0].count(column) != 1 or rows[0].count("Date") != 1
                or any(len(row) != len(rows[0]) for row in rows[1:])
                or [row[rows[0].index("Date")] for row in rows[1:]] != player["dates"]
                or [row[rows[0].index(column)] for row in rows[1:]] != list(map(str, scores))):
            problems.append(f"{path} game log differs from the published checker")
            continue
        recent, season = report["last"], report["season"]
        yards = ", ".join(f"{value:,}" for value in report["scores"][-10:])
        pieces = [
            "Worked hit-rate example",
            f"{report['threshold']:,} {player['stat'].replace('_', ' ')} or more",
            f"Final {recent['n']} recorded games (oldest first): {yards}.",
            f"{recent['k']} of {recent['n']} games ({recent['pct']}%)",
            f"{season['k']} of {season['n']} games ({season['pct']}%)",
            "2025 regular season",
            BYLINE,
        ]
        if any(text not in visible for text in pieces):
            problems.append(f"{path} has incomplete or incorrect worked-example content")
            continue
        schemas = [json.loads(value) for value in
                   re.findall(r'<script type="application/ld\+json">(.*?)</script>', source, re.S)]
        article_dates = [schema.get("dateModified") for schema in schemas if schema.get("@type") == "Article"]
        if dates.get(ORIGIN + path) != MODIFIED or article_dates != [MODIFIED]:
            problems.append(f"{path} needs the example date in its Article and sitemap")
            continue
        checked += 1
    print(f"Verified {checked}/{len(requested)} named examples against local game data. "
          f"{UNIDENTIFIED} of 10 identities unavailable in the selection record.")
    return problems


def main():
    files = deleted_pages()
    if sys.argv[1:] == ["--list-old-urls"]:
        for file in files:
            print(ORIGIN + url_path(file))
        return 0
    if sys.argv[1:]:
        sys.exit(f"Usage: {Path(__file__).name} [--list-old-urls]")
    dates = sitemap_dates()
    problems = check_moves(files, dates) + check_examples(dates)
    for problem in problems:
        print(f"FAIL {problem}")
    return int(bool(problems))


if __name__ == "__main__":
    sys.exit(main())
