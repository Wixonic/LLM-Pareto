"""QuelleIA CSV / edition data, Artificial Analysis model details and efforts."""

from __future__ import annotations

import json
import math
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import numpy as np
import pandas as pd

from . import cache
from .config import (
    CACHE_MAX_AGE,
    DEFAULT_RATE_EUR_PER_USD,
    EFFORT_ALIASES,
    GLOBAL_EFFORT_RANK,
    MONTHS_EN,
    NON_REASONING_EFFORTS,
)

QUOTED_IDS_URL = "https://quelleia.com/modeles/{id}.json"


def _parse_num(series: pd.Series) -> pd.Series:
    s = series.astype(str).str.strip().str.replace(",", ".", regex=False)
    s = s.where(~s.isin(["", "nan", "NaN", "None"]), other=None)
    return pd.to_numeric(s, errors="coerce")


def load_quelleia_rows(path: str | Path) -> pd.DataFrame:
    """Load modeles.csv into a normalized DataFrame (all statuses)."""
    df = pd.read_csv(path, sep=";", dtype=str, keep_default_na=False,
                     encoding="utf-8-sig")
    required = [
        "modele", "identifiant", "statut", "score_ia", "editeur",
        "prix_entree_eur_par_million_de_jetons",
        "prix_sortie_eur_par_million_de_jetons",
    ]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(
            f"Missing columns in {path}: {', '.join(missing)}")

    out = pd.DataFrame({
        "id": df["identifiant"].astype(str).str.strip(),
        "name": df["modele"].astype(str).str.strip(),
        "status": df["statut"].astype(str).str.strip(),
        "editor": df["editeur"].astype(str).str.strip(),
        "score": _parse_num(df["score_ia"]),
        "lo": _parse_num(df["marge_basse"]) if "marge_basse" in df
        else np.nan,
        "hi": _parse_num(df["marge_haute"]) if "marge_haute" in df
        else np.nan,
        "coverage": _parse_num(df["couverture_pourcent"])
        if "couverture_pourcent" in df else np.nan,
        "input_eur": _parse_num(
            df["prix_entree_eur_par_million_de_jetons"]),
        "output_eur": _parse_num(
            df["prix_sortie_eur_par_million_de_jetons"]),
    })
    return out.reset_index(drop=True)


def scored_rows(df: pd.DataFrame, statuts: list[str]) -> pd.DataFrame:
    sub = df[df["status"].isin(statuts) & df["score"].notna()].copy()
    return sub.reset_index(drop=True)


def edition_metadata(edition) -> dict:
    meta = {
        "date": None,
        "code": None,
        "rate_eur_per_usd": DEFAULT_RATE_EUR_PER_USD,
        "rate_date": None,
        "rate_source": None,
    }
    if not isinstance(edition, dict):
        return meta
    meta["date"] = edition.get("date")
    meta["code"] = edition.get("edition")
    change = ((edition.get("methode") or {}).get("change") or {})
    try:
        rate = float(change.get("rate_from_usd"))
        if math.isfinite(rate) and rate > 0:
            meta["rate_eur_per_usd"] = rate
    except (TypeError, ValueError):
        pass
    meta["rate_date"] = change.get("date")
    meta["rate_source"] = change.get("source")
    return meta


def format_date_en(iso_date) -> str | None:
    if not iso_date:
        return None
    try:
        d = datetime.strptime(str(iso_date)[:10], "%Y-%m-%d")
    except ValueError:
        return None
    return f"{MONTHS_EN[d.month - 1]} {d.day}, {d.year}"


# ---------------------------------------------------------------------------
# Fiches per model (cached raw JSON)
# ---------------------------------------------------------------------------

def _fetch_one_fiche(qid: str, url: str, timeout: float):
    raw = cache.http_get(url, timeout=timeout)
    obj = json.loads(raw.decode("utf-8"))
    return obj


def load_fiches(qids, cache_dir: Path, refresh: bool = False,
                max_age: float = CACHE_MAX_AGE, timeout: float = 25.0,
                max_workers: int = 12):
    """Load per-model QuelleIA JSON files, using the local cache.

    Returns (mapping qid -> JSON or None, list of (qid, error) tuples).
    """
    folder = Path(cache_dir) / "quelleia_models"
    folder.mkdir(parents=True, exist_ok=True)
    qids = list(dict.fromkeys(str(q) for q in qids if str(q)))
    results: dict[str, object] = {}
    to_fetch: list[tuple[str, Path, object]] = []
    errors: list[tuple[str, str]] = []
    now = time.time()

    for qid in qids:
        path = folder / f"{qid}.json"
        cached = cache.read_json(path) if path.exists() else None
        age = None
        if path.exists():
            try:
                age = now - path.stat().st_mtime
            except OSError:
                age = None
        if not refresh and cached is not None and age is not None \
                and age < max_age:
            results[qid] = cached
        else:
            to_fetch.append((qid, path, cached))

    if to_fetch:
        def work(item):
            qid, path, cached = item
            url = QUOTED_IDS_URL.format(id=quote(qid, safe=""))
            try:
                obj = _fetch_one_fiche(qid, url, timeout)
                cache.write_json_atomic(path, obj)
                return qid, obj, None
            except Exception as exc:
                if cached is not None:
                    return qid, cached, f"refresh failed, cached copy used ({exc})"
                return qid, None, str(exc)

        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [pool.submit(work, item) for item in to_fetch]
            for fut in as_completed(futures):
                qid, obj, err = fut.result()
                results[qid] = obj
                if err:
                    errors.append((qid, err))

    for qid in qids:
        results.setdefault(qid, None)
    return results, errors


# ---------------------------------------------------------------------------
# Artificial Analysis versions and effort selection
# ---------------------------------------------------------------------------

def aa_versions(fiche) -> list[dict]:
    if not isinstance(fiche, dict):
        return []
    aa = fiche.get("artificial_analysis")
    if not isinstance(aa, dict):
        return []
    versions = aa.get("versions")
    return [v for v in versions if isinstance(v, dict)] \
        if isinstance(versions, list) else []


def aa_releve(fiche) -> str | None:
    if not isinstance(fiche, dict):
        return None
    aa = fiche.get("artificial_analysis")
    if isinstance(aa, dict):
        return aa.get("releve")
    return None


def valid_cost(version: dict) -> bool:
    cost = version.get("cout_tache_usd")
    return isinstance(cost, (int, float)) and not isinstance(cost, bool) \
        and math.isfinite(cost) and cost >= 0


def version_effort(version: dict) -> str | None:
    """Canonical lowercase effort of an AA version (None if unqualified)."""
    raw = str(version.get("effort") or "").strip().lower()
    if not raw:
        return None
    if raw in EFFORT_ALIASES:
        return EFFORT_ALIASES[raw]
    if raw.startswith("non-reasoning") or raw.startswith("non-thinking"):
        return "non-reasoning"
    if raw.startswith("thinking "):
        return "reasoning"
    first = raw.split(",", 1)[0].strip()
    return EFFORT_ALIASES.get(first)


def is_reasoning_version(version: dict) -> bool:
    eff = version_effort(version)
    return eff not in NON_REASONING_EFFORTS


def select_global_max(versions: list[dict]) -> dict | None:
    """Highest explicit effort with a finite cost for the QuelleIA charts.

    Max > xHigh > High > Medium > Low > Minimal > Reasoning. Unqualified
    entries (e.g. Persistent) are only used when no explicit effort version
    has a cost.
    """
    eligible = [v for v in versions if valid_cost(v)]
    if not eligible:
        return None
    ranked = [
        v for v in eligible
        if version_effort(v) in GLOBAL_EFFORT_RANK
    ]
    if ranked:
        return max(ranked, key=lambda v: (
            GLOBAL_EFFORT_RANK[version_effort(v)],
            bool(v.get("defaut_api")),
            v.get("effort_rang") or 0,
        ))
    defaults = [v for v in eligible if v.get("defaut_api") is True]
    if defaults:
        return min(defaults, key=lambda v: v["cout_tache_usd"])
    reasoning = [v for v in eligible if is_reasoning_version(v)]
    if reasoning:
        return min(reasoning, key=lambda v: v["cout_tache_usd"])
    return eligible[0]


def aa_index(version: dict) -> float | None:
    value = version.get("indice")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def version_effort_label(version: dict) -> str:
    """Display label for the reasoning effort of an AA version."""
    raw = str(version.get("effort") or "").strip()
    if raw:
        return raw
    name = str(version.get("nom") or "").strip()
    if name.endswith(")") and "(" in name:
        suffix = name[name.rfind("(") + 1:-1].strip()
        if suffix:
            return suffix
    return "Unspecified"


def best_aa_version(versions: list[dict]) -> dict | None:
    """Version with the best AA index (ties: cheapest, then highest effort)."""
    eligible = [v for v in versions if valid_cost(v)]
    indexed = [v for v in eligible if aa_index(v) is not None]
    if indexed:
        return max(indexed, key=lambda v: (
            aa_index(v), -float(v["cout_tache_usd"]),
            GLOBAL_EFFORT_RANK.get(version_effort(v), 0),
            v.get("effort_rang") or 0,
        ))
    return select_global_max(versions)


def visible_versions(versions: list[dict]) -> list[dict]:
    """AA versions to display: unspecified-effort versions are dropped
    when the model also has specified-effort versions."""
    specified = [v for v in versions if version_effort(v) is not None]
    return specified if specified else list(versions)


def best_aa_index(versions: list[dict]) -> float | None:
    """Highest AA index among all versions of a model."""
    indices = [
        index for v in versions
        if (index := aa_index(v)) is not None
    ]
    return max(indices) if indices else None


class AaIndexReference:
    """Interpolates QuelleIA score and margins from observed AA indices.

    At an observed AA index, the score is the average of the models at that
    index and the margin combines the QuelleIA margins with the dispersion
    between those models. Between indices, values are linearly interpolated.
    """

    def __init__(self, records):
        grouped: dict[float, list[tuple[float, float, float]]] = {}
        observation_indices: list[float] = []
        observation_scores: list[float] = []
        for index, score, lo, hi in records:
            if not isinstance(index, (int, float)) or isinstance(index, bool):
                continue
            if not math.isfinite(index) or not math.isfinite(score):
                continue
            index = float(index)
            score = float(score)
            lo = float(lo) if isinstance(lo, (int, float)) \
                and math.isfinite(lo) else score
            hi = float(hi) if isinstance(hi, (int, float)) \
                and math.isfinite(hi) else score
            grouped.setdefault(index, []).append(
                (score, min(lo, score), max(hi, score)))
            observation_indices.append(index)
            observation_scores.append(score)
        self.observation_indices = np.array(observation_indices, dtype=float)
        self.observation_scores = np.array(observation_scores, dtype=float)
        indices = sorted(grouped)
        scores, lower_margins, upper_margins = [], [], []
        for index in indices:
            values = grouped[index]
            group_scores = np.array([value[0] for value in values], dtype=float)
            group_los = np.array([value[1] for value in values], dtype=float)
            group_his = np.array([value[2] for value in values], dtype=float)
            mean_score = float(group_scores.mean())
            spread = float(group_scores.std()) if len(values) > 1 else 0.0
            lower = float((group_scores - group_los).mean())
            upper = float((group_his - group_scores).mean())
            scores.append(mean_score)
            lower_margins.append(math.hypot(lower, spread))
            upper_margins.append(math.hypot(upper, spread))
        self.indices = np.array(indices, dtype=float)
        self.scores = np.array(scores, dtype=float)
        self.lower_margins = np.array(lower_margins, dtype=float)
        self.upper_margins = np.array(upper_margins, dtype=float)

    def lookup(self, index: float):
        if len(self.indices) == 0:
            return None
        score = float(np.interp(index, self.indices, self.scores))
        lower = float(np.interp(index, self.indices, self.lower_margins))
        upper = float(np.interp(index, self.indices, self.upper_margins))
        return score, score - lower, score + upper


def estimated_effort_points(versions: list[dict], selected: dict,
                            reference: AaIndexReference, *, parent_score: float,
                            parent_lo: float, parent_hi: float) -> list[dict]:
    """Other explicit efforts with a QuelleIA score looked up by AA index."""
    def parent_half_margin(value, center):
        if not isinstance(value, (int, float)) or not math.isfinite(value):
            return 0.0
        return max(0.0, abs(float(value) - center))

    parent_lower = parent_half_margin(parent_lo, parent_score)
    parent_upper = parent_half_margin(parent_hi, parent_score)
    points = []
    for version in versions:
        if version is selected:
            continue
        effort = version_effort(version)
        if effort is None or not valid_cost(version):
            continue
        index = aa_index(version)
        if index is None:
            continue
        looked = reference.lookup(index)
        if looked is None:
            continue
        score, lo, hi = looked
        # The estimate inherits the parent's QuelleIA uncertainty and the
        # index lookup margin (variance addition).
        lower = math.hypot(parent_lower, max(0.0, score - lo))
        upper = math.hypot(parent_upper, max(0.0, hi - score))
        raw_effort = version.get("effort")
        label = str(raw_effort).split(",", 1)[0].strip() \
            if raw_effort else effort
        rank = version.get("effort_rang")
        points.append({
            "effort": effort,
            "label": label,
            "cost": float(version["cout_tache_usd"]),
            "score": float(score),
            "lo": float(score - lower),
            "hi": float(score + upper),
            "rank": rank if isinstance(rank, (int, float)) else 0,
        })
    points.sort(key=lambda p: (p["cost"], p["rank"], p["effort"]))
    return points


def best_score_version(versions: list[dict],
                       reference: AaIndexReference) -> dict | None:
    """Version with the best estimated QuelleIA score (lookup by AA index).

    Ties go to the cheapest version. Falls back to the best-AA-index
    version when no version has both a cost and an AA index.
    """
    scored = []
    for version in versions:
        if not valid_cost(version):
            continue
        index = aa_index(version)
        if index is None:
            continue
        looked = reference.lookup(index) if reference is not None else None
        if looked is not None:
            scored.append((looked[0], version))
    if scored:
        return max(scored, key=lambda item: (
            item[0], -float(item[1]["cout_tache_usd"]),
            aa_index(item[1]),
        ))[1]
    return best_aa_version(versions)


def linear_trend(points: list[tuple[float, float]]) -> tuple[float, float] | None:
    """Least-squares line through (x, y) observations."""
    if len(points) < 2:
        return None
    xs = np.array([p[0] for p in points], dtype=float)
    ys = np.array([p[1] for p in points], dtype=float)
    slope, intercept = np.polyfit(xs, ys, 1)
    return float(slope), float(intercept)
