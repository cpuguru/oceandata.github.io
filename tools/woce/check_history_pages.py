#!/usr/bin/env python3
"""Validate milestone 4 WOCE history, stream, document, and cite pages."""
from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

from woce_common import DATA_OUT, ROOT

SITE = ROOT / "woce-data"
DASH_RE = re.compile("[\u2013\u2014]")
FORBIDDEN_NAMES = [
    "shipsdb.mdb",
    "fww ocebudget.pdf".replace(" ", ""),
    "FWWOCEbudget.pdf",
    "clivar.zip",
    "GUI2.TIF",
    "install_parameter_tool.htm",
    "woce_trans.script",
    "diudvd.zip",
    "Final WOCE Conference.ppt",
    "corp2732.jpeg",
    "corp2740.jpeg",
]
STREAMS = [
    "hydrography",
    "upper-ocean-thermal",
    "profiling-floats",
    "subsurface-floats",
    "drifters",
    "current-meters",
    "shipboard-adcp",
    "surface-meteorology",
    "sea-level-fast",
    "sea-level-delayed",
    "bathymetry",
    "surface-salinity",
    "satellite-winds",
    "satellite-sst",
    "satellite-sea-level",
]


def fail(message: str) -> None:
    raise SystemExit(message)


def read(path: Path) -> str:
    if not path.exists():
        fail(f"Missing {path}")
    return path.read_text(encoding="utf-8")


def check_page(path: Path, text: str) -> None:
    if DASH_RE.search(text):
        fail(f"Em dash or en dash in {path}")
    if "Skip to content" not in text or 'id="main"' not in text:
        fail(f"Skip link or main region missing on {path}")
    if 'name="viewport"' not in text:
        fail(f"Viewport missing on {path}")
    if "cdn.jsdelivr.net" not in text:
        fail(f"Expected existing Bootstrap CDN pattern missing on {path}")
    if "pull request" in text:
        fail(f"Public page talks about a pull request: {path}")
    if "Developer: Patrick Conlon" in text:
        fail(f"Forbidden credit string on {path}")
    if "Dr. Ferris" in text and "Dr. Ferris Webster" not in text:
        fail(f"Use Ferris Webster or Dr. Ferris Webster on {path}")
    if (ROOT / "woce").exists():
        fail("A woce/ folder exists")
    for href in re.findall(r'(?:src|href)="(https?://[^"]+)"', text):
        if "cdn.jsdelivr.net" in href or "cloudflareinsights.com" in href:
            continue
        # outbound links are allowed; remote scripts, images, and fetches are not
        if 'src="' + href in text:
            fail(f"Remote asset {href} on {path}")


def main() -> int:
    pages = [
        SITE / "streams" / "index.html",
        SITE / "became" / "index.html",
        SITE / "wist" / "index.html",
        SITE / "documents" / "index.html",
        SITE / "about" / "index.html",
        SITE / "index.html",
        SITE / "search" / "index.html",
    ]
    for slug in STREAMS:
        pages.append(SITE / "streams" / slug / "index.html")

    for path in pages:
        text = read(path)
        check_page(path, text)
        if path.name == "index.html" and path.parent.name in {"woce-data", "search"}:
            for href in (
                "/woce-data/streams/",
                "/woce-data/documents/",
                "/woce-data/became/",
                "/woce-data/about/",
            ):
                if href not in text:
                    fail(f"{path} does not link to {href}")

    hydro = read(SITE / "streams" / "hydrography" / "index.html")
    if "Related today does not mean the same data, updated" not in hydro:
        fail("Hydrography stream page missing related-today warning")
    if "https://cchdo.ucsd.edu/" not in hydro:
        fail("Hydrography stream page missing CCHDO link")

    wist = read(SITE / "wist" / "index.html")
    for name in (
        "Katherine A Bouton",
        "James Crease",
        "Ferris Webster",
        "Douglas White",
    ):
        if name not in wist:
            fail(f"WIST page missing poster author {name}")
    if "designed and developed WIST" not in wist:
        fail("WIST page missing Doug White role")
    if "wiring in the searches" not in wist:
        fail("WIST page missing intern role")
    if "About box" not in wist:
        fail("WIST page must say the About box is left out")
    if "Final WOCE Conference.ppt" not in wist:
        fail("WIST page missing poster file name")
    if "copy is not on the site yet" not in wist:
        fail("WIST page must say the poster copy is not on the site yet")
    if "pull request" in wist:
        fail("WIST page must not talk about a pull request")
    if "University of Delaware" not in wist:
        fail("WIST page missing University of Delaware credit")

    docs = read(SITE / "documents" / "index.html")
    if "Final WOCE Conference.ppt" not in docs:
        fail("Documents page missing poster file name")
    if "woce/" not in docs:
        fail("Documents page missing summer 2002 redesign folder name")
    if "GUI2.TIF" not in docs or "diudvd.zip" not in docs:
        fail("Documents page must list held items")
    if docs.count('data-label="Copy">Archived copy, checked January 1, 2027</td>') != 31:
        fail("Documents page must label 31 linked working captures as checked")
    if "not yet verified" in docs:
        fail("Documents page still has an unverified capture label")
    if "no usable archived copy" not in docs:
        fail("Item 28 must be listed as no usable archived copy")
    if "20020926130254" in docs or "committees/coms.html" in docs:
        fail("Item 28 must not be linked as a working capture")
    if "staff.html" in docs or "20010305204231" in docs:
        fail("Item 31 staff page must be left off the site")
    if "https://web.archive.org/web/19980208202828/http://www.soc.soton.ac.uk/OTHERS/woceipo/wconf/abstracts.html" not in docs:
        fail("Item 5 must use the redirected 19980208 URL")
    if "cmdac_update_20030114.tar.gz" not in docs:
        fail("Item 4 tar.gz must be linked")
    if "Original site error" not in docs or "Bathymetry Updates" not in docs:
        fail("Item 9 must note the original site title error")
    if (ROOT / "woce-data" / "documents" / "cmdac_update_20030114.tar.gz").exists():
        fail("Item 4 archive must not be committed")
    if "pull request" in docs:
        fail("Documents page must not talk about a pull request")
    if "doc-table" not in docs:
        fail("Documents tables must use the stacked narrow screen layout")

    about = read(SITE / "about" / "index.html")
    if "I built this cruise index" not in about:
        fail("Methods text is not in Doug's first person")
    if "Cite this version" not in about:
        fail("About page missing cite section")
    if "CPU Guru LLC" not in about:
        fail("About page missing CPU Guru LLC")
    digest = hashlib.sha256((DATA_OUT / "search.json").read_bytes()).hexdigest()
    if digest not in about:
        fail("About page checksum does not match search.json")

    became = read(SITE / "became" / "index.html")
    for phrase in ("CLIVAR repeat hydrography", "GO-SHIP", "Argo", "Global Drifter Program", "CCHDO"):
        if phrase not in became:
            fail(f"Became page missing {phrase}")
    if "Succession diagram" not in became or "same succession as a list" not in became:
        fail("Became page needs a diagram and a list")

    if (ROOT / "woce.html").exists():
        woce = (ROOT / "woce.html").read_text(encoding="utf-8")
        if "/woce-data/" in woce:
            fail("woce.html was changed to link to the new section")

    binary_hits = []
    for path in SITE.rglob("*"):
        if path.is_file() and path.suffix.lower() in {".ppt", ".pptx", ".tif", ".tiff", ".mdb", ".zip", ".jar"}:
            binary_hits.append(str(path))
    if binary_hits:
        fail(f"Unexpected binary in woce-data: {binary_hits}")

    repo_hits = []
    for name in FORBIDDEN_NAMES:
        for path in ROOT.rglob(name):
            if ".git" in path.parts:
                continue
            repo_hits.append(str(path))
    if repo_hits:
        fail(f"Excluded or unapproved file present: {repo_hits}")

    print(
        {
            "ok": True,
            "history_pages": len(pages),
            "streams": len(STREAMS),
            "search_sha256": digest,
        }
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
