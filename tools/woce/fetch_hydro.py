#!/usr/bin/env python3
"""Fetch CCHDO bottle and CTD files for the 1,320 cruise index.

robots.txt is read first. Requests go one at a time, no faster than one per
second, with a clear user agent. Cached files are reused. HTTP 429 or repeated
errors stop the run. Original files stay in a local cache and are not stored
in git.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from hydro_common import (
    CACHE,
    CCHDO_FILE_ALL_URL,
    CCHDO_FILE_URL,
    CCHDO_ROBOTS_URL,
    CRUISES_JSON,
    CRUISES_JSON_URL,
    MAX_CONSECUTIVE_ERRORS,
    ORIGINALS,
    USER_AGENT,
    FetchError,
    dump_json,
    http_get,
    load_json,
    original_dir,
    public_file_record,
    robots_allows_url,
    sha256_bytes,
    sha256_file,
    utc_now,
    write_text_lf,
)

PREFERRED_FORMATS = ("exchange", "woce", "cf_netcdf", "whp_netcdf", "netcdf")
PREFERRED_ROLES = ("dataset", "merged")


def role_rank(item: dict) -> int:
    return 0 if item.get("role") == "dataset" else 1


def choose_file(files: list[dict], data_type: str) -> dict | None:
    candidates = [
        item
        for item in files
        if item.get("data_type") == data_type and item.get("role") in PREFERRED_ROLES
    ]
    dataset = [item for item in candidates if item.get("role") == "dataset"]
    pool = dataset or candidates
    for fmt in PREFERRED_FORMATS:
        matched = [item for item in pool if item.get("data_format") == fmt]
        if matched:
            matched.sort(key=lambda item: (role_rank(item), item.get("id") or 0))
            return matched[0]
    return None


def fetch_robots(manifest: dict) -> str:
    path = CACHE / "cchdo_robots.txt"
    retrieved = utc_now()
    status, data, final_url, content_type = http_get(CCHDO_ROBOTS_URL)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    text = data.decode("utf-8", "replace")
    allowed = robots_allows_url(text, CCHDO_FILE_ALL_URL, USER_AGENT)
    manifest["robots"] = {
        "url": CCHDO_ROBOTS_URL,
        "final_url": final_url,
        "status": status,
        "retrieved_at": retrieved,
        "sha256": sha256_bytes(data),
        "content_type": content_type,
        "allowed": allowed,
        "text": text,
        "user_agent": USER_AGENT,
    }
    if not allowed:
        raise SystemExit("CCHDO robots.txt disallows the file list; stopping.")
    return text


def fetch_cruise_list(manifest: dict, force: bool) -> list:
    path = CACHE / "cruises.json"
    if path.exists() and not force:
        data = path.read_bytes()
        manifest["cruises_json"] = {
            "url": CRUISES_JSON_URL,
            "cached": True,
            "sha256": sha256_bytes(data),
            "records": len(json.loads(data.decode("utf-8"))),
        }
        return json.loads(data.decode("utf-8"))
    retrieved = utc_now()
    status, data, final_url, content_type = http_get(CRUISES_JSON_URL, cchdo=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    rows = json.loads(data.decode("utf-8"))
    manifest["cruises_json"] = {
        "url": CRUISES_JSON_URL,
        "final_url": final_url,
        "status": status,
        "retrieved_at": retrieved,
        "sha256": sha256_bytes(data),
        "content_type": content_type,
        "records": len(rows),
        "cached": False,
        "matches_committed": sha256_file(CRUISES_JSON) == sha256_bytes(data) if CRUISES_JSON.exists() else None,
    }
    return rows


def fetch_file_all(manifest: dict, robots_text: str, force: bool) -> list:
    path = CACHE / "cchdo_file_all.json"
    if path.exists() and not force:
        data = path.read_bytes()
        rows = json.loads(data.decode("utf-8"))
        manifest["cchdo_file_all"] = {
            "url": CCHDO_FILE_ALL_URL,
            "cached": True,
            "sha256": sha256_bytes(data),
            "records": len(rows),
        }
        return rows
    if not robots_allows_url(robots_text, CCHDO_FILE_ALL_URL, USER_AGENT):
        raise SystemExit("robots.txt disallows " + CCHDO_FILE_ALL_URL)
    retrieved = utc_now()
    status, data, final_url, content_type = http_get(CCHDO_FILE_ALL_URL)
    path.write_bytes(data)
    rows = json.loads(data.decode("utf-8"))
    manifest["cchdo_file_all"] = {
        "url": CCHDO_FILE_ALL_URL,
        "final_url": final_url,
        "status": status,
        "retrieved_at": retrieved,
        "sha256": sha256_bytes(data),
        "content_type": content_type,
        "records": len(rows),
        "cached": False,
        "note": "Local cache keeps the live file list. Public outputs drop submission contacts and emails.",
    }
    return rows


def download_one(url: str, dest: Path, expected_hash: str | None, robots_text: str) -> dict:
    if not robots_allows_url(robots_text, url, USER_AGENT):
        raise SystemExit("robots.txt disallows " + url)
    retrieved = utc_now()
    status, data, final_url, content_type = http_get(url)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    digest = sha256_bytes(data)
    record = {
        "url": url,
        "final_url": final_url,
        "status": status,
        "retrieved_at": retrieved,
        "bytes": len(data),
        "sha256": digest,
        "content_type": content_type,
        "path": str(dest.relative_to(ORIGINALS.parent)),
        "cached": False,
    }
    if expected_hash and digest != expected_hash:
        record["hash_mismatch"] = True
        record["expected_sha256"] = expected_hash
    return record


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--limit", type=int, default=0, help="Download files for the first N cruises only")
    args = parser.parse_args(argv)

    CACHE.mkdir(parents=True, exist_ok=True)
    ORIGINALS.mkdir(parents=True, exist_ok=True)
    manifest = {
        "started_at": utc_now(),
        "user_agent": USER_AGENT,
        "interval_seconds": 1.0,
        "failures": [],
        "downloads": [],
    }

    robots_text = fetch_robots(manifest)
    write_text_lf(CACHE / "fetch_manifest.json", dump_json(manifest, indent=2))
    cruises = fetch_cruise_list(manifest, args.force)
    if len(cruises) != 1320:
        raise SystemExit(f"Expected 1320 cruises, found {len(cruises)}")
    files = fetch_file_all(manifest, robots_text, args.force)
    write_text_lf(CACHE / "fetch_manifest.json", dump_json(manifest, indent=2))

    by_cruise: dict[int, list] = {}
    for item in files:
        public = public_file_record(item)
        for cruise_id in item.get("cruises") or []:
            by_cruise.setdefault(cruise_id, []).append(public)

    selected = cruises[: args.limit] if args.limit else cruises
    consecutive_errors = 0
    fetched = 0
    cached = 0
    skipped = 0
    for cruise in selected:
        expocode = cruise["expocode"]
        cruise_files = by_cruise.get(cruise["id"]) or []
        wanted = []
        for data_type in ("bottle", "ctd"):
            chosen = choose_file(cruise_files, data_type)
            if chosen:
                wanted.append(chosen)
        if not wanted:
            skipped += 1
            continue
        for item in wanted:
            dest = original_dir(expocode) / item["file_name"]
            url = item["url"]
            if dest.exists() and not args.force:
                digest = sha256_file(dest)
                record = {
                    "expocode": expocode,
                    "data_type": item["data_type"],
                    "data_format": item["data_format"],
                    "file_id": item["id"],
                    "url": url,
                    "cached": True,
                    "sha256": digest,
                    "bytes": dest.stat().st_size,
                    "path": str(dest.relative_to(ORIGINALS.parent)),
                }
                if item.get("file_hash") and digest != item["file_hash"]:
                    record["hash_mismatch"] = True
                    record["expected_sha256"] = item["file_hash"]
                manifest["downloads"].append(record)
                cached += 1
                continue
            try:
                record = download_one(url, dest, item.get("file_hash"), robots_text)
            except FetchError as err:
                consecutive_errors += 1
                failure = {
                    "expocode": expocode,
                    "url": url,
                    "status": err.status,
                    "error": err.message,
                    "retrieved_at": utc_now(),
                }
                manifest["failures"].append(failure)
                write_text_lf(CACHE / "fetch_manifest.json", dump_json(manifest, indent=2))
                if err.status == 429:
                    raise SystemExit("CCHDO returned HTTP 429; stopping.")
                if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                    raise SystemExit("CCHDO repeated errors; stopping.")
                continue
            consecutive_errors = 0
            fetched += 1
            record.update(
                {
                    "expocode": expocode,
                    "data_type": item["data_type"],
                    "data_format": item["data_format"],
                    "file_id": item["id"],
                }
            )
            manifest["downloads"].append(record)
            if fetched % 25 == 0:
                write_text_lf(CACHE / "fetch_manifest.json", dump_json(manifest, indent=2))
                print(f"fetched {fetched} files, cached {cached}, last {expocode} {item['file_name']}", flush=True)

    # Public file index without contacts.
    index = {}
    for cruise in cruises:
        index[cruise["expocode"]] = by_cruise.get(cruise["id"]) or []
    write_text_lf(CACHE / "cruise_files.json", dump_json(index))

    manifest["finished_at"] = utc_now()
    manifest["counts"] = {
        "cruises": len(selected),
        "fetched": fetched,
        "cached": cached,
        "skipped_no_bottle_or_ctd_file": skipped,
        "failures": len(manifest["failures"]),
        "downloads": len(manifest["downloads"]),
    }
    write_text_lf(CACHE / "fetch_manifest.json", dump_json(manifest, indent=2))
    print(json.dumps(manifest["counts"], indent=2))
    return 0 if not manifest["failures"] else 1


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
