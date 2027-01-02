#!/usr/bin/env python3
"""Validate generated WOCE cruise, line, year, and ship pages."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from woce_common import DATA_OUT, ROOT

SITE = ROOT / "woce-data"
DASH_RE = re.compile("[\u2013\u2014]")
VESSEL_RE = re.compile(r"https://researchvessels\.org/vessels/[^\"']+")
CANON_VESSEL = re.compile(r"^https://researchvessels\.org/vessels/MV-\d+\.html$")
CORRECTIONS = [
    "32MW037_1",
    "31TC044_1",
    "32MW091_1",
    "18DD20020630",
    "32MW080_1",
    "09AR200103",
]


def fail(message: str) -> None:
    raise SystemExit(message)


def read(path: Path) -> str:
    if not path.exists():
        fail(f"Missing {path}")
    return path.read_text(encoding="utf-8")


def json_ld(text: str, label: str) -> dict:
    match = re.search(r'<script type="application/ld\+json">(.*?)</script>', text, re.S)
    if not match:
        fail(f"JSON-LD missing on {label}")
    try:
        payload = json.loads(match.group(1))
    except json.JSONDecodeError as err:
        fail(f"JSON-LD invalid on {label}: {err}")
    for key in ("@context", "@type", "name", "identifier", "url", "isBasedOn"):
        if key not in payload:
            fail(f"JSON-LD {key} missing on {label}")
    if payload["@type"] != "Dataset":
        fail(f"JSON-LD type is not Dataset on {label}")
    if not str(payload["isBasedOn"]).startswith("https://cchdo.ucsd.edu/cruise/"):
        fail(f"JSON-LD isBasedOn is not a CCHDO cruise URL on {label}")
    return payload


def check_page_basics(path: Path, text: str) -> None:
    if DASH_RE.search(text):
        fail(f"Em dash or en dash in {path}")
    if "Skip to content" not in text or 'id="main"' not in text:
        fail(f"Skip link or main region missing on {path}")
    if 'name="viewport"' not in text:
        fail(f"Viewport missing on {path}")
    if (ROOT / "woce").exists():
        fail("A woce/ folder exists")
    for url in VESSEL_RE.findall(text):
        if not CANON_VESSEL.match(url):
            fail(f"Non-canonical vessel URL {url} on {path}")


def main() -> int:
    cruises = json.loads((DATA_OUT / "cruises.json").read_text(encoding="utf-8"))
    by_code = {row["expocode"]: row for row in cruises}
    cruise_pages = sorted((SITE / "cruise").glob("*/index.html"))
    if len(cruise_pages) != 1320:
        fail(f"Expected 1320 cruise pages, found {len(cruise_pages)}")
    line_pages = sorted((SITE / "line").glob("*/index.html"))
    if not (SITE / "line" / "index.html").exists():
        fail("Missing line index")
    if not (SITE / "year" / "index.html").exists() or not (SITE / "ship" / "index.html").exists():
        fail("Missing year or ship index")

    samples = {
        "3175MB93": SITE / "cruise" / "3175MB93" / "index.html",
        "32MW037_1": SITE / "cruise" / "32MW037_1" / "index.html",
        "BIOS19900108": SITE / "cruise" / "BIOS19900108" / "index.html",
        "P15S-cruise": SITE / "cruise" / "3175CG90_1" / "index.html",
    }
    for code in CORRECTIONS:
        samples[code] = SITE / "cruise" / code / "index.html"
    samples["line-P15S"] = SITE / "line" / "P15S" / "index.html"
    samples["line-A20"] = SITE / "line" / "A20" / "index.html"

    for label, path in samples.items():
        text = read(path)
        check_page_basics(path, text)
        if "unknown" not in text and label.startswith("line-") is False:
            # cruise pages with missing fields should say unknown; still require the word on sparse pages
            pass
        if path.parent.parent.name == "cruise" or "/cruise/" in str(path):
            json_ld(text, label)
            if "Cite this cruise" not in text:
                fail(f"Cite box missing on {label}")
            if "Current version at CCHDO" not in text or "2002 release at NCEI" not in text:
                fail(f"Current or 2002 labels missing on {label}")
            if "CLIVAR and Carbon Hydrographic Data Office (CCHDO)" not in text:
                fail(f"CCHDO author string missing on {label}")
            if "Accessed" not in text or "1 January 2027" not in text:
                fail(f"Access date missing on {label}")
            cruise = by_code.get(label) or by_code.get(path.parent.name)
            if cruise and cruise.get("dvd_2002"):
                if "2002 release citation" not in text:
                    fail(f"2002 citation missing on matched cruise {label}")
            elif cruise and "2002 release citation" in text:
                fail(f"2002 citation shown without a matched inventory record on {label}")
            if cruise and not cruise.get("dvd_2002") and "I found no match in the 2002 inventory." not in text:
                fail(f"Unmatched cruise {label} missing the no-match sentence")
            if "Open current files at CCHDO" not in text:
                fail(f"CCHDO button missing on {label}")

    mb93 = read(samples["3175MB93"])
    if "MALCOLM BALDRIGE" not in mb93:
        fail("3175MB93 ship name missing")
    if "Warning: large gap in the recorded track" not in mb93:
        fail("3175MB93 quality flag is not shown as a warning")
    if "ar21_b_nc_ctd.zip" not in mb93:
        fail("3175MB93 2002 package link missing")
    broken = [
        "pr18_j/pr18_i_nc_ctd.zip",
        "p02e/p02e_1_nc_hyd.zip",
        "p02e/p02e_1_nc_ctd.zip",
        "pr17_d/pr17_d_ctd.zip",
        "ar07wa/ar07wa_nc_hyd.zip",
        "ar07wa/ar07wa_nc_ctd.zip",
        "p08n_a/p08n_nc_ctd.zip",
        "p08n_b/p08n_nc_ctd.zip",
        "pr15_gg/pr15_ff_nc_ctd.zip",
        "pr06_h/pr06_h_nc_ctd.zip",
        "pr06_f/pr06_nc_ctd.zip",
    ]
    for path in cruise_pages:
        text = read(path)
        for name in broken:
            if name in text:
                fail(f"Broken 2002 package name {name} still on {path}")
    tully = read(SITE / "cruise" / "18DD9601_1" / "index.html")
    if "pr06_h/pr06_h_nc_ctd.zip" in tully:
        fail("18DD9601_1 still links a missing 2002 CTD package")
    tully_f = read(SITE / "cruise" / "18DD9505_1" / "index.html")
    if "pr06_f/pr06_nc_ctd.zip" in tully_f:
        fail("18DD9505_1 still links a missing 2002 CTD package")
    fixed = read(SITE / "cruise" / "49TU9307_1" / "index.html")
    if "pr18_j_nc_ctd.zip" not in fixed:
        fail("49TU9307_1 missing confirmed 2002 package name")

    moana = read(samples["32MW037_1"])
    if "Moana Wave" not in moana:
        fail("Moana Wave display name missing")
    if "https://researchvessels.org/vessels/MV-0051.html" not in moana:
        fail("Moana Wave vessel URL missing")
    if "1992-05-11" not in moana or "1992-06-11" not in moana:
        fail("32MW037_1 must show CCHDO listed end and verified correction")
    if "Verified date correction" not in moana:
        fail("32MW037_1 correction box missing")
    if "reported to CCHDO" not in moana:
        fail("Correction pages must say the corrections were reported to CCHDO")
    if "accepted" in moana.lower():
        fail("Do not say CCHDO accepted the corrections")

    bios = read(samples["BIOS19900108"])
    if "probable ship" not in bios:
        fail("BIOS cruise missing probable ship label")
    if "Weatherbird II" not in bios:
        fail("BIOS cruise missing display ship name")

    cape = read(SITE / "cruise" / "BIOS19930309" / "index.html")
    if "probable ship" not in cape:
        fail("BIOS19930309 missing probable ship label")
    if "Cape Hatteras relieved Weatherbird II in early 1993." not in cape:
        fail("BIOS19930309 missing the documented probable match reason")
    if "https://researchvessels.org/vessels/MV-0177.html" not in cape:
        fail("BIOS19930309 missing Cape Hatteras vessel URL")

    for code in ("35MF68SUZIL", "35MF71JADE_1", "35MFCIVA_1", "35MF75_1"):
        marion = read(SITE / "cruise" / code / "index.html")
        if "https://researchvessels.org/vessels/MV-1567.html" not in marion:
            fail(f"{code} missing Marion Dufresne (1972) vessel URL")
        if "probable ship" not in marion:
            fail(f"{code} missing probable ship label")
        if "MARION DUFRESNE" not in marion:
            fail(f"{code} display ship name changed")

    belgica = read(SITE / "cruise" / "11BG20220517" / "index.html")
    if "https://researchvessels.org/vessels/MV-1215.html" not in belgica:
        fail("11BG20220517 must link the 2020 Belgica MV-1215")
    if "MV-1442.html" in belgica:
        fail("11BG20220517 still links the 1884 Belgica MV-1442")
    if "11BU20220517" not in belgica:
        fail("11BG20220517 missing CCHDO alias 11BU20220517")

    p15_cruise = read(samples["P15S-cruise"])
    if "/woce-data/line/P15S/" not in p15_cruise:
        fail("P15S cruise page does not link to the P15S line page")

    line_p = read(samples["18DD20020630"])
    if "2002-06-07" not in line_p or "2002-07-07" not in line_p:
        fail("18DD20020630 must show CCHDO listed end and Line P section end")
    if "27 June to 28 July 2002" not in line_p:
        fail("18DD20020630 must mention the full patrol dates")

    dup = read(samples["09AR200103"])
    if "possible duplicate of" not in dup or "/woce-data/cruise/09AR20011029/" not in dup:
        fail("09AR200103 must flag a possible duplicate and link to 09AR20011029")
    if "2001-03-01" not in dup:
        fail("09AR200103 CCHDO listed start was overwritten")

    sparse = read(SITE / "cruise" / "09AR200103" / "index.html")
    if "unknown" not in sparse:
        fail("Sparse cruise page does not show unknown")

    p15s = read(samples["line-P15S"])
    check_page_basics(samples["line-P15S"], p15s)
    for code in ("3175CG90_1", "31DSCG96_1", "09FA20010524", "09SS20090203", "096U20160426"):
        if f"/woce-data/cruise/{code}/" not in p15s:
            fail(f"P15S line page missing {code}")
    if "Occupations recorded in this index" not in p15s:
        fail("P15S line page missing occupations heading")

    a20 = read(samples["line-A20"])
    check_page_basics(samples["line-A20"], a20)
    for code in ("316N151_3", "316N200309", "33AT20120419", "325020210316"):
        if f"/woce-data/cruise/{code}/" not in a20:
            fail(f"A20 line page missing {code}")

    later = json.loads((DATA_OUT / "later_line_cruises.json").read_text(encoding="utf-8"))
    ar07w = read(SITE / "line" / "AR07W" / "index.html")
    first_later = later["AR07W"][0]
    if first_later["url"] not in ar07w:
        fail("AR07W line page missing later CCHDO link")
    if "linked to CCHDO" not in ar07w:
        fail("Later line cruises are not labeled as CCHDO links")

    # CCHDO dates in the index must still match cruise JSON
    for code in CORRECTIONS:
        cruise = by_code[code]
        text = read(SITE / "cruise" / code / "index.html")
        if cruise.get("start") and cruise["start"] not in text:
            fail(f"{code} CCHDO listed start missing from the page")
        if cruise.get("end") and cruise["end"] not in text:
            fail(f"{code} CCHDO listed end missing from the page")

    search = read(SITE / "search.js")
    if "/woce-data/cruise/" not in search:
        fail("Search results do not link to cruise pages")

    landing = read(SITE / "index.html")
    if "/woce-data/line/" not in landing:
        fail("Landing page does not link to line pages")

    ship_index = read(SITE / "ship" / "index.html")
    check_page_basics(SITE / "ship" / "index.html", ship_index)
    if "https://researchvessels.org/vessels/MV-0051.html" not in ship_index:
        fail("Ship list is missing the Moana Wave vessel link")
    if "Moana Wave" not in ship_index:
        fail("Ship list is missing the Moana Wave display name")
    if "probable ship" not in ship_index:
        fail("Ship list is missing the probable ship label")
    if "(1 cruises)" in ship_index or "(1 indexed cruises)" in read(SITE / "line" / "index.html"):
        fail("Singular cruise count still uses a plural label")
    if "Other labels at CCHDO" not in read(SITE / "line" / "index.html"):
        fail("Line index is missing the other CCHDO labels group")
    if "https://researchvessels.org/vessels/MV-1133.html" not in ship_index:
        fail("Ship list is missing the Weatherbird II vessel link")
    sogen_item = ship_index.split("SOGEN MARU", 1)
    if len(sogen_item) < 2 or "https://researchvessels.org/vessels/MV-1573.html" not in sogen_item[1].split("</li>", 1)[0]:
        fail("Ship list is missing the SOGEN MARU vessel link")
    if "wait for a later milestone" in ship_index:
        fail("Ship list still says vessel links wait for a later milestone")

    moana_ship = read(SITE / "ship" / "moana-wave" / "index.html")
    check_page_basics(SITE / "ship" / "moana-wave" / "index.html", moana_ship)
    if "https://researchvessels.org/vessels/MV-0051.html" not in moana_ship:
        fail("Moana Wave ship page is missing MV-0051")
    if "Moana Wave" not in moana_ship:
        fail("Moana Wave ship page is missing the display name")

    weatherbird = read(SITE / "ship" / "weatherbird-ii" / "index.html")
    if "probable ship" not in weatherbird:
        fail("Weatherbird II ship page is missing the probable ship label")
    if "https://researchvessels.org/vessels/MV-1133.html" not in weatherbird:
        fail("Weatherbird II ship page is missing MV-1133")

    polarstern = read(SITE / "ship" / "polarstern" / "index.html")
    if "/woce-data/ship/r-v-polarstern/" not in polarstern:
        fail("Polarstern ship page is missing the checked spelling see-also link")

    sogen_ship = read(SITE / "ship" / "sogen-maru" / "index.html")
    if "https://researchvessels.org/vessels/MV-1573.html" not in sogen_ship:
        fail("SOGEN MARU ship page is missing MV-1573")
    if "SOGEN MARU" not in sogen_ship:
        fail("SOGEN MARU ship page is missing the display name")

    sogen_cruise = read(SITE / "cruise" / "49GD9101_1" / "index.html")
    if "https://researchvessels.org/vessels/MV-1573.html" not in sogen_cruise:
        fail("49GD9101_1 missing Sogen Maru vessel URL")
    if "SOGEN MARU" not in sogen_cruise:
        fail("49GD9101_1 display ship name changed")
    if "probable ship" in sogen_cruise:
        fail("49GD9101_1 should not carry a probable ship label")

    multi = read(SITE / "cruise" / "90CT40_1" / "index.html")
    if "https://researchvessels.org/vessels/MV-0851.html" not in multi:
        fail("90CT40_1 must link the canonical MV-0851 vessel page")
    if "MV-0850.html" in multi:
        fail("90CT40_1 still links the retired MV-0850 vessel page")

    shtokman = read(SITE / "cruise" / "90P431_1" / "index.html")
    if "https://researchvessels.org/vessels/MV-1345.html" not in shtokman:
        fail("90P431_1 must link the canonical MV-1345 vessel page")
    if "MV-0852.html" in shtokman:
        fail("90P431_1 still links the retired MV-0852 vessel page")

    for path in [SITE / "ship" / "index.html", *sorted((SITE / "ship").glob("*/index.html"))]:
        check_page_basics(path, read(path))

    cruise_bytes = sum(path.stat().st_size for path in cruise_pages)
    all_files = [path for path in SITE.rglob("*") if path.is_file()]
    report = {
        "ok": True,
        "cruise_pages": len(cruise_pages),
        "line_pages": len(line_pages),
        "year_pages": len(list((SITE / "year").glob("*/index.html"))),
        "ship_pages": len(list((SITE / "ship").glob("*/index.html"))),
        "woce_data_files": len(all_files),
        "woce_data_bytes": sum(path.stat().st_size for path in all_files),
        "cruise_pages_bytes": cruise_bytes,
        "samples": sorted(samples),
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
