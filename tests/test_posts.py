import random
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from trumps import queries  # noqa: E402
from trumps.config import load_config  # noqa: E402
from trumps.data import DataError, Dataset  # noqa: E402
from trumps.history import History  # noqa: E402
from trumps.pipeline import generate, make_context, planned_kind, save  # noqa: E402
from trumps.posts import BUILDERS  # noqa: E402

DAY = date(2026, 12, 4)


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def ds(cfg):
    if not cfg["paths"]["data"].exists():
        subprocess.check_call([sys.executable, str(ROOT / "scripts/make_sample_data.py")])
    return Dataset.load(cfg["paths"]["data"])


@pytest.mark.parametrize("kind", sorted(BUILDERS))
def test_every_post_type_builds(cfg, ds, kind):
    post = BUILDERS[kind](make_context(cfg, ds, DAY, History()))
    assert post is not None
    assert post.images and all(im.size == (1080, 1350) for im in post.images)
    assert 0 < len(post.caption) <= 2200
    assert post.caption.count("#") <= 30
    assert len(post.alt_texts) == len(post.images)


def test_same_day_is_deterministic(cfg, ds):
    a = generate(make_context(cfg, ds, DAY, History()))
    b = generate(make_context(cfg, ds, DAY, History()))
    assert (a.kind, a.key) == (b.kind, b.key)


def test_history_prevents_repeats(cfg, ds):
    history = History()
    seen = set()
    # repeats are only ruled out within the cooldown, so don't run past it on big datasets
    for i in range(min(len(ds.trains), cfg["cooldown_days"]["card"])):
        day = date.fromordinal(DAY.toordinal() + i)
        post = BUILDERS["card"](make_context(cfg, ds, day, history))
        assert post.key not in seen
        seen.add(post.key)
        history.add(day, "card", post.key, post.title)


def test_top_list_is_sorted_and_big_enough(cfg, ds):
    for q, rows in queries.all_queries(ds, cfg, 5).values():
        vals = [t.value(q.ranking.field) for t in rows]
        assert vals == sorted(vals, reverse=q.ranking.descending)
        assert len(rows) >= 5


def test_save_writes_jpegs_and_caption(cfg, ds, tmp_path):
    post = BUILDERS["higher_lower"](make_context(cfg, ds, DAY, History()))
    files = save(post, tmp_path)
    assert [f.suffix for f in files] == [".jpg", ".jpg"]
    assert (tmp_path / "caption.txt").read_text()
    assert (tmp_path / "post.json").exists()


def test_publisher_refuses_without_credentials(monkeypatch):
    from trumps.publish import InstagramPublisher, PublishError

    for k in ("IG_USER_ID", "IG_ACCESS_TOKEN", "PUBLIC_BASE_URL"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(PublishError, match="IG_USER_ID"):
        InstagramPublisher.from_env()


def test_bad_csv_is_reported(tmp_path):
    p = tmp_path / "t.csv"
    p.write_text("id,name\n1,x\n")
    with pytest.raises(DataError, match="country"):
        Dataset.load(p)


def test_rotation_is_round_robin(cfg):
    order, start = cfg["rotation"]["order"], cfg["rotation"]["start"]
    assert order.count("card") == 2 and set(order) == set(BUILDERS)
    for i in range(3 * len(order) + 1):  # repeats forever, in order
        assert planned_kind(cfg, date.fromordinal(start.toordinal() + i)) == order[i % len(order)]
    assert planned_kind(cfg, date.fromordinal(start.toordinal() - 1)) == order[-1]  # and backwards


def test_no_list_claims_to_cover_the_world(cfg, ds):
    queries_ = queries.all_queries(ds, cfg, 2)
    assert queries_
    for q, _ in queries_.values():
        title = queries.title(cfg, q)
        assert q.scope.country or q.scope.region, title
        assert " ever" not in title and "world" not in title.lower(), title
