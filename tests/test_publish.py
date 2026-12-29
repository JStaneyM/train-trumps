"""Publisher tests against a simulated Graph API (nothing here talks to Instagram)."""
import json
import os
import sys
from pathlib import Path

import pytest
import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from trumps import publish  # noqa: E402
from trumps.config import load_dotenv, update_dotenv  # noqa: E402
from trumps.publish import InstagramPublisher, PublishError, discover_accounts  # noqa: E402


class Resp:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body if body is not None else {}, headers or {}
        self.ok = status < 400
        self.text = json.dumps(self._body)

    def json(self):
        return self._body

    def close(self):
        pass


def graph_error(status, code, msg="boom", sub=None):
    err = {"message": msg, "code": code}
    if sub:
        err["error_subcode"] = sub
    return Resp(status, {"error": err})


class FakeGraph:
    """Replaces requests.request. `script` maps 'METHOD path' to a list of responses (the last one repeats)."""

    def __init__(self, script):
        self.script, self.calls = script, []

    def __call__(self, method, url, params=None, data=None, timeout=None):
        path = url.split("/v21.0/")[1]
        sent = dict(params or data or {})
        self.calls.append((method, path, sent))
        queue = self.script[f"{method} {path}"] if f"{method} {path}" in self.script else self.script[f"{method} *"]
        resp = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(resp, Exception):
            raise resp
        return resp

    def paths(self):
        return [f"{m} {p}" for m, p, _ in self.calls]


@pytest.fixture
def pub():
    return InstagramPublisher("17841", "TOKEN", "https://cdn.example.com/ig/", sleep=lambda s: None)


def install(monkeypatch, script):
    fake = FakeGraph(script)
    monkeypatch.setattr(publish.requests, "request", fake)
    return fake


def test_single_image_flow_sends_caption_and_alt_text(monkeypatch, pub):
    fake = install(monkeypatch, {
        "POST 17841/media": [Resp(200, {"id": "c1"})],
        "GET c1": [Resp(200, {"status_code": "FINISHED"})],
        "POST 17841/media_publish": [Resp(200, {"id": "m1"})],
    })
    assert pub.publish(["https://x/1.jpg"], "hello", ["Alt one"]) == "m1"
    sent = fake.calls[0][2]
    assert sent["image_url"] == "https://x/1.jpg" and sent["caption"] == "hello" and sent["alt_text"] == "Alt one"
    assert all(c[2]["access_token"] == "TOKEN" for c in fake.calls)


def test_carousel_flow(monkeypatch, pub):
    fake = install(monkeypatch, {
        "POST 17841/media": [Resp(200, {"id": "k1"}), Resp(200, {"id": "k2"}), Resp(200, {"id": "car"})],
        "GET *": [Resp(200, {"status_code": "FINISHED"})],
        "POST 17841/media_publish": [Resp(200, {"id": "m2"})],
    })
    assert pub.publish(["https://x/1.jpg", "https://x/2.jpg"], "cap", ["a", "b"]) == "m2"
    creates = [c[2] for c in fake.calls if c[1] == "17841/media"]
    assert creates[0]["is_carousel_item"] == "true" and creates[0]["alt_text"] == "a"
    assert creates[2]["media_type"] == "CAROUSEL" and creates[2]["children"] == "k1,k2" and creates[2]["caption"] == "cap"


def test_alt_text_rejected_falls_back_to_posting_without_it(monkeypatch, pub):
    fake = install(monkeypatch, {
        "POST 17841/media": [graph_error(400, 100, "Invalid parameter"), Resp(200, {"id": "c1"})],
        "GET c1": [Resp(200, {"status_code": "FINISHED"})],
        "POST 17841/media_publish": [Resp(200, {"id": "m1"})],
    })
    assert pub.publish(["https://x/1.jpg"], "cap", ["alt"]) == "m1"
    first, second = [c[2] for c in fake.calls if c[1] == "17841/media"]
    assert "alt_text" in first and "alt_text" not in second
    assert pub._alt_text_ok is False


def test_transient_errors_are_retried_then_succeed(monkeypatch, pub):
    waits = []
    pub._sleep = waits.append
    fake = install(monkeypatch, {
        "POST 17841/media": [graph_error(500, 1), requests.ConnectionError("x"), graph_error(400, 4, "rate limit"), Resp(200, {"id": "c1"})],
        "GET c1": [Resp(200, {"status_code": "FINISHED"})],
        "POST 17841/media_publish": [Resp(200, {"id": "m1"})],
    })
    assert pub.publish(["https://x/1.jpg"], "cap") == "m1"
    assert waits == [2, 6, 15]
    assert fake.paths().count("POST 17841/media") == 4


def test_non_transient_error_is_not_retried_and_is_readable(monkeypatch, pub):
    fake = install(monkeypatch, {"POST 17841/media": [graph_error(400, 190, "Error validating access token", sub=463)]})
    with pytest.raises(PublishError) as e:
        pub.publish(["https://x/1.jpg"], "cap")
    assert "code 190" in str(e.value) and "subcode 463" in str(e.value) and "Error validating access token" in str(e.value)
    assert "TOKEN" not in str(e.value)
    assert fake.paths() == ["POST 17841/media"]


def test_media_publish_is_never_retried(monkeypatch, pub):
    fake = install(monkeypatch, {
        "POST 17841/media": [Resp(200, {"id": "c1"})],
        "GET c1": [Resp(200, {"status_code": "FINISHED"})],
        "POST 17841/media_publish": [graph_error(500, 2, "temporary")],
    })
    with pytest.raises(PublishError):
        pub.publish(["https://x/1.jpg"], "cap")
    assert fake.paths().count("POST 17841/media_publish") == 1  # a retry could double-post


def test_container_error_status_is_reported(monkeypatch, pub):
    install(monkeypatch, {
        "POST 17841/media": [Resp(200, {"id": "c1"})],
        "GET c1": [Resp(200, {"status_code": "ERROR"})],
    })
    with pytest.raises(PublishError, match="status ERROR"):
        pub.publish(["https://x/1.jpg"], "cap")


def test_discover_accounts_returns_page_token_and_ig_id(monkeypatch):
    fake = install(monkeypatch, {
        "GET oauth/access_token": [Resp(200, {"access_token": "LONG"})],
        "GET me/accounts": [Resp(200, {"data": [
            {"name": "No Instagram", "access_token": "T0"},
            {"name": "Battle of Trains", "access_token": "PAGETOKEN",
             "instagram_business_account": {"id": "17841", "username": "battleoftrains"}},
        ]})],
    })
    accounts = discover_accounts("APP", "SECRET", "SHORT")
    assert accounts == [dict(page="Battle of Trains", ig_user_id="17841", ig_username="battleoftrains", token="PAGETOKEN")]
    assert fake.calls[0][2]["fb_exchange_token"] == "SHORT"
    assert fake.calls[1][2]["access_token"] == "LONG"


def test_doctor_reports_each_check(monkeypatch, pub):
    install(monkeypatch, {
        "GET 17841": [Resp(200, {"username": "battleoftrains", "media_count": 12})],
        "GET debug_token": [Resp(200, {"data": {"is_valid": True, "expires_at": 0, "type": "PAGE",
                                               "scopes": ["instagram_basic", "instagram_content_publish"]}})],
        "GET 17841/content_publishing_limit": [Resp(200, {"data": [{"quota_usage": 1, "config": {"quota_total": 100}}]})],
    })
    monkeypatch.setattr(publish.requests, "get", lambda url, **kw: Resp(200, headers={"Content-Type": "image/jpeg"}))
    rows = {name: (status, detail) for name, status, detail in pub.check("https://cdn.example.com/ig/2026-12-14/slide_1.jpg", "APP", "SECRET")}
    assert rows["Instagram account"][0] == "OK" and "@battleoftrains" in rows["Instagram account"][1]
    assert rows["Access token"][0] == "OK" and "never expires" in rows["Access token"][1]
    assert rows["Publishing quota"] == ("OK", "1 of 100 API posts used in the last 24 hours")
    assert rows["Public image URL"][0] == "OK"


def test_doctor_flags_missing_permission_and_unreachable_url(monkeypatch, pub):
    install(monkeypatch, {
        "GET 17841": [Resp(200, {"username": "x"})],
        "GET debug_token": [Resp(200, {"data": {"is_valid": True, "expires_at": 0, "type": "USER", "scopes": ["instagram_basic"]}})],
        "GET 17841/content_publishing_limit": [Resp(200, {"data": [{"quota_usage": 0, "config": {"quota_total": 100}}]})],
    })
    monkeypatch.setattr(publish.requests, "get", lambda url, **kw: Resp(403))
    rows = {name: (status, detail) for name, status, detail in pub.check("https://cdn.example.com/s.jpg", "APP", "SECRET")}
    assert rows["Access token"][0] == "FAIL" and "instagram_content_publish" in rows["Access token"][1]
    assert rows["Public image URL"][0] == "FAIL" and "403" in rows["Public image URL"][1]


def test_doctor_skips_what_it_cannot_check(monkeypatch, pub):
    install(monkeypatch, {
        "GET 17841": [Resp(200, {"username": "x"})],
        "GET 17841/content_publishing_limit": [Resp(200, {"data": [{"quota_usage": 0, "config": {"quota_total": 100}}]})],
    })
    rows = {name: status for name, status, _ in pub.check(None)}
    assert rows["Access token"] == "SKIP" and rows["Public image URL"] == "SKIP"


def test_dotenv_roundtrip_keeps_other_lines_and_real_env_wins(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("# comment\nPUBLIC_BASE_URL=https://cdn.example.com\nIG_USER_ID=old\n")
    update_dotenv({"IG_USER_ID": "17841", "IG_ACCESS_TOKEN": "tok"}, env)
    text = env.read_text()
    assert "PUBLIC_BASE_URL=https://cdn.example.com" in text and "IG_USER_ID=old" not in text
    assert oct(env.stat().st_mode & 0o777) == "0o600"
    for k in ("IG_USER_ID", "IG_ACCESS_TOKEN", "PUBLIC_BASE_URL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("IG_ACCESS_TOKEN", "from-real-env")
    load_dotenv(env)
    assert os.environ["IG_USER_ID"] == "17841" and os.environ["IG_ACCESS_TOKEN"] == "from-real-env"
    monkeypatch.delenv("IG_USER_ID")
    monkeypatch.delenv("PUBLIC_BASE_URL")


def test_dry_run_sends_nothing(monkeypatch, tmp_path, capsys):
    from trumps import cli
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://cdn.example.com/ig")
    out = tmp_path / "output"
    day = out / "2026-12-14"
    day.mkdir(parents=True)
    (day / "caption.txt").write_text("cap #a #b")
    (day / "post.json").write_text(json.dumps({"files": ["slide_1.jpg", "slide_2.jpg"], "alt_texts": ["a", "b"], "title": "t"}))
    monkeypatch.setattr(publish.requests, "request", lambda *a, **k: pytest.fail("dry run must not call the Graph API"))
    monkeypatch.setattr(cli, "probe_url", lambda u: (True, f"{u} is public and served as JPEG"))
    assert cli._publish({"paths": {"output": out}}, day, dry_run=True) == ""
    text = capsys.readouterr().out
    assert "DRY RUN" in text and "carousel of 2" in text and "https://cdn.example.com/ig/2026-12-14/slide_2.jpg" in text
