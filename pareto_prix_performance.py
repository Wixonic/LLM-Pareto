#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
« Prix vs performance » des modèles d'IA.

Une figure : les modèles de la frontière de Pareto, avec leur marge d'erreur.
Un modèle n'est dominé que si un autre modèle, au moins aussi bon marché, le
dépasse avec sa marge basse au-dessus de sa marge haute. Les modèles
provisoires sont inclus comme les autres.

L'axe des prix est un vrai axe logarithmique, gradué. Quand deux modèles ont
des prix trop proches pour que leurs noms verticaux ne se chevauchent pas, les
positions sont très légèrement écartées : le but est de lire, pas de mesurer
au millimètre.

Sorties : le SVG demandé, plus un PNG haute résolution de même nom
(--png-width, 0 pour désactiver) :

    python pareto_prix_performance.py modeles.csv -o pareto.svg
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap, Normalize
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import NullFormatter

plt.rcParams["svg.fonttype"] = "none"
plt.rcParams["font.family"] = "sans-serif"
plt.rcParams["font.sans-serif"] = ["Arial", "Liberation Sans", "DejaVu Sans"]
plt.rcParams["hatch.linewidth"] = 0.9

BLACK = "#0d0d0d"
GREY = "#6b7280"
GRID = "#e6e6e6"
BLUE = "#2563eb"          # modèles classés
BLUE_EDGE = "#ffffff"
YELLOW = "#f9e79f"        # couverture maximale (100 %)
GOLD = "#d4a017"          # hachures de la frontière provisoire
Y_MIN = 45.0

# Seuils de fiabilité, en pourcentage de couverture du classement.
COUV_MIN = 20.0           # sous ce taux : marge inexploitable (pas de barre)
COUV_DOUTE = 80.0         # sous ce taux : barre en pointillés
MARGE_DOUTE = 8.0         # au-delà de cette marge (points) : pointillés aussi
CAP_EXTENSION = 20.0      # élargissement max de la zone (points de score)

# Dégradé des provisoires : rouge quand la couverture est faible, jaune quand
# elle est bonne. Les bornes sont les extrêmes possibles du taux (0–100 %).
CMAP_COUV = LinearSegmentedColormap.from_list(
    "couverture", ["#b91c1c", "#e05e0b", "#f0b429", YELLOW])
NORM_COUV = Normalize(0.0, 100.0)

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
        "août", "septembre", "octobre", "novembre", "décembre"]


# ----------------------------------------------------------------------------
# Données
# ----------------------------------------------------------------------------

def _num(series: pd.Series) -> pd.Series:
    s = series.astype(str).str.strip().str.replace(",", ".", regex=False)
    s = s.where(~s.isin(["", "nan", "NaN", "None"]), other=None)
    return pd.to_numeric(s, errors="coerce")


def load_data(path: str, statuts: list[str], price_mode: str) -> pd.DataFrame:
    df = pd.read_csv(path, sep=";", dtype=str, keep_default_na=False,
                     encoding="utf-8-sig")
    df["score"] = _num(df["score_ia"])
    df["marge_basse"] = _num(df["marge_basse"]) if "marge_basse" in df \
        else np.nan
    df["marge_haute"] = _num(df["marge_haute"]) if "marge_haute" in df \
        else np.nan
    df["p_in"] = _num(df["prix_entree_eur_par_million_de_jetons"])
    df["p_out"] = _num(df["prix_sortie_eur_par_million_de_jetons"])
    df["couverture"] = _num(df["couverture_pourcent"]) \
        if "couverture_pourcent" in df else np.nan

    df = df[df["statut"].isin(statuts)].copy()
    df = df[df["score"].notna()]

    if price_mode == "entree":
        df["prix"] = df["p_in"]
    elif price_mode == "sortie":
        df["prix"] = df["p_out"]
    elif price_mode == "juste":
        num = 20 * df["p_in"].fillna(0) + df["p_out"].fillna(0)
        den = 20 * df["p_in"].notna() + df["p_out"].notna()
        df["prix"] = (num / den).where(den > 0)
    elif price_mode == "somme":
        df["prix"] = df["p_in"].fillna(0) + df["p_out"].fillna(0)
        df = df[df["p_in"].notna() & df["p_out"].notna()]
    else:
        df["prix"] = pd.concat([df["p_in"], df["p_out"]], axis=1).mean(axis=1)

    df = df[df["prix"].notna() & (df["prix"] >= 0)]
    return df.reset_index(drop=True)


# ----------------------------------------------------------------------------
# Frontière de Pareto robuste aux marges d'erreur
# ----------------------------------------------------------------------------

def pareto_mask_margins(prix: np.ndarray, lo: np.ndarray,
                        hi: np.ndarray) -> np.ndarray:
    """Un modèle est dominé seulement si un autre modèle, au moins aussi bon
    marché, a une marge BASSE supérieure à sa marge HAUTE."""
    n = len(prix)
    mask = np.ones(n, dtype=bool)
    for i in range(n):
        if np.any((prix <= prix[i] + 1e-12) & (lo > hi[i] + 1e-12)):
            mask[i] = False
    return mask


# ----------------------------------------------------------------------------
# Programme principal
# ----------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", help="fichier CSV source")
    ap.add_argument("-o", "--output", default="pareto.svg",
                    help="image de sortie SVG (défaut : pareto.svg)")
    ap.add_argument("--statuts", nargs="+",
                    default=["classé", "provisoire"],
                    help="statuts inclus (défaut : classé provisoire)")
    ap.add_argument("--price-mode", default="juste",
                    choices=["juste", "moyenne", "entree", "sortie", "somme"],
                    help="prix utilisé pour l'axe X (défaut : juste, 20:1)")
    ap.add_argument("--y-min", type=float, default=45.0,
                    help="score minimal affiché (défaut : 45)")
    ap.add_argument("--figsize", nargs=2, type=float, default=[18, 10.5],
                    metavar=("LARGEUR", "HAUTEUR"))
    ap.add_argument("--png-width", type=int, default=3600, metavar="PIXELS",
                    help="largeur du PNG haute résolution associé "
                         "(0 = aucun PNG, défaut : 3600)")
    args = ap.parse_args(argv)
    global Y_MIN
    Y_MIN = max(0.0, args.y_min)

    if not args.output.lower().endswith(".svg"):
        sys.exit("Sortie vectorielle uniquement : utilisez -o pareto.svg "
                 "(le PNG haute résolution est généré à côté).")
    if args.png_width < 0:
        sys.exit("--png-width doit être >= 0.")

    df = load_data(args.csv, args.statuts, args.price_mode)
    if df.empty:
        sys.exit("Aucune donnée exploitable (score + prix).")

    prix = df["prix"].to_numpy(float)
    score = df["score"].to_numpy(float)
    lo = np.minimum(np.where(np.isfinite(df["marge_basse"].to_numpy(float)),
                             df["marge_basse"].to_numpy(float), score), score)
    hi = np.maximum(np.where(np.isfinite(df["marge_haute"].to_numpy(float)),
                             df["marge_haute"].to_numpy(float), score), score)
    noms = df["modele"].to_numpy()
    statuts = df["statut"].to_numpy()

    # --- Frontière de Pareto globale, puis séparée par statut --------------
    # Seuls les modèles réellement sur la frontière sont gardés : les
    # provisoires non compétitifs sont écartés.
    front = np.flatnonzero(pareto_mask_margins(prix, lo, hi))
    front = front[score[front] >= Y_MIN]
    if len(front) == 0:
        sys.exit("Aucun modèle au-dessus du seuil de score.")
    front = front[np.lexsort((-score[front], prix[front]))]

    # On écarte les modèles qui ne sont sur la frontière que par une marge
    # énorme : un score très en dessous du meilleur au même prix n'est pas
    # compétitif.
    env_all = np.maximum.accumulate(score[front])
    front = front[score[front] >= env_all - 10.0]

    p = prix[front]
    s = score[front]
    lo_f = lo[front]
    hi_f = hi[front]
    names = noms[front]
    cov_f = df["couverture"].to_numpy(float)[front]
    prov = statuts[front] == "provisoire"
    front_c = front[~prov]
    front_p = front[prov]
    n = len(front)

    fig_w, fig_h = args.figsize
    ax_rect = [0.075, 0.085, 0.910, 0.885]
    ax_w_pt = fig_w * 72.0 * ax_rect[2]

    # --- Positions en log(prix), écartées juste assez pour les noms --------
    paid = p[p > 0]
    x_free = float(paid.min() * 0.55) if len(paid) else 1.0
    lx_raw = np.log10(np.where(p > 0, p, x_free))
    base = lx_raw.min()
    lx = lx_raw - base

    fs = 9.0
    gap_pt = fs + 14.0                # un nom vertical + une vraie respiration
    span = lx.max() + 0.25
    for _ in range(3):
        gap = gap_pt / ax_w_pt * span
        for i in range(1, n):
            # Le premier nom est écrit à droite de sa barre (le point est
            # collé à l'axe) : il lui faut un peu plus de place.
            step = gap * 1.9 if i == 1 else gap
            lx[i] = max(lx[i], lx[i - 1] + step)
        span = (lx.max() - lx.min()) + 0.25
    x = 10.0 ** (lx + base)
    x_of = {int(i): float(xi) for i, xi in zip(front, x)}

    # Le modèle gratuit est collé à l'axe des ordonnées : plus de vide à gauche.
    x_left = 10.0 ** (lx.min() + base - 0.012)
    x_right = 10.0 ** (lx.max() + base + 0.13)
    y_lo = max(0.0, s.min() - 3.0)
    y_hi = s.max() + 11.0

    # --- Date du classement -------------------------------------------------
    stamp = datetime.fromtimestamp(Path(args.csv).stat().st_mtime)
    date_txt = f"Classement du {stamp.day} {MOIS[stamp.month - 1]} {stamp.year}"

    # ========================================================================
    # FIGURE
    # ========================================================================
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

    # --- Marges d'erreur + scores ------------------------------------------
    # Les intervalles démesurés (modèles provisoires) sont coupés au bord du
    # cadre et signalés par une petite flèche : le barreau garde une taille
    # lisible sans mentir sur le sens de la marge.
    cap_ratio = 10.0 ** (3.0 / ax_w_pt * (lx.max() - lx.min() + 0.24))
    for xi, lo_i, hi_i, cov_i in zip(x, lo_f, hi_f, cov_f):
        # Sous 20 % de couverture, l'intervalle ne veut rien dire : pas de barre.
        if np.isfinite(cov_i) and cov_i < COUV_MIN:
            continue
        top = min(hi_i, y_hi)
        bot = max(lo_i, y_lo)
        # Marge large ou couverture faible : le barreau passe en pointillés.
        doubt = (hi_i - lo_i) > MARGE_DOUTE \
            or (np.isfinite(cov_i) and cov_i < COUV_DOUTE)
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
                    "", xy=(xi, tip), xytext=(xi, tip - (1.6 if up else -1.6)),
                    arrowprops=dict(arrowstyle="-|>", color=BLACK, lw=1.0,
                                    mutation_scale=7, alpha=0.55),
                    zorder=2.1)
    # Provisoires : dégradé rouge → jaune selon le taux de couverture
    # (rouge = peu de mesures, jaune = couverture complète).
    cov_prov = np.clip(np.nan_to_num(cov_f[prov], nan=0.0), 0.0, 100.0)
    coul_prov = CMAP_COUV(NORM_COUV(cov_prov))
    bord_prov = np.clip(coul_prov[:, :3] * 0.72, 0.0, 1.0)
    ax.scatter(x[~prov], s[~prov], s=68, color=BLUE, linewidths=1.3,
               edgecolors=BLUE_EDGE, zorder=4)
    ax.scatter(x[prov], s[prov], s=68, color=coul_prov, linewidths=1.3,
               edgecolors=bord_prov, zorder=4)

    # --- Frontières en bandes (range) --------------------------------------
    # Chaque bande est la vraie marge d'erreur des modèles de la frontière :
    # elle suit exactement les barres d'erreur, et ne se referme jamais (les
    # enveloppes hautes et basses sont cumulatives), sinon un modèle plus
    # étroit placé après un modèle large donnerait une zone trop fine.
    def draw_band(sel, color, alpha, hatch=None, zorder=1.4):
        sel = sel[np.argsort(prix[sel])]
        if len(sel) == 0:
            return
        # Pas de barre d'erreur (couverture < COUV_MIN) = pas d'extension :
        # ces modèles gardent leur point, mais leur score et leur marge sont
        # ignorés pour la zone, même s'ils sont meilleurs que le précédent.
        cov_s = df["couverture"].to_numpy(float)[sel]
        has_bar = ~np.isfinite(cov_s) | (cov_s >= COUV_MIN)
        sel = sel[has_bar]
        if len(sel) == 0:
            return
        xs = np.array([x_of[int(i)] for i in sel])
        sc, lo_s, hi_s = score[sel], lo[sel], hi[sel]
        env = np.maximum.accumulate(sc)

        # Bas de zone = borne basse de la frontière : le maximum des marges
        # basses déjà vues. Un modèle moins bon ne peut donc pas agrandir la
        # zone vers le bas ; seul un meilleur score peut la faire remonter.
        bot = np.maximum.accumulate(np.minimum(lo_s, env))
        # Haut de zone = marges hautes réelles (plafonnées à +CAP_EXTENSION
        # pour rester dans le cadre), jamais refermées par un modèle suivant
        # plus étroit.
        top = np.maximum.accumulate(
            np.maximum(np.minimum(hi_s, sc + CAP_EXTENSION), env))
        top = np.minimum(top, y_hi)
        bot = np.maximum(bot, y_lo)
        xs = np.append(xs, x_right)
        ax.fill_between(
            xs, np.append(bot, bot[-1]), np.append(top, top[-1]),
            step="post", facecolor=color if hatch is None else "none",
            edgecolor=color, alpha=alpha, lw=0, hatch=hatch, zorder=zorder)

    draw_band(front_p, GOLD, 0.55, hatch="//", zorder=1.40)
    draw_band(front_c, BLUE, 0.16, zorder=1.42)

    # --- Noms verticaux, centrés sur la barre, côté gauche ------------------
    for k, (xi, si, name) in enumerate(zip(x, s, names)):
        first = k == 0
        ax.annotate(
            str(name), xy=(xi, si),
            xytext=(4.0 if first else -4.0, 0),
            textcoords="offset points", rotation=90, rotation_mode="anchor",
            ha="center", va="top" if first else "bottom",
            fontsize=fs, color=BLACK, zorder=7)

    # --- Axes ---------------------------------------------------------------
    ax.set_xlabel("Prix (€/Mtok)", fontsize=11, color=BLACK, labelpad=8)
    ax.set_ylabel("Score IA", fontsize=11, color=BLACK, labelpad=8)

    ticks, labels = [x_free], ["0 €"]
    for t in (0.1, 1, 10, 100):
        if x_left < t < x_right:
            ticks.append(t)
            labels.append(f"{t:g}".replace(".", ","))
    ax.set_xticks(ticks)
    ax.set_xticklabels(labels)
    ax.xaxis.set_minor_formatter(NullFormatter())

    handles = [
        Line2D([], [], marker="o", ls="", markersize=7.5,
               markerfacecolor=BLUE, markeredgecolor=BLUE_EDGE,
               markeredgewidth=1.1, label="Classé"),
        Patch(facecolor=BLUE, alpha=0.16, edgecolor="none",
              label="Zone de la frontière classée"),
        Patch(facecolor="none", edgecolor=GOLD, hatch="//", alpha=0.9,
              label="Zone de la frontière provisoire"),
        Line2D([], [], color=BLACK, lw=1.2, alpha=0.75, ls=(0, (1.2, 2.0)),
               label="Marge peu fiable"),
    ]
    leg = ax.legend(handles=handles, loc="upper left", frameon=False,
                    fontsize=9.5, handlelength=1.6, handletextpad=0.6,
                    labelspacing=0.55, borderaxespad=0.9)
    ax.add_artist(leg)

    # --- Échelle du dégradé des provisoires ---------------------------------
    # Rouge = couverture faible, jaune (clair) = couverture complète.
    # Les bornes 0–100 % sont celles du taux lui-même : rien n'est figé
    # par modèle, la couleur de chaque point vient de ses données.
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
    cax.set_title("Provisoires : couverture", fontsize=8.5, color=BLACK,
                  loc="left", pad=3)

    fig.text(0.014, 0.016, date_txt, fontsize=8, color=GREY,
             va="bottom", ha="left")
    fig.text(0.986, 0.016, "Source : QuelleIA.com", fontsize=8, color=GREY,
             va="bottom", ha="right")

    # --- Enregistrement SVG + PNG haute résolution -------------------------
    fig.savefig(args.output, format="svg", facecolor="white",
                metadata={
                    "Title": "Prix vs performance des modèles d'IA",
                    "Description": (
                        "Frontière de Pareto calculée avec les marges d'erreur. "
                        "Modèles provisoires inclus.")})

    print(f"Figure SVG enregistrée : {args.output} "
          f"({fig_w:g} × {fig_h:g} po, vectoriel)")

    if args.png_width > 0:
        png_path = str(Path(args.output).with_suffix(".png"))
        fig.savefig(png_path, format="png", dpi=args.png_width / fig_w,
                    facecolor="white")
        print(f"Figure PNG enregistrée : {png_path} "
              f"(largeur {args.png_width} px)")

    print(f"Modèles sur la frontière : {n}")


if __name__ == "__main__":
    main()
