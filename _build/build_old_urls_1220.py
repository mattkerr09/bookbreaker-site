"""Refresh the 20 December pages after running the standard site build."""

from html import escape
import re

from check_old_urls_1220 import (
    BYLINE, EXAMPLE_ID, MODIFIED, MOVED_TEXT, MOVE_ROOTS, ORIGIN, SITE,
    deleted_pages, selected_players, url_path,
)
from nfl_players import player_reports
from pages import PLAYER_PAGES

DESTINATION = "/nfl-player-stats/"
PLAYER_BODY = '<div class="search-body player-body">'


def moved_page(path):
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Page moved | BookBreaker</title>
  <link rel="canonical" href="{ORIGIN}{path}">
  <meta http-equiv="refresh" content="0; url={DESTINATION}">
</head>
<body>
  <main>
    <h1>Page moved</h1>
    <p>{MOVED_TEXT}.</p>
    <p><a href="{DESTINATION}">Go to NFL player stats</a></p>
  </main>
</body>
</html>
"""


def worked_example(player, report):
    recent, season = report["last"], report["season"]
    stat = player["stat"].replace("_", " ")
    yards = ", ".join(f"{value:,}" for value in report["scores"][-10:])
    return (
        f'<section {EXAMPLE_ID} aria-labelledby="worked-hit-rate-heading">'
        '<h2 id="worked-hit-rate-heading">Worked hit-rate example</h2>'
        f'<p>We took {escape(player["name"])}’s recorded games from the 2025 regular season '
        f'and marked every game with {report["threshold"]:,} {stat} or more. '
        'A game exactly at the mark counts.</p>'
        f'<p>Final {recent["n"]} recorded games (oldest first): {yards}. '
        f'That gives {recent["k"]} of {recent["n"]} games ({recent["pct"]}%). '
        f'Across the full regular season, the same mark gives '
        f'{season["k"]} of {season["n"]} games ({season["pct"]}%).</p>'
        f'<p class="byline">{escape(BYLINE)}</p></section>'
    )


def updated_player_page(file, example):
    source = file.read_text(encoding="utf-8")
    if source.count(PLAYER_BODY) != 1:
        raise ValueError(f"{file}: missing or repeated player body")
    previous = rf'{re.escape(PLAYER_BODY)}<section {EXAMPLE_ID}[^>]*>.*?</section>'
    source = re.sub(previous, PLAYER_BODY, source, flags=re.S)
    if EXAMPLE_ID in source:
        raise ValueError(f"{file}: worked example is in an unexpected location")
    source, changed = re.subn(r'"dateModified": "\d{4}-\d{2}-\d{2}"',
                             f'"dateModified": "{MODIFIED}"', source)
    if changed != 1:
        raise ValueError(f"{file}: missing or repeated article date")
    return source.replace(PLAYER_BODY, PLAYER_BODY + example, 1)


def main():
    player_slugs = selected_players()
    by_slug = {p["slug"].split("/")[-1]: p for p in PLAYER_PAGES}
    players = [by_slug[slug] for slug in player_slugs]
    reports = player_reports(players=players)
    sitemap = (SITE / "sitemap.xml").read_text(encoding="utf-8")
    files = {}
    for player in players:
        path = f"/{player['slug']}/"
        file = SITE / f"{player['slug']}/index.html"
        files[file] = updated_player_page(file, worked_example(player, reports[player["player_id"]]))
        loc = f"<loc>{ORIGIN}{path}</loc><lastmod>"
        sitemap, changed = re.subn(re.escape(loc) + r"\d{4}-\d{2}-\d{2}", loc + MODIFIED, sitemap)
        if changed != 1:
            raise ValueError(f"{path}: missing or repeated sitemap entry")
    files[SITE / "sitemap.xml"] = sitemap

    if not (SITE / DESTINATION.lstrip("/") / "index.html").is_file():
        raise ValueError(f"{DESTINATION} is missing from the built site")
    for rel in deleted_pages():
        if rel.split("/")[0] in MOVE_ROOTS:
            file = SITE / rel
            page = moved_page(url_path(rel))
            if file.exists() and file.read_text(encoding="utf-8") != page:
                raise ValueError(f"{rel}: refusing to overwrite a different page at the old URL")
            files[file] = page

    for file, source in files.items():
        data = source.encode("utf-8")
        if not file.exists() or file.read_bytes() != data:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
    print(f"Prepared {len(files) - len(players) - 1} moved pages and {len(players)} worked examples")


if __name__ == "__main__":
    main()
