#!/usr/bin/env python3
"""Rewrite STAC derived links from the public base URL config and write an upload manifest.

This script does not upload, publish, or invent a public base URL.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from hydro_common import (
    CACHE,
    HYDRO_ROOT,
    PARQUET,
    REPORTS,
    STAC,
    ZARR,
    derived_href,
    dump_json,
    line_partition,
    load_json,
    public_base_url,
    sha256_file,
    utc_now,
    write_text_lf,
    year_partition,
)
from build_hydro import stac_item, downloads_by_cruise


def rewrite_stac() -> int:
    cruises = load_json(CACHE / "cruises.json")
    files_index = load_json(CACHE / "cruise_files.json")
    manifest = load_json(CACHE / "fetch_manifest.json")
    downloads = downloads_by_cruise(manifest)
    count = 0
    for cruise in cruises:
        previous_path = STAC / "items" / f"{cruise['expocode']}.json"
        notes = []
        if previous_path.exists():
            notes = (load_json(previous_path).get("properties") or {}).get("notes") or []
        item = stac_item(
            cruise,
            files_index.get(cruise["expocode"]) or [],
            downloads.get(cruise["expocode"]) or [],
            notes,
        )
        assets = item.get("assets") or {}
        for key in list(assets):
            if not key.startswith("derived_"):
                continue
            href = assets[key].get("href") or ""
            rel = href.split(".r2.dev/", 1)[-1] if ".r2.dev/" in href else href
            path = HYDRO_ROOT / rel
            if path.suffix == ".parquet" and path.exists():
                import pyarrow.parquet as pq
                table = pq.read_table(path, columns=["expocode"])
                if cruise["expocode"] not in set(table.column("expocode").to_pylist()):
                    assets.pop(key, None)
            elif path.suffix == ".zarr" or str(path).endswith(".zarr"):
                # Keep the Zarr link only when the matching Parquet partition holds the cruise.
                sibling = Path(str(path).replace("/zarr/", "/parquet/").replace(".zarr", ".parquet"))
                if sibling.exists():
                    import pyarrow.parquet as pq
                    table = pq.read_table(sibling, columns=["expocode"])
                    if cruise["expocode"] not in set(table.column("expocode").to_pylist()):
                        assets.pop(key, None)
                else:
                    assets.pop(key, None)
        item["assets"] = assets
        write_text_lf(STAC / "items" / f"{cruise['expocode']}.json", dump_json(item, indent=2))
        count += 1
    collection = load_json(STAC / "collection.json")
    collection["links"] = [
        {
            "rel": "self",
            "href": derived_href("stac/collection.json") if public_base_url() else "./collection.json",
            "type": "application/json",
        },
        *[
            {
                "rel": "item",
                "href": derived_href(f"stac/items/{cruise['expocode']}.json")
                if public_base_url()
                else f"./items/{cruise['expocode']}.json",
                "type": "application/geo+json",
            }
            for cruise in cruises
        ],
    ]
    collection["woce:public_base_url"] = public_base_url()
    write_text_lf(STAC / "collection.json", dump_json(collection, indent=2))
    return count


def upload_objects() -> list[dict]:
    objects = []
    for folder, prefix in ((PARQUET, "parquet"), (ZARR, "zarr"), (STAC, "stac")):
        for path in sorted(p for p in folder.rglob("*") if p.is_file()):
            rel = f"{prefix}/{path.relative_to(folder).as_posix()}"
            objects.append(
                {
                    "key": rel,
                    "bytes": path.stat().st_size,
                    "sha256": sha256_file(path),
                    "href": derived_href(rel),
                }
            )
    return objects


def dir_stats(path: Path) -> dict:
    files = [p for p in path.rglob("*") if p.is_file()]
    return {"bytes": sum(p.stat().st_size for p in files), "files": len(files)}


def main() -> int:
    rewritten = rewrite_stac()
    objects = upload_objects()
    sizes = {
        "parquet": dir_stats(PARQUET),
        "zarr": dir_stats(ZARR),
        "stac": dir_stats(STAC),
    }
    manifest = {
        "built_at": utc_now(),
        "bucket": "woce-hydro",
        "public_base_url": public_base_url(),
        "object_count": len(objects),
        "bytes": sum(item["bytes"] for item in objects),
        "sizes": sizes,
        "objects": objects,
        "note": "Derived Parquet, Zarr, and STAC only. Original CCHDO files are excluded.",
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    write_text_lf(REPORTS / "upload_manifest.json", dump_json(manifest))
    report_path = REPORTS / "size_report.json"
    report = load_json(report_path) if report_path.exists() else {}
    report["sizes"] = {
        **(report.get("sizes") or {}),
        "parquet": sizes["parquet"],
        "zarr": sizes["zarr"],
        "stac": sizes["stac"],
    }
    report["upload_candidate"] = {
        "parts": ["parquet", "zarr", "stac"],
        "bytes": manifest["bytes"],
        "files": manifest["object_count"],
        "public_base_url": public_base_url(),
        "note": "Original CCHDO files stay in the local cache and are linked at CCHDO. They are not part of the upload candidate.",
    }
    report["parquet_partitions"] = {
        "bottle": len(list(PARQUET.glob("line=*/year=*/bottle.parquet"))),
        "ctd": len(list(PARQUET.glob("line=*/year=*/ctd.parquet"))),
    }
    write_text_lf(report_path, dump_json(report, indent=2))
    print(
        json.dumps(
            {
                "stac_rewritten": rewritten,
                "object_count": manifest["object_count"],
                "bytes": manifest["bytes"],
                "public_base_url": public_base_url(),
                "sizes": sizes,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
