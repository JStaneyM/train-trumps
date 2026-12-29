"""6. Higher or Lower - a 2-slide carousel: question, then the reveal."""
from __future__ import annotations

from typing import Optional

from .. import captions
from ..draw import MARGIN, W, fit_font, font, new_slide, paragraph, photo, pill
from ..metrics import METRICS
from .base import Context, Post, choose

KIND = "higher_lower"


def _panel(img, d, th, box, t, metric, value_text):
    photo(img, box, t.train_image, th, fade=230)
    x0, y0, x1, y1 = box
    nf = fit_font(d, t.name, x1 - x0 - 60, 44, 26)
    d.text((x0 + 30, y1 - 138), t.name, font=nf, fill=th.text)
    d.text((x0 + 30, y1 - 24), value_text, font=font(54), fill=th.accent, anchor="ls")
    d.text((x1 - 30, y1 - 24), metric.label, font=font(26, False), fill=th.muted, anchor="rs")


def _slide(ctx, a, b, metric, reveal: bool):
    th = ctx.theme
    img, d = new_slide(th, "Higher or lower?")
    va, vb = a.value(metric.field), b.value(metric.field)
    _panel(img, d, th, (MARGIN, 160, W - MARGIN, 560), a, metric, metric.fmt_unit(va))
    paragraph(
        d, (MARGIN, 580, W - MARGIN, 690),
        f"Is the {metric.label} of the {b.name} higher or lower than the {a.name}?",
        th.text, 38, 26, bold=True, align="center", line_gap=1.15,
    )
    _panel(img, d, th, (MARGIN, 705, W - MARGIN, 1105), b, metric, metric.fmt_unit(vb) if reveal else "? ? ?")

    higher = vb > va
    left, right = (MARGIN, 1130, W // 2 - 15, 1235), (W // 2 + 15, 1130, W - MARGIN, 1235)
    if not reveal:
        pill(d, left, "HIGHER", th.panel, th.text, outline=th.accent)
        pill(d, right, "LOWER", th.panel, th.text, outline=th.accent)
    else:
        pill(d, left, "HIGHER", th.good if higher else th.panel, th.bg_bottom if higher else th.muted)
        pill(d, right, "LOWER", th.good if not higher else th.panel, th.bg_bottom if not higher else th.muted)
    return img


def build(ctx: Context) -> Optional[Post]:
    hl = ctx.cfg["higher_lower"]
    pool = [t for t in ctx.ds.trains if t.train_image]
    cands = {}
    for _ in range(120):
        field = ctx.rng.choice(hl["metrics"])
        have = [t for t in pool if t.value(field) is not None]
        if len(have) < 2:
            continue
        a, b = ctx.rng.sample(have, 2)
        va, vb = a.value(field), b.value(field)
        if abs(va - vb) / max(abs(va), abs(vb)) * 100 < hl["min_gap_pct"]:
            continue
        cands[f"{field}|{a.id}|{b.id}"] = (field, a, b)
    picked = choose(ctx, KIND, cands)
    if not picked:
        return None
    key, (field, a, b) = picked
    metric = METRICS[field]
    answer = "HIGHER" if b.value(field) > a.value(field) else "LOWER"

    images = [_slide(ctx, a, b, metric, False), _slide(ctx, a, b, metric, True)]
    body = (
        f"HIGHER OR LOWER?\n\nThe {a.name} has a {metric.label} of {metric.fmt_unit(a.value(field))}.\n"
        f"Is the {b.name} higher or lower?\n\nComment your guess, then swipe for the answer!"
    )
    return Post(
        kind=KIND, key=key, title=f"Higher or lower: {a.name} vs {b.name} ({metric.label})", images=images,
        caption=captions.finish(ctx.cfg, body, [a, b]),
        alt_texts=[
            f"Question: is the {metric.label} of the {b.name} higher or lower than the {a.name}?",
            f"Answer: {answer}. {b.name}: {metric.fmt_unit(b.value(field))}.",
        ],
        trains=[a, b],
    )
