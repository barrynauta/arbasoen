#!/usr/bin/env python3
"""
transcript_notes.py ROWS.json [ROWS.json ...] [--includes DIR] [--evidence EVIDENCE.csv]
                    [--dry-run] [--show]

For confirmed index records on ancestors that have NO scan online, writes the
index transcript (people, roles, residence, age, occupation, remarks, source
reference and record link) as a text-only source note into the target
includes/<id>.tex, in date order. Skips records whose link is already in the
.tex, and, with --evidence (CSV: ref, event, date, evidence), events that
already have a transcript or citation. The notes are in Dutch, like the book.

Input rows come from scan_candidates.py --json. includes/ is --includes DIR or
$ARBASOEN_INCLUDES. Run with --dry-run (and --show) first.
"""
import argparse, csv, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
SHOW_CACHE = os.path.join(HERE, ".cache", "openarch_show")
MONTHS_NL = "januari februari maart april mei juni juli augustus september oktober november december".split()
ROLE_NL = {"bruidegom": "Bruidegom", "bruid": "Bruid", "kind": "Dopeling", "dopeling": "Dopeling", "geborene": "Kind",
           "vader": "Vader", "moeder": "Moeder", "overledene": "Overledene", "partner": "Partner",
           "vader van de bruidegom": "Vader bruidegom", "moeder van de bruidegom": "Moeder bruidegom",
           "vader van de bruid": "Vader bruid", "moeder van de bruid": "Moeder bruid"}
PORTAL = {"gra": "AlleGroningers", "frl": "AlleFriezen", "nha": "Noord-Hollands Archief", "wfa": "Westfries Archief",
          "wat": "Waterlands Archief", "hua": "Het Utrechts Archief", "sha": "Streekarchief Langstraat Heusden Altena",
          "snv": "Streekarchief Noord-Veluwe", "elo": "Erfgoed Leiden", "srt": "Stadsarchief Rotterdam",
          "saa": "Stadsarchief Amsterdam", "gld": "Gelders Archief", "bhi": "BHIC", "raa": "Regionaal Archief Alkmaar"}

ap = argparse.ArgumentParser(description="Write index transcripts as source notes in the book.")
ap.add_argument("rows", nargs="+", help="rows JSON from scan_candidates.py --json")
ap.add_argument("--includes", default=os.environ.get("ARBASOEN_INCLUDES"))
ap.add_argument("--evidence", help="CSV (ref, event, date, evidence): events with a transcript are skipped")
ap.add_argument("--dry-run", action="store_true")
ap.add_argument("--show", action="store_true", help="with --dry-run: print the notes")
_a = ap.parse_args()
if not _a.includes:
    ap.error("give --includes DIR or set ARBASOEN_INCLUDES")
INCLUDES, EVIDENCE, DRY, SHOW = _a.includes, _a.evidence, _a.dry_run, _a.show
args = _a.rows


def val(x):
    while isinstance(x, dict) and len(x) == 1:
        x = list(x.values())[0]
    return x


def nl_date(y, m=None, d=None):
    if m and d:
        return f"{d} {MONTHS_NL[m - 1]} {y}"
    if m:
        return f"{MONTHS_NL[m - 1]} {y}"
    return str(y)


def person_extra(p):
    bits = []
    for key, fmt in (("a2a_Residence", "wonende te {}"), ("a2a_Age", "oud {}"), ("a2a_Profession", "{}"),
                     ("a2a_BirthPlace", "geboren te {}"), ("a2a_PersonRemark", "{}")):
        v = p.get(key)
        if v is None:
            continue
        v = val(v)
        if isinstance(v, dict):
            v = v.get("a2a_Value") or v.get("a2a_PersonAgeLiteral") or ""
            v = val(v) if isinstance(v, dict) else v
        if isinstance(v, list):
            v = "; ".join(str(val(x.get("a2a_Value", x)) if isinstance(x, dict) else x) for x in v)
        v = re.sub(r"<[^>]+>", "", str(v)).strip()
        if v:
            bits.append(fmt.format(v))
    return ", ".join(bits)


def note(row, archive):
    ident = row.get("ident") or row["url"].rsplit("/", 1)[1]
    d = json.load(open(os.path.join(SHOW_CACHE, ident + ".json")))
    d = d[0] if isinstance(d, list) else d
    P = d.get("a2a_Person", [])
    P = P if isinstance(P, list) else [P]
    people = {}
    for p in P:
        n = p.get("a2a_PersonName", {})
        name = " ".join(str(val(n[k])) for k in ("a2a_PersonNameFirstName", "a2a_PersonNamePatronym",
                                                 "a2a_PersonNamePrefixLastName", "a2a_PersonNameLastName") if k in n)
        name = re.sub(r" Trouwen .*$", "", name)  # some indexes repeat the event title in the name field
        people[p["pid"]] = (name, person_extra(p))
    R = d.get("a2a_RelationEP", [])
    R = R if isinstance(R, list) else [R]
    s = d.get("a2a_Source", {})
    ref = s.get("a2a_SourceReference", {})
    ev = d.get("a2a_Event", {})
    ev = ev[0] if isinstance(ev, list) else ev
    ed = ev.get("a2a_EventDate", {})
    y, m, dd = (int(val(ed[k])) if ed.get(k) else None for k in ("a2a_Year", "a2a_Month", "a2a_Day"))
    place = val(ev.get("a2a_EventPlace")) or val(s.get("a2a_SourcePlace")) or ""
    place = str(place).replace("Kerkelijke gemeente ", "")
    etype = str(val(ev.get("a2a_EventType")) or row.get("found_type") or "")
    remarks = s.get("a2a_SourceRemark")
    remarks = remarks if isinstance(remarks, list) else [remarks] if remarks else []
    aktesoort = next((val(r.get("a2a_Value")) for r in remarks if isinstance(r, dict) and r.get("Key") == "AkteSoort"), "")
    book = str(val(ref.get("a2a_Book")) or val(s.get("a2a_SourceType")) or "")
    label = "Ondertrouw" if "ondertrouw" in book.lower() else etype

    L = ["\\begin{verbatim}", f"{label:<14}{nl_date(y, m, dd)}   {place}"]
    for r in R:
        role = str(val(r.get("a2a_RelationType")) or "").lower()
        role = role.split(":")[-1].strip()
        if role not in ROLE_NL:
            continue
        name, extra = people.get(val(r.get("a2a_PersonKeyRef")), ("", ""))
        L.append(f"{ROLE_NL[role]:<14}{name}" + (f", {extra}" if extra else ""))
    if aktesoort:
        L.append(f"{'Akte':<14}{aktesoort}")
    inv = val(ref.get("a2a_RegistryNumber"))
    folio = val(ref.get("a2a_Folio"))
    L.append(f"{'Bron':<14}{book}" + (f", inventarisnummer {inv}" if inv else "") + (f", folio {folio}" if folio else ""))
    L.append(" " * 14 + "Index, geen scan online (via " + PORTAL.get(archive, "Open Archives, " + archive) + ")")
    L.append(" " * 14 + (row.get("url") or ""))
    L.append("\\end{verbatim}")
    key = "%04d%02d%02d" % (y or 0, m or 0, dd or 0)
    return "\n".join(L), key


def insert_sorted(tex, block, datekey):
    chunks = re.split(r"\n\s*\n", tex.strip("\n")) if tex.strip() else []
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


have_text = set()
if EVIDENCE:
    for r in csv.DictReader(open(EVIDENCE)):
        if r["evidence"] in ("transcript", "citation"):
            have_text.add((r["ref"], r["event"], r["date"].strip().upper()))

for path in args:
    archive = "frl" if "frl" in os.path.basename(path) else "gra"
    for row in json.load(open(path)):
        if row.get("scan"):
            continue  # has a scan: that goes through place_scans.py
        if (row["ref"], row["event"], (row.get("tree") or "").strip().upper()) in have_text:
            print("has text already  ", row["name"], row["event"], row.get("tree"))
            continue
        texp = os.path.join(INCLUDES, row["tex"])
        tex = open(texp).read() if os.path.exists(texp) else ""
        if row.get("url") and row["url"] in tex:
            print("already noted     ", row["name"], row["event"], row["found"])
            continue
        block, key = note(row, row.get("arch") or archive)
        print(("would note  " if DRY else "noted       ") + f"{row['found']:<11} {row['name']} {row['event']} -> {row['tex']}"
              + ("" if tex else " (new .tex)"))
        if DRY and SHOW:
            print(block)
        if not DRY:
            open(texp, "w").write(insert_sorted(tex, block, key))
