#!/usr/bin/env python3
"""Build derived bottle and CTD analysis copies, STAC records, and size reports."""
from __future__ import annotations

import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from hydro_common import (
    CACHE,
    CRUISES_JSON,
    HYDRO_ROOT,
    ORIGINALS,
    PARQUET,
    REPORTS,
    STAC,
    ZARR,
    derived_href,
    dump_json,
    line_partition,
    line_partitions,
    load_json,
    original_dir,
    public_base_url,
    sha256_file,
    utc_now,
    write_text_lf,
    year_partition,
)
from hydro_parse import (
    parse_original,
    standard_name,
    standardize_flag,
    _to_float,
)

CORE_FIELDS = [
    "expocode",
    "woce_line",
    "woce_lines",
    "year",
    "data_type",
    "source_format",
    "source_url",
    "source_file",
    "source_sha256",
    "station",
    "cast",
    "sample",
    "bottle",
    "date",
    "time",
    "latitude",
    "longitude",
]


def cruise_lookup(cruises):
    return {row["expocode"]: row for row in cruises}


def downloads_by_cruise(manifest: dict) -> dict:
    grouped = defaultdict(list)
    for item in manifest.get("downloads") or []:
        grouped[item["expocode"]].append(item)
    return grouped


def flatten_row(parsed: dict, cruise: dict, download: dict) -> dict:
    values = parsed.get("values") or {}
    flags = parsed.get("flags") or {}
    data_type = parsed.get("data_type")
    row = {
        "expocode": cruise["expocode"],
        "woce_line": line_partition(cruise),
        "woce_lines": ",".join(cruise.get("woce_lines") or []) or None,
        "year": year_partition(cruise),
        "data_type": data_type,
        "source_format": parsed.get("source_format"),
        "source_url": download.get("url"),
        "source_file": download.get("path"),
        "source_sha256": download.get("sha256"),
        "station": "".join(ch for ch in str(values.get("STNNBR") or values.get("STATION") or "") if ch.isprintable()) or None,
        "cast": values.get("CASTNO") or values.get("CAST"),
        "sample": values.get("SAMPNO"),
        "bottle": values.get("BTLNBR"),
        "date": values.get("DATE"),
        "time": values.get("TIME"),
        "latitude": _to_float(values.get("LATITUDE"), kind="position"),
        "longitude": _to_float(values.get("LONGITUDE"), kind="position"),
    }
    source_format = parsed.get("source_format") or "exchange"
    units = parsed.get("units") or {}
    for name, raw in values.items():
        key = str(name)
        row[f"orig_{key}"] = None if raw is None else str(raw)
        flag = flags.get(key)
        if flag is not None:
            row[f"orig_{key}_flag"] = str(flag)
        std, _unit = standard_name(key)
        source_unit = units.get(key) or units.get(key.upper())
        if key.upper() in {"LATITUDE", "LONGITUDE"}:
            row[key.lower()] = _to_float(raw, kind="position")
            if source_unit:
                row[f"{key.lower()}_unit"] = source_unit
            continue
        if std:
            number = _to_float(raw, source_format=source_format)
            row[std] = number
            if source_unit:
                row[f"{std}_unit"] = source_unit
                row[f"orig_{key}_unit"] = source_unit
            if flag is not None:
                row[f"{std}_flag"] = str(flag)
                row[f"{std}_flag_std"] = standardize_flag(flag, key, data_type)
        elif key.upper() not in {
            "EXPOCODE",
            "STNNBR",
            "CASTNO",
            "SAMPNO",
            "BTLNBR",
            "DATE",
            "TIME",
            "LATITUDE",
            LONGITUDE := "LONGITUDE",
            "SECT_ID",
        }:
            number = _to_float(raw, source_format=source_format)
            if number is not None:
                row[f"std_{key.lower()}"] = number
            if source_unit:
                row[f"std_{key.lower()}_unit"] = source_unit
            if flag is not None:
                row[f"std_{key.lower()}_flag"] = str(flag)
                row[f"std_{key.lower()}_flag_std"] = standardize_flag(flag, key, data_type)
    return row


NUMERIC_FIELDS = {
    "latitude",
    "longitude",
    "pressure_dbar",
    "rev_pressure_dbar",
    "temperature_degc",
    "rev_temperature_degc",
    "potential_temperature_degc",
    "ctd_salinity_pss78",
    "bottle_salinity_pss78",
    "ctd_oxygen",
    "oxygen",
    "silicate",
    "nitrate",
    "nitrite",
    "phosphate",
    "nitrite_nitrate",
    "dissolved_inorganic_carbon",
    "total_alkalinity",
    "ph_total",
    "ph",
    "cfc11",
    "cfc12",
    "cfc113",
    "sf6",
    "tritium",
    "helium",
    "delta_helium3",
    "delta_c13",
    "delta_c14",
    "ctd_pressure_raw_dbar",
    "bottom_depth_m",
}


def is_numeric_field(key: str) -> bool:
    if key in NUMERIC_FIELDS:
        return True
    if key.startswith("std_") and not key.endswith("_flag") and not key.endswith("_flag_std"):
        return True
    return False


def rows_to_table(rows: list[dict]) -> pa.Table:
    if not rows:
        return pa.table({name: pa.array([], type=pa.string()) for name in CORE_FIELDS})
    columns = []
    seen = set()
    for row in rows:
        for key in row:
            if key not in seen:
                seen.add(key)
                columns.append(key)
    arrays = {}
    for key in columns:
        values = [row.get(key) for row in rows]
        if is_numeric_field(key):
            converted = []
            for value in values:
                if value is None or value == "":
                    converted.append(None)
                else:
                    try:
                        converted.append(float(value))
                    except (TypeError, ValueError):
                        converted.append(None)
            arrays[key] = pa.array(converted, type=pa.float64())
        else:
            arrays[key] = pa.array([None if v is None else str(v) for v in values], type=pa.string())
    return pa.table(arrays)


def coerce_table(table: pa.Table) -> pa.Table:
    arrays = {}
    for name in table.column_names:
        column = table[name]
        if is_numeric_field(name):
            converted = []
            for value in column.to_pylist():
                if value is None or value == "":
                    converted.append(None)
                else:
                    try:
                        converted.append(float(value))
                    except (TypeError, ValueError):
                        converted.append(None)
            arrays[name] = pa.array(converted, type=pa.float64())
        else:
            arrays[name] = pa.array(
                [None if value is None else str(value) for value in column.to_pylist()],
                type=pa.string(),
            )
    return pa.table(arrays)


class ParquetSink:
    def __init__(self, path: Path):
        self.path = path
        self.writer = None
        self.rows = 0
        self.schema = None

    def write_rows(self, rows: list[dict]) -> None:
        if not rows:
            return
        table = rows_to_table(rows)
        if self.writer is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.schema = table.schema
            self.writer = pq.ParquetWriter(self.path, table.schema, compression="zstd")
            self.writer.write_table(table)
        else:
            table = table.cast(self.schema, safe=False) if table.schema != self.schema else table
            # Align missing columns.
            cols = {}
            for field in self.schema:
                if field.name in table.column_names:
                    cols[field.name] = table[field.name]
                else:
                    cols[field.name] = pa.nulls(table.num_rows, type=field.type)
            extra = [name for name in table.column_names if name not in self.schema.names]
            if extra:
                # Rewrite is too expensive; keep union by restarting is also expensive.
                # Promote schema by reading is not possible mid-write. Store extras as strings in a side map.
                for name in extra:
                    # Add extra columns by closing and rewriting would be huge.
                    # Instead, write extras only if they appeared; rebuild schema by concatenating later.
                    pass
            aligned = pa.table(cols)
            # If new columns appeared, fall back to collecting is not available.
            # Use a two-pass approach outside this class when needed.
            self.writer.write_table(aligned)
        self.rows += len(rows)

    def close(self) -> None:
        if self.writer is not None:
            self.writer.close()


def write_parquet_two_pass(kind: str, cruise_tables: list[Path], dest: Path) -> dict:
    files = [path for path in cruise_tables if path.exists()]
    if not files:
        dest.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.table({"expocode": pa.array([], type=pa.string())}), dest, compression="zstd")
        return {"path": str(dest), "rows": 0, "bytes": dest.stat().st_size, "files": 0}
    schema = None
    for path in files:
        table = coerce_table(pq.read_table(path))
        schema = table.schema if schema is None else pa.unify_schemas([schema, table.schema])
    dest.parent.mkdir(parents=True, exist_ok=True)
    writer = pq.ParquetWriter(dest, schema, compression="zstd")
    rows = 0
    for path in files:
        table = coerce_table(pq.read_table(path))
        cols = {}
        for field in schema:
            if field.name in table.column_names:
                cols[field.name] = table[field.name].cast(field.type, safe=False)
            else:
                cols[field.name] = pa.nulls(table.num_rows, type=field.type)
        writer.write_table(pa.table(cols, schema=schema))
        rows += table.num_rows
    writer.close()
    return {"path": str(dest.relative_to(HYDRO_ROOT)), "rows": rows, "bytes": dest.stat().st_size, "files": len(files)}


def write_zarr_partition(kind: str, line: str, year: str, tables: list[Path]) -> dict | None:
    import zarr

    frames = []
    for path in tables:
        frames.append(coerce_table(pq.read_table(path)))
    if not frames:
        return None
    table = pa.concat_tables(frames, promote_options="default")
    dest = ZARR / f"line={line}" / f"year={year}" / f"{kind}.zarr"
    dest.parent.mkdir(parents=True, exist_ok=True)
    root = zarr.open_group(dest, mode="w")
    numeric = [
        "latitude",
        "longitude",
        "pressure_dbar",
        "temperature_degc",
        "ctd_salinity_pss78",
        "bottle_salinity_pss78",
        "oxygen",
        "ctd_oxygen",
        "silicate",
        "nitrate",
        "phosphate",
    ]
    root.attrs.update(
        {
            "line": line,
            "year": year,
            "kind": kind,
            "rows": table.num_rows,
            "note": "Derived analysis copy. Original CCHDO values stay in the Parquet orig_ columns and in the cached source files.",
        }
    )
    for name in ["expocode", "station", "cast", "sample", "date"]:
        if name in table.column_names:
            values = ["" if v is None else str(v) for v in table[name].to_pylist()]
            width = max((len(v) for v in values), default=1)
            root.create_array(name, data=np.array(values, dtype=f"U{max(width, 1)}"), dimension_names=("row",), overwrite=True)
    for name in numeric:
        if name not in table.column_names:
            continue
        data = []
        for value in table[name].to_pylist():
            if value is None:
                data.append(np.nan)
            else:
                try:
                    data.append(float(value))
                except (TypeError, ValueError):
                    data.append(np.nan)
        root.create_array(name, data=np.asarray(data, dtype="float64"), dimension_names=("row",), overwrite=True)
        flag_name = f"{name}_flag"
        if flag_name in table.column_names:
            flags = ["" if v is None else str(v) for v in table[flag_name].to_pylist()]
            width = max((len(v) for v in flags), default=1)
            root.create_array(flag_name, data=np.array(flags, dtype=f"U{max(width, 1)}"), dimension_names=("row",), overwrite=True)
    size = sum(p.stat().st_size for p in dest.rglob("*") if p.is_file())
    files = sum(1 for p in dest.rglob("*") if p.is_file())
    return {"path": str(dest.relative_to(HYDRO_ROOT)), "rows": table.num_rows, "bytes": size, "files": files}


def stac_item(cruise: dict, files: list[dict], downloads: list[dict], notes: list[str]) -> dict:
    bbox = cruise.get("bbox") or {}
    west, south, east, north = bbox.get("west"), bbox.get("south"), bbox.get("east"), bbox.get("north")
    geometry = None
    box = None
    if None not in (west, south, east, north):
        box = [west, south, east, north]
        geometry = {
            "type": "Polygon",
            "coordinates": [[[west, south], [east, south], [east, north], [west, north], [west, south]]],
        }
    line = line_partition(cruise)
    year = year_partition(cruise)
    assets = {
        "cchdo_cruise": {
            "href": cruise.get("url"),
            "type": "text/html",
            "roles": ["metadata"],
            "title": "CCHDO cruise page",
        }
    }
    for kind, media in (
        ("bottle", "application/vnd.apache.parquet"),
        ("ctd", "application/vnd.apache.parquet"),
    ):
        parquet_path = PARQUET / f"line={line}" / f"year={year}" / f"{kind}.parquet"
        if parquet_path.exists():
            assets[f"derived_{kind}_parquet"] = {
                "href": derived_href(f"parquet/line={line}/year={year}/{kind}.parquet"),
                "type": media,
                "roles": ["data"],
                "title": f"Derived {kind} Parquet for line {line} year {year}",
            }
        zarr_path = ZARR / f"line={line}" / f"year={year}" / f"{kind}.zarr"
        if zarr_path.exists():
            assets[f"derived_{kind}_zarr"] = {
                "href": derived_href(f"zarr/line={line}/year={year}/{kind}.zarr"),
                "roles": ["data"],
                "title": f"Derived {kind} Zarr for line {line} year {year}",
            }
    for item in files:
        key = f"cchdo_{item.get('id')}"
        assets[key] = {
            "href": item.get("url"),
            "type": item.get("file_type") or "application/octet-stream",
            "roles": ["data"] if item.get("role") in {"dataset", "merged"} else ["metadata"],
            "title": item.get("file_name"),
            "file:size": item.get("file_size"),
            "file:checksum": item.get("file_hash"),
            "cchdo:role": item.get("role"),
            "cchdo:data_type": item.get("data_type"),
            "cchdo:data_format": item.get("data_format"),
        }
    for item in downloads:
        key = f"cchdo_downloaded_{item.get('data_type')}"
        assets[key] = {
            "href": item.get("url"),
            "roles": ["data"],
            "title": f"Downloaded {item.get('data_type')} source",
            "file:checksum": item.get("sha256"),
            "file:size": item.get("bytes"),
        }
    start = cruise.get("start")
    end = cruise.get("end") or start
    return {
        "type": "Feature",
        "stac_version": "1.0.0",
        "stac_extensions": ["https://stac-extensions.github.io/file/v2.1.0/schema.json"],
        "id": cruise["expocode"],
        "geometry": geometry,
        "bbox": box,
        "properties": {
            "datetime": None if start and end and start != end else (start + "T00:00:00Z" if start else None),
            "start_datetime": start + "T00:00:00Z" if start else None,
            "end_datetime": end + "T00:00:00Z" if end else None,
            "title": cruise["expocode"],
            "platform": cruise.get("display_ship_name") or cruise.get("ship"),
            "woce:lines": cruise.get("woce_lines"),
            "woce:programs": cruise.get("programs"),
            "woce:selection": cruise.get("selection"),
            "cchdo:id": cruise.get("id"),
            "notes": notes or None,
        },
        "links": [
            {
                "rel": "collection",
                "href": derived_href("stac/collection.json") if public_base_url() else "./collection.json",
                "type": "application/json",
            },
            {
                "rel": "self",
                "href": derived_href(f"stac/items/{cruise['expocode']}.json")
                if public_base_url()
                else f"./items/{cruise['expocode']}.json",
                "type": "application/geo+json",
            },
            {"rel": "via", "href": cruise.get("url"), "type": "text/html", "title": "CCHDO cruise page"},
        ],
        "assets": assets,
        "collection": "woce-hydrography-stage1",
    }


def dir_stats(path: Path) -> dict:
    if not path.exists():
        return {"bytes": 0, "files": 0}
    files = [p for p in path.rglob("*") if p.is_file()]
    return {"bytes": sum(p.stat().st_size for p in files), "files": len(files)}


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    reuse = "--reuse-parsed" in argv
    cruises = load_json(CACHE / "cruises.json" if (CACHE / "cruises.json").exists() else CRUISES_JSON)
    files_index = load_json(CACHE / "cruise_files.json")
    manifest = load_json(CACHE / "fetch_manifest.json")
    downloads = downloads_by_cruise(manifest)
    PARQUET.mkdir(parents=True, exist_ok=True)
    STAC.mkdir(parents=True, exist_ok=True)
    (STAC / "items").mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)
    tmp_bottle = PARQUET / "bottle_by_cruise"
    tmp_ctd = PARQUET / "ctd_by_cruise"
    tmp_bottle.mkdir(parents=True, exist_ok=True)
    tmp_ctd.mkdir(parents=True, exist_ok=True)

    missing = []
    odd = []
    parsed_counts = {"bottle_rows": 0, "ctd_rows": 0, "bottle_cruises": 0, "ctd_cruises": 0}
    partition_tables = defaultdict(lambda: {"bottle": [], "ctd": []})

    for cruise in cruises:
        expocode = cruise["expocode"]
        notes = []
        cruise_downloads = downloads.get(expocode) or []
        types = (cruise.get("cchdo_current") or {}).get("data_types") or []
        if not cruise_downloads:
            missing.append(
                {
                    "expocode": expocode,
                    "reason": "no_downloaded_bottle_or_ctd_file",
                    "listed_data_types": types or None,
                    "cchdo_files": len(files_index.get(expocode) or []),
                }
            )
        got_types = set()
        if reuse:
            for kind, folder in (("bottle", tmp_bottle), ("ctd", tmp_ctd)):
                dest = folder / f"{expocode}.parquet"
                if dest.exists():
                    partition_tables[(line_partition(cruise), year_partition(cruise))][kind].append(dest)
                    table = pq.read_table(dest)
                    parsed_counts[f"{kind}_rows"] += table.num_rows
                    parsed_counts[f"{kind}_cruises"] += 1
                    got_types.add(kind)
            if got_types or not cruise_downloads:
                for item in cruise_downloads:
                    if item["data_type"] not in got_types:
                        odd.append(
                            {
                                "expocode": expocode,
                                "reason": "parse_failed",
                                "data_type": item["data_type"],
                                "format": item["data_format"],
                            }
                        )
                    elif item["data_format"] != "exchange":
                        notes.append(f"{item['data_type']} used {item['data_format']} because exchange was not listed")
                        odd.append(
                            {
                                "expocode": expocode,
                                "reason": "non_exchange_source",
                                "data_type": item["data_type"],
                                "format": item["data_format"],
                            }
                        )
                for needed in types:
                    if needed not in got_types:
                        odd.append({"expocode": expocode, "reason": "listed_type_not_parsed", "data_type": needed})
                item = stac_item(cruise, files_index.get(expocode) or [], cruise_downloads, notes)
                write_text_lf(STAC / "items" / f"{expocode}.json", dump_json(item, indent=2))
                continue
        for item in cruise_downloads:
            path = HYDRO_ROOT / item["path"] if not Path(item["path"]).is_absolute() else Path(item["path"])
            if not path.exists():
                path = original_dir(expocode) / Path(item["path"]).name
            if not path.exists():
                odd.append({"expocode": expocode, "reason": "missing_cached_file", "path": item.get("path")})
                continue
            if item.get("hash_mismatch"):
                raise SystemExit(f"Hash mismatch for {expocode} {item.get('url')}; stopping.")
            parsed = parse_original(path, expocode, item["data_type"], item["data_format"])
            if not parsed.get("ok"):
                odd.append(
                    {
                        "expocode": expocode,
                        "reason": "parse_failed",
                        "data_type": item["data_type"],
                        "format": item["data_format"],
                        "error": parsed.get("error"),
                    }
                )
                continue
            rows = [flatten_row(row, cruise, item) for row in parsed.get("rows") or []]
            lines = cruise.get("woce_lines") or []
            atlantic = any(str(line).startswith("AR") for line in lines)
            if atlantic:
                for row in rows:
                    lon = row.get("longitude")
                    if isinstance(lon, (int, float)) and lon > 0 and row.get("source_format") == "woce":
                        row["longitude"] = -lon
            if not rows:
                odd.append({"expocode": expocode, "reason": "parsed_zero_rows", "data_type": item["data_type"]})
                continue
            if item["data_format"] != "exchange":
                notes.append(f"{item['data_type']} used {item['data_format']} because exchange was not listed")
                odd.append(
                    {
                        "expocode": expocode,
                        "reason": "non_exchange_source",
                        "data_type": item["data_type"],
                        "format": item["data_format"],
                    }
                )
            dest_dir = tmp_bottle if item["data_type"] == "bottle" else tmp_ctd
            dest = dest_dir / f"{expocode}.parquet"
            pq.write_table(rows_to_table(rows), dest, compression="zstd")
            for line in line_partitions(cruise):
                partition_tables[(line, year_partition(cruise))][item["data_type"]].append(dest)
            parsed_counts[f"{item['data_type']}_rows"] += len(rows)
            parsed_counts[f"{item['data_type']}_cruises"] += 1
            got_types.add(item["data_type"])
            if parsed.get("errors"):
                odd.append({"expocode": expocode, "reason": "partial_profile_errors", "errors": parsed.get("errors")[:8]})
        for needed in types:
            if needed not in got_types:
                odd.append({"expocode": expocode, "reason": "listed_type_not_parsed", "data_type": needed})
        item = stac_item(cruise, files_index.get(expocode) or [], cruise_downloads, notes)
        write_text_lf(STAC / "items" / f"{expocode}.json", dump_json(item, indent=2))

    bottle_info = write_parquet_two_pass("bottle", sorted(tmp_bottle.glob("*.parquet")), PARQUET / "bottle.parquet")
    ctd_info = write_parquet_two_pass("ctd", sorted(tmp_ctd.glob("*.parquet")), PARQUET / "ctd.parquet")
    # partition step follows
    from partition_parquet import partition_file

    bottle_parts = partition_file("bottle")
    ctd_parts = partition_file("ctd")
    for kind in ("bottle", "ctd"):
        monolithic = PARQUET / f"{kind}.parquet"
        if monolithic.exists():
            monolithic.unlink()
    bottle_info = {
        "path": "parquet/line=*/year=*/bottle.parquet",
        "rows": bottle_parts["source_rows"],
        "bytes": bottle_parts["bytes"],
        "files": bottle_parts["partitions"],
    }
    ctd_info = {
        "path": "parquet/line=*/year=*/ctd.parquet",
        "rows": ctd_parts["source_rows"],
        "bytes": ctd_parts["bytes"],
        "files": ctd_parts["partitions"],
    }

    zarr_parts = []
    for kind in ("bottle", "ctd"):
        for path in sorted(PARQUET.glob(f"line=*/year=*/{kind}.parquet")):
            line = path.parent.parent.name.split("=", 1)[1]
            year = path.parent.name.split("=", 1)[1]
            info = write_zarr_partition(kind, line, year, [path])
            if info:
                zarr_parts.append(info)
    for folder in (tmp_bottle, tmp_ctd):
        if folder.exists():
            for path in folder.glob("*.parquet"):
                path.unlink()
            folder.rmdir()

    collection = {
        "type": "Collection",
        "stac_version": "1.0.0",
        "id": "woce-hydrography-stage1",
        "description": "STAC records for 1,320 WOCE and successor hydrographic cruises. Each record links the original CCHDO files.",
        "license": "various",
        "extent": {
            "spatial": {"bbox": [[-180, -90, 180, 90]]},
            "temporal": {"interval": [["1990-01-01T00:00:00Z", "2026-12-31T00:00:00Z"]]},
        },
        "links": [
            {"rel": "self", "href": derived_href("stac/collection.json"), "type": "application/json"},
            *[
                {"rel": "item", "href": f"./items/{cruise['expocode']}.json", "type": "application/geo+json"}
                for cruise in cruises
            ],
        ],
    }
    write_text_lf(STAC / "collection.json", dump_json(collection, indent=2))

    sizes = {
        "originals": dir_stats(ORIGINALS),
        "parquet": dir_stats(PARQUET),
        "zarr": dir_stats(ZARR),
        "stac": dir_stats(STAC),
        "cache": dir_stats(CACHE),
        "reports": dir_stats(REPORTS),
    }
    total_bytes = sum(part["bytes"] for part in sizes.values())
    total_files = sum(part["files"] for part in sizes.values())
    report = {
        "built_at": utc_now(),
        "cruises": len(cruises),
        "parsed": parsed_counts,
        "parquet": {"bottle": bottle_info, "ctd": ctd_info},
        "zarr_partitions": len(zarr_parts),
        "stac_items": len(list((STAC / "items").glob("*.json"))),
        "missing_cruises": missing,
        "odd_cruises": odd,
        "sizes": sizes,
        "total_bytes": total_bytes,
        "total_files": total_files,
        "r2_free_tier_gb": 10,
        "r2_used_gb": 0.37,
        "r2_remaining_gb": 9.63,
        "upload_candidate": {
            "parts": ["parquet", "zarr", "stac"],
            "bytes": sizes["parquet"]["bytes"] + sizes["zarr"]["bytes"] + sizes["stac"]["bytes"],
            "files": sizes["parquet"]["files"] + sizes["zarr"]["files"] + sizes["stac"]["files"],
            "note": "Original CCHDO files stay in the local cache and are linked at CCHDO. They are not part of the upload candidate.",
        },
        "fits_r2_remaining": (sizes["parquet"]["bytes"] + sizes["zarr"]["bytes"] + sizes["stac"]["bytes"]) < 9.63 * (1024 ** 3),
    }
    write_text_lf(REPORTS / "size_report.json", dump_json(report, indent=2))
    print(json.dumps({k: report[k] for k in ("cruises", "parsed", "total_bytes", "total_files", "fits_r2_remaining", "zarr_partitions", "stac_items")}, indent=2))
    print("missing", len(missing), "odd", len(odd))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
