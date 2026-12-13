# arbasoen tools

Command-line helpers around an arbasoen book: check a tree against archive
indexes, bring index scans into the book, audit what the book shows, and draw
maps of where the ancestors came from. They run locally with Python 3 (the map
scripts also need matplotlib), not in Colab. MIT licensed, like the rest of
arbasoen.

The tools grew out of work on Dutch and Flemish family trees kept in
MacFamilyTree, so some of it is Dutch on purpose: the archive portals, the name
matching (spelling variants, patronymics), and the source notes and map labels
that go into the book.

## Settings

| Setting | Used by | What |
|---|---|---|
| `TREE.ged` (argument) | all | the GEDCOM file |
| `--root @I1@` | openarch_check, marriage_audit, generation_map | the root person: the tools work on the direct ancestors |
| `--includes DIR` or `$ARBASOEN_INCLUDES` | scan_candidates, place_scans, transcript_notes, marriage_audit, maps with `--book` | the book's `includes/` folder with the `<id>.tex` pages and scans |

API responses and results are cached in `tools/.cache/`, base map data lives in
`tools/basemap/`; neither is in git.

## Archive checks (Open Archives)

| Script | What it does |
|---|---|
| `openarch_check.py` | Checks the tree's baptisms, marriages and burials against an index on [Open Archives](https://www.openarchieven.nl) (`--archive gra` AlleGroningers, `frl` AlleFriezen, `all`). Searches each person together with a parent or spouse in a year window and sorts the event into confirmed / consistent / conflict / ambiguous / suggest / not found. Read-only. |
| `review_records.py` | Prints the people and roles of the matched records for chosen statuses, to review conflicts by hand. |
| `scan_candidates.py` | From the check results: the scans for confirmed ancestor events that are not in the book yet, with a proposed file name and target page. `--download DIR` fetches them for cropping, `--json` writes the rows for the next two scripts. |
| `place_scans.py` | Copies the cropped scans into `includes/` and adds a source note and figure to the right `<id>.tex`, in date order. Never overwrites a scan. |
| `transcript_notes.py` | For confirmed records without a scan online: writes the index transcript as a text-only source note. |

Typical round:

```
python3 tools/openarch_check.py tree.ged --root @I1@ --out check.md
python3 tools/review_records.py tools/.cache/check_results_gra.json CONFLICT
python3 tools/scan_candidates.py tools/.cache/check_results_gra.json --json rows.json --download scans/
# crop the scans in scans/, then
python3 tools/place_scans.py rows.json scans/ --dry-run
python3 tools/place_scans.py rows.json scans/
python3 tools/transcript_notes.py rows.json --dry-run
```

`openarch_check.py --evidence FILE.csv` skips events that already have a scan
in the book (columns `ref`, `event`, `date`, `evidence`; rows with evidence
`scan` are skipped). Be kind to the API: results are cached and the script
waits between calls.

## Book audit

| Script | What it does |
|---|---|
| `marriage_audit.py` | Lists marriages of ancestors that the book does not show yet (no scan, no text note on the husband's or wife's page). Read-only. |

## Maps

| Script | What it does |
|---|---|
| `fetch_basemap.py` | Downloads the base map data once into `tools/basemap/`: the palaeogeographic maps of the Netherlands for 1500, 1850 and 2000 AD (RCE/Deltares, P. Vos, CC-BY 4.0) and Natural Earth country borders. |
| `generation_map.py` | One map per generation: one dot per place of origin (baptism or birth, else marriage, else death), dot area by number of people, places outside the frame in a box. Uses the coordinates MacFamilyTree writes into the GEDCOM. The base map follows the generation's middle year (before 1650: 1500, until 1932: 1850, later: 2000). |
| `prep_statbel.py` | Turns Statbel's statistical sectors (Belgian open data) into village, municipality and province boundaries for `region_map.py`. |
| `region_map.py` | One overview map for a book whose family stayed in one region, at village level, with an inset of the Low Countries. |

Maps in the book, with the same people as each chapter:

```
python3 tools/fetch_basemap.py
python3 local/run_local.py tree.ged --members-only     # writes local/build/generations.json
python3 tools/generation_map.py tree.ged --all --book  # generatie_NN_kaart.pdf into includes/
python3 local/run_local.py tree.ged                    # each map lands under its generation heading
```

## GEDCOM editing

| Script | What it does |
|---|---|
| `gedcom_edit.py` | A small library to edit a copy of a MacFamilyTree GEDCOM export (notes as NOTE records, places from the `0 _PLAC` place list MacFamilyTree writes): add, move or delete events, notes, names, people, families, parents and places, merge two people or two places, where every operation first checks that the tree looks as expected (`Problem` when not, `Done` when the change is already there). The result can be imported as a new tree. |

## Tests

`tests/run.sh` runs the scripts that need no network against
`tests/tools_demo.ged` (seven invented people).
