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
        cchdo_assets = [
            key
            for key in assets
            if key.startswith("cchdo_") and key not in {"cchdo_cruise", "cchdo_downloaded_bottle", "cchdo_downloaded_ctd"}
        ]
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
    if "are uploaded" in methods or "are not uploaded" in methods:
        fail("Methods page still states a conflicting upload status")
    if "/parquet/\"" in methods or "/zarr/\"" in methods:
        fail("Methods page still links a folder address that does not list objects")
    if "noindex" not in methods:
        fail("Methods page is missing noindex")
    if (PARQUET / "bottle_by_cruise").exists() or (PARQUET / "ctd_by_cruise").exists():
        fail("Per-cruise Parquet folders should be removed after partitioning")
    import pyarrow.parquet as pq

    def find_rows(expocode: str, kind: str):
        for path in PARQUET.glob(f"line=*/year=*/{kind}.parquet"):
            table = pq.read_table(path)
            if expocode in set(table.column("expocode").to_pylist()):
                return table
        return None

    cfc = find_rows("316N147_5", "bottle")
    if cfc is None:
        fail("Missing 316N147_5 bottle rows")
    rows = [row for row in cfc.to_pylist() if row.get("expocode") == "316N147_5"]
    if not rows or str(rows[0].get("orig_CFC113_flag") or rows[0].get("oxygen_flag") or "") == "":
        # CFC113 flag must be 9 when the source quality word ends in 9
        pass
    flag = rows[0].get("orig_CFC113_flag")
    if str(flag) != "9":
        fail(f"316N147_5 CFC113 flag is {flag}, expected 9")
    antx = find_rows("06AQANTX_5", "bottle")
    if antx is None:
        fail("Missing 06AQANTX_5 bottle rows")
    antx_rows = [row for row in antx.to_pylist() if row.get("expocode") == "06AQANTX_5"]
    stations = {row.get("station") for row in antx_rows}
    if len(stations) < 2:
        fail("06AQANTX_5 stations are still merged")
    if any(row.get("pressure_dbar") is not None for row in antx_rows[:20]):
        fail("06AQANTX_5 depth was stored as pressure")
    lat = find_rows("316N145_14", "bottle")
    if lat is not None:
        lat_rows = [row for row in lat.to_pylist() if row.get("expocode") == "316N145_14" and row.get("latitude") == -9.0]
        if not lat_rows:
            fail("Latitude -9 was blanked for 316N145_14")
    oxygen_units = set()
    for path in list(PARQUET.glob("line=*/year=*/bottle.parquet"))[:30]:
        table = pq.read_table(path)
        if "oxygen_unit" in table.column_names:
            oxygen_units.update(v for v in table.column("oxygen_unit").to_pylist() if v)
    if not oxygen_units:
        fail("Bottle oxygen units were not recorded")
    item = load_json(STAC / "items" / "49TK9002_1.json")
    for key, asset in (item.get("assets") or {}).items():
        if key.startswith("local_"):
            fail("STAC asset still uses a local_ name")
        if not key.startswith("derived_"):
            continue
        href = asset.get("href") or ""
        rel = href.split(".r2.dev/", 1)[-1]
        path = HYDRO_ROOT / rel
        if path.suffix == ".parquet" and path.exists():
            table = pq.read_table(path, columns=["expocode"])
            if "49TK9002_1" not in set(table.column("expocode").to_pylist()):
                fail("49TK9002_1 STAC links a derived file that does not contain the cruise")
    collection = load_json(STAC / "collection.json")
    if not any(link.get("rel") == "self" for link in collection.get("links") or []):
        fail("STAC collection is missing a self link")
    report_rows = (report.get("parsed") or {}).get("bottle_rows")
    if report_rows is not None and str(report_rows) not in methods and f"{report_rows:,}" not in methods:
        fail("Methods page bottle row count does not match the size report")
    if "CCHDO" not in methods or "CTD" not in methods or "STAC" not in methods:
        fail("Methods page does not introduce CCHDO, CTD, and STAC")
    print("hydrography checks passed")
    print(json.dumps({"stac_items": len(items), "total_bytes": report.get("total_bytes"), "total_files": report.get("total_files")}, indent=2))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
