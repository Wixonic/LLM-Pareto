"""Name normalization and strict matching for OpenRouter and models.dev."""

from __future__ import annotations

import math
import re
import unicodedata
from pathlib import Path

from . import cache


# ---------------------------------------------------------------------------
# Generic normalization
# ---------------------------------------------------------------------------

def _ascii_lower(value) -> str:
    s = unicodedata.normalize("NFD", str(value))
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


def _or_norm(value) -> str:
    """Legacy OpenRouter normalization (tolerant punctuation)."""
    s = _ascii_lower(value)
    s = re.sub(r"[._]", "-", s)
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-")


_OR_DATE_SUFFIX = re.compile(
    r"-(?:20\d{2}\d{4}|20\d{2}-\d{1,2}(?:-\d{1,2})?|20\d{2})$")


def _strip_date(value: str) -> str:
    return _OR_DATE_SUFFIX.sub("", value)


def _or_norm_name(value) -> str:
    s = re.sub(r"^[^:]+:\s*", "", str(value))
    s = re.sub(r"\s*\([^)]*\)", "", s)
    s = s.replace("~", " ")
    # Keep version markers such as "A+" distinct from "A".
    s = s.replace("+", " plus ")
    return _or_norm(s)


# ---------------------------------------------------------------------------
# Saved manual matches and OpenRouter matcher (QuelleIA chart pricing)
# ---------------------------------------------------------------------------

def load_saved_openrouter_matches(path: Path) -> dict[str, str]:
    """Load manual QuelleIA -> OpenRouter matches from the local cache."""
    data = cache.read_json(Path(path))
    if isinstance(data, dict) and isinstance(data.get("matches"), dict):
        data = data["matches"]
    if not isinstance(data, dict):
        return {}
    return {
        str(qid): str(oid)
        for qid, oid in data.items()
        if isinstance(qid, str) and isinstance(oid, str)
        and qid and oid
    }


def save_openrouter_matches(path: Path,
                            matches: dict[str, str]) -> None:
    cache.write_json_atomic(Path(path), {
        "matches": dict(sorted(matches.items())),
    })


def build_openrouter_matcher(models: list[dict], aliases: dict[str, str]):
    by_full, by_slug, by_name = {}, {}, {}
    for m in models:
        mid = m.get("id") or ""
        if not mid or ":" in mid:          # :free, :batch, :tee
            continue
        slug = mid.split("/", 1)[1] if "/" in mid else mid
        for table, key in ((by_full, _or_norm(mid)),
                           (by_slug, _or_norm(slug))):
            for k in (key, _strip_date(key)):
                table.setdefault(k, mid)
        nm = _or_norm_name(m.get("name") or "")
        if nm:
            by_name.setdefault(nm, mid)

    def match(row) -> str | None:
        rid = row["id"]
        if rid in aliases:
            return aliases[rid]
        n = _or_norm(rid)
        id_hit = None
        for k in (n, _strip_date(n)):
            if k in by_full:
                id_hit = by_full[k]
                break
            if k in by_slug:
                id_hit = by_slug[k]
                break
        nm = _or_norm_name(row.get("name") or "")
        name_hit = by_name.get(nm) if nm else None
        # An exact display-name match wins over a slug collision such as
        # QuelleIA "Command A+" (id "command-a") vs OpenRouter "command-a".
        if name_hit is not None and name_hit != id_hit:
            return name_hit
        return id_hit

    return match


def build_modelsdev_index(md: dict, providers: set[str]) -> dict:
    out = {}
    for pid in providers:
        prov = md.get(pid)
        if not isinstance(prov, dict):
            continue
        by_id, by_canon_full, by_canon_tail = {}, {}, {}
        for mid, m in (prov.get("models") or {}).items():
            if not isinstance(m, dict):
                continue
            cost = m.get("cost") or {}
            if cost.get("input") is None or cost.get("output") is None:
                continue
            try:
                ci = float(cost["input"])
                co = float(cost["output"])
            except (TypeError, ValueError):
                continue
            if not (math.isfinite(ci) and math.isfinite(co)):
                continue
            cr = cost.get("cache_read")
            try:
                cr = float(cr) if cr is not None else ci
            except (TypeError, ValueError):
                cr = ci
            if not math.isfinite(cr):
                cr = ci
            cw = cost.get("cache_write")
            try:
                cw = float(cw) if cw is not None else None
            except (TypeError, ValueError):
                cw = None
            entry = {"provider": pid, "id": mid, "input": ci, "output": co,
                     "cache_read": cr, "cache_write": cw}
            if ":" not in mid:
                nid = _or_norm(mid)
                tail = _or_norm(mid.split("/", 1)[1] if "/" in mid else mid)
                for k in (nid, _strip_date(nid), tail, _strip_date(tail)):
                    by_id.setdefault(k, entry)
            canon = m.get("canonical_model_id")
            if canon:
                cf = _or_norm(canon)
                ctail = _or_norm(canon.split("/", 1)[1] if "/" in canon
                                 else canon)
                by_canon_full.setdefault(cf, entry)
                by_canon_tail.setdefault(ctail, entry)
                by_canon_tail.setdefault(_strip_date(ctail), entry)
        out[pid] = {"by_id": by_id, "by_canon_full": by_canon_full,
                    "by_canon_tail": by_canon_tail}
    return out


def match_modelsdev(row, or_id, md_index, editor_map):
    provs = editor_map.get(row.get("editor") or "")
    if not provs:
        return None
    rid = row["id"]
    n = _or_norm(rid)
    ns = _strip_date(n)
    or_keys_full = []
    or_keys_tail = []
    if or_id:
        or_keys_full.append(_or_norm(or_id))
        slug = or_id.split("/", 1)[1] if "/" in or_id else or_id
        or_keys_tail += [_or_norm(slug), _strip_date(_or_norm(slug))]
    for pid in provs:
        idx = md_index.get(pid)
        if not idx:
            continue
        for k in (n, ns):
            e = idx["by_id"].get(k)
            if e:
                return e
        for k in (n, ns):
            e = idx["by_canon_tail"].get(k)
            if e:
                return e
        for k in or_keys_full:
            e = idx["by_canon_full"].get(k)
            if e:
                return e
        for k in or_keys_tail:
            e = idx["by_canon_tail"].get(k)
            if e:
                return e
    return None
