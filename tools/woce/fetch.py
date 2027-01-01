#!/usr/bin/env python3
"""Fetch WOCE index sources into tools/woce/snapshots.

CCHDO cruise pages are read one at a time, no faster than one per second,
after robots.txt is checked. Cached snapshots are reused. HTTP 429 or
repeated errors stop the run.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from woce_common import (
    CCHDO_CRUISE_URL,
    CCHDO_LIST_URL,
    CCHDO_ROBOTS_URL,
    NOAA_INVENTORY_URL,
    CRUISE_PAGE_FINGERPRINTS,
    SNAPSHOTS,
    USER_AGENT,
    dump_json,
    load_json_path,
    page_snapshot_name,
    redact_emails,
    redact_emails_in_obj,
    resolve_cruise_page_dir,
    select_cruises,
    sha256_bytes,
    sha256_file,
    write_gzip,
    write_text_lf,
    load_cruise_page_fingerprints,
    CRUISE_PAGE_FINGERPRINTS,
)
from urllib.parse import urlparse, quote
import tempfile
import shutil

MAX_CONSECUTIVE_ERRORS = 5
PAGE_INTERVAL_SEC = 1.0
REQUEST_TIMEOUT = 90


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def http_get(url: str) -> tuple[int, bytes, str, str]:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
    )
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as response:
            data = response.read()
            return response.status, data, response.geturl(), response.headers.get("Content-Type") or ""
    except urllib.error.HTTPError as err:
        body = err.read() if err.fp else b""
        raise FetchError(url, err.code, str(err), body) from err
    except Exception as err:
        raise FetchError(url, None, str(err), b"") from err


class FetchError(Exception):
    def __init__(self, url, status, message, body):
        super().__init__(message)
        self.url = url
        self.status = status
        self.message = message
        self.body = body


def robots_groups(robots_text: str) -> dict:
    groups = {}
    current = []
    for raw_line in robots_text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower()
        value = value.strip()
        if key == "user-agent":
            current = [value]
            groups.setdefault(value, {"allow": [], "disallow": []})
            continue
        if not current:
            continue
        for agent in current:
            if key == "disallow":
                groups[agent]["disallow"].append(value)
            elif key == "allow":
                groups[agent]["allow"].append(value)
    return groups


def robots_allows_url(robots_text: str, url: str, user_agent: str) -> bool:
    groups = robots_groups(robots_text)
    agent_token = user_agent.split("/", 1)[0]
    rules = groups.get(agent_token) or groups.get("*") or {"allow": [], "disallow": []}
    path = urlparse(url).path or "/"
    best = None
    decision = True
    for kind, prefixes in (("allow", rules["allow"]), ("disallow", rules["disallow"])):
        for prefix in prefixes:
            if prefix == "":
                continue
            if path.startswith(prefix) and (best is None or len(prefix) > best):
                best = len(prefix)
                decision = kind == "allow"
    return decision


def robots_allows_cruise_pages(robots_text: str, urls: list[str] | None = None) -> tuple[bool, str]:
    """Return whether the actual fetch URLs are allowed for this user agent."""
    check_urls = urls or [
        CCHDO_ROBOTS_URL,
        CCHDO_LIST_URL,
        "https://cchdo.ucsd.edu/cruise/3175MB93",
    ]
    blocked = [url for url in check_urls if not robots_allows_url(robots_text, url, USER_AGENT)]
    if blocked:
        return False, "Blocked URLs: " + ", ".join(blocked[:8])
    return True, "robots.txt allows the requested URLs for this user agent."


def record_source(manifest: dict, key: str, **fields) -> None:
    manifest.setdefault("sources", {})[key] = fields


def save_manifest(manifest: dict) -> None:
    SNAPSHOTS.mkdir(parents=True, exist_ok=True)
    write_text_lf(SNAPSHOTS / "manifest.json", dump_json(manifest, indent=2))


def fetch_robots(manifest: dict, failures: list) -> str:
    retrieved = utc_now()
    try:
        status, data, final_url, content_type = http_get(CCHDO_ROBOTS_URL)
    except FetchError as err:
        failures.append(
            {
                "source": "cchdo_robots",
                "url": CCHDO_ROBOTS_URL,
                "status": err.status,
                "error": err.message,
                "retrieved_at": retrieved,
            }
        )
        raise SystemExit("CCHDO robots.txt fetch failed; stopping.")
    path = SNAPSHOTS / "cchdo_robots.txt"
    path.write_bytes(data)
    text = data.decode("utf-8", "replace")
    allowed, note = robots_allows_cruise_pages(text, [CCHDO_LIST_URL, CCHDO_ROBOTS_URL])
    record_source(
        manifest,
        "cchdo_robots",
        url=CCHDO_ROBOTS_URL,
        final_url=final_url,
        status=status,
        retrieved_at=retrieved,
        bytes=len(data),
        sha256=sha256_bytes(data),
        content_type=content_type,
        allowed_cruise_pages=allowed,
        note=note,
        text=text,
    )
    if not allowed:
        raise SystemExit("CCHDO robots.txt disallows cruise pages; stopping.")
    return text


def redact_cchdo_list(raw: list) -> list:
    redacted = []
    for cruise in raw:
        item = json.loads(json.dumps(cruise))
        for person in item.get("participants") or []:
            if isinstance(person, dict) and "email" in person:
                person["email"] = None
        license_obj = item.get("license")
        if isinstance(license_obj, dict):
            license_value = license_obj.get("license")
            if isinstance(license_value, str) and "@" in license_value:
                license_value = None
            item["license"] = {
                "license": license_value,
                "institution": license_obj.get("institution") or None,
            }
        if item.get("notes"):
            item["notes"] = redact_emails_in_obj(item["notes"])
        redacted.append(item)
    return redacted


def fetch_cchdo_list(manifest: dict, failures: list, force: bool) -> list:
    gz_path = SNAPSHOTS / "cchdo_cruise_all.json.gz"
    raw_hash_path = SNAPSHOTS / "cchdo_cruise_all.original.sha256"
    if gz_path.exists() and not force:
        raw = load_json_path(gz_path)
        previous = dict((manifest.get("sources") or {}).get("cchdo_cruise_all") or {})
        previous.update(
            {
                "url": CCHDO_LIST_URL,
                "cached": True,
                "snapshot": "cchdo_cruise_all.json.gz",
                "snapshot_sha256": sha256_bytes(gz_path.read_bytes()),
                "records": len(raw),
                "sha256": previous.get("sha256")
                or previous.get("original_sha256")
                or (raw_hash_path.read_text().strip() if raw_hash_path.exists() else None),
            }
        )
        record_source(manifest, "cchdo_cruise_all", **previous)
        return raw
    retrieved = utc_now()
    try:
        status, data, final_url, content_type = http_get(CCHDO_LIST_URL)
    except FetchError as err:
        failures.append(
            {
                "source": "cchdo_cruise_all",
                "url": CCHDO_LIST_URL,
                "status": err.status,
                "error": err.message,
                "retrieved_at": retrieved,
            }
        )
        raise SystemExit("CCHDO cruise list fetch failed; stopping.")
    original_sha = sha256_bytes(data)
    raw = json.loads(data.decode("utf-8"))
    redacted = redact_cchdo_list(raw)
    payload = (json.dumps(redacted, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    write_gzip(gz_path, payload)
    raw_hash_path.write_text(original_sha + "\n", encoding="utf-8")
    record_source(
        manifest,
        "cchdo_cruise_all",
        url=CCHDO_LIST_URL,
        final_url=final_url,
        status=status,
        retrieved_at=retrieved,
        bytes=len(data),
        sha256=original_sha,
        content_type=content_type,
        records=len(raw),
        snapshot="cchdo_cruise_all.json.gz",
        snapshot_sha256=sha256_bytes(gz_path.read_bytes()),
        snapshot_note=(
            "Saved snapshot redacts participant emails, license contact names, "
            "and license emails. The original SHA-256 is the live response."
        ),
        cached=False,
    )
    return redacted


def fetch_inventory(manifest: dict, failures: list, force: bool) -> None:
    gz_path = SNAPSHOTS / "whp_inventory.txt.gz"
    if gz_path.exists() and not force:
        data = gz_path.read_bytes()
        previous = dict((manifest.get("sources") or {}).get("noaa_whp_inventory") or {})
        previous.update(
            {
                "url": NOAA_INVENTORY_URL,
                "cached": True,
                "snapshot": "whp_inventory.txt.gz",
                "snapshot_sha256": sha256_bytes(data),
                "sha256": previous.get("sha256") or previous.get("original_sha256"),
            }
        )
        record_source(manifest, "noaa_whp_inventory", **previous)
        return
    last_error = None
    for attempt in range(4):
        retrieved = utc_now()
        try:
            status, data, final_url, content_type = http_get(NOAA_INVENTORY_URL)
            write_gzip(gz_path, data)
            record_source(
                manifest,
                "noaa_whp_inventory",
                url=NOAA_INVENTORY_URL,
                final_url=final_url,
                status=status,
                retrieved_at=retrieved,
                bytes=len(data),
                sha256=sha256_bytes(data),
                content_type=content_type,
                snapshot="whp_inventory.txt.gz",
                snapshot_sha256=sha256_bytes(gz_path.read_bytes()),
                cached=False,
            )
            return
        except FetchError as err:
            last_error = err
            failures.append(
                {
                    "source": "noaa_whp_inventory",
                    "url": NOAA_INVENTORY_URL,
                    "status": err.status,
                    "error": err.message,
                    "retrieved_at": retrieved,
                    "attempt": attempt + 1,
                }
            )
            if err.status == 429:
                raise SystemExit("NOAA inventory returned HTTP 429; stopping.")
            time.sleep(4 * (2 ** attempt))
    raise SystemExit(f"NOAA inventory fetch failed after retries: {last_error}")


def write_cruise_page_fingerprints(page_records: list[dict], pages_dir: Path) -> None:
    pages = {}
    for record in page_records:
        expocode = record.get("expocode")
        if not expocode or record.get("error"):
            continue
        name = page_snapshot_name(expocode)
        path = pages_dir / name
        if not path.exists():
            continue
        pages[expocode] = {
            "file": name,
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
            "url": record.get("url"),
            "fetched_at": record.get("retrieved_at"),
        }
    payload = {
        "note": (
            "Fingerprint list for the private CCHDO cruise page copies. "
            "The page files themselves are not stored in this repository."
        ),
        "pages": pages,
    }
    write_text_lf(CRUISE_PAGE_FINGERPRINTS, dump_json(payload, indent=2))


def fetch_cruise_pages(
    manifest: dict,
    failures: list,
    expocodes: list[str],
    force: bool,
    snapshot_dir: Path | None = None,
) -> None:
    pages_dir = resolve_cruise_page_dir(snapshot_dir)
    pages_dir.mkdir(parents=True, exist_ok=True)
    write_dir = pages_dir
    staging_dir = None
    if force:
        staging_dir = Path(tempfile.mkdtemp(prefix=".woce-fetch-", dir=pages_dir.parent))
        write_dir = staging_dir
    previous_pages = {
        item.get("expocode"): item
        for item in ((manifest.get("sources") or {}).get("cchdo_cruise_pages") or {}).get("pages") or []
        if item.get("expocode")
    }
    page_records = []
    consecutive_errors = 0
    fetched = 0
    cached = 0
    last_request = 0.0
    for expocode in expocodes:
        path = write_dir / page_snapshot_name(expocode)
        cached_path = pages_dir / page_snapshot_name(expocode)
        url = CCHDO_CRUISE_URL.format(expocode=expocode)
        if cached_path.exists() and not force:
            path = cached_path
            digest = sha256_bytes(path.read_bytes())
            expected = None
            if CRUISE_PAGE_FINGERPRINTS.exists():
                expected = (load_cruise_page_fingerprints().get("pages") or {}).get(expocode, {}).get("sha256")
            if expected and digest != expected:
                raise SystemExit(f"Cached cruise page {expocode} does not match the committed fingerprint")
            cached += 1
            previous = dict(previous_pages.get(expocode) or {})
            previous.update(
                {
                    "expocode": expocode,
                    "url": url,
                    "cached": True,
                    "snapshot": f"cruise_pages/{path.name}",
                    "snapshot_sha256": digest,
                    "status": previous.get("status") or 200,
                }
            )
            page_records.append(previous)
            continue
        if not robots_allows_url((SNAPSHOTS / "cchdo_robots.txt").read_text(encoding="utf-8"), url, USER_AGENT):
            raise SystemExit("robots.txt disallows " + url)
        wait = PAGE_INTERVAL_SEC - (time.monotonic() - last_request)
        if last_request and wait > 0:
            time.sleep(wait)
        retrieved = utc_now()
        last_request = time.monotonic()
        try:
            status, data, final_url, content_type = http_get(url)
        except FetchError as err:
            consecutive_errors += 1
            failures.append(
                {
                    "source": "cchdo_cruise_page",
                    "expocode": expocode,
                    "url": url,
                    "status": err.status,
                    "error": err.message,
                    "retrieved_at": retrieved,
                }
            )
            page_records.append(
                {
                    "expocode": expocode,
                    "url": url,
                    "cached": False,
                    "status": err.status,
                    "error": err.message,
                    "retrieved_at": retrieved,
                }
            )
            if err.status == 429:
                record_source(
                    manifest,
                    "cchdo_cruise_pages",
                    url_template=CCHDO_CRUISE_URL,
                    stopped="HTTP 429",
                    fetched=fetched,
                    cached=cached,
                    failed=len([p for p in page_records if p.get("error")]),
                    pages=page_records,
                )
                save_manifest(manifest)
                raise SystemExit("CCHDO cruise page returned HTTP 429; stopping.")
            if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                record_source(
                    manifest,
                    "cchdo_cruise_pages",
                    url_template=CCHDO_CRUISE_URL,
                    stopped="repeated errors",
                    fetched=fetched,
                    cached=cached,
                    failed=len([p for p in page_records if p.get("error")]),
                    pages=page_records,
                )
                save_manifest(manifest)
                raise SystemExit("CCHDO cruise page repeated errors; stopping.")
            continue
        consecutive_errors = 0
        fetched += 1
        redacted = redact_emails(data.decode("utf-8", "replace")).encode("utf-8")
        write_gzip(path, redacted)
        page_records.append(
            {
                "expocode": expocode,
                "url": url,
                "final_url": final_url,
                "cached": False,
                "status": status,
                "retrieved_at": retrieved,
                "bytes": len(data),
                "sha256": sha256_bytes(data),
                "content_type": content_type,
                "snapshot": f"cruise_pages/{path.name}",
                "snapshot_sha256": sha256_bytes(path.read_bytes()),
            }
        )
        if fetched % 25 == 0:
            record_source(
                manifest,
                "cchdo_cruise_pages",
                url_template=CCHDO_CRUISE_URL,
                fetched=fetched,
                cached=cached,
                failed=len([p for p in page_records if p.get("error")]),
                in_progress=True,
                pages=page_records,
            )
            save_manifest(manifest)
            print(f"fetched {fetched} cruise pages, cached {cached}, last {expocode}", flush=True)
    record_source(
        manifest,
        "cchdo_cruise_pages",
        url_template=CCHDO_CRUISE_URL,
        fetched=fetched,
        cached=cached,
        failed=len([p for p in page_records if p.get("error")]),
        pages=page_records,
        user_agent=USER_AGENT,
        interval_seconds=PAGE_INTERVAL_SEC,
    )
    failed = [p for p in page_records if p.get("error")]
    names = [page_snapshot_name(code) for code in expocodes]
    if len(names) != len(set(names)):
        raise SystemExit("Two expocodes normalize to the same cruise page file name")
    complete = (
        not failed
        and len(page_records) == len(expocodes)
        and all((write_dir / page_snapshot_name(code)).exists() for code in expocodes)
    )
    if complete and not manifest.get("partial_run"):
        if staging_dir is not None:
            for code in expocodes:
                shutil.move(str(write_dir / page_snapshot_name(code)), str(pages_dir / page_snapshot_name(code)))
        write_cruise_page_fingerprints(page_records, pages_dir)
    else:
        manifest["fingerprint_promoted"] = False
    if staging_dir is not None and staging_dir.exists():
        shutil.rmtree(staging_dir)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="Refetch even if snapshots exist")
    parser.add_argument("--skip-pages", action="store_true", help="Fetch list sources only")
    parser.add_argument("--limit-pages", type=int, default=0, help="Fetch only the first N cruise pages")
    parser.add_argument(
        "--snapshot-dir",
        type=Path,
        help="Folder for private CCHDO cruise page copies, or a parent that contains cruise_pages/",
    )
    args = parser.parse_args(argv)

    SNAPSHOTS.mkdir(parents=True, exist_ok=True)
    previous_manifest_text = None
    if (SNAPSHOTS / "manifest.json").exists():
        previous_manifest_text = (SNAPSHOTS / "manifest.json").read_text(encoding="utf-8")
    manifest = {"started_at": utc_now(), "user_agent": USER_AGENT, "sources": {}, "failures": []}
    if previous_manifest_text and not args.force:
        try:
            previous = json.loads(previous_manifest_text)
            manifest["sources"] = previous.get("sources") or {}
        except json.JSONDecodeError:
            pass
    failures = manifest["failures"]

    fetch_robots(manifest, failures)
    save_manifest(manifest)
    raw = fetch_cchdo_list(manifest, failures, args.force)
    save_manifest(manifest)
    fetch_inventory(manifest, failures, args.force)
    save_manifest(manifest)

    selected, rule = select_cruises(raw)
    manifest["selection"] = rule
    expocodes = [c["expocode"] for c in selected]
    if args.limit_pages:
        expocodes = expocodes[: args.limit_pages]
        manifest["partial_run"] = True
    if not args.skip_pages:
        fetch_cruise_pages(manifest, failures, expocodes, args.force, snapshot_dir=args.snapshot_dir)
    manifest["finished_at"] = utc_now()
    if manifest.get("partial_run") or manifest.get("fingerprint_promoted") is False:
        staging = SNAPSHOTS / ".partial-fetch"
        staging.mkdir(parents=True, exist_ok=True)
        write_text_lf(staging / "manifest.json", dump_json(manifest, indent=2))
        if previous_manifest_text is not None:
            write_text_lf(SNAPSHOTS / "manifest.json", previous_manifest_text)
        print("Partial or failed fetch did not replace the production manifest or fingerprints.")
    else:
        save_manifest(manifest)
    print(json.dumps({"selected": rule, "failures": len(failures)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
