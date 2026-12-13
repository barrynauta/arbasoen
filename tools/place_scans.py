#!/usr/bin/env python3
"""
place_scans.py ROWS.json SCANDIR [--includes DIR] [--skip substr,substr] [--dry-run]

Places cropped scans (from scan_candidates.py --json/--download) in the
arbasoen book: copies SCANDIR/<file> to includes/ and inserts a source note
(verbatim block) and a figure into the target includes/<id>.tex, in date order
(before the first figure dated later). Creates the .tex when the person has
none yet. Never overwrites an existing scan file; a row whose file is already
referenced in its .tex is skipped. The notes are in Dutch, like the book.

includes/ is --includes DIR or $ARBASOEN_INCLUDES. Run with --dry-run first.
"""
import argparse, json, os, re, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
SHOW_CACHE = os.path.join(HERE, ".cache", "openarch_show")
MONTHS_NL = "januari februari maart april mei juni juli augustus september oktober november december".split()

ap = argparse.ArgumentParser(description="Place cropped scans in the book's includes/.")
ap.add_argument("rows", help="rows JSON from scan_candidates.py --json")
ap.add_argument("scandir", help="folder with the cropped scans, named as in the rows")
ap.add_argument("--includes", default=os.environ.get("ARBASOEN_INCLUDES"))
ap.add_argument("--skip", default="", help="comma-separated parts of file names to leave out")
ap.add_argument("--dry-run", action="store_true")
_a = ap.parse_args()
if not _a.includes:
    ap.error("give --includes DIR or set ARBASOEN_INCLUDES")
INCLUDES, ROWS, SCANDIR, DRY = _a.includes, _a.rows, _a.scandir, _a.dry_run
SKIP = [s.strip().lower() for s in _a.skip.split(",") if s.strip()]


def val(x):
    while isinstance(x, dict) and len(x) == 1:
        x = list(x.values())[0]
    return x


PORTALS = {"gra": "AlleGroningers", "frl": "AlleFriezen", "nha": "Noord-Hollands Archief", "wfa": "Westfries Archief",
           "wat": "Waterlands Archief", "hua": "Het Utrechts Archief", "sha": "Streekarchief Langstraat Heusden Altena",
           "snv": "Streekarchief Noord-Veluwe", "elo": "Erfgoed Leiden", "srt": "Stadsarchief Rotterdam",
           "saa": "Stadsarchief Amsterdam", "gld": "Gelders Archief", "bhi": "BHIC", "raa": "Regionaal Archief Alkmaar"}


def portal(url):
    m = re.search(r"openarchieven\.nl/([a-z]+):", url)
    if m:
        return PORTALS.get(m.group(1), "Open Archives, " + m.group(1))
    return "AlleGroningers"


def source_lines(url):
    ident = url.rsplit("/", 1)[1].split(":")[-1]
    d = json.load(open(os.path.join(SHOW_CACHE, ident + ".json")))
    d = d[0] if isinstance(d, list) else d
    s = d.get("a2a_Source", {})
    ref = s.get("a2a_SourceReference", {})
    place = val(s.get("a2a_SourcePlace")) or ""
    if isinstance(place, dict):  # {a2a_Country, a2a_Place}
        place = val(place.get("a2a_Place")) or ""
    book = val(ref.get("a2a_Book")) or val(s.get("a2a_SourceType")) or ""
    arch = val(ref.get("a2a_Archive"))
    inv = val(ref.get("a2a_RegistryNumber"))
    folio = val(ref.get("a2a_Folio"))
    akte = val(ref.get("a2a_DocumentNumber"))
    parts = [f"Collectie (toegang {arch})" if arch else "", f"inventarisnummer {inv}" if inv else "",
             f"folio {folio}" if folio else "", f"aktenummer {akte}" if akte and akte != arch else ""]
    return [f"{place}, {book}".strip(", "), ", ".join(p for p in parts if p), f"{url} (via {portal(url)})"]


def nl_date(found):
    p = [int(x) for x in found.split("-")]
    if len(p) == 3:
        return f"{p[2]} {MONTHS_NL[p[1] - 1]} {p[0]}"
    if len(p) == 2:
        return f"{MONTHS_NL[p[1] - 1]} {p[0]}"
    return str(p[0])


def caption(r):
    t = (r.get("found_type") or "").lower()
    place = r.get("found_place", "").replace("Kerkelijke gemeente ", "")
    names = re.sub(r"\.jpg$", "", r["file"]).split("_", 2)[2].replace("_", " ").title()
    when = nl_date(r["found"])
    if r["event"] == "MARR":
        partner = r["name"] if r["name"] != r["target_name"] else (r.get("others") or [""])[0]
        who = " en ".join(x for x in (r["target_name"], partner) if x) or names
        kind = "Huwelijkscontract" if "contract" in t else ("Huwelijksakte" if r["found"] >= "1811" else "Huwelijk")
        return f"{kind} {who}, {place} {when}"
    if "successie" in source_lines(r["url"])[0].lower():
        return f"Memorie van successie {r['name']}, {place.replace('Kantoor - ', 'kantoor ')}, overleden {when}"
    kind = {"geboorte": "Geboorteakte", "doop": "Doop", "overlijden": "Overlijdensakte", "begraven": "Begraven"}
    k = next((v for key, v in kind.items() if key in t), "Akte")
    return f"{k} {r['name']}, {place} {when}"


def unit(r):
    src = source_lines(r["url"])
    label = {"MARR": "Huw. contract" if "contract" in (r.get("found_type") or "").lower() else "Huwelijk", "BIRT": "Geboorte" if "geboorte" in (r.get("found_type") or "").lower() else "Doop",
             "CHR": "Doop", "BAPM": "Doop", "DEAT": "Overlijden", "BURI": "Begraven"}[r["event"]]
    place = r.get("found_place", "").replace("Kerkelijke gemeente ", "")
    if "successie" in src[0].lower():
        label = "Successie"
    v = ["\\begin{verbatim}", f"{label:<14}{nl_date(r['found'])}   {place}", f"{'Bron':<14}{src[0]}"]
    if src[1]:
        v.append(" " * 14 + src[1])
    v += [" " * 14 + src[2], "\\end{verbatim}"]
    f = ["\\begin{figure}[H]", "\t\\centering", f"\t\\includegraphics[width=\\linewidth]{{includes/{r['file']}}}",
         f"\t\\caption{{{caption(r)}}}", "\\end{figure}"]
    return "\n".join(v) + "\n\n" + "\n".join(f)


def insert_sorted(tex, block, datekey):
    """Insert before the first top-level block whose first includegraphics is dated later."""
    chunks = re.split(r"\n\s*\n", tex.strip("\n")) if tex.strip() else []
    # group a verbatim chunk with the figure that follows it
    units, k = [], 0
    while k < len(chunks):
        c = chunks[k]
        if c.lstrip().startswith("\\begin{verbatim}") and k + 1 < len(chunks) and "\\begin{figure}" in chunks[k + 1]:
            units.append(c + "\n\n" + chunks[k + 1])
            k += 2
        else:
            units.append(c)
            k += 1
    pos = len(units)
    for n, u in enumerate(units):
        m = re.search(r"includegraphics[^{]*\{includes/(\d{8})", u)
        if m and m.group(1) > datekey:
            pos = n
            break
    units.insert(pos, block)
    return "\n\n".join(units) + "\n"


rows = json.load(open(ROWS))
for r in rows:
    if any(s in r["file"].lower() for s in SKIP):
        print("skip (asked)  ", r["file"])
        continue
    src = os.path.join(SCANDIR, r["file"])
    dst = os.path.join(INCLUDES, r["file"])
    texp = os.path.join(INCLUDES, r["tex"])
    tex = open(texp).read() if os.path.exists(texp) else ""
    if f"includes/{r['file']}" in tex:
        print("already placed", r["file"])
        continue
    if not os.path.exists(src):
        print("MISSING scan  ", r["file"])
        continue
    if os.path.exists(dst):
        print("EXISTS in includes, not overwritten:", r["file"])
        continue
    new = insert_sorted(tex, unit(r), r["file"][:8].replace("x", "0"))
    print(("would place  " if DRY else "placed       ") + f"{r['file']} -> {r['tex']}" + ("" if tex else " (new .tex)"))
    if not DRY:
        shutil.copy2(src, dst)
        open(texp, "w").write(new)
