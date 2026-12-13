#!/usr/bin/env python3
"""
prep_statbel.py - turn Statbel's statistical sectors into a light Belgian
base map for the village-level maps of region_map.py.

Input:  sh_statbel_statistical_sectors_3812_<date>.geojson (Statbel open data,
        statbel.fgov.be/en/open-data, Belgian Lambert 2008 = EPSG:3812).
Output: basemap/statbel_boundaries.json with
          lines[level] = boundary segments (lon/lat) between neighbouring
                         deelgemeenten ('sub'), gemeenten ('munty'),
                         provinces ('prov') and the outer border ('country')
          labels       = deelgemeente -> name, gemeente, centre (lon, lat)

No geometry library: EPSG:3812 is a Lambert conformal conic on GRS80
(ETRS89, the same as WGS84 at map scale), inverted with the EPSG formulas.
Boundaries come from edge counting: an edge that two sectors share belongs to
a boundary at a level only when the two sectors differ at that level.

Usage:  prep_statbel.py <sectors.geojson> [--bbox 2.5,49.4,6.5,51.6]
"""

from __future__ import annotations

import argparse, collections, json, math, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "basemap", "statbel_boundaries.json")

# EPSG:3812 Belgian Lambert 2008
A, F_INV = 6378137.0, 298.257222101
E = math.sqrt(2 / F_INV - 1 / F_INV ** 2)
PHI1, PHI2 = math.radians(49 + 50 / 60), math.radians(51 + 10 / 60)
PHI0, LAM0 = math.radians(50 + 47 / 60 + 52.134 / 3600), math.radians(4 + 21 / 60 + 33.177 / 3600)
FE, FN = 649328.0, 665262.0


def _m(phi):
    return math.cos(phi) / math.sqrt(1 - (E * math.sin(phi)) ** 2)


def _t(phi):
    s = E * math.sin(phi)
    return math.tan(math.pi / 4 - phi / 2) / ((1 - s) / (1 + s)) ** (E / 2)


N = (math.log(_m(PHI1)) - math.log(_m(PHI2))) / (math.log(_t(PHI1)) - math.log(_t(PHI2)))
FF = _m(PHI1) / (N * _t(PHI1) ** N)
R0 = A * FF * _t(PHI0) ** N


def to_lonlat(x, y):
    dx, dy = x - FE, R0 - (y - FN)
    r = math.copysign(math.hypot(dx, dy), N)
    t = (r / (A * FF)) ** (1 / N)
    lam = math.atan2(dx, dy) / N + LAM0
    phi = math.pi / 2 - 2 * math.atan(t)
    for _ in range(8):
        s = E * math.sin(phi)
        phi = math.pi / 2 - 2 * math.atan(t * ((1 - s) / (1 + s)) ** (E / 2))
    return round(math.degrees(lam), 5), round(math.degrees(phi), 5)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("sectors")
    ap.add_argument("--bbox", default="2.5,49.4,6.5,51.6")
    a = ap.parse_args(argv)
    lon0, lat0, lon1, lat1 = map(float, a.bbox.split(","))

    # check the projection on a known point: Brussels Grand-Place
    # (EPSG:3812 about 649328 E, 665262 N is the false origin near Uccle)
    lon, lat = to_lonlat(FE, FN)
    assert abs(lon - 4.3592) < 1e-3 and abs(lat - 50.7978) < 1e-3, (lon, lat)

    data = json.load(open(a.sectors))
    edges = collections.defaultdict(list)          # edge -> [(sub, munty, prov), ...]
    centre = collections.defaultdict(lambda: [0.0, 0.0, 0])
    names = {}
    for f in data["features"]:
        p = f["properties"]
        key = (p["cd_sub_munty"], p["cd_munty_refnis"], p["cd_prov_refnis"] or p["cd_rgn_refnis"])
        names[p["cd_sub_munty"]] = (p["tx_sub_munty_nl"] or p["tx_sub_munty_fr"],
                                    p["tx_munty_descr_nl"] or p["tx_munty_descr_fr"])
        g = f["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        for rings in polys:
            for ring in rings:
                pts = [to_lonlat(x, y) for x, y in ring]
                for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                    if (x0, y0) == (x1, y1):
                        continue
                    if not (lon0 <= x0 <= lon1 and lat0 <= y0 <= lat1):
                        continue
                    e = ((x0, y0), (x1, y1)) if (x0, y0) < (x1, y1) else ((x1, y1), (x0, y0))
                    edges[e].append(key)
                c = centre[p["cd_sub_munty"]]
                w = p.get("ms_area_ha") or 1
                xs = sum(q[0] for q in pts) / len(pts); ys = sum(q[1] for q in pts) / len(pts)
                c[0] += xs * w; c[1] += ys * w; c[2] += w

    lines = {"sub": [], "munty": [], "prov": [], "country": []}
    for e, keys in edges.items():
        seg = [list(e[0]), list(e[1])]
        if len(keys) == 1:
            lines["country"].append(seg)
            continue
        k0, k1 = keys[0], keys[1]
        if k0[2] != k1[2]:
            lines["prov"].append(seg)
        elif k0[1] != k1[1]:
            lines["munty"].append(seg)
        elif k0[0] != k1[0]:
            lines["sub"].append(seg)
    labels = {code: {"name": names[code][0].title(), "munty": names[code][1],
                     "lon": round(c[0] / c[2], 4), "lat": round(c[1] / c[2], 4)}
              for code, c in centre.items() if c[2]}
    json.dump({"source": os.path.basename(a.sectors), "lines": lines, "labels": labels},
              open(OUT, "w"), separators=(",", ":"))
    print({k: len(v) for k, v in lines.items()}, len(labels), "deelgemeenten ->", OUT,
          f"{os.path.getsize(OUT) / 1e6:.1f} MB")


if __name__ == "__main__":
    sys.exit(main())
