"""Instagram Graph API publisher (Instagram Business/Creator account linked to a Facebook Page required).

Flow (single image):  POST /{ig-user}/media  ->  POST /{ig-user}/media_publish
Flow (carousel):      one child container per image, then a CAROUSEL container.

The API fetches images itself, so each image must be reachable at a public URL:
PUBLIC_BASE_URL + "/" + <path of the image relative to the output folder>.
Only JPEG is accepted, which is why the pipeline saves JPEGs.

NOT yet exercised against a live account - run `python -m trumps doctor` and try a throwaway account first.
"""
from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import requests

GRAPH = "https://graph.facebook.com/v21.0"
TRANSIENT_CODES = {1, 2, 4, 17, 32, 341, 613}   # "unknown", "temporarily unavailable" and rate-limit errors
RETRY_DELAYS = (2, 6, 15)                      # seconds to wait before each retry
REQUIRED_SCOPES = ("instagram_basic", "instagram_content_publish")


class PublishError(RuntimeError):
    def __init__(self, message: str, status: Optional[int] = None, code: Optional[int] = None):
        super().__init__(message)
        self.status, self.code = status, code


def _error_info(r) -> Tuple[str, Optional[int]]:
    """(readable text, Graph error code) for a failed response. Never includes the request, so no tokens leak."""
    try:
        err = r.json().get("error") or {}
    except ValueError:
        err = {}
    if not err:
        return f"HTTP {r.status_code}: {r.text[:300]}", None
    sub = f", subcode {err['error_subcode']}" if err.get("error_subcode") else ""
    hint = err.get("error_user_msg")
    return (f"HTTP {r.status_code} (code {err.get('code')}{sub}): {err.get('message', '')}"
            + (f" - {hint}" if hint else "")), err.get("code")


def graph_call(method: str, path: str, params: Dict[str, Any], retry: bool = True,
               sleep: Callable[[float], None] = time.sleep) -> dict:
    """One Graph API call. Transient failures (network, 5xx, rate limits) are retried with a growing wait."""
    delays = (0,) + (RETRY_DELAYS if retry else ())
    for i, delay in enumerate(delays):
        last = i == len(delays) - 1
        if delay:
            sleep(delay)
        try:
            r = requests.request(method, f"{GRAPH}/{path}", params=params if method == "GET" else None,
                                 data=params if method == "POST" else None, timeout=60)
        except (requests.ConnectionError, requests.Timeout) as e:
            if last:
                raise PublishError(f"{method} {path}: network error ({type(e).__name__})") from None
            continue
        if r.ok:
            return r.json()
        text, code = _error_info(r)
        if (r.status_code >= 500 or code in TRANSIENT_CODES) and not last:
            continue
        raise PublishError(f"{method} {path} failed: {text}", r.status_code, code)
    raise AssertionError("unreachable")


def discover_accounts(app_id: str, app_secret: str, user_token: str) -> List[dict]:
    """Exchange a short-lived user token (from the Graph API Explorer) and list every Page that has an Instagram
    professional account, with the Page token to publish with. A Page token obtained from a long-lived user token
    should not expire (per Meta's docs - `doctor` shows the real expiry if you set IG_APP_ID / IG_APP_SECRET)."""
    long_lived = graph_call("GET", "oauth/access_token", dict(
        grant_type="fb_exchange_token", client_id=app_id, client_secret=app_secret, fb_exchange_token=user_token))["access_token"]
    pages = graph_call("GET", "me/accounts", dict(
        fields="name,access_token,instagram_business_account{id,username}", limit=100, access_token=long_lived))["data"]
    return [dict(page=p["name"], ig_user_id=p["instagram_business_account"]["id"],
                 ig_username=p["instagram_business_account"].get("username", ""), token=p["access_token"])
            for p in pages if p.get("instagram_business_account")]


def probe_url(url: str) -> Tuple[bool, str]:
    """Can Instagram fetch this? Public, HTTP 200 and served as JPEG."""
    try:
        r = requests.get(url, stream=True, timeout=20)
    except requests.RequestException as e:
        return False, f"{url} not reachable ({type(e).__name__})"
    try:
        ctype = r.headers.get("Content-Type", "")
        if r.status_code != 200:
            return False, f"{url} returned HTTP {r.status_code}"
        if "image/jpeg" not in ctype:
            return False, f"{url} is served as '{ctype}', Instagram needs image/jpeg"
        return True, f"{url} is public and served as JPEG" + ("" if url.startswith("https://") else " (use https:// if you can)")
    finally:
        r.close()


class InstagramPublisher:
    def __init__(self, ig_user_id: str, token: str, public_base_url: str, sleep: Callable[[float], None] = time.sleep):
        self.user, self.token = ig_user_id, token
        self.base = public_base_url.rstrip("/")
        self._sleep = sleep
        self._alt_text_ok = True

    @classmethod
    def from_env(cls) -> "InstagramPublisher":
        need = ("IG_USER_ID", "IG_ACCESS_TOKEN", "PUBLIC_BASE_URL")
        missing = [k for k in need if not os.environ.get(k)]
        if missing:
            raise PublishError("missing environment variable(s): " + ", ".join(missing))
        return cls(os.environ["IG_USER_ID"], os.environ["IG_ACCESS_TOKEN"], os.environ["PUBLIC_BASE_URL"])

    def url_for(self, relative_path: str) -> str:
        return f"{self.base}/{relative_path.lstrip('/')}"

    def _call(self, method: str, path: str, retry: bool = True, token: Optional[str] = None, **params) -> dict:
        params["access_token"] = token or self.token
        return graph_call(method, path, params, retry, self._sleep)

    def _wait_ready(self, container_id: str, timeout: int = 120) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            status = self._call("GET", container_id, fields="status_code").get("status_code")
            if status == "FINISHED":
                return
            if status in ("ERROR", "EXPIRED"):
                raise PublishError(f"container {container_id} status {status}")
            self._sleep(3)
        raise PublishError(f"container {container_id} not ready after {timeout}s")

    def _create_image(self, alt: Optional[str] = None, **params) -> str:
        """Create an image container, with alt text when possible. If Instagram rejects the alt_text parameter
        (invalid-parameter error), post without it rather than not at all."""
        if alt and self._alt_text_ok:
            try:
                return self._call("POST", f"{self.user}/media", alt_text=alt[:1000], **params)["id"]
            except PublishError as e:
                if e.code != 100:
                    raise
                self._alt_text_ok = False
        return self._call("POST", f"{self.user}/media", **params)["id"]

    def publish(self, image_urls: List[str], caption: str, alt_texts: Optional[Sequence[str]] = None) -> str:
        alts = list(alt_texts or []) + [None] * len(image_urls)
        if len(image_urls) == 1:
            cid = self._create_image(alts[0], image_url=image_urls[0], caption=caption)
        else:
            children = []
            for url, alt in zip(image_urls, alts):
                child = self._create_image(alt, image_url=url, is_carousel_item="true")
                self._wait_ready(child)
                children.append(child)
            cid = self._call("POST", f"{self.user}/media", media_type="CAROUSEL",
                             children=",".join(children), caption=caption)["id"]
        self._wait_ready(cid)
        # Never retried: a lost reply followed by a second publish call must not risk a duplicate post.
        return self._call("POST", f"{self.user}/media_publish", retry=False, creation_id=cid)["id"]

    # --- `doctor` ------------------------------------------------------------------------------
    def check(self, sample_url: Optional[str] = None, app_id: str = "", app_secret: str = "") -> List[Tuple[str, str, str]]:
        """Read-only setup check. Returns (name, 'OK' | 'FAIL' | 'SKIP', detail) rows. Posts nothing."""
        rows: List[Tuple[str, str, str]] = []

        def attempt(name: str, fn: Callable[[], Tuple[str, str]]) -> None:
            try:
                status, detail = fn()
                rows.append((name, status, detail))
            except PublishError as e:
                rows.append((name, "FAIL", str(e)))

        def account():
            d = self._call("GET", self.user, fields="username,media_count")
            return "OK", f"@{d.get('username', '?')} ({d.get('media_count', '?')} posts)"

        def token():
            if not (app_id and app_secret):
                return "SKIP", "set IG_APP_ID and IG_APP_SECRET to see the token's type, expiry and permissions"
            d = graph_call("GET", "debug_token", dict(input_token=self.token, access_token=f"{app_id}|{app_secret}"))["data"]
            if not d.get("is_valid"):
                return "FAIL", "token is not valid (expired or revoked) - generate a new one with `python -m trumps ig-token`"
            exp = d.get("expires_at") or 0
            when = "never expires" if exp == 0 else "expires " + datetime.fromtimestamp(exp, timezone.utc).strftime("%Y-%m-%d")
            missing = [s for s in REQUIRED_SCOPES if s not in d.get("scopes", [])]
            if missing:
                return "FAIL", f"{d.get('type', 'token')}, {when}, but missing permission(s): {', '.join(missing)}"
            return "OK", f"{d.get('type', 'token')}, {when}, publishing permission present"

        def quota():
            d = self._call("GET", f"{self.user}/content_publishing_limit", fields="quota_usage,config")["data"][0]
            total = (d.get("config") or {}).get("quota_total", "?")
            return "OK", f"{d.get('quota_usage', '?')} of {total} API posts used in the last 24 hours"

        def url():
            if not sample_url:
                return "SKIP", "no generated slide yet - run `python -m trumps preview` first"
            ok, detail = probe_url(sample_url)
            return ("OK" if ok else "FAIL"), detail

        attempt("Instagram account", account)
        attempt("Access token", token)
        attempt("Publishing quota", quota)
        attempt("Public image URL", url)
        return rows
