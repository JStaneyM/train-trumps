"""Builds a trumps-format dataset from the Battle of Trains data repo.

Reads trains-v4.csv, keeps rows whose card PNG exists under the cards folder
(`<CC>/image_*.png`, found at any depth, so the zip part folders need no merging), and writes

    data_real/trains.csv
    data_real/images/cards/<CC>/<file>.jpg     (high-quality JPEG copies, ~2.5 GB in total, so data_real is self-contained
                                               and can be copied to a server; --cards-as link makes PNG symlinks instead)
    data_real/images/trains/<CC>/<file>.jpg    (fallback photo cropped out of the card, only where no original exists)
    assets/flags/<cc>.png                      (country flags, copied from the data repo)

Only countries whose cards are present locally are imported (or pass --countries).
The cards folder is auto-detected (`cards v3 ` or `cards v3`) or given with --cards.
train_image is the ORIGINAL photo when it is found in the photos folder(s) (default: data_real/photos_original,
searched at any depth; matched by the file name in the CSV's card_photo_file column). Trains without an original
photo fall back to the photo area cropped from the finished card, minus the corners where the card draws its
"Historic" ribbon and train-type badge.

    python scripts/import_battle_of_trains.py
    python scripts/import_battle_of_trains.py --countries CH AT --out data_real
"""
import argparse
import csv
import os
import re
import sys
from pathlib import Path

from PIL import Image

DEFAULT_SRC = Path("/Users/charlotte.cheeran/Documents/GitHub/battle-of-trains-data-main")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from trumps.pipeline import _write_jpeg  # noqa: E402  (verified JPEG writer, see the note in pipeline.py)

# The card's photo area is (50, 150, 1050, 890) (PHOTO_BOX in the card renderer). The "Historic" ribbon (top-left)
# and the train-type badge (top-right) are drawn on it, so crop them off: 110 px from the left, 80 px from the top.
# 890x660 keeps the photo's 1.35 aspect ratio.
CARD_PHOTO_BOX = (160, 230, 1050, 890)

COUNTRY_NAMES = {
    "AL": "Albania", "AM": "Armenia", "AT": "Austria", "AZ": "Azerbaijan", "BA": "Bosnia and Herzegovina",
    "BE": "Belgium", "BG": "Bulgaria", "BY": "Belarus", "CH": "Switzerland", "CZ": "Czechia",
    "DE": "Germany", "DK": "Denmark", "DZ": "Algeria", "EE": "Estonia", "EG": "Egypt", "ES": "Spain",
    "FI": "Finland", "FR": "France", "GB": "United Kingdom", "GE": "Georgia", "GR": "Greece",
    "HR": "Croatia", "HU": "Hungary", "IE": "Ireland", "IL": "Israel", "IQ": "Iraq", "IR": "Iran",
    "IT": "Italy", "JO": "Jordan", "KZ": "Kazakhstan", "LT": "Lithuania", "LU": "Luxembourg",
    "LV": "Latvia", "MA": "Morocco", "MD": "Moldova", "ME": "Montenegro", "MK": "North Macedonia",
    "NL": "Netherlands", "NO": "Norway", "PL": "Poland", "PT": "Portugal", "RO": "Romania",
    "RS": "Serbia", "RU": "Russia", "SA": "Saudi Arabia", "SE": "Sweden", "SI": "Slovenia",
    "SK": "Slovakia", "SY": "Syria", "TN": "Tunisia", "TR": "Turkey", "UA": "Ukraine",
    "US": "USA", "XK": "Kosovo",
}
ENGINE = {
    "Electric": "electric", "Steam": "steam",
    "Diesel": "diesel", "Diesel-Electric": "diesel", "Diesel-Hydraulic": "diesel", "Diesel-Mechanical": "diesel",
    "Electric-Diesel": "hybrid", "Electric-Hybrid": "hybrid",
}
COLUMNS = ["id", "name", "country", "engine_type", "year", "speed_kmh", "power_kw", "tractive_effort_kn",
           "weight_t", "length_m", "in_service", "card_set", "fun_fact", "train_image", "card_image", "country_code"]


def number(raw):
    """'200' -> '200'; blank or ambiguous values like '233/151' -> ''."""
    raw = (raw or "").strip()
    return raw if re.fullmatch(r"\d+(\.\d+)?", raw) else ""


def make_name(r):
    title = (r["title_clean"] or r["Title"]).strip()
    cls = (r["class_full"] or r["Class"]).strip()
    return title if not cls or cls.lower() in title.lower() else f"{title} {cls}"


def crop_photo(card_png, dest):
    if dest.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(card_png) as im:
        im.convert("RGB").crop(CARD_PHOTO_BOX).save(dest, "JPEG", quality=88)


def copy_flags(src, codes):
    flag_src = src / "assets/final/flags_wide/h80"
    dest = ROOT / "assets/flags"
    dest.mkdir(parents=True, exist_ok=True)
    missing = []
    for cc in sorted(codes):
        f = flag_src / f"{cc.lower()}.png"
        if f.exists():
            (dest / f.name).write_bytes(f.read_bytes())
        else:
            missing.append(cc)
    return missing


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, default=DEFAULT_SRC)
    ap.add_argument("--cards", type=Path, help="folder holding <CC>/image_*.png (default: auto-detect in --src)")
    ap.add_argument("--out", type=Path, default=ROOT / "data_real")
    ap.add_argument("--photos", type=Path, nargs="*", help="folder(s) with the original train photos (default: <out>/photos_original)")
    ap.add_argument("--countries", nargs="*", help="country codes; default = every country folder in cards v3")
    ap.add_argument("--cards-as", choices=("jpeg", "link"), default="jpeg",
                    help="jpeg (default): write a high-quality JPEG copy of every card, about 2.5 GB instead of 8 GB, nothing "
                         "depends on the source folder; link: symlink the original PNGs (fast, only for use on this machine)")
    a = ap.parse_args()

    cards = a.cards or next((p for p in (a.src / "cards v3 ", a.src / "cards v3") if p.is_dir()), None)
    if not cards:
        sys.exit(f"no 'cards v3' folder in {a.src}; pass --cards")
    index = {(p.parent.name, p.name): p for p in cards.rglob("image_*.png")}  # (country, file) -> path
    photo_dirs = a.photos if a.photos else [a.out / "photos_original"]
    originals = {}  # file name -> path
    for d_ in photo_dirs:
        for ext in ("*.jpg", "*.jpeg", "*.png"):
            originals.update({p.name: p for p in d_.rglob(ext)} if d_.is_dir() else {})
    local = sorted({cc for cc, _ in index})
    wanted = set(a.countries) if a.countries else set(local)
    unknown = wanted - set(local)
    if unknown:
        sys.exit(f"no local cards for: {', '.join(sorted(unknown))} (have: {', '.join(local)})")

    # Symlinks made by an earlier run are cleared, so moved/renamed sources can't leave dead links.
    for old in (a.out / "images/cards").rglob("*") if (a.out / "images/cards").exists() else []:
        if old.is_symlink():
            old.unlink()

    csv.field_size_limit(sys.maxsize)
    with open(a.src / "data/trains-v4.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    out_rows, skipped, n_original = [], 0, 0
    for r in rows:
        cc = r["country"]
        m = re.search(r"cards/([A-Z]{2})/(image_[^/]+\.png)$", r.get("card_file", ""))
        src_png = index.get((m.group(1), m.group(2))) if m else None
        if cc not in wanted or not src_png:
            skipped += cc in wanted
            continue
        card_name = m.group(2) if a.cards_as == "link" else Path(m.group(2)).with_suffix(".jpg").name
        card_dest = a.out / "images/cards" / cc / card_name
        card_dest.parent.mkdir(parents=True, exist_ok=True)
        if a.cards_as == "link":
            if card_dest.is_symlink() or card_dest.exists():
                card_dest.unlink()
            os.symlink(src_png, card_dest)
        elif not card_dest.exists() or card_dest.stat().st_mtime < src_png.stat().st_mtime:
            with Image.open(src_png) as card_im:
                _write_jpeg(card_im, card_dest)  # same verified writer the posts use
        crop_rel = f"images/trains/{cc}/{src_png.stem}.jpg"
        original = originals.get(os.path.basename(r.get("card_photo_file", "")))
        if original:
            photo_rel = os.path.relpath(original, a.out)
            stale = a.out / crop_rel  # a fallback crop made on an earlier run is no longer needed
            if stale.exists():
                stale.unlink()
            n_original += 1
        else:
            photo_rel = crop_rel
            crop_photo(src_png, a.out / crop_rel)
        out_rows.append({
            "id": f"{cc.lower()}-{r['card_id']}",
            "name": make_name(r),
            "country": COUNTRY_NAMES.get(cc, cc),
            "engine_type": ENGINE.get(r["traction class"], ""),
            "year": number(r["Year in Service"]),
            "speed_kmh": number(r["speed"]),
            "power_kw": number(r["Power [kW]"]),
            "tractive_effort_kn": number(r["Tractive Effort [kN]"]),
            "weight_t": "", "length_m": "",
            "in_service": "yes" if r["status"] == "in_service" else "no",
            "card_set": f"{COUNTRY_NAMES.get(cc, cc)} Set",
            "fun_fact": "",
            "train_image": photo_rel,
            "card_image": f"images/cards/{cc}/{card_name}",
            "country_code": cc,
        })

    no_flag = copy_flags(a.src, {r["country_code"] for r in out_rows})
    if no_flag:
        print("warning: no flag image for", ", ".join(no_flag))
    a.out.mkdir(parents=True, exist_ok=True)
    with open(a.out / "trains.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        w.writerows(out_rows)
    print(f"Wrote {len(out_rows)} trains for {', '.join(sorted(wanted))} to {a.out} ({skipped} rows had no local card)")
    print(f"Photos: {n_original} original, {len(out_rows) - n_original} cropped from the card (no original photo found)")


if __name__ == "__main__":
    main()
