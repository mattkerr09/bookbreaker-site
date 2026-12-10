"""Check repo text for private paths and internal notes."""
import os
from pathlib import Path
import re
import subprocess
import unittest

SITE = Path(__file__).resolve().parents[2]
THIS_FILE = Path(__file__).resolve().relative_to(SITE)
INTERNAL_NOTES = re.compile(
    r'/Users/matthewkerr|~/ops|launch/ORG|RULES [0-9]+|MATTHEW-SAID|codex/jobs|'
    r'cx-20[0-9]{6}|CEO-OPEN|X-Actor|\bCEO\b|Article Studio|Conversion Desk|'
    r"Growth Guard|Merge Desk|Quality Desk|ops/bin/|'launch'|PLAN-FIXES|WIN-PLAN|DODO-PRODUCT-FORM"
    r'|similarity-gate|job item [0-9]'
)


def repo_files():
    try:
        tracked = subprocess.check_output(['git', 'ls-files', '-z'], cwd=SITE, stderr=subprocess.DEVNULL)
    except (FileNotFoundError, subprocess.CalledProcessError):
        print('Git file list unavailable. Scanning the folder.')
        for folder, dirs, files in os.walk(SITE):
            dirs[:] = [name for name in dirs if name not in {'.git', '.github', '_site', '__pycache__'}
                       and not name.startswith('.env')]
            for name in files:
                if name != '.git':
                    yield (Path(folder) / name).relative_to(SITE)
    else:
        yield from (Path(os.fsdecode(name)) for name in tracked.split(b'\0') if name)


class PublicRepoTests(unittest.TestCase):
    def test_tracked_text_has_no_internal_notes(self):
        hits = []
        for relative in repo_files():
            if (relative == THIS_FILE or relative.parts[0] == '.github'
                    or relative.name.startswith('.env') or relative.suffix == '.env'):
                continue
            path = SITE / relative
            try:
                data = os.fsencode(path.readlink()) if path.is_symlink() else path.read_bytes()
            except FileNotFoundError:
                print(f'Skipping missing file {relative}.')
                continue
            if b'\0' in data:
                continue
            for number, line in enumerate(data.decode('utf-8', errors='surrogateescape').split('\n'), 1):
                if INTERNAL_NOTES.search(line):
                    hits.append(f'{relative}:{number}')
        self.assertFalse(hits, 'Private paths or internal notes found in:\n' + '\n'.join(hits))
