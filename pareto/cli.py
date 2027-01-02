"""Command-line orchestration for the Pareto and QuelleIA/AA charts."""

from __future__ import annotations

import math
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from . import cache
from .charts import draw_aa_chart, draw_global_chart
from .config import (
    CSV_PATH,
    DEFAULT_CACHE,
    FIGSIZE,
    OFFICIAL_PROVIDERS,
    OPENROUTER_MATCHES_PATH,
    OUTPUT_HTML,
    OUTPUT_SVG,
    PNG_WIDTH,
    PRICE_MIX,
    PROMPT_FOR_UNMATCHED_MODELS,
    QUELLEIA_STATUSES,
    REFRESH_REMOTE_DATA,
    URL_EDITION,
    URL_MODELSDEV,
    URL_OPENROUTER_MODELS,
    VERBOSE,
    Y_MIN,
)
from .interactive import (
    QUIT,
    candidate_models,
    prompt_openrouter_match,
)
from .matching import (
    build_modelsdev_index,
    build_openrouter_matcher,
    load_saved_openrouter_matches,
    save_openrouter_matches,
)
from .pricing import (
    estimated_cost,
    load_openrouter_endpoints,
    official_blended_price,
    openrouter_floor,
    parse_mix,
)
from .quelleia import (
    AaIndexReference,
    aa_index,
    aa_versions,
    edition_metadata,
    estimated_effort_points,
    format_date_en,
    linear_trend,
    load_fiches,
    load_quelleia_rows,
    scored_rows,
    select_global_max,
    version_effort,
    version_effort_label,
    visible_versions,
)
from .site import write_site


def _output_names(out_svg: Path) -> tuple[Path, Path, Path]:
    base = out_svg.with_suffix("")
    return (out_svg, Path(str(base) + ".router.svg"),
            Path(str(base) + ".aa.svg"))


def _display_name(row, version) -> str:
    if version_effort(version) is None:
        return str(row["name"])
    return f"{row['name']} ({version_effort_label(version)})"


def _zero_cost_with_listed_price(row, version) -> bool:
    if float(version["cout_tache_usd"]) > 0:
        return False
    listed = [row.get("input_eur"), row.get("output_eur")]
    return any(
        p is not None and math.isfinite(p) and p > 0 for p in listed)


def _variant_id(model_id: str, version, slot: int) -> str:
    effort = version_effort(version) or "unspecified"
    return f"{model_id}@{effort}[{slot}]"


OFFICIAL_COLUMNS = [
    "id", "name", "x", "y", "lo", "hi", "status", "coverage",
    "estimated_score",
]
ROUTER_COLUMNS = OFFICIAL_COLUMNS + [
    "effort", "provider", "quantization", "official_price", "router_price",
    "price_ratio",
]


def _build_official_frame(global_records) -> pd.DataFrame:
    rows = []
    for record in global_records:
        row = record["row"]
        rows.append({
            "id": row["id"], "name": record["name"],
            "x": record["cost"], "y": row["score"],
            "lo": row["lo"], "hi": row["hi"],
            "status": row["status"], "coverage": row["coverage"],
            "estimated_score": False,
        })
    return pd.DataFrame(rows, columns=OFFICIAL_COLUMNS)


def _build_router_frame(global_records, endpoints_by_id, md_index, weights,
                        rate_eur_per_usd):
    rows = []
    skips = []
    routed_models = set()
    for record in global_records:
        row = record["row"]
        model_id = str(row["id"])
        or_id = record["or_id"]
        if not or_id:
            skips.append((model_id, "no OpenRouter model match"))
            continue
        official_price, _ = official_blended_price(
            row, or_id, md_index, OFFICIAL_PROVIDERS, weights,
            rate_eur_per_usd)
        router_price, endpoint = openrouter_floor(
            endpoints_by_id.get(or_id, []), weights)
        if router_price is None or endpoint is None:
            skips.append((model_id,
                          "no active standard/flex OpenRouter endpoint"))
            continue
        if official_price is None or not math.isfinite(official_price) \
                or official_price <= 0:
            skips.append((model_id, "no official base price"))
            continue
        price_ratio = router_price / official_price
        provider = str(endpoint.get("provider") or "").strip() or None
        quantization = str(endpoint.get("quantization") or "").strip() \
            or "unknown"
        before = len(rows)

        def add_point(point_id, name, aa_cost, score, lo, hi, effort,
                      estimated_score):
            cost = estimated_cost(aa_cost, official_price, router_price)
            if cost is None:
                return
            rows.append({
                "id": point_id, "name": name, "x": cost,
                "y": score, "lo": lo, "hi": hi,
                "status": row["status"], "coverage": row["coverage"],
                "estimated_score": estimated_score,
                "effort": effort, "provider": provider,
                "quantization": quantization,
                "official_price": official_price,
                "router_price": router_price,
                "price_ratio": price_ratio,
            })

        add_point(
            str(row["id"]), record["name"], record["cost"],
            row["score"], row["lo"], row["hi"],
            version_effort_label(record["version"]), False)
        used_ids = {str(row["id"])}
        for point in record["efforts"]:
            effort_id = f"{row['id']}@{point['effort']}"
            suffix = 2
            while effort_id in used_ids:
                effort_id = f"{row['id']}@{point['effort']}#{suffix}"
                suffix += 1
            used_ids.add(effort_id)
            add_point(
                effort_id, f"{row['name']} ({point['label']})",
                point["cost"], point["score"], point["lo"], point["hi"],
                point["label"], True)
        if len(rows) == before:
            skips.append((model_id, "no usable cost estimate"))
            continue
        routed_models.add(model_id)
    return pd.DataFrame(rows, columns=ROUTER_COLUMNS), skips, routed_models


def main():
    chart_args = SimpleNamespace(
        figsize=FIGSIZE, png_width=PNG_WIDTH, y_min=max(0.0, Y_MIN))

    try:
        weights, mix_label = parse_mix(PRICE_MIX)
    except ValueError as exc:
        sys.exit(str(exc))

    csv_path = CSV_PATH
    if not csv_path.exists():
        sys.exit(f"CSV file not found: {CSV_PATH} "
                 f"(run ./run.sh to download it).")

    out_official, out_router, out_aa = _output_names(OUTPUT_SVG)
    cache_dir = DEFAULT_CACHE
    cache_dir.mkdir(parents=True, exist_ok=True)

    try:
        df_all = load_quelleia_rows(csv_path)
    except ValueError as exc:
        sys.exit(str(exc))
    df = scored_rows(df_all, QUELLEIA_STATUSES)
    if df.empty:
        sys.exit("No usable QuelleIA data (status + score).")

    # --- Edition metadata ----------------------------------------------------
    edition = None
    try:
        edition = cache.load_cached_json(
            URL_EDITION, cache_dir / "quelleia_edition.json",
            refresh=REFRESH_REMOTE_DATA, timeout=60.0,
            label="QuelleIA edition")
    except Exception as exc:
        print(f"! QuelleIA edition unavailable: {exc}", file=sys.stderr)
    meta = edition_metadata(edition)
    edition_date = format_date_en(meta["date"])
    if edition_date:
        score_date = edition_date
    else:
        stamp = datetime.fromtimestamp(csv_path.stat().st_mtime)
        score_date = format_date_en(stamp.strftime("%Y-%m-%d"))
        print("! QuelleIA edition date unavailable — using CSV local date.",
              file=sys.stderr)
    prices_date = format_date_en(datetime.now().strftime("%Y-%m-%d"))
    print(f"QuelleIA edition: {score_date}; prices: {prices_date}")

    # --- External sources ----------------------------------------------------
    or_models = None
    try:
        payload = cache.load_cached_json(
            URL_OPENROUTER_MODELS, cache_dir / "openrouter_models.json",
            refresh=REFRESH_REMOTE_DATA, label="OpenRouter models")
        if isinstance(payload, dict) and isinstance(payload.get("data"), list):
            or_models = payload["data"]
    except Exception as exc:
        print(f"! OpenRouter models unavailable: {exc}", file=sys.stderr)

    md = None
    try:
        md = cache.load_cached_json(
            URL_MODELSDEV, cache_dir / "modelsdev.json",
            refresh=REFRESH_REMOTE_DATA, timeout=60.0, label="models.dev")
    except Exception as exc:
        print(f"! models.dev unavailable: {exc}", file=sys.stderr)

    candidate_or = candidate_models(or_models)
    valid_or_ids = {str(m["id"]) for m in candidate_or}
    matches_path = OPENROUTER_MATCHES_PATH
    legacy_matches_path = cache_dir / "openrouter_matches.json"
    if not matches_path.exists() and legacy_matches_path.exists():
        legacy_matches = load_saved_openrouter_matches(legacy_matches_path)
        if legacy_matches:
            save_openrouter_matches(matches_path, legacy_matches)
            print(f"Migrated OpenRouter matches to {matches_path.name}.")
    saved_matches = load_saved_openrouter_matches(matches_path)
    aliases = {}
    for qid, oid in saved_matches.items():
        if oid in valid_or_ids:
            aliases[qid] = oid
        else:
            print(f"! Ignoring stale OpenRouter match {qid} -> {oid} "
                  f"(model not listed).", file=sys.stderr)
    or_matcher = build_openrouter_matcher(or_models, aliases) \
        if isinstance(or_models, list) else None
    providers_needed = {p for ps in OFFICIAL_PROVIDERS.values() for p in ps}
    md_index = build_modelsdev_index(md, providers_needed) \
        if isinstance(md, dict) else {}
    or_by_id = {}
    if or_matcher:
        for row in df_all.to_dict("records"):
            hit = or_matcher(row)
            if hit:
                or_by_id[str(row["id"])] = hit

    # --- QuelleIA model details (AA versions) --------------------------------
    fiches, fiche_errors = load_fiches(
        list(df["id"]), cache_dir, refresh=REFRESH_REMOTE_DATA)
    if fiche_errors:
        print(f"! {len(fiche_errors)} QuelleIA detail(s) unavailable or not "
              f"refreshed (cached copies used when possible).",
              file=sys.stderr)
        if VERBOSE:
            for qid, err in fiche_errors[:30]:
                print(f"  {qid}: {err}")

    # --- AA index -> QuelleIA score reference --------------------------------
    reference_records = []
    for row in df.to_dict("records"):
        versions = visible_versions(aa_versions(fiches.get(str(row["id"]))))
        ref_version = select_global_max(versions)
        if ref_version is None:
            continue
        index = aa_index(ref_version)
        if index is None:
            continue
        reference_records.append(
            (index, row["score"], row["lo"], row["hi"]))
    index_reference = AaIndexReference(reference_records)

    # --- Global charts and variant data --------------------------------------
    global_records = []
    aa_rows = []
    for row in df.to_dict("records"):
        model_id = str(row["id"])
        versions = visible_versions(aa_versions(fiches.get(model_id)))
        selected = select_global_max(versions)
        if selected is not None:
            index = aa_index(selected)
            if index is not None:
                aa_rows.append({
                    "id": _variant_id(model_id, selected,
                                      versions.index(selected)),
                    "index": index,
                    "name": _display_name(row, selected),
                    "score": row["score"],
                    "lo": row["lo"], "hi": row["hi"],
                    "status": row["status"], "coverage": row["coverage"],
                })
            if _zero_cost_with_listed_price(row, selected):
                print(f"! Skipping {model_id} ({row['name']}): "
                      f"Artificial Analysis cost is $0 but its listed "
                      f"price is positive.", file=sys.stderr)
        if selected is None:
            continue
        cost = float(selected["cout_tache_usd"])
        if _zero_cost_with_listed_price(row, selected):
            continue
        global_records.append({
            "row": row,
            "version": selected,
            "name": _display_name(row, selected),
            "cost": cost,
            "or_id": or_by_id.get(model_id),
            "efforts": estimated_effort_points(
                versions, selected, index_reference,
                parent_score=float(row["score"]),
                parent_lo=float(row["lo"]), parent_hi=float(row["hi"])),
        })

    # --- Interactive resolution of unmatched OpenRouter models --------------
    interactive = (
        bool(candidate_or)
        and PROMPT_FOR_UNMATCHED_MODELS
        and sys.stdin.isatty()
    )
    if interactive:
        for g in global_records:
            if g["or_id"]:
                continue
            row = g["row"]
            chosen = prompt_openrouter_match(row, candidate_or)
            if chosen is QUIT:
                print("! Prompting stopped; remaining unmatched models "
                      "will be skipped.")
                break
            if chosen is None:
                continue
            qid = str(row["id"])
            aliases[qid] = chosen
            or_by_id[qid] = chosen
            g["or_id"] = chosen
            save_openrouter_matches(matches_path, aliases)
            print(f"  Saved {qid} -> {chosen} ({matches_path})")

    official_df = _build_official_frame(global_records)
    aa_df = pd.DataFrame(aa_rows, columns=[
        "id", "index", "name", "score", "lo", "hi", "status", "coverage",
    ])
    aa_trend = linear_trend([
        (float(item["index"]), float(item["score"])) for item in aa_rows])

    # --- OpenRouter endpoints for all needed models --------------------------
    needed_or_ids = {g["or_id"] for g in global_records if g["or_id"]}
    endpoints_by_id = {}
    ep_errors = []
    if needed_or_ids:
        endpoints_by_id, ep_errors = load_openrouter_endpoints(
            sorted(needed_or_ids), cache_dir / "openrouter_endpoints.json",
            REFRESH_REMOTE_DATA)
    if ep_errors:
        print(f"! {len(ep_errors)} OpenRouter endpoint request(s) failed "
              f"(cached data used when possible).", file=sys.stderr)
        if VERBOSE:
            for oid, err in ep_errors[:20]:
                print(f"  {oid}: {err}")

    # --- Router-estimate chart data ------------------------------------------
    router_df, router_skips, routed_models = _build_router_frame(
        global_records, endpoints_by_id, md_index, weights,
        meta["rate_eur_per_usd"])

    # --- Draw the charts -----------------------------------------------------
    y_label_global = "Score"
    x_label_official = "Average cost in $"
    router_source_txt = ("quelleia.com • artificialanalysis.ai • "
                         "openrouter.ai • models.dev")

    results = {}
    results["official"] = draw_global_chart(
        official_df, out_official, chart_args,
        score_date=score_date, prices_date=prices_date,
        source_txt="quelleia.com • artificialanalysis.ai",
        title=("Pareto frontier — QuelleIA score vs "
               "Artificial Analysis cost per task (max reasoning effort; "
               "reasoning effort in each label)"),
        x_label=x_label_official, y_label=y_label_global)

    results["router"] = draw_global_chart(
        router_df, out_router, chart_args,
        score_date=score_date, prices_date=prices_date,
        source_txt=router_source_txt,
        title=("Pareto frontier — QuelleIA score vs OpenRouter "
               "estimated cost per task (every reasoning effort; "
               "cheapest active endpoint; estimated scores marked)"),
        x_label=(f"Estimated average cost in $ "
                 f"(OpenRouter, price mix {mix_label})"),
        y_label=y_label_global)

    results["aa"] = draw_aa_chart(
        aa_df, out_aa, chart_args,
        trend=aa_trend,
        score_date=score_date, prices_date=prices_date,
        source_txt="quelleia.com • artificialanalysis.ai",
        title=("QuelleIA score vs Artificial Analysis index "
               "(max reasoning effort)"))

    if results.get("router"):
        write_site(
            OUTPUT_HTML,
            official_svg=out_official,
            router_svg=out_router,
            aa_svg=out_aa,
            router_points=results["router"]["points"],
            score_date=score_date,
            prices_date=prices_date,
            source_txt=router_source_txt)

    # --- Concise summary -----------------------------------------------------
    print(f"QuelleIA scored models: {len(df)}; AA cost per task: "
          f"{len(global_records)}")
    print(f"OpenRouter router estimate: {len(routed_models)}/"
          f"{len(global_records)} models, {len(router_df)} points")
    for res in results.values():
        if res:
            outputs = res["svg"] + (f" + {res['png']}" if res["png"] else "")
            summary = res.get("summary", f"{res['n']} frontier")
            print(f"Wrote {outputs} ({summary})")
    if results.get("router"):
        print(f"Wrote {OUTPUT_HTML}")

    if VERBOSE and router_skips:
        print("\nGlobal models without router estimate:")
        for qid, reason in router_skips:
            print(f"  {qid}: {reason}")

    if not any(results.values()):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
