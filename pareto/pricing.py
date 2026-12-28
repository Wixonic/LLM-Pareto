"""Blended prices, OpenRouter :floor endpoints and cost estimates."""

from __future__ import annotations

import json
import math
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote

from . import cache
from .config import CACHE_MAX_AGE, URL_OPENROUTER_ENDPOINTS
from .matching import match_modelsdev


def parse_mix(text: str):
    parts = [p.strip() for p in text.replace(" ", "").split(":")]
    if len(parts) != 3:
        raise ValueError(
            "PRICE_MIX expects cache:input:output (e.g. 7:2:1)")
    raw = []
    for part in parts:
        try:
            value = float(part.replace(",", "."))
        except ValueError:
            raise ValueError(f"PRICE_MIX: invalid value '{part}'")
        if not math.isfinite(value) or value < 0:
            raise ValueError("PRICE_MIX: weights must be positive or zero")
        raw.append(value)
    total = sum(raw)
    if total <= 0:
        raise ValueError("PRICE_MIX: weight sum must be > 0")
    weights = tuple(v / total for v in raw)
    label = ":".join(f"{v:g}" for v in raw)
    return weights, label


def blend_price(cache_read: float, inp: float, out: float,
                weights: tuple[float, float, float]) -> float:
    wc, wi, wo = weights
    return wc * cache_read + wi * inp + wo * out


def _usd_per_mtok(value):
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return f * 1_000_000.0


def _fetch_openrouter_endpoints(or_id: str) -> list[dict]:
    url = URL_OPENROUTER_ENDPOINTS.format(id=quote(or_id, safe="/._~-"))
    try:
        raw = cache.http_get(url, timeout=30.0)
    except HTTPError as exc:
        if exc.code == 404:
            return []
        raise
    payload = json.loads(raw.decode("utf-8"))
    endpoints = []
    for e in (payload.get("data") or {}).get("endpoints") or []:
        pricing = e.get("pricing") or {}
        status = e.get("status")
        try:
            status = int(status) if status is not None else None
        except (TypeError, ValueError):
            status = None
        tier = e.get("service_tier") or "standard"
        endpoints.append({
            "provider": e.get("provider_name"),
            "tier": str(tier).lower(),
            "quantization": e.get("quantization"),
            "status": status,
            "prompt": _usd_per_mtok(pricing.get("prompt")),
            "completion": _usd_per_mtok(pricing.get("completion")),
            "cache_read": _usd_per_mtok(pricing.get("input_cache_read")),
            "cache_write": _usd_per_mtok(pricing.get("input_cache_write")),
        })
    return endpoints


def _fetch_openrouter_endpoints_retry(or_id: str) -> list[dict]:
    last_exc = None
    for attempt in range(3):
        try:
            return _fetch_openrouter_endpoints(or_id)
        except Exception as exc:
            last_exc = exc
            time.sleep(0.6 * (attempt + 1))
    raise last_exc


def load_openrouter_endpoints(or_ids, cache_path: Path, refresh: bool,
                              max_age: float = CACHE_MAX_AGE):
    """Load / refresh OpenRouter endpoints for the requested model ids.

    Returns (endpoints_by_id, errors).
    """
    existing = cache.read_json(cache_path)
    models_cache = existing.get("models") if isinstance(existing, dict) else {}
    if not isinstance(models_cache, dict):
        models_cache = {}

    now = time.time()
    to_fetch = []
    for or_id in sorted(set(or_ids)):
        entry = models_cache.get(or_id)
        ok = isinstance(entry, dict) and isinstance(entry.get("endpoints"), list)
        fetched_at = 0.0
        if ok:
            try:
                fetched_at = float(entry.get("fetched_at") or 0.0)
            except (TypeError, ValueError):
                fetched_at = 0.0
        if refresh or not ok or (now - fetched_at) >= max_age:
            to_fetch.append(or_id)

    errors = []
    if to_fetch:
        print(f"Fetching OpenRouter endpoints ({len(to_fetch)} models)...",
              flush=True)
        changed = False
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = {pool.submit(_fetch_openrouter_endpoints_retry, oid): oid
                       for oid in to_fetch}
            for fut in as_completed(futures):
                oid = futures[fut]
                try:
                    eps = fut.result()
                    models_cache[oid] = {"fetched_at": time.time(),
                                         "endpoints": eps}
                    changed = True
                except Exception as exc:
                    errors.append((oid, str(exc)))
                    if oid not in models_cache:
                        models_cache[oid] = {"fetched_at": 0.0,
                                             "endpoints": []}
        if changed:
            cache.write_json_atomic(cache_path, {"models": models_cache})

    endpoints_by_id = {}
    for oid in set(or_ids):
        entry = models_cache.get(oid)
        endpoints = entry.get("endpoints") if isinstance(entry, dict) else []
        endpoints_by_id[oid] = endpoints if isinstance(endpoints, list) else []
    return endpoints_by_id, errors


def _endpoint_blend(ep: dict, weights) -> float | None:
    if ep.get("status") != 0:
        return None
    if (ep.get("tier") or "standard") not in ("standard", "flex"):
        return None
    prompt = ep.get("prompt")
    completion = ep.get("completion")
    if prompt is None or completion is None \
            or not (math.isfinite(prompt) and math.isfinite(completion)):
        return None
    if prompt < 0 or completion < 0:
        return None
    cache_read = ep.get("cache_read")
    if cache_read is None or not math.isfinite(cache_read) or cache_read < 0:
        cache_read = prompt
    return blend_price(cache_read, prompt, completion, weights)


def openrouter_floor(endpoints: list[dict], weights):
    """Cheapest active standard/flex endpoint blended price."""
    best = None
    best_ep = None
    for ep in endpoints:
        value = _endpoint_blend(ep, weights)
        if value is not None and (best is None or value < best):
            best = value
            best_ep = ep
    return best, best_ep


def official_blended_price(row, or_id, md_index, editor_map, weights,
                           rate_eur_per_usd: float):
    """Official list-price baseline: models.dev, else QuelleIA CSV fallback."""
    entry = match_modelsdev(row, or_id, md_index, editor_map)
    if entry is not None:
        return blend_price(entry["cache_read"], entry["input"],
                           entry["output"], weights), "models.dev"
    pin = row.get("input_eur")
    pout = row.get("output_eur")
    if pin is not None and pout is not None \
            and math.isfinite(pin) and math.isfinite(pout) \
            and pin >= 0 and pout >= 0:
        pin_usd = pin / rate_eur_per_usd
        pout_usd = pout / rate_eur_per_usd
        return blend_price(pin_usd, pin_usd, pout_usd, weights), \
            "QuelleIA CSV"
    return None, None


def estimated_cost(aa_cost: float, official_price: float | None,
                   floor_price: float | None) -> float | None:
    """AA task cost scaled by OpenRouter :floor / official blended price."""
    if floor_price is None or not math.isfinite(floor_price) or floor_price < 0:
        return None
    if aa_cost == 0:
        if floor_price > 0 and official_price is not None \
                and math.isfinite(official_price) and official_price > 0:
            return None
        return 0.0
    if official_price is None or not math.isfinite(official_price) \
            or official_price <= 0:
        return None
    return aa_cost * floor_price / official_price
