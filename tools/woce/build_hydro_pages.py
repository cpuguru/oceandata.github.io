#!/usr/bin/env python3
"""Write the hydrography methods page and the citation and provenance changelog.

These pages are stage 1 drafts. They are not linked from the public menu.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from hydro_common import DASH_RE, EMAIL_RE, REPORTS, ROOT, derived_href, load_json, public_base_url, write_text_lf

SITE = ROOT / "woce-data" / "hydrography"
SOURCE_DATE = "1 January 2027"


def esc(value) -> str:
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def page(title: str, description: str, canonical: str, body: str) -> str:
    html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="description" content="{esc(description)}">
  <meta name="author" content="Doug White">
  <meta name="robots" content="noindex">
  <meta name="theme-color" content="#071018">
  <meta name="color-scheme" content="dark">
  <meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'self' https://cdn.jsdelivr.net https://static.cloudflareinsights.com; style-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self' https://cloudflareinsights.com; base-uri 'self'; form-action 'self'; object-src 'none'">
  <title>{esc(title)} | oceandata.org</title>
  <link rel="canonical" href="{esc(canonical)}">
  <link rel="icon" href="/favicon.svg" type="image/svg+xml">
  <link rel="preload" href="/fonts/atkinson-400.woff2" as="font" type="font/woff2" crossorigin>
  <link rel="preload" href="/fonts/fraunces-600.woff2" as="font" type="font/woff2" crossorigin>
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css" integrity="sha384-QWTKZyjpPEjISv5WaRU9OFeRpok6YctnYmDr5pNlyT2bRjXh0JMhjY6hW+ALEwIH" crossorigin="anonymous">
  <link rel="stylesheet" href="/css/site.css">
  <link rel="stylesheet" href="/woce-data/woce-data.css">
</head>
<body class="site">
  <a class="skip-link" href="#main">Skip to content</a>
  <header class="site-header">
    <nav class="navbar navbar-expand-lg site-nav" aria-label="Primary">
      <div class="container">
        <a class="navbar-brand" href="/index.html">oceandata.org</a>
      </div>
    </nav>
  </header>
  <main id="main" tabindex="-1">
    <header class="page-mast">
      <div class="container">
        <p class="kicker">WOCE hydrography</p>
        <h1>{esc(title)}</h1>
        <p class="lede">{esc(description)}</p>
      </div>
    </header>
    <div class="container section">
{body}
      <p class="index-foot">Stage 1 draft. Source snapshot date {SOURCE_DATE}. These pages are not linked from the public menu.</p>
    </div>
  </main>
  <footer class="site-footer">
    <div class="container">
      <p>Ocean data work by Doug White of CPU Guru LLC.</p>
    </div>
  </footer>
</body>
</html>
"""
    if DASH_RE.search(html):
        raise SystemExit("Em or en dash in generated page")
    if EMAIL_RE.search(html):
        raise SystemExit("Email address in generated page")
    return html


def hosted_note() -> str:
    base = public_base_url()
    if not base:
        return (
            "The public base URL is not set. I keep that value in tools/woce/hydro_config.json. "
            "I will point derived Parquet, Zarr, and STAC links at the hosted copies only after that URL is known."
        )
    return (
        "I host the derived copies under one public base URL. "
        f'Start from <a href="{esc(derived_href("stac/collection.json"))}">the STAC collection</a>. '
        "Parquet keys look like parquet/line=LINE/year=YEAR/bottle.parquet. "
        "Zarr keys look like zarr/line=LINE/year=YEAR/ctd.zarr. "
        "The bucket does not list folders, so those folder addresses are not links."
    )


def methods_body(report: dict) -> str:
    parsed = report.get("parsed") or {}
    missing = report.get("missing_cruises") or []
    odd = report.get("odd_cruises") or []
    return f"""
      <section class="woce-panel" aria-labelledby="method-title">
        <h2 id="method-title">How I built this layer</h2>
        <p>I built this hydrography layer so a researcher can open derived bottle and CTD tables without losing the original CCHDO values, flags, or file links. I started from the 1,320 cruise index at https://www.oceandata.org/data/woce/cruises.json.</p>
        <p>I read the CCHDO robots.txt file first. I then read the CCHDO file list once, and I downloaded one bottle or CTD file at a time, no faster than one request per second. I used a clear user agent. I cached every file locally. I stopped if CCHDO returned HTTP 429 or repeated errors. I did not put personal contacts or email addresses in the derived files or on these pages.</p>
        <p>For each cruise I preferred a dataset file, then a merged file. Within that choice I preferred exchange, then WOCE, then netCDF. I kept the original downloaded files in a local cache only. I wrote derived copies with standardized names and quality flags. I kept each source unit in a column whose name ends with _unit. I did not convert milliliters per liter into micromoles per kilogram. Pressure stays pressure in dbar. Where the source column is depth in meters, I kept it as depth. I did not convert pressure to depth.</p>
        <p>I partitioned both Parquet and Zarr by every WOCE line on the cruise and by start year. Cruises with no line sit in the unassigned partition. A cruise with more than one line is stored in each of those line folders. I wrote one STAC record per cruise. Each STAC record links every original CCHDO file listed for that cruise. A host copy holds only the derived Parquet, Zarr, and STAC files. The original CCHDO files stay at CCHDO.</p>
        <p>I left source comment lines unread. I kept original values as text after removing outer spaces. I kept latitude and longitude of minus 9 degrees, because that position is real. I treated WOCE missing codes of minus 9, and exchange missing codes near minus 999, as missing measurements. <a href="../provenance/">The provenance page</a> records citation guidance and the changelog.</p>
      </section>
      <section class="woce-panel" aria-labelledby="counts-title">
        <h2 id="counts-title">What this stage produced</h2>
        <ul class="browse-list">
          <li>Bottle cruises parsed: {esc(parsed.get("bottle_cruises"))}. Bottle rows: {esc(f"{parsed.get('bottle_rows'):,}" if isinstance(parsed.get("bottle_rows"), int) else parsed.get("bottle_rows"))}.</li>
          <li>CTD cruises parsed: {esc(parsed.get("ctd_cruises"))}. CTD rows: {esc(f"{parsed.get('ctd_rows'):,}" if isinstance(parsed.get("ctd_rows"), int) else parsed.get("ctd_rows"))}.</li>
          <li>Cruises with no downloaded bottle or CTD file: {esc(len(missing))}.</li>
          <li>Odd cruise notes: {esc(len(odd))}. These notes record cruises parsed from a non-exchange file, plus the CTD files for 06AQANTXII_1 that are raw Sea-Bird files.</li>
          <li>Derived files ready for a later upload: {esc(f"{(report.get('upload_candidate') or {}).get('bytes'):,}" if isinstance((report.get('upload_candidate') or {}).get('bytes'), int) else (report.get('upload_candidate') or {}).get('bytes'))} bytes in {esc(f"{(report.get('upload_candidate') or {}).get('files'):,}" if isinstance((report.get('upload_candidate') or {}).get('files'), int) else (report.get('upload_candidate') or {}).get('files'))} files.</li>
        </ul>
        <p>Unknown stays unknown. A missing flag is not treated as a good measurement. I cite CCHDO for the original measurements. This derived layer is a working copy for analysis. The earlier host copy is out of date until I upload this rebuild. I did not publish these pages.</p>
        <p>{hosted_note()}</p>
      </section>
"""


def provenance_body(report: dict) -> str:
    return f"""
      <section class="woce-panel" aria-labelledby="cite-title">
        <h2 id="cite-title">Citation</h2>
        <p>Cite the original cruise files for any measurement you use. I follow the CCHDO citation guidance at <a href="https://learning.cchdo.io/policies_and_procedures/how_to_cite">https://learning.cchdo.io/policies_and_procedures/how_to_cite</a>. The requested citation is in the data file. Five cruises use a CC BY credit: 29AJ20160818, 06AQ20161216, 06M220180302, 58JH20190515, and 58JH20220524.</p>
        <p>Suggested wording for this derived layer: White, D. (2 January 2027). WOCE hydrography analysis copies, stage 1. Derived from CCHDO bottle and CTD files for the 1,320 cruise index. https://www.oceandata.org/woce-data/hydrography/methods/. Accessed 2 January 2027. Original files remain at CCHDO.</p>
        <p>The cruise index citation stays on the cite page for the index. This changelog covers the hydrography copies only.</p>
      </section>
      <section class="woce-panel" aria-labelledby="log-title">
        <h2 id="log-title">Provenance changelog</h2>
        <ol>
          <li>{SOURCE_DATE}: I read https://www.oceandata.org/data/woce/cruises.json and confirmed 1,320 cruise records.</li>
          <li>{SOURCE_DATE}: I read CCHDO robots.txt. The file disallows nothing for this user agent.</li>
          <li>{SOURCE_DATE}: I read the CCHDO file list and linked every original file for each indexed cruise. I dropped submission contacts and email addresses from public records.</li>
          <li>{SOURCE_DATE}: I downloaded preferred bottle and CTD files, one request at a time, and cached them locally. I checked each file hash against the CCHDO file list when a hash was present. Those original files stay in the local cache only.</li>
          <li>{SOURCE_DATE}: I built derived Parquet and Zarr copies, partitioned by WOCE line and start year, with an unassigned partition. Original values and flags stay in columns whose names start with orig_.</li>
          <li>{SOURCE_DATE}: I wrote 1,320 STAC records, example notebooks, this methods page, and this changelog. Each STAC record links the original files at CCHDO. I did not publish these pages on the live site.</li>
          <li>2 January 2027: I corrected quality flags, units, depth, stations, positions, and missing codes after an independent review. The earlier host copy still holds the previous rebuild until a new upload.</li>
        </ol>
        <p>The host copy includes only the derived Parquet, Zarr, and STAC files. Original CCHDO files are linked at CCHDO and are not part of that upload. Derived upload measured after the public rebuild: {esc((report.get("upload_candidate") or {}).get("bytes"))} bytes and {esc((report.get("upload_candidate") or {}).get("files"))} files. Missing cruise records: {esc(len(report.get("missing_cruises") or []))}. Odd cruise notes: {esc(len(report.get("odd_cruises") or []))}.</p>
        <p>{hosted_note()}</p>
      </section>
"""


def main() -> int:
    report_path = REPORTS / "size_report.json"
    report = load_json(report_path) if report_path.exists() else {}
    methods = page(
        "Hydrography methods",
        "How I pulled CCHDO bottle and CTD files and built derived analysis copies.",
        "https://www.oceandata.org/woce-data/hydrography/methods/",
        methods_body(report),
    )
    provenance = page(
        "Citation and provenance",
        "How to cite the original CCHDO files and what changed in this derived layer.",
        "https://www.oceandata.org/woce-data/hydrography/provenance/",
        provenance_body(report),
    )
    write_text_lf(SITE / "methods" / "index.html", methods)
    write_text_lf(SITE / "provenance" / "index.html", provenance)
    print("wrote methods and provenance pages")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
