"""Command-line orchestration for the two Pareto charts."""

from __future__ import annotations

import argparse
import math
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

from . import cache
from .charts import draw_global_chart
from .config import (
    DEFAULT_CACHE,
    OFFICIAL_PROVIDERS,
    URL_EDITION,
    URL_MODELSDEV,
    URL_OPENROUTER_MODELS,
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
    aa_versions,
    edition_metadata,
    format_date_en,
    load_fiches,
    load_quelleia_rows,
    scored_rows,
    select_global_max,
)


def _build_parser():
    ap = argparse.ArgumentParser(
        description=(
            "Generate two Pareto charts: QuelleIA score vs Artificial "
            "Analysis cost per task (max effort), and the same score vs an "
            "OpenRouter :floor estimate."),
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", nargs="?", default="modeles.csv",
                    help="QuelleIA CSV source (default: modeles.csv)")
    ap.add_argument("-o", "--output", default="pareto.svg",
                    help="SVG of the official AA-cost chart; the .floor.svg "
                         "chart and PNGs are written next to it "
                         "(default: pareto.svg)")
    ap.add_argument("--statuts", nargs="+",
                    default=["classé", "provisoire"],
                    help="QuelleIA statuses included (default: classé "
                         "provisoire)")
    ap.add_argument("--mix", default="7:2:1", metavar="CACHE:INPUT:OUTPUT",
                    help="blended-price weights, cache read : input : output "
                         "(default: 7:2:1)")
    ap.add_argument("--y-min", type=float, default=45.0,
                    help="minimum QuelleIA score for the charts "
                         "(default: 45)")
    ap.add_argument("--figsize", nargs=2, type=float, default=[18, 10.5],
                    metavar=("WIDTH", "HEIGHT"))
    ap.add_argument("--png-width", type=int, default=3600, metavar="PIXELS",
                    help="PNG width in pixels (0 disables PNG, default: 3600)")
    ap.add_argument("--rafraichir", action="store_true",
                    help="force refresh of all remote JSON data")
    ap.add_argument("--cache-dir", default=str(DEFAULT_CACHE),
                    help=f"local cache directory (default: "
                         f"{DEFAULT_CACHE.name})")
    ap.add_argument("--sans-interaction", "--no-interactive",
                    dest="sans_interaction", action="store_true",
                    help="never prompt for unmatched OpenRouter models")
    ap.add_argument("--verbose", action="store_true",
                    help="print detailed matching and exclusion lists")
    return ap


def _output_names(out_svg: Path) -> tuple[Path, Path]:
    base = out_svg.with_suffix("")
    return out_svg, Path(str(base) + ".floor.svg")


def main(argv=None):
    args = _build_parser().parse_args(argv)
    if not args.output.lower().endswith(".svg"):
        sys.exit("Vector output only: use -o pareto.svg "
                 "(the PNG is generated next to it).")
    if args.png_width < 0:
        sys.exit("--png-width must be >= 0.")
    args.y_min = max(0.0, args.y_min)

    try:
        weights, _ = parse_mix(args.mix)
    except ValueError as exc:
        sys.exit(str(exc))

    csv_path = Path(args.csv)
    if not csv_path.exists():
        sys.exit(f"CSV file not found: {args.csv} "
                 f"(run ./run.sh to download it).")

    out_official, out_floor = _output_names(Path(args.output))
    cache_dir = Path(args.cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)

    try:
        df_all = load_quelleia_rows(csv_path)
    except ValueError as exc:
        sys.exit(str(exc))
    df = scored_rows(df_all, args.statuts)
    if df.empty:
        sys.exit("No usable QuelleIA data (status + score).")

    # --- Edition metadata ----------------------------------------------------
    edition = None
    try:
        edition = cache.load_cached_json(
            URL_EDITION, cache_dir / "quelleia_edition.json",
            refresh=args.rafraichir, timeout=60.0,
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
            refresh=args.rafraichir, label="OpenRouter models")
        if isinstance(payload, dict) and isinstance(payload.get("data"), list):
            or_models = payload["data"]
    except Exception as exc:
        print(f"! OpenRouter models unavailable: {exc}", file=sys.stderr)

    md = None
    try:
        md = cache.load_cached_json(
            URL_MODELSDEV, cache_dir / "modelsdev.json",
            refresh=args.rafraichir, timeout=60.0, label="models.dev")
    except Exception as exc:
        print(f"! models.dev unavailable: {exc}", file=sys.stderr)

    candidate_or = candidate_models(or_models)
    valid_or_ids = {str(m["id"]) for m in candidate_or}
    matches_path = cache_dir / "openrouter_matches.json"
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
        list(df["id"]), cache_dir, refresh=args.rafraichir)
    if fiche_errors:
        print(f"! {len(fiche_errors)} QuelleIA detail(s) unavailable or not "
              f"refreshed (cached copies used when possible).",
              file=sys.stderr)
        if args.verbose:
            for qid, err in fiche_errors[:30]:
                print(f"  {qid}: {err}")

    # --- Global charts data --------------------------------------------------
    global_records = []
    for row in df.to_dict("records"):
        versions = aa_versions(fiches.get(str(row["id"])))
        selected = select_global_max(versions)
        if selected is None:
            continue
        cost = float(selected["cout_tache_usd"])
        listed = [
            row.get("input_eur"), row.get("output_eur"),
        ]
        if cost <= 0 and any(
                p is not None and math.isfinite(p) and p > 0
                for p in listed):
            print(f"! Skipping {row['id']} ({row['name']}): Artificial "
                  f"Analysis cost is $0 but its listed price is positive.",
                  file=sys.stderr)
            continue
        global_records.append({
            "row": row,
            "version": selected,
            "cost": cost,
            "or_id": or_by_id.get(str(row["id"])),
        })

    # --- Interactive resolution of unmatched OpenRouter models --------------
    interactive = (
        bool(candidate_or)
        and not args.sans_interaction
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

    official_df = pd.DataFrame([
        {
            "id": g["row"]["id"], "name": g["row"]["name"],
            "x": g["cost"], "y": g["row"]["score"],
            "lo": g["row"]["lo"], "hi": g["row"]["hi"],
            "status": g["row"]["status"],
            "coverage": g["row"]["coverage"],
        }
        for g in global_records
    ], columns=["id", "name", "x", "y", "lo", "hi", "status", "coverage"])

    # --- OpenRouter endpoints for all needed models --------------------------
    needed_or_ids = {g["or_id"] for g in global_records if g["or_id"]}
    endpoints_by_id = {}
    ep_errors = []
    if needed_or_ids:
        endpoints_by_id, ep_errors = load_openrouter_endpoints(
            sorted(needed_or_ids), cache_dir / "openrouter_endpoints.json",
            args.rafraichir)
    if ep_errors:
        print(f"! {len(ep_errors)} OpenRouter endpoint request(s) failed "
              f"(cached data used when possible).", file=sys.stderr)
        if args.verbose:
            for oid, err in ep_errors[:20]:
                print(f"  {oid}: {err}")

    # --- Floor-estimate chart data ------------------------------------------
    floor_rows = []
    floor_skips = []
    for g in global_records:
        row, or_id = g["row"], g["or_id"]
        official_price, _ = official_blended_price(
            row, or_id, md_index, OFFICIAL_PROVIDERS, weights,
            meta["rate_eur_per_usd"])
        floor_price = None
        if or_id:
            floor_price, _ = openrouter_floor(
                endpoints_by_id.get(or_id, []), weights)
        est = estimated_cost(g["cost"], official_price, floor_price)
        if est is None:
            if not or_id:
                reason = "no OpenRouter model match"
            elif floor_price is None:
                reason = "no active standard/flex OpenRouter endpoint"
            else:
                reason = "no official base price"
            floor_skips.append((row["id"], reason))
            continue
        floor_rows.append({
            "id": row["id"], "name": row["name"],
            "x": est, "y": row["score"],
            "lo": row["lo"], "hi": row["hi"],
            "status": row["status"], "coverage": row["coverage"],
        })
    floor_df = pd.DataFrame(floor_rows, columns=[
        "id", "name", "x", "y", "lo", "hi", "status", "coverage"])

    # --- Draw the two charts -------------------------------------------------
    y_label_global = "Score"
    x_label_official = "Average cost in $"
    x_label_estimate = "Estimated average cost in $"

    results = {}
    results["official"] = draw_global_chart(
        official_df, out_official, args,
        score_date=score_date, prices_date=prices_date,
        source_txt="quelleia.com • artificialanalysis.ai",
        title=("Pareto frontier — QuelleIA global score vs "
               "Artificial Analysis cost per task (max effort)"),
        x_label=x_label_official, y_label=y_label_global)

    results["floor"] = draw_global_chart(
        floor_df, out_floor, args,
        score_date=score_date, prices_date=prices_date,
        source_txt=("quelleia.com • artificialanalysis.ai • "
                    "openrouter.ai • models.dev"),
        title=("Pareto frontier — QuelleIA global score vs "
               "OpenRouter :floor estimated cost"),
        x_label=x_label_estimate, y_label=y_label_global)

    # --- Concise summary -----------------------------------------------------
    print(f"QuelleIA scored models: {len(df)}; AA cost per task: "
          f"{len(global_records)}")
    print(f"OpenRouter :floor estimate: {len(floor_rows)}/"
          f"{len(global_records)}")
    for res in results.values():
        if res:
            outputs = res["svg"] + (f" + {res['png']}" if res["png"] else "")
            print(f"Wrote {outputs} ({res['n']} frontier)")

    if args.verbose and floor_skips:
        print("\nGlobal models without floor estimate:")
        for qid, reason in floor_skips:
            print(f"  {qid}: {reason}")

    if not any(results.values()):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
