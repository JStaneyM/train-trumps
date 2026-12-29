"""The cloud job, rehearsed with plain folders standing in for the two R2 buckets (no network, no Instagram)."""
import csv
import importlib.util
import shutil
import sys
from datetime import date
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from trumps import cloud_job  # noqa: E402
from trumps.config import load_config  # noqa: E402
from trumps.pipeline import load_meta, write_meta  # noqa: E402
from trumps.remote import DirStore, enable_lazy_fetch  # noqa: E402

spec = importlib.util.spec_from_file_location("upload_data_to_r2", ROOT / "scripts/upload_data_to_r2.py")
uploader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(uploader)

DAY = date(2026, 12, 21)
REAL = ROOT / "data_real"


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A small copy of the real data, uploaded to a fake private bucket; an empty work folder like a fresh runner."""
    if not (REAL / "trains.csv").exists():
        pytest.skip("needs data_real (run scripts/import_battle_of_trains.py)")
    src = tmp_path / "src"
    src.mkdir()
    with open(REAL / "trains.csv", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = [r for r in reader if (REAL / r["train_image"]).is_file() and (REAL / r["card_image"]).is_file()][::120][:40]
        fields = reader.fieldnames
    for r in rows:
        for col in ("train_image", "card_image"):
            dest = src / r[col]
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REAL / r[col], dest)
    with open(src / "trains.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fields)
        w.writeheader()
        w.writerows(rows)

    data_store, slides_store = DirStore(tmp_path / "data-bucket"), DirStore(tmp_path / "slides-bucket")
    files, problems = uploader.collect(src / "trains.csv")
    assert not problems
    for key, path in files.items():
        data_store.upload(path, key)

    work = tmp_path / "runner"
    cfg = load_config()
    cfg["paths"] = {"data": work / "data_real/trains.csv", "output": work / "output"}
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)
    return cfg, data_store, slides_store, work, len(files) - 1


def test_builds_uploads_and_downloads_only_what_it_uses(world):
    cfg, data_store, slides_store, work, n_pictures = world
    assert cloud_job.run_job(cfg, data_store, slides_store, DAY, publish=False, kind="card") == 0
    assert Image.open.__name__ == "open"  # the lazy-download patch is removed again after the build
    slides = sorted(p.name for p in (slides_store.root / DAY.isoformat()).iterdir())
    assert slides == ["slide_1.jpg"]
    with Image.open(slides_store.root / DAY.isoformat() / "slide_1.jpg") as im:
        assert im.size == (1080, 1350) and im.format == "JPEG"
    assert data_store.exists(f"state/{DAY}/post.json") and data_store.exists(f"state/{DAY}/caption.txt")
    assert data_store.exists("state/history.json")
    assert load_meta(work / "output" / DAY.isoformat())["instagram_media_id"] is None
    fetched = [p for p in (work / "data_real").rglob("*") if p.is_file() and p.name != "trains.csv"]
    assert 1 <= len(fetched) < n_pictures  # a post needs a few pictures, not all of them
    # the private pictures never reach the public bucket
    assert not any(p.suffix == ".csv" or "images" in p.parts for p in slides_store.root.rglob("*"))


def test_publish_once_then_never_again(world, monkeypatch):
    cfg, data_store, slides_store, work, _ = world
    calls = []

    def fake_publish(cfg_, out_dir, dry_run=False):
        calls.append(out_dir)
        meta = load_meta(out_dir)
        meta["instagram_media_id"] = "17900000000000001"
        write_meta(out_dir, meta)
        return meta["instagram_media_id"]

    monkeypatch.setattr(cloud_job, "_publish", fake_publish)
    assert cloud_job.run_job(cfg, data_store, slides_store, DAY, publish=True, kind="card") == 0
    assert len(calls) == 1

    # a second run (a fresh runner: empty work folder) must not post again, and must not even build a post
    shutil.rmtree(work)
    monkeypatch.setattr(cloud_job, "generate", lambda *a, **k: pytest.fail("built a post that was already published"))
    assert cloud_job.run_job(cfg, data_store, slides_store, DAY, publish=True, kind="card") == 0
    assert len(calls) == 1


def test_a_post_built_but_not_published_is_reused(world, monkeypatch):
    cfg, data_store, slides_store, work, _ = world
    cloud_job.run_job(cfg, data_store, slides_store, DAY, publish=False, kind="card")
    first = (slides_store.root / DAY.isoformat() / "slide_1.jpg").read_bytes()
    shutil.rmtree(work)
    monkeypatch.setattr(cloud_job, "generate", lambda *a, **k: pytest.fail("rebuilt a post whose slides are already uploaded"))
    published = []
    monkeypatch.setattr(cloud_job, "_publish", lambda c, d, dry_run=False: published.append(d) or "1")
    assert cloud_job.run_job(cfg, data_store, slides_store, DAY, publish=True) == 0
    assert len(published) == 1
    assert (slides_store.root / DAY.isoformat() / "slide_1.jpg").read_bytes() == first


def test_history_is_remembered_between_runs(world):
    cfg, data_store, slides_store, work, _ = world
    cloud_job.run_job(cfg, data_store, slides_store, DAY, publish=False, kind="card")
    shutil.rmtree(work)
    cloud_job.run_job(cfg, data_store, slides_store, date(2026, 12, 22), publish=False, kind="card")
    import json
    history = json.loads((data_store.root / "state/history.json").read_text(encoding="utf-8"))
    assert [e["date"] for e in history] == ["2026-12-21", "2026-12-22"]
    assert history[0]["key"] != history[1]["key"]


def test_missing_data_gives_a_clear_error(tmp_path):
    cfg = load_config()
    cfg["paths"] = {"data": tmp_path / "w/data_real/trains.csv", "output": tmp_path / "w/output"}
    with pytest.raises(Exception, match="upload_data_to_r2"):
        cloud_job.run_job(cfg, DirStore(tmp_path / "d"), DirStore(tmp_path / "s"), DAY, publish=False)


def test_lazy_fetch_restores_pillow(tmp_path):
    store = DirStore(tmp_path / "bucket")
    Image.new("RGB", (8, 8), (1, 2, 3)).save(tmp_path / "x.jpg")
    store.upload(tmp_path / "x.jpg", "data/images/x.jpg")
    original = Image.open
    undo = enable_lazy_fetch(store, tmp_path / "root")
    try:
        with Image.open(tmp_path / "root/images/x.jpg") as im:
            assert im.size == (8, 8)
        with pytest.raises(FileNotFoundError):
            Image.open(tmp_path / "root/images/missing.jpg")
        Image.new("RGB", (4, 4)).save(tmp_path / "elsewhere.png")
        with Image.open(tmp_path / "elsewhere.png") as im:  # outside the root: untouched
            assert im.size == (4, 4)
    finally:
        undo()
    assert Image.open is original
