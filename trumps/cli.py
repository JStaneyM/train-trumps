"""Command line:  python -m trumps {run,preview,validate,schedule,doctor,ig-token} ..."""
from __future__ import annotations

import argparse
import getpass
import os
import sys
from datetime import date, timedelta
from pathlib import Path

from .config import ENV_FILE, load_config, load_dotenv, update_dotenv
from .data import Dataset, DataError
from .history import History
from .pipeline import generate, load_meta, make_context, planned_kind, save, write_meta
from .posts import BUILDERS
from .publish import InstagramPublisher, PublishError, discover_accounts, probe_url


def _publish(cfg, out_dir: Path, dry_run: bool = False) -> str:
    meta = load_meta(out_dir)
    if dry_run:  # needs only the public URL, not the Instagram credentials
        if not os.environ.get("PUBLIC_BASE_URL"):
            raise PublishError("missing environment variable: PUBLIC_BASE_URL")
        pub = InstagramPublisher("DRY-RUN", "", os.environ["PUBLIC_BASE_URL"])
    else:
        pub = InstagramPublisher.from_env()
    rel = out_dir.relative_to(cfg["paths"]["output"])
    urls = [pub.url_for(f"{rel.as_posix()}/{f}") for f in meta["files"]]
    caption = (out_dir / "caption.txt").read_text(encoding="utf-8")
    if dry_run:
        kind = "carousel" if len(urls) > 1 else "single image"
        print(f"DRY RUN - nothing is sent to Instagram. Would publish a {kind} of {len(urls)} image(s); "
              f"caption {len(caption)} chars, {caption.count('#')} hashtags.")
        for u in urls:
            ok, detail = probe_url(u)
            print(f"  [{'OK' if ok else 'FAIL'}] {detail}")
        return ""
    media_id = pub.publish(urls, caption, meta.get("alt_texts"))
    meta["instagram_media_id"] = media_id
    write_meta(out_dir, meta)
    return media_id


def cmd_validate(args, cfg) -> int:
    ds = Dataset.load(cfg["paths"]["data"])
    print(f"Loaded {len(ds.trains)} trains from {cfg['paths']['data']}")
    for w in ds.warnings:
        print("  warning:", w)
    for kind, build in BUILDERS.items():
        ctx = make_context(cfg, ds, args.date, History())
        post = build(ctx)
        print(f"  {kind:13s} {'OK  ' + post.title if post else 'NOT AVAILABLE with this data'}")
    return 0


def cmd_preview(args, cfg) -> int:
    """One of every post type, written to output/preview/. Does not touch history."""
    ds = Dataset.load(cfg["paths"]["data"])
    root = cfg["paths"]["output"] / "preview"
    for kind, build in BUILDERS.items():
        post = build(make_context(cfg, ds, args.date, History()))
        if not post:
            print(f"{kind}: not available with this data")
            continue
        save(post, root / kind)
        print(f"{kind}: {post.title}  ->  {root / kind}")
    return 0


def cmd_schedule(args, cfg) -> int:
    """Print the round-robin plan: which post type is due on each of the next days."""
    for i in range(args.days):
        day = args.date + timedelta(days=i)
        print(f"{day}  {day.strftime('%a')}  {planned_kind(cfg, day)}")
    return 0


def cmd_doctor(args, cfg) -> int:
    """Read-only check of the Instagram setup: credentials, token, quota and a public image URL. Posts nothing."""
    pub = InstagramPublisher.from_env()
    out = cfg["paths"]["output"]
    slides = sorted(out.glob("**/slide_1.jpg"), key=lambda p: p.stat().st_mtime, reverse=True)
    sample = pub.url_for(slides[0].relative_to(out).as_posix()) if slides else None
    rows = pub.check(sample, os.environ.get("IG_APP_ID", ""), os.environ.get("IG_APP_SECRET", ""))
    for name, status, detail in rows:
        print(f"[{status:4}] {name}: {detail}")
    failed = any(s == "FAIL" for _, s, _ in rows)
    print("\nSomething needs fixing before you publish." if failed else "\nLooks good. Next: `python -m trumps run --dry-run`.")
    return 1 if failed else 0


def cmd_ig_token(args, cfg) -> int:
    """Turn a short-lived token from Meta's Graph API Explorer into IG_USER_ID + a long-lived Page token (-> .env)."""
    app_id, secret = os.environ.get("IG_APP_ID", ""), os.environ.get("IG_APP_SECRET", "")
    if not (app_id and secret):
        raise PublishError("set IG_APP_ID and IG_APP_SECRET first (Meta developer app > Settings > Basic)")
    short = os.environ.get("IG_SHORT_TOKEN") or getpass.getpass("Paste the short-lived token from the Graph API Explorer (hidden): ")
    accounts = discover_accounts(app_id, secret, short.strip())
    if not accounts:
        raise PublishError("no Facebook Page with a linked Instagram professional account was found for that token "
                           "(check the Page is linked to the Instagram account and the token has pages_show_list)")
    if args.page:
        accounts = [a for a in accounts if a["page"].lower() == args.page.lower()]
        if not accounts:
            raise PublishError(f"no Page called {args.page!r} with a linked Instagram account")
    for a in accounts:
        print(f"Page {a['page']!r}  ->  Instagram @{a['ig_username']}  (IG_USER_ID {a['ig_user_id']})")
    if len(accounts) > 1:
        print("\nMore than one match: run again with --page \"<Page name>\" to pick one.")
        return 1
    a = accounts[0]
    path = update_dotenv({"IG_USER_ID": a["ig_user_id"], "IG_ACCESS_TOKEN": a["token"]})
    print(f"\nSaved IG_USER_ID and IG_ACCESS_TOKEN to {path} (readable only by you, git-ignored; the token is not printed).")
    print("Still to add there yourself: PUBLIC_BASE_URL=https://<where your output/ folder is hosted>")
    print("Optional, so `doctor` can show the token's expiry: IG_APP_ID and IG_APP_SECRET.")
    return 0


def cmd_run(args, cfg) -> int:
    ds = Dataset.load(cfg["paths"]["data"])
    out_dir = cfg["paths"]["output"] / args.date.isoformat()
    meta = load_meta(out_dir)

    if meta and not args.force:
        print(f"Already generated for {args.date}: {meta['title']}")
    else:
        history = History(cfg["paths"]["output"] / "history.json")
        post = generate(make_context(cfg, ds, args.date, history), args.type)
        if not post:
            print("No post could be generated with the current data.", file=sys.stderr)
            return 1
        files = save(post, out_dir)
        if not args.no_history:
            history.add(args.date, post.kind, post.key, post.title)
            history.save()
        print(f"[{post.kind}] {post.title}")
        for f in files:
            print("  ", f)
        print("   caption:", out_dir / "caption.txt")
        meta = load_meta(out_dir)

    if args.publish or args.dry_run:
        if meta.get("instagram_media_id"):
            print("Already published:", meta["instagram_media_id"])
        elif args.dry_run:
            _publish(cfg, out_dir, dry_run=True)
        else:
            print("Published to Instagram, media id:", _publish(cfg, out_dir))
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="trumps", description=__doc__)
    p.add_argument("--config", type=Path, default=None)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn, helptext in [
        ("run", cmd_run, "generate (and optionally publish) today's post"),
        ("preview", cmd_preview, "render one of every post type to output/preview/"),
        ("validate", cmd_validate, "check the data file and which post types it supports"),
        ("schedule", cmd_schedule, "show which post type is planned for each upcoming day"),
        ("doctor", cmd_doctor, "check the Instagram setup (token, account, quota, public image URL) without posting"),
        ("ig-token", cmd_ig_token, "exchange a Graph API Explorer token for IG_USER_ID + a long-lived Page token (saved to .env)"),
    ]:
        sp = sub.add_parser(name, help=helptext)
        sp.add_argument("--date", type=date.fromisoformat, default=date.today(), help="YYYY-MM-DD (default: today)")
        sp.set_defaults(fn=fn)
        if name == "schedule":
            sp.add_argument("--days", type=int, default=14, help="how many days to show (default: 14)")
        if name == "ig-token":
            sp.add_argument("--page", help="Facebook Page name, if you have several with Instagram accounts")
        if name == "run":
            sp.add_argument("--type", choices=sorted(BUILDERS), help="force a post type instead of the round-robin rotation")
            sp.add_argument("--publish", action="store_true", help="publish to Instagram (needs IG_* env vars)")
            sp.add_argument("--force", action="store_true", help="regenerate even if the day already has a post")
            sp.add_argument("--no-history", action="store_true", help="don't record this post in history.json")
            sp.add_argument("--dry-run", action="store_true", help="show what would be published and check the image URLs, send nothing")
    args = p.parse_args(argv)
    load_dotenv()
    try:
        return args.fn(args, load_config(args.config))
    except (DataError, PublishError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
