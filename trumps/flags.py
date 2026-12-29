"""Country flag images (assets/flags/<iso2>.png)."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from .config import ROOT
from .data import Train

FLAG_DIR = ROOT / "assets" / "flags"
# Fallback for CSVs without a country_code column (the sample data).
NAME_TO_CODE = {"Germany": "DE", "USA": "US", "Netherlands": "NL"}


def flag_path(t: Train) -> Optional[Path]:
    code = t.country_code or NAME_TO_CODE.get(t.country, "")
    p = FLAG_DIR / f"{code.lower()}.png"
    return p if code and p.exists() else None
