#!/usr/bin/env python3
"""
scan_candidates.py [RESULTS.json] [--includes DIR] [--status A,B] [--out list.md]
                   [--json rows.json] [--download DIR]

From an openarch_check.py results file, list the index scans for events that
were CONFIRMED / CONSISTENT / SUGGEST (or --status) on direct ancestors: the
deed page, the full-size scan URL, a filename in the arbasoen style
(YYYYMMDD_type_names.jpg) and the includes/<id>.tex the scan belongs on.
Placement rule: a person's own record goes on that person's page; a marriage
on the husband's page, or on the wife's when he is not an ancestor.

Records that already have a scan of the same date and kind in the book's
includes/ folder (--includes, or $ARBASOEN_INCLUDES) are left out.

--json writes the rows for place_scans.py and transcript_notes.py.
--download DIR saves the full-size scans there for cropping. Nothing is ever
written to includes/ or the GEDCOM.
"""
import argparse, json, os, re, sys, time, unicodedata, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import openarch_check as chk  # noqa: E402

ap = argparse.ArgumentParser(description="List index scans to add to the book.")
ap.add_argument("results", nargs="?", default=os.path.join(HERE, ".cache", "check_results_gra.json"),
                help="results JSON from openarch_check.py")
ap.add_argument("--includes", default=os.environ.get("ARBASOEN_INCLUDES"),
                help="the book's includes/ folder (default $ARBASOEN_INCLUDES)")
ap.add_argument("--status", default="CONFIRMED,CONSISTENT,SUGGEST")
ap.add_argument("--out")
ap.add_argument("--json", dest="json_out")
ap.add_argument("--download")
a = ap.parse_args()
if not a.includes:
    ap.error("give --includes DIR or set ARBASOEN_INCLUDES")
saved = json.load(open(a.results))
if not isinstance(saved, dict) or not saved.get("root"):
    ap.error("results file has no root person: run openarch_check.py with --root")
chk.load(saved["ged"], saved["archive"], saved["root"])
RESULTS = saved["results"]
OUT, DL, JSON_OUT = a.out, a.download, a.json_out
STATUSES = tuple(a.status.split(","))
INCLUDES = a.includes

TYPE = {"BIRT": "doop", "CHR": "doop", "BAPM": "doop", "MARR": "huwelijk", "DEAT": "overlijden", "BURI": "begravenis"}
ON_DISK = os.listdir(INCLUDES)
KEYWORDS = {"doop": ("doop", "geboorte"), "geboorte": ("doop", "geboorte"), "huwelijk": ("huw", "trouw", "ondertrouw"),
            "overlijden": ("overl", "begr"), "begravenis": ("overl", "begr")}


def doc_kind(event, found_type):
    t = (found_type or "").lower()
    if "geboorte" in t:
        return "geboorte"
    if "overlijden" in t:
        return "overlijden"
    if "begra" in t:
        return "begravenis"
    return TYPE[event]


def already_have(date_prefix, kind):
    """A scan for this date and kind of record is already in includes/ (on any page)."""
    return any(f.startswith(date_prefix) and any(k in f.lower() for k in KEYWORDS[kind]) for f in ON_DISK)


def slug(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def scan_url(ident):
    chk.record_people(ident)  # fills the show cache
    d = json.load(open(os.path.join(chk.SHOW_CACHE, ident + ".json")))
    d = d[0] if isinstance(d, list) else d
    sc = d.get("a2a_Source", {}).get("a2a_SourceAvailableScans", {}).get("a2a_Scan")
    if not sc:
        return None
    sc = sc[0] if isinstance(sc, list) else sc
    uri = chk._val(sc.get("a2a_Uri"))
    return re.sub(r"/thumb/[^/]+/", "/download/fullsize/", uri) if uri else None


def ymd(found):
    p = [int(x) for x in found.split("-")]
    return "%04d%02d%s" % (p[0], p[1] if len(p) > 1 else 0, "%02d" % p[2] if len(p) > 2 else "xx")


anc = chk.ancestors()
rows = []
for r in RESULTS:
    if r["status"] not in STATUSES or not r.get("url"):
        continue
    i = r["ref"]
    if i not in anc:
        continue
    ident = r.get("ident") or r["url"].rsplit("/", 1)[1]
    if r.get("arch"):
        chk.IDENT_ARCH[ident] = r["arch"]
    url = scan_url(ident)
    kind = doc_kind(r["event"], r.get("found_type"))
    if already_have(ymd(r["found"]).replace("xx", ""), kind):
        continue
    if r["event"] == "MARR":
        fam = next((f for e, d, p, f in chk.events_of(i) if e == "MARR" and d == r["tree"]), None)
        sp = chk.spouse(i, fam) if fam else None
        husb = re.search(r"\n1 HUSB (@[^@]+@)", chk.recs.get(fam or "", ""))
        husb = husb.group(1) if husb else None
        target = husb if husb in anc else i
        wife = sp if target == husb and sp != husb else (i if husb != i else sp)
        who = [chk.label(husb) if husb else "", chk.label(wife) if wife else ""]
        fname = f"{ymd(r['found'])}_{kind}_{slug(' '.join(w for w in who if w))}.jpg"
    else:
        target = i
        fname = f"{ymd(r['found'])}_{kind}_{slug(r['name'])}.jpg"
    rows.append(dict(r, scan=url, file=fname, tex=target.strip("@") + ".tex", target_name=chk.label(target)))

# one marriage confirmed on both partners: keep one row per record
seen, uniq = set(), []
for r in rows:
    if r["url"] in seen:
        continue
    seen.add(r["url"])
    uniq.append(r)
rows = uniq

L = ["| Event | Date | Goes on | Proposed file | Record | Scan |", "|---|---|---|---|---|---|"]
for r in rows:
    L.append(f"| {r['name']} {r['event']} | {r['found']} | {r['target_name']} `{r['tex']}` | `{r['file']}` | "
             f"[deed]({r['url']}) | " + (f"[scan]({r['scan']})" if r["scan"] else "no scan online") + " |")
md = "\n".join(L)
print(f"{len(rows)} records, {sum(1 for r in rows if r['scan'])} with a scan online", file=sys.stderr)
if OUT:
    open(OUT, "w").write(md + "\n")
else:
    print(md)

if JSON_OUT:
    json.dump(rows, open(JSON_OUT, "w"), ensure_ascii=False, indent=1)

if DL:
    os.makedirs(DL, exist_ok=True)
    for r in rows:
        if not r["scan"]:
            continue
        path = os.path.join(DL, r["file"])
        if os.path.exists(path):
            continue
        with urllib.request.urlopen(r["scan"], timeout=60) as resp:
            open(path, "wb").write(resp.read())
        time.sleep(0.5)
    print("downloaded to", DL, file=sys.stderr)
