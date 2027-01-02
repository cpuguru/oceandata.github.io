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
    "about2.htm",
    "offices2.htm",
]
HOSTED = {
    "woce-data/documents/files/poster/diu-poster-2002-11.pdf": "9115e4e902ef9a7632a9049528f7e44ae2b0c27d9b302b0d68b921b1671fa6aa",
    "woce-data/documents/files/poster/diu-poster-2002-11-page-1.png": "848348cfe2e0c2caf19884f5f80bb3147475047a0e96a83b9a2ee3a3fd0461d7",
    "woce-data/documents/files/poster/diu-poster-2002-11-page-2.png": "a2306fd3f61c0bf9df7ce65ff942ed0869e8f9614d0e2e6320b2e968454b59ef",
    "woce-data/documents/files/redesign-2002/redesign-2002-01-home.png": "5c0e00f5085d0622bc5e2f3e430b94452611bd9b14be9b1bd156fa341ce998fd",
    "woce-data/documents/files/redesign-2002/redesign-2002-02-about-woce.png": "fc04cade25f2e434202f3180e828266575e02605c00894bde9b8552bf927613a",
    "woce-data/documents/files/redesign-2002/redesign-2002-03-data-summaries.png": "f659ce49ccd868041f727e2ce7361a8c7fb93875f90fcc660673a20bdb022539",
    "woce-data/documents/files/redesign-2002/redesign-2002-04-documents.png": "48133799344544d6424af58f6fa92ab09da25a39c84d6b9e5f27f27a5453b024",
    "woce-data/documents/files/redesign-2002/redesign-2002-05-models.png": "2879a52ccae14e499fc4101369da7855a7dd67a47e858f9e199bb903209455b6",
    "woce-data/documents/files/redesign-2002/redesign-2002-06-results.png": "dac8c985c6974ce469e22d887b2a5a32abaef78c0cc6e0710e66bf0c8ae74e73",
    "woce-data/documents/files/redesign-2002/redesign-2002-07-offices.png": "778eb37d7c3b1cbace7abf851c020a84b69c2d35aaef704b6a3a064033aca24a",
    "woce-data/documents/files/redesign-2002/redesign-2002-08-whos-who.png": "08e48e703f50bff8638970225de917d6d1affd10dda6d2c9f28562d2cd249617",
    "woce-data/documents/files/redesign-2002/redesign-2002-09-software.png": "53188c1b3161094e609c4eb00a7f672209626d65dd7e120eb8d3bb02e4cb3297",
    "woce-data/documents/files/redesign-2002/redesign-2002-drafts.pdf": "7f97022b8c256da88f970fecaa6c5dfdbc918468dde40fe491444c8308f427c8",
}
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
    if "Today's service is related, but it is not an updated copy of the WOCE data." not in hydro:
        fail("Hydrography stream page missing related-today warning")
    winds = read(SITE / "streams" / "satellite-winds" / "index.html")
    if "There were no WOCE satellite DACs" in winds:
        fail("Satellite winds page still says there were no WOCE satellite DACs")
    if "CERSAT at IFREMER" not in winds:
        fail("Satellite winds page missing the CERSAT DAC credit")
    met = read(SITE / "streams" / "surface-meteorology" / "index.html")
    if "6,479 surface meteorology files" not in met:
        fail("Surface meteorology page still treats 6,479 as cruise days")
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
    if "I designed and developed WIST and its backend" not in wist:
        fail("WIST page missing Doug White role")
    if "Patrick Conlon, an undergraduate intern, wired in many of the searches." not in wist:
        fail("WIST page missing the Conlon credit line")
    if "February 12, 2001" in wist or "January 7, 2002" in wist or "September 11, 2002" in wist:
        fail("WIST page still has dated Conlon email details")
    if "November 26, 2002" in wist or "without crashes" in wist:
        fail("WIST page still has the Crease quote or the crash claim")
    if "Developer: Patrick Conlon" in wist:
        fail("WIST page shows Developer: Patrick Conlon")
    if "White asked Conlon" in wist or "White wrote" in wist:
        fail("WIST page still uses third person for Doug")
    if "Items held, not published" in wist or "Held, not published" in wist:
        fail("WIST page still lists held items")
    if "Final WOCE Conference.ppt" not in wist:
        fail("WIST page missing poster file name")
    if "pull request" in wist:
        fail("WIST page must not talk about a pull request")
    if "Doug chose" in wist:
        fail("WIST page still uses Doug chose wording")
    if "not on the site yet" in wist:
        fail("WIST page still says the copy is not on the site yet")
    if "University of Delaware" not in wist:
        fail("WIST page missing University of Delaware credit")
    if "/woce-data/documents/files/poster/diu-poster-2002-11.pdf" not in wist:
        fail("WIST page missing hosted poster PDF")
    if "/woce-data/documents/#host-title" not in wist:
        fail("WIST page missing link to hosted redesign drafts")
    if "hosted as a historical record" not in wist.lower() and "Hosted as a historical record" not in wist:
        fail("WIST page missing historical record note")
    if "Katherine Bouton" not in wist:
        fail("WIST page missing poster author Katherine Bouton")

    docs = read(SITE / "documents" / "index.html")
    if "Final WOCE Conference.ppt" not in docs:
        fail("Documents page missing poster file name")
    if "redesign-2002" not in docs:
        fail("Documents page missing summer 2002 redesign folder name")
    if "Held, not published" in docs or "GUI2.TIF" in docs or "diudvd.zip" in docs:
        fail("Documents page still lists held items")
    if "Link out to the Wayback capture" in docs:
        fail("Documents page still has the working rights note")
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
    if "Doug chose" in docs:
        fail("Documents page still uses Doug chose wording")
    if "not on the site yet" in docs:
        fail("Documents page still says copies are not on the site yet")
    if "No document copies are hosted on this site yet" in docs:
        fail("Documents page still says no copies are hosted")
    if "not yet hosted" in docs:
        fail("Documents page still says items are not yet hosted")
    if "doc-table" not in docs:
        fail("Documents tables must use the stacked narrow screen layout")
    if "/woce-data/documents/files/poster/diu-poster-2002-11.pdf" not in docs:
        fail("Documents page missing hosted poster PDF")
    if "/woce-data/documents/files/redesign-2002/redesign-2002-drafts.pdf" not in docs:
        fail("Documents page missing redesign drafts PDF")
    if "NOAA Corps Collection (Commander John Bortniak)" not in docs:
        fail("Documents page missing home page photo credit")
    if "I left out two contact pages." not in docs:
        fail("Documents page must say two contact pages were left out")
    if "about2.htm" in docs or "offices2.htm" in docs:
        fail("Documents page still names the omitted contact pages")
    if 'data-label="Item">28</td>' not in docs:
        fail("Item 28 row missing")
    item28 = docs.split('data-label="Item">28</td>', 1)[1].split("</tr>", 1)[0]
    if "Link out to the Wayback capture" in item28:
        fail("Item 28 Rights cell must not say Link out to the Wayback capture")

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

    sitemap = ROOT / "woce-sitemap.xml"
    if not sitemap.exists() or "/woce-data/" not in sitemap.read_text(encoding="utf-8"):
        fail("WOCE sitemap is missing /woce-data/ addresses")
    robots = (ROOT / "robots.txt").read_text(encoding="utf-8")
    if "https://www.oceandata.org/woce-sitemap.xml" not in robots:
        fail("robots.txt does not list the WOCE sitemap")

    if (ROOT / "woce.html").exists():
        woce = (ROOT / "woce.html").read_text(encoding="utf-8")
        if 'href="/woce-data/">WOCE data</a>' not in woce:
            fail("woce.html menu is missing the WOCE data entry")
        story = woce.split("</header>", 1)[-1]
        if "/woce-data/" in story:
            fail("woce.html story body was changed to link to the new section")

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
    for path in ROOT.rglob("corp*.jpeg"):
        if ".git" in path.parts:
            continue
        repo_hits.append(str(path))
    for path in ROOT.rglob("*.ppt"):
        if ".git" in path.parts:
            continue
        repo_hits.append(str(path))
    if repo_hits:
        fail(f"Excluded or unapproved file present: {repo_hits}")

    for rel, expected in HOSTED.items():
        path = ROOT / rel
        if not path.exists():
            fail(f"Missing hosted file {rel}")
        hosted_digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if hosted_digest != expected:
            fail(f"Hosted file hash mismatch for {rel}")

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
