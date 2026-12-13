#!/usr/bin/env python3
"""
openarch_check.py TREE.ged (--root @I1@ | --all | --marriages FAMS.json)
                  [--archive gra|frl|all] [--evidence EVIDENCE.csv]
                  [--out report.md] [--limit N]

Checks tree events against an archive index on Open Archives
(openarchieven.nl, queried through its public API). Archive codes:
'gra' (AlleGroningers, the default), 'frl' (AlleFriezen) or 'all'.

Scope: the events of the direct ancestors of --root (or of everyone with
--all) whose place lies in the archive's province ('all': any place), plus
undated events there. With --marriages, only the marriages of the families
listed in that JSON file. --evidence takes a CSV with the columns ref, event,
date, evidence; events with evidence 'scan' are skipped (already in the book).

For each event it searches the person together with a second person who must
appear in the same record (father or mother for a baptism, spouse for a
marriage), using the Open Archives '&' syntax and a year window, and sorts the
event into CONFIRMED / CONSISTENT / CONFLICT / AMBIGUOUS / SUGGEST / NOT FOUND.
Name matching knows the usual Dutch spelling variants (ij/y, c/k, ph/f, ...)
and diminutive endings.

Read-only: never writes to the GEDCOM or the book. API responses are cached in
tools/.cache/ so re-runs are cheap. The results go to
tools/.cache/check_results_<archive>.json (or --results FILE), the input of
scan_candidates.py and review_records.py.
"""
import argparse, csv, hashlib, json, os, re, sys, time, urllib.parse, urllib.request
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, ".cache", "openarch")
API = "https://api.openarch.nl/1.0/records/search.json"
ARCHIVES = {  # --archive code: (portal name, province pattern for tree places, deed page prefix or None)
    "gra": ("AlleGroningers", r"groningen", "https://www.allegroningers.nl/zoeken-op-naam/deeds/"),
    "frl": ("AlleFriezen", r"friesland|frysl[aâ]n", None),
    "all": ("all Open Archives", r".", None),
}
MONTHS = {m: i + 1 for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split())}

# Set by load() and main().
GED = ROOT = None
ARCHIVE, PORTAL, PROVINCE, DEED = "gra", None, None, None
ALL, OUT, LIMIT, MARRIAGES, EVIDENCE = False, None, None, None, None
IDENT_ARCH = {}  # identifier -> archive code, for --archive all
recs = {}


# ---------- GEDCOM ----------
def load(ged, archive="gra", root=None):
    """Read the GEDCOM and pick the archive; other scripts call this before using the helpers."""
    global GED, ROOT, ARCHIVE, PORTAL, PROVINCE, DEED
    GED, ROOT, ARCHIVE = ged, root, archive
    PORTAL, PROVINCE, DEED = ARCHIVES[archive]
    text = open(ged, encoding="utf-8").read().replace("\r\n", "\n").replace("\r", "\n")
    recs.clear()
    for r in re.split(r"\n(?=0 )", text):
        m = re.match(r"0 (@[^@]+@) (\w+)", r)
        if m:
            recs[m.group(1)] = r


def indi(i):
    return recs.get(i, "")


def names(i):
    """(given_tokens, surname) of the primary NAME."""
    m = re.search(r"\n1 NAME ([^\n]*)", "\n" + indi(i).split("\n", 1)[-1])
    if not m:
        return [], ""
    raw = m.group(1)
    sur = re.search(r"/([^/]*)/", raw)
    given = re.sub(r"/[^/]*/", "", raw).replace("(", " ").replace(")", " ").split()
    return given, (sur.group(1).strip() if sur else "")


def label(i):
    g, s = names(i)
    return (" ".join(g) + " " + s).strip()


def parse_date(d):
    """-> (qualifier, year, month, day) or None. qualifier '' for exact."""
    if not d:
        return None
    d = d.strip().upper()
    q = ""
    for k in ("ABT", "ABOUT", "BEF", "BEFORE", "AFT", "AFTER", "EST", "CAL", "BET"):
        if d.startswith(k + " "):
            q = k[:3]
            d = d[len(k) + 1:]
            break
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})$", d)
    if m:
        return (q, int(m.group(3)), int(m.group(2)), int(m.group(1)))
    m = re.match(r"(?:(\d{1,2}) )?(?:([A-Z]{3}) )?(\d{4})", d)
    if not m:
        return None
    return (q, int(m.group(3)), MONTHS.get(m.group(2)) if m.group(2) else None, int(m.group(1)) if m.group(1) else None)


def events_of(i):
    out = []
    for m in re.finditer(r"\n1 (BIRT|CHR|BAPM|DEAT|BURI)\n((?:[2-9] [^\n]*\n?)*)", indi(i) + "\n"):
        d = re.search(r"\n?2 DATE ([^\n]*)", "\n" + m.group(2))
        p = re.search(r"\n?2 PLAC ([^\n]*)", "\n" + m.group(2))
        out.append((m.group(1), d.group(1) if d else "", p.group(1) if p else "", None))
    for f in re.findall(r"\n1 FAMS (@[^@]+@)", indi(i)):
        fr = recs.get(f, "")
        m = re.search(r"\n1 MARR\n((?:[2-9] [^\n]*\n?)*)", fr + "\n")
        if m:
            d = re.search(r"\n?2 DATE ([^\n]*)", "\n" + m.group(1))
            p = re.search(r"\n?2 PLAC ([^\n]*)", "\n" + m.group(1))
            out.append(("MARR", d.group(1) if d else "", p.group(1) if p else "", f))
    return out


def parents(i):
    for f in re.findall(r"\n1 FAMC (@[^@]+@)", indi(i)):
        fr = recs.get(f, "")
        h = re.search(r"\n1 HUSB (@[^@]+@)", fr)
        w = re.search(r"\n1 WIFE (@[^@]+@)", fr)
        return (h.group(1) if h else None, w.group(1) if w else None, f)
    return (None, None, None)


def spouse(i, fam):
    for k in re.findall(r"\n1 (?:HUSB|WIFE) (@[^@]+@)", recs.get(fam, "")):
        if k != i:
            return k
    return None


def ancestors():
    seen, st = set(), [ROOT]
    while st:
        i = st.pop()
        if i in seen or i not in recs:
            continue
        seen.add(i)
        for f in re.findall(r"\n1 FAMC (@[^@]+@)", indi(i)):
            st += re.findall(r"\n1 (?:HUSB|WIFE) (@[^@]+@)", recs.get(f, ""))
    return seen


def year_hint(i):
    """A rough year for undated events: own dated events, else parents' marriage, else children."""
    ys = [p[1] for e in events_of(i) for p in [parse_date(e[1])] if p]
    if ys:
        return min(ys)
    h, w, f = parents(i)
    m = re.search(r"\n1 MARR\n(?:[2-9] [^\n]*\n)*?2 DATE ([^\n]*)", recs.get(f or "", "") + "\n")
    if m and parse_date(m.group(1)):
        return parse_date(m.group(1))[1] + 3
    return None


# ---------- evidence (which events already have a scan) ----------
def scanned_keys():
    """(ref, event, DATE) of events that already have a scan, from --evidence; empty without it."""
    keys = set()
    if EVIDENCE:
        for r in csv.DictReader(open(EVIDENCE, encoding="utf-8")):
            if r["evidence"] == "scan":
                keys.add((r["ref"], r["event"], r["date"].strip().upper()))
    return keys


# ---------- Open Archives ----------
def search(q):
    os.makedirs(CACHE, exist_ok=True)
    key = hashlib.sha1((q if ARCHIVE == "gra" else ARCHIVE + "|" + q).encode()).hexdigest()
    path = os.path.join(CACHE, key + ".json")
    if os.path.exists(path):
        return json.load(open(path))
    params = {"name": q, "lang": "nl", "number_show": 100}
    if ARCHIVE != "all":
        params["archive"] = ARCHIVE
    url = API + "?" + urllib.parse.urlencode(params)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=40) as resp:
                data = json.load(resp)
            break
        except Exception:
            time.sleep(3 * (attempt + 1))
    else:
        return []
    docs = data.get("response", {}).get("docs", [])
    json.dump(docs, open(path, "w"))
    time.sleep(0.4)
    return docs


ROLE_OK = {
    "baptism": ("kind", "dopeling", "geborene"),
    "marriage": ("bruid", "bruidegom"),
    "death": ("overledene",),
}
TYPE_OK = {
    "baptism": ("doop", "geboorte"),
    "marriage": ("trouwen", "huwelijk", "ondertrouw", "huw. contract", "proclamatie"),
    "death": ("begraven", "overlijden", "begraaf"),
}
KIND = {"BIRT": "baptism", "CHR": "baptism", "BAPM": "baptism", "MARR": "marriage", "DEAT": "death", "BURI": "death"}


SHOW = "https://api.openarch.nl/1.0/records/show.json"
SHOW_CACHE = os.path.join(HERE, ".cache", "openarch_show")


def _val(x):
    while isinstance(x, dict) and len(x) == 1:
        x = list(x.values())[0]
    return x


def record_people(ident):
    """[(role, first name, full name)] of one index record (cached)."""
    os.makedirs(SHOW_CACHE, exist_ok=True)
    path = os.path.join(SHOW_CACHE, ident + ".json")
    if not os.path.exists(path):
        url = SHOW + "?" + urllib.parse.urlencode({"archive": IDENT_ARCH.get(ident, ARCHIVE), "identifier": ident, "lang": "nl"})
        for attempt in range(4):
            try:
                with urllib.request.urlopen(url, timeout=40) as resp:
                    open(path, "w").write(resp.read().decode())
                break
            except Exception:
                time.sleep(3 * (attempt + 1))
        else:
            return []
        time.sleep(0.4)
    d = json.load(open(path))
    d = d[0] if isinstance(d, list) else d
    P = d.get("a2a_Person", [])
    P = P if isinstance(P, list) else [P]
    nm = {}
    for p in P:
        n = p.get("a2a_PersonName", {})
        fn = str(_val(n.get("a2a_PersonNameFirstName", "")) or "")
        full = " ".join(str(_val(n[k])) for k in ("a2a_PersonNameFirstName", "a2a_PersonNamePatronym",
                                                   "a2a_PersonNamePrefixLastName", "a2a_PersonNameLastName") if k in n)
        nm[p["pid"]] = (fn, full)
    R = d.get("a2a_RelationEP", [])
    R = R if isinstance(R, list) else [R]
    return [(str(_val(r.get("a2a_RelationType"))).lower(),) + nm.get(_val(r.get("a2a_PersonKeyRef")), ("", ""))
            for r in R]


def record_book(ident):
    record_people(ident)
    d = json.load(open(os.path.join(SHOW_CACHE, ident + ".json")))
    d = d[0] if isinstance(d, list) else d
    ref = d.get("a2a_Source", {}).get("a2a_SourceReference", {})
    return str(_val(ref.get("a2a_Book")) or _val(d.get("a2a_Source", {}).get("a2a_SourceType")) or "")


def norm(s):
    s = s.lower()
    for a, b in (("ij", "y"), ("ae", "a"), ("ck", "k"), ("cx", "ks"), ("x", "ks"), ("th", "t"), ("dt", "d"),
                 ("gh", "g"), ("c", "k"), ("ph", "f"), ("v", "f"), ("y", "i"), ("z", "s"), ("ie", "i"), ("ee", "e"), ("oo", "o"), ("uu", "u"), ("aa", "a")):
        s = s.replace(a, b)
    s = re.sub(r"(.)\1", r"\1", s)
    s = re.sub(r"(tje|tjen|tien|ke|ken|chien|gjen|jen|je)$", "", s)  # diminutive endings
    return s


def same_first(a, b):
    import difflib
    a, b = norm(a.split()[0]) if a else "", norm(b.split()[0]) if b else ""
    if not a or not b:
        return False
    return a == b or a.startswith(b) or b.startswith(a) or difflib.SequenceMatcher(None, a, b).ratio() >= 0.75


def verified(ident, kind, others, me=None, place="", rec_place=""):
    """True when a known other person (parent / spouse) appears by first name in the record.
    Deaths have no second person: there a surname on both sides must agree."""
    people = record_people(ident)
    if kind == "death":
        g, s = names(me)
        sur = s.split()[-1] if s else ""
        for role, fn, full in people:
            if "overledene" in role:
                toks = full.split()
                rec_sur = toks[-1] if len(toks) >= 3 or (len(toks) == 2 and not re.search(r"(s|sz|se|sen|x)$", toks[-1])) else ""
                if sur and rec_sur and not same_first(sur, rec_sur):
                    return False
                pat = g[1] if len(g) > 1 else ""
                rec_pat = toks[1] if len(toks) >= 3 else ""
                if pat and rec_pat and not same_first(pat, rec_pat):
                    return False
        return True
    def tail_tokens(full):
        return [t for t in full.replace("(", " ").replace(")", " ").split()[1:] if len(t) > 2]

    def compatible(pid, rec_full):
        """Patronymic/surname: if both sides have one, at least one must agree."""
        g, s = names(pid)
        mine = [t for t in g[1:] + s.split() if len(t) > 2 and t.lower() not in ("van", "der", "den", "de")]
        theirs = [t for t in tail_tokens(rec_full) if t.lower() not in ("van", "der", "den", "de")]
        if not mine or not theirs:
            return True
        return any(same_first(a, b) for a in mine for b in theirs)

    def present(pid, roles):
        fn_tree = names(pid)[0][0] if names(pid)[0] else ""
        return any(role in roles and same_first(fn_tree, fn) and compatible(pid, full)
                   for role, fn, full in people)

    if kind == "baptism":
        if not present(me, ("kind", "dopeling", "geborene")):
            return False
        father, mother = (others + [None, None])[:2]
        rec_mother = any(role == "moeder" for role, _, _ in people)
        if not rec_mother:
            # father-only record: too common a pattern, so the village must match too
            town = norm(place.split(",")[0].strip()) if place else ""
            if not town or town not in norm(rec_place):
                return False
        if father and names(father)[0] and not present(father, ("vader",)):
            return False
        if mother and names(mother)[0] and rec_mother and not present(mother, ("moeder",)):
            return False
        return bool((father and names(father)[0]) or (mother and names(mother)[0] and rec_mother))
    # marriage: both partners must be bride/groom with matching names
    if not present(me, ("bruid", "bruidegom")):
        return False
    sp = [o for o in others if o and names(o)[0]]
    return all(present(o, ("bruid", "bruidegom")) for o in sp)


def doc_date(x):
    e = x.get("eventdate") or {}
    if not e.get("year"):
        return None
    return (int(e["year"]), e.get("month"), e.get("day"))


def first(tokens):
    return tokens[0] if tokens else ""


def patro(tokens):
    return tokens[1] if len(tokens) > 1 else ""


def queries(i, kind, other_ids, y0, y1):
    g, s = names(i)
    me = first(g)
    if not me:
        return []
    span = f"{y0}-{y1}"
    qs = []
    for o in other_ids:
        if not o:
            continue
        og, os_ = names(o)
        for tok in {first(og), patro(og), os_.split()[-1] if os_ else ""}:
            if tok and len(tok) > 2:
                qs.append(f"{me} & {tok} {span}")
        if ARCHIVE == "all":
            # across all archives a bare first name drowns in the 100-result cap:
            # pair a second name on each side as well
            mine = [t for t in (patro(g), s.split()[-1] if s else "") if t and len(t) > 2]
            theirs = [t for t in (patro(og), os_.split()[-1] if os_ else "") if t and len(t) > 2]
            for mt in mine:
                qs.append(f"{me} {mt} & {first(og)} {span}")
                for ot in theirs:
                    qs.append(f"{me} {mt} & {first(og)} {ot} {span}")
            for ot in theirs:
                qs.append(f"{me} & {first(og)} {ot} {span}")
    if kind == "death" or not qs:
        for tok in {patro(g), s.split()[-1] if s else ""}:
            if tok and len(tok) > 2:
                qs.append(f"{me} {tok} {span}")
    return list(dict.fromkeys(qs))


def classify(ev, tree, hits):
    """tree: parse_date tuple or None. hits: list of (date, doc)."""
    if not hits:
        return "NOT FOUND", None
    dates = {d for d, _ in hits}
    best = hits[0]
    if tree is None:
        return ("SUGGEST" if len(dates) == 1 else "AMBIGUOUS"), best
    q, ty, tm, td = tree

    def same(d):
        return d[0] == ty and (tm is None or d[1] == tm) and (td is None or d[2] == td)

    exact = [h for h in hits if same(h[0])]
    if exact and not q:
        # BIRT dates are usually a few days before the baptism; any exact hit is the record
        return ("CONFIRMED" if len(dates) == 1 or tm else "AMBIGUOUS"), exact[0]
    if ev == "BIRT" and not q and tm and td:
        for d, x in hits:
            if d[1] and d[2]:
                delta = (date(d[0], d[1], d[2]) - date(ty, tm, td)).days
                if 0 <= delta <= 60:
                    return "CONSISTENT", (d, x)
    if q:  # estimate in the tree: the index can supply a real date
        return ("SUGGEST" if len(dates) == 1 else "AMBIGUOUS"), best
    if len(dates) > 1:
        return "AMBIGUOUS", best
    return "CONFLICT", best


def main(argv=None):
    global ALL, OUT, LIMIT, MARRIAGES, EVIDENCE
    ap = argparse.ArgumentParser(description="Check tree events against an Open Archives index.")
    ap.add_argument("ged", help="the GEDCOM file")
    who = ap.add_mutually_exclusive_group(required=True)
    who.add_argument("--root", help="xref of the root person, e.g. @I1@: check the direct ancestors")
    who.add_argument("--all", action="store_true", help="check everyone in the tree")
    ap.add_argument("--marriages", help="JSON list of family xrefs: check only these marriages")
    ap.add_argument("--archive", choices=sorted(ARCHIVES), default="gra")
    ap.add_argument("--evidence", help="CSV (ref, event, date, evidence): events with a scan are skipped")
    ap.add_argument("--out", help="write the markdown report here instead of stdout")
    ap.add_argument("--results", help="results JSON (default tools/.cache/check_results_<archive>.json)")
    ap.add_argument("--limit", type=int, help="check at most N events (for a trial run)")
    a = ap.parse_args(argv)
    load(a.ged, a.archive, a.root)
    ALL, OUT, LIMIT, MARRIAGES, EVIDENCE = a.all, a.out, a.limit, a.marriages, a.evidence
    results_path = a.results or os.path.join(
        HERE, ".cache", f"check_results_{ARCHIVE}{'_all' if ALL else ''}{'_marr' if MARRIAGES else ''}.json")

    scope = ancestors() if not ALL else {k for k, r in recs.items() if r.split("\n")[0].endswith("INDI")}
    fams = set(json.load(open(MARRIAGES))) if MARRIAGES else None
    scanned = scanned_keys()
    todo = []
    for i in sorted(scope):
        for ev, d, place, fam in events_of(i):
            if fams is not None:
                if ev != "MARR" or fam not in fams:
                    continue
            elif not re.search(PROVINCE, place, re.I):
                continue
            if (i, ev, d.strip().upper()) in scanned:
                continue
            todo.append((i, ev, d, place, fam))
    if LIMIT:
        todo = todo[:LIMIT]
    print(f"{os.path.basename(GED)}: {len(todo)} events in scope ({'everyone' if ALL else 'ancestors'})", file=sys.stderr)

    results = []
    for n, (i, ev, d, place, fam) in enumerate(todo, 1):
        kind = KIND[ev]
        tree = parse_date(d)
        y = tree[1] if tree else year_hint(i)
        if y is None:
            results.append(dict(ref=i, name=label(i), event=ev, tree=d, place=place, status="SKIPPED (no year to search)"))
            continue
        y0, y1 = (y - 3, y + 3) if tree and not tree[0] else (y - 8, y + 8)
        if kind == "baptism":
            h, w, _ = parents(i)
            others = [h, w]
        elif kind == "marriage":
            others = [spouse(i, fam)]
        else:
            others = []
        hits, seen = [], set()
        for q in queries(i, kind, others, y0, y1):
            for x in search(q):
                rel = (x.get("relationtype") or "").lower()
                typ = (x.get("eventtype") or "").lower()
                dd = doc_date(x)
                if not dd or not (y0 <= dd[0] <= y1):
                    continue
                if not any(t in typ for t in TYPE_OK[kind]) or rel.split(":")[-1].strip() not in ROLE_OK[kind]:
                    continue
                if x.get("archive_code"):
                    IDENT_ARCH[x["identifier"]] = x["archive_code"]
                if x["identifier"] in seen:
                    continue
                seen.add(x["identifier"])
                if not verified(x["identifier"], kind, others, i, place, " ".join(x.get("eventplace") or [])):
                    continue
                hits.append((dd, x))
        # contracts duplicate the church marriage; prefer the church record for dating
        if kind == "marriage":
            church = [h for h in hits if "contract" not in (h[1].get("eventtype") or "").lower()]
            hits = church or hits
        status, best = classify(ev, tree, hits)
        if status == "CONFLICT" and kind == "marriage" and tree and not tree[0] and tree[2] and best and best[0][2]:
            book = record_book(best[1]["identifier"]).lower()
            delta = (date(tree[1], tree[2], tree[3]) - date(*best[0])).days if tree[3] else None
            if "ondertrouw" in book and delta is not None and 0 < delta <= 60:
                status = "CONSISTENT"  # betrothal registered, wedding a few weeks later
        row = dict(ref=i, name=label(i), event=ev, tree=d, place=place, status=status,
                   others=[label(o) for o in others if o])
        if best:
            bd, bx = best
            row.update(found="-".join(str(v) for v in bd if v), found_type=bx.get("eventtype"),
                       found_place=", ".join(bx.get("eventplace") or []), found_name=bx.get("personname"),
                       url=(DEED + bx["identifier"]) if DEED else bx.get("url"), ident=bx["identifier"], arch=bx.get("archive_code"))
        row["alternatives"] = ["%s %s %s" % ("-".join(str(v) for v in dd if v), x.get("eventtype"), ", ".join(x.get("eventplace") or []))
                               for dd, x in hits if not best or x["identifier"] != best[1]["identifier"]][:5]
        results.append(row)
        if n % 25 == 0:
            print(f"  {n}/{len(todo)}", file=sys.stderr)

    os.makedirs(os.path.dirname(os.path.abspath(results_path)), exist_ok=True)
    json.dump(dict(ged=os.path.abspath(GED), archive=ARCHIVE, root=ROOT, results=results),
              open(results_path, "w"), ensure_ascii=False, indent=1)
    print("results in", results_path, file=sys.stderr)
    report(results)


def report(results):
    order = ["CONFLICT", "AMBIGUOUS", "SUGGEST", "CONSISTENT", "CONFIRMED", "NOT FOUND", "SKIPPED (no year to search)"]
    counts = {s: sum(r["status"] == s for r in results) for s in order}
    L = [f"# {PORTAL} check, {'all' if ALL else 'ancestors'}, {os.path.basename(GED)}", "",
         f"{len(results)} events (place in the province" + (", no scan in the book" if EVIDENCE else "") + f"). Index: {PORTAL} via Open Archives (archive code {ARCHIVE}).", ""]
    L += [f"- **{s}**: {c}" for s, c in counts.items() if c] + [""]
    for s in order:
        rows = [r for r in results if r["status"] == s]
        if not rows:
            continue
        L += [f"## {s} ({len(rows)})", "", "| Person | Event | Tree | Index | Record |", "|---|---|---|---|---|"]
        for r in rows:
            idx = f"{r.get('found', '')} {r.get('found_type', '') or ''} {r.get('found_place', '')}".strip()
            if r.get("alternatives") and s in ("AMBIGUOUS", "CONFLICT"):
                idx += "; also: " + "; ".join(r["alternatives"])
            link = f"[open]({r['url']})" if r.get("url") else ""
            L.append(f"| {r['name']} `{r['ref']}` | {r['event']} | {r['tree'] or '(no date)'} | {idx} | {link} |")
        L.append("")
    md = "\n".join(L)
    if OUT:
        open(OUT, "w").write(md)
        print("wrote", OUT, file=sys.stderr)
    else:
        print(md)


if __name__ == "__main__":
    main()
