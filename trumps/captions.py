"""Caption assembly: body + call-to-action + hashtags (<= Instagram's limits)."""
from __future__ import annotations

from typing import Iterable, List

from .data import Train

MAX_CAPTION = 2200


def stat_line(t: Train) -> str:
    bits = []
    if t.speed_kmh:
        bits.append(f"{t.speed_kmh:,.0f} km/h")
    if t.power_kw:
        bits.append(f"{t.power_kw:,.0f} kW")
    if t.tractive_effort_kn:
        bits.append(f"{t.tractive_effort_kn:,.0f} kN")
    if t.year:
        bits.append(str(t.year))
    return " | ".join(bits)


def hashtags(cfg: dict, trains: Iterable[Train]) -> str:
    h = cfg["hashtags"]
    tags: List[str] = []
    for t in trains:
        tags += h["countries"].get(t.country, [])
    tags += h["base"]
    seen, out = set(), []
    for tag in tags:
        if tag.lower() not in seen:
            seen.add(tag.lower())
            out.append(tag)
    return " ".join(out[: min(h.get("max_tags", 20), 30)])


def finish(cfg: dict, body: str, trains: Iterable[Train]) -> str:
    tags = hashtags(cfg, trains)
    tail = f"\n\n{cfg['brand']['cta']}\n\n{tags}"
    body = body.strip()
    if len(body) + len(tail) > MAX_CAPTION:
        body = body[: MAX_CAPTION - len(tail) - 1].rstrip() + "…"
    return body + tail
