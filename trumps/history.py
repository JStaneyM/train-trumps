"""Remembers what was posted so the same card / list / pair isn't repeated."""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import List, Set


class History:
    def __init__(self, path: Path = None):
        self.path = Path(path) if path else None
        self.entries: List[dict] = []
        if self.path and self.path.exists():
            self.entries = json.loads(self.path.read_text(encoding="utf-8"))

    def recent(self, kind: str, days: int, today: date) -> Set[str]:
        if days <= 0:
            return set()
        cutoff = today - timedelta(days=days)
        return {
            e["key"]
            for e in self.entries
            if e["kind"] == kind and date.fromisoformat(e["date"]) > cutoff
        }

    def add(self, day: date, kind: str, key: str, title: str) -> None:
        self.entries = [e for e in self.entries if not (e["date"] == day.isoformat() and e["kind"] == kind)]
        self.entries.append({"date": day.isoformat(), "kind": kind, "key": key, "title": title})

    def save(self) -> None:
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.entries, indent=2, ensure_ascii=False), encoding="utf-8")
