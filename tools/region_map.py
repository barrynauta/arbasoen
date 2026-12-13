#!/usr/bin/env python3
"""
region_map.py - one overview map for a book whose family stayed in one
region (for example the Kempen in Belgium). All ancestors of the book together,
one dot per person at the place of origin (same rule as generation_map.py:
baptism/birth, else marriage, else death), dot area by number of people.

Village level: the frame follows the people (the core of the region),
places further away go into a corner box, and a small inset shows where the
frame lies in the Low Countries. Belgian boundaries (old villages =
deelgemeenten, municipalities, provinces) from basemap/statbel_boundaries.json
(prep_statbel.py), land from Natural Earth.

People per generation come from arbasoen's generations.json (written by
local/run_local.py), so the map shows the book's own ancestors; generations
before --from-gen (default 3: the living family) are left out.

Usage:
    region_map.py tree.ged --members generations.json [--from-gen 3] [--out DIR]
"""

from __future__ import annotations

import argparse, collections, json, math, os, sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.patches import Rectangle

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import generation_map as gm  # noqa: E402

LINE_STYLE = {"sub": (0.25, "#d2ccbf"), "munty": (0.55, "#aaa395"),
              "prov": (1.0, "#7d776b"), "country": (1.1, "#5d584f")}


def frame_for(points, core_share=0.9, pad=0.08):
    """Frame around the densest part: drop the farthest 10 % of people from the
    weighted centre, then pad. Returns lon0, lon1, lat0, lat1."""
    cx = sum(p[1] * p[3] for p in points) / sum(p[3] for p in points)
    cy = sum(p[0] * p[3] for p in points) / sum(p[3] for p in points)
    ranked = sorted(points, key=lambda p: math.hypot((p[1] - cx) * 0.63, p[0] - cy))
    total, kept, acc = sum(p[3] for p in points), [], 0
    for p in ranked:
        kept.append(p); acc += p[3]
        if acc >= core_share * total:
            break
    lats = [p[0] for p in kept]; lons = [p[1] for p in kept]
    lon0, lon1 = min(lons) - pad / 0.63, max(lons) + pad / 0.63
    lat0, lat1 = min(lats) - pad, max(lats) + pad
    # page shape: roughly 4:5 (width:height in km)
    w_km = (lon1 - lon0) * 111 * 0.63; h_km = (lat1 - lat0) * 111
    if w_km < h_km * 0.8:
        grow = (h_km * 0.8 - w_km) / (111 * 0.63) / 2; lon0 -= grow; lon1 += grow
    elif h_km < w_km / 0.8:
        grow = (w_km / 0.8 - h_km) / 111 / 2; lat0 -= grow; lat1 += grow
    return lon0, lon1, lat0, lat1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("ged", help="the GEDCOM file")
    ap.add_argument("--members", required=True,
                    help="generations.json written by arbasoen's local/run_local.py")
    ap.add_argument("--from-gen", type=int, default=3)
    ap.add_argument("--out", default=os.environ.get("ARBASOEN_INCLUDES") or "maps",
                    help="output folder (default $ARBASOEN_INCLUDES, else ./maps)")
    ap.add_argument("--name", default="herkomst_kaart")
    a = ap.parse_args(argv)

    people, families = gm.parse(a.ged)
    gm.build_lookup(people, families)
    gens = json.load(open(a.members))
    refs = sorted({r for g, rs in gens.items() if int(g) >= a.from_gen for r in rs})

    groups = collections.defaultdict(list)
    missing, how, years = 0, collections.Counter(), []
    for r in refs:
        o = gm.origin(people[r], families)
        if not o:
            missing += 1; continue
        name, lat, lon, kind = o
        how[kind] += 1
        groups[(round(lat, 3), round(lon, 3))].append((r, name))
        years += [s["year"] for s in people[r]["ev"].values() if s.get("year")]
    # one dot per spot; spelling variants (Balen, Baelen) share it, the most common name wins
    points = [(lat, lon, collections.Counter(nm for _, nm in m).most_common(1)[0][0], len(m))
              for (lat, lon), m in groups.items()]
    lon0, lon1, lat0, lat1 = frame_for(points)
    inside = [p for p in points if lon0 <= p[1] <= lon1 and lat0 <= p[0] <= lat1]
    outside = collections.Counter()
    for p in points:
        if p not in inside:
            outside[p[2]] += p[3]

    fig = plt.figure(figsize=(6.3, 7.6))
    ax = fig.add_axes([0.02, 0.08, 0.96, 0.84])
    big = (lon0 - 1, lon1 + 1, lat0 - 1, lat1 + 1)
    ax.set_facecolor(gm.SEA)
    gm.draw_polys(ax, gm.load_features("ne_10m_admin_0_countries", big),
                  facecolor=gm.LAND, edgecolor="none", zorder=1)
    sb = json.load(open(os.path.join(gm.BASEMAP, "statbel_boundaries.json")))
    def clip(segs):
        return [s for s in segs if lon0 - .05 <= s[0][0] <= lon1 + .05
                and lat0 - .05 <= s[0][1] <= lat1 + .05]
    for lvl, (w, c) in LINE_STYLE.items():
        ax.add_collection(LineCollection(clip(sb["lines"][lvl]), linewidths=w,
                                         colors=c, zorder=2 + list(LINE_STYLE).index(lvl) * .1))
    # Dutch side: the 2000 map's land outline from Natural Earth is enough here
    ax.set_xlim(lon0, lon1); ax.set_ylim(lat0, lat1)
    ax.set_aspect(1 / math.cos(math.radians((lat0 + lat1) / 2)))
    ax.set_xticks([]); ax.set_yticks([])
    for s in ax.spines.values():
        s.set_edgecolor("#8a8578"); s.set_linewidth(0.6)

    # grey names of municipalities without ancestors, for orientation
    dot_names = {p[2].lower() for p in inside}
    seen = set()
    for code, lab in sorted(sb["labels"].items()):
        if not code.endswith("A") or lab["munty"] in seen:
            continue
        seen.add(lab["munty"])
        if lab["munty"].lower() in dot_names:
            continue
        fx = (lab["lon"] - lon0) / (lon1 - lon0); fy = (lab["lat"] - lat0) / (lat1 - lat0)
        busy = ((fx > 0.76 and fy < 0.22) or (fx > 0.78 and fy > 0.72)      # legend, inset
                or False)
        near_dot = any(abs(lab["lon"] - p[1]) < (lon1 - lon0) * .05 and
                       abs(lab["lat"] - p[0]) < (lat1 - lat0) * .025 for p in inside)
        if not busy and not near_dot and 0.02 < fx < 0.98 and 0.02 < fy < 0.98:
            ax.text(lab["lon"], lab["lat"], lab["munty"], fontsize=5.6, color="#9a9384",
                    ha="center", va="center", fontstyle="italic", fontfamily="serif", zorder=3)

    base = 6.0
    dots = []
    for lat, lon, name, n in inside:
        area = base * n
        ax.scatter([lon], [lat], s=area, color=gm.DOT, alpha=0.75, edgecolors="white",
                   linewidths=0.6, zorder=5)
        dots.append((name, lon, lat, n, math.sqrt(area / math.pi)))
    fig.canvas.draw()
    gm.place_labels(ax, dots, fig, 1)

    # legend
    for i, n in enumerate((1, 10, 50)):
        y = lat0 + (lat1 - lat0) * (0.05 + i * 0.065)
        ax.scatter([lon1 - (lon1 - lon0) * 0.2], [y], s=base * n, color=gm.DOT, alpha=0.75,
                   edgecolors="white", linewidths=0.6, zorder=7)
        ax.text(lon1 - (lon1 - lon0) * 0.14, y, f"{n} {'voorouder' if n == 1 else 'voorouders'}",
                fontsize=6.3, va="center", fontfamily="serif", color=gm.INK, zorder=7)

    # inset: where the frame lies
    ins = fig.add_axes([0.70, 0.70, 0.27, 0.21])
    ib = (2.3, 7.4, 49.4, 53.7)
    ins.set_facecolor(gm.SEA)
    gm.draw_polys(ins, gm.load_features("ne_10m_admin_0_countries", ib),
                  facecolor=gm.LAND, edgecolor="#8a8578", linewidth=0.4, zorder=1)
    ins.add_patch(Rectangle((lon0, lat0), lon1 - lon0, lat1 - lat0, fill=False,
                            edgecolor=gm.DOT, linewidth=1.0, zorder=3))
    ins.set_xlim(ib[0], ib[1]); ins.set_ylim(ib[2], ib[3])
    ins.set_aspect(1 / math.cos(math.radians(51.5))); ins.set_xticks([]); ins.set_yticks([])
    for s in ins.spines.values():
        s.set_edgecolor("#8a8578"); s.set_linewidth(0.5)

    placed = sum(p[3] for p in inside)
    years = sorted(years)
    span = f", {years[0]}-{years[-1]}" if years else ""
    fig.text(0.02, 0.965, "Herkomst van de voorouders", fontsize=15, fontfamily="serif",
             color=gm.INK, ha="left", va="center")
    fig.text(0.02, 0.938, f"{len(refs)} voorouders vanaf generatie {a.from_gen}{span}: "
             f"één stip per plaats, groter bij meer voorouders",
             fontsize=7.5, fontfamily="serif", color="#555", ha="left", va="center")
    foot = (f"{placed} op de kaart"
            + (f", {sum(outside.values())} daarbuiten ("
               + ", ".join(f"{p} {n}" for p, n in outside.most_common()) + ")" if outside else "")
            + (f", {missing} zonder bruikbare plaats" if missing else "")
            + f". Plaats van doop of geboorte ({how['origin']}), anders huwelijk "
              f"({how['marriage']}) of overlijden ({how['death']}). Grijze lijnen: "
              f"deelgemeenten (dun) en gemeenten (Statbel, 2024).")
    fig.text(0.02, 0.045, foot, fontsize=6.3, fontfamily="serif", color="#555",
             ha="left", va="center", wrap=True)

    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, a.name)
    fig.savefig(path + ".pdf"); fig.savefig(path + ".png", dpi=200)
    print(f"{len(refs)} ancestors, {placed} on map, {sum(outside.values())} outside "
          f"({dict(outside.most_common(6))}), {missing} without place -> {path}.pdf")


if __name__ == "__main__":
    sys.exit(main())
