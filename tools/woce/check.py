#!/usr/bin/env python3
"""Validate the committed WOCE index. Private rebuild is a separate step."""
from __future__ import annotations

import argparse
import gzip
import json
import shutil
import sys
import tempfile
from pathlib import Path

from build import build, search_record
from woce_common import (
    CRUISE_PAGE_FINGERPRINTS,
    DATA_OUT,
    MISSING_PAGE_COPIES,
    ROOT,
    SNAPSHOTS,
    TOOLS,
    alias_key,
    cruise_page_copies_available,
    find_emails,
    load_cruise_page_fingerprints,
    load_json_path,
    resolve_cruise_page_dir,
    select_cruises,
    sha256_file,
    verify_cruise_page_copies,
)

REQUIRED = [
    "cruises.json",
    "search.json",
    "tracks.json",
    "parameters.json",
    "later_line_cruises.json",
    "alias_collisions.json",
    "inventory_matches.json",
    "quality_flags.json",
    "build_report.json",
    "build_report.md",
]


def fail(message: str) -> None:
    raise SystemExit(message)


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as err:
        fail(f"Invalid JSON in {path}: {err}")


def check_build_years(cruises: list[dict]) -> dict:
    table = load_json(TOOLS / "vessel_build_years.json")
    vessels = table.get("vessels") or {}
    before = []
    older = []
    missing_year = []
    missing_record = []
    retired = []
    for row in cruises:
        vessel = row.get("vessel") or {}
        vessel_id = vessel.get("id")
        if not vessel_id:
            continue
        if vessel_id in {"MV-0850", "MV-0852", "MV-1442"}:
            retired.append(f"{row['expocode']} {vessel_id}")
        record = vessels.get(vessel_id)
        if record is None:
            missing_record.append(f"{row['expocode']} {vessel_id}")
            continue
        built = record.get("built")
        start = row.get("start") or ""
        if built is None or len(start) < 4:
            missing_year.append(
                {
                    "expocode": row["expocode"],
                    "ship": row.get("display_ship_name") or row.get("ship"),
                    "start": start or None,
                    "vessel_id": vessel_id,
                    "build_year": built,
                }
            )
            continue
        start_year = int(start[:4])
        item = {
            "expocode": row["expocode"],
            "ship": row.get("display_ship_name") or row.get("ship"),
            "start": start,
            "vessel_id": vessel_id,
            "build_year": built,
        }
        if start_year < int(built):
            item["reason"] = "start is before the vessel build year"
            before.append(item)
        elif start_year - int(built) > 45:
            item["reason"] = "start is more than 45 years after the vessel build year"
            older.append(item)
    if retired:
        fail("Retired vessel ids remain in the index: " + ", ".join(retired))
    if missing_record:
        fail("Linked vessel ids missing from vessel_build_years.json: " + ", ".join(missing_record))
    if before:
        fail("Linked cruises start before the vessel build year: " + json.dumps(before))
    return {
        "before_build_year": before,
        "more_than_45_years_after_build": older,
        "missing_build_year": missing_year,
        "more_than_45_count": len(older),
    }


def coverage(cruises, tracks, parameters):
    def count(pred):
        return sum(1 for row in cruises if pred(row))

    return {
        "cruises": len(cruises),
        "tracks": len(tracks),
        "with_aliases": count(lambda r: r.get("aliases")),
        "with_dois": count(lambda r: r.get("dois")),
        "with_ports": count(lambda r: r.get("start_port") or r.get("end_port")),
        "with_license": count(lambda r: r.get("license")),
        "high_confidence_vessel_links": count(lambda r: (r.get("vessel") or {}).get("confidence") == "high"),
        "probable_vessel_links": count(lambda r: (r.get("vessel") or {}).get("confidence") == "probable"),
        "unlinked_vessel": count(lambda r: not r.get("vessel")),
        "with_dvd_2002_hydrography": count(lambda r: r.get("dvd_2002")),
        "with_cchdo_current_parsed": count(lambda r: (r.get("cchdo_current") or {}).get("status") == "parsed"),
        "with_cchdo_bottle_or_ctd": count(lambda r: (r.get("cchdo_current") or {}).get("data_types")),
        "era_1990_2002": count(lambda r: r.get("selection") == "era_1990_2002"),
        "later_repeat": count(lambda r: r.get("selection") == "later_repeat"),
        "without_tracks": count(lambda r: not r.get("track_points")),
        "without_ship": count(lambda r: not r.get("ship")),
    }


def check_tree(folder: Path) -> dict:
    if not folder.exists():
        fail(f"Missing output folder {folder}")
    for name in REQUIRED:
        if not (folder / name).exists():
            fail(f"Missing {folder / name}")
    for path in folder.glob("*.json"):
        load_json(path)
    email_hits = []
    for path in folder.iterdir():
        if path.is_file():
            found = find_emails(path.read_text(encoding="utf-8", errors="replace"))
            if found:
                email_hits.append((path.name, found[:3]))
    if email_hits:
        fail(f"Email addresses found: {email_hits}")
    report_md = (folder / "build_report.md").read_text(encoding="utf-8")
    if "\u2014" in report_md or "\u2013" in report_md:
        fail("build_report.md contains an em dash or en dash")

    cruises = load_json(folder / "cruises.json")
    search = load_json(folder / "search.json")
    tracks = load_json(folder / "tracks.json")
    parameters = load_json(folder / "parameters.json")
    collisions = load_json(folder / "alias_collisions.json")
    quality = load_json(folder / "quality_flags.json")
    report = load_json(folder / "build_report.json")
    fingerprints = load_cruise_page_fingerprints(CRUISE_PAGE_FINGERPRINTS)
    raw = load_json_path(SNAPSHOTS / "cchdo_cruise_all.json.gz")
    selected, _rule = select_cruises(raw)
    selected_codes = [cruise["expocode"] for cruise in selected]

    if not isinstance(cruises, list) or not isinstance(search, list):
        fail("cruises.json and search.json must be lists")
    if not isinstance(tracks, dict) or not isinstance(parameters, dict):
        fail("tracks.json and parameters.json must be objects keyed by expocode")
    if len(cruises) != 1320 or len(search) != 1320:
        fail("Expected 1320 cruise and search records")
    cruise_codes = [row["expocode"] for row in cruises]
    if cruise_codes != [row["expocode"] for row in search]:
        fail("Search rows are not in the same expocode order as cruises.json")
    if set(cruise_codes) != set(selected_codes):
        fail("Cruise membership does not match the selected CCHDO set")
    blob = (folder / "cruises.json").read_text(encoding="utf-8")
    for name in (
        "pr18_j/pr18_i_nc_ctd.zip",
        "p02e/p02e_1_nc_ctd.zip",
        "pr17_d/pr17_d_ctd.zip",
        "ar07wa/ar07wa_nc_ctd.zip",
        "pr15_gg/pr15_ff_nc_ctd.zip",
        "pr06_h/pr06_h_nc_ctd.zip",
        "pr06_f/pr06_nc_ctd.zip",
    ):
        if name in blob:
            fail(f"Broken 2002 archive name still in cruises.json: {name}")
    if "pr18_j_nc_ctd.zip" not in blob or "pr15_gg_nc_ctd.zip" not in blob:
        fail("Confirmed 2002 archive names missing from cruises.json")
    if set(fingerprints["pages"]) != set(selected_codes):
        fail("Fingerprint keys do not match the selected cruise set")
    if len(set(cruise_codes)) != len(cruise_codes):
        fail("Duplicate expocodes in cruises.json")

    by_exp = {row["expocode"]: row for row in cruises}
    for row, item in zip(cruises, search):
        projected = search_record(row)
        if projected != item:
            fail(f"Search row does not match the cruise record for {row['expocode']}")
        points = tracks.get(row["expocode"])
        if row.get("track_points"):
            if not points or len(points) != row["track_points"]:
                fail(f"Track length does not match track_points for {row['expocode']}")
            box = row.get("bbox") or {}
            lons = [p[0] for p in points]
            lats = [p[1] for p in points]
            if min(lats) != box.get("south") or max(lats) != box.get("north"):
                fail(f"Track latitudes do not match the bounding box for {row['expocode']}")
        elif row["expocode"] in tracks:
            fail(f"Track exists for a cruise with no track_points: {row['expocode']}")
        current = row.get("cchdo_current") or {}
        if current.get("status") == "parsed":
            if row["expocode"] not in parameters:
                fail(f"Missing parameters for parsed cruise {row['expocode']}")
            parsed = parameters[row["expocode"]]
            if parsed.get("data_types") != current.get("data_types"):
                fail(f"Parameter data types disagree for {row['expocode']}")
        vessel = row.get("vessel") or {}
        if vessel:
            expected = f"https://researchvessels.org/vessels/{vessel.get('id')}.html"
            if vessel.get("url") != expected:
                fail(f"Non-canonical vessel URL for {row['expocode']}")
        if row.get("ship_code") == "32MW" and (vessel.get("id") != "MV-0051" or item.get("display_ship_name") != "Moana Wave"):
            fail(f"Moana Wave display name missing for {row['expocode']}")
        if row["expocode"] == "11BG20220517" and vessel.get("id") != "MV-1215":
            fail("11BG20220517 must link to Belgica MV-1215")
        if row["expocode"] == "BIOS19930309":
            if vessel.get("id") != "MV-0177" or row.get("vessel_link_confidence") != "probable":
                fail("BIOS19930309 must stay a probable Cape Hatteras link")
            if row.get("probable_ship_reason") != "Cape Hatteras relieved Weatherbird II in early 1993.":
                fail("BIOS19930309 is missing the documented probable match reason")
        if item.get("vessel_link_confidence") == "probable":
            if item.get("probable_ship_label") != "probable ship":
                fail(f"Probable ship label missing for {row['expocode']}")
            if row["expocode"] in {"35MF68SUZIL", "35MF71JADE_1", "35MFCIVA_1", "35MF75_1"}:
                if vessel.get("id") != "MV-1567" or item.get("display_ship_name") != "MARION DUFRESNE":
                    fail(f"{row['expocode']} must stay a probable Marion Dufresne link to MV-1567")
            elif item.get("display_ship_name") not in {"Weatherbird II", "Cape Hatteras"}:
                fail(f"BIOS display name missing for {row['expocode']}")
        aliases = item.get("aliases") or []
        keys = [alias_key(value) for value in aliases]
        if len(keys) != len(set(keys)):
            fail(f"Search aliases are not deduplicated for {row['expocode']}")

    if set(parameters) - set(cruise_codes):
        fail("parameters.json has keys outside the cruise set")
    if set(tracks) - set(cruise_codes):
        fail("tracks.json has keys outside the cruise set")
    if set((quality.get("cruises") or {})) - set(cruise_codes):
        fail("quality_flags.json has keys outside the cruise set")

    recomputed = coverage(cruises, tracks, parameters)
    if recomputed["cruises"] != 1320 or recomputed["tracks"] != 1210:
        fail("Coverage totals do not match the expected cruise and track counts")
    if recomputed["high_confidence_vessel_links"] != 948:
        fail("Expected 948 high vessel links")
    if recomputed["probable_vessel_links"] != 340 or recomputed["unlinked_vessel"] != 32:
        fail("Vessel link counts do not match 340 probable and 32 unlinked")
    report_counts = report.get("counts") or {}
    for key, value in recomputed.items():
        if report_counts.get(key) != value:
            fail(f"build_report.json count {key} is {report_counts.get(key)}, recomputed {value}")
    if (report.get("expected_counts") or {}).get("high_confidence_vessel_links") != 948:
        fail("build report baseline is not 948 high links")

    digests = report.get("output_sha256") or {}
    for name, digest in digests.items():
        path = folder / name
        if not path.exists() or sha256_file(path) != digest:
            fail(f"Committed digest mismatch for {name}")

    shared = collisions.get("shared_aliases") or []
    if not any(item.get("alias") == "p15s" for item in shared):
        fail("Normalized alias collision p15s is missing")

    search_gzip = len(gzip.compress((folder / "search.json").read_bytes(), compresslevel=9, mtime=0))
    if search_gzip >= 150 * 1024:
        fail(f"search.json gzip size {search_gzip} is not under 150 KB")
    build_years = check_build_years(cruises)
    if (ROOT / "woce").exists():
        fail("A woce/ folder exists; /woce already serves woce.html")
    return {
        "cruises": recomputed["cruises"],
        "tracks": recomputed["tracks"],
        "high_confidence_vessel_links": recomputed["high_confidence_vessel_links"],
        "probable_vessel_links": recomputed["probable_vessel_links"],
        "unlinked_vessel": recomputed["unlinked_vessel"],
        "search_gzip_bytes": search_gzip,
        "search_bytes": (folder / "search.json").stat().st_size,
        "report_counts": report_counts,
        "build_year_check": build_years,
    }


def hashes(folder: Path) -> dict:
    return {path.name: sha256_file(path) for path in sorted(folder.iterdir()) if path.is_file()}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true", help="Also run the private deterministic rebuild")
    parser.add_argument("--snapshot-dir", type=Path, help="Private cruise page copies")
    args = parser.parse_args(argv)

    current = check_tree(DATA_OUT)
    print(json.dumps({"ok": True, "public_validation": True, "current": current}, indent=2))
    if not args.rebuild:
        return 0

    page_dir = resolve_cruise_page_dir(args.snapshot_dir)
    if not cruise_page_copies_available(page_dir):
        fail("Private rebuild requires cruise page copies. " + MISSING_PAGE_COPIES)
    try:
        raw = load_json_path(SNAPSHOTS / "cchdo_cruise_all.json.gz")
        selected, _rule = select_cruises(raw)
        verify_cruise_page_copies(page_dir, load_cruise_page_fingerprints(), [c["expocode"] for c in selected])
    except RuntimeError as err:
        fail(str(err))

    tmp_parent = Path(tempfile.mkdtemp(prefix=".woce-rebuild-", dir=DATA_OUT.parent))
    try:
        rebuild_dir = tmp_parent / "rebuild"
        build(output_dir=rebuild_dir, replace=False, snapshot_dir=page_dir)
        rebuilt = check_tree(rebuild_dir)
        first = hashes(DATA_OUT)
        second = hashes(rebuild_dir)
        if first != second:
            changed = sorted(name for name in set(first) | set(second) if first.get(name) != second.get(name))
            fail("Rebuild from saved snapshots was not deterministic: " + ", ".join(changed))
        print(json.dumps({"ok": True, "private_rebuild": True, "deterministic": True, "rebuilt": rebuilt}, indent=2))
        return 0
    finally:
        shutil.rmtree(tmp_parent)


if __name__ == "__main__":
    sys.exit(main())
