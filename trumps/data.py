"""Load and query the train catalogue (a CSV file)."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Collection, Dict, List, Optional, Tuple

NUMERIC_FIELDS = ("speed_kmh", "power_kw", "tractive_effort_kn", "weight_t", "length_m")
REQUIRED_COLUMNS = ("id", "name", "country")
_TRUE = {"1", "true", "yes", "y", "ja"}
_FALSE = {"0", "false", "no", "n", "nee", "nein"}


class DataError(Exception):
    pass


@dataclass
class Train:
    id: str
    name: str
    country: str
    engine_type: str = ""
    year: Optional[int] = None
    speed_kmh: Optional[float] = None
    power_kw: Optional[float] = None
    tractive_effort_kn: Optional[float] = None
    weight_t: Optional[float] = None
    length_m: Optional[float] = None
    in_service: Optional[bool] = None
    card_set: str = ""
    fun_fact: str = ""
    train_image: Optional[Path] = None
    card_image: Optional[Path] = None
    country_code: str = ""        # ISO-2, optional; used to find the flag image

    def value(self, field: str) -> Optional[float]:
        return getattr(self, field)

    @property
    def subtitle(self) -> str:
        parts = [self.country, self.engine_type, str(self.year) if self.year else ""]
        return " • ".join(p for p in parts if p)


def _num(raw: str, row_no: int, col: str) -> Optional[float]:
    raw = (raw or "").strip().replace(",", "")
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        raise DataError(f"row {row_no}: column '{col}' is not a number: {raw!r}")


class Dataset:
    def __init__(self, trains: List[Train], warnings: List[str]):
        self.trains = trains
        self.warnings = warnings
        self.by_id: Dict[str, Train] = {t.id: t for t in trains}

    @classmethod
    def load(cls, csv_path: Path, check_files: bool = True) -> "Dataset":
        """check_files=False skips the "does the picture exist" test, for the cloud job, which downloads each
        picture only when a post actually uses it (see remote.enable_lazy_fetch)."""
        csv_path = Path(csv_path)
        if not csv_path.exists():
            raise DataError(f"data file not found: {csv_path}")
        base = csv_path.parent
        trains: List[Train] = []
        warnings: List[str] = []
        seen = set()
        with open(csv_path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            cols = [c.strip().lower() for c in (reader.fieldnames or [])]
            missing = [c for c in REQUIRED_COLUMNS if c not in cols]
            if missing:
                raise DataError(f"CSV is missing required column(s): {', '.join(missing)}")
            for n, raw in enumerate(reader, start=2):
                row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
                if not row.get("id") or not row.get("name"):
                    warnings.append(f"row {n}: skipped (no id/name)")
                    continue
                if row["id"] in seen:
                    warnings.append(f"row {n}: duplicate id {row['id']!r} skipped")
                    continue
                seen.add(row["id"])
                year = _num(row.get("year", ""), n, "year")
                svc = row.get("in_service", "").lower()
                t = Train(
                    id=row["id"],
                    name=row["name"],
                    country=row["country"],
                    engine_type=row.get("engine_type", "").lower(),
                    year=int(year) if year is not None else None,
                    in_service=True if svc in _TRUE else (False if svc in _FALSE else None),
                    card_set=row.get("card_set", ""),
                    fun_fact=row.get("fun_fact", ""),
                    country_code=row.get("country_code", "").upper(),
                )
                for fld in NUMERIC_FIELDS:
                    setattr(t, fld, _num(row.get(fld, ""), n, fld))
                for col in ("train_image", "card_image"):
                    rel = row.get(col, "")
                    if not rel:
                        warnings.append(f"{t.id}: no {col}")
                        continue
                    p = (base / rel).resolve()
                    if p.exists() or not check_files:
                        setattr(t, col, p)
                    else:
                        warnings.append(f"{t.id}: {col} file not found: {rel}")
                trains.append(t)
        if not trains:
            raise DataError("no trains loaded")
        return cls(trains, warnings)

    def select(
        self,
        country: Optional[str] = None,
        countries: Optional[Collection[str]] = None,
        engine_type: Optional[str] = None,
        in_service: Optional[bool] = None,
        era: Optional[Tuple[Optional[int], Optional[int]]] = None,
        has: Optional[str] = None,
    ) -> List[Train]:
        out = []
        for t in self.trains:
            if country and t.country != country:
                continue
            if countries is not None and t.country not in countries:
                continue
            if engine_type and t.engine_type != engine_type:
                continue
            if in_service is not None and t.in_service is not in_service:
                continue
            if era:
                lo, hi = era
                if t.year is None or (lo is not None and t.year < lo) or (hi is not None and t.year > hi):
                    continue
            if has and t.value(has) is None:
                continue
            out.append(t)
        return out
