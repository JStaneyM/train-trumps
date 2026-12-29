"""Upload data_real to the PRIVATE R2 data bucket, once (and again whenever the data changes).

Only what the posts can use is sent: trains.csv and every picture it points to (the JPEG cards and the train
photos), about 4-5 GB. Files that are already in the bucket with the same size are skipped, so a second run is quick
and an interrupted run can simply be started again.

    python scripts/upload_data_to_r2.py --dry-run     # count files and size, send nothing
    python scripts/upload_data_to_r2.py               # upload

Needs R2_ENDPOINT, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY (and R2_DATA_BUCKET if you did not call it trumps-data)
in the environment or in .env. Build data_real first with scripts/import_battle_of_trains.py.
"""
import argparse
import csv
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from trumps.config import load_dotenv  # noqa: E402
from trumps.remote import StoreError, stores_from_env  # noqa: E402


def collect(csv_path: Path):
    """[(local path, key)] for trains.csv and every picture it references; plus the problems found."""
    base = csv_path.parent
    files = {"data/trains.csv": csv_path}
    problems = []
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            for col in ("train_image", "card_image"):
                rel = row.get(col, "")
                if not rel:
                    continue
                norm = os.path.normpath(rel)
                if norm.startswith(".."):
                    problems.append(f"{row['id']}: {col} points outside data_real ({rel}); keep the photos inside data_real")
                    continue
                local = base / norm
                if not local.is_file():
                    problems.append(f"{row['id']}: {col} file not found ({rel})")
                    continue
                files[f"data/{Path(norm).as_posix()}"] = local
    return files, problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", type=Path, default=ROOT / "data_real/trains.csv")
    ap.add_argument("--dry-run", action="store_true", help="count what would be uploaded, send nothing")
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--allow-missing", action="store_true", help="upload even if some pictures in the table are missing")
    a = ap.parse_args()
    load_dotenv()

    files, problems = collect(a.csv)
    for p in problems[:10]:
        print("problem:", p)
    if len(problems) > 10:
        print(f"... and {len(problems) - 10} more problems")
    if problems and not a.allow_missing:
        print("\nNot uploading: fix the problems above (or pass --allow-missing; posts using those trains would then fail).")
        return 1
    symlinks = sum(1 for p in files.values() if p.is_symlink())
    if symlinks:
        print(f"note: {symlinks} files are symlinks (old PNG cards). Re-run scripts/import_battle_of_trains.py to make JPEG copies.")

    try:
        data_store, _ = stores_from_env()
        remote = {} if a.dry_run and not os.environ.get("R2_ENDPOINT") else data_store.sizes("data/")
    except StoreError as e:
        if not a.dry_run:
            print(f"error: {e}", file=sys.stderr)
            return 1
        remote = {}

    todo = [(k, p) for k, p in sorted(files.items()) if remote.get(k) != p.stat().st_size]
    total = sum(p.stat().st_size for _, p in todo)
    print(f"{len(files)} files in the table, {len(files) - len(todo)} already in the bucket, "
          f"{len(todo)} to upload ({total / 1e9:.2f} GB)")
    if a.dry_run or not todo:
        return 0

    done = failed = 0
    with ThreadPoolExecutor(max_workers=a.threads) as pool:
        futures = {pool.submit(data_store.upload, p, k, "image/jpeg" if k.endswith((".jpg", ".jpeg")) else None): k
                   for k, p in todo}
        for fut in as_completed(futures):
            try:
                fut.result()
                done += 1
            except Exception as e:  # noqa: BLE001
                failed += 1
                print(f"failed: {futures[fut]}: {e}")
            if (done + failed) % 250 == 0:
                print(f"  {done + failed}/{len(todo)}")
    print(f"Uploaded {done}, failed {failed}.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
