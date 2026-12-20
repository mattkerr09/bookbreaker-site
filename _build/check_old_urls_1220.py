"""Verify the 20 December recovery in the static Pages output, offline."""

from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

SITE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(SITE / "_src"), str(SITE / "scripts")]
from stage_public import public

ORIGIN = "https://bookbreaker.bet"
PIVOT = "5342e721"
MOVE_ROOTS = {"best", "calculators", "vs"}
MOVED_TEXT = "This page moved: BookBreaker is now a player-stats checker"
PLAYER_LIST = Path(__file__).with_name("player_examples_1220.txt")
KNOWN_PLAYERS = {"jahmyr-gibbs", "ashton-jeanty", "patrick-mahomes"}
EXAMPLE_ID = 'id="worked-hit-rate-example"'
MODIFIED = "2026-12-20"
BYLINE = "Added 20 December 2026 by Kerr & Company"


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

    def handle_endtag(self, tag):
        if tag == "head":
            self.in_head = False
        if tag == "main":
            self.in_main = False

    def handle_data(self, data):
        if self.in_main:
            self.main_text.append(data)


def sitemap_dates():
    namespace = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    tree = ET.parse(SITE / "sitemap.xml")
    return {entry.findtext(namespace + "loc"): entry.findtext(namespace + "lastmod")
            for entry in tree.findall(namespace + "url")}


def check_moves(files, dates):
    problems = []
    absent = []
    listed_paths = {urlsplit(url).path.rstrip("/").removesuffix("/index.html")
                    for url in dates}
    checked = 0
    for file in files:
        path = url_path(file)
        if path.rstrip("/") in listed_paths:
            problems.append(f"{path} is in the sitemap")
        page = public_file(path)
        if page is None:
            absent.append(file)
            continue
        head = PageHead(page.read_text(encoding="utf-8"))
        if (head.canonicals != [ORIGIN + path] or head.has_base
                or MOVED_TEXT not in " ".join(" ".join(head.main_text).split())):
            problems.append(f"{path} needs the self canonical and moved notice")
            continue
        refresh = re.fullmatch(r"0\s*;\s*url=(/[a-z0-9/-]+/)", head.refresh[0], re.I) \
            if len(head.refresh) == 1 else None
        if not refresh or head.links != [refresh[1]]:
            problems.append(f"{path} needs one zero-delay refresh and a matching link")
            continue
        target = refresh[1]
        target_file = public_file(target)
        if ORIGIN + target not in dates or target_file is None:
            problems.append(f"{path} points to {target}, which is not a built sitemap page")
            continue
        target_head = PageHead(target_file.read_text(encoding="utf-8"))
        if target_head.canonicals != [ORIGIN + target] or target_head.refresh:
            problems.append(f"{path} points to {target}, which is not a final canonical page")
            continue
        checked += 1
    within_scope = [file for file in absent if file.split("/")[0] in MOVE_ROOTS]
    outside_scope = len(absent) - len(within_scope)
    if within_scope:
        problems.append(f"{len(within_scope)} in-scope moved pages missing: "
                        + ", ".join(map(url_path, within_scope)))
    if outside_scope:
        problems.append(f"{outside_scope} moved pages missing outside allowed paths "
                        "(see --list-old-urls)")
    print(f"Verified {checked}/{len(files)} deleted HTML routes in the static Pages output")
    return problems


def selected_players():
    if not PLAYER_LIST.exists():
        return sorted(KNOWN_PLAYERS)
    return [line.strip() for line in PLAYER_LIST.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")]


def check_examples(dates):
    from nfl_players import player_reports
    from pages import PLAYER_PAGES

    requested = selected_players()
    players = {p["slug"].split("/")[-1]: p for p in PLAYER_PAGES}
    selection = set(requested)
    problems = []
    if len(requested) != 10 or len(selection) != 10 or not KNOWN_PLAYERS <= selection:
        problems.append(f"Search Console selection needs 10 distinct player pages, including the "
                        f"three named in the brief. Found {len(selection)} recorded")
    if selection - players.keys():
        problems.append("Unknown player slugs: " + ", ".join(sorted(selection - players.keys())))

    reports = player_reports(players=[players[slug] for slug in requested if slug in players])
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
        report = reports[player["player_id"]]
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
    print(f"Verified {checked}/10 player examples against the local game data")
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
