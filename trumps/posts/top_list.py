"""2. Top-N lists - every (ranking x filter) with enough trains is a candidate.

Posted as a carousel: slide 1 is the cover ("TOP 5 / Fastest trains in Europe"),
then one slide per train (photo, name, flag + country, ranked stat and top speed).
"""
from __future__ import annotations

from typing import List, Optional

from PIL import Image, ImageDraw, ImageOps

from .. import captions, queries
from ..data import Train
from ..draw import (MARGIN, W, drop_shadow, fit_font, font, new_slide, paragraph, paste_flag, placeholder,
                    rounded)
from ..flags import flag_path
from ..metrics import METRICS, Metric
from .base import Context, Post, choose

KIND = "top_list"
INNER = W - 2 * MARGIN  # 960


def _tile(img, box, label: str, value: str, unit: str, th, highlight: bool) -> None:
    x0, y0, x1, y1 = box
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(box, 26, fill=th.panel, outline=th.accent if highlight else None, width=4)
    d.text((x0 + 34, y0 + 30), label.upper(), font=font(28), fill=th.muted)
    vf = fit_font(d, value, x1 - x0 - 68 - (170 if unit else 0), 104, 48)
    d.text((x0 + 34, y0 + 78), value, font=vf, fill=th.accent if highlight else th.text)
    if unit:
        d.text((x0 + 34 + d.textlength(value, font=vf) + 16, y0 + 78 + vf.size * 0.62), unit,
               font=font(40, False), fill=th.muted)


def _photo_tile(path, size, th) -> Image.Image:
    if path:
        return ImageOps.fit(Image.open(path).convert("RGBA"), size, Image.LANCZOS)
    return placeholder(size, th, "")


def _cover(th, heading: str, rows: List[Train], n: int) -> Image.Image:
    img, d = new_slide(th, "Ranked")
    d.text((MARGIN, 150), f"TOP {n}", font=font(210), fill=th.accent)
    paragraph(d, (MARGIN, 395, W - MARGIN, 640), heading, th.text, 84, 48, bold=True, line_gap=1.12)
    d.text((W - MARGIN, 640), "Swipe  →", font=font(32), fill=th.muted, anchor="ra")

    gap, row_h, top = 24, 296, 682
    layout = [(top, 2), (top + row_h + gap, 3)][: 2 if n >= 5 else 1]
    idx = 0
    for y, cols in layout:
        tw = (INNER - gap * (cols - 1)) // cols
        for c in range(cols):
            if idx >= len(rows):
                break
            x = MARGIN + c * (tw + gap)
            tile = rounded(_photo_tile(rows[idx].train_image, (tw, row_h), th), 22)
            img.paste(tile, (x, y), tile)
            d.ellipse((x + 14, y + row_h - 74, x + 74, y + row_h - 14), fill=th.accent)
            d.text((x + 44, y + row_h - 44), str(idx + 1), font=font(36), fill=th.bg_bottom, anchor="mm")
            idx += 1
    return img


def _train_slide(th, t: Train, rank: int, n: int, metric: Metric) -> Image.Image:
    img, d = new_slide(th, f"Top {n}")
    # photo
    box = (MARGIN, 160, W - MARGIN, 870)
    drop_shadow(img, box)
    tile = rounded(_photo_tile(t.train_image, (INNER, box[3] - box[1]), th), 28)
    img.paste(tile, box[:2], tile)

    # rank badge + name
    cx, cy = MARGIN + 48, 963
    d.ellipse((cx - 48, cy - 48, cx + 48, cy + 48), fill=th.accent)
    d.text((cx, cy), str(rank), font=font(60), fill=th.bg_bottom, anchor="mm")
    nx = MARGIN + 124
    nf = fit_font(d, t.name, W - MARGIN - nx, 64, 34)
    d.text((nx, 905), t.name, font=nf, fill=th.text)

    # flag + country
    fh = paste_flag(img, flag_path(t), (nx, 990), 92)
    tx = nx + (92 + 22 if fh else 0)
    d.text((tx, 990 + (fh or 56) // 2), t.country, font=font(42), fill=th.text, anchor="lm")
    extra = " • ".join(p for p in (t.engine_type.title() if t.engine_type else "",) if p)
    if extra:
        d.text((W - MARGIN, 990 + (fh or 56) // 2), extra, font=font(34, False), fill=th.muted, anchor="rm")

    # stats: the ranked metric, plus top speed when the ranking is something else
    top, bottom = 1085, 1290
    speed = METRICS["speed_kmh"]
    def parts(m: Metric):
        v = t.value(m.field)
        return (m.label if m.field != "year" else "built"), (m.fmt(v) if v is not None else "–"), (m.unit if v is not None else "")
    if metric.field == "speed_kmh":
        _tile(img, (MARGIN, top, W - MARGIN, bottom), *parts(metric), th, True)
    else:
        w = (INNER - 24) // 2
        _tile(img, (MARGIN, top, MARGIN + w, bottom), *parts(metric), th, True)
        _tile(img, (MARGIN + w + 24, top, W - MARGIN, bottom), *parts(speed), th, False)
    return img


def build(ctx: Context) -> Optional[Post]:
    cfg = ctx.cfg
    n = cfg["top_list"]["size"]
    cands = queries.all_queries(ctx.ds, cfg, cfg["top_list"]["min_entries"])
    picked = choose(ctx, KIND, cands)
    if not picked:
        return None
    key, (q, rows) = picked
    rows = rows[:n]
    metric = q.ranking.metric
    th = ctx.theme
    heading = queries.title(cfg, q)
    title = f"Top {len(rows)} {heading[0].lower()}{heading[1:]}"

    images = [_cover(th, heading, rows, len(rows))]
    images += [_train_slide(th, t, i + 1, len(rows), metric) for i, t in enumerate(rows)]

    shown = (lambda v: f"built {metric.fmt(v)}") if metric.field == "year" else metric.fmt_unit
    lines = [f"{i + 1}. {t.name} ({t.country}) - {shown(t.value(metric.field))}" for i, t in enumerate(rows)]
    body = f"{title.upper()}\n\n" + "\n".join(lines) + "\n\nAgree with the order? Tell us which one is missing from your collection."
    return Post(
        kind=KIND, key=key, title=title, images=images,
        caption=captions.finish(cfg, body, rows),
        alt_texts=[f"{title}: " + "; ".join(t.name for t in rows)]
        + [f"Number {i + 1}: {t.name}, {t.country}, {shown(t.value(metric.field))}" for i, t in enumerate(rows)],
        trains=rows,
    )
