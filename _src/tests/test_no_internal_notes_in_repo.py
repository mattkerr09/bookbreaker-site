"""Check all tracked text for private paths and internal notes."""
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
    r'Growth Guard|Merge Desk|Quality Desk'
)


class PublicRepoTests(unittest.TestCase):
    def test_tracked_text_has_no_internal_notes(self):
        tracked = subprocess.check_output(['git', 'ls-files', '-z'], cwd=SITE)
        hits = []
        for name in tracked.split(b'\0'):
            if not name:
                continue
            relative = Path(os.fsdecode(name))
            if relative == THIS_FILE or relative.parts[0] == '.github':
                continue
            path = SITE / relative
            data = os.fsencode(path.readlink()) if path.is_symlink() else path.read_bytes()
            if b'\0' in data:
                continue
            for number, line in enumerate(data.decode('utf-8', errors='surrogateescape').split('\n'), 1):
                if INTERNAL_NOTES.search(line):
                    hits.append(f'{relative}:{number}')
        self.assertFalse(hits, 'Private paths or internal notes found in:\n' + '\n'.join(hits))
