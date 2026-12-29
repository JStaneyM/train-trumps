"""5. Poll - "Which would you rather ride?" from two random trains.

The Instagram API cannot create poll *stickers* (those are Stories-app only),
so the post asks people to vote A/B in the comments."""
from __future__ import annotations

from typing import Optional

from .. import captions
from ..draw import MARGIN, W, ellipsize, fit_font, font, new_slide, photo
from .base import Context, Post, choose

KIND = "poll"


def _stats(t) -> str:
    bits = []
    if t.speed_kmh:
        bits.append(f"{t.speed_kmh:,.0f} km/h")
    if t.power_kw:
        bits.append(f"{t.power_kw:,.0f} kW")
    if t.year:
        bits.append(str(t.year))
    return " • ".join(bits)


def build(ctx: Context) -> Optional[Post]:
    pool = [t for t in ctx.ds.trains if t.train_image]
    if len(pool) < 2:
        return None
    cands = {}
    for _ in range(60):
        a, b = ctx.rng.sample(pool, 2)
        cands["|".join(sorted((a.id, b.id)))] = (a, b)
    key, (a, b) = choose(ctx, KIND, cands)
    th = ctx.theme

    img, d = new_slide(th, "Which would you rather ride?")
    panels = [("A", a, (MARGIN, 160, W - MARGIN, 620)), ("B", b, (MARGIN, 690, W - MARGIN, 1150))]
    for letter, t, box in panels:
        photo(img, box, t.train_image, th, fade=240)
        x0, y0, x1, y1 = box
        d.ellipse((x0 + 24, y1 - 118, x0 + 96, y1 - 46), fill=th.accent)
        d.text((x0 + 60, y1 - 82), letter, font=font(46), fill=th.bg_bottom, anchor="mm")
        nw = x1 - x0 - 140
        nf = fit_font(d, t.name, nw, 44, 26)
        d.text((x0 + 116, y1 - 112), ellipsize(d, t.name, nf, nw), font=nf, fill=th.text)
        d.text((x0 + 116, y1 - 60), f"{t.country} • {_stats(t)}", font=font(26, False), fill=th.muted)
    d.ellipse((W // 2 - 48, 655 - 48, W // 2 + 48, 655 + 48), fill=th.accent, outline=th.bg_bottom, width=6)
    d.text((W // 2, 655), "VS", font=font(40), fill=th.bg_bottom, anchor="mm")
    d.text((W // 2, 1205), "Comment A or B", font=font(54), fill=th.accent, anchor="mm")

    body = (
        f"Which would you rather ride?\n\nA: {a.name} ({a.country}) - {_stats(a)}\n"
        f"B: {b.name} ({b.country}) - {_stats(b)}\n\nComment A or B - and tell us why!"
    )
    return Post(
        kind=KIND, key=key, title=f"Poll: {a.name} vs {b.name}", images=[img],
        caption=captions.finish(ctx.cfg, body, [a, b]),
        alt_texts=[f"Poll graphic comparing {a.name} (A) and {b.name} (B)."],
        trains=[a, b],
    )
