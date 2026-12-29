"""Pillow drawing primitives shared by all post types (1080x1350, Instagram 4:5)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List, Optional, Tuple

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

from .config import ROOT

W, H = 1080, 1350
MARGIN = 60
CONTENT_TOP = 170
CONTENT_BOTTOM = H - 110

Box = Tuple[int, int, int, int]


def rgb(h: str) -> Tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


class Theme:
    def __init__(self, cfg: dict):
        b = cfg["brand"]
        self.name = b["name"]
        for k, v in b["colors"].items():
            setattr(self, k, rgb(v))


# --- fonts -----------------------------------------------------------------
_BOLD = [
    str(ROOT / "assets/fonts/Bold.ttf"),
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",  # same widths as Arial, so Linux looks like the Mac
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "DejaVuSans-Bold.ttf",
    "arialbd.ttf",
]
_REG = [
    str(ROOT / "assets/fonts/Regular.ttf"),
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/Library/Fonts/Arial.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "DejaVuSans.ttf",
    "arial.ttf",
]


@lru_cache(maxsize=None)
def font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    for p in _BOLD if bold else _REG:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


# --- text ------------------------------------------------------------------
def text_w(d: ImageDraw.ImageDraw, text: str, f) -> float:
    return d.textlength(text, font=f)


def fit_font(d, text: str, max_w: int, size: int, min_size: int = 20, bold: bool = True):
    while size > min_size and text_w(d, text, font(size, bold)) > max_w:
        size -= 2
    return font(size, bold)


def ellipsize(d, text: str, f, max_w: int) -> str:
    if text_w(d, text, f) <= max_w:
        return text
    while text and text_w(d, text + "…", f) > max_w:
        text = text[:-1]
    return text.rstrip() + "…"


def wrap(d, text: str, f, max_w: int) -> List[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if text_w(d, trial, f) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def paragraph(d, box: Box, text: str, fill, max_size: int, min_size: int = 24,
              bold: bool = False, align: str = "left", line_gap: float = 1.25) -> int:
    """Wrap `text` into `box`, shrinking the font until it fits. Returns bottom y."""
    x0, y0, x1, y1 = box
    size = max_size
    while True:
        f = font(size, bold)
        lines = wrap(d, text, f, x1 - x0)
        lh = int(size * line_gap)
        if len(lines) * lh <= (y1 - y0) or size <= min_size:
            break
        size -= 2
    for i, line in enumerate(lines):
        x = x0 if align == "left" else x0 + (x1 - x0 - text_w(d, line, f)) / 2
        d.text((x, y0 + i * lh), line, font=f, fill=fill)
    return y0 + len(lines) * lh


# --- slide scaffolding -------------------------------------------------------
def new_slide(theme: Theme, kicker: str):
    top = Image.new("RGB", (W, H), theme.bg_top)
    bot = Image.new("RGB", (W, H), theme.bg_bottom)
    img = Image.composite(bot, top, Image.linear_gradient("L").resize((W, H)))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 10), fill=theme.accent)
    kf = fit_font(d, kicker.upper(), W - 2 * MARGIN - 260, 46, 28)
    d.text((MARGIN, 60), kicker.upper(), font=kf, fill=theme.accent)
    d.text((W - MARGIN, 76), theme.name, font=font(26), fill=theme.muted, anchor="ra")
    d.line((MARGIN, 128, W - MARGIN, 128), fill=theme.accent, width=3)
    return img, d


# --- images ------------------------------------------------------------------
def placeholder(size: Tuple[int, int], theme: Theme, label: str = "no image") -> Image.Image:
    im = Image.new("RGBA", size, theme.panel + (255,))
    d = ImageDraw.Draw(im)
    d.text((size[0] / 2, size[1] / 2), label, font=font(32), fill=theme.muted, anchor="mm")
    return im


def rounded(im: Image.Image, radius: int) -> Image.Image:
    im = im.convert("RGBA")
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, im.size[0] - 1, im.size[1] - 1), radius, fill=255)
    im.putalpha(ImageChops.multiply(im.getchannel("A"), mask))
    return im


def fade_bottom(tile: Image.Image, height: int, color=(5, 11, 24), strength: float = 0.92) -> None:
    w, h = tile.size
    mask = Image.linear_gradient("L").resize((w, height)).point(lambda v: int(v * strength))
    tile.paste(color, (0, h - height, w, h), mask)


def photo(img: Image.Image, box: Box, path: Optional[Path], theme: Theme, radius: int = 28,
          fade: int = 0, label: str = "no image") -> None:
    """Paste `path` cover-cropped into `box` with rounded corners (optional bottom fade)."""
    x0, y0, x1, y1 = box
    size = (x1 - x0, y1 - y0)
    tile = ImageOps.fit(Image.open(path).convert("RGBA"), size, Image.LANCZOS) if path else placeholder(size, theme, label)
    if fade:
        fade_bottom(tile, fade)
    tile = rounded(tile, radius)
    img.paste(tile, (x0, y0), tile)


def paste_flag(img: Image.Image, path: Optional[Path], xy: Tuple[int, int], width: int, radius: int = 6) -> int:
    """Paste a flag with its top-left at `xy`, `width` px wide. Returns its height (0 if there is no flag)."""
    if not path:
        return 0
    fl = Image.open(path).convert("RGBA")
    fl = fl.resize((width, round(fl.height * width / fl.width)), Image.LANCZOS)
    fl = rounded(fl, radius)
    img.paste(fl, xy, fl)
    return fl.height


def drop_shadow(img: Image.Image, box: Box, radius: int = 24, blur: int = 22,
                offset: Tuple[int, int] = (0, 16), alpha: int = 150) -> None:
    x0, y0, x1, y1 = box
    pad = blur * 3
    layer = Image.new("RGBA", (x1 - x0 + 2 * pad, y1 - y0 + 2 * pad), (0, 0, 0, 0))
    ImageDraw.Draw(layer).rounded_rectangle((pad, pad, pad + x1 - x0, pad + y1 - y0), radius, fill=(0, 0, 0, alpha))
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    img.paste(layer, (x0 - pad + offset[0], y0 - pad + offset[1]), layer)


def pill(d, box: Box, text: str, fill, fg, outline=None, size: int = 40) -> None:
    x0, y0, x1, y1 = box
    d.rounded_rectangle(box, (y1 - y0) // 2, fill=fill, outline=outline, width=3 if outline else 0)
    d.text(((x0 + x1) / 2, (y0 + y1) / 2), text, font=font(size), fill=fg, anchor="mm")
