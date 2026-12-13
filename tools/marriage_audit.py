#!/usr/bin/env python3
"""
marriage_audit.py TREE.ged --root @I1@ [--includes DIR] [--out report.md]

Book rule: every marriage of an ancestor is listed in the book, on the
husband's includes/<id>.tex (or the wife's when he is not an ancestor), with a
scan or at least a text note. This lists the marriages of ancestors of --root
whose target .tex shows no sign of them.

A marriage counts as listed when the target .tex (or, as a fallback, the
spouse's .tex) has a figure whose file starts with the marriage date
(yyyymm..) and names a marriage (huw/trouw/ondertrouw), or contains the
marriage year together with the partner's first name. includes/ is
--includes DIR or $ARBASOEN_INCLUDES. Read-only.
"""
import argparse, os, re

ap = argparse.ArgumentParser(description="List ancestors' marriages that the book does not show.")
ap.add_argument("ged", help="the GEDCOM file")
ap.add_argument("--root", required=True, help="xref of the root person, e.g. @I1@")
ap.add_argument("--includes", default=os.environ.get("ARBASOEN_INCLUDES"))
ap.add_argument("--out")
_a = ap.parse_args()
if not _a.includes:
    ap.error("give --includes DIR or set ARBASOEN_INCLUDES")
GED, ROOT, INCLUDES, OUT = _a.ged, _a.root, _a.includes, _a.out
MONTHS = {m: i + 1 for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split())}

text = open(GED, encoding="utf-8").read().replace("\r\n", "\n").replace("\r", "\n")
recs = {}
for r in re.split(r"\n(?=0 )", text):
    m = re.match(r"0 (@[^@]+@) (\w+)", r)
    if m:
        recs[m.group(1)] = r


def name(i):
    m = re.search(r"\n1 NAME ([^\n]*)", recs.get(i, ""))
    return re.sub(r"\s+", " ", m.group(1).replace("/", " ")).strip() if m else "?"


def first(i):
    n = name(i).split()
    return n[0] if n and n[0] != "?" else ""


anc, st = set(), [ROOT]
while st:
    i = st.pop()
    if i in anc or i not in recs:
        continue
    anc.add(i)
    for f in re.findall(r"\n1 FAMC (@[^@]+@)", recs[i]):
        st += re.findall(r"\n1 (?:HUSB|WIFE) (@[^@]+@)", recs.get(f, ""))


def parse(d):
    d = (d or "").strip().upper()
    m = re.search(r"(?:(\d{1,2})[ /])?(?:([A-Z]{3}) |(\d{1,2})/)?(\d{4})", d)
    if not m:
        return None, None, None
    mon = MONTHS.get(m.group(2)) if m.group(2) else (int(m.group(3)) if m.group(3) else None)
    return int(m.group(4)), mon, (int(m.group(1)) if m.group(1) else None)


def tex(i):
    p = os.path.join(INCLUDES, i.strip("@") + ".tex")
    return open(p, errors="ignore").read() if os.path.exists(p) else None


rows = []
seen = set()
for i in sorted(anc):
    for f in re.findall(r"\n1 FAMS (@[^@]+@)", recs[i]):
        if f in seen:
            continue
        seen.add(f)
        fr = recs.get(f, "")
        h = re.search(r"\n1 HUSB (@[^@]+@)", fr)
        w = re.search(r"\n1 WIFE (@[^@]+@)", fr)
        h, w = (h.group(1) if h else None), (w.group(1) if w else None)
        if not h or not w:
            continue  # a family without a partner is not a marriage to list
        m = re.search(r"\n1 MARR\n((?:[2-9] [^\n]*\n?)*)", fr + "\n")
        mdate = re.search(r"\n?2 DATE ([^\n]*)", "\n" + m.group(1)).group(1) if m and re.search(r"2 DATE", m.group(1)) else ""
        mplace = re.search(r"\n?2 PLAC ([^,\n]*)", "\n" + m.group(1)).group(1) if m and re.search(r"2 PLAC", m.group(1)) else ""
        target = h if h in anc else w
        partner = w if target == h else h
        y, mo, d = parse(mdate)
        listed, how = False, ""
        for who in (target, partner):
            t = tex(who)
            if t is None:
                continue
            figs = re.findall(r"includegraphics[^{]*\{(?:includes|images)/([^}]*)\}", t)
            if y:
                pre = "%04d" % y + ("%02d" % mo if mo else "")
                if any(x.startswith(pre) and re.search(r"huw|trouw|ondertrouw|proclam", x, re.I) for x in figs):
                    listed, how = True, "scan" + ("" if who == target else " (on spouse's page)")
                    break
                pf = first(partner if who == target else target)
                if str(y) in t and pf and re.search(re.escape(pf[:4]), t, re.I):
                    listed, how = True, "text" + ("" if who == target else " (on spouse's page)")
                    break
            else:
                pf = first(partner if who == target else target)
                if pf and re.search(r"(huw|trouw|getrouwd)[^\n]{0,200}" + re.escape(pf[:4]), t, re.I):
                    listed, how = True, "text (undated)"
                    break
        rows.append(dict(fam=f, target=target, tname=name(target), partner=name(partner), date=mdate or "(no date)",
                         place=mplace, listed=listed, how=how, has_tex=tex(target) is not None,
                         partner_anc=partner in anc))

missing = [r for r in rows if not r["listed"]]
L = [f"# Marriage audit, {os.path.basename(GED)}", "",
     f"{len(rows)} marriages of ancestors (families with both partners). Listed in the book: {len(rows) - len(missing)}. Not listed: {len(missing)}.", "",
     "| Ancestor (page) | Partner | Marriage | Place | Page exists | Partner ancestor |", "|---|---|---|---|---|---|"]
for r in sorted(missing, key=lambda r: (r["date"] == "(no date)", r["tname"])):
    L.append(f"| {r['tname']} `{r['target']}` | {r['partner']} | {r['date']} | {r['place']} | {'yes' if r['has_tex'] else 'no'} | {'yes' if r['partner_anc'] else 'no'} |")
md = "\n".join(L) + "\n"
if OUT:
    open(OUT, "w").write(md)
print(md if not OUT else f"{len(rows)} marriages, {len(missing)} not listed -> {OUT}")
