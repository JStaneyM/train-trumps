"""What can be ranked / compared, and how to print it."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict


@dataclass(frozen=True)
class Metric:
    field: str
    label: str   # "top speed"
    unit: str    # "km/h"

    def fmt(self, v: float) -> str:
        if self.field == "year":
            return f"{v:.0f}"
        return f"{v:,.0f}" if float(v).is_integer() else f"{v:,.1f}"

    def fmt_unit(self, v: float) -> str:
        return f"{self.fmt(v)} {self.unit}".strip()


METRICS: Dict[str, Metric] = {
    m.field: m
    for m in [
        Metric("speed_kmh", "top speed", "km/h"),
        Metric("power_kw", "power output", "kW"),
        Metric("tractive_effort_kn", "tractive effort", "kN"),
        Metric("weight_t", "weight", "t"),
        Metric("length_m", "length", "m"),
        Metric("year", "year built", ""),
    ]
}


@dataclass(frozen=True)
class Ranking:
    id: str
    adjective: str
    field: str
    descending: bool
    record: bool = True   # eligible for "Record breaker" posts

    @property
    def metric(self) -> Metric:
        return METRICS[self.field]


RANKINGS = (
    Ranking("fastest", "Fastest", "speed_kmh", True),
    Ranking("most_powerful", "Most powerful", "power_kw", True),
    Ranking("strongest", "Highest tractive effort", "tractive_effort_kn", True),
    Ranking("heaviest", "Heaviest", "weight_t", True),
    Ranking("longest", "Longest", "length_m", True),
    Ranking("oldest", "Oldest", "year", False),
    Ranking("newest", "Newest", "year", True, record=False),
)
