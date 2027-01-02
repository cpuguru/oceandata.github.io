#!/usr/bin/env python3
"""Shared helpers for the WOCE hydrography analysis layer."""
from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
TOOLS = Path(__file__).resolve().parent
DATA_OUT = ROOT / "data" / "woce"
HYDRO_ROOT = DATA_OUT / "hydro"
HYDRO_CONFIG = TOOLS / "hydro_config.json"
CACHE = HYDRO_ROOT / "cache"
ORIGINALS = HYDRO_ROOT / "originals"
PARQUET = HYDRO_ROOT / "parquet"
ZARR = HYDRO_ROOT / "zarr"
STAC = HYDRO_ROOT / "stac"
REPORTS = HYDRO_ROOT / "reports"

CCHDO_ROBOTS_URL = "https://cchdo.ucsd.edu/robots.txt"
CCHDO_FILE_ALL_URL = "https://cchdo.ucsd.edu/api/v1/file/all"
CCHDO_FILE_URL = "https://cchdo.ucsd.edu{path}"
CRUISES_JSON_URL = "https://www.oceandata.org/data/woce/cruises.json"
PARAMETERS_JSON = DATA_OUT / "parameters.json"
CRUISES_JSON = DATA_OUT / "cruises.json"

USER_AGENT = (
    "oceandata.org-woce-hydro/1.0 "
    "(https://www.oceandata.org/; milestone-6 hydrography; Python urllib)"
)
PAGE_INTERVAL_SEC = 1.0
REQUEST_TIMEOUT = 120
MAX_CONSECUTIVE_ERRORS = 5
EMAIL_RE = re.compile(r"[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}", re.I)
DASH_RE = re.compile("[\u2013\u2014]")

_last_request = 0.0


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def dump_json(obj, *, indent=None) -> str:
    if indent is None:
        return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True) + "\n"
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=indent, sort_keys=True) + "\n"


def write_text_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def redact_emails(text: str) -> str:
    return EMAIL_RE.sub("[redacted]", text)


class FetchError(Exception):
    def __init__(self, url, status, message, body):
        super().__init__(message)
        self.url = url
        self.status = status
        self.message = message
        self.body = body


def wait_for_slot() -> None:
    global _last_request
    wait = PAGE_INTERVAL_SEC - (time.monotonic() - _last_request)
    if _last_request and wait > 0:
        time.sleep(wait)
    _last_request = time.monotonic()


def http_get(url: str, *, cchdo: bool = True) -> tuple[int, bytes, str, str]:
    if cchdo:
        wait_for_slot()
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
    )
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as response:
            data = response.read()
            return (
                response.status,
                data,
                response.geturl(),
                response.headers.get("Content-Type") or "",
            )
    except urllib.error.HTTPError as err:
        body = err.read() if err.fp else b""
        raise FetchError(url, err.code, str(err), body) from err
    except Exception as err:
        raise FetchError(url, None, str(err), b"") from err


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


def public_file_record(item: dict) -> dict:
    """Keep file identity and links. Drop submission contacts and emails."""
    path = item.get("file_path") or ""
    url = CCHDO_FILE_URL.format(path=path) if path.startswith("/") else None
    return {
        "id": item.get("id"),
        "role": item.get("role") or None,
        "data_type": item.get("data_type") or None,
        "data_format": item.get("data_format") or None,
        "file_name": item.get("file_name") or None,
        "file_path": path or None,
        "url": url,
        "file_size": item.get("file_size"),
        "file_hash": item.get("file_hash") or None,
        "file_mtime": item.get("file_mtime") or None,
        "file_type": item.get("file_type") or None,
        "cruises": list(item.get("cruises") or []),
    }


def line_slug(label: str) -> str:
    slug = str(label).replace("/", "--").replace("?", "-q")
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", slug).strip("-")
    return slug or "unassigned"


def line_partition(cruise: dict) -> str:
    lines = cruise.get("woce_lines") or []
    if not lines:
        return "unassigned"
    return line_slug(lines[0])


def line_partitions(cruise: dict) -> list[str]:
    lines = cruise.get("woce_lines") or []
    if not lines:
        return ["unassigned"]
    out = []
    for label in lines:
        slug = line_slug(label)
        if slug not in out:
            out.append(slug)
    return out or ["unassigned"]


def year_partition(cruise: dict) -> str:
    start = cruise.get("start") or ""
    year = start[:4]
    return year if year.isdigit() else "unknown"


def original_dir(expocode: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", expocode)
    return ORIGINALS / safe


def load_hydro_config() -> dict:
    if not HYDRO_CONFIG.exists():
        return {"bucket": "woce-hydro", "public_base_url": None}
    return load_json(HYDRO_CONFIG)


def public_base_url() -> str | None:
    value = load_hydro_config().get("public_base_url")
    if not value:
        return None
    text = str(value).strip().rstrip("/")
    return text or None


def derived_href(relative_path: str) -> str:
    """Return a hosted URL when the public base is known, otherwise a relative path."""
    rel = relative_path.lstrip("/")
    base = public_base_url()
    if base:
        return f"{base}/{rel}"
    return rel
