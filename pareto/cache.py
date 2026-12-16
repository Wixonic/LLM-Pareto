"""HTTP helpers and local JSON cache."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import Request, urlopen

from .config import CACHE_MAX_AGE


def http_get(url: str, timeout: float = 30.0) -> bytes:
    req = Request(url, headers={
        "User-Agent": "QuelleIA-Pareto/2.0 (+https://quelleia.com)",
        "Accept": "application/json,*/*",
    })
    with urlopen(req, timeout=timeout) as resp:
        return resp.read()


def read_json(path: Path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def write_json_atomic(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(
        dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load_cached_json(url: str, path: Path, max_age: float = CACHE_MAX_AGE,
                     refresh: bool = False, timeout: float = 30.0,
                     label: str | None = None):
    """Load JSON from cache, refreshing it when stale or requested.

    On a network error an existing cached copy is reused with a warning.
    """
    cached = None
    age = None
    if path.exists():
        cached = read_json(path)
        try:
            age = time.time() - path.stat().st_mtime
        except OSError:
            age = None
    if not refresh and cached is not None and age is not None \
            and age < max_age:
        return cached
    try:
        obj = json.loads(http_get(url, timeout=timeout).decode("utf-8"))
        write_json_atomic(path, obj)
        return obj
    except Exception as exc:
        if cached is not None:
            name = label or url
            print(f"! Could not refresh {name}: {exc} — using cached copy.",
                  file=sys.stderr)
            return cached
        name = label or url
        raise RuntimeError(f"Could not fetch {name}: {exc}") from exc
