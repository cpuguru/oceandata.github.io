#!/usr/bin/env python3
"""Validate hydrography stage 1 outputs that can be checked without publishing."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from hydro_common import CACHE, DASH_RE, EMAIL_RE, HYDRO_ROOT, PARQUET, REPORTS, ROOT, STAC, load_json, public_base_url

PAGES = [
    ROOT / "woce-data" / "hydrography" / "methods" / "index.html",
    ROOT / "woce-data" / "hydrography" / "provenance" / "index.html",
]
NOTEBOOKS = [
    ROOT / "notebooks" / "woce_hydro_python.ipynb",
    ROOT / "notebooks" / "woce_hydro_r.ipynb",
]


def fail(message: str) -> None:
    raise SystemExit(message)


def main() -> int:
    cruises = load_json(CACHE / "cruises.json")
    if len(cruises) != 1320:
        fail(f"Expected 1320 cruises, found {len(cruises)}")
    items = list((STAC / "items").glob("*.json"))
    if len(items) != 1320:
        fail(f"Expected 1320 STAC items, found {len(items)}")
    for path in items:
        text = path.read_text(encoding="utf-8")
        if EMAIL_RE.search(text):
            fail(f"Email address in {path}")
        item = json.loads(text)
        if item.get("id") + ".json" != path.name:
            fail(f"STAC id mismatch in {path}")
        assets = item.get("assets") or {}
        cchdo_assets = [key for key in assets if key.startswith("cchdo_") and key != "cchdo_cruise"]
        files = load_json(CACHE / "cruise_files.json").get(item["id"]) or []
        if len(cchdo_assets) != len(files):
            fail(f"{item['id']} links {len(cchdo_assets)} CCHDO files, expected {len(files)}")
    bottle_parts = list(PARQUET.glob("line=*/year=*/bottle.parquet"))
    ctd_parts = list(PARQUET.glob("line=*/year=*/ctd.parquet"))
    if not bottle_parts:
        fail("Missing partitioned bottle Parquet files")
    if not ctd_parts:
        fail("Missing partitioned CTD Parquet files")
    if (PARQUET / "bottle.parquet").exists() or (PARQUET / "ctd.parquet").exists():
        fail("Monolithic Parquet files should not remain after partitioning")
    if not (PARQUET / "line=unassigned").exists():
        fail("Missing unassigned Parquet partition")
    sample = load_json(STAC / "items" / items[0].name)
    derived = [key for key in (sample.get("assets") or {}) if key.startswith("derived_")]
    if not derived:
        fail("STAC items are missing derived Parquet or Zarr assets")
    href = sample["assets"][derived[0]]["href"]
    base = public_base_url()
    if base is None:
        if href.startswith("http"):
            fail("Derived STAC href invented a host while public_base_url is unset")
    elif not href.startswith(base.rstrip("/") + "/"):
        fail("Derived STAC href does not use public_base_url")
    report = load_json(REPORTS / "size_report.json")
    if report.get("stac_items") != 1320:
        fail("Size report STAC count is not 1320")
    for path in PAGES + NOTEBOOKS:
        if not path.exists():
            fail(f"Missing {path}")
        text = path.read_text(encoding="utf-8")
        if DASH_RE.search(text):
            fail(f"Em or en dash in {path}")
        if EMAIL_RE.search(text):
            fail(f"Email address in {path}")
    methods = PAGES[0].read_text(encoding="utf-8")
    if "I " not in methods and "I built" not in methods:
        fail("Methods page is not in first person")
    print("hydrography checks passed")
    print(json.dumps({"stac_items": len(items), "total_bytes": report.get("total_bytes"), "total_files": report.get("total_files")}, indent=2))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
