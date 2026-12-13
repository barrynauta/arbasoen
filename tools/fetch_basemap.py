#!/usr/bin/env python3
"""
fetch_basemap.py [--force]

Downloads the base map data for generation_map.py and region_map.py into
tools/basemap/ (not in git):

- the palaeogeographic maps of the Netherlands for 1500, 1850 and 2000 AD and
  their water courses, by the Rijksdienst voor het Cultureel Erfgoed (RCE) and
  Deltares (P. Vos), CC-BY 4.0, from the RCE WFS service, as GeoJSON in
  EPSG:4326;
- Natural Earth 1:10m country borders (public domain).

The Belgian village boundaries for region_map.py are made separately from
Statbel open data with prep_statbel.py.
"""
import os
import sys
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "basemap")
WFS = "https://services.rce.geovoorziening.nl/paleogeografischekaarten/wfs"
RCE_LAYERS = ("paleogeografie1500nc", "paleogeografie1850nc", "paleogeografie2000nc",
              "paleogeografie_waterlopen")
NATURAL_EARTH = ("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/"
                 "geojson/ne_10m_admin_0_countries.geojson")


def wfs_url(layer):
    return WFS + "?" + urllib.parse.urlencode({
        "service": "WFS", "version": "2.0.0", "request": "GetFeature",
        "typeNames": "paleogeografischekaarten:" + layer,
        "outputFormat": "application/json", "srsName": "EPSG:4326"})


def fetch(url, path, force):
    if os.path.exists(path) and not force:
        print("have      ", os.path.basename(path))
        return
    print("download  ", os.path.basename(path), "...", end=" ", flush=True)
    with urllib.request.urlopen(url, timeout=300) as resp:
        data = resp.read()
    with open(path + ".part", "wb") as fh:
        fh.write(data)
    os.replace(path + ".part", path)
    print(f"{len(data) / 1e6:.1f} MB")


def main():
    force = "--force" in sys.argv
    os.makedirs(OUT, exist_ok=True)
    for layer in RCE_LAYERS:
        fetch(wfs_url(layer), os.path.join(OUT, f"rce_{layer}.geojson"), force)
    fetch(NATURAL_EARTH, os.path.join(OUT, "ne_10m_admin_0_countries.geojson"), force)


if __name__ == "__main__":
    main()
