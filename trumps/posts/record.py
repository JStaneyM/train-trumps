"""3. Record breakers - the #1 of a ranking, with the margin over the runner-up."""
from __future__ import annotations

from typing import Optional

from .. import captions, queries
from ..draw import CONTENT_TOP, MARGIN, W, ellipsize, fit_font, font, new_slide, paragraph, photo
from .base import Context, Post, choose

KIND = "record"


def build(ctx: Context) -> Optional[Post]:
    cfg = ctx.cfg
    cands = queries.all_queries(ctx.ds, cfg, cfg["record"]["min_entries"], max_filters=1, records_only=True)
    picked = choose(ctx, KIND, cands)
    if not picked:
        return None
    key, (q, rows) = picked
    first, second = rows[0], rows[1]
    m = q.ranking.metric
    th = ctx.theme
    heading = queries.title(cfg, q, singular=True)
    v1, v2 = first.value(m.field), second.value(m.field)

    if m.field == "year":
        gap = f"{abs(v1 - v2):.0f} years {'older' if v1 < v2 else 'newer'} than the runner-up"
    else:
        gap = f"{abs(v1 - v2) / v2 * 100:.0f}% ahead of the runner-up"

    img, d = new_slide(th, "Record breaker")
    photo(img, (MARGIN, CONTENT_TOP, W - MARGIN, 770), first.train_image, th, fade=170)
    nf = fit_font(d, first.name, W - 2 * MARGIN - 60, 54, 30)
    d.text((MARGIN + 30, 770 - 40), first.name, font=nf, fill=th.text, anchor="ls")

    d.text((W // 2, 880), m.fmt(v1) if m.field == "year" else m.fmt_unit(v1), font=fit_font(d, m.fmt_unit(v1), W - 2 * MARGIN, 140, 70),
           fill=th.accent, anchor="mm")
    paragraph(d, (MARGIN, 960, W - MARGIN, 1100), heading, th.text, 50, 30, bold=True, align="center", line_gap=1.15)

    d.rounded_rectangle((MARGIN, 1120, W - MARGIN, 1245), 22, fill=th.panel)
    d.text((MARGIN + 30, 1140), gap.upper(), font=font(28), fill=th.accent)
    rf = font(28, False)
    run = f"Runner-up: {second.name} ({m.fmt_unit(v2) if m.field != 'year' else m.fmt(v2)})"
    d.text((MARGIN + 30, 1188), ellipsize(d, run, rf, W - 2 * MARGIN - 60), font=rf, fill=th.muted)

    val_txt = m.fmt(v1) if m.field == "year" else m.fmt_unit(v1)
    body = (
        f"RECORD BREAKER: {heading}\n\n{first.name} ({first.country}) - {val_txt}\n"
        f"That is {gap} ({second.name}, {m.fmt(v2) if m.field == 'year' else m.fmt_unit(v2)}).\n\n"
        "Can you name a train that beats it? Comment below."
    )
    return Post(
        kind=KIND, key=key, title=f"Record: {heading}", images=[img],
        caption=captions.finish(cfg, body, [first, second]),
        alt_texts=[f"Record breaker: {heading} is the {first.name} with {val_txt}."],
        trains=[first, second],
    )
