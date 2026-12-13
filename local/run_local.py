"""Local driver for the arbasoen notebook: replaces the Colab glue (cells 3, 5, 19, 20).

Usage:  python3 local/run_local.py <gedcom.ged> [--public] [--project=<name>] [--start=@I123@]
        --project: which book to build (see PROJECTS below; default nauta-dejonge). Each project has
        its own Drive folder (skeleton + includes/ images/ places/), start person and build folder.
        --start: override the project's start id (e.g. before it is fixed in PROJECTS).
        --doc: use another project folder (a test copy) instead of the Drive one.
        --public: privacy edition for publication. The first two generations are replaced by a
        notice and dropped from the breadcrumbs, anyone presumed living (no death, born in the last
        100 years) is shown by name only in child lists, and the skeleton loses the living family's
        own chapter, and gains the CC BY 4.0 licence page
        (licentie_publiek.tex next to the skeleton). Output gets a -public suffix.
        --fan: lighter edition, the generated pedigree text and scans become fan charts of five
        generations each (local/fanchart.py); the skeleton's other chapters stay. Builds in <build>-fan/.
        --fan-appendix: the full book plus a short chapter of fan charts after the pedigree (chart 1 and
        its follow-ups, nine generations), linked to the entries. Builds in <build>-fanappendix/.
Needs:  a venv with ged4py, python-dateutil, unidecode (python3 -m venv local/venv && local/venv/bin/pip install ged4py python-dateutil unidecode),
        LuaLaTeX + makeindex on PATH (MacTeX), and ARBASOEN_HOME set to the folder holding the project folders
        (e.g. doc/ with nauta-dejonge.tex and includes/ images/ places/).
It extracts the notebook's code cells 6 to 16 and 18 (everything except the Colab widgets, download and apt-get cells),
runs them with the same gedcom_config as skeleton_helper.py, injects the body into the skeleton, and runs
lualatex, makeindex, lualatex, lualatex in local/build/. Output: local/build/pedigree.pdf.
"""
import os, sys, shutil, subprocess, time
S = os.path.dirname(os.path.abspath(__file__))
# The folder that holds each project's doc folder (skeleton + includes/ images/ places/), e.g. on Drive.
DRIVE = os.environ.get("ARBASOEN_HOME", "")
# One entry per book. 'living_chapter' is the include left out of the public edition;
# 'generation_summary' prints the evidence statistics paragraph at the top of each generation.
PROJECTS = {
    "nauta-dejonge":    {"doc": "doc", "start_id": "@I2@", "skip_first_gen": True, "generation_summary": True, "fans": "full",
                         "doi": "10.5281/zenodo.23142859",
                         "living_chapter": r"\include{includes/kinderen_nauta_de_jonge}", "build": "build"},
    "cornelis-mertens": {"doc": "cornelis-mertens", "start_id": "@75037808@", "skip_first_gen": True, "generation_summary": False,
                         "living_chapter": r"\include{includes/kinderen_cornelis}", "build": "build-cornelis-mertens"},
    # One side of nauta-dejonge as a book of its own (30 Nov 2026). It shares the doc/ pages, but they
    # link by kwartiernummer counted from Barry, so the build renumbers them for this root ('side':
    # the side of the old root's tree this book is), drops story sections about the other side, and
    # takes its generation maps from doc/<maps>/ instead of the nauta-dejonge ones.
    # public edition: only the start person (a parent of Barry) is left out, 'privacy_generations': 1;
    # anyone presumed living is still reduced to a name. 'doi' is filled in once Zenodo has given one.
    "nauta-kieft":         {"doc": "doc", "start_id": "@I6@", "skip_first_gen": False, "generation_summary": True,
                            "privacy_generations": 1, "doi": "10.5281/zenodo.24715118",
                            "first_gen_title": "Kinderen van Abel Nauta en Maartje Kieft",
                            "side": "father", "maps": "kaarten-nauta-kieft", "fans": "full",
                            "drop_sections": {"namen_in_de_doopboeken": ["Latijn in de katholieke boeken"]},
                            "replace": {"verhalen": [("ruim 1.400 voorouders", "honderden voorouders")]},
                            "swap_sections": {"verhalen": {"Als lijnen samenkomen": "verhalen_samenkomen_nauta_kieft",
                                                         "Vernoemen: dezelfde naam, twee keer": "verhalen_vernoemen_nauta_kieft",
                                                         "Twee broers, twee zusters": "verhalen_tweebroers_nauta_kieft"}},
        "living_chapter": None, "build": "build-nauta-kieft"},
    "dejonge-vandestouwe": {"doc": "doc", "start_id": "@I7@", "skip_first_gen": False, "generation_summary": True,
                            "privacy_generations": 1, "doi": "10.5281/zenodo.24715182",
                            "first_gen_title": "Kinderen van Cor de Jonge en Jennigje van de Stouwe",
                            "side": "mother", "maps": "kaarten-dejonge-vandestouwe", "fans": "full",
                            "drop_sections": {"namen_in_de_doopboeken": ["Patroniem en bijnaam", "Een naam die terugkomt",
                                                                        "Vernoemen", "Gedoopt op belijdenis",
                                                                        "Dezelfde naam, een ander mens"]},
                            "replace": {"verhalen": [("ruim 1.400 voorouders", "honderden voorouders")]},
                            "swap_sections": {"verhalen": {"Als lijnen samenkomen": "verhalen_samenkomen_dejonge_vandestouwe",
                                                         "Vernoemen: dezelfde naam, twee keer": "verhalen_vernoemen_dejonge_vandestouwe",
                                                         "Twee broers, twee zusters": "verhalen_tweebroers_dejonge_vandestouwe"}},
        "living_chapter": None, "build": "build-dejonge-vandestouwe"},
}
def _opt(name):
    return next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith(f"--{name}=")), None)
PROJECT = _opt("project") or "nauta-dejonge"
P = PROJECTS[PROJECT]
if not _opt("doc") and not DRIVE:
    sys.exit("set ARBASOEN_HOME to the folder that holds the project folders, or give --doc=<folder>")
DOC = _opt("doc") or os.path.join(DRIVE, P["doc"])   # --doc=<folder>: test against a copy
GED = next(a for a in sys.argv[1:] if not a.startswith("--"))
PUBLIC = "--public" in sys.argv
FAN = "--fan" in sys.argv          # fan chart edition: the pedigree text becomes fan charts (local/fanchart.py)
FAN_APPENDIX = "--fan-appendix" in sys.argv and not FAN   # full book plus a short fan chart chapter
BUILD = os.path.join(S, P["build"] + ("-fan" if FAN else "-fanappendix" if FAN_APPENDIX else ""))
START = _opt("start") or P["start_id"]
if not START:
    sys.exit(f"no start id for {PROJECT}: pass --start=@I...@ or set it in PROJECTS")

gedcom_config = {'mode': 'script', 'source': 'gdrive', 'gdrive_path': GED,
                 'start_id': START, 'language': 'nl', 'skip_first_gen': P["skip_first_gen"], 'evidence_cutoff': True,
                 'generation_summary': P["generation_summary"], 'first_gen_title': P.get("first_gen_title")}
if PUBLIC:
    gedcom_config.update({'privacy_generations': P.get("privacy_generations", 2), 'privacy_living_years': 100})
gedcom_file = GED
ok = " ✅ "; nok = " ❌ "; fire = " 🔥 "; info = " ℹ️ "

os.makedirs(BUILD, exist_ok=True)

def remap(n):
    """Kwartiernummer counted from the old root (Barry, 1) -> the number in a book rooted at his
    father (2) or mother (3); None when the person is on the other side."""
    k = n.bit_length() - 1
    if k < 1:
        return None
    half = 1 << (k - 1)
    father = n < (1 << k) + half
    if father != (P["side"] == "father"):
        return None
    return n - half if father else n - (1 << k)

def side_includes():
    """BUILD/includes as a real folder: every .tex renumbered, other files linked, this book's maps."""
    import re as _re
    dst = os.path.join(BUILD, "includes")
    if os.path.islink(dst): os.unlink(dst)
    if os.path.isdir(dst): shutil.rmtree(dst)
    os.makedirs(dst)
    src = os.path.join(DOC, "includes")
    link = _re.compile(r"\\hyperlink\{(\d+)\}\{([^{}]*)\}")
    def fix(m):
        n = remap(int(m.group(1)))
        if n is None:
            return m.group(2)                         # not in this book: plain text
        text = m.group(2)
        return f"\\hyperlink{{{n}}}{{{n if text.strip() == m.group(1) else text}}}"
    drops = P.get("drop_sections", {})
    stats = {"files": 0, "links": 0, "sections": 0}
    for name in os.listdir(src):
        path = os.path.join(src, name)
        if _re.match(r"generatie_\d+_kaart\.pdf$", name):
            continue                                  # the nauta-dejonge maps; this book has its own
        if not name.endswith(".tex") or os.path.isdir(path):
            os.symlink(path, os.path.join(dst, name)); continue
        tex = open(path, encoding="utf-8").read()
        stem = name[:-4]
        if stem in drops or "\\section{" in tex and link.search(tex) and not _re.match(r"(I?\d+)$", stem):
            # story chapters: drop a section that links to the other side, or is named in drop_sections
            parts = _re.split(r"(?=\\section\{)", tex)
            keep = [parts[0]]
            for part in parts[1:]:
                title = _re.match(r"\\section\{([^}]*)\}", part).group(1)
                nums = [int(x) for x in link.findall(part) for x in [x[0]]]
                if title in drops.get(stem, []) or any(remap(x) is None for x in nums):
                    swap = P.get("swap_sections", {}).get(stem, {}).get(title)
                    if swap:                              # this book's own version of the section
                        keep.append(open(os.path.join(src, swap + ".tex"), encoding="utf-8").read())
                        print(f"{info}{stem}: '{title}' replaced by {swap}")
                        continue
                    stats["sections"] += 1
                    print(f"{info}{stem}: left out '{title}'")
                    continue
                keep.append(part)
            tex = "".join(keep)
        for old, new in P.get("replace", {}).get(stem, []):
            tex = tex.replace(old, new)
        new, k = link.subn(fix, tex)
        stats["links"] += k
        if k: stats["files"] += 1
        open(os.path.join(dst, name), "w", encoding="utf-8").write(new)
    maps = os.path.join(DOC, P["maps"])
    if os.path.isdir(maps):
        for name in os.listdir(maps):
            os.symlink(os.path.join(maps, name), os.path.join(dst, name))
    print(f"{ok}includes renumbered for the {P['side']} side: {stats['links']} links in {stats['files']} files, "
          f"{stats['sections']} story sections left out")

for folder in ("includes", "images", "places"):
    if folder == "includes" and P.get("side"):
        side_includes(); continue
    dst = os.path.join(BUILD, folder)
    src = os.path.join(DOC, folder)
    if os.path.islink(dst) and os.readlink(dst) != src:
        os.unlink(dst)                               # e.g. left over from a --doc test build
    if not os.path.islink(dst):
        if os.path.isdir(dst): shutil.rmtree(dst)
        os.symlink(src, dst)                         # read-only use of the Drive assets
os.chdir(BUILD)   # the generator checks includes/<id>.tex relative to the cwd, like /content in Colab

t0 = time.time()
import json
nb = json.load(open(os.path.join(os.path.dirname(S), "arbasoen.ipynb"), encoding="utf-8"))
core = "\n".join("".join(nb["cells"][i]["source"]) for i in [6, 7, 9, 10, 11, 12, 13, 14, 15, 16, 18])
exec(compile(core, "core.py", "exec"))          # cells 6-16, 18: defines classes, loads persons, builds generations, tr, generate_documentation
# who is in which generation, as printed (Generatie gen_num + 1): read by
# genealogy-tools/14_generation_map.py --members, so each map shows the same people as its chapter
import json as _json
_json.dump({str(g + 1): sorted({p.ref for _, p in gl}) for g, gl in generations.items()},
           open(os.path.join(BUILD, "generations.json"), "w"), indent=0)
print(f"{ok}core loaded: {len(persons)} persons, {len(families)} families, {len(ahnen_map)} ancestors in {time.time()-t0:.1f}s")
if "--members-only" in sys.argv:   # first pass for the generation maps: generations.json is all that is needed
    sys.exit(0)

if FAN:
    exec(compile(open(os.path.join(S, "fanchart.py"), encoding="utf-8").read(), "fanchart.py", "exec"))
    tex_content = generate_fancharts(ahnen_map)
else:
    tex_content = generate_documentation(generations, families, ahnen_map, persons)
    if FAN_APPENDIX or P.get("fans") == "full":
        exec(compile(open(os.path.join(S, "fanchart.py"), encoding="utf-8").read(), "fanchart.py", "exec"))
        tex_content += "\n" + generate_fancharts(ahnen_map, appendix=True, public=PUBLIC, full=P.get("fans") == "full")
SKELETON = os.path.join(DOC, f"{PROJECT}.tex")
skeleton = open(SKELETON, encoding="utf-8").read()
if FAN_APPENDIX or P.get("fans") == "full":
    skeleton = skeleton.replace("\\begin{document}", "\\usepackage{tikz}\n\\providecolor{kempen}{HTML}{7A2E3A}\n\\providecolor{heide}{HTML}{4F6B4A}\n\\providecolor{zand}{HTML}{EFE7DA}\n\\begin{document}", 1)
if FAN:
    # no index in the fan edition: the lists under the charts are the register, and it halves the page count
    skeleton = skeleton.replace("\\makeindex", "", 1).replace("\\printindex", "", 1)
    skeleton = skeleton.replace("\\begin{document}", "\\usepackage{tikz}\n\\providecolor{kempen}{HTML}{7A2E3A}\n\\providecolor{heide}{HTML}{4F6B4A}\n\\providecolor{zand}{HTML}{EFE7DA}\n\\begin{document}", 1)
assert r"\include{generated_pedigree}" in skeleton
if "fvextra" not in skeleton:   # same as the notebook preamble: long source lines in verbatim blocks wrap
    skeleton = skeleton.replace("\\begin{document}", "\\usepackage{fvextra}\n\\RecustomVerbatimEnvironment{verbatim}{Verbatim}"
                                "{breaklines,breakanywhere,obeytabs,tabsize=8}\n\\begin{document}", 1)
if PUBLIC:
    # the living family's own chapter stays out of the public edition (the title photo stays in)
    # keep that chapter's own heading, so the generations still open a chapter of their own,
    # and say that generation 1 is left out, as generation 2 does
    import re as _re
    if P["living_chapter"]:   # the one-side books have no living family chapter; their generation 1 is a heading only
        living = os.path.join(DOC, P["living_chapter"].split("{", 1)[1].rstrip("}") + ".tex")
        head = _re.search(r"\\chapter\*?\s*\{([^}]*)\}", open(living, encoding="utf-8").read()) if os.path.isfile(living) else None
        stub = (f"\\chapter{{{head.group(1).strip()}}}\n" if head else "") + \
               "\\section{Generatie 1}\nWeggelaten om privacyredenen.\n"
        skeleton = skeleton.replace(P["living_chapter"], "% left out: privacy\n" + stub, 1)
    # licence page (CC BY 4.0) only in the public edition; text kept next to the skeleton
    licence = open(os.path.join(DOC, "licentie_publiek.tex"), encoding="utf-8").read()
    # the DOI line belongs to one book: put in this book's DOI, or drop the line until it has one
    if P.get("doi"):
        licence = _re.sub(r"10\.5281/zenodo\.\d+", P["doi"], licence)
    else:
        licence = _re.sub(r"\\noindent Permanente vindplaats[^\n]*\n", "", licence)
    skeleton = skeleton.replace("\\end{titlepage}\n", "\\end{titlepage}\n" + licence, 1)
    skeleton = skeleton.replace("\\normalsize\n\\clearpage",
                                "\\noindent Personen uit de jongste generaties zijn om privacyredenen weggelaten.\n\\normalsize\n\\clearpage", 1)
if FAN:
    # a chapter with a fan edition next to it (includes/<name>_fan.tex) replaces the original;
    # after the privacy step, so --public still finds the living chapter under its own name
    import re as _re
    for name in _re.findall(r"\\include\{includes/([^}]+)\}", skeleton):
        if os.path.isfile(os.path.join(DOC, "includes", name + "_fan.tex")):
            skeleton = skeleton.replace(f"\\include{{includes/{name}}}", f"\\include{{includes/{name}_fan}}", 1)
            print(f"{info}fan edition of {name}")
full_tex = skeleton.replace(r"\include{generated_pedigree}", tex_content, 1)

open(os.path.join(BUILD, "pedigree.tex"), "w", encoding="utf-8").write(full_tex)
print(f"{ok}pedigree.tex written: {len(full_tex):,} chars")

def run(cmd):
    r = subprocess.run(cmd, cwd=BUILD, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return r.returncode
lua = ["lualatex", "--shell-escape", "-interaction=nonstopmode", "-file-line-error", "pedigree.tex"]
steps = [("pass 1", lua), ("makeindex", ["makeindex", "pedigree"]), ("pass 2", lua), ("pass 3", lua)]
for label, cmd in [st for st in steps if not (FAN and st[0] == "makeindex")]:
    t = time.time(); rc = run(cmd); print(f"{ok if rc == 0 else nok}{label} rc={rc} {time.time()-t:.0f}s")
pdf = os.path.join(BUILD, "pedigree.pdf")
print(f"{ok if os.path.exists(pdf) else nok}{pdf} {os.path.getsize(pdf)/1e6:.1f} MB" if os.path.exists(pdf) else f"{nok}no pdf")

# --- local only: publish to the Desktop -------------------------------------
# The Colab notebook has no Desktop and no ghostscript, so this lives here and
# not in the notebook. The Drive copy stays manual on purpose: the shared file
# keeps its old name so the link that was sent out keeps working, and that is a
# decision to take per release, not something to automate.
if os.path.exists(pdf):
    import re as _re
    stem = os.path.splitext(os.path.basename(SKELETON))[0]           # nauta-dejonge
    m = _re.match(r"(\d{8})", os.path.basename(GED))                 # date of the export
    stamp = m.group(1) if m else time.strftime("%Y%m%d")
    desktop = os.path.expanduser("~/Desktop")
    suffix = ("-fan" if FAN else "-fanappendix" if FAN_APPENDIX else "") + ("-public" if PUBLIC else "")
    full = os.path.join(desktop, f"{stem}-{stamp}{suffix}.pdf")
    small = os.path.join(desktop, f"{stem}-{stamp}{suffix}-small.pdf")

    shutil.copy2(pdf, full)
    print(f"{ok}{full} {os.path.getsize(full)/1e6:.1f} MB")

    if shutil.which("gs"):
        # FastWebView = linearised: page 1 comes first in the file, so an online viewer (Zenodo's
        # PDF.js preview) can show it while the rest is still loading, instead of a grey box
        t = time.time()
        rc = subprocess.run(["gs", "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.7",
                             "-dPDFSETTINGS=/ebook", "-dFastWebView=true", "-dNOPAUSE", "-dQUIET", "-dBATCH",
                             f"-sOutputFile={small}", pdf],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
        if rc == 0 and os.path.exists(small):
            print(f"{ok}{small} {os.path.getsize(small)/1e6:.1f} MB "
                  f"({os.path.getsize(small)/os.path.getsize(full):.0%} of full, {time.time()-t:.0f}s)")
        else:
            print(f"{nok}ghostscript rc={rc}, no small version")
    else:
        print(f"{info}ghostscript not on PATH, skipping the small version")
