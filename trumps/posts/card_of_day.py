"""1. Card of the Day - the real card artwork, plus a fun fact."""
from __future__ import annotations

from typing import Optional

from PIL import Image, ImageOps

from .. import captions, facts
from ..draw import CONTENT_TOP, MARGIN, W, drop_shadow, new_slide, paragraph, font, rounded
from .base import Context, Post, choose

KIND = "card"


def build(ctx: Context) -> Optional[Post]:
    picked = choose(ctx, KIND, {t.id: t for t in ctx.ds.trains if t.card_image})
    if not picked:
        return None
    _, t = picked
    th = ctx.theme
    fact = facts.fun_fact(t, ctx.today, ctx.rng)

    img, d = new_slide(th, "Card of the day")
    bx0, by0, bx1, by1 = MARGIN, CONTENT_TOP, W - MARGIN, 1010
    card = Image.open(t.card_image).convert("RGBA")
    card = ImageOps.contain(card, (bx1 - bx0, by1 - by0), Image.LANCZOS)
    card = rounded(card, 24)
    x, y = bx0 + (bx1 - bx0 - card.width) // 2, by0 + (by1 - by0 - card.height) // 2
    drop_shadow(img, (x, y, x + card.width, y + card.height))
    img.paste(card, (x, y), card)

    px0, py0, px1, py1 = MARGIN, 1030, W - MARGIN, 1240
    d.rounded_rectangle((px0, py0, px1, py1), 24, fill=th.panel)
    d.text((px0 + 30, py0 + 18), "DID YOU KNOW?", font=font(26), fill=th.accent)
    paragraph(d, (px0 + 30, py0 + 62, px1 - 30, py1 - 16), fact, th.text, 36, 24)

    body = (
        f"Card of the day: {t.name} ({t.country}, {t.year or 'n/a'})\n"
        f"{captions.stat_line(t)}\n\n{fact}\n\n"
        "Which card do you want to see next? Tell us below."
    )
    return Post(
        kind=KIND, key=t.id, title=f"Card of the day: {t.name}", images=[img],
        caption=captions.finish(ctx.cfg, body, [t]),
        alt_texts=[f"Trump card for {t.name}, a {t.engine_type} train from {t.country}."],
        trains=[t],
    )
