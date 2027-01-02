"""Matplotlib drawing for the Pareto and comparison charts."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap, Normalize
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, PathPatch
from matplotlib.path import Path as MplPath
from matplotlib.ticker import FuncFormatter, MaxNLocator, NullFormatter

from .config import (
    BLACK,
    BLUE,
    BLUE_EDGE,
    CAP_EXTENSION,
    COUV_DOUTE,
    COUV_MIN,
    ESTIMATED_MARKER,
    ESTIMATED_MARKER_SIZE,
    GOLD,
    GREY,
    GRID,
    MARGE_DOUTE,
    PRICE_GROUP_RATIO,
    YELLOW,
)
from .frontier import frontier_indices

plt.rcParams["svg.fonttype"] = "none"
plt.rcParams["font.family"] = "sans-serif"
plt.rcParams["font.sans-serif"] = ["Arial", "Liberation Sans", "DejaVu Sans"]
plt.rcParams["hatch.linewidth"] = 0.9

CMAP_COUV = LinearSegmentedColormap.from_list(
    "coverage", ["#b91c1c", "#e05e0b", "#f0b429", YELLOW])
NORM_COUV = Normalize(0.0, 100.0)


def _layout_x(p: np.ndarray, fig_w: float, ax_rect):
    """Log-x positions, slightly spread so vertical names do not collide."""
    paid = p[p > 0]
    x_free = float(paid.min() * 0.55) if len(paid) else 1.0
    has_zero = bool(np.any(p <= 0))
    lx_raw = np.log10(np.where(p > 0, p, x_free))
    base = lx_raw.min()
    lx = lx_raw - base
    ax_w_pt = fig_w * 72.0 * ax_rect[2]
    fs = 9.0
    gap_pt = fs + 14.0
    span = lx.max() + 0.25
    for _ in range(3):
        gap = gap_pt / ax_w_pt * span
        for i in range(1, len(lx)):
            step = gap * 1.9 if i == 1 else gap
            lx[i] = max(lx[i], lx[i - 1] + step)
        span = (lx.max() - lx.min()) + 0.25
    x_plot = 10.0 ** (lx + base)
    if has_zero:
        x_left = 10.0 ** (lx.min() + base - 0.012)
        zero_tick = x_free
    else:
        x_left = 10.0 ** (lx.min() + base - 0.06)
        zero_tick = None
    x_right = 10.0 ** (lx.max() + base + 0.13)
    return x_plot, x_left, x_right, zero_tick, fs, ax_w_pt


def _price_groups(prices: np.ndarray) -> list[tuple[int, int]]:
    """Index ranges of prices within PRICE_GROUP_RATIO of the group's lowest."""
    groups = []
    start = 0
    for i in range(1, len(prices) + 1):
        if i == len(prices) or prices[i] <= 0 \
                or prices[i] > prices[start] * PRICE_GROUP_RATIO:
            if i - start >= 2:
                groups.append((start, i - 1))
            start = i
    return groups


def _point_value(value):
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        number = float(value)
        return number if math.isfinite(number) else None
    return str(value)


def _draw_chart(df: pd.DataFrame, out_svg: Path, args, *, score_date: str,
                prices_date: str, source_txt: str, title: str, x_label: str,
                y_label: str, envelope: float, y_min: float | None,
                footer_score_label: str = "Score"):
    sub = df[
        df["x"].notna() & (df["x"] >= 0) & df["y"].notna()
    ].reset_index(drop=True)
    if sub.empty:
        print(f"! No usable data for {out_svg.name} (score + cost).",
              file=sys.stderr)
        return None

    x_all = sub["x"].to_numpy(float)
    y_all = sub["y"].to_numpy(float)
    lo_raw = sub["lo"].to_numpy(float) if "lo" in sub \
        else np.full(len(sub), np.nan)
    hi_raw = sub["hi"].to_numpy(float) if "hi" in sub \
        else np.full(len(sub), np.nan)
    lo_all = np.minimum(np.where(np.isfinite(lo_raw), lo_raw, y_all), y_all)
    hi_all = np.maximum(np.where(np.isfinite(hi_raw), hi_raw, y_all), y_all)
    cov_all = sub["coverage"].to_numpy(float) if "coverage" in sub \
        else np.full(len(sub), np.nan)
    front = frontier_indices(
        x_all, y_all, lo_all, hi_all, y_min=y_min, envelope=envelope)
    if len(front) == 0:
        print(f"! No model above the score threshold for {out_svg.name}.",
              file=sys.stderr)
        return None

    p = x_all[front]
    s = y_all[front]
    lo_f = lo_all[front]
    hi_f = hi_all[front]
    cov_f = cov_all[front]
    names = sub["name"].to_numpy()[front]
    ids = sub["id"].to_numpy()[front]
    statuses = sub["status"].to_numpy()[front] if "status" in sub \
        else np.full(len(front), "", dtype=object)
    prov = statuses == "provisoire"
    estimated_f = sub["estimated_score"].astype(bool).to_numpy()[front] \
        if "estimated_score" in sub else np.zeros(len(front), dtype=bool)
    n = len(front)
    price_groups = _price_groups(p)

    fig_w, fig_h = args.figsize
    ax_rect = [0.075, 0.085, 0.910, 0.885]
    x_plot, x_left, x_right, zero_tick, fs, ax_w_pt = _layout_x(
        p, fig_w, ax_rect)

    y_lo = max(0.0, float(s.min()) - 3.0)
    y_hi = float(s.max()) + 11.0

    fig = plt.figure(figsize=(fig_w, fig_h))
    fig.patch.set_facecolor("white")
    ax = fig.add_axes(ax_rect)
    ax.set_facecolor("white")
    ax.set_xscale("log")
    ax.set_xlim(x_left, x_right)
    ax.set_ylim(y_lo, y_hi)
    ax.grid(True, axis="y", color=GRID, lw=0.8)
    ax.grid(True, axis="x", which="major", color=GRID, lw=0.8)
    ax.set_axisbelow("line")
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    ax.spines["left"].set_color("#d4d4d4")
    ax.spines["bottom"].set_color("#d4d4d4")
    ax.tick_params(labelsize=10, colors=BLACK, length=4, color="#9ca3af")
    ax.tick_params(axis="x", which="minor", length=2.5, color="#c7c7c7")

    # --- Same-price groups: semi-transparent grey band, points unmoved -------
    for first, last in price_groups:
        ax.axvspan(float(x_plot[first]), float(x_plot[last]),
                   color=GREY, alpha=0.18, linewidth=0, zorder=0.5)

    # --- Error bars / margins ------------------------------------------------
    cap_ratio = 10.0 ** (3.0 / ax_w_pt * math.log10(x_right / x_left))
    for xi, lo_i, hi_i, cov_i in zip(x_plot, lo_f, hi_f, cov_f):
        if np.isfinite(cov_i) and cov_i < COUV_MIN:
            continue
        top = min(hi_i, y_hi)
        bot = max(lo_i, y_lo)
        doubt = (
            (hi_i - lo_i) > MARGE_DOUTE
            or (np.isfinite(cov_i) and cov_i < COUV_DOUTE)
        )
        ax.plot([xi, xi], [bot, top], color=BLACK, lw=1.2,
                alpha=0.75 if doubt else 0.50,
                linestyle=(0, (1.2, 2.0)) if doubt else "solid",
                solid_capstyle="butt", zorder=2)
        half = (cap_ratio - 1.0) * xi
        for yy, clipped, up in ((top, hi_i > y_hi, True),
                                (bot, lo_i < y_lo, False)):
            ax.plot([xi - half, xi + half], [yy, yy], color=BLACK, lw=1.2,
                    alpha=0.50, zorder=2)
            if clipped:
                tip = y_hi if up else y_lo
                ax.annotate(
                    "", xy=(xi, tip),
                    xytext=(xi, tip - (1.6 if up else -1.6)),
                    arrowprops=dict(arrowstyle="-|>", color=BLACK, lw=1.0,
                                    mutation_scale=7, alpha=0.55),
                    zorder=2.1)

    # --- Frontier ranges -----------------------------------------------------
    # Priority: ranked real > ranked estimated > provisional real >
    # provisional estimated. A lower-priority band is clipped above the
    # top of every higher-priority band (margins included), so its hatch
    # only shows where it pokes above them.
    def band_envelope(sel):
        sel = np.asarray(sel, dtype=int)
        if len(sel) == 0:
            return None
        sel = sel[np.argsort(p[sel])]
        cov_s = cov_f[sel]
        has_bar = ~np.isfinite(cov_s) | (cov_s >= COUV_MIN)
        sel = sel[has_bar]
        if len(sel) == 0:
            return None
        xs = x_plot[sel]
        sc, lo_s, hi_s = s[sel], lo_f[sel], hi_f[sel]
        env = np.maximum.accumulate(sc)
        bot = np.maximum.accumulate(np.minimum(lo_s, env))
        top = np.maximum.accumulate(
            np.maximum(np.minimum(hi_s, sc + CAP_EXTENSION), env))
        top = np.minimum(top, y_hi)
        bot = np.maximum(bot, y_lo)
        return xs, bot, top

    def draw_band(envelope, color, alpha, hatch=None, zorder=1.4,
                  higher=()):
        if envelope is None:
            return
        xs, bot, top = envelope
        points = {float(xs[0]), float(x_right)}
        points.update(float(v) for v in xs)
        for hx, _hb, _ht in higher:
            points.update(float(v) for v in hx
                          if xs[0] <= v <= x_right)
        points = sorted(points)
        rects = []
        for xa, xb in zip(points[:-1], points[1:]):
            if xb <= xa:
                continue
            k = int(np.searchsorted(xs, xa, side="right")) - 1
            if k < 0:
                continue
            lo_vis = float(bot[k])
            for hx, _hb, htop in higher:
                hk = int(np.searchsorted(hx, xa, side="right")) - 1
                if hk >= 0:
                    lo_vis = max(lo_vis, float(htop[hk]))
            if float(top[k]) <= lo_vis:
                continue
            rects.append((xa, xb, lo_vis, float(top[k])))
        if not rects:
            return
        # One compound patch per band so hatch lines stay aligned across
        # segments instead of restarting at every segment boundary.
        vertices, codes = [], []
        for xa, xb, lo_v, hi_v in rects:
            vertices += [(xa, lo_v), (xb, lo_v), (xb, hi_v), (xa, hi_v),
                         (xa, lo_v)]
            codes += [MplPath.MOVETO, MplPath.LINETO, MplPath.LINETO,
                      MplPath.LINETO, MplPath.CLOSEPOLY]
        ax.add_patch(PathPatch(
            MplPath(vertices, codes),
            facecolor=color if hatch is None else "none",
            edgecolor=color, alpha=alpha, linewidth=0, hatch=hatch,
            zorder=zorder))

    all_idx = np.arange(n)
    envelopes = {
        "ranked_real": band_envelope(all_idx[~prov & ~estimated_f]),
        "prov_real": band_envelope(all_idx[prov & ~estimated_f]),
        "ranked_est": band_envelope(all_idx[~prov & estimated_f]),
        "prov_est": band_envelope(all_idx[prov & estimated_f]),
    }
    priority = ["ranked_real", "ranked_est", "prov_real", "prov_est"]
    styles = {
        "ranked_real": (BLUE, 0.16, None, 1.42),
        "prov_real": (GOLD, 0.55, "//", 1.40),
        "ranked_est": (BLUE, 0.45, "//", 1.46),
        "prov_est": (GOLD, 0.9, "//", 1.41),
    }
    for rank, name in enumerate(priority):
        higher = [envelopes[other] for other in priority[:rank]
                  if envelopes[other] is not None]
        color, alpha, hatch, zorder = styles[name]
        draw_band(envelopes[name], color, alpha, hatch=hatch,
                  zorder=zorder, higher=higher)
    cov_prov = np.clip(np.nan_to_num(cov_f[prov], nan=0.0), 0.0, 100.0)
    coul_prov = CMAP_COUV(NORM_COUV(cov_prov))
    bord_prov = np.clip(coul_prov[:, :3] * 0.72, 0.0, 1.0)
    prov_real = prov & ~estimated_f
    prov_est = prov & estimated_f
    ranked_real = ~prov & ~estimated_f
    ranked_est = ~prov & estimated_f
    if np.any(ranked_real):
        ax.scatter(x_plot[ranked_real], s[ranked_real], s=68, color=BLUE,
                   linewidths=1.3, edgecolors=BLUE_EDGE, zorder=4)
    if np.any(ranked_est):
        ax.scatter(x_plot[ranked_est], s[ranked_est],
                   s=ESTIMATED_MARKER_SIZE, marker=ESTIMATED_MARKER,
                   color=BLUE, linewidths=1.2, edgecolors=BLUE_EDGE,
                   zorder=4)
    if np.any(prov_real):
        sel = ~estimated_f[prov]
        ax.scatter(x_plot[prov_real], s[prov_real], s=68,
                   color=coul_prov[sel], linewidths=1.3,
                   edgecolors=bord_prov[sel], zorder=4)
    if np.any(prov_est):
        sel = estimated_f[prov]
        ax.scatter(x_plot[prov_est], s[prov_est],
                   s=ESTIMATED_MARKER_SIZE, marker=ESTIMATED_MARKER,
                   color=coul_prov[sel], linewidths=1.2,
                   edgecolors=bord_prov[sel], zorder=4)

    # --- Vertical model names -----------------------------------------------
    for k, (xi, si, name) in enumerate(zip(x_plot, s, names)):
        first = k == 0
        ax.annotate(
            str(name), xy=(xi, si),
            xytext=(4.0 if first else -4.0, 0),
            textcoords="offset points", rotation=90, rotation_mode="anchor",
            ha="center", va="top" if first else "bottom",
            fontsize=fs, color=BLACK, zorder=7)

    # --- Axes ----------------------------------------------------------------
    ax.set_xlabel(x_label, fontsize=11, color=BLACK, labelpad=8)
    ax.set_ylabel(y_label, fontsize=11, color=BLACK, labelpad=8)
    ticks, labels = [], []
    if zero_tick is not None:
        ticks.append(zero_tick)
        labels.append("$0")
    for t in (0.001, 0.01, 0.1, 1, 10, 100, 1000, 10000):
        if x_left < t < x_right:
            ticks.append(t)
            labels.append(f"{t:g}")
    ax.set_xticks(ticks)
    ax.set_xticklabels(labels)
    ax.xaxis.set_minor_formatter(NullFormatter())

    # --- Legend and notes ----------------------------------------------------
    handles = [
        Line2D([], [], marker="o", ls="", markersize=7.5,
               markerfacecolor=BLUE, markeredgecolor=BLUE_EDGE,
               markeredgewidth=1.1, label="Ranked"),
        Patch(facecolor=BLUE, alpha=0.16, edgecolor="none",
              label="Ranked frontier range"),
        Patch(facecolor="none", edgecolor=GOLD, hatch="//", alpha=0.9,
              label="Provisional frontier range"),
        Line2D([], [], color=BLACK, lw=1.2, alpha=0.75,
               ls=(0, (1.2, 2.0)), label="Low-confidence margin"),
    ]
    if price_groups:
        handles.append(Patch(facecolor=GREY, alpha=0.18, edgecolor="none",
                             label="Same price (within 5%)"))
    if np.any(estimated_f):
        handles.append(Patch(facecolor="none", edgecolor=BLUE,
                             hatch="//", alpha=0.45,
                             label="Estimated frontier range"))
    if np.any(estimated_f):
        handles.append(Line2D(
            [], [], marker=ESTIMATED_MARKER, ls="", markersize=6.8,
            markerfacecolor=BLUE, markeredgecolor=BLUE_EDGE,
            markeredgewidth=1.0, label="Estimated score"))
    leg = ax.legend(handles=handles, loc="upper left", frameon=False,
                    fontsize=9.5, handlelength=1.6, handletextpad=0.6,
                    labelspacing=0.55, borderaxespad=0.9)
    ax.add_artist(leg)
    fig.canvas.draw()
    leg_bb = leg.get_window_extent(fig.canvas.get_renderer())
    ax_bb = ax.get_window_extent(fig.canvas.get_renderer())
    bar_y = (leg_bb.y0 - ax_bb.y0) / ax_bb.height - 0.055
    cax = ax.inset_axes([0.021, max(bar_y, 0.55), 0.115, 0.015])
    cax.imshow(np.linspace(0.0, 1.0, 256).reshape(1, -1), aspect="auto",
               cmap=CMAP_COUV, extent=(0, 100, 0, 1), origin="lower")
    cax.set_yticks([])
    cax.set_xticks([0, 50, 100])
    cax.set_xticklabels(["0 %", "50 %", "100 %"])
    cax.tick_params(labelsize=8, length=2, pad=1, colors=GREY)
    for sp in cax.spines.values():
        sp.set_color("#c7c7c7")
        sp.set_linewidth(0.6)
    cax.set_title("Provisional: coverage", fontsize=8.5, color=BLACK,
                  loc="left", pad=3)

    footer_txt = f"{footer_score_label}: {score_date} • Prices: {prices_date}"
    fig.text(0.014, 0.016, footer_txt, fontsize=8, color=GREY,
             va="bottom", ha="left")
    fig.text(0.986, 0.016, source_txt, fontsize=8, color=GREY,
             va="bottom", ha="right")

    out_svg = Path(out_svg)
    out_svg.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_svg, format="svg", facecolor="white",
                metadata={"Title": title, "Description": (
                    "Pareto frontier with error-margin dominance.")})
    png_path = None
    if args.png_width > 0:
        png_path = out_svg.with_suffix(".png")
        fig.savefig(png_path, format="png", dpi=args.png_width / fig_w,
                    facecolor="white")
    meta_columns = ("effort", "provider", "quantization", "official_price",
                    "router_price", "price_ratio")
    scale = 72.0 / fig.dpi
    svg_height_pt = float(fig.bbox.height) * scale
    points = []
    for k in range(n):
        source_index = int(front[k])
        row_data = sub.iloc[source_index]
        px, py = ax.transData.transform((float(x_plot[k]), float(s[k])))
        point = {
            "id": str(ids[k]),
            "name": str(names[k]),
            "score": float(s[k]),
            "lo": float(lo_f[k]),
            "hi": float(hi_f[k]),
            "cost": float(x_all[source_index]),
            "estimated_score": bool(estimated_f[k]),
            "status": str(statuses[k]),
            "coverage": _point_value(cov_f[k]),
            "svg_x": round(float(px) * scale, 3),
            "svg_y": round(svg_height_pt - float(py) * scale, 3),
        }
        for column in meta_columns:
            if column in sub.columns:
                point[column] = _point_value(row_data[column])
        points.append(point)
    plt.close(fig)
    return {
        "n": n,
        "ids": [str(v) for v in ids],
        "names": [str(v) for v in names],
        "points": points,
        "svg": str(out_svg),
        "png": str(png_path) if png_path else None,
        "summary": f"{n} frontier",
    }


def draw_global_chart(df: pd.DataFrame, out_svg: Path, args, *,
                      score_date: str, prices_date: str, source_txt: str,
                      title: str, x_label: str, y_label: str,
                      footer_score_label: str = "Score"):
    return _draw_chart(
        df, out_svg, args, score_date=score_date, prices_date=prices_date,
        source_txt=source_txt,
        title=title, x_label=x_label, y_label=y_label,
        envelope=10.0, y_min=args.y_min,
        footer_score_label=footer_score_label)


def draw_aa_chart(df: pd.DataFrame, out_svg: Path, args, *, trend,
                  score_date: str, prices_date: str, source_txt: str,
                  title: str):
    sub = df[df["index"].notna() & df["score"].notna()].reset_index(drop=True)
    if sub.empty:
        print(f"! No usable data for {out_svg.name} (score + AA index).",
              file=sys.stderr)
        return None
    xs = sub["index"].to_numpy(float)
    ys = sub["score"].to_numpy(float)
    lo_raw = sub["lo"].to_numpy(float) if "lo" in sub \
        else np.full(len(sub), np.nan)
    hi_raw = sub["hi"].to_numpy(float) if "hi" in sub \
        else np.full(len(sub), np.nan)
    lo_all = np.minimum(np.where(np.isfinite(lo_raw), lo_raw, ys), ys)
    hi_all = np.maximum(np.where(np.isfinite(hi_raw), hi_raw, ys), ys)
    cov_all = sub["coverage"].to_numpy(float) if "coverage" in sub \
        else np.full(len(sub), np.nan)
    statuses = sub["status"].to_numpy() if "status" in sub \
        else np.full(len(sub), "", dtype=object)
    prov = statuses == "provisoire"

    fig_w, fig_h = args.figsize
    ax_rect = [0.075, 0.085, 0.910, 0.885]
    span_x = max(float(xs.max() - xs.min()), 1.0)
    x_left = max(0.0, float(xs.min()) - 0.05 * span_x)
    x_right = float(xs.max()) + 0.05 * span_x
    y_lo = max(0.0, float(ys.min()) - 8.0)
    y_hi = float(ys.max()) + 8.0
    ax_w_pt = fig_w * 72.0 * ax_rect[2]
    cap_half = 3.0 / ax_w_pt * (x_right - x_left)

    fig = plt.figure(figsize=(fig_w, fig_h))
    fig.patch.set_facecolor("white")
    ax = fig.add_axes(ax_rect)
    ax.set_facecolor("white")
    ax.set_xlim(x_left, x_right)
    ax.set_ylim(y_lo, y_hi)
    ax.grid(True, axis="both", color=GRID, lw=0.8)
    ax.set_axisbelow("line")
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    ax.spines["left"].set_color("#d4d4d4")
    ax.spines["bottom"].set_color("#d4d4d4")
    ax.tick_params(labelsize=10, colors=BLACK, length=4, color="#9ca3af")

    for xi, lo_i, hi_i in zip(xs, lo_all, hi_all):
        top = min(hi_i, y_hi)
        bot = max(lo_i, y_lo)
        if top <= bot:
            continue
        ax.plot([xi, xi], [bot, top], color=GREY, lw=1.0, alpha=0.45,
                zorder=2)
        ax.plot([xi - cap_half, xi + cap_half], [top, top],
                color=GREY, lw=0.9, alpha=0.45, zorder=2)
        ax.plot([xi - cap_half, xi + cap_half], [bot, bot],
                color=GREY, lw=0.9, alpha=0.45, zorder=2)

    line_label = None
    if trend is not None:
        slope, intercept = trend
        line_x = np.array([x_left, x_right])
        ax.plot(line_x, slope * line_x + intercept, color=BLACK, lw=1.7,
                alpha=0.8, zorder=3)
        line_label = f"Average line (y = {slope:.2f}x + {intercept:.2f})"

    ax.scatter(xs[~prov], ys[~prov], s=64, color=BLUE, linewidths=1.2,
               edgecolors=BLUE_EDGE, zorder=4)
    if np.any(prov):
        cov_prov = np.clip(np.nan_to_num(cov_all[prov], nan=0.0), 0.0, 100.0)
        coul_prov = CMAP_COUV(NORM_COUV(cov_prov))
        bord_prov = np.clip(coul_prov[:, :3] * 0.72, 0.0, 1.0)
        ax.scatter(xs[prov], ys[prov], s=64, color=coul_prov,
                   linewidths=1.2, edgecolors=bord_prov, zorder=4)

    ax.set_xlabel("Artificial Analysis index", fontsize=11, color=BLACK,
                  labelpad=8)
    ax.set_ylabel("QuelleIA score", fontsize=11, color=BLACK, labelpad=8)
    ax.xaxis.set_major_locator(
        MaxNLocator(nbins=max(6, int(round(fig_w / 4.5)))))
    ax.xaxis.set_major_formatter(
        FuncFormatter(lambda value, _pos: f"{value:g}"))

    handles = [
        Line2D([], [], marker="o", ls="", markersize=7.5,
               markerfacecolor=BLUE, markeredgecolor=BLUE_EDGE,
               markeredgewidth=1.1, label="Ranked"),
        Line2D([], [], marker="o", ls="", markersize=7.5,
               markerfacecolor=CMAP_COUV(NORM_COUV(50.0)),
               markeredgewidth=0, label="Provisional"),
        Line2D([], [], color=GREY, lw=1.0, alpha=0.7,
               label="QuelleIA margin (low–high)"),
    ]
    if line_label:
        handles.append(Line2D([], [], color=BLACK, lw=1.7, alpha=0.8,
                              label=line_label))
    leg = ax.legend(handles=handles, loc="upper left", frameon=False,
                    fontsize=9.5, handlelength=1.6, handletextpad=0.6,
                    labelspacing=0.55, borderaxespad=0.9)
    ax.add_artist(leg)
    if np.any(prov):
        fig.canvas.draw()
        leg_bb = leg.get_window_extent(fig.canvas.get_renderer())
        ax_bb = ax.get_window_extent(fig.canvas.get_renderer())
        bar_y = (leg_bb.y0 - ax_bb.y0) / ax_bb.height - 0.055
        cax = ax.inset_axes([0.021, max(bar_y, 0.55), 0.115, 0.015])
        cax.imshow(np.linspace(0.0, 1.0, 256).reshape(1, -1),
                   aspect="auto", cmap=CMAP_COUV, extent=(0, 100, 0, 1),
                   origin="lower")
        cax.set_yticks([])
        cax.set_xticks([0, 50, 100])
        cax.set_xticklabels(["0 %", "50 %", "100 %"])
        cax.tick_params(labelsize=8, length=2, pad=1, colors=GREY)
        for sp in cax.spines.values():
            sp.set_color("#c7c7c7")
            sp.set_linewidth(0.6)
        cax.set_title("Provisional: coverage", fontsize=8.5, color=BLACK,
                      loc="left", pad=3)

    footer_txt = f"Score: {score_date} • Prices: {prices_date}"
    fig.text(0.014, 0.016, footer_txt, fontsize=8, color=GREY,
             va="bottom", ha="left")
    fig.text(0.986, 0.016, source_txt, fontsize=8, color=GREY,
             va="bottom", ha="right")

    out_svg = Path(out_svg)
    out_svg.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_svg, format="svg", facecolor="white",
                metadata={"Title": title, "Description": (
                    "QuelleIA score vs Artificial Analysis index.")})
    png_path = None
    if args.png_width > 0:
        png_path = out_svg.with_suffix(".png")
        fig.savefig(png_path, format="png", dpi=args.png_width / fig_w,
                    facecolor="white")
    plt.close(fig)
    return {
        "n": len(sub),
        "ids": [str(v) for v in sub["name"]],
        "names": [str(v) for v in sub["name"]],
        "svg": str(out_svg),
        "png": str(png_path) if png_path else None,
        "summary": f"{len(sub)} model efforts",
    }
