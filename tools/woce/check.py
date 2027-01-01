#!/usr/bin/env python3
"""Validate the WOCE index build and confirm a deterministic rebuild."""
from __future__ import annotations

import argparse
import gzip
import json
import shutil
import sys
from pathlib import Path

from build import build
from woce_common import (
    DATA_OUT,
    MISSING_PAGE_COPIES,
    ROOT,
    cruise_page_copies_available,
    find_emails,
    load_cruise_page_fingerprints,
    resolve_cruise_page_dir,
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
    report = load_json(folder / "build_report.json")
    if len(cruises) != len(search):
        fail("cruises.json and search.json counts differ")
    high = sum(1 for row in cruises if (row.get("vessel") or {}).get("confidence") == "high")
    probable = sum(1 for row in cruises if (row.get("vessel") or {}).get("confidence") == "probable")
    unlinked = sum(1 for row in cruises if not row.get("vessel"))
    if len(cruises) != 1320:
        fail(f"Expected 1320 cruises, got {len(cruises)}")
    if high != 924:
        fail(f"Expected 924 high vessel links, got {high}")
    if probable != 336:
        fail(f"Expected 336 probable vessel links, got {probable}")
    if unlinked != 60:
        fail(f"Expected 60 unlinked cruises, got {unlinked}")
    if high + probable + unlinked != len(cruises):
        fail("Vessel link counts do not add up")
    for row, item in zip(cruises, search):
        if row.get("probable_ship_label") != item.get("probable_ship_label"):
            fail(f"Search index missing probable ship label for {row['expocode']}")
        vessel = row.get("vessel") or {}
        if vessel:
            expected = f"https://researchvessels.org/vessels/{vessel.get('id')}.html"
            if vessel.get("url") != expected or item.get("vessel_url") != expected:
                fail(f"Non-canonical vessel URL for {row['expocode']}")
    if len({row["expocode"] for row in cruises}) != len(cruises):
        fail("Duplicate expocodes in cruises.json")
    search_gzip = len(gzip.compress((folder / "search.json").read_bytes(), mtime=0))
    if search_gzip != 106259:
        fail(f"search.json gzip size {search_gzip} is not 106259")
    if search_gzip >= 150 * 1024:
        fail(f"search.json gzip size {search_gzip} is not under 150 KB")
    if (ROOT / "woce").exists():
        fail("A woce/ folder exists; /woce already serves woce.html")
    counts = report.get("counts") or {}
    if counts.get("cruises") != 1320 or counts.get("high_confidence_vessel_links") != 924:
        fail("build_report.json counts do not match the committed index")
    if counts.get("probable_vessel_links") != 336 or counts.get("unlinked_vessel") != 60:
        fail("build_report.json vessel counts do not match the committed index")
    return {
        "cruises": len(cruises),
        "tracks": len(tracks),
        "high_confidence_vessel_links": high,
        "probable_vessel_links": probable,
        "unlinked_vessel": unlinked,
        "search_gzip_bytes": search_gzip,
        "search_bytes": (folder / "search.json").stat().st_size,
        "report_counts": counts,
    }


def hashes(folder: Path) -> dict:
    return {
        path.name: sha256_file(path)
        for path in sorted(folder.iterdir())
        if path.is_file()
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-rebuild", action="store_true")
    parser.add_argument(
        "--snapshot-dir",
        type=Path,
        help="Folder of private CCHDO cruise page copies, or a parent that contains cruise_pages/",
    )
    args = parser.parse_args(argv)

    current = check_tree(DATA_OUT)
    page_dir = resolve_cruise_page_dir(args.snapshot_dir)
    pages_present = cruise_page_copies_available(page_dir)

    if args.skip_rebuild or not pages_present:
        message = None
        if not pages_present:
            message = (
                "Cruise page copies are absent, so the deterministic rebuild was skipped. "
                + MISSING_PAGE_COPIES
            )
            print(message)
        print(
            json.dumps(
                {
                    "ok": True,
                    "deterministic": None if not pages_present else False,
                    "rebuild_skipped": True,
                    "page_dir": str(page_dir),
                    "current": current,
                },
                indent=2,
            )
        )
        return 0

    try:
        verify_cruise_page_copies(page_dir, load_cruise_page_fingerprints())
    except RuntimeError as err:
        fail(str(err))

    tmp_parent = DATA_OUT.parent / ".woce-rebuild-check"
    if tmp_parent.exists():
        shutil.rmtree(tmp_parent)
    tmp_parent.mkdir(parents=True, exist_ok=False)
    try:
        rebuild_dir = tmp_parent / "rebuild"
        build(output_dir=rebuild_dir, replace=False, snapshot_dir=page_dir)
        rebuilt = check_tree(rebuild_dir)
        first = hashes(DATA_OUT)
        second = hashes(rebuild_dir)
        if first != second:
            changed = sorted(name for name in set(first) | set(second) if first.get(name) != second.get(name))
            fail("Rebuild from saved snapshots was not deterministic: " + ", ".join(changed))
        print(
            json.dumps(
                {
                    "ok": True,
                    "deterministic": True,
                    "rebuild_skipped": False,
                    "page_dir": str(page_dir),
                    "current": current,
                    "rebuilt": rebuilt,
                    "output_sha256": first,
                },
                indent=2,
            )
        )
        return 0
    finally:
        if tmp_parent.exists():
            shutil.rmtree(tmp_parent)


if __name__ == "__main__":
    sys.exit(main())
