#!/usr/bin/env python3
"""Copy only the files a visitor's browser needs into the folder GitHub Pages publishes.

Why: with the old "deploy from branch" setting, every tracked file was a public URL, so notes, tests and
scripts in this repo were readable on the live domain (2026-12-07 sweep). This is an allowlist: a new file
type or folder stays private until it is added here on purpose.

Usage: python3 scripts/stage_public.py <out-dir> [--list]
"""
import shutil
import subprocess
import sys
from pathlib import Path

PUBLIC_EXT = {
    ".html", ".css", ".js", ".mjs", ".xml", ".txt", ".webmanifest", ".json",
    ".svg", ".png", ".jpg", ".jpeg", ".webp", ".avif", ".gif", ".ico",
    ".woff", ".woff2", ".ttf", ".otf", ".pdf", ".mp4", ".webm", ".csv", ".wasm",
}
PUBLIC_NAMES = {"CNAME"}
PRIVATE_DIRS = {"scripts", "tools", "tests", "test", "e2e", "node_modules", "research", "notes", "drafts", "docs-internal"}
PRIVATE_NAMES = {"package.json", "package-lock.json", "tsconfig.json", "playwright.config.ts", "playwright.config.js"}


def public(path):
    parts = path.split("/")
    if any(part.startswith((".", "_")) for part in parts):
        return False  # dot and underscore paths are internal (git, tooling, proofs, sources)
    if parts[0] in PRIVATE_DIRS or parts[-1] in PRIVATE_NAMES:
        return False
    return parts[-1] in PUBLIC_NAMES or Path(parts[-1]).suffix.lower() in PUBLIC_EXT


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    root = Path(__file__).resolve().parents[1]
    files = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, check=True).stdout
    tracked = [f for f in files.decode().split("\0") if f]
    keep = [f for f in tracked if public(f)]
    if "--list" in sys.argv:
        print("\n".join(sorted(set(tracked) - set(keep))))
        return
    out = Path(sys.argv[1]).resolve()
    if out == root or root in out.parents and out.name not in {"_site"}:
        sys.exit("refusing to write inside the repo except ./_site")
    shutil.rmtree(out, ignore_errors=True)
    for f in keep:
        dest = out / f
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / f, dest)
    if not (out / "index.html").is_file():
        sys.exit("no index.html staged")
    print(f"staged {len(keep)} of {len(tracked)} tracked files into {out}")


if __name__ == "__main__":
    main()
