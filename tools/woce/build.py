#!/usr/bin/env python3
"""Build the WOCE cruise index from saved source snapshots.

This script does not fetch live sources. Run fetch.py first, then build.py.
Outputs go to a temporary folder, are validated, compared with the previous
build, and replace data/woce only if checks pass.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import re
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import quote

from woce_common import (
    CCHDO_CRUISE_URL,
    DATA_OUT,
    NOAA_WHP_BASE,
    ROOT,
    SNAPSHOTS,
    TOOLS,
    blank_to_none,
    dump_json,
    find_emails,
    CRUISE_PAGE_FINGERPRINTS,
    MISSING_PAGE_COPIES,
    MUST_STAY_UNLINKED,
    cruise_page_copies_available,
    lines_of,
    load_cruise_links,
    load_cruise_page_fingerprints,
    load_json_path,
    load_vessel_matches,
    resolve_cruise_page_dir,
    resolve_vessel,
    page_snapshot_name,
    programs_of,
    read_maybe_gzip,
    select_cruises,
    sha256_file,
    ship_code_of,
    verify_cruise_page_copies,
    alias_key,
    write_text_lf,
)
import tempfile

PAGE_DIR = resolve_cruise_page_dir()

JSONLD_RE = re.compile(
    r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.I | re.S,
)
# CCHDO pages currently emit JSON-LD in a plain script tag.
SCRIPT_RE = re.compile(r"<script[^>]*>(.*?)</script>", re.I | re.S)
NONE_RE = re.compile(r'(?i)(?<![A-Za-z])none(?![A-Za-z])')


class BuildError(RuntimeError):
    pass


def require(ok, message):
    if not ok:
        raise BuildError(message)


def unique_sorted(values):
    out = []
    seen = set()
    for value in values:
        key = json.dumps(value, sort_keys=True, ensure_ascii=False)
        if key not in seen:
            seen.add(key)
            out.append(value)
    return out


def clean_list(values):
    out = []
    seen = set()
    for value in values or []:
        text = blank_to_none(value)
        if text is None:
            continue
        key = text.casefold()
        if key not in seen:
            seen.add(key)
            out.append(text)
    return out


def people_named(cruise, role):
    names = []
    for person in cruise.get("participants") or []:
        if (person.get("role") or "") == role:
            name = blank_to_none(person.get("name"))
            if name:
                names.append(name)
    return names or None


def license_value(cruise):
    license_obj = cruise.get("license")
    if not license_obj:
        return None
    if isinstance(license_obj, str):
        value = blank_to_none(license_obj)
    elif isinstance(license_obj, dict):
        value = blank_to_none(license_obj.get("license"))
    else:
        return None
    if value and "@" in value:
        return None
    return value


def haversine_km(a, b):
    lon1, lat1 = math.radians(a[0]), math.radians(a[1])
    lon2, lat2 = math.radians(b[0]), math.radians(b[1])
    dlon = lon2 - lon1
    dlat = lat2 - lat1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(h)))


def track_coords(cruise, warnings=None):
    geometry = cruise.get("geometry") or {}
    track = geometry.get("track") or {}
    coords = track.get("coordinates") or []
    points = []
    expocode = cruise.get("expocode")
    for index, pair in enumerate(coords):
        if not isinstance(pair, (list, tuple)) or len(pair) < 2:
            if warnings is not None:
                warnings.append({"expocode": expocode, "index": index, "issue": "skipped_point", "detail": pair})
            continue
        try:
            lon = float(pair[0])
            lat = float(pair[1])
        except (TypeError, ValueError):
            if warnings is not None:
                warnings.append({"expocode": expocode, "index": index, "issue": "non_numeric_coordinate", "detail": pair})
            continue
        if not (math.isfinite(lon) and math.isfinite(lat)):
            if warnings is not None:
                warnings.append({"expocode": expocode, "index": index, "issue": "non_finite_coordinate", "detail": pair})
            continue
        if not (-180 <= lon <= 180 and -90 <= lat <= 90):
            if warnings is not None:
                warnings.append({"expocode": expocode, "index": index, "issue": "out_of_range_coordinate", "detail": [lon, lat]})
            continue
        points.append([lon, lat])
    return points


def quality_flags(cruise, points, warnings):
    flags = []
    start = blank_to_none(cruise.get("startDate"))
    end = blank_to_none(cruise.get("endDate"))
    if start and end and end < start:
        flags.append("reversed_date_range")
    if any(item.get("issue") == "skipped_point" for item in warnings):
        flags.append("skipped_track_point")
    if any(item.get("issue") in {"non_numeric_coordinate", "non_finite_coordinate", "out_of_range_coordinate"} for item in warnings):
        flags.append("rejected_track_point")
    if points:
        for index, point in enumerate(points):
            if point == [0.0, 0.0] or point == [0, 0]:
                left = points[index - 1] if index else None
                right = points[index + 1] if index + 1 < len(points) else None
                if left and right and haversine_km(left, point) > 500 and haversine_km(point, right) > 500:
                    flags.append("isolated_zero_point")
                    break
        for left, right in zip(points, points[1:]):
            if abs(right[0] - left[0]) > 180:
                flags.append("antimeridian_crossing")
                break
        for left, right in zip(points, points[1:]):
            if haversine_km(left, right) > 1000:
                flags.append("large_track_gap")
                break
    return flags or None


def bbox_of(points):
    if not points:
        return None
    lons = [p[0] for p in points]
    lats = [p[1] for p in points]
    west = min(lons)
    east = max(lons)
    wrapped = False
    if east - west > 180:
        positive = [lon for lon in lons if lon >= 0]
        negative = [lon for lon in lons if lon < 0]
        if positive and negative:
            wrapped = True
            west = min(positive)
            east = max(negative)
    return {
        "west": west,
        "south": min(lats),
        "east": east,
        "north": max(lats),
        "wrapped": wrapped,
    }


def parse_number(value):
    text = blank_to_none(value)
    if text is None:
        return None
    try:
        number = float(text)
    except ValueError as err:
        raise BuildError(f"Non-numeric inventory value: {value}") from err
    require(math.isfinite(number), f"Non-finite inventory value: {value}")
    if number in (-99, -999, -9999):
        return None
    return int(number) if number.is_integer() else number


def parse_inventory(text: str):
    lines = text.splitlines()
    require(lines, "NOAA inventory is empty")
    header = [part.strip() for part in lines[0].split("\t")]
    expected = [
        "cd_name",
        "file_path",
        "file_compressed_name",
        "file_name",
        "woce_date_min",
        "woce_date_max",
        "latitude_min",
        "latitude_max",
        "longitude_westmost",
        "longitude_eastmost",
        "pressure_min",
        "pressure_max",
        "EXPOCODE",
        "temperature_min",
        "temperature_max",
        "salinity_min",
        "salinity_max",
        "WOCE_ID",
        "DATA_TYPE",
    ]
    require(header[:19] == expected, "Unexpected NOAA inventory header")
    rows = []
    repaired = []
    bad = []
    for number, line in enumerate(lines[1:], 2):
        if not line.strip():
            continue
        parts = [part.strip() for part in line.split("\t")]
        shifted = False
        if len(parts) == len(header) - 1 and len(parts) > 17 and parts[17] in ("WOCE_BOT", "WOCE_CTD"):
            parts.insert(17, "")
            shifted = True
            repaired.append(number)
        if len(parts) != len(header) or parts[18] not in ("WOCE_BOT", "WOCE_CTD"):
            bad.append({"line": number, "columns": len(parts), "preview": parts[:8]})
            continue
        row = dict(zip(header, parts))
        row["_line"] = number
        row["_shifted_missing_woce_id"] = shifted
        rows.append(row)
    require(not bad, "Unrecognized NOAA inventory rows: " + json.dumps(bad[:10]))
    return rows, repaired


def match_inventory(rows, raw):
    exact = defaultdict(set)
    aliases = defaultdict(set)
    for cruise in raw:
        exact[cruise["expocode"].strip().upper()].add(cruise["expocode"])
        for ref in cruise.get("references") or []:
            if ref.get("type") == "alias" and ref.get("value"):
                aliases[ref["value"].strip().upper()].add(cruise["expocode"])
    matches = {}
    attached = defaultdict(list)
    method_counts = Counter()
    for row in rows:
        expocode = row["EXPOCODE"]
        key = expocode.strip().upper()
        target = None
        method = None
        candidates = set()
        if key in exact:
            candidates = exact[key]
            if len(candidates) == 1:
                target = next(iter(candidates))
                method = "exact" if expocode == target else "case_insensitive"
            else:
                method = "ambiguous"
        elif key in aliases:
            candidates = aliases[key]
            if len(candidates) == 1:
                target = next(iter(candidates))
                method = "alias"
            else:
                method = "ambiguous"
        else:
            method = "unmatched"
        method_counts[method] += 1
        record = {
            "inventory_expocode": expocode,
            "cruise": target,
            "method": method,
        }
        if method == "ambiguous":
            record["candidates"] = sorted(candidates)
        matches[expocode] = record
        if target:
            attached[target].append(row)
    return matches, attached, method_counts


# Inventory names that do not match the NOAA archive file names.
# Each replacement was opened and its EXPOCODE confirmed on 2 January 2027.
ARCHIVE_NAME_FIXES = {
    ("./data/repeat/pacific/pr18/pr18_j/", "pr18_i_nc_ctd.zip"): "pr18_j_nc_ctd.zip",
    ("./data/onetime/pacific/p02/p02e/", "p02e_1_nc_hyd.zip"): "p02e1_nc_hyd.zip",
    ("./data/onetime/pacific/p02/p02e/", "p02e_1_nc_ctd.zip"): "p02e1_nc_ctd.zip",
    ("./data/repeat/pacific/pr17/pr17_d/", "pr17_d_ctd.zip"): "pr17_d_nc_ctd.zip",
    ("./data/repeat/atlantic/ar07w/ar07wa/", "ar07wa_nc_hyd.zip"): "ar07w_a_nc_hyd.zip",
    ("./data/repeat/atlantic/ar07w/ar07wa/", "ar07wa_nc_ctd.zip"): "ar07w_a_nc_ctd.zip",
    ("./data/onetime/pacific/p08/p08n/p08n_a/", "p08n_nc_ctd.zip"): "p08n_a_nc_ctd.zip",
    ("./data/onetime/pacific/p08/p08n/p08n_b/", "p08n_nc_ctd.zip"): "p08n_b_nc_ctd.zip",
    ("./data/repeat/pacific/pr15/pr15_gg/", "pr15_ff_nc_ctd.zip"): "pr15_gg_nc_ctd.zip",
}
# Inventory names with no matching package in the NOAA archive folder.
ARCHIVE_NAME_DROP = {
    ("./data/repeat/pacific/pr06/pr06_h/", "pr06_h_nc_ctd.zip"),
    ("./data/repeat/pacific/pr06/pr06_f/", "pr06_nc_ctd.zip"),
}


def dvd_archive_url(row):
    path = row.get("file_path") or ""
    name = row.get("file_compressed_name") or row.get("file_name") or ""
    require(path.startswith("./data/") and ".." not in path.split("/"), f"Unexpected NOAA path {path}")
    require(name, f"Inventory row {row.get('_line')} has no file name")
    if (path, name) in ARCHIVE_NAME_DROP:
        return None
    name = ARCHIVE_NAME_FIXES.get((path, name), name)
    return NOAA_WHP_BASE + quote(path[2:] + name, safe="/")


def dvd_details(rows):
    if not rows:
        return None
    groups = defaultdict(list)
    for row in rows:
        groups[row["DATA_TYPE"]].append(row)
    out = {}
    for data_type, items in sorted(groups.items()):
        ranges = {}
        counts = {}
        archives = {}
        for param in ("pressure", "temperature", "salinity"):
            lows = []
            highs = []
            count = 0
            for row in items:
                low = parse_number(row.get(param + "_min"))
                high = parse_number(row.get(param + "_max"))
                if low is not None:
                    lows.append(low)
                if high is not None:
                    highs.append(high)
                if low is not None or high is not None:
                    count += 1
            ranges[param] = [min(lows) if lows else None, max(highs) if highs else None] if count else None
            counts[param] = count
        for row in items:
            url = dvd_archive_url(row)
            if not url:
                continue
            archives[url] = archives.get(url, 0) + 1
        key = "CTD" if data_type == "WOCE_CTD" else "bottle"
        out[key] = {
            "records": len(items),
            "parameters": [param for param in ("temperature", "salinity") if counts[param]],
            "parameter_records": counts,
            "pressure": {
                "min": ranges["pressure"][0] if ranges["pressure"] else None,
                "max": ranges["pressure"][1] if ranges["pressure"] else None,
                "unit": "dbar",
                "quantity": "pressure",
            } if ranges["pressure"] else None,
            "ranges": ranges,
            "inventory_expocodes": sorted({row["EXPOCODE"] for row in items}),
            "archives": [{"url": url, "records": count} for url, count in sorted(archives.items())],
            "source": "NOAA 2002 DVD hydrography inventory",
            "note": "Historical 2002 release. Pressure is pressure, not depth.",
        }
    return out


def _catalogs_from_obj(data):
    found = []
    if isinstance(data, dict):
        if data.get("@type") == "DataCatalog":
            found.append(data)
        for item in data.get("@graph") or []:
            found.extend(_catalogs_from_obj(item))
    elif isinstance(data, list):
        for item in data:
            found.extend(_catalogs_from_obj(item))
    return found


def extract_jsonld(html: str, expocode: str):
    candidates = []
    for match in JSONLD_RE.finditer(html):
        candidates.append(match.group(1).strip())
    for match in SCRIPT_RE.finditer(html):
        body = match.group(1).strip()
        if body.startswith("{") or body.startswith("["):
            candidates.append(body)
    expected = CCHDO_CRUISE_URL.format(expocode=expocode)
    matched = []
    mismatched = []
    for body in candidates:
        try:
            data = json.loads(body)
        except json.JSONDecodeError:
            continue
        for catalog in _catalogs_from_obj(data):
            ident = str(catalog.get("@id") or "")
            if ident.rstrip("/") == expected:
                matched.append(catalog)
            else:
                mismatched.append(ident or None)
    if matched:
        return matched[0], None
    if mismatched:
        return None, "Cruise page catalog id did not match the requested cruise."
    return None, "Cruise page snapshot had no readable DataCatalog JSON-LD."


def dataset_kind(dataset):
    ident = str(dataset.get("@id") or "")
    fragment = ident.rsplit("#", 1)[-1].lower() if "#" in ident else ""
    if fragment in {"bottle", "ctd"}:
        return fragment, None
    text = ((dataset.get("name") or "") + " " + (dataset.get("description") or "")).lower()
    bottle = "bottle" in text
    ctd = bool(re.search(r"\bctd\b", text))
    if bottle and ctd:
        return None, "ambiguous_dataset_kind"
    if bottle:
        return "bottle", None
    if ctd:
        return "ctd", None
    return None, None


def parse_cruise_page(html: str, expocode: str):
    data, error = extract_jsonld(html, expocode)
    if data is None:
        return {
            "status": "unparsed",
            "data_types": None,
            "bottle": None,
            "ctd": None,
            "note": error,
        }
    result = {
        "status": "parsed",
        "source": CCHDO_CRUISE_URL.format(expocode=expocode),
        "data_types": [],
        "bottle": None,
        "ctd": None,
        "warnings": [],
    }
    seen = set()
    for dataset in data.get("dataset") or []:
        kind, problem = dataset_kind(dataset)
        if problem:
            result["warnings"].append(problem)
            continue
        if kind is None:
            continue
        if kind in seen:
            result["warnings"].append("duplicate_" + kind)
            result["status"] = "unparsed"
            result["note"] = "Cruise page listed more than one " + kind + " dataset."
            return result
        seen.add(kind)
        parameters = []
        pressure = None
        for variable in dataset.get("variableMeasured") or []:
            pname = blank_to_none(variable.get("name"))
            if not pname:
                continue
            unit = blank_to_none(variable.get("unitText"))
            entry = {
                "name": pname,
                "unit": unit,
                "min": variable.get("minValue") if "minValue" in variable else None,
                "max": variable.get("maxValue") if "maxValue" in variable else None,
            }
            parameters.append(entry)
            if pname == "pressure":
                if unit is None:
                    result["warnings"].append("missing_pressure_unit")
                pressure = {
                    "min": entry["min"],
                    "max": entry["max"],
                    "unit": unit,
                    "quantity": "pressure",
                }
        formats = []
        for dist in dataset.get("distribution") or []:
            formats.append(
                {
                    "name": blank_to_none(dist.get("name")),
                    "encoding": blank_to_none(dist.get("encodingFormat")),
                    "url": blank_to_none(dist.get("contentUrl")),
                }
            )
        block = {
            "parameters": parameters or None,
            "parameter_names": [p["name"] for p in parameters] or None,
            "formats": formats or None,
            "pressure": pressure,
        }
        result[kind] = block
        result["data_types"].append(kind)
    if result["warnings"]:
        result["note"] = "Parser warnings: " + ", ".join(result["warnings"])
    if not result["data_types"]:
        result["data_types"] = None
        result["note"] = result.get("note") or "Cruise page listed no bottle or CTD dataset in JSON-LD."
    else:
        result["data_types"] = sorted(set(result["data_types"]))
    if not result.get("warnings"):
        result.pop("warnings", None)
    return result


def alias_records(cruise):
    records = []
    for ref in cruise.get("references") or []:
        if ref.get("type") == "alias" and ref.get("value"):
            records.append(
                {
                    "value": ref["value"],
                    "organization": blank_to_none(ref.get("organization")),
                }
            )
    return unique_sorted(records) or None


def doi_records(cruise):
    records = []
    for ref in cruise.get("references") or []:
        if ref.get("type") == "doi" and ref.get("value"):
            records.append(
                {
                    "value": ref["value"],
                    "organization": blank_to_none(ref.get("organization")),
                }
            )
    return unique_sorted(records) or None


def load_page(expocode: str):
    path = PAGE_DIR / page_snapshot_name(expocode)
    if not path.exists():
        return None, path
    html = read_maybe_gzip(path).decode("utf-8", "replace")
    return html, path


def require_cruise_page_copies(page_dir: Path | None = None, selected_expocodes: list[str] | None = None) -> Path:
    folder = page_dir or PAGE_DIR
    if not cruise_page_copies_available(folder):
        raise BuildError(MISSING_PAGE_COPIES + f" Looked in {folder}.")
    try:
        verify_cruise_page_copies(folder, load_cruise_page_fingerprints(), selected_expocodes)
    except RuntimeError as err:
        raise BuildError(str(err)) from err
    return folder


def build_records(raw, selected, rule, matches_table, inventory_attached, inventory_matches, page_failures):
    vessel_matches = load_vessel_matches()
    cruise_links = load_cruise_links()
    rows = []
    tracks = {}
    parameters = {}
    bad = []
    missing_pages = []
    unparsed_pages = []
    warning_ledger = []
    quality = {}
    for cruise in selected:
        expocode = cruise["expocode"]
        try:
            point_warnings = []
            points = track_coords(cruise, point_warnings)
            warning_ledger.extend(point_warnings)
            flags = quality_flags(cruise, points, point_warnings)
            html, page_path = load_page(expocode)
            current = None
            if html is None:
                missing_pages.append(expocode)
            else:
                current = parse_cruise_page(html, expocode)
                if current.get("status") != "parsed":
                    unparsed_pages.append(expocode)
            aliases = alias_records(cruise)
            record = {
                "id": cruise.get("id"),
                "expocode": expocode,
                "aliases": aliases,
                "ship": blank_to_none(cruise.get("ship")),
                "ship_code": ship_code_of(expocode),
                "country": blank_to_none(cruise.get("country")),
                "start": blank_to_none(cruise.get("startDate")),
                "end": blank_to_none(cruise.get("endDate")),
                "chief_scientists": people_named(cruise, "Chief Scientist"),
                "co_chief_scientists": people_named(cruise, "Co-Chief Scientist"),
                "woce_lines": clean_list(lines_of(cruise)) or None,
                "programs": clean_list(programs_of(cruise)) or None,
                "bbox": bbox_of(points),
                "track_points": len(points) if points else None,
                "url": CCHDO_CRUISE_URL.format(expocode=quote(expocode, safe="")),
                "dois": doi_records(cruise),
                "license": license_value(cruise),
                "start_port": blank_to_none(cruise.get("start_port")),
                "end_port": blank_to_none(cruise.get("end_port")),
                "vessel": resolve_vessel(cruise, vessel_matches, cruise_links),
                "vessel_link_confidence": None,
                "probable_ship_label": None,
                "probable_ship_reason": None,
                "display_ship_name": None,
                "quality_flags": flags,
                "dvd_2002": dvd_details(inventory_attached.get(expocode) or []),
                "cchdo_current": None
                if current is None
                else {
                    "status": current.get("status"),
                    "data_types": current.get("data_types"),
                    "bottle_parameters": (current.get("bottle") or {}).get("parameter_names"),
                    "ctd_parameters": (current.get("ctd") or {}).get("parameter_names"),
                    "bottle_formats": [
                        item.get("name")
                        for item in ((current.get("bottle") or {}).get("formats") or [])
                        if item.get("name")
                    ]
                    or None,
                    "ctd_formats": [
                        item.get("name")
                        for item in ((current.get("ctd") or {}).get("formats") or [])
                        if item.get("name")
                    ]
                    or None,
                    "bottle_pressure": (current.get("bottle") or {}).get("pressure"),
                    "ctd_pressure": (current.get("ctd") or {}).get("pressure"),
                    "note": current.get("note"),
                    "source": current.get("source"),
                },
                "selection": "era_1990_2002"
                if cruise.get("startDate") and cruise["startDate"][:4] <= "2002"
                else "later_repeat",
            }
            if record["vessel"]:
                record["vessel_link_confidence"] = record["vessel"].get("vessel_link_confidence")
                record["probable_ship_label"] = record["vessel"].get("probable_ship_label")
                record["probable_ship_reason"] = record["vessel"].get("probable_ship_reason")
                record["display_ship_name"] = record["vessel"].get("name")
            else:
                record["display_ship_name"] = record.get("ship")
            if flags:
                quality[expocode] = flags
            if record["cchdo_current"] and record["cchdo_current"].get("note") is None:
                record["cchdo_current"].pop("note", None)
            rows.append(record)
            if points:
                tracks[expocode] = points
            if current and current.get("status") == "parsed":
                parameters[expocode] = {
                    "expocode": expocode,
                    "url": record["url"],
                    "bottle": current.get("bottle"),
                    "ctd": current.get("ctd"),
                    "data_types": current.get("data_types"),
                    "note": "Current CCHDO cruise page values from the saved snapshot. Not the 2002 DVD release.",
                }
        except Exception as err:
            bad.append({"expocode": expocode, "error": str(err)})
    require(not bad, "Bad cruise records were not dropped; build stopped: " + json.dumps(bad[:20]))
    rows.sort(key=lambda item: (item["start"] or "", item["expocode"]))
    require(not missing_pages, "Missing cruise page copies: " + ", ".join(missing_pages[:20]))
    require(not unparsed_pages, "Unparsed cruise pages: " + ", ".join(unparsed_pages[:20]))
    return rows, tracks, parameters, missing_pages, unparsed_pages, warning_ledger, quality


def alias_collisions(rows, raw):
    selected = {row["expocode"] for row in rows}
    current_all = {cruise["expocode"] for cruise in raw}
    alias_owners = defaultdict(set)
    alias_spellings = defaultdict(set)
    current_by_key = {alias_key(code): code for code in current_all}
    for row in rows:
        for alias in row.get("aliases") or []:
            key = alias_key(alias["value"])
            alias_owners[key].add(row["expocode"])
            alias_spellings[key].add(alias["value"])
    shared = []
    equals_other = []
    for key, owners in sorted(alias_owners.items()):
        spellings = sorted(alias_spellings[key])
        if len(owners) > 1:
            shared.append({"alias": key, "spellings": spellings, "cruises": sorted(owners)})
        current = current_by_key.get(key)
        if current and owners != {current}:
            equals_other.append(
                {
                    "alias": key,
                    "spellings": spellings,
                    "listed_by": sorted(owners),
                    "current_expocode": current,
                    "current_in_index": current in selected,
                }
            )
    return {
        "shared_aliases": shared,
        "alias_equals_other_expocode": equals_other,
        "note": (
            "When a code matches more than one cruise, later search should show "
            "a choice. Some aliases are also another cruise current expocode."
        ),
    }


def validate_vessel_links(rows):
    by_exp = {row["expocode"]: row for row in rows}
    high = [row for row in rows if (row.get("vessel") or {}).get("confidence") == "high"]
    probable = [row for row in rows if (row.get("vessel") or {}).get("confidence") == "probable"]
    require(len(probable) == 340, f"Expected 340 probable vessel links, got {len(probable)}")
    weatherbird = [
        row for row in probable if (row.get("vessel") or {}).get("id") == "MV-1133"
    ]
    cape = by_exp.get("BIOS19930309")
    require(len(weatherbird) == 335, f"Expected 335 Weatherbird II probable links, got {len(weatherbird)}")
    require(
        cape
        and (cape.get("vessel") or {}).get("id") == "MV-0177"
        and cape.get("vessel_link_confidence") == "probable"
        and cape.get("probable_ship_label") == "probable ship",
        "BIOS19930309 must link to Cape Hatteras MV-0177 as a probable ship",
    )
    bios_unlinked = [
        row["expocode"]
        for row in rows
        if row["expocode"].startswith("BIOS") and not row.get("vessel")
    ]
    require(len(bios_unlinked) == 26, f"Expected 26 unlinked BIOS cruises, got {len(bios_unlinked)}")
    moana = [row for row in rows if row.get("ship_code") == "32MW"]
    require(len(moana) == 68, f"Expected 68 Moana Wave cruises, got {len(moana)}")
    for row in moana:
        vessel = row.get("vessel") or {}
        require(vessel.get("id") == "MV-0051", f"{row['expocode']} Moana Wave must link to MV-0051")
        require(
            vessel.get("url") == "https://researchvessels.org/vessels/MV-0051.html",
            f"{row['expocode']} Moana Wave URL is not canonical",
        )
        require(row.get("ship") == "MOANA WAVE" or (row.get("ship") or "").upper() == "MOANA WAVE", f"{row['expocode']} ship name changed")
        require(vessel.get("name") == "Moana Wave", f"{row['expocode']} display name must stay Moana Wave")
    for expocode in MUST_STAY_UNLINKED:
        require(expocode in by_exp, f"Missing required unlinked cruise {expocode}")
        require(not by_exp[expocode].get("vessel"), f"{expocode} must stay unlinked")
    for row in rows:
        vessel = row.get("vessel")
        if not vessel:
            require(row.get("vessel_link_confidence") is None, f"{row['expocode']} has confidence without a link")
            require(row.get("probable_ship_label") is None, f"{row['expocode']} has a probable label without a link")
            continue
        url = vessel.get("url") or ""
        require(
            url == f"https://researchvessels.org/vessels/{vessel.get('id')}.html",
            f"{row['expocode']} vessel URL is not canonical: {url}",
        )
        if vessel.get("confidence") == "probable":
            require(row.get("probable_ship_label") == "probable ship", f"{row['expocode']} missing probable ship label")
            require(row.get("vessel_link_confidence") == "probable", f"{row['expocode']} missing probable confidence")
        elif vessel.get("confidence") == "high":
            require(row.get("probable_ship_label") is None, f"{row['expocode']} high link should not carry a probable label")
        else:
            raise BuildError(f"{row['expocode']} has unexpected vessel confidence {vessel.get('confidence')}")
    require(len(high) >= 583, "High confidence vessel links dropped below the previous 583")


def later_line_cruises(raw, rows):
    selected = {row["expocode"] for row in rows}
    line_set = {line for row in rows for line in (row.get("woce_lines") or [])}
    later = defaultdict(list)
    for cruise in raw:
        expocode = cruise["expocode"]
        start = cruise.get("startDate")
        if expocode in selected or not start or start[:4] <= "2002":
            continue
        for line in clean_list(lines_of(cruise)):
            if line in line_set:
                later[line].append(
                    {
                        "expocode": expocode,
                        "start": start,
                        "programs": clean_list(programs_of(cruise)) or None,
                        "url": CCHDO_CRUISE_URL.format(expocode=quote(expocode, safe="")),
                    }
                )
    for line in later:
        later[line].sort(key=lambda item: (item["start"], item["expocode"]))
    return dict(sorted(later.items()))


def dedupe_aliases(aliases):
    out = []
    seen = set()
    for item in aliases or []:
        key = alias_key(item.get("value"))
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(item.get("value"))
    return out


def search_record(row):
    dvd = row.get("dvd_2002") or {}
    current = row.get("cchdo_current") or {}
    vessel = row.get("vessel") or {}
    return {
        "expocode": row["expocode"],
        "aliases": dedupe_aliases(row.get("aliases")) or None,
        "ship": row.get("ship"),
        "display_ship_name": row.get("display_ship_name"),
        "ship_code": row.get("ship_code"),
        "country": row.get("country"),
        "start": row.get("start"),
        "end": row.get("end"),
        "chief_scientists": row.get("chief_scientists"),
        "woce_lines": row.get("woce_lines"),
        "programs": row.get("programs"),
        "bbox": row.get("bbox"),
        "track_points": row.get("track_points"),
        "url": row.get("url"),
        "dois": [item["value"] for item in (row.get("dois") or [])] or None,
        "license": row.get("license"),
        "start_port": row.get("start_port"),
        "end_port": row.get("end_port"),
        "vessel_id": vessel.get("id"),
        "vessel_url": vessel.get("url"),
        "vessel_link_confidence": row.get("vessel_link_confidence"),
        "probable_ship_label": row.get("probable_ship_label"),
        "probable_ship_reason": row.get("probable_ship_reason"),
        "dvd_2002_types": sorted(dvd.keys()) or None,
        "dvd_2002_pressure": {
            key: value.get("pressure") for key, value in dvd.items() if value.get("pressure")
        }
        or None,
        "cchdo_data_types": current.get("data_types"),
        "cchdo_bottle_parameters": current.get("bottle_parameters"),
        "cchdo_ctd_parameters": current.get("ctd_parameters"),
        "selection": row.get("selection"),
    }


def counts_of(rows, tracks):
    def count(pred):
        return sum(1 for row in rows if pred(row))

    return {
        "cruises": len(rows),
        "tracks": len(tracks),
        "with_aliases": count(lambda r: r.get("aliases")),
        "with_dois": count(lambda r: r.get("dois")),
        "with_ports": count(lambda r: r.get("start_port") or r.get("end_port")),
        "with_license": count(lambda r: r.get("license")),
        "high_confidence_vessel_links": count(
            lambda r: (r.get("vessel") or {}).get("confidence") == "high"
        ),
        "probable_vessel_links": count(
            lambda r: (r.get("vessel") or {}).get("confidence") == "probable"
        ),
        "unlinked_vessel": count(lambda r: not r.get("vessel")),
        "with_dvd_2002_hydrography": count(lambda r: r.get("dvd_2002")),
        "with_cchdo_current_parsed": count(
            lambda r: (r.get("cchdo_current") or {}).get("status") == "parsed"
        ),
        "with_cchdo_bottle_or_ctd": count(
            lambda r: (r.get("cchdo_current") or {}).get("data_types")
        ),
        "era_1990_2002": count(lambda r: r.get("selection") == "era_1990_2002"),
        "later_repeat": count(lambda r: r.get("selection") == "later_repeat"),
        "without_tracks": count(lambda r: not r.get("track_points")),
        "without_ship": count(lambda r: not r.get("ship")),
    }


def expected_comparison(counts):
    expected = {
        "cruises": 1320,
        "tracks": 1210,
        "with_aliases": 1005,
        "with_dois": 180,
        "with_ports": 14,
        "high_confidence_vessel_links": 948,
        "probable_vessel_links": 340,
        "unlinked_vessel": 32,
        "with_dvd_2002_hydrography": 289,
    }
    diffs = []
    for key, value in expected.items():
        actual = counts[key]
        if actual != value:
            diffs.append({"field": key, "expected": value, "actual": actual})
    return expected, diffs


def write_outputs(folder: Path, files: dict):
    folder.mkdir(parents=True, exist_ok=True)
    for name, obj in files.items():
        path = folder / name
        if name.endswith(".md"):
            write_text_lf(path, obj)
        else:
            write_text_lf(path, dump_json(obj) if name != "build_report.json" else dump_json(obj, indent=2))


def gzip_size(path: Path) -> int:
    return len(gzip.compress(path.read_bytes(), compresslevel=9, mtime=0))


def scan_outputs_for_emails(folder: Path):
    hits = []
    for path in sorted(folder.iterdir()):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        found = find_emails(text)
        if found:
            hits.append({"file": path.name, "examples": found[:5], "count": len(found)})
    return hits


def scan_none_strings(folder: Path):
    hits = []
    for path in sorted(folder.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        stack = [data]
        while stack:
            item = stack.pop()
            if isinstance(item, str) and item.strip().lower() == "none":
                hits.append(path.name)
                break
            if isinstance(item, dict):
                stack.extend(item.values())
            elif isinstance(item, list):
                stack.extend(item)
    return hits


def compare_previous(previous_dir: Path, counts: dict, rows: list):
    if not (previous_dir / "cruises.json").exists():
        return {"previous_build": False}
    old_rows = json.loads((previous_dir / "cruises.json").read_text(encoding="utf-8"))
    old_counts = json.loads((previous_dir / "build_report.json").read_text(encoding="utf-8")).get("counts") or {}
    gone = sorted({row["expocode"] for row in old_rows} - {row["expocode"] for row in rows})
    require(not gone, "Previous cruises would disappear: " + ", ".join(gone[:20]))
    for key in (
        "cruises",
        "tracks",
        "with_dvd_2002_hydrography",
        "high_confidence_vessel_links",
        "probable_vessel_links",
    ):
        if key in old_counts:
            require(
                counts[key] >= old_counts[key],
                f"{key} decreased from {old_counts[key]} to {counts[key]}; previous build retained",
            )
    return {
        "previous_build": True,
        "previous_counts": old_counts,
        "new_cruises": sorted({row["expocode"] for row in rows} - {row["expocode"] for row in old_rows}),
    }


def render_report_md(report: dict) -> str:
    lines = [
        "# WOCE cruise index build report",
        "",
        "Milestone 1 data pipeline. Generated from saved source snapshots.",
        "Old 2002 DVD values are labeled as the 2002 release. Current CCHDO",
        "parameters come from cruise page snapshots and are not filled from old data.",
        "",
        "## Selection rule",
        "",
        report["selection"]["era"],
        "",
        report["selection"]["later"],
        "",
        f"Era cruises: {report['selection']['era_count']}.",
        f"Later cruises: {report['selection']['later_count']}.",
        f"Selected cruises: {report['selection']['selected_count']}.",
        f"CCHDO cruises with no start date left out: {report['selection']['skipped_no_start_date']}.",
        "",
        "## Counts",
        "",
    ]
    for key, value in report["counts"].items():
        lines.append(f"- {key}: {value}")
    lines.extend(["", "## Expected count comparison", ""])
    if report["count_differences"]:
        for item in report["count_differences"]:
            lines.append(
                f"- {item['field']}: expected {item['expected']}, actual {item['actual']}."
            )
            reason = report["count_difference_reasons"].get(item["field"])
            if reason:
                lines.append(f"  Reason: {reason}")
    else:
        lines.append("All expected counts matched.")
    lines.extend(["", "## Sources", ""])
    for key, source in report["sources"].items():
        lines.append(f"### {key}")
        lines.append("")
        if isinstance(source, dict):
            for field in (
                "url",
                "url_template",
                "retrieved_at",
                "status",
                "sha256",
                "original_sha256",
                "snapshot_sha256",
                "records",
                "fetched",
                "cached",
                "failed",
                "pages",
                "pages_with_sha256",
                "first_retrieved_at",
                "last_retrieved_at",
                "note",
                "snapshot_note",
            ):
                if field in source and source[field] is not None:
                    lines.append(f"- {field}: {source[field]}")
        lines.append("")
    lines.extend(["## Failed fetches", ""])
    if report["failed_fetches"]:
        for item in report["failed_fetches"]:
            lines.append(
                f"- {item.get('source')}: {item.get('url') or item.get('expocode')} "
                f"status {item.get('status')} error {item.get('error')}"
            )
    else:
        lines.append("None.")
    missing = report.get("pages", {}).get("missing_snapshots") or []
    unparsed = report.get("pages", {}).get("unparsed") or []
    lines.extend(["", "## Cruise page snapshots", ""])
    lines.append(f"- missing snapshots: {len(missing)}")
    if missing:
        lines.append("- missing expocodes: " + ", ".join(missing))
    lines.append(f"- unparsed pages: {len(unparsed)}")
    if unparsed:
        lines.append("- unparsed expocodes: " + ", ".join(unparsed))
    lines.extend(
        [
            "",
            "## Inventory",
            "",
            f"- rows: {report['inventory']['rows']}",
            f"- rows with missing WOCE_ID recovered: {report['inventory']['shifted_missing_woce_id']}",
            f"- match methods: {json.dumps(report['inventory']['match_methods'], sort_keys=True)}",
            "",
            "## Sizes",
            "",
        ]
    )
    for name, sizes in report["sizes"].items():
        lines.append(
            f"- {name}: {sizes['bytes']} bytes uncompressed, {sizes['gzip_bytes']} bytes gzip"
        )
    lines.extend(
        [
            "",
            "## Checks",
            "",
            f"- JSON valid: {report['checks']['json_valid']}",
            f"- email addresses in outputs: {report['checks']['email_hits']}",
            f"- unknown stored as the string none: {report['checks']['none_string_hits']}",
            f"- search gzip under 150 KB: {report['checks']['search_gzip_under_150kb']}",
            "",
            "## Notes",
            "",
        ]
    )
    for note in report["notes"]:
        lines.append(f"- {note}")
    lines.append("")
    text = "\n".join(lines)
    require("\u2014" not in text and "\u2013" not in text, "Report contains an em dash or en dash")
    return text


def load_manifest():
    path = SNAPSHOTS / "manifest.json"
    require(path.exists(), "Missing snapshots/manifest.json; run fetch.py first")
    return json.loads(path.read_text(encoding="utf-8"))


def move_path(src: Path, dest: Path) -> None:
    shutil.move(str(src), str(dest))


def resolved(path: Path) -> Path:
    return path.expanduser().resolve()


def protected_paths():
    paths = [ROOT, TOOLS, SNAPSHOTS, DATA_OUT, TOOLS / "snapshots"]
    out = []
    for path in paths:
        resolved_path = resolved(path)
        out.append(resolved_path)
        out.extend(resolved_path.parents)
    return set(out)


def validate_custom_destination(path: Path) -> Path:
    require(path is not None, "Custom output requires an explicit destination")
    dest = resolved(path)
    require(not dest.exists(), "Custom output destination already exists: " + str(dest))
    require(dest not in protected_paths(), "Refusing to write a custom output over a protected path: " + str(dest))
    require(not path.exists() or not path.is_symlink(), "Refusing a symlink custom output")
    return dest


def build(output_dir: Path | None = None, replace: bool = True, snapshot_dir: Path | None = None):
    global PAGE_DIR
    PAGE_DIR = resolve_cruise_page_dir(snapshot_dir)
    manifest = load_manifest()
    raw = load_json_path(SNAPSHOTS / "cchdo_cruise_all.json.gz")
    inventory_text = read_maybe_gzip(SNAPSHOTS / "whp_inventory.txt.gz").decode("latin1")
    selected, rule = select_cruises(raw)
    require_cruise_page_copies(PAGE_DIR, [cruise["expocode"] for cruise in selected])
    require(len({c["expocode"] for c in selected}) == len(selected), "Duplicate selected expocodes")

    inventory_rows, repaired = parse_inventory(inventory_text)
    inventory_matches, attached, method_counts = match_inventory(inventory_rows, raw)

    page_failures = []
    rows, tracks, parameters, missing_pages, unparsed_pages, warning_ledger, quality = build_records(
        raw,
        selected,
        rule,
        None,
        attached,
        inventory_matches,
        page_failures,
    )
    require(len(rows) == len(selected), "Index count does not match selection")
    require(len({row["expocode"] for row in rows}) == len(rows), "Duplicate index expocodes")
    validate_vessel_links(rows)

    collisions = alias_collisions(rows, raw)
    later = later_line_cruises(raw, rows)
    counts = counts_of(rows, tracks)
    expected, diffs = expected_comparison(counts)
    reasons = {}
    if counts["high_confidence_vessel_links"] != 948:
        reasons["high_confidence_vessel_links"] = (
            "The approved baseline is 948 high confidence vessel links. "
            "The earlier figure of 947 is historical only."
        )
    if counts.get("unlinked_vessel") != 32:
        reasons["unlinked_vessel"] = "Expected 32 cruises with no vessel link."
    if counts.get("probable_vessel_links") != 340:
        reasons["probable_vessel_links"] = (
            "Expected 340 probable links from cruise_links_final.csv."
        )
    search = [search_record(row) for row in rows]
    match_rows = []
    attached_counts = Counter()
    for expocode, items in attached.items():
        for row in items:
            attached_counts[row["EXPOCODE"]] += 1
    for expocode, match in sorted(inventory_matches.items()):
        item = dict(match)
        item["attached_records"] = attached_counts[expocode]
        match_rows.append(item)

    sources = {}
    for key, source in (manifest.get("sources") or {}).items():
        if key == "cchdo_cruise_pages":
            pages = source.get("pages") or []
            retrieved = [p.get("retrieved_at") for p in pages if p.get("retrieved_at")]
            sources[key] = {
                "url_template": source.get("url_template"),
                "fetched": source.get("fetched"),
                "cached": source.get("cached"),
                "failed": source.get("failed"),
                "interval_seconds": source.get("interval_seconds"),
                "user_agent": source.get("user_agent"),
                "pages": len(pages),
                "pages_with_sha256": sum(1 for p in pages if p.get("sha256") or p.get("snapshot_sha256")),
                "first_retrieved_at": min(retrieved) if retrieved else None,
                "last_retrieved_at": max(retrieved) if retrieved else None,
                "note": (
                    "Per-page retrieval times and SHA-256 values are in "
                    "tools/woce/snapshots/manifest.json."
                ),
            }
        else:
            sources[key] = {
                k: source.get(k)
                for k in (
                    "url",
                    "retrieved_at",
                    "status",
                    "sha256",
                    "original_sha256",
                    "snapshot_sha256",
                    "records",
                    "note",
                    "snapshot_note",
                    "allowed_cruise_pages",
                    "text",
                )
                if k in source
            }
    sources["vessel_matches"] = {
        "url": "attached vessel_matches_final.csv",
        "path": "tools/woce/vessel_matches_final.csv",
        "sha256": sha256_file(TOOLS / "vessel_matches_final.csv"),
        "note": (
            "Approved replacement for vessel_matches.csv. High confidence rows "
            "are used for cruises not listed in cruise_links_final.csv. "
            "Moana Wave links to MV-0051. Canonical vessel URL form is "
            "https://researchvessels.org/vessels/MV-####.html."
        ),
    }
    sources["cruise_links"] = {
        "url": "attached cruise_links_final.csv",
        "path": "tools/woce/cruise_links_final.csv",
        "sha256": sha256_file(TOOLS / "cruise_links_final.csv"),
        "note": (
            "Per-cruise researchvessels.org links added to the index. "
            "366 high and 340 probable. Probable links carry the label probable ship."
        ),
    }

    failed = list(manifest.get("failures") or []) + page_failures
    notes = [
        "Current CCHDO parameters are read from public cruise pages, not from the 2002 DVD inventory.",
        "If a cruise page snapshot is missing or unparsed, current parameters stay null.",
        "License fields keep the license value only. Contact names and emails are omitted.",
        "Unknown values are null. The string none is not used for missing data.",
        "2002 DVD links are taken from inventory file_path and file names, never built from line names.",
        "Nothing on the public site links to these files in milestone 1.",
    ]
    if missing_pages:
        notes.append("Missing cruise page snapshots: " + ", ".join(missing_pages[:20]))
    if unparsed_pages:
        notes.append("Unparsed cruise pages: " + ", ".join(unparsed_pages[:20]))

    comparison_dir = output_dir or DATA_OUT
    comparison_dir.parent.mkdir(parents=True, exist_ok=True)
    tmp_holder = tempfile.TemporaryDirectory(prefix=".woce-build-", dir=comparison_dir.parent)
    tmp_parent = Path(tmp_holder.name)
    tmp = tmp_parent / "out"
    try:
        files = {
            "cruises.json": rows,
            "search.json": search,
            "tracks.json": tracks,
            "parameters.json": parameters,
            "later_line_cruises.json": later,
            "alias_collisions.json": collisions,
            "inventory_matches.json": match_rows,
            "quality_flags.json": {
                "note": "Source dates and coordinates are unchanged. These flags are warnings for later rendering.",
                "cruises": quality,
                "warnings": warning_ledger,
            },
        }
        write_outputs(tmp, files)
        for path in tmp.glob("*.json"):
            json.loads(path.read_text(encoding="utf-8"))
        email_hits = scan_outputs_for_emails(tmp)
        none_hits = scan_none_strings(tmp)
        require(not email_hits, "Email addresses found in outputs: " + json.dumps(email_hits))
        require(not none_hits, "The string none was used in outputs: " + json.dumps(none_hits))
        search_bytes = (tmp / "search.json").stat().st_size
        search_gzip = gzip_size(tmp / "search.json")
        require(search_gzip < 150 * 1024, f"search.json gzip size {search_gzip} is not under 150 KB")

        sizes = {}
        for path in sorted(tmp.iterdir()):
            if path.name.startswith("build_report."):
                continue
            sizes[path.name] = {"bytes": path.stat().st_size, "gzip_bytes": gzip_size(path)}

        report = {
            "milestone": 1,
            "selection": rule,
            "counts": counts,
            "expected_counts": expected,
            "count_differences": diffs,
            "count_difference_reasons": reasons,
            "sources": sources,
            "failed_fetches": failed,
            "inventory": {
                "rows": len(inventory_rows),
                "shifted_missing_woce_id": len(repaired),
                "shifted_lines_sample": repaired[:12],
                "match_methods": dict(method_counts),
                "unique_inventory_expocodes": len(inventory_matches),
            },
            "alias_collisions": {
                "shared_aliases": len(collisions["shared_aliases"]),
                "alias_equals_other_expocode": len(collisions["alias_equals_other_expocode"]),
            },
            "later_line_cruises": {
                "lines": len(later),
                "entries": sum(len(v) for v in later.values()),
                "unique_cruises": len({item["expocode"] for items in later.values() for item in items}),
            },
            "pages": {
                "missing_snapshots": missing_pages,
                "unparsed": unparsed_pages,
            },
            "sizes": sizes,
            "checks": {
                "json_valid": True,
                "email_hits": 0,
                "none_string_hits": 0,
                "search_bytes": search_bytes,
                "search_gzip_bytes": search_gzip,
                "search_gzip_under_150kb": search_gzip < 150 * 1024,
            },
            "notes": notes,
            "snapshot_manifest_sha256": sha256_file(SNAPSHOTS / "manifest.json"),
        }
        compare_previous(comparison_dir, counts, rows)
        report_md = render_report_md(report)
        write_text_lf(tmp / "build_report.json", dump_json(report, indent=2))
        write_text_lf(tmp / "build_report.md", report_md)
        email_hits = scan_outputs_for_emails(tmp)
        require(not email_hits, "Email addresses found in report outputs: " + json.dumps(email_hits))
        for path in tmp.glob("*.json"):
            json.loads(path.read_text(encoding="utf-8"))

        sizes = {}
        for path in sorted(tmp.iterdir()):
            if path.name.startswith("build_report."):
                continue
            sizes[path.name] = {"bytes": path.stat().st_size, "gzip_bytes": gzip_size(path)}
        report["sizes"] = sizes
        report["output_sha256"] = {
            path.name: sha256_file(path)
            for path in sorted(tmp.iterdir())
            if path.is_file() and not path.name.startswith("build_report.")
        }
        write_text_lf(tmp / "build_report.json", dump_json(report, indent=2))
        write_text_lf(tmp / "build_report.md", render_report_md(report))

        if replace:
            dest = comparison_dir
            dest.parent.mkdir(parents=True, exist_ok=True)
            previous = TOOLS / "previous_build"
            backup = Path(tempfile.mkdtemp(prefix=".woce-previous-", dir=TOOLS))
            try:
                if dest.exists() and any(dest.iterdir()):
                    if previous.exists():
                        move_path(previous, backup / "previous_build")
                    move_path(dest, previous)
                    move_path(tmp, dest)
                else:
                    if dest.exists():
                        dest.rmdir()
                    move_path(tmp, dest)
            except Exception:
                if not dest.exists() and previous.exists():
                    move_path(previous, dest)
                raise
            finally:
                if backup.exists():
                    shutil.rmtree(backup)
        else:
            target = output_dir
            require(target is not None, "Custom output requires an explicit destination")
            require(not target.exists(), "Custom output destination already exists: " + str(target))
            move_path(tmp, target)
        return report
    finally:
        tmp_holder.cleanup()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write here instead of data/woce")
    parser.add_argument("--no-replace", action="store_true", help="Do not replace data/woce")
    parser.add_argument(
        "--snapshot-dir",
        type=Path,
        help="Folder of private CCHDO cruise page copies, or a parent that contains cruise_pages/",
    )
    args = parser.parse_args(argv)
    try:
        if args.no_replace and args.output is None:
            raise BuildError("Custom output requires an explicit --output destination")
        output = args.output
        replace = args.output is None and not args.no_replace
        if output is not None:
            output = validate_custom_destination(output)
            replace = False
        report = build(
            output_dir=output,
            replace=replace,
            snapshot_dir=args.snapshot_dir,
        )
    except BuildError as err:
        print(f"BUILD STOPPED: {err}", file=sys.stderr)
        return 1
    summary = {
        "counts": report["counts"],
        "count_differences": report["count_differences"],
        "failed_fetches": len(report["failed_fetches"]),
        "search_gzip_bytes": report["checks"]["search_gzip_bytes"],
        "search_bytes": report["checks"]["search_bytes"],
    }
    print(dump_json(summary, indent=2), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
