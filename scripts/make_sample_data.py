"""Creates SAMPLE data so the pipeline can be tried before you plug in your own.

Writes data/trains.csv plus drawn placeholder train photos and trump cards.
The numbers are rough illustrations, NOT verified facts - replace with your data.

    python scripts/make_sample_data.py
"""
import csv
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

DATA = Path(__file__).resolve().parent.parent / "data"

# id, name, country, engine, year, km/h, kW, kN, t, m, in_service, fun_fact
ROWS = [
    ("de-ice3", "ICE 3 (BR 403)", "Germany", "electric", 2000, 330, 8000, 240, 435, 200, "yes", ""),
    ("de-103", "DB Class 103", "Germany", "electric", 1970, 200, 7440, 312, 114, 19.5, "no", "Built for 200 km/h Intercity services long before high-speed lines existed."),
    ("de-01", "DB Class 01", "Germany", "steam", 1925, 120, 1500, 160, 108, 23.9, "no", ""),
    ("de-05", "DB Class 05", "Germany", "steam", 1935, 200, 1900, 150, 130, 26.5, "no", "Set a steam speed record of over 200 km/h in 1936."),
    ("de-218", "DB Class 218", "Germany", "diesel", 1971, 160, 2060, 190, 80, 16.4, "yes", ""),
    ("de-232", "DB Class 232 Ludmilla", "Germany", "diesel", 1973, 120, 2200, 300, 123, 20.8, "yes", ""),
    ("de-vectron", "Siemens Vectron", "Germany", "electric", 2010, 200, 6400, 300, 90, 18.9, "yes", ""),
    ("de-v200", "DB V 200", "Germany", "diesel", 1953, 140, 1100, 150, 80, 18.5, "no", ""),
    ("us-sd40", "EMD SD40-2", "USA", "diesel", 1972, 113, 2240, 667, 184, 21.3, "yes", ""),
    ("us-es44", "GE ES44AC", "USA", "diesel", 2002, 120, 3280, 800, 195, 22.6, "yes", ""),
    ("us-bigboy", "Union Pacific Big Boy", "USA", "steam", 1941, 130, 4700, 602, 548, 40.5, "yes", "One of the largest steam locomotives ever built."),
    ("us-gg1", "PRR GG1", "USA", "electric", 1934, 160, 3400, 258, 215, 24.0, "no", ""),
    ("us-dda40x", "Union Pacific Centennial", "USA", "diesel", 1969, 121, 4100, 830, 249, 29.9, "no", "Often called the most powerful diesel locomotive ever built."),
    ("us-acs64", "Siemens ACS-64", "USA", "electric", 2013, 201, 6400, 275, 100, 19.9, "yes", ""),
    ("us-f7", "EMD F7", "USA", "diesel", 1949, 110, 1120, 250, 105, 15.9, "no", ""),
    ("us-challenger", "Union Pacific Challenger", "USA", "steam", 1943, 128, 3900, 590, 506, 37.6, "no", ""),
    ("nl-1700", "NS 1700", "Netherlands", "electric", 1990, 160, 4000, 240, 82, 18.4, "yes", ""),
    ("nl-1600", "NS 1600", "Netherlands", "electric", 1981, 160, 3300, 250, 84, 17.5, "yes", ""),
    ("nl-1100", "NS 1100", "Netherlands", "electric", 1950, 135, 1900, 190, 80, 15.0, "no", ""),
    ("nl-2200", "NS 2200", "Netherlands", "diesel", 1955, 125, 1000, 170, 80, 15.0, "no", ""),
    ("nl-6400", "NS 6400", "Netherlands", "diesel", 1988, 120, 1500, 250, 80, 15.2, "yes", ""),
    ("nl-3700", "NS 3700", "Netherlands", "steam", 1922, 100, 1100, 150, 85, 18.0, "no", ""),
    ("nl-icm", "NS ICM Koploper", "Netherlands", "electric", 1977, 160, 2000, 120, 150, 107.0, "yes", ""),
    ("nl-v250", "NS V250 (Fyra)", "Netherlands", "electric", 2009, 250, 5500, 200, 400, 200.0, "no", ""),
]

BODY = {"steam": (35, 35, 40), "diesel": (230, 150, 20), "electric": (200, 40, 40)}
COUNTRY = {"Germany": (120, 20, 20), "USA": (20, 50, 120), "Netherlands": (230, 120, 20)}


def _font(size):
    for p in ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def train_photo(path, engine, seed):
    rnd = random.Random(seed)
    w, h = 1200, 800
    im = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(im)
    for y in range(h):  # sky
        t = y / h
        d.line((0, y, w, y), fill=(int(40 + 160 * t), int(70 + 110 * t), int(120 + 40 * t)))
    d.rectangle((0, 600, w, h), fill=(45, 55, 45))
    d.rectangle((0, 585, w, 600), fill=(90, 80, 70))
    body = BODY[engine]
    x0, x1 = rnd.randint(120, 200), rnd.randint(1000, 1080)
    d.rounded_rectangle((x0, 340, x1, 560), 30, fill=body)
    d.rectangle((x0, 470, x1, 490), fill=(240, 240, 240))
    d.polygon([(x1 - 30, 340), (x1 + 90, 440), (x1 + 90, 560), (x1 - 30, 560)], fill=body)
    d.rectangle((x1 - 90, 370, x1 + 10, 430), fill=(170, 210, 235))
    for i in range(4):
        d.rectangle((x0 + 60 + i * 140, 375, x0 + 150 + i * 140, 430), fill=(170, 210, 235))
    if engine == "steam":
        d.rectangle((x1 - 130, 270, x1 - 90, 340), fill=(20, 20, 20))
        for i in range(4):
            r = 30 + i * 14
            d.ellipse((x1 - 140 - i * 70 - r, 240 - i * 40 - r, x1 - 140 - i * 70 + r, 240 - i * 40 + r), fill=(200, 200, 205))
    if engine == "electric":
        d.line((x0 + 400, 340, x0 + 440, 270, x0 + 520, 270), fill=(30, 30, 30), width=8)
        d.line((0, 255, w, 255), fill=(30, 30, 30), width=3)
    for cx in range(x0 + 90, x1 + 40, 130):
        d.ellipse((cx - 38, 530, cx + 38, 606), fill=(25, 25, 25), outline=(160, 160, 160), width=6)
    d.text((24, h - 44), "SAMPLE IMAGE", font=_font(26), fill=(210, 210, 210))
    im.save(path, quality=90)


def trump_card(path, row, photo_path):
    _id, name, country, engine, year, kmh, kw, kn, t, m, *_ = row
    w, h = 750, 1050
    col = COUNTRY[country]
    im = Image.new("RGB", (w, h), col)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((18, 18, w - 18, h - 18), 36, outline=(255, 200, 60), width=8, fill=(250, 244, 228))
    d.rectangle((40, 40, w - 40, 120), fill=col)
    d.text((60, 80), name, font=_font(40), fill="white", anchor="lm")
    photo = Image.open(photo_path).resize((670, 447))
    im.paste(photo, (40, 140))
    stats = [("Top speed", f"{kmh} km/h"), ("Power", f"{kw:,} kW"), ("Tractive effort", f"{kn} kN"),
             ("Year", str(year)), ("Engine", engine.title()), ("Country", country)]
    for i, (k, v) in enumerate(stats):
        y = 620 + i * 60
        if i % 2 == 0:
            d.rectangle((40, y, w - 40, y + 56), fill=(236, 226, 200))
        d.text((60, y + 28), k, font=_font(30), fill=(40, 40, 40), anchor="lm")
        d.text((w - 60, y + 28), v, font=_font(30), fill=col, anchor="rm")
    d.text((w // 2, h - 60), "SAMPLE CARD", font=_font(26), fill=(120, 120, 120), anchor="mm")
    im.save(path, quality=92)


def main():
    (DATA / "images/trains").mkdir(parents=True, exist_ok=True)
    (DATA / "images/cards").mkdir(parents=True, exist_ok=True)
    with open(DATA / "trains.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "name", "country", "engine_type", "year", "speed_kmh", "power_kw", "tractive_effort_kn",
                    "weight_t", "length_m", "in_service", "card_set", "fun_fact", "train_image", "card_image"])
        for i, row in enumerate(ROWS):
            tid, name, country, engine = row[:4]
            tp, cp = f"images/trains/{tid}.jpg", f"images/cards/{tid}.jpg"
            train_photo(DATA / tp, engine, i)
            trump_card(DATA / cp, row, DATA / tp)
            w.writerow(list(row[:11]) + [f"{country} Set 1", row[11], tp, cp])
    print(f"Wrote {len(ROWS)} sample trains to {DATA}")


if __name__ == "__main__":
    main()
