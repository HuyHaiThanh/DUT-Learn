"""Windows PowerShell 5.1 reads a .ps1 without BOM as ANSI, garbling Vietnamese text.

RV19: demo-warmup.ps1 sent its default question as mojibake ("Biáº¿n lÃ  gÃ¬?").
"""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_powershell_scripts_with_non_ascii_text_have_utf8_bom():
    files = subprocess.run(
        ["git", "ls-files", "*.ps1"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split()
    assert files
    missing = [
        name
        for name in files
        if any(byte > 127 for byte in (ROOT / name).read_bytes())
        and not (ROOT / name).read_bytes().startswith(b"\xef\xbb\xbf")
    ]
    assert missing == []
