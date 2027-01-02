#!/usr/bin/env python3
"""Parse CCHDO exchange, WOCE, and netCDF bottle and CTD files."""
from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path

MISSING_VALUES = {-999, -999.0}

STANDARD_NAMES = {
    "SAMPLE_DEPTH": ("depth_m", "m"),
    "CTDPRS": ("pressure_dbar", "dbar"),
    "PRESSURE": ("pressure_dbar", "dbar"),
    "REVPRS": ("rev_pressure_dbar", "dbar"),
    "CTDTMP": ("temperature_degc", "degC"),
    "REVTMP": ("rev_temperature_degc", "degC"),
    "THETA": ("potential_temperature_degc", "degC"),
    "CTDSAL": ("ctd_salinity_pss78", "PSS-78"),
    "SALNTY": ("bottle_salinity_pss78", "PSS-78"),
    "CTDOXY": ("ctd_oxygen", "source"),
    "OXYGEN": ("oxygen", "source"),
    "SILCAT": ("silicate", "source"),
    "NITRAT": ("nitrate", "source"),
    "NITRIT": ("nitrite", "source"),
    "PHSPHT": ("phosphate", "source"),
    "NO2+NO3": ("nitrite_nitrate", "source"),
    "TCARBN": ("dissolved_inorganic_carbon", "source"),
    "ALKALI": ("total_alkalinity", "source"),
    "PH_TOT": ("ph_total", "1"),
    "PH": ("ph", "1"),
    "CFC-11": ("cfc11", "source"),
    "CFC-12": ("cfc12", "source"),
    "CFC113": ("cfc113", "source"),
    "SF6": ("sf6", "source"),
    "TRITUM": ("tritium", "source"),
    "HELIUM": ("helium", "source"),
    "DELHE3": ("delta_helium3", "source"),
    "DELC13": ("delta_c13", "source"),
    "DELC14": ("delta_c14", "source"),
    "CTDRAW": ("ctd_pressure_raw_dbar", "dbar"),
    "DEPTH": ("bottom_depth_m", "m"),
    "LATITUDE": ("latitude", "degrees_north"),
    "LONGITUDE": ("longitude", "degrees_east"),
}

WATER_FLAG_STD = {
    "1": "no_analysis",
    "2": "good",
    "3": "questionable",
    "4": "bad",
    "5": "not_reported",
    "6": "replicate_mean",
    "7": "manual_peak",
    "8": "irregular_peak",
    "9": "missing",
}
CTD_FLAG_STD = {
    "1": "not_calibrated",
    "2": "good",
    "3": "questionable",
    "4": "bad",
    "5": "not_reported",
    "6": "interpolated",
    "7": "despiked",
    "9": "missing",
}
BOTTLE_FLAG_STD = {
    "1": "unavailable",
    "2": "good",
    "3": "leaking",
    "4": "did_not_trip",
    "5": "not_reported",
    "9": "not_drawn",
}

WOCE_BOTTLE_SKIP = {"QUALT", "QUALIT", "QUALT1", "QUALIT1", "QUALT2", "QUALIT2", "QUALT3", "QUALT4"}


def is_quality_name(name: str) -> bool:
    upper = name.upper()
    return upper.startswith("QUALT") or upper.startswith("QUALIT")


def _clean(value):
    if value is None:
        return None
    text = str(value).strip()
    if text == "":
        return None
    return text


def _to_float(value, *, kind="measurement", source_format="exchange"):
    text = _clean(value)
    if text is None:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    if kind == "position":
        if abs(number) >= 999:
            return None
        return number
    if text in {"-99.99", "-99.990", "99.9999", "-9.9999"}:
        return None
    if source_format == "woce" and number <= -9:
        return None
    if number <= -999 or (number < 0 and abs(abs(number) - 999) < 0.051):
        return None
    return number


def _is_missing_number(value) -> bool:
    number = None
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return False
    return number <= -9.0 and (abs(number + 999) < 0.05 or abs(number + 9) < 0.05 or abs(number + 99) < 0.05)


def flag_scheme(parameter: str, data_type: str) -> str:
    name = parameter.upper()
    if name in {"BTLNBR", "BTL_FLAG", "BOTTLE"}:
        return "bottle"
    if data_type == "ctd" or name.startswith("CTD"):
        return "ctd"
    return "water"


def standardize_flag(flag, parameter: str, data_type: str) -> str | None:
    text = _clean(flag)
    if text is None:
        return None
    scheme = flag_scheme(parameter, data_type)
    table = {"bottle": BOTTLE_FLAG_STD, "ctd": CTD_FLAG_STD, "water": WATER_FLAG_STD}[scheme]
    return table.get(text, "unmapped")


def standard_name(parameter: str) -> tuple[str | None, str | None]:
    return STANDARD_NAMES.get(parameter.upper(), (None, None))


def parse_exchange_bottle(text: str, expocode: str) -> dict:
    lines = [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    if not lines:
        return {"ok": False, "error": "empty_exchange_bottle", "rows": []}
    if not lines[0].upper().startswith("BOTTLE"):
        return {"ok": False, "error": "missing_bottle_stamp", "rows": []}
    body = "\n".join(lines[1:])
    reader = csv.reader(io.StringIO(body))
    rows = list(reader)
    if len(rows) < 2:
        return {"ok": False, "error": "short_exchange_bottle", "rows": []}
    header = [cell.strip() for cell in rows[0]]
    units = [cell.strip() for cell in rows[1]] if len(rows) > 1 else []
    data_start = 2
    if units and units[0].upper() in {"EXPOCODE", header[0].upper()}:
        data_start = 1
        units = []
    parsed = []
    for raw in rows[data_start:]:
        if not raw or all(not cell.strip() for cell in raw):
            continue
        if raw[0].strip().upper().startswith("END_DATA"):
            break
        record = {"expocode": expocode, "data_type": "bottle", "source_format": "exchange"}
        values = {}
        flags = {}
        for idx, name in enumerate(header):
            cell = raw[idx].strip() if idx < len(raw) else ""
            if name.endswith("_FLAG_W"):
                flags[name[: -len("_FLAG_W")]] = cell or None
            else:
                values[name] = cell or None
        record["values"] = values
        record["flags"] = flags
        record["units"] = {header[i]: units[i] for i in range(min(len(header), len(units))) if units[i]}
        parsed.append(record)
    return {"ok": True, "rows": parsed, "parameters": header, "units": units}


def parse_exchange_ctd_text(text: str, expocode: str) -> dict:
    lines = text.splitlines()
    headers = {}
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        stripped = line.strip()
        if stripped.upper().startswith("CTD,"):
            idx += 1
            continue
        if stripped.startswith("#") or not stripped:
            idx += 1
            continue
        if "=" in stripped and not stripped.upper().startswith("CTDPRS") and "," not in stripped.split("=", 1)[0]:
            key, value = stripped.split("=", 1)
            headers[key.strip().upper()] = value.strip()
            idx += 1
            continue
        break
    if idx >= len(lines):
        return {"ok": False, "error": "short_exchange_ctd", "rows": []}
    header = [cell.strip() for cell in next(csv.reader([lines[idx]]))]
    idx += 1
    units = []
    if idx < len(lines) and not re.match(r"^\s*[-+]?\d", lines[idx]):
        units = [cell.strip() for cell in next(csv.reader([lines[idx]]))]
        idx += 1
    parsed = []
    for line in lines[idx:]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.upper().startswith("END_DATA"):
            break
        raw = next(csv.reader([line]))
        values = {}
        flags = {}
        for col, name in enumerate(header):
            cell = raw[col].strip() if col < len(raw) else ""
            if name.endswith("_FLAG_W"):
                flags[name[: -len("_FLAG_W")]] = cell or None
            else:
                values[name] = cell or None
        values.setdefault("EXPOCODE", headers.get("EXPOCODE") or expocode)
        values.setdefault("STNNBR", headers.get("STNNBR"))
        values.setdefault("CASTNO", headers.get("CASTNO"))
        values.setdefault("DATE", headers.get("DATE"))
        values.setdefault("TIME", headers.get("TIME"))
        values.setdefault("LATITUDE", headers.get("LATITUDE"))
        values.setdefault("LONGITUDE", headers.get("LONGITUDE"))
        values.setdefault("DEPTH", headers.get("DEPTH"))
        parsed.append(
            {
                "expocode": expocode,
                "data_type": "ctd",
                "source_format": "exchange",
                "values": values,
                "flags": flags,
                "units": {header[i]: units[i] for i in range(min(len(header), len(units))) if units[i]},
            }
        )
    return {"ok": True, "rows": parsed, "headers": headers, "parameters": header}


def parse_exchange_ctd_zip(path: Path, expocode: str) -> dict:
    rows = []
    errors = []
    with zipfile.ZipFile(path) as archive:
        names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
        if not names:
            return {"ok": False, "error": "ctd_zip_has_no_csv", "rows": []}
        for name in names:
            text = archive.read(name).decode("utf-8", "replace")
            parsed = parse_exchange_ctd_text(text, expocode)
            if not parsed.get("ok"):
                errors.append({"file": name, "error": parsed.get("error")})
                continue
            rows.extend(parsed["rows"])
    return {"ok": not errors or bool(rows), "rows": rows, "errors": errors, "profiles": len(names)}


def _split_woce_header(line: str) -> list[str]:
    return [part for part in re.split(r"\s+", line.replace("*", " ").strip()) if part]


def parse_plain_bottle_table(text: str, expocode: str) -> dict:
    lines = [line.rstrip() for line in text.splitlines()]
    rename = {
        "BOTTLE": "BTLNBR",
        "DEPTH": "SAMPLE_DEPTH",
        "NO3": "NITRAT",
        "PO4": "PHSPHT",
        "SIO3": "SILCAT",
        "O2": "OXYGEN",
        "SALT": "SALNTY",
    }
    parsed = []
    station = None
    cast = None
    date = None
    latitude = None
    longitude = None
    names = None
    units = {"DEPTH": "METERS", "NITRAT": "source", "PHSPHT": "source", "SILCAT": "source", "OXYGEN": "source", "SALNTY": "source"}
    for line in lines:
        upper = line.upper()
        if "STATION" in upper and "CAST" in upper:
            parts = line.replace("Cast", " ").replace("CAST", " ").split()
            nums = [p for p in parts if p.replace(".", "", 1).isdigit()]
            if nums:
                station = nums[0]
            if len(nums) > 1:
                cast = nums[1]
            continue
        if "GMT" in upper:
            date = line.strip()
            continue
        if re.search(r"\d+\s+\d+(?:\.\d+)?\s+[NS]\s+\d+\s+\d+(?:\.\d+)?\s+[EW]", line):
            match = re.search(
                r"(\d+)\s+(\d+(?:\.\d+)?)\s+([NS])\s+(\d+)\s+(\d+(?:\.\d+)?)\s+([EW])",
                line,
            )
            if match:
                lat = float(match.group(1)) + float(match.group(2)) / 60.0
                lon = float(match.group(4)) + float(match.group(5)) / 60.0
                latitude = -lat if match.group(3) == "S" else lat
                longitude = -lon if match.group(6) == "W" else lon
            continue
        if "BOTTLE" in upper and ("DEPTH" in upper or "SALT" in upper or "NO3" in upper):
            names = _split_woce_header(line)
            continue
        if names is None:
            continue
        parts = line.split()
        if len(parts) < 2 or not re.match(r"^[\d.+-]", parts[0]):
            continue
        values = {
            "EXPOCODE": expocode,
            "STNNBR": station,
            "CASTNO": cast,
            "DATE": date,
            "LATITUDE": latitude,
            "LONGITUDE": longitude,
        }
        for i, name in enumerate(names):
            key = rename.get(name.upper(), name.upper())
            raw = parts[i] if i < len(parts) else None
            if raw in {"-9999", "-9999.0", "-999"}:
                raw = None
            values[key] = raw
        parsed.append(
            {
                "expocode": expocode,
                "data_type": "bottle",
                "source_format": "woce",
                "values": values,
                "flags": {},
                "units": units,
            }
        )
    if not parsed:
        return {"ok": False, "error": "plain_bottle_header_missing", "rows": []}
    return {"ok": True, "rows": parsed, "parameters": names}


def _spans(line: str) -> list[tuple[int, int, str]]:
    return [(match.start(), match.end(), match.group()) for match in re.finditer(r"\S+", line.replace("*", " ") if False else line)]


def flagged_columns(lines: list[str], header_idx: int, param_names: list[str]) -> list[str]:
    header = lines[header_idx]
    star_line = None
    for line in lines[header_idx + 1 : header_idx + 6]:
        if len(re.findall(r"\*+", line)) >= 2:
            star_line = line
            break
    if not star_line:
        return [name for name in param_names if name.upper() not in {"STNNBR", "CASTNO", "SAMPNO", "BTLNBR"}]
    name_spans = [(match.start(), match.end(), match.group()) for match in re.finditer(r"\S+", header)]
    star_spans = [(match.start(), match.end(), match.group()) for match in re.finditer(r"\*+", star_line)]
    if star_spans and star_spans[-1][2] == "*":
        star_spans = star_spans[:-1]
    flagged = []
    for start, end, name in name_spans:
        if is_quality_name(name) or name.upper() in WOCE_BOTTLE_SKIP:
            continue
        if name not in param_names:
            continue
        for star_start, star_end, _stars in star_spans:
            if star_start < end and star_end > start:
                flagged.append(name)
                break
    return flagged


def parse_woce_bottle(text: str, expocode: str) -> dict:
    lines = [line.rstrip("\n") for line in text.splitlines() if line.strip()]
    if not lines:
        return {"ok": False, "error": "empty_woce_bottle", "rows": []}
    header_idx = None
    for i, line in enumerate(lines):
        if "STNNBR" in line.upper() or "CASTNO" in line.upper():
            header_idx = i
            break
    if header_idx is None:
        return parse_plain_bottle_table(text, expocode)
    names = _split_woce_header(lines[header_idx])
    units_line = lines[header_idx + 1] if header_idx + 1 < len(lines) else ""
    units = _split_woce_header(units_line) if units_line.strip().endswith("*") or header_idx + 1 < len(lines) else []
    data_start = header_idx + 1
    while data_start < len(lines) and (
        lines[data_start].strip().endswith("*") or set(lines[data_start].strip()) <= {"*", " "}
    ):
        data_start += 1
    quality_names = [name for name in names if is_quality_name(name)]
    param_names = [name for name in names if name.upper() not in WOCE_BOTTLE_SKIP and not is_quality_name(name)]
    flag_params = flagged_columns(lines, header_idx, param_names)
    while data_start < len(lines):
        probe = lines[data_start].split()
        if not probe:
            data_start += 1
            continue
        if re.match(r"^[\d.+-]", probe[0]) or (len(probe) > 1 and re.match(r"^[\d.+-]", probe[1])):
            break
        data_start += 1
    parsed = []
    for line in lines[data_start:]:
        if line.strip().startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        values = {}
        flags = {}
        for i, name in enumerate(param_names):
            values[name] = parts[i] if i < len(parts) else None
        quality = ""
        if quality_names:
            quality = "".join(parts[len(param_names) :])
        for i, name in enumerate(flag_params):
            if i < len(quality):
                flags[name] = quality[i]
        values.setdefault("EXPOCODE", expocode)
        parsed.append(
            {
                "expocode": expocode,
                "data_type": "bottle",
                "source_format": "woce",
                "values": values,
                "flags": flags,
                "units": {},
            }
        )
    return {"ok": True, "rows": parsed, "parameters": names}


def _dms_to_decimal(text: str) -> float | None:
    cleaned = text.replace(":", " ")
    parts = [p for p in re.split(r"\s+", cleaned.strip()) if p]
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        return None
    if not nums:
        return None
    sign = -1 if nums[0] < 0 else 1
    deg = abs(nums[0])
    minutes = nums[1] if len(nums) > 1 else 0
    seconds = nums[2] if len(nums) > 2 else 0
    return sign * (deg + minutes / 60.0 + seconds / 3600.0)


def parse_whp_ctd_ascii(text: str, expocode: str) -> dict:
    lines = text.splitlines()
    headers = {"EXPOCODE": expocode}
    header_idx = None
    for i, line in enumerate(lines):
        upper = line.upper()
        if "STNNBR" in upper or re.search(r"\bTNNBR\b", upper):
            match = re.search(r"S?TNNBR\s+(.+?)\s+CASTNO", line, re.I)
            if match:
                station = "".join(ch for ch in match.group(1) if ch.isprintable()).strip()
                headers["STNNBR"] = station.replace(" ", "")
            match = re.search(r"CASTNO\s+(\S+)", line, re.I)
            if match:
                headers["CASTNO"] = match.group(1).strip()
        if "DATE" in upper and ("EXPOCODE" in upper or "XPOCODE" in upper):
            match = re.search(r"DATE\s+(\S+)", line, re.I)
            if match:
                headers["DATE"] = match.group(1)
        if ("CTDPRS" in upper or "TDPRS" in upper) and header_idx is None:
            header_idx = i
            break
    if header_idx is None:
        return {"ok": False, "error": "whp_ctd_header_missing", "rows": []}
    names = _split_woce_header(lines[header_idx])
    quality_names = [name for name in names if name.upper().startswith("QUALT")]
    param_names = [name for name in names if not name.upper().startswith("QUALT")]
    data_start = header_idx + 1
    while data_start < len(lines) and (
        not lines[data_start].strip()
        or lines[data_start].strip().endswith("*")
        or set(lines[data_start].strip()) <= {"*", " "}
        or not re.match(r"^[\s\d.+-]", lines[data_start])
    ):
        data_start += 1
    parsed = []
    for line in lines[data_start:]:
        parts = line.split()
        if len(parts) < 2:
            continue
        if not re.match(r"^[\d.+-]", parts[0]):
            continue
        values = {
            "EXPOCODE": expocode,
            "STNNBR": headers.get("STNNBR"),
            "CASTNO": headers.get("CASTNO"),
            "DATE": headers.get("DATE"),
        }
        flags = {}
        for i, name in enumerate(param_names):
            raw_name = name.upper()
            if raw_name in {"TDPRS", "CTDPRS"}:
                key = "CTDPRS"
            elif raw_name in {"CTDTEMP", "TDTEMP", "CTDTMP"}:
                key = "CTDTMP"
            elif raw_name in {"TDSAL", "CTDSAL"}:
                key = "CTDSAL"
            elif raw_name in {"TDOXY", "CTDOXY"}:
                key = "CTDOXY"
            else:
                key = raw_name
            values[key] = parts[i] if i < len(parts) else None
        quality = "".join(parts[len(param_names) :]) if quality_names else ""
        flag_params = [name for name in param_names if name.upper() not in {"NUMBER", "NOBS"}]
        for i, name in enumerate(flag_params):
            if i < len(quality):
                raw_name = name.upper()
                if raw_name in {"TDPRS", "CTDPRS"}:
                    key = "CTDPRS"
                elif raw_name in {"CTDTEMP", "TDTEMP", "CTDTMP"}:
                    key = "CTDTMP"
                elif raw_name in {"TDSAL", "CTDSAL"}:
                    key = "CTDSAL"
                elif raw_name in {"TDOXY", "CTDOXY"}:
                    key = "CTDOXY"
                else:
                    key = raw_name
                flags[key] = quality[i]
        parsed.append(
            {
                "expocode": expocode,
                "data_type": "ctd",
                "source_format": "woce",
                "values": values,
                "flags": flags,
                "units": {},
            }
        )
    return {"ok": bool(parsed), "rows": parsed, "headers": headers}


def parse_woce_ctd_prs(text: str, expocode: str) -> dict:
    if "CTDPRS" in text.upper() or "TDPRS" in text.upper():
        parsed = parse_whp_ctd_ascii(text, expocode)
        if parsed.get("ok"):
            return parsed
    if "Sea-Bird" in text or "SBE" in text:
        return {"ok": False, "error": "raw_seabird_file", "rows": []}
    headers = {"EXPOCODE": expocode}
    lines = text.splitlines()
    data_idx = None
    columns = []
    for i, line in enumerate(lines):
        if "Sta.#" in line or "STA.#" in line.upper():
            match = re.search(r"Sta\.#:\s*([^\s|]+)", line, re.I)
            if match:
                headers["STNNBR"] = match.group(1)
        if "Date:" in line:
            match = re.search(r"Date:\s*([0-9A-Za-z\-]+)", line)
            if match:
                headers["DATE"] = match.group(1)
        if "St.Lat" in line or "LATITUDE" in line.upper():
            match = re.search(r"St\.Lat\.:\s*([^\|]+)", line)
            if match:
                headers["LATITUDE"] = _dms_to_decimal(match.group(1))
        if "St.Long" in line:
            match = re.search(r"St\.Long:\s*([^\|]+)", line)
            if match:
                headers["LONGITUDE"] = _dms_to_decimal(match.group(1))
        if set(line.strip()) <= {"-"} and len(line.strip()) > 10:
            data_idx = i + 1
            break
    if data_idx is None:
        return {"ok": False, "error": "woce_ctd_data_missing", "rows": []}
    while data_idx < len(lines) and not lines[data_idx].strip():
        data_idx += 1
    if data_idx < len(lines) and re.search(r"PRES", lines[data_idx], re.I):
        columns = _split_woce_header(lines[data_idx])
        data_idx += 1
    if not columns:
        return {"ok": False, "error": "woce_ctd_columns_missing", "rows": []}
    rename = {
        "PRES*": "CTDPRS",
        "PRES": "CTDPRS",
        "TEMP*": "CTDTMP",
        "TEMP": "CTDTMP",
        "SALT*": "CTDSAL",
        "SALT": "CTDSAL",
        "OXGY*": "CTDOXY",
        "OXGY": "CTDOXY",
        "OXYG*": "CTDOXY",
        "OXYG": "CTDOXY",
        "OXYGEN": "CTDOXY",
    }
    parsed = []
    for line in lines[data_idx:]:
        if not line.strip() or set(line.strip()) <= {"-"}:
            continue
        parts = [p.strip() for p in line.split(",")] if "," in line else line.split()
        if len(parts) < 2:
            continue
        values = {
            "EXPOCODE": expocode,
            "STNNBR": headers.get("STNNBR"),
            "DATE": headers.get("DATE"),
            "LATITUDE": headers.get("LATITUDE"),
            "LONGITUDE": headers.get("LONGITUDE"),
        }
        for i, name in enumerate(columns):
            key = rename.get(name.upper(), name.replace("*", ""))
            values[key] = parts[i] if i < len(parts) else None
        parsed.append(
            {
                "expocode": expocode,
                "data_type": "ctd",
                "source_format": "woce",
                "values": values,
                "flags": {},
                "units": {},
            }
        )
    return {"ok": True, "rows": parsed, "headers": headers}


def parse_woce_ctd_zip(path: Path, expocode: str) -> dict:
    rows = []
    errors = []
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        for name in names:
            if name.endswith("/"):
                continue
            text = archive.read(name).decode("latin-1", "replace")
            parsed = parse_woce_ctd_prs(text, expocode)
            if not parsed.get("ok"):
                errors.append({"file": name, "error": parsed.get("error")})
                continue
            rows.extend(parsed["rows"])
    if not rows and errors and all(item.get("error") == "raw_seabird_file" for item in errors):
        return {"ok": False, "error": "raw_seabird_only", "rows": [], "errors": errors}
    return {"ok": bool(rows), "rows": rows, "errors": errors}


def parse_whp_netcdf_zip(path: Path, expocode: str, data_type: str) -> dict:
    try:
        import netCDF4
    except ImportError:
        return {"ok": False, "error": "netCDF4_missing", "rows": []}
    rows = []
    with zipfile.ZipFile(path) as archive:
        nc_names = [name for name in archive.namelist() if name.lower().endswith(".nc")]
        if not nc_names:
            return {"ok": False, "error": "netcdf_zip_empty", "rows": []}
        for name in nc_names:
            payload = archive.read(name)
            tmp = path.parent / ("." + Path(name).name)
            tmp.write_bytes(payload)
            try:
                rows.extend(_rows_from_netcdf(tmp, expocode, data_type))
            finally:
                if tmp.exists():
                    tmp.unlink()
    return {"ok": bool(rows), "rows": rows}


def parse_cf_netcdf(path: Path, expocode: str, data_type: str) -> dict:
    try:
        rows = _rows_from_netcdf(path, expocode, data_type)
    except Exception as err:
        return {"ok": False, "error": str(err), "rows": []}
    return {"ok": bool(rows), "rows": rows}


def _rows_from_netcdf(path: Path, expocode: str, data_type: str) -> list[dict]:
    import netCDF4
    import numpy as np

    dataset = netCDF4.Dataset(path)
    try:
        variables = {name: dataset.variables[name] for name in dataset.variables}
        # WHP netCDF is profile x level. Flatten to rows.
        profile_dim = None
        level_dim = None
        for dim_name, dim in dataset.dimensions.items():
            lower = dim_name.lower()
            if lower in {"station", "profile", "n_prof", "cast"}:
                profile_dim = dim_name
            if lower in {"pressure", "level", "n_levels", "z"}:
                level_dim = dim_name
        rows = []
        if level_dim and not profile_dim:
            n_levels = dataset.dimensions[level_dim].size
            station = None
            cast = None
            latitude = None
            longitude = None
            date = None
            if "station" in variables:
                raw = variables["station"][:]
                station = "".join(
                    (c.decode("utf-8", "replace") if isinstance(c, bytes) else str(c))
                    for c in (raw.tolist() if hasattr(raw, "tolist") else raw)
                ).strip()
            if "cast" in variables:
                raw = variables["cast"][:]
                cast = "".join(
                    (c.decode("utf-8", "replace") if isinstance(c, bytes) else str(c))
                    for c in (raw.tolist() if hasattr(raw, "tolist") else raw)
                ).strip()
            if "latitude" in variables:
                latitude = float(variables["latitude"][:].reshape(-1)[0])
            if "longitude" in variables:
                longitude = float(variables["longitude"][:].reshape(-1)[0])
            if "woce_date" in variables:
                date = str(int(variables["woce_date"][:].reshape(-1)[0]))
            rename = {
                "PRESSURE": "CTDPRS",
                "TEMPERATURE": "CTDTMP",
                "SALINITY": "CTDSAL",
                "OXYGEN": "CTDOXY",
            }
            for z in range(n_levels):
                values = {
                    "EXPOCODE": expocode,
                    "STNNBR": station,
                    "CASTNO": cast,
                    "LATITUDE": latitude,
                    "LONGITUDE": longitude,
                    "DATE": date,
                }
                flags = {}
                for name, var in variables.items():
                    if var.ndim != 1 or var.dimensions[0] != level_dim:
                        continue
                    cell = var[z]
                    if np.ma.is_masked(cell):
                        cell = None
                    elif hasattr(cell, "item"):
                        cell = cell.item()
                    upper = name.upper()
                    if upper.endswith("_QC"):
                        flags[rename.get(upper[:-3], upper[:-3])] = None if cell is None else str(int(cell))
                    else:
                        values[rename.get(upper, upper)] = cell
                rows.append(
                    {
                        "expocode": expocode,
                        "data_type": data_type,
                        "source_format": "netcdf",
                        "values": values,
                        "flags": flags,
                        "units": {},
                    }
                )
            return rows
        if profile_dim and level_dim:
            n_prof = dataset.dimensions[profile_dim].size
            n_levels = dataset.dimensions[level_dim].size
            for p in range(n_prof):
                for z in range(n_levels):
                    values = {"EXPOCODE": expocode}
                    flags = {}
                    skip = False
                    for name, var in variables.items():
                        data = var[:]
                        if data.ndim == 2:
                            cell = data[p, z]
                        elif data.ndim == 1 and var.dimensions[0] == profile_dim:
                            cell = data[p]
                        elif data.ndim == 0:
                            cell = data
                        else:
                            continue
                        if np.ma.is_masked(cell):
                            cell = None
                        elif isinstance(cell, bytes):
                            cell = cell.decode("utf-8", "replace").strip()
                        else:
                            cell = cell.item() if hasattr(cell, "item") else cell
                        upper = name.upper()
                        if upper.endswith("_FLAG_W") or upper.endswith("_QC"):
                            flags[upper.replace("_FLAG_W", "").replace("_QC", "")] = None if cell is None else str(int(cell)) if isinstance(cell, (int, float)) else str(cell)
                        else:
                            values[upper] = cell
                    pressure = values.get("CTDPRS") or values.get("PRESSURE")
                    if pressure is None or _is_missing_number(pressure):
                        skip = True
                    if skip and data_type == "ctd":
                        continue
                    rows.append(
                        {
                            "expocode": expocode,
                            "data_type": data_type,
                            "source_format": "netcdf",
                            "values": values,
                            "flags": flags,
                            "units": {},
                        }
                    )
        return rows
    finally:
        dataset.close()


def parse_original(path: Path, expocode: str, data_type: str, data_format: str) -> dict:
    suffix = path.suffix.lower()
    if data_format == "exchange" and data_type == "bottle":
        return parse_exchange_bottle(path.read_text(encoding="utf-8", errors="replace"), expocode)
    if data_format == "exchange" and data_type == "ctd":
        if suffix == ".zip":
            return parse_exchange_ctd_zip(path, expocode)
        return parse_exchange_ctd_text(path.read_text(encoding="utf-8", errors="replace"), expocode)
    if data_format == "woce" and data_type == "bottle":
        return parse_woce_bottle(path.read_text(encoding="latin-1", errors="replace"), expocode)
    if data_format == "woce" and data_type == "ctd":
        if suffix == ".zip":
            return parse_woce_ctd_zip(path, expocode)
        return parse_woce_ctd_prs(path.read_text(encoding="latin-1", errors="replace"), expocode)
    if data_format in {"whp_netcdf", "cf_netcdf", "netcdf"}:
        if suffix == ".zip":
            return parse_whp_netcdf_zip(path, expocode, data_type)
        return parse_cf_netcdf(path, expocode, data_type)
    return {"ok": False, "error": f"unsupported_format:{data_format}", "rows": []}
