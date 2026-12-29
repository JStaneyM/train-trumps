"""Plan -> generate -> save -> (optionally) publish."""
from __future__ import annotations

import json
import random
from datetime import date
from pathlib import Path
from typing import List, Optional

from PIL import Image

from .data import Dataset
from .draw import Theme
from .history import History
from .posts import BUILDERS
from .posts.base import Context, Post

def planned_kind(cfg: dict, day: date) -> str:
    """Round-robin: `rotation.start` gets the first entry of `rotation.order`, each following day the next one,
    wrapping round. Depends only on the date, so re-running a day always plans the same type."""
    rot = cfg["rotation"]
    start = rot["start"]
    if not isinstance(start, date):
        start = date.fromisoformat(str(start))
    return rot["order"][(day - start).days % len(rot["order"])]


def make_context(cfg: dict, ds: Dataset, day: date, history: History) -> Context:
    # Seeded by date => re-running the same day gives the same post.
    return Context(ds, cfg, day, random.Random(day.isoformat()), history, Theme(cfg))


def generate(ctx: Context, kind: Optional[str] = None) -> Optional[Post]:
    """Build the post for the day. A forced `kind` never falls back."""
    if kind:
        return BUILDERS[kind](ctx)
    first = planned_kind(ctx.cfg, ctx.today)
    order = [first] + [k for k in ctx.cfg["fallback"] if k != first]
    for k in order:
        post = BUILDERS[k](ctx)
        if post:
            return post
    return None


# Instagram feed limits (Graph API): JPEG, <= 8 MB, width 320-1440 px, aspect ratio 4:5 (0.8) to 1.91:1,
# carousels of 2-10 images that all share the first image's aspect ratio.
IG_MAX_BYTES = 8 * 1024 * 1024


def check_instagram(sizes, file_sizes) -> None:
    if not 1 <= len(sizes) <= 10:
        raise ValueError(f"Instagram posts need 1-10 images, got {len(sizes)}")
    for i, ((w, h), nbytes) in enumerate(zip(sizes, file_sizes), start=1):
        if not 320 <= w <= 1440:
            raise ValueError(f"slide {i}: width {w}px is outside Instagram's 320-1440px range")
        if not 0.8 <= w / h <= 1.91:
            raise ValueError(f"slide {i}: {w}x{h} is outside Instagram's 4:5 to 1.91:1 aspect ratios")
        if nbytes > IG_MAX_BYTES:
            raise ValueError(f"slide {i}: {nbytes / 1e6:.1f} MB is over Instagram's 8 MB limit")
    if len(set(sizes)) > 1:
        raise ValueError(f"carousel slides must share one size, got {sorted(set(sizes))}")


# Pillow's bundled libjpeg sometimes corrupts the last partial block of a 1080x1350 image (a grey patch in the
# bottom-right corner), depending on the picture and the encoder settings. Try settings in order and keep the
# first file whose corner survived; progressive is last because it is the least widely supported.
_JPEG_ATTEMPTS = (
    dict(quality=92), dict(quality=95), dict(quality=92, subsampling=0), dict(quality=95, subsampling=0),
    dict(quality=90), dict(quality=93), dict(quality=94), dict(quality=96), dict(quality=91, subsampling=0),
    dict(quality=93, subsampling=0), dict(quality=88), dict(quality=92, progressive=True),
)


def _corner_diff(a: Image.Image, b: Image.Image) -> int:
    w, h = a.size
    box = (w - 16, h - 16, w, h)
    return max(max(abs(p - q) for p, q in zip(x, y)) for x, y in zip(a.crop(box).getdata(), b.crop(box).getdata()))


def _write_jpeg(im: Image.Image, path: Path) -> None:
    rgb = im.convert("RGB")
    for kw in _JPEG_ATTEMPTS:
        rgb.save(path, "JPEG", **kw)
        with Image.open(path) as saved:
            if _corner_diff(rgb, saved.convert("RGB")) <= 12:
                return
    raise RuntimeError(f"{path.name}: the JPEG encoder corrupted the image corner with every setting tried")


def save(post: Post, out_dir: Path) -> List[Path]:
    """Writes JPEGs (the Instagram Graph API only accepts JPEG), caption and metadata."""
    out_dir.mkdir(parents=True, exist_ok=True)
    files = []
    for i, im in enumerate(post.images, start=1):
        p = out_dir / f"slide_{i}.jpg"
        _write_jpeg(im, p)
        files.append(p)
    check_instagram([im.size for im in post.images], [f.stat().st_size for f in files])
    (out_dir / "caption.txt").write_text(post.caption, encoding="utf-8")
    meta = {
        "kind": post.kind,
        "key": post.key,
        "title": post.title,
        "trains": [t.id for t in post.trains],
        "alt_texts": post.alt_texts,
        "files": [p.name for p in files],
        "instagram_media_id": None,
    }
    (out_dir / "post.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    return files


def load_meta(out_dir: Path) -> Optional[dict]:
    p = out_dir / "post.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def write_meta(out_dir: Path, meta: dict) -> None:
    (out_dir / "post.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
