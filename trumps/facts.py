"""Fun facts. A hand-written `fun_fact` in the CSV always wins; otherwise a fact
is derived from the numbers. The derived ones use rough everyday comparisons."""
from __future__ import annotations

import random
from datetime import date

from .data import Train

PITCH_M = 105.0     # football pitch length
CAR_KW = 100.0      # a family car
CAR_T = 1.2         # tonnes
BUS_M = 12.0        # double-decker bus
ELEPHANT_T = 6.0
G = 9.81


def fun_fact(t: Train, today: date, rng: random.Random) -> str:
    if t.fun_fact:
        return t.fun_fact
    options = []
    if t.speed_kmh:
        secs = PITCH_M / (t.speed_kmh / 3.6)
        options.append(f"At {t.speed_kmh:,.0f} km/h it covers the length of a football pitch in just {secs:.1f} seconds.")
    if t.power_kw and t.power_kw >= 500:
        options.append(f"Its {t.power_kw:,.0f} kW is about the output of {t.power_kw / CAR_KW:,.0f} family cars combined.")
    if t.tractive_effort_kn:
        tonnes = t.tractive_effort_kn * 1000 / G / 1000
        options.append(
            f"Its tractive effort of {t.tractive_effort_kn:,.0f} kN is the same force as hanging "
            f"{tonnes:,.0f} tonnes from a rope - roughly {tonnes / CAR_T:,.0f} family cars."
        )
    if t.length_m and t.length_m >= 15:
        options.append(f"At {t.length_m:,.1f} m it is as long as {t.length_m / BUS_M:.1f} double-decker buses.")
    if t.weight_t and t.weight_t >= 50:
        options.append(f"It weighs {t.weight_t:,.0f} tonnes - about {t.weight_t / ELEPHANT_T:,.0f} adult elephants.")
    if t.year and t.year < today.year:
        age = today.year - t.year
        tail = " and it is still in service." if t.in_service else "."
        kind = f"{t.engine_type} train" if t.engine_type else "train"
        options.append(f"Built in {t.year}, this {kind} is {age} years old{tail}")
    if not options:
        options.append(f"The {t.name} is one of the {t.country} trains in our collection.")
    return rng.choice(options)
