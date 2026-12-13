#!/bin/sh
# Smoke tests for the tools that need no network. Exits nonzero on any surprise.
set -e
cd "$(dirname "$0")/.."
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
GED=tests/tools_demo.ged

mkdir -p "$T/includes"
printf '%s\n' '\begin{figure}[H]' \
  '\includegraphics[width=\linewidth]{includes/19150401_huwelijk_klaas_voorbeeld_trijntje_bakker.jpg}' \
  '\end{figure}' > "$T/includes/I4.tex"

python3 marriage_audit.py "$GED" --root @I1@ --includes "$T/includes" > "$T/audit.md"
grep -q "Listed in the book: 1. Not listed: 2." "$T/audit.md" || { echo "marriage_audit: unexpected counts"; cat "$T/audit.md"; exit 1; }
echo "ok  marriage_audit"

python3 - "$GED" "$T/edited.ged" <<'PY'
import sys
sys.path.insert(0, ".")
from gedcom_edit import Done, Tree
t = Tree(sys.argv[1])
p = t.indi("@I4@")
t.add_event(p, "DEAT", "3 MAR 1960", "Groningen, , Groningen, Nederland")
try:
    t.add_event(p, "DEAT", "3 MAR 1960", "Groningen, , Groningen, Nederland")
    raise SystemExit("gedcom_edit: second add_event should raise Done")
except Done:
    pass
t.save(sys.argv[2])
PY
grep -q "3 MAR 1960" "$T/edited.ged" || { echo "gedcom_edit: event not written"; exit 1; }
echo "ok  gedcom_edit"

if python3 -c "import matplotlib" 2>/dev/null && [ -f basemap/ne_10m_admin_0_countries.geojson ]; then
  python3 generation_map.py "$GED" --root @I1@ --gen 3 --out "$T/maps" > /dev/null
  [ -s "$T/maps/generatie_03_kaart.pdf" ] || { echo "generation_map: no PDF"; exit 1; }
  echo "ok  generation_map"
else
  echo "skip generation_map (needs matplotlib and fetch_basemap.py)"
fi
echo "all passed"
