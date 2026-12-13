#!/usr/bin/env python3
"""
review_records.py [RESULTS.json] [STATUS ...]

Prints the people, roles and remarks of the best-hit record for every event
with one of the given statuses (default CONFLICT) in an openarch_check.py
results file, so the matches can be reviewed by hand. Witnesses are left out.
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SHOW_CACHE = os.path.join(HERE, ".cache", "openarch_show")
SHOW = "https://api.openarch.nl/1.0/records/show.json"
NAME_PARTS = ("a2a_PersonNameFirstName", "a2a_PersonNamePatronym",
              "a2a_PersonNamePrefixLastName", "a2a_PersonNameLastName")


def val(x):
    while isinstance(x, dict) and len(x) == 1:
        x = list(x.values())[0]
    return x


def show(ident, archive):
    os.makedirs(SHOW_CACHE, exist_ok=True)
    path = os.path.join(SHOW_CACHE, ident + ".json")
    if not os.path.exists(path):
        url = SHOW + "?" + urllib.parse.urlencode({"archive": archive, "identifier": ident, "lang": "nl"})
        with urllib.request.urlopen(url, timeout=40) as resp:
            open(path, "w").write(resp.read().decode())
        time.sleep(0.4)
    d = json.load(open(path))
    return d[0] if isinstance(d, list) else d


def summary(ident, archive):
    d = show(ident, archive)
    people = d["a2a_Person"]
    people = people if isinstance(people, list) else [people]
    names, remarks = {}, {}
    for p in people:
        n = p["a2a_PersonName"]
        names[p["pid"]] = " ".join(str(val(n[k])) for k in NAME_PARTS if k in n)
        r = p.get("a2a_PersonRemark")
        if r:
            r = val(r if not isinstance(r, list) else r[0])
            remarks[p["pid"]] = r.get("a2a_Value", r) if isinstance(r, dict) else r
    rels = d["a2a_RelationEP"]
    rels = rels if isinstance(rels, list) else [rels]
    out = []
    for r in rels:
        pid, role = val(r["a2a_PersonKeyRef"]), val(r["a2a_RelationType"])
        if "getuige" in str(role).lower():
            continue
        out.append(f"{role}: {names.get(pid)}" + (f" ({remarks[pid]})" if pid in remarks else ""))
    ref = d["a2a_Source"].get("a2a_SourceReference", {})
    return "; ".join(out[:8]) + f"  [{val(ref.get('a2a_Book'))}]"


def main():
    args = sys.argv[1:]
    path = next((a for a in args if a.endswith(".json")), os.path.join(HERE, ".cache", "check_results_gra.json"))
    want = [a for a in args if not a.endswith(".json")] or ["CONFLICT"]
    saved = json.load(open(path))
    default_arch = saved.get("archive", "gra") if isinstance(saved, dict) else "gra"
    rows = saved["results"] if isinstance(saved, dict) else saved
    for r in rows:
        if r["status"] not in want or not r.get("url"):
            continue
        ident = r.get("ident") or r["url"].rsplit("/", 1)[1]
        try:
            s = summary(ident, r.get("arch") or default_arch)
        except Exception as e:  # one bad record should not stop the list
            s = f"ERR {e}"
        print(f"- {r['name']} {r['ref']} {r['event']} tree={r['tree']} | "
              f"index={r.get('found')} {r.get('found_type')} | {s}")


if __name__ == "__main__":
    main()
