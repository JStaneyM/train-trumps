"""Storage for the cloud job (Cloudflare container + R2).

Two buckets, on purpose:
  data bucket   PRIVATE  the train tables and pictures (licensed, must not be public) and the job's state
                         (history.json, per-day post.json/caption.txt)
  slides bucket PUBLIC   only the finished slide images, so Instagram can download them

Both are reached through the same small interface, so tests (and a local rehearsal) can use plain folders.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple


class StoreError(RuntimeError):
    pass


class DirStore:
    """A bucket that is just a folder. Used by the tests and for rehearsing the job on one machine."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _p(self, key: str) -> Path:
        return self.root / key

    def exists(self, key: str) -> bool:
        return self._p(key).is_file()

    def download(self, key: str, dest: Path) -> bool:
        """Copy the object to dest. Returns False when the key does not exist."""
        src = self._p(key)
        if not src.is_file():
            return False
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        return True

    def upload(self, src: Path, key: str, content_type: Optional[str] = None) -> None:
        dest = self._p(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)

    def delete(self, key: str) -> None:
        self._p(key).unlink(missing_ok=True)

    def sizes(self, prefix: str) -> Dict[str, int]:
        base = self._p(prefix)
        if not base.exists():
            return {}
        return {p.relative_to(self.root).as_posix(): p.stat().st_size for p in base.rglob("*") if p.is_file()}


class R2Store:
    """A Cloudflare R2 bucket, through its S3-compatible API."""

    def __init__(self, bucket: str, endpoint: str, access_key: str, secret_key: str):
        try:
            import boto3
            from botocore.config import Config
        except ImportError as e:  # pragma: no cover
            raise StoreError("boto3 is not installed (pip install -r requirements-cloud.txt)") from e
        kwargs = dict(signature_version="s3v4", retries={"max_attempts": 5, "mode": "standard"})
        try:  # newer boto3 adds checksum headers that R2 can reject; ask it not to unless required
            cfg = Config(request_checksum_calculation="when_required", response_checksum_validation="when_required", **kwargs)
        except TypeError:  # older boto3 does not know these options (and does not send the headers)
            cfg = Config(**kwargs)
        self.bucket = bucket
        self.client = boto3.client("s3", endpoint_url=endpoint, aws_access_key_id=access_key,
                                   aws_secret_access_key=secret_key, region_name="auto", config=cfg)

    def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return False
            raise StoreError(f"R2 {self.bucket}/{key}: {_why(e)}") from None

    def download(self, key: str, dest: Path) -> bool:
        from botocore.exceptions import ClientError
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".part")
        try:
            self.client.download_file(self.bucket, key, str(tmp))
        except ClientError as e:
            tmp.unlink(missing_ok=True)
            if e.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return False
            raise StoreError(f"R2 {self.bucket}/{key}: {_why(e)}") from None
        os.replace(tmp, dest)  # a half-downloaded file never looks complete
        return True

    def upload(self, src: Path, key: str, content_type: Optional[str] = None) -> None:
        from botocore.exceptions import ClientError
        extra = {"ContentType": content_type} if content_type else {}
        try:
            self.client.upload_file(str(src), self.bucket, key, ExtraArgs=extra)
        except ClientError as e:
            raise StoreError(f"R2 {self.bucket}/{key}: {_why(e)}") from None

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def sizes(self, prefix: str) -> Dict[str, int]:
        out: Dict[str, int] = {}
        token = None
        while True:
            args = dict(Bucket=self.bucket, Prefix=prefix)
            if token:
                args["ContinuationToken"] = token
            r = self.client.list_objects_v2(**args)
            out.update({o["Key"]: o["Size"] for o in r.get("Contents", [])})
            if not r.get("IsTruncated"):
                return out
            token = r["NextContinuationToken"]


def _why(e) -> str:
    err = e.response.get("Error", {})
    return f"{err.get('Code', 'error')}: {err.get('Message', '')}".strip()


def stores_from_env() -> Tuple[R2Store, R2Store]:
    """(private data store, public slides store) from the R2_* environment variables."""
    need = ["R2_ENDPOINT", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"]
    missing = [k for k in need if not os.environ.get(k)]
    if missing:
        raise StoreError("missing environment variable(s): " + ", ".join(missing))
    args = (os.environ["R2_ENDPOINT"], os.environ["R2_ACCESS_KEY_ID"], os.environ["R2_SECRET_ACCESS_KEY"])
    return (R2Store(os.environ.get("R2_DATA_BUCKET", "trumps-data"), *args),
            R2Store(os.environ.get("R2_SLIDES_BUCKET", "trumps-slides"), *args))


def enable_lazy_fetch(store, local_root: Path, prefix: str = "data") -> Callable[[], None]:
    """Make Pillow download a picture from the store the first time it is opened.

    The job knows the whole table but only opens the handful of pictures one post uses, so it never
    downloads the full ~5 GB. A path under local_root that is missing on disk is fetched from
    `<prefix>/<path relative to local_root>`. Returns a function that undoes the patch (for tests).
    """
    from PIL import Image

    root = Path(local_root).resolve()
    real_open = Image.open

    def open_with_fetch(fp, *args, **kwargs):
        if isinstance(fp, (str, os.PathLike)):
            p = Path(fp)
            try:
                rel = p.resolve().relative_to(root)
            except ValueError:
                rel = None
            if rel is not None and not p.exists():
                if not store.download(f"{prefix}/{rel.as_posix()}", p):
                    raise FileNotFoundError(f"picture not in the data bucket: {prefix}/{rel.as_posix()}")
        return real_open(fp, *args, **kwargs)

    Image.open = open_with_fetch

    def undo() -> None:
        Image.open = real_open

    return undo
