from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, Optional

import yaml

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"   # git-ignored; holds IG_USER_ID, IG_ACCESS_TOKEN, PUBLIC_BASE_URL...


def load_dotenv(path: Optional[Path] = None) -> None:
    """Load KEY=VALUE lines from .env into the environment. Real environment variables always win."""
    path = Path(path) if path else ENV_FILE
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def update_dotenv(updates: Dict[str, str], path: Optional[Path] = None) -> Path:
    """Set/replace keys in .env (other lines are kept) and make the file readable only by you."""
    path = Path(path) if path else ENV_FILE
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    kept = [ln for ln in lines if ln.partition("=")[0].strip() not in updates]
    path.write_text("\n".join(kept + [f"{k}={v}" for k, v in updates.items()]) + "\n", encoding="utf-8")
    path.chmod(0o600)
    return path


def load_config(path: Optional[Path] = None) -> Dict[str, Any]:
    path = Path(path) if path else ROOT / "config.yaml"
    with open(path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    base = path.resolve().parent
    cfg["paths"] = {k: (base / v).resolve() for k, v in cfg["paths"].items()}
    return cfg
