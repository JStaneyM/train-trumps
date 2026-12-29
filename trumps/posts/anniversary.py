"""4. Anniversary - "this train turns N this year" (N a multiple of `step`)."""
from __future__ import annotations

from typing import Optional

from .. import captions, facts
from ..draw import CONTENT_TOP, MARGIN, W, fit_font, font, new_slide, paragraph, photo
from .base import Context, Post


def _priority(age: int, milestones) -> int:
    for rank, m in enumerate(milestones):
        if age % m == 0:
            return len(milestones) - rank
    return 0


def build(ctx: Context) -> Optional[Post]:
    a = ctx.cfg["anniversary"]
    year = ctx.today.year
    cands = {}
    for t in ctx.ds.trains:
        if not t.year or not (t.train_image or t.card_image):
            continue
        age = year - t.year
        if age >= a["min_age"] and age % a["step"] == 0:
            cands[f"{t.id}|{year}"] = (t, age)
    recent = ctx.history.recent("anniversary", ctx.cfg["cooldown_days"]["anniversary"], ctx.today)
    cands = {k: v for k, v in cands.items() if k not in recent}
    if not cands:
        return None
    best = max(_priority(age, a["milestones"]) for _, age in cands.values())
    pool = sorted(k for k, (_, age) in cands.items() if _priority(age, a["milestones"]) == best)
    key = ctx.rng.choice(pool)
    t, age = cands[key]
    th = ctx.theme
    fact = facts.fun_fact(t, ctx.today, ctx.rng)

    img, d = new_slide(th, "Anniversary")
    photo(img, (MARGIN, CONTENT_TOP, W - MARGIN, 830), t.train_image or t.card_image, th, fade=200)
    cx, cy, r = W - MARGIN - 140, 830, 130
    d.ellipse((cx - r - 8, cy - r - 8, cx + r + 8, cy + r + 8), fill=th.bg_bottom)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=th.accent)
    d.text((cx, cy - 20), str(age), font=font(120), fill=th.bg_bottom, anchor="mm")
    d.text((cx, cy + 68), "YEARS", font=font(34), fill=th.bg_bottom, anchor="mm")

    nf = fit_font(d, t.name, 640, 56, 30)
    d.text((MARGIN, 905), t.name, font=nf, fill=th.text)
    d.text((MARGIN, 975), f"Built {t.year}  •  {t.country}  •  {t.engine_type}".strip(" •"), font=font(30, False), fill=th.muted)
    d.rounded_rectangle((MARGIN, 1040, W - MARGIN, 1245), 22, fill=th.panel)
    d.text((MARGIN + 30, 1058), f"TURNS {age} IN {year}", font=font(28), fill=th.accent)
    paragraph(d, (MARGIN + 30, 1102, W - MARGIN - 30, 1235), fact, th.text, 32, 22)

    body = (
        f"Happy {age}th birthday, {t.name}! Built in {t.year}, it turns {age} this year.\n\n"
        f"{fact}\n\nWhat is your favourite train from the {t.year // 10 * 10}s?"
    )
    return Post(
        kind="anniversary", key=key, title=f"{t.name} turns {age}", images=[img],
        caption=captions.finish(ctx.cfg, body, [t]),
        alt_texts=[f"Anniversary graphic: the {t.name} turns {age} in {year}."],
        trains=[t],
    )
