"""Turns the catalogue into ranked lists: every (ranking x filter) combination
with enough trains becomes a candidate for a Top-N or Record-breaker post."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from .data import Dataset, Train
from .metrics import RANKINGS, Ranking


@dataclass(frozen=True)
class Scope:
    country: Optional[str] = None
    region: Optional[str] = None  # a region from config `regions` (e.g. "Europe"); unused when country is set
    engine_type: Optional[str] = None
    in_service: bool = False
    era: Optional[str] = None  # era label from config

    def n_filters(self) -> int:
        return sum(bool(x) for x in (self.country, self.engine_type, self.in_service, self.era))

    @property
    def key(self) -> str:
        return "|".join(
            [self.country or self.region or "*", self.engine_type or "*", "running" if self.in_service else "*", self.era or "*"]
        )


@dataclass(frozen=True)
class Query:
    ranking: Ranking
    scope: Scope

    @property
    def key(self) -> str:
        return f"{self.ranking.id}|{self.scope.key}"


def _era_bounds(cfg: dict, label: str) -> Tuple[Optional[int], Optional[int]]:
    for e in cfg["eras"]:
        if e["label"] == label:
            return e.get("min"), e.get("max")
    raise KeyError(label)


def display_country(cfg: dict, country: str) -> str:
    return cfg.get("country_display", {}).get(country, country)


def run(ds: Dataset, cfg: dict, q: Query) -> List[Train]:
    s = q.scope
    rows = ds.select(
        country=s.country,
        countries=cfg["regions"][s.region] if s.region and not s.country else None,
        engine_type=s.engine_type,
        in_service=True if s.in_service else None,
        era=_era_bounds(cfg, s.era) if s.era else None,
        has=q.ranking.field,
    )
    sign = -1 if q.ranking.descending else 1
    return sorted(rows, key=lambda t: (sign * t.value(q.ranking.field), t.name))


def title(cfg: dict, q: Query, singular: bool = False) -> str:
    s = q.scope
    noun = "train" if singular else "trains"
    t = f"{q.ranking.adjective} {s.engine_type + ' ' if s.engine_type else ''}{noun}"
    if s.era:
        t += f" built {s.era}"
    if s.in_service:
        t += " still in service"
    if s.country:
        t += f" in {display_country(cfg, s.country)}"
    elif s.region:
        t += f" in {s.region}"
    return t


def all_queries(
    ds: Dataset, cfg: dict, min_entries: int, max_filters: Optional[int] = None, records_only: bool = False
) -> Dict[str, Tuple[Query, List[Train]]]:
    countries = sorted({t.country for t in ds.trains})
    engines = sorted({t.engine_type for t in ds.trains if t.engine_type})
    eras = [e["label"] for e in cfg["eras"]]

    # Every list is about a region (config `regions`) or one country - the catalogue does not cover the whole
    # world, so there are deliberately no unscoped "in the world" / "ever" lists.
    regions = list(cfg.get("regions", {}))
    scopes = [Scope(region=r) for r in regions]
    scopes += [Scope(country=c) for c in countries]
    scopes += [Scope(region=r, engine_type=e) for r in regions for e in engines]
    scopes += [Scope(country=c, engine_type=e) for c in countries for e in engines]
    scopes += [Scope(region=r, in_service=True) for r in regions] + [Scope(country=c, in_service=True) for c in countries]
    scopes += [Scope(region=r, era=e) for r in regions for e in eras] + [Scope(country=c, era=e) for c in countries for e in eras]
    scopes.sort(key=lambda s: s.n_filters())  # stable: simplest scopes first

    out: Dict[str, Tuple[Query, List[Train]]] = {}
    seen = set()
    for r in RANKINGS:
        if records_only and not r.record:
            continue
        for s in scopes:
            if max_filters is not None and s.n_filters() > max_filters:
                continue
            if r.field == "year" and s.era:
                continue  # "oldest trains built after 1990" is just silly
            q = Query(r, s)
            rows = run(ds, cfg, q)
            if len(rows) < min_entries:
                continue
            sig = (r.id, tuple(t.id for t in rows[:min_entries]))
            if sig in seen:  # a narrower scope that yields the identical list
                continue
            seen.add(sig)
            out[q.key] = (q, rows)
    return out
