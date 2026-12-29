from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional, Tuple, TypeVar

from PIL import Image

from ..data import Dataset, Train
from ..draw import Theme
from ..history import History

T = TypeVar("T")


@dataclass
class Context:
    ds: Dataset
    cfg: dict
    today: date
    rng: random.Random
    history: History
    theme: Theme


@dataclass
class Post:
    kind: str
    key: str                     # what the history remembers (card id, query key, pair...)
    title: str
    images: List[Image.Image]    # 1 = single image, 2+ = carousel
    caption: str
    alt_texts: List[str] = field(default_factory=list)
    trains: List[Train] = field(default_factory=list)


def choose(ctx: Context, kind: str, candidates: Dict[str, T]) -> Optional[Tuple[str, T]]:
    """Pick a candidate at random, preferring ones not used within the cooldown.
    Deterministic for a given date (the rng is seeded from it)."""
    if not candidates:
        return None
    recent = ctx.history.recent(kind, ctx.cfg["cooldown_days"].get(kind, 0), ctx.today)
    keys = sorted(candidates)
    fresh = [k for k in keys if k not in recent] or keys
    k = ctx.rng.choice(fresh)
    return k, candidates[k]
