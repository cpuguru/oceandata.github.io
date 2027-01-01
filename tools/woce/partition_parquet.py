#!/usr/bin/env python3
"""Split monolithic bottle and CTD Parquet files into line and year partitions.

The layout matches the Zarr stores: parquet/line={line}/year={year}/{kind}.parquet.
Cruises with no WOCE line use the unassigned partition.
"""
from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from hydro_common import PARQUET


def row_group_key(table: pa.Table) -> tuple[str, str]:
    lines = set(table.column("woce_line").to_pylist())
    years = set(table.column("year").to_pylist())
    if len(lines) != 1 or len(years) != 1:
        raise SystemExit("A Parquet row group mixed more than one line or year")
    line = next(iter(lines)) or "unassigned"
    year = next(iter(years)) or "unknown"
    return str(line), str(year)


def align_table(table: pa.Table, schema: pa.Schema) -> pa.Table:
    cols = {}
    for field in schema:
        if field.name in table.column_names:
            cols[field.name] = table[field.name].cast(field.type, safe=False)
        else:
            cols[field.name] = pa.nulls(table.num_rows, type=field.type)
    return pa.table(cols, schema=schema)


def partition_file(kind: str) -> dict:
    source = PARQUET / f"{kind}.parquet"
    if not source.exists():
        raise SystemExit(f"Missing {source}")
    reader = pq.ParquetFile(source)
    schemas: dict[tuple[str, str], pa.Schema] = {}
    for index in range(reader.num_row_groups):
        table = reader.read_row_group(index)
        if table.num_rows == 0:
            continue
        key = row_group_key(table)
        schemas[key] = table.schema if key not in schemas else pa.unify_schemas([schemas[key], table.schema])
    writers: dict[tuple[str, str], pq.ParquetWriter] = {}
    rows = defaultdict(int)
    try:
        for index in range(reader.num_row_groups):
            table = reader.read_row_group(index)
            if table.num_rows == 0:
                continue
            key = row_group_key(table)
            dest = PARQUET / f"line={key[0]}" / f"year={key[1]}" / f"{kind}.parquet"
            dest.parent.mkdir(parents=True, exist_ok=True)
            if key not in writers:
                writers[key] = pq.ParquetWriter(dest, schemas[key], compression="zstd")
            writers[key].write_table(align_table(table, schemas[key]))
            rows[key] += table.num_rows
    finally:
        for writer in writers.values():
            writer.close()
    files = []
    total_bytes = 0
    for (line, year), count in sorted(rows.items()):
        dest = PARQUET / f"line={line}" / f"year={year}" / f"{kind}.parquet"
        size = dest.stat().st_size
        total_bytes += size
        files.append(
            {
                "kind": kind,
                "line": line,
                "year": year,
                "path": str(dest.relative_to(PARQUET)),
                "rows": count,
                "bytes": size,
            }
        )
    source_rows = reader.metadata.num_rows
    written_rows = sum(rows.values())
    if written_rows != source_rows:
        raise SystemExit(f"{kind} partition rows {written_rows} != source rows {source_rows}")
    return {
        "kind": kind,
        "source_rows": source_rows,
        "partitions": len(files),
        "bytes": total_bytes,
        "files": files,
    }


def main() -> int:
    results = [partition_file(kind) for kind in ("bottle", "ctd")]
    for item in results:
        print(item["kind"], "partitions", item["partitions"], "rows", item["source_rows"], "bytes", item["bytes"])
    for kind in ("bottle", "ctd"):
        source = PARQUET / f"{kind}.parquet"
        if source.exists():
            source.unlink()
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
