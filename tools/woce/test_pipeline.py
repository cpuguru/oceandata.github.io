#!/usr/bin/env python3
"""Regression tests for the WOCE milestone 1 pipeline."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))

import build
import check
import fetch
import woce_common as common


def assert_true(ok, message):
    if not ok:
        raise SystemExit(message)


def test_sentinel_output():
    dest = Path(tempfile.mkdtemp(prefix="woce-sentinel-"))
    sentinel = dest / "sentinel.txt"
    sentinel.write_text("keep me\n", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(TOOLS / "build.py"), "--output", str(dest)],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert_true(result.returncode != 0, "custom output of an existing directory should fail")
    assert_true(sentinel.exists() and sentinel.read_text(encoding="utf-8") == "keep me\n", "sentinel was deleted")
    shutil.rmtree(dest)


def test_missing_output_argument():
    result = subprocess.run(
        [sys.executable, str(TOOLS / "build.py"), "--no-replace"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert_true(result.returncode != 0, "--no-replace without --output should fail")
    assert_true("explicit --output" in (result.stderr + result.stdout), "missing destination message absent")


def test_empty_and_swapped_mutations():
    src = ROOT / "data" / "woce"
    mutant = Path(tempfile.mkdtemp(prefix="woce-mutant-"))
    shutil.copytree(src, mutant, dirs_exist_ok=True)
    (mutant / "tracks.json").write_text("{}\n", encoding="utf-8")
    (mutant / "parameters.json").write_text("{}\n", encoding="utf-8")
    try:
        check.check_tree(mutant)
        raise SystemExit("empty tracks and parameters were accepted")
    except SystemExit as err:
        assert_true("must be objects" in str(err) or "Track" in str(err) or "parameters" in str(err), str(err))
    shutil.rmtree(mutant)

    swapped = Path(tempfile.mkdtemp(prefix="woce-swap-"))
    shutil.copytree(src, swapped, dirs_exist_ok=True)
    rows = json.loads((swapped / "search.json").read_text(encoding="utf-8"))
    rows[0], rows[1] = rows[1], rows[0]
    (swapped / "search.json").write_text(json.dumps(rows) + "\n", encoding="utf-8")
    try:
        check.check_tree(swapped)
        raise SystemExit("swapped search rows were accepted")
    except SystemExit as err:
        assert_true("order" in str(err) or "does not match" in str(err), str(err))
    shutil.rmtree(swapped)


def test_parser_cases():
    wrong = build.parse_cruise_page(
        '<script type="application/ld+json">'
        + json.dumps({"@type": "DataCatalog", "@id": "https://cchdo.ucsd.edu/cruise/OTHER", "dataset": []})
        + "</script>",
        "ABC",
    )
    assert_true(wrong["status"] == "unparsed", "wrong cruise catalog was accepted")

    graph = build.parse_cruise_page(
        "<script>"
        + json.dumps(
            {
                "@graph": [
                    {
                        "@type": "DataCatalog",
                        "@id": "https://cchdo.ucsd.edu/cruise/ABC",
                        "dataset": [{"@id": "https://cchdo.ucsd.edu/cruise/ABC#ctd", "description": "bottle"}],
                    }
                ]
            }
        )
        + "</script>",
        "ABC",
    )
    assert_true(graph["status"] == "parsed" and graph["data_types"] == ["ctd"], "explicit #ctd fragment lost")

    duplicate = build.parse_cruise_page(
        "<script>"
        + json.dumps(
            {
                "@type": "DataCatalog",
                "@id": "https://cchdo.ucsd.edu/cruise/ABC",
                "dataset": [
                    {"@id": "https://cchdo.ucsd.edu/cruise/ABC#bottle"},
                    {"@id": "https://cchdo.ucsd.edu/cruise/ABC#bottle"},
                ],
            }
        )
        + "</script>",
        "ABC",
    )
    assert_true(duplicate["status"] == "unparsed", "duplicate bottle datasets were overwritten")

    missing = build.parse_cruise_page(
        "<script>"
        + json.dumps(
            {
                "@type": "DataCatalog",
                "@id": "https://cchdo.ucsd.edu/cruise/ABC",
                "dataset": [
                    {
                        "@id": "https://cchdo.ucsd.edu/cruise/ABC#bottle",
                        "variableMeasured": [{"name": "pressure", "minValue": 1, "maxValue": 2}],
                    }
                ],
            }
        )
        + "</script>",
        "ABC",
    )
    assert_true(missing["bottle"]["pressure"]["unit"] is None, "missing pressure unit was defaulted")


def test_track_range():
    warnings = []
    points = build.track_coords(
        {"expocode": "ABC", "geometry": {"track": {"coordinates": [[1, 2], ["bad", 3], [5, 99]]}}},
        warnings,
    )
    assert_true(points == [[1.0, 2.0]], "invalid coordinates were kept")
    assert_true(len(warnings) == 2, "invalid coordinates were not recorded")


def test_robots_url():
    text = "User-agent: *\nDisallow:\n"
    assert_true(fetch.robots_allows_url(text, "https://cchdo.ucsd.edu/cruise/3175MB93", common.USER_AGENT), "empty disallow blocked a cruise URL")
    blocked = "User-agent: *\nDisallow: /cruise/\n"
    assert_true(not fetch.robots_allows_url(blocked, "https://cchdo.ucsd.edu/cruise/3175MB93", common.USER_AGENT), "cruise URL was allowed despite Disallow")


def test_filename_collision():
    assert_true(common.page_snapshot_name("ABC") == "ABC.html.gz", "unexpected snapshot name")
    folder = Path(tempfile.mkdtemp(prefix="woce-pages-"))
    (folder / "ABC.html.gz").write_bytes(b"abc")
    fingerprints = {
        "pages": {
            "ABC": {"file": "ABC.html.gz", "bytes": 3, "sha256": common.sha256_bytes(b"abc")},
            "A/BC": {"file": "A_BC.html.gz", "bytes": 3, "sha256": common.sha256_bytes(b"abc")},
        }
    }
    try:
        common.verify_cruise_page_copies(folder, fingerprints, ["ABC", "A/BC"])
        raise SystemExit("filename collision or missing selected page was accepted")
    except RuntimeError:
        pass
    shutil.rmtree(folder)


def test_changed_cache_and_partial_fingerprints():
    folder = Path(tempfile.mkdtemp(prefix="woce-cache-"))
    (folder / "ABC.html.gz").write_bytes(b"changed")
    fingerprints = {"pages": {"ABC": {"file": "ABC.html.gz", "bytes": 3, "sha256": common.sha256_bytes(b"abc")}}}
    try:
        common.verify_cruise_page_copies(folder, fingerprints, ["ABC"])
        raise SystemExit("changed cache file was accepted")
    except RuntimeError as err:
        assert_true("mismatched" in str(err), str(err))
    try:
        common.verify_cruise_page_copies(folder, fingerprints, ["ABC", "DEF"])
        raise SystemExit("partial fingerprint coverage was accepted")
    except RuntimeError as err:
        assert_true("do not match the selected cruise set" in str(err), str(err))
    shutil.rmtree(folder)


def test_concurrent_checks():
    procs = [
        subprocess.Popen([sys.executable, str(TOOLS / "check.py")], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for _ in range(2)
    ]
    codes = [proc.wait() for proc in procs]
    assert_true(codes == [0, 0], f"concurrent public checks failed: {codes}")


def main():
    test_sentinel_output()
    test_missing_output_argument()
    test_empty_and_swapped_mutations()
    test_parser_cases()
    test_track_range()
    test_robots_url()
    test_filename_collision()
    test_changed_cache_and_partial_fingerprints()
    test_concurrent_checks()
    print("pipeline tests passed")


if __name__ == "__main__":
    main()
