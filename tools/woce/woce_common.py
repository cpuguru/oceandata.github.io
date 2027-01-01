#!/usr/bin/env python3
"""Shared helpers for the WOCE cruise index pipeline."""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = Path(__file__).resolve().parent
SNAPSHOTS = TOOLS / "snapshots"
DEFAULT_CRUISE_PAGE_DIR = SNAPSHOTS / "cruise_pages"
CRUISE_PAGE_FINGERPRINTS = SNAPSHOTS / "cruise_pages.sha256.json"
DATA_OUT = ROOT / "data" / "woce"
VESSEL_MATCHES = TOOLS / "vessel_matches_final.csv"
CRUISE_LINKS = TOOLS / "cruise_links_final.csv"
CANONICAL_VESSEL_RE = re.compile(r"^https://researchvessels\.org/vessels/MV-\d+\.html$")
MV_ID_RE = re.compile(r"^MV-\d+$")
MUST_STAY_UNLINKED = {
    "35MF68SUZIL",
    "35MF71JADE_1",
    "35MFCIVA_1",
    "35MF75_1",
    "492S9110_1",
    "492S9208_1",
    "492SSY9310_1",
    "492SSY9411_1",
    "492SSY9607_1",
    "492SSY9610_1",
}

CCHDO_LIST_URL = "https://cchdo.ucsd.edu/api/v1/cruise/all"
CCHDO_ROBOTS_URL = "https://cchdo.ucsd.edu/robots.txt"
CCHDO_CRUISE_URL = "https://cchdo.ucsd.edu/cruise/{expocode}"
NOAA_INVENTORY_URL = (
    "https://www.nodc.noaa.gov/archive/arc0116/0000841/1.1/data/0-data/"
    "wocedata_1/whp/whp_inventory.txt"
)
NOAA_WHP_BASE = (
    "https://www.nodc.noaa.gov/archive/arc0116/0000841/1.1/data/0-data/"
    "wocedata_1/whp/"
)
VESSEL_URL = "https://researchvessels.org/vessels/{vessel_id}.html"

USER_AGENT = (
    "oceandata.org-woce-index/1.0 "
    "(https://www.oceandata.org/; milestone-1 cruise index; "
    "Python urllib; contact via site)"
)

EMAIL_RE = re.compile(r"[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}", re.I)
NONE_WORDS = {"none", "null", "n/a", "na", "unknown", "-"}

# Repeat-tagged time series programs excluded from the later set, matching
# the approved summary. LINE-W is kept because it is Atlantic Repeat
# hydrography and including it restores the approved 1,320 cruise counts.
LATER_EXCLUDED_TIMESERIES_PROGRAMS = {
    "HOT",
    "BATS",
    "HYDROSTATION S",
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def gzip_bytes(data: bytes) -> bytes:
    return gzip.compress(data, compresslevel=9, mtime=0)


def write_gzip(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip_bytes(data))


def read_maybe_gzip(path: Path) -> bytes:
    data = path.read_bytes()
    if path.suffix == ".gz" or data[:2] == b"\x1f\x8b":
        return gzip.decompress(data)
    return data


def dump_json(obj, *, indent=None) -> str:
    if indent is None:
        return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True) + "\n"
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=indent, sort_keys=True) + "\n"


def write_text_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def alias_key(value: str) -> str:
    return str(value or "").strip().casefold()


def load_json_path(path: Path):
    return json.loads(read_maybe_gzip(path).decode("utf-8"))


def blank_to_none(value):
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text or text.lower() in NONE_WORDS:
            return None
        return text
    return value


def programs_of(cruise: dict) -> list:
    return list((cruise.get("collections") or {}).get("programs") or [])


def groups_of(cruise: dict) -> list:
    return list((cruise.get("collections") or {}).get("groups") or [])


def lines_of(cruise: dict) -> list:
    return list((cruise.get("collections") or {}).get("woce_lines") or [])


def is_gorship_or_clivar(cruise: dict) -> bool:
    for program in programs_of(cruise):
        upper = program.upper()
        if upper in {"GO-SHIP", "CLIVAR", "GO-SHIP ASSOCIATED"} or "GO-SHIP" in upper:
            return True
    return False


def is_repeat_group(cruise: dict) -> bool:
    return any("repeat" in group.lower() for group in groups_of(cruise))


def is_timeseries_group(cruise: dict) -> bool:
    return any(group.lower() == "timeseries" for group in groups_of(cruise))


def excluded_later_timeseries(cruise: dict) -> bool:
    if is_gorship_or_clivar(cruise) or not is_timeseries_group(cruise):
        return False
    programs = {p.upper() for p in programs_of(cruise)}
    return bool(programs & LATER_EXCLUDED_TIMESERIES_PROGRAMS)


def select_cruises(raw: list) -> tuple[list, dict]:
    era = []
    later = []
    skipped_no_start = []
    for cruise in raw:
        start = cruise.get("startDate")
        if not start:
            skipped_no_start.append(cruise.get("expocode"))
            continue
        year = start[:4]
        if "1990" <= year <= "2002":
            era.append(cruise)
            continue
        if year >= "2003" and (is_gorship_or_clivar(cruise) or is_repeat_group(cruise)):
            if excluded_later_timeseries(cruise):
                continue
            later.append(cruise)
    era.sort(key=lambda c: (c.get("startDate") or "", c["expocode"]))
    later.sort(key=lambda c: (c.get("startDate") or "", c["expocode"]))
    selected = era + later
    rule = {
        "era": (
            "Every CCHDO cruise with a start date from 1990 through 2002, "
            "including Bermuda and Hawaii time series such as BATS, HOT, "
            "and Hydrostation S."
        ),
        "later": (
            "CCHDO cruises starting in 2003 or later that are tagged GO-SHIP, "
            "GO-SHIP associated, or CLIVAR, or that belong to a collection "
            "group whose name contains Repeat. Repeat-tagged Timeseries "
            "cruises whose programs are HOT, BATS, or Hydrostation S are "
            "excluded unless they are GO-SHIP or CLIVAR. LINE-W cruise "
            "32OC20080510 is kept: it is Atlantic Repeat hydrography, and "
            "keeping it restores the approved 1,320 cruise set."
        ),
        "era_count": len(era),
        "later_count": len(later),
        "selected_count": len(selected),
        "skipped_no_start_date": len(skipped_no_start),
        "later_first_start": later[0]["startDate"] if later else None,
        "later_last_start": later[-1]["startDate"] if later else None,
        "line_w_included": any(c["expocode"] == "32OC20080510" for c in later),
    }
    return selected, rule


def ship_code_of(expocode: str) -> str | None:
    if not expocode or len(expocode) < 4:
        return None
    return expocode[:4]


def split_semi(value: str) -> list[str]:
    return [part.strip() for part in (value or "").split(";") if part.strip()]


def norm_ship_name(value: str) -> str:
    text = (value or "").casefold()
    text = text.replace("`", "'").replace("'", "'").replace("'", "'")
    return re.sub(r"[^a-z0-9]+", "", text)


def load_vessel_matches(path: Path = VESSEL_MATCHES) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def load_cruise_links(path: Path = CRUISE_LINKS) -> dict[str, dict]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    links = {}
    for row in rows:
        expocode = (row.get("expocode") or "").strip()
        if not expocode:
            raise RuntimeError("cruise_links_final.csv has a row with no expocode")
        if expocode in links:
            raise RuntimeError(f"Duplicate cruise link for {expocode}")
        links[expocode] = row
    return links


def canonical_vessel_url(vessel_id: str) -> str:
    vessel_id = (vessel_id or "").strip()
    if not MV_ID_RE.fullmatch(vessel_id):
        raise RuntimeError(f"Invalid vessel id {vessel_id}")
    url = VESSEL_URL.format(vessel_id=vessel_id)
    if not CANONICAL_VESSEL_RE.fullmatch(url):
        raise RuntimeError(f"Non-canonical vessel URL {url}")
    return url


def vessel_record(vessel_id: str, name: str | None, confidence: str) -> dict:
    record = {
        "id": vessel_id,
        "name": blank_to_none(name),
        "url": canonical_vessel_url(vessel_id),
        "confidence": confidence,
        "vessel_link_confidence": confidence,
        "probable_ship_label": "probable ship" if confidence == "probable" else None,
        "probable_ship_reason": None,
    }
    return record


def year_in_range(cruise: dict, row: dict) -> bool:
    start = cruise.get("startDate") or ""
    if len(start) < 4:
        return True
    year = int(start[:4])
    first = (row.get("first_year") or "").strip()
    last = (row.get("last_year") or "").strip()
    if first and year < int(first):
        return False
    if last and year > int(last):
        return False
    return True


def high_confidence_vessel(cruise: dict, matches: list[dict]) -> dict | None:
    code = ship_code_of(cruise.get("expocode") or "")
    name = cruise.get("ship") or ""
    if not code or not name:
        return None
    hits = []
    for row in matches:
        if row.get("confidence") != "high":
            continue
        vessel_id = (row.get("rv_org_vessel_id") or "").strip()
        if not vessel_id:
            continue
        codes = split_semi(row.get("ship_codes") or "")
        names = split_semi(row.get("cchdo_ship_names") or "")
        if (
            code in codes
            and any(norm_ship_name(name) == norm_ship_name(n) for n in names)
            and year_in_range(cruise, row)
        ):
            hits.append(row)
    ids = {row["rv_org_vessel_id"].strip() for row in hits}
    if len(ids) != 1:
        return None
    vessel_id = next(iter(ids))
    row = next(r for r in hits if r["rv_org_vessel_id"].strip() == vessel_id)
    display = blank_to_none(cruise.get("ship")) or blank_to_none(row.get("vessel"))
    if vessel_id == "MV-0051":
        display = "Moana Wave"
    return vessel_record(vessel_id, display, "high")


def resolve_vessel(cruise: dict, matches: list[dict], cruise_links: dict[str, dict]) -> dict | None:
    expocode = cruise.get("expocode") or ""
    if expocode in MUST_STAY_UNLINKED:
        return None
    link = cruise_links.get(expocode)
    if link:
        confidence = (link.get("link_confidence") or "").strip()
        if confidence not in {"high", "probable"}:
            raise RuntimeError(f"Unexpected link_confidence for {expocode}: {confidence}")
        vessel_id = (link.get("recommended_mv_id") or "").strip()
        url = (link.get("vessel_url") or "").strip()
        canonical = canonical_vessel_url(vessel_id)
        if url != canonical:
            raise RuntimeError(f"Non-canonical vessel URL for {expocode}: {url}")
        display = blank_to_none(link.get("display_ship_name"))
        if vessel_id == "MV-0051":
            display = "Moana Wave"
        if confidence == "probable" and display:
            display = display.replace(" (probable)", "")
        record = vessel_record(vessel_id, display, confidence)
        if expocode == "BIOS19930309":
            record["probable_ship_reason"] = "Cape Hatteras relieved Weatherbird II in early 1993."
        return record
    return high_confidence_vessel(cruise, matches)


def page_snapshot_name(expocode: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", expocode)
    return f"{safe}.html.gz"


MISSING_PAGE_COPIES = (
    "CCHDO cruise page copies are not in this repository. "
    "Set WOCE_SNAPSHOT_DIR or pass --snapshot-dir to the private folder that holds "
    "the .html.gz page copies, or run python3 tools/woce/fetch.py to refetch them "
    "politely after checking robots.txt."
)


def resolve_cruise_page_dir(explicit: str | Path | None = None) -> Path:
    if explicit:
        path = Path(explicit)
    elif os.environ.get("WOCE_SNAPSHOT_DIR"):
        path = Path(os.environ["WOCE_SNAPSHOT_DIR"])
    else:
        path = DEFAULT_CRUISE_PAGE_DIR
    if path.is_dir() and path.name != "cruise_pages" and (path / "cruise_pages").is_dir():
        return path / "cruise_pages"
    return path


def cruise_page_copies_available(page_dir: Path | None = None) -> bool:
    folder = page_dir or resolve_cruise_page_dir()
    if not folder.is_dir():
        return False
    return any(folder.glob("*.html.gz"))


def load_cruise_page_fingerprints(path: Path = CRUISE_PAGE_FINGERPRINTS) -> dict:
    if not path.exists():
        raise RuntimeError(f"Missing cruise page fingerprint list: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    pages = data.get("pages")
    if not isinstance(pages, dict) or not pages:
        raise RuntimeError("cruise_pages.sha256.json has no pages object")
    return data


def verify_cruise_page_copies(
    page_dir: Path,
    fingerprints: dict | None = None,
    selected_expocodes: list[str] | None = None,
) -> None:
    fingerprints = fingerprints or load_cruise_page_fingerprints()
    pages = fingerprints["pages"]
    if selected_expocodes is not None:
        selected = list(selected_expocodes)
        if len(selected) != len(set(selected)):
            raise RuntimeError("Selected expocodes are not unique")
        if set(pages) != set(selected):
            missing_keys = sorted(set(selected) - set(pages))
            extra_keys = sorted(set(pages) - set(selected))
            raise RuntimeError(
                "Fingerprint keys do not match the selected cruise set: "
                f"missing {missing_keys[:8]}, extra {extra_keys[:8]}"
            )
    names = []
    missing = []
    mismatched = []
    for expocode, meta in pages.items():
        expected_name = page_snapshot_name(expocode)
        if meta.get("file") != expected_name:
            raise RuntimeError(f"Non-canonical fingerprint file name for {expocode}: {meta.get('file')}")
        names.append(expected_name)
        path = page_dir / expected_name
        if not path.exists():
            missing.append(expocode)
            continue
        data = path.read_bytes()
        digest = sha256_bytes(data)
        if len(data) != meta["bytes"] or digest != meta["sha256"]:
            mismatched.append(expocode)
    if len(names) != len(set(names)):
        raise RuntimeError("Two expocodes normalize to the same cruise page file name")
    extra = sorted(
        p.name for p in page_dir.glob("*.html.gz") if p.name not in set(names)
    )
    if missing or mismatched or extra:
        raise RuntimeError(
            "Cruise page copies do not match cruise_pages.sha256.json: "
            f"missing {missing[:8]}, mismatched {mismatched[:8]}, extra {extra[:8]}"
        )


def find_emails(text: str) -> list[str]:
    return EMAIL_RE.findall(text or "")


def redact_emails(text: str) -> str:
    return EMAIL_RE.sub("[redacted-email]", text or "")


def redact_emails_in_obj(value):
    if isinstance(value, str):
        return redact_emails(value)
    if isinstance(value, list):
        return [redact_emails_in_obj(item) for item in value]
    if isinstance(value, dict):
        return {key: redact_emails_in_obj(item) for key, item in value.items()}
    return value
