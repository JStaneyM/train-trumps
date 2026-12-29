"""The daily job for Cloudflare container + R2.

    python -m trumps.cloud_job            generate today's post, upload the slides, publish if PUBLISH=true
    python -m trumps.cloud_job --check    test the R2 buckets and the public slide address (posts nothing)

What it does, in order:
  1. reads its memory from the private bucket: history.json and, if today was already started, today's post.json
  2. stops if today's post is already on Instagram (it never posts twice)
  3. otherwise builds the post, downloading only the few pictures it uses from the private data bucket
  4. uploads the slides to the public bucket (Instagram downloads them from there) and saves its state
  5. publishes to Instagram, only when PUBLISH=true; otherwise it just checks that the slide URLs work

Settings come from environment variables (set by the Worker: wrangler.jsonc vars and Worker secrets): R2_ENDPOINT, R2_ACCESS_KEY_ID,
R2_SECRET_ACCESS_KEY, optional R2_DATA_BUCKET (trumps-data) and R2_SLIDES_BUCKET (trumps-slides), PUBLIC_BASE_URL
(the public address of the slides bucket), IG_USER_ID, IG_ACCESS_TOKEN, PUBLISH, optional POST_DATE and POST_TYPE.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from datetime import date
from pathlib import Path
from typing import Optional

from .cli import _publish
from .config import load_config, load_dotenv
from .data import DataError, Dataset
from .history import History
from .pipeline import generate, load_meta, make_context, save
from .posts import BUILDERS
from .publish import PublishError, probe_url
from .remote import StoreError, enable_lazy_fetch, stores_from_env


def _truthy(value: Optional[str]) -> bool:
    return (value or "").strip().lower() in ("1", "true", "yes", "on")


def run_job(cfg, data_store, slides_store, day: date, publish: bool, kind: Optional[str] = None,
            force: bool = False) -> int:
    out_root = Path(cfg["paths"]["output"])
    out_dir = out_root / day.isoformat()
    state = f"state/{day.isoformat()}"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1-2. memory
    data_store.download("state/history.json", out_root / "history.json")
    meta = load_meta(out_dir) if data_store.download(f"{state}/post.json", out_dir / "post.json") else None
    if meta and meta.get("instagram_media_id"):
        print(f"Already published for {day}: {meta['title']} (media id {meta['instagram_media_id']}). Nothing to do.")
        return 0

    # 3. a post that was built earlier but not published is reused, if its slides are really in the public bucket
    reuse = (meta and not force and all(slides_store.exists(f"{day.isoformat()}/{f}") for f in meta["files"])
             and data_store.download(f"{state}/caption.txt", out_dir / "caption.txt"))
    if reuse:
        print(f"Reusing the post already built for {day}: {meta['title']}")
    else:
        csv_path = Path(cfg["paths"]["data"])
        if not data_store.download("data/trains.csv", csv_path):
            raise StoreError("data/trains.csv is not in the data bucket; run scripts/upload_data_to_r2.py first")
        undo_lazy_fetch = enable_lazy_fetch(data_store, csv_path.parent)
        try:
            ds = Dataset.load(csv_path, check_files=False)
            history = History(out_root / "history.json")
            post = generate(make_context(cfg, ds, day, history), kind)
        finally:
            undo_lazy_fetch()
        if not post:
            print("No post could be generated with the current data.", file=sys.stderr)
            return 1
        files = save(post, out_dir)
        history.add(day, post.kind, post.key, post.title)
        history.save()
        print(f"[{post.kind}] {post.title}")
        # 4. slides first (public), then the state
        for f in files:
            slides_store.upload(f, f"{day.isoformat()}/{f.name}", "image/jpeg")
        data_store.upload(out_dir / "caption.txt", f"{state}/caption.txt", "text/plain; charset=utf-8")
        data_store.upload(out_dir / "post.json", f"{state}/post.json", "application/json")
        data_store.upload(out_root / "history.json", "state/history.json", "application/json")
        print(f"Uploaded {len(files)} slide(s) and the job state.")

    # 5. publish, or at least prove Instagram could fetch the slides
    if publish:
        media_id = _publish(cfg, out_dir)
        data_store.upload(out_dir / "post.json", f"{state}/post.json", "application/json")
        print(f"Published to Instagram, media id: {media_id}")
    else:
        print("PUBLISH is not on: nothing was sent to Instagram.")
        if os.environ.get("PUBLIC_BASE_URL"):
            _publish(cfg, out_dir, dry_run=True)
    return 0


def check(data_store, slides_store) -> int:
    """Read/write tests for both buckets, and a download of a test image from the public address."""
    from PIL import Image

    rows = []

    def row(name, ok, detail=""):
        rows.append(ok)
        print(f"[{'OK  ' if ok else 'FAIL'}] {name}{': ' + detail if detail else ''}")

    with tempfile.TemporaryDirectory() as tmp:
        txt = Path(tmp) / "ok.txt"
        txt.write_text("ok", encoding="utf-8")
        try:
            data_store.upload(txt, "_check/ok.txt", "text/plain")
            back = Path(tmp) / "back.txt"
            good = data_store.download("_check/ok.txt", back) and back.read_text(encoding="utf-8") == "ok"
            data_store.delete("_check/ok.txt")
            row("Private data bucket (write, read, delete)", good)
        except Exception as e:  # noqa: BLE001 - report any failure as a row
            row("Private data bucket (write, read, delete)", False, str(e))
        try:
            row("Train table in the data bucket", data_store.exists("data/trains.csv"),
                "" if data_store.exists("data/trains.csv") else "missing - run scripts/upload_data_to_r2.py")
        except Exception as e:  # noqa: BLE001
            row("Train table in the data bucket", False, str(e))

        jpg = Path(tmp) / "ok.jpg"
        Image.new("RGB", (64, 64), (200, 120, 0)).save(jpg, "JPEG")
        base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
        try:
            slides_store.upload(jpg, "_check/ok.jpg", "image/jpeg")
            row("Public slides bucket (write)", True)
            if not base:
                row("Public slide address", False, "PUBLIC_BASE_URL is not set")
            else:
                ok, detail = probe_url(f"{base}/_check/ok.jpg")
                row("Public slide address", ok, detail)
            slides_store.delete("_check/ok.jpg")
        except Exception as e:  # noqa: BLE001
            row("Public slides bucket (write)", False, str(e))
    print("\nLooks good." if all(rows) else "\nFix the FAIL rows above, then run the check again.")
    return 0 if all(rows) else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m trumps.cloud_job", description=__doc__.split("\n")[0])
    p.add_argument("--check", action="store_true", help="test the buckets and the public slide address, post nothing")
    p.add_argument("--date", type=date.fromisoformat, default=None, help="YYYY-MM-DD (default: POST_DATE or today, UTC)")
    p.add_argument("--type", choices=sorted(BUILDERS), default=None, help="force a post type (default: POST_TYPE or the rotation)")
    p.add_argument("--force", action="store_true", help="rebuild a post that was built earlier but is not on Instagram yet")
    args = p.parse_args(argv)
    load_dotenv()
    try:
        data_store, slides_store = stores_from_env()
        if args.check:
            return check(data_store, slides_store)
        day = args.date or (date.fromisoformat(os.environ["POST_DATE"]) if os.environ.get("POST_DATE") else date.today())
        kind = args.type or os.environ.get("POST_TYPE") or None
        if kind and kind not in BUILDERS:
            raise DataError(f"POST_TYPE '{kind}' is not one of: {', '.join(sorted(BUILDERS))}")
        force = args.force or _truthy(os.environ.get("POST_FORCE"))
        return run_job(load_config(), data_store, slides_store, day, _truthy(os.environ.get("PUBLISH")), kind, force)
    except (StoreError, PublishError, DataError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
