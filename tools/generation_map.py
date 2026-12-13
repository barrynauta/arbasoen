#!/usr/bin/env python3
"""
generation_map.py - one map per generation: where the ancestors come from.

For every direct-line ancestor of the root person in a generation, take ONE
place, the place of origin:

    baptism / birth  ->  else marriage  ->  else death / burial

using the coordinates MacFamilyTree writes into the GEDCOM (2 PLAC / 3 MAP /
4 LATI / 4 LONG). People sharing a place become one dot whose AREA grows with
the number of people, so 1, 2, 5 and 20 stay comparable. Vague places (a
province or country only) are left out and counted in the footnote; places
outside the map frame are listed in a corner box instead of stretching the map.

Base map: the Netherlands from the RCE/Deltares palaeogeographic maps of
1500, 1850 or 2000 AD (P. Vos, CC-BY 4.0), chosen by the generation's middle
year; neighbouring countries from Natural Earth 1:10m. All GeoJSON in
tools/basemap/, fetched once with fetch_basemap.py (not in git).

Generation numbers follow the book: the root person is Generatie 1.

Usage:
    generation_map.py tree.ged --root @I1@ --gen 11 [--out DIR]
    generation_map.py tree.ged --root @I1@ --all   # every generation with 3+ placed people
    generation_map.py tree.ged --all --book        # PDFs generatie_NN_kaart.pdf into the
                                                   # book's includes/ (--includes or
                                                   # $ARBASOEN_INCLUDES), people per generation
                                                   # from local/build/generations.json
                                                   # (written by local/run_local.py)
"""

from __future__ import annotations

import argparse, collections, glob, json, math, os, re, sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon

HERE = os.path.dirname(os.path.abspath(__file__))
ARBASOEN_MEMBERS = os.path.join(HERE, "..", "local", "build", "generations.json")
BASEMAP = os.path.join(HERE, "basemap")

# Main frame: the Netherlands plus a margin into Belgium and Germany.
FRAME = (3.25, 7.35, 50.70, 53.62)          # lon_min, lon_max, lat_min, lat_max
ORIGIN = ("CHR", "BAPM", "BIRT")
LATER = ("DEAT", "BURI")
# A place whose first (city) part is empty or one of these says nothing useful.
VAGUE = {"", "netherlands", "nederland", "nld", "holland", "friesland",
         "groningen province", "noord-holland", "zuid-holland", "gelderland",
         "overijssel", "drenthe", "utrecht province", "zeeland", "germany",
         "belgium", "deutschland", "north holland", "south holland"}

INK = "#2b2b2b"
DOT = "#b5452e"           # one accent colour, prints well in grey too
LAND = "#f3f0e8"
SEA = "#dfe8ee"
OTHER_LAND = "#e9e6de"


# ---------------------------------------------------------------- GEDCOM

def coord(value):
    """'N52.708333' / 'E5.27' / 'W1.5' -> signed float."""
    value = value.strip()
    sign = -1 if value[:1] in "SW" else 1
    return sign * float(value.lstrip("NSEW"))


def parse(path):
    raw = open(path, encoding="utf-8", errors="replace").read()
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    people, families = {}, {}
    cur = kind = section = slot = None
    for text in raw.split("\n"):
        m = re.match(r"^(\d+)\s+(@[^@]+@)?\s*(\S+)?(?:\s(.*))?$", text)
        if not m:
            continue
        lvl, xref, tag, val = m.groups()
        val = (val or "").strip()
        if lvl == "0":
            what = (val or tag or "").strip()
            if xref and what == "INDI":
                cur, kind = people.setdefault(xref, {"name": "", "ev": {}, "fams": []}), "I"
            elif xref and what == "FAM":
                cur, kind = families.setdefault(xref, {"husb": None, "wife": None,
                                                      "chil": [], "ev": {}}), "F"
            else:
                cur = kind = None
            section = slot = None
        elif cur is None:
            continue
        elif lvl == "1":
            section, slot = tag, None
            if kind == "I" and tag == "NAME" and not cur["name"]:
                cur["name"] = val.replace("/", "").strip()
            elif kind == "I" and tag == "FAMS":
                cur["fams"].append(val)
            elif kind == "F" and tag in ("HUSB", "WIFE"):
                cur[tag.lower()] = val
            elif kind == "F" and tag == "CHIL":
                cur["chil"].append(val)
            if tag in ORIGIN + LATER + ("MARR",) and tag not in cur["ev"]:
                slot = cur["ev"][tag] = {"place": None, "lat": None, "lon": None, "year": None}
        elif slot is None:
            continue
        elif lvl == "2" and tag == "PLAC":
            slot["place"] = val
        elif lvl == "2" and tag == "DATE":
            y = re.search(r"(\d{4})", val)
            slot["year"] = int(y.group(1)) if y else None
        elif lvl == "4" and tag == "LATI":
            slot["lat"] = coord(val)
        elif lvl == "4" and tag == "LONG":
            slot["lon"] = coord(val)
    return people, families


def ancestors(people, families, root, max_depth=30):
    """depth -> set of people, walking every path up from root as arbasoen's
    ahnentafel does: with pedigree collapse one person can sit in several
    generations, and is counted in each. Depth 0 is the root, which the book
    calls Generatie 1."""
    child_of = collections.defaultdict(list)
    for fid, f in families.items():
        for c in f["chil"]:
            child_of[c].append(fid)
    gens = collections.defaultdict(set)
    gens[0].add(root)
    frontier = {root}
    for d in range(1, max_depth):
        nxt = set()
        for ref in frontier:
            for fid in child_of.get(ref, [])[:1]:      # first parent family, as arbasoen
                for parent in (families[fid]["husb"], families[fid]["wife"]):
                    if parent:
                        nxt.add(parent)
        if not nxt:
            break
        gens[d] = nxt
        frontier = nxt
    return gens


# Words MacFamilyTree sometimes holds in the town field instead of a town.
NOT_A_TOWN = {"evangelisch", "gereformeerd", "katholiek", "rooms-katholiek",
              "lutheran", "luthers", "hervormd", "doopsgezind"}
# Geocodes MacFamilyTree is known to get wrong (all three land on its 'Holland'
# default point 52.33 N 4.83 E):
FIXED = {"woerden": (52.086, 4.883), "gouda": (52.012, 4.709),
         "moordrecht": (51.984, 4.668)}
HOLLAND_DEFAULT = (52.33, 4.83)
LOOKUP = {}          # town -> (lat, lon), filled by build_lookup()
CITY_OF_PROVINCE_NAME = {}   # 'antwerp' -> the city's (lat, lon), from 'Antwerp, , Antwerp, Belgium'


def city(place):
    parts = [p.strip() for p in (place or "").split(",")]
    if parts and parts[0].lower() in NOT_A_TOWN and len(parts) > 1:
        return parts[1]
    return parts[0] if parts else ""


def build_lookup(people, families):
    """Town -> most common coordinates over all events, for places stored
    without coordinates and for the known wrong ones."""
    votes = collections.defaultdict(collections.Counter)
    city_votes = collections.defaultdict(collections.Counter)
    for rec in list(people.values()) + list(families.values()):
        for s in rec["ev"].values():
            if s["place"] and s["lat"] is not None:
                parts = [p.strip() for p in s["place"].split(",")]
                if city(s["place"]).lower() in PROVINCES:
                    if len(parts) >= 3 and parts[2]:          # the city, written out in full
                        city_votes[city(s["place"]).lower()][(s["lat"], s["lon"])] += 1
                    continue
                c = (round(s["lat"], 3), round(s["lon"], 3))
                if (round(c[0], 2), round(c[1], 2)) == HOLLAND_DEFAULT:
                    continue
                votes[city(s["place"]).lower()][c] += 1
    LOOKUP.clear()
    LOOKUP.update({t: v.most_common(1)[0][0] for t, v in votes.items()})
    CITY_OF_PROVINCE_NAME.clear()
    CITY_OF_PROVINCE_NAME.update({t: v.most_common(1)[0][0] for t, v in city_votes.items()})
    LOOKUP.update(FIXED)


# A province name in the town field with the province field empty: MFT then
# geocodes the province ('Antwerp, , , Belgium' = 4.83 E 51.17 N), but in these
# trees it usually means the city. Use the city's coordinates from a
# fully written place of the same name; with no such place it stays unusable.
PROVINCES = {"antwerp", "antwerpen", "limburg", "brabant", "noord-brabant", "north brabant",
             "vlaams-brabant", "oost-vlaanderen", "west-vlaanderen", "luik", "namen",
             "henegouwen", "luxemburg"}


def locate(slot):
    """(town, lat, lon) for a usable slot, else None."""
    if not slot or not slot["place"]:
        return None
    town = city(slot["place"])
    parts = [p.strip() for p in slot["place"].split(",")]
    if town.lower() in VAGUE:
        return None
    if town.lower() in PROVINCES and (len(parts) < 3 or not parts[2]):
        hit = CITY_OF_PROVINCE_NAME.get(town.lower())
        return (town,) + hit if hit else None
    key = town.lower()
    if key in FIXED:
        return (town,) + FIXED[key]
    if slot["lat"] is not None:
        if (round(slot["lat"], 2), round(slot["lon"], 2)) == HOLLAND_DEFAULT and key in LOOKUP:
            return (town,) + LOOKUP[key]
        return town, slot["lat"], slot["lon"]
    if key in LOOKUP:
        return (town,) + LOOKUP[key]
    return None


def origin(person, families):
    """(place, lat, lon, how) of the first usable event, or None."""
    for tag in ORIGIN:
        hit = locate(person["ev"].get(tag))
        if hit:
            return hit + ("origin",)
    for fid in person["fams"]:
        hit = locate(families.get(fid, {}).get("ev", {}).get("MARR"))
        if hit:
            return hit + ("marriage",)
    for tag in LATER:
        hit = locate(person["ev"].get(tag))
        if hit:
            return hit + ("death",)
    return None


# ---------------------------------------------------------------- base map

def load_features(name, bbox):
    """[(properties, [exterior, hole, hole...]), ...] for polygons in bbox."""
    lon0, lon1, lat0, lat1 = bbox
    data = json.load(open(os.path.join(BASEMAP, name + ".geojson")))
    out = []
    for f in data["features"]:
        g = f["geometry"]
        if not g or g["type"] not in ("Polygon", "MultiPolygon"):
            continue
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        for rings in polys:
            xs = [p[0] for p in rings[0]]; ys = [p[1] for p in rings[0]]
            if max(xs) < lon0 or min(xs) > lon1 or max(ys) < lat0 or min(ys) > lat1:
                continue
            out.append((f["properties"], rings))
    return out


def _area(ring):
    return sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1])) / 2


def rings_path(rings):
    """One Path for a polygon with holes: exterior counter-clockwise, holes
    clockwise, so the default non-zero fill leaves the holes open."""
    from matplotlib.path import Path
    verts, codes = [], []
    for k, ring in enumerate(rings):
        ring = [tuple(p[:2]) for p in ring]
        ccw = _area(ring) > 0
        if (k == 0) != ccw:
            ring = ring[::-1]
        verts += ring + [ring[0]]
        codes += [Path.MOVETO] + [Path.LINETO] * (len(ring) - 1) + [Path.CLOSEPOLY]
    return Path(verts, codes)


# RCE/Deltares palaeogeographic maps (P. Vos, Atlas van Nederland in het
# Holoceen, CC-BY 4.0), fetched from the RCE WFS as GeoJSON in EPSG:4326.
EPOCHS = (1500, 1850, 2000)
WATER = {"binnenwater", "buitenwater"}
TIDAL = {"getijdenzone"}
TIDAL_COLOUR = "#e8eee9"


def epoch_for(year):
    """Which dated map fits a generation whose middle year is `year`:
    before 1650 the 1500 map (Noord-Holland lakes still water), until the
    Zuiderzee was closed in 1932 the 1850 map, after that today's."""
    if year is None or year >= 1932:
        return 2000
    return 1500 if year < 1650 else 1850


def draw_polys(ax, items, **style):
    from matplotlib.collections import PatchCollection
    from matplotlib.patches import PathPatch
    patches = [PathPatch(rings_path(rings)) for _, rings in items]
    if patches:
        ax.add_collection(PatchCollection(patches, **style))


def draw_base(ax, bbox, epoch):
    ax.set_facecolor(SEA)
    countries = load_features("ne_10m_admin_0_countries", bbox)
    # neighbours from Natural Earth; the Netherlands itself from the dated map
    draw_polys(ax, [c for c in countries if c[0].get("ADM0_A3") != "NLD"],
               facecolor=OTHER_LAND, edgecolor="#8a8578", linewidth=0.4, zorder=1)
    paleo = load_features(f"rce_paleogeografie{epoch}nc", bbox)
    land = [f for f in paleo if f[0]["legenda"] not in WATER | TIDAL | {"buitenland"}]
    draw_polys(ax, land, facecolor=LAND, edgecolor=LAND, linewidth=0.3, zorder=2)
    draw_polys(ax, [f for f in paleo if f[0]["legenda"] in TIDAL],
               facecolor=TIDAL_COLOUR, edgecolor="none", zorder=3)
    draw_polys(ax, [f for f in paleo if f[0]["legenda"] in WATER],
               facecolor=SEA, edgecolor="none", zorder=3)
    # rivers of the same epoch
    data = json.load(open(os.path.join(BASEMAP, "rce_paleogeografie_waterlopen.geojson")))
    for f in data["features"]:
        if f["properties"].get("jaar2") != epoch:
            continue
        g = f["geometry"]
        lines = g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]
        for line in lines:
            ax.plot([p[0] for p in line], [p[1] for p in line], color="#b7cbd6",
                    linewidth=0.35, zorder=3.5, solid_capstyle="round")
    # national border on top, thin
    draw_polys(ax, [c for c in countries if c[0].get("ADM0_A3") != "NLD"],
               facecolor="none", edgecolor="#8a8578", linewidth=0.45, zorder=4)


# ---------------------------------------------------------------- labels

def place_labels(ax, dots, fig, min_people):
    """Greedy: biggest first, try four positions, skip if it would overlap."""
    renderer = fig.canvas.get_renderer()
    taken = []
    for name, lon, lat, n, r_pts in sorted(dots, key=lambda d: -d[3]):
        if n < min_people:
            continue
        for dx, dy, ha, va in ((1, 0, "left", "center"), (-1, 0, "right", "center"),
                               (0, 1, "center", "bottom"), (0, -1, "center", "top")):
            off = r_pts + 2.5
            t = ax.annotate(f"{name} {n}" if n > 1 else name, (lon, lat),
                            xytext=(dx * off, dy * off), textcoords="offset points",
                            ha=ha, va=va, fontsize=6.3, color=INK, zorder=6,
                            fontfamily="serif")
            bb = t.get_window_extent(renderer).expanded(1.05, 1.15)
            inside = ax.get_window_extent(renderer).contains(bb.x0, bb.y0) and \
                     ax.get_window_extent(renderer).contains(bb.x1, bb.y1)
            if inside and not any(bb.overlaps(o) for o in taken):
                taken.append(bb)
                break
            t.remove()


# ---------------------------------------------------------------- map

def make_map(gen, people, families, gens, out_dir, min_label=2, epoch=None,
             book=False, min_people=3):
    """gen is the book's number (Generatie gen = depth gen-1)."""
    refs = sorted(gens.get(gen - 1, ()))
    if not refs:
        return None
    lon0, lon1, lat0, lat1 = FRAME
    groups = collections.defaultdict(list)        # (city, rounded lat/lon) -> refs
    outside = collections.Counter()
    missing, how = 0, collections.Counter()
    years = []
    for r in refs:
        o = origin(people[r], families)
        if not o:
            missing += 1
            continue
        name, lat, lon, kind = o
        how[kind] += 1
        for s in people[r]["ev"].values():
            if s.get("year"):
                years.append(s["year"])
        if lon0 <= lon <= lon1 and lat0 <= lat <= lat1:
            groups[(round(lat, 2), round(lon, 2))].append((r, name))
        else:
            outside[name] += 1

    if sum(len(m) for m in groups.values()) < min_people:
        return None
    mid = sorted(years)[len(years) // 2] if years else None
    epoch = epoch or epoch_for(mid)
    fig = plt.figure(figsize=(6.3, 7.4))
    ax = fig.add_axes([0.02, 0.07, 0.96, 0.86])
    draw_base(ax, (lon0 - 1, lon1 + 1, lat0 - 1, lat1 + 1), epoch)
    ax.set_xlim(lon0, lon1); ax.set_ylim(lat0, lat1)
    ax.set_aspect(1 / math.cos(math.radians((lat0 + lat1) / 2)))
    ax.set_xticks([]); ax.set_yticks([])
    for s in ax.spines.values():
        s.set_edgecolor("#8a8578"); s.set_linewidth(0.6)

    base = 9.0                                   # marker area (pt^2) for one person
    dots = []
    for (lat, lon), members in groups.items():
        n = len(members)
        name = collections.Counter(nm for _, nm in members).most_common(1)[0][0]
        area = base * n
        ax.scatter([lon], [lat], s=area, color=DOT, alpha=0.72,
                   edgecolors="white", linewidths=0.5, zorder=5)
        dots.append((name, lon, lat, n, math.sqrt(area / math.pi)))
    fig.canvas.draw()
    place_labels(ax, dots, fig, min_label)

    placed = sum(len(m) for m in groups.values())
    span = f", {min(years)}-{max(years)}" if years else ""
    if not book:   # in the book the section heading already says it
        fig.text(0.02, 0.965, f"Generatie {gen}", fontsize=15, fontfamily="serif",
                 color=INK, ha="left", va="center")
    fig.text(0.02, 0.938 if not book else 0.955,
             f"Herkomst van {len(refs)} voorouders{span}: één stip per plaats, "
             f"groter naarmate er meer mensen vandaan komen",
             fontsize=7.5, fontfamily="serif", color="#555", ha="left", va="center")

    # size legend
    for i, n in enumerate((1, 5, 20)):
        y = lat0 + 0.12 + i * 0.16
        ax.scatter([lon1 - 0.55], [y], s=base * n, color=DOT, alpha=0.72,
                   edgecolors="white", linewidths=0.5, zorder=7)
        ax.text(lon1 - 0.35, y, f"{n} {'persoon' if n == 1 else 'personen'}",
                fontsize=6.3, va="center", fontfamily="serif", color=INK, zorder=7)

    if outside:
        lines = [f"{p} {n}" for p, n in outside.most_common()]
        ax.text(lon0 + 0.06, lat1 - 0.06, "Buiten de kaart:\n" + "\n".join(lines),
                fontsize=6.3, va="top", ha="left", fontfamily="serif", color=INK,
                zorder=7, bbox=dict(boxstyle="round,pad=0.35", facecolor="white",
                                    edgecolor="#8a8578", linewidth=0.5))

    foot = (f"{placed} op de kaart"
            + (f", {sum(outside.values())} daarbuiten" if outside else "")
            + (f", {missing} zonder bruikbare plaats" if missing else "")
            + f". Plaats van doop of geboorte ({how['origin']}), anders huwelijk "
              f"({how['marriage']}) of overlijden ({how['death']}). "
              + (f"Water en kust rond {epoch}" if epoch < 2000 else "Water en kust van nu")
              + " (RCE/Deltares, P. Vos).")
    fig.text(0.02, 0.04, foot, fontsize=6.3, fontfamily="serif", color="#555",
             ha="left", va="center", wrap=True)

    os.makedirs(out_dir, exist_ok=True)
    base_name = os.path.join(out_dir, f"generatie_{gen:02d}_kaart")
    fig.savefig(base_name + ".pdf")
    if not book:
        fig.savefig(base_name + ".png", dpi=200)
    plt.close(fig)
    return base_name, len(refs), placed, sum(outside.values()), missing, how


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("ged", help="the GEDCOM file (with MacFamilyTree-style 3 MAP / 4 LATI / 4 LONG)")
    ap.add_argument("--gen", type=int, help="the book's generation number (root = 1)")
    ap.add_argument("--book", action="store_true",
                    help="book version: no big title, PDF only, written to the book's "
                         "includes/ folder (or --out) as generatie_NN_kaart.pdf")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--root", help="xref of the root person, e.g. @I1@ (not needed with --members)")
    ap.add_argument("--out", help="output folder (default ./maps, with --book the includes/ folder)")
    ap.add_argument("--includes", default=os.environ.get("ARBASOEN_INCLUDES"),
                    help="the book's includes/ folder for --book (default $ARBASOEN_INCLUDES)")
    ap.add_argument("--members",
                    help="generations.json written by arbasoen's local/run_local.py: map exactly "
                         "the people each chapter shows (default with --book)")
    ap.add_argument("--epoch", type=int, choices=EPOCHS,
                    help="force the dated base map (default: by the generation's middle year)")
    ap.add_argument("--min-label", type=int, default=2,
                    help="label places with at least this many people")
    a = ap.parse_args(argv)
    ged = a.ged
    people, families = parse(ged)
    members = a.members or (ARBASOEN_MEMBERS if a.book else None)
    if members:
        if not os.path.exists(members):
            ap.error(f"{members} not found: run arbasoen local/run_local.py first")
        if os.path.getmtime(members) < os.path.getmtime(ged):
            print(f"warning: {members} is older than {os.path.basename(ged)}; "
                  f"rerun arbasoen first so the maps match the chapters")
        gens = {int(g) - 1: set(refs) for g, refs in json.load(open(members)).items()}
    else:
        if not a.root:
            ap.error("give --root, or --members (or --book) to map the book's own people")
        gens = ancestors(people, families, a.root)
    build_lookup(people, families)
    todo = [d + 1 for d in sorted(gens)] if a.all else [a.gen]
    if todo == [None]:
        ap.error("give --gen N or --all")
    out = a.out
    if not out and a.book:
        if not a.includes:
            ap.error("--book needs --out, --includes or $ARBASOEN_INCLUDES")
        out = a.includes
    out = out or "maps"
    print(os.path.basename(ged))
    for g in todo:
        res = make_map(g, people, families, gens, out, a.min_label, a.epoch, a.book)
        if not res:
            print(f"gen {g:2d}: too few people with a place, no map")
            continue
        if res:
            path, n, placed, n_out, missing, how = res
            print(f"gen {g:2d}: {n:4d} people, {placed} on map, {n_out} outside, "
                  f"{missing} without place ({dict(how)}) -> {path}.pdf")


if __name__ == "__main__":
    sys.exit(main())
