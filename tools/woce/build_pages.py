#!/usr/bin/env python3
"""Generate static WOCE cruise, line, year, and ship pages from the committed index."""
from __future__ import annotations

import csv
import html
import json
import re
import shutil
from collections import defaultdict
from pathlib import Path

from woce_common import DATA_OUT, ROOT, TOOLS

SITE = ROOT / "woce-data"
CRUISE_DIR = SITE / "cruise"
LINE_DIR = SITE / "line"
YEAR_DIR = SITE / "year"
SHIP_DIR = SITE / "ship"
CORRECTIONS = TOOLS / "date_corrections_final.csv"
RELATED = TOOLS / "related_lines.json"
RELATED_SHIPS = TOOLS / "related_ships.json"
NCEI_ACCESSION = "https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.nodc:0000841"
NCEI_ARCHIVE = "https://www.nodc.noaa.gov/archive/arc0116/0000841/"
CCHDO_CITATION = "https://learning.cchdo.io/policies_and_procedures/how_to_cite"
ACCESS_DATE = "1 January 2027"
GROUPED_RECORDS = {
    "IrmingerSea",
    "IcelandSea",
    "OMEX1NA",
    "OMEX1NS",
    "OMEX2",
}
ODD_DATE_NOTES = {
    "06AQ19970625": "The CCHDO listed start is 1996-06-25, while the expocode date is 1997-06-25. The listed dates stay as CCHDO recorded them.",
    "316N158_5": "The CCHDO listed dates run from 1998-07-18 to 2000-07-29. The listed dates stay as CCHDO recorded them.",
    "18HU20070510": "The CCHDO listed dates run from 2007-05-10 to 2010-05-27. The listed dates stay as CCHDO recorded them.",
    "41SS19940301": "The CCHDO listed dates run from 1994-03-01 to 1995-05-03. The listed dates stay as CCHDO recorded them.",
}
VESSEL_RE = re.compile(r"^https://researchvessels\.org/vessels/MV-\d+\.html$")
SOURCE_DATE = "1 January 2027"
INDEX_NOTE = "Index of 1,320 cruises from the 1 January 2027 snapshot."

FLAG_LABELS = {
    "large_track_gap": "Warning: large gap in the recorded track",
    "antimeridian_crossing": "Warning: track crosses the date line",
    "reversed_date_range": "Warning: end date is before start date",
    "isolated_zero_point": "Warning: isolated zero position in the track",
}

NAV_ITEMS = [
    ("/woce-data/search/", "Find a cruise"),
    ("/woce-data/line/", "Lines"),
    ("/woce-data/year/", "Years"),
    ("/woce-data/ship/", "Ships"),
    ("/woce.html", "The WOCE story"),
]


def esc(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def unknown(value) -> str:
    if value is None or value == "" or value == []:
        return "unknown"
    return str(value)


def list_text(values) -> str:
    if not values:
        return "unknown"
    return ", ".join(str(v) for v in values)


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def line_slug(label: str) -> str:
    slug = label.replace("/", "--").replace("?", "-q")
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", slug).strip("-")
    return slug or "line"


def ship_slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "unknown"


def ext_link(url: str, label: str) -> str:
    return (
        f'<a href="{esc(url)}" target="_blank" rel="noopener">{esc(label)}'
        f'<span class="visually-hidden"> (opens in a new tab)</span></a>'
    )


def load_corrections() -> dict:
    rows = {}
    with CORRECTIONS.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            urls = [part.strip() for part in (row.get("source_urls") or "").split("|") if part.strip()]
            rows[row["expocode"]] = {
                "cchdo_start": row.get("cchdo_start") or "",
                "cchdo_end": row.get("cchdo_end") or "",
                "verified_start": row.get("verified_start") or "",
                "verified_end": row.get("verified_end") or "",
                "confidence": row.get("confidence") or "",
                "evidence": row.get("evidence") or "",
                "source_urls": urls,
            }
    return rows


def ship_name(cruise: dict) -> str:
    return cruise.get("display_ship_name") or cruise.get("ship") or ""


def vessel_html(cruise: dict) -> str:
    name = ship_name(cruise)
    vessel = cruise.get("vessel") or {}
    url = vessel.get("url") or ""
    label = vessel.get("probable_ship_label") or cruise.get("probable_ship_label")
    if not name:
        shown = "unknown"
    elif url and VESSEL_RE.match(url):
        shown = ext_link(url, name)
    else:
        shown = esc(name)
    if label:
        shown += f' <span class="probable-ship">{esc(label)}</span>'
    reason = vessel.get("probable_ship_reason") or cruise.get("probable_ship_reason")
    if reason:
        shown += f" {esc(reason)}"
    return shown


def ship_link_info(cruises: list[dict]) -> dict:
    urls = []
    labels = []
    unlinked = 0
    for cruise in cruises:
        vessel = cruise.get("vessel") or {}
        url = vessel.get("url") or ""
        if url and VESSEL_RE.match(url):
            urls.append(url)
            label = vessel.get("probable_ship_label") or cruise.get("probable_ship_label")
            if label:
                labels.append(label)
        else:
            unlinked += 1
    unique_urls = sorted(set(urls))
    unique_labels = sorted(set(labels))
    reasons = []
    for cruise in cruises:
        vessel = cruise.get("vessel") or {}
        reason = vessel.get("probable_ship_reason") or cruise.get("probable_ship_reason")
        if reason:
            reasons.append(reason)
    unique_reasons = sorted(set(reasons))
    info = {
        "url": unique_urls[0] if len(unique_urls) == 1 and unlinked == 0 else "",
        "urls": unique_urls,
        "unlinked": unlinked,
        "probable_ship_label": unique_labels[0] if len(unique_urls) == 1 and unlinked == 0 and unique_labels else "",
        "probable_ship_reason": unique_reasons[0] if len(unique_urls) == 1 and unlinked == 0 and len(unique_reasons) == 1 else "",
    }
    return info


def ship_vessel_html(name: str, info: dict) -> str:
    shown = esc(name)
    url = info.get("url") or ""
    if url:
        shown = ext_link(url, name)
    label = info.get("probable_ship_label") or ""
    if label:
        shown += f' <span class="probable-ship">{esc(label)}</span>'
    reason = info.get("probable_ship_reason") or ""
    if reason:
        shown += f" {esc(reason)}"
    return shown


def see_also_html(name: str, related: dict, ship_slugs: dict) -> str:
    others = related.get("related", {}).get(name) or []
    links = []
    for other in others:
        slug = ship_slugs.get(other)
        if slug:
            links.append(f'<a href="/woce-data/ship/{esc(slug)}/">{esc(other)}</a>')
    if not links:
        return ""
    return (
        "<p>See also the checked spelling variant: "
        + ", ".join(links)
        + ". Occupations stay listed under the exact recorded name.</p>"
    )


def date_note_html(cruise: dict) -> str:
    code = cruise["expocode"]
    notes = []
    if code in GROUPED_RECORDS:
        notes.append(
            "This CCHDO record is a grouped series. The listed start and end cover more than one year."
        )
    if code in ODD_DATE_NOTES:
        notes.append(ODD_DATE_NOTES[code])
    if not notes:
        return ""
    items = "".join(f"<li>{esc(note)}</li>" for note in notes)
    return (
        '<div class="warn-box" role="note"><p class="warn">Date note. The CCHDO listed dates stay as recorded.</p>'
        f"<ul>{items}</ul></div>"
    )


def flags_html(cruise: dict) -> str:
    flags = cruise.get("quality_flags") or []
    if not flags:
        return ""
    items = "".join(f"<li>{esc(FLAG_LABELS.get(flag, 'Warning: ' + flag))}</li>" for flag in flags)
    return f'<div class="warn-box" role="note"><p class="warn">Quality flags are warnings. The record stays visible.</p><ul>{items}</ul></div>'


def correction_html(cruise: dict, correction: dict | None) -> str:
    if not correction:
        return ""
    listed_start = cruise.get("start") or "unknown"
    listed_end = cruise.get("end") or "unknown"
    bits = [
        '<section class="woce-panel correction-box" aria-labelledby="corr-title">',
        '<h2 id="corr-title">Verified date correction</h2>',
        "<p>CCHDO listed dates stay as recorded in the index. The verified correction is shown beside those listed values. These corrections were reported to CCHDO on 1 January 2027.</p>",
        "<dl class=\"fact-list\">",
        f"<div><dt>CCHDO listed start</dt><dd>{esc(listed_start)}</dd></div>",
        f"<div><dt>CCHDO listed end</dt><dd>{esc(listed_end)}</dd></div>",
        f"<div><dt>Verified correction start</dt><dd>{esc(correction['verified_start'] or 'unknown')}</dd></div>",
        f"<div><dt>Verified correction end</dt><dd>{esc(correction['verified_end'] or 'unknown')}</dd></div>",
        f"<div><dt>Confidence</dt><dd>{esc(correction['confidence'] or 'unknown')}</dd></div>",
        "</dl>",
        f"<p>{esc(correction['evidence'])}</p>",
    ]
    if cruise["expocode"] == "18DD20020630":
        bits.append(
            "<p>Use the Line P section dates 2002-06-30 to 2002-07-07 for this record. "
            "The full patrol ran 27 June to 28 July 2002.</p>"
        )
    if cruise["expocode"] == "09AR200103":
        bits.append(
            "<p>This record is flagged as a possible duplicate of "
            '<a href="/woce-data/cruise/09AR20011029/">09AR20011029</a>. '
            "The stub stays in the index. It is not merged or hidden. "
            "Dates are not edited until CCHDO confirms the duplicate.</p>"
        )
    if correction["source_urls"]:
        links = ", ".join(ext_link(url, url) for url in correction["source_urls"])
        bits.append(f"<p>Evidence: {links}</p>")
    bits.append("</section>")
    return "\n".join(bits)


def pressure_text(block) -> str:
    if not block:
        return "unknown"
    unit = block.get("unit") or "dbar"
    return f"{block.get('min')} to {block.get('max')} {unit} (pressure, not depth)"


def current_html(cruise: dict, parameters: dict) -> str:
    current = cruise.get("cchdo_current") or {}
    extra = parameters.get(cruise["expocode"]) or {}
    url = cruise.get("url") or f"https://cchdo.ucsd.edu/cruise/{cruise['expocode']}"
    bits = [
        '<section class="woce-panel" aria-labelledby="current-title">',
        '<h2 id="current-title">Current version at CCHDO</h2>',
        f"<p>Current files are at {ext_link(url, 'CCHDO cruise ' + cruise['expocode'])}. This site does not host measurement copies.</p>",
    ]
    types = current.get("data_types")
    bits.append(f"<p>Data types: {esc(list_text(types) if types else 'unknown')}</p>")
    if current.get("note"):
        bits.append(f"<p>{esc(current['note'])}</p>")
    bottle = extra.get("bottle") or {}
    ctd = extra.get("ctd") or {}
    bits.append("<h3>Bottle</h3>")
    bits.append(f"<p>Parameters: {esc(list_text(current.get('bottle_parameters') or bottle.get('parameter_names')))}</p>")
    bits.append(f"<p>Pressure range: {esc(pressure_text(current.get('bottle_pressure')))}</p>")
    bits.append(format_files(bottle.get("formats"), current.get("bottle_formats")))
    bits.append("<h3>CTD</h3>")
    bits.append(f"<p>Parameters: {esc(list_text(current.get('ctd_parameters') or ctd.get('parameter_names')))}</p>")
    bits.append(f"<p>Pressure range: {esc(pressure_text(current.get('ctd_pressure')))}</p>")
    bits.append(format_files(ctd.get("formats"), current.get("ctd_formats")))
    bits.append("</section>")
    return "\n".join(bits)


def format_files(formats, names) -> str:
    if formats:
        items = []
        for item in formats:
            name = item.get("name") or "file"
            url = item.get("url")
            if url:
                items.append(ext_link(url, name))
            else:
                items.append(esc(name))
        return "<p>Formats: " + ", ".join(items) + "</p>"
    if names:
        return f"<p>Formats: {esc(list_text(names))}</p>"
    return "<p>Formats: unknown</p>"


def dvd_html(cruise: dict) -> str:
    dvd = cruise.get("dvd_2002")
    bits = [
        '<section class="woce-panel" aria-labelledby="dvd-title">',
        '<h2 id="dvd-title">2002 release at NCEI</h2>',
        "<p>The 2002 hydrographic DVD release is NCEI accession 0000841. "
        f"Catalog record: {ext_link(NCEI_ACCESSION, 'NCEI accession 0000841')}. "
        f"Working archive directory: {ext_link(NCEI_ARCHIVE, 'NOAA archive of accession 0000841')}.</p>",
    ]
    if not dvd:
        bits.append("<p>I found no match in the 2002 inventory.</p>")
        bits.append("</section>")
        return "\n".join(bits)
    bits.append("<p>These values are the historical 2002 release. They are not filled from current CCHDO files.</p>")
    for kind in ("bottle", "CTD", "ctd"):
        block = dvd.get(kind)
        if not block:
            continue
        label = "CTD" if kind.lower() == "ctd" else "Bottle"
        bits.append(f"<h3>{label}</h3>")
        bits.append(f"<p>Parameters: {esc(list_text(block.get('parameters')))}</p>")
        bits.append(f"<p>Records: {esc(unknown(block.get('records')))}</p>")
        bits.append(f"<p>Pressure range: {esc(pressure_text(block.get('pressure')))}</p>")
        archives = block.get("archives") or []
        if archives:
            links = ", ".join(ext_link(item["url"], Path(item["url"]).name) for item in archives if item.get("url"))
            bits.append(f"<p>2002 packages: {links}</p>")
        else:
            bits.append("<p>2002 packages: unknown</p>")
    bits.append("</section>")
    return "\n".join(bits)


def doi_html(cruise: dict) -> str:
    dois = cruise.get("dois")
    if not dois:
        return "unknown"
    bits = []
    for item in dois:
        value = item.get("value")
        org = item.get("organization") or "issuer unknown"
        if not value:
            continue
        href = value if str(value).startswith("http") else f"https://doi.org/{value}"
        bits.append(f"{ext_link(href, value)} ({esc(org)})")
    return "; ".join(bits) if bits else "unknown"


def cite_html(cruise: dict) -> str:
    url = cruise.get("url") or f"https://cchdo.ucsd.edu/cruise/{cruise['expocode']}"
    year = (cruise.get("start") or "")[:4] or "unknown"
    ship = ship_name(cruise) or "unknown ship"
    cite = (
        f"CLIVAR and Carbon Hydrographic Data Office (CCHDO). {year}. "
        f"Hydrographic data from cruise {cruise['expocode']}, {ship}. "
        f"Accessed from CCHDO {url} on {ACCESS_DATE}. "
        f"See CCHDO citation guidance at {CCHDO_CITATION}."
    )
    ncei = (
        "NOAA National Centers for Environmental Information. WOCE Global Data, Version 3.0. "
        "NCEI Accession 0000841. "
        f"{NCEI_ACCESSION}. Accessed {ACCESS_DATE}."
    )
    bib = (
        "@misc{cchdo_" + re.sub(r"[^A-Za-z0-9]+", "_", cruise["expocode"]) + ",\n"
        f"  title = {{Hydrographic data from cruise {cruise['expocode']}}},\n"
        "  author = {{CLIVAR and Carbon Hydrographic Data Office (CCHDO)}},\n"
        f"  year = {{{year}}},\n"
        f"  url = {{{url}}},\n"
        f"  note = {{Accessed {ACCESS_DATE}}}\n"
        "}"
    )
    bits = [
        '<section class="woce-panel" aria-labelledby="cite-title">',
        '<h2 id="cite-title">Cite this cruise</h2>',
        "<p>Cite the cruise as recorded by CCHDO, and follow CCHDO citation guidance.",
    ]
    if cruise.get("dvd_2002"):
        bits[-1] += " If you use the 2002 DVD release, also cite NCEI accession 0000841."
    bits[-1] += "</p>"
    bits.extend(
        [
            f"<p>{ext_link(CCHDO_CITATION, 'CCHDO citation guidance')}</p>",
            "<h3>Cruise citation</h3>",
            f"<pre class=\"cite-box\"><code>{esc(cite)}</code></pre>",
        ]
    )
    if cruise.get("dvd_2002"):
        bits.extend(
            [
                "<h3>2002 release citation</h3>",
                f"<pre class=\"cite-box\"><code>{esc(ncei)}</code></pre>",
            ]
        )
    bits.extend(
        [
            "<h3>BibTeX</h3>",
            f"<pre class=\"cite-box\"><code>{esc(bib)}</code></pre>",
            "</section>",
        ]
    )
    return "\n".join(bits)


def json_ld(cruise: dict) -> str:
    page = f"https://www.oceandata.org/woce-data/cruise/{cruise['expocode']}/"
    start = cruise.get("start")
    end = cruise.get("end")
    payload = {
        "@context": "https://schema.org",
        "@type": "Dataset",
        "name": f"WOCE cruise {cruise['expocode']}",
        "identifier": page,
        "url": page,
        "isBasedOn": cruise.get("url") or f"https://cchdo.ucsd.edu/cruise/{cruise['expocode']}",
        "description": (
            f"Index record for hydrographic cruise {cruise['expocode']}. "
            "Current files are at CCHDO. The 2002 release is NCEI accession 0000841."
        ),
        "creator": {"@type": "Organization", "name": "CCHDO"},
        "includedInDataCatalog": {
            "@type": "DataCatalog",
            "name": "WOCE cruise index",
            "url": "https://www.oceandata.org/woce-data/",
        },
    }
    if start and end:
        payload["temporalCoverage"] = f"{start}/{end}"
    elif start:
        payload["temporalCoverage"] = start
    if cruise.get("woce_lines"):
        payload["keywords"] = cruise["woce_lines"]
    return json.dumps(payload, ensure_ascii=True, separators=(",", ":"))


def chrome(title: str, description: str, canonical: str, current: str, body: str, extra_head: str = "") -> str:
    nav = []
    for href, label in NAV_ITEMS:
        current_attr = ' aria-current="page"' if href == current else ""
        nav.append(f'        <li><a href="{href}"{current_attr}>{label}</a></li>')
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="description" content="{esc(description)}">
  <meta name="author" content="Doug White">
  <meta name="theme-color" content="#071018">
  <meta name="color-scheme" content="dark">
  <meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'self' https://cdn.jsdelivr.net https://static.cloudflareinsights.com; style-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self' https://cloudflareinsights.com; base-uri 'self'; form-action 'self'; object-src 'none'">
  <title>{esc(title)}</title>
  <link rel="canonical" href="{esc(canonical)}">
  <meta property="og:site_name" content="oceandata.org">
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(description)}">
  <meta property="og:type" content="website">
  <meta property="og:url" content="{esc(canonical)}">
  <meta property="og:image" content="https://www.oceandata.org/og.png">
  <meta property="og:image:alt" content="Dark card with the heading Ocean data, in the open. and the line An independent home for ocean data work.">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta property="og:locale" content="en_US">
  <link rel="icon" href="/favicon.svg" type="image/svg+xml">
  <link rel="preload" href="/fonts/atkinson-400.woff2" as="font" type="font/woff2" crossorigin>
  <link rel="preload" href="/fonts/fraunces-600.woff2" as="font" type="font/woff2" crossorigin>
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css" integrity="sha384-QWTKZyjpPEjISv5WaRU9OFeRpok6YctnYmDr5pNlyT2bRjXh0JMhjY6hW+ALEwIH" crossorigin="anonymous">
  <link rel="stylesheet" href="/css/site.css">
  <link rel="stylesheet" href="/woce-data/woce-data.css">
  {extra_head}
</head>
<body class="site">
  <a class="skip-link" href="#main">Skip to content</a>
  <header class="site-header">
    <nav class="navbar navbar-expand-lg site-nav" aria-label="Primary">
      <div class="container">
        <a class="navbar-brand" href="/index.html">
          <svg class="brand-mark" width="28" height="28" viewBox="0 0 32 32" aria-hidden="true">
            <rect width="32" height="32" rx="7" fill="#102838"/>
            <path d="M3 13c2.6-3.2 4.6-3.2 7.2 0s4.6 3.2 7.2 0 4.6-3.2 7.2 0 3.2 2.2 4.4 2.2" fill="none" stroke="#ffc3b3" stroke-width="1.8" stroke-linecap="round"/>
            <path d="M3 20.5c2.6-3.2 4.6-3.2 7.2 0s4.6 3.2 7.2 0 4.6-3.2 7.2 0 3.2 2.2 4.4 2.2" fill="none" stroke="#9cf6e4" stroke-width="1.8" stroke-linecap="round"/>
          </svg>
          oceandata.org
        </a>
        <button class="navbar-toggler" type="button" data-bs-toggle="collapse" data-bs-target="#nav-menu" aria-controls="nav-menu" aria-expanded="false" aria-label="Menu">
          <span class="navbar-toggler-icon"></span>
        </button>
        <div class="collapse navbar-collapse" id="nav-menu">
          <ul class="navbar-nav ms-lg-auto">
            <li class="nav-item"><a class="nav-link" href="/index.html">Home</a></li>
            <li class="nav-item dropdown">
              <button class="nav-link dropdown-toggle" type="button" id="history-menu" data-bs-toggle="dropdown" aria-expanded="false">History</button>
              <ul class="dropdown-menu dropdown-menu-lg-end" aria-labelledby="history-menu">
                <li><a class="dropdown-item" href="/history.html">History overview</a></li>
                <li><hr class="dropdown-divider"></li>
                <li><a class="dropdown-item" href="/oceanic.html">OCEANIC</a></li>
                <li><a class="dropdown-item" href="/woce.html">WOCE Data Information Unit</a></li>
                <li><a class="dropdown-item" href="/woce-data/">WOCE data</a></li>
                <li><a class="dropdown-item" href="/gosic.html">GOSIC</a></li>
                <li><a class="dropdown-item" href="/ship-schedules.html">Research ship schedules</a></li>
                <li><a class="dropdown-item" href="/unols.html">UNOLS IT</a></li>
                <li><a class="dropdown-item" href="/coare.html">TOGA COARE</a></li>
              </ul>
            </li>
            <li class="nav-item"><a class="nav-link" href="/people.html">People</a></li>
            <li class="nav-item"><a class="nav-link" href="/data.html">Data releases</a></li>
            <li class="nav-item"><a class="nav-link" href="/about.html">About</a></li>
          </ul>
        </div>
      </div>
    </nav>
  </header>
  <nav class="woce-section-nav" aria-label="WOCE data section">
    <div class="container">
      <ul>
{chr(10).join(nav)}
      </ul>
    </div>
  </nav>
  <main id="main" tabindex="-1">
{body}
  </main>
  <footer class="site-footer">
    <div class="container">
      <div class="row gy-3">
        <div class="col-md-7">
          <p class="footer-brand">oceandata.org</p>
          <ul class="footer-links">
            <li><a href="/index.html">Home</a></li>
            <li><a href="/history.html">History</a></li>
            <li><a href="/people.html">People</a></li>
            <li><a href="/data.html">Data releases</a></li>
            <li><a href="/about.html">About</a></li>
          </ul>
          <p>Ocean data work by Doug White of <a href="https://cpu-guru.com" target="_blank" rel="noopener">CPU Guru LLC<span class="visually-hidden"> (opens in a new tab)</span></a>.</p>
        </div>
        <div class="col-md-5">
          <p class="footer-meta"><a href="mailto:info@oceandata.org">info@oceandata.org</a></p>
          <p class="footer-meta"><a href="https://paypal.me/theCPUGuru" target="_blank" rel="noopener">Support this work (PayPal)<span class="visually-hidden"> (opens in a new tab)</span></a></p>
          <p class="footer-meta">Copyright <a href="https://cpu-guru.com" target="_blank" rel="noopener">CPU Guru LLC<span class="visually-hidden"> (opens in a new tab)</span></a> 2026 to 2027</p>
        </div>
      </div>
    </div>
  </footer>
  <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/js/bootstrap.bundle.min.js" integrity="sha384-YvpcrYf0tY3lHB60NNkmXc5s9fDVZLESaAA55NDzOxhy9GkcIdslK1eN7N6jIeHz" crossorigin="anonymous"></script>
  <script src="/js/site.js"></script>
</body>
</html>
"""


def cruise_page(cruise: dict, parameters: dict, corrections: dict, line_slugs: dict) -> str:
    code = cruise["expocode"]
    url = cruise.get("url") or f"https://cchdo.ucsd.edu/cruise/{code}"
    aliases = cruise.get("aliases") or []
    alias_text = ", ".join(f"{item.get('value')} ({item.get('organization') or 'unknown'})" for item in aliases) if aliases else "unknown"
    lines = cruise.get("woce_lines") or []
    if lines:
        line_bits = []
        for label in lines:
            slug = line_slugs[label]
            line_bits.append(f'<a href="/woce-data/line/{esc(slug)}/">{esc(label)}</a>')
        line_html = ", ".join(line_bits)
    else:
        line_html = "unknown"
    bbox = cruise.get("bbox")
    if bbox:
        area = (
            f"west {bbox.get('west')}, south {bbox.get('south')}, "
            f"east {bbox.get('east')}, north {bbox.get('north')}"
        )
        if bbox.get("wrapped"):
            area += ". The recorded box crosses the date line."
    else:
        area = "unknown"
    license_value = cruise.get("license") or "unknown. A missing license is not CC0."
    body = f"""
    <header class="page-mast">
      <div class="container">
        <p class="kicker"><a href="/woce-data/">WOCE data</a></p>
        <h1>Cruise {esc(code)}</h1>
        <p class="lede">Plain cruise record for researchers. Current files are at CCHDO. The 2002 release is at NCEI. Unknown values stay unknown.</p>
        <p class="cruise-actions"><a class="woce-btn woce-btn-primary" href="{esc(url)}" target="_blank" rel="noopener">Open current files at CCHDO<span class="visually-hidden"> (opens in a new tab)</span></a></p>
      </div>
    </header>
    <div class="container section">
      {flags_html(cruise)}
      {date_note_html(cruise)}
      {correction_html(cruise, corrections.get(code))}
      <section class="woce-panel" aria-labelledby="record-title">
        <h2 id="record-title">Cruise record</h2>
        <p>An expocode is a unique code for one cruise or cruise leg. The recorded start date can differ from the date in the code. Help: {ext_link("https://www.bco-dmo.org/parameter/645727", "BCO-DMO expocode note")}.</p>
        <dl class="fact-list">
          <div><dt>Expocode</dt><dd>{esc(code)}</dd></div>
          <div><dt>Aliases</dt><dd>{esc(alias_text)}</dd></div>
          <div><dt>Ship</dt><dd>{vessel_html(cruise)}</dd></div>
          <div><dt>Ship code</dt><dd>{esc(unknown(cruise.get("ship_code")))}</dd></div>
          <div><dt>Country</dt><dd>{esc(unknown(cruise.get("country")))}</dd></div>
          <div><dt>CCHDO listed start</dt><dd>{esc(unknown(cruise.get("start")))}</dd></div>
          <div><dt>CCHDO listed end</dt><dd>{esc(unknown(cruise.get("end")))}</dd></div>
          <div><dt>Chief scientists</dt><dd>{esc(list_text(cruise.get("chief_scientists")))}</dd></div>
          <div><dt>Co-chief scientists</dt><dd>{esc(list_text(cruise.get("co_chief_scientists")))}</dd></div>
          <div><dt>WOCE lines</dt><dd>{line_html}</dd></div>
          <div><dt>Programs</dt><dd>{esc(list_text(cruise.get("programs")))}</dd></div>
          <div><dt>Start port</dt><dd>{esc(unknown(cruise.get("start_port")))}</dd></div>
          <div><dt>End port</dt><dd>{esc(unknown(cruise.get("end_port")))}</dd></div>
          <div><dt>Area</dt><dd>{esc(area)}</dd></div>
          <div><dt>Track points</dt><dd>{esc(unknown(cruise.get("track_points")))}</dd></div>
          <div><dt>DOI</dt><dd>{doi_html(cruise)}</dd></div>
          <div><dt>License</dt><dd>{esc(license_value)}</dd></div>
        </dl>
      </section>
      {current_html(cruise, parameters)}
      {dvd_html(cruise)}
      {cite_html(cruise)}
      <p class="index-foot">{INDEX_NOTE} Source snapshot date {SOURCE_DATE}.</p>
    </div>
"""
    extra = f'<script type="application/ld+json">{json_ld(cruise)}</script>'
    return chrome(
        f"Cruise {code} | oceandata.org",
        f"WOCE cruise {code}: current CCHDO files, 2002 NCEI release, ship, dates, lines, and citation.",
        f"https://www.oceandata.org/woce-data/cruise/{code}/",
        "/woce-data/search/",
        body,
        extra,
    )


def line_intro(label: str) -> str:
    bits = []
    if re.match(r"^[APIS]\d", label):
        bits.append(
            "A, P, I and S lines are one-time survey sections in the Atlantic, Pacific, Indian and Southern Oceans, followed by a number. "
            f"Help: {ext_link('https://www.nodc.noaa.gov/archive/arc0116/0000841/1.1/data/0-data/wocedata_1/whp/onetime.htm', 'WOCE Version 3, one-time index')}."
        )
    if re.match(r"^(AR|PR|IR|SR)", label):
        bits.append(
            "AR, PR, IR and SR lines are repeat sections in the Atlantic, Pacific, Indian and Southern Oceans. "
            f"Help: {ext_link('https://www.nodc.noaa.gov/archive/arc0116/0000841/1.1/data/0-data/wocedata_1/whp/repeat.htm', 'WOCE Version 3, repeat index')}."
        )
    if label.startswith("ISS"):
        bits.append(
            "ISS01, ISS02 and ISS03 are the three areas of the Indian Special Survey, listed with the repeat sections. "
            f"Help: {ext_link('https://www.nodc.noaa.gov/archive/arc0116/0000841/1.1/data/0-data/wocedata_1/whp/repeat.htm', 'WOCE Version 3, repeat index')}."
        )
    if label.startswith("ARS") or label.startswith("PRS"):
        bits.append(
            "ARS and PRS stations are time series stations in the Atlantic and Pacific. In this index, ARS01 is the Bermuda work and PRS02 is the Hawaii Ocean Time-series. "
            f"Help: {ext_link('https://www.nodc.noaa.gov/archive/arc0116/0000841/1.1/data/0-data/wocedata_1/wocedocs/dguide97/data97.pdf', 'WOCE Data Guide 1997')}."
        )
    if "/" in label:
        bits.append("A slash joins lines covered by one cruise. This page lists the exact recorded label.")
    if re.search(r"\d[NSEWC]$", label):
        bits.append("Letters after the number usually mark part of a line, so A16N is the northern part of A16. That reading is inferred from use.")
    if not bits:
        bits.append(
            "Some cruises carry an expedition, project or place name instead of a WOCE line. These names are kept as recorded."
        )
    bits.append(
        "WHP is the WOCE Hydrographic Programme, the part of WOCE that collected CTD profiles and water samples from ships. "
        f"Help: {ext_link('https://www.nodc.noaa.gov/archive/arc0116/0000841/1.1/data/0-data/wocedata_1/diu/whp/index.htm', 'WOCE Version 3, hydrography summary')}."
    )
    return " ".join(bits)


def occupation_table(cruises: list[dict], caption: str, link_vessels: bool = False) -> str:
    rows = []
    for cruise in cruises:
        ship_cell = vessel_html(cruise) if link_vessels else esc(ship_name(cruise) or "unknown")
        rows.append(
            "<tr>"
            f'<td><a href="/woce-data/cruise/{esc(cruise["expocode"])}/">{esc(cruise["expocode"])}</a></td>'
            f"<td>{esc(unknown(cruise.get('start')))}</td>"
            f"<td>{esc(unknown(cruise.get('end')))}</td>"
            f"<td>{ship_cell}</td>"
            f"<td>{esc(list_text(cruise.get('programs')))}</td>"
            "</tr>"
        )
    return (
        '<div class="browse-table-wrap"><table class="results-table">'
        f"<caption>{esc(caption)}</caption>"
        "<thead><tr><th scope=\"col\">Expocode</th><th scope=\"col\">Start</th><th scope=\"col\">End</th>"
        "<th scope=\"col\">Ship</th><th scope=\"col\">Program</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def line_page(label: str, cruises: list[dict], later: list[dict], related: dict, line_slugs: dict) -> str:
    related_labels = related.get("related", {}).get(label) or []
    related_html = ""
    if related_labels:
        links = []
        for other in related_labels:
            if other in line_slugs:
                links.append(f'<a href="/woce-data/line/{esc(line_slugs[other])}/">{esc(other)}</a>')
        if links:
            related_html = (
                "<p>Related line name from the checked table: "
                + ", ".join(links)
                + ". Occupations stay listed under the exact recorded label.</p>"
            )
    later_html = "<p>Later CCHDO cruises on this exact line: none recorded in the later-line list.</p>"
    if later:
        items = []
        for row in later:
            items.append(
                "<li>"
                + ext_link(row["url"], row["expocode"])
                + f" start {esc(unknown(row.get('start')))}"
                + "</li>"
            )
        later_html = (
            "<p>Later programs repeated many of these lines. "
            "These later CCHDO cruises use the same exact line label. They are linked to CCHDO and are not added to the 1,320 cruise search index.</p>"
            f"<ul class=\"later-list\">{''.join(items)}</ul>"
        )
    body = f"""
    <header class="page-mast">
      <div class="container">
        <p class="kicker"><a href="/woce-data/line/">Lines</a></p>
        <h1>Line {esc(label)}</h1>
        <p class="lede">Occupations recorded in this index, in date order. Later cruises on the same exact line are listed separately as CCHDO links.</p>
      </div>
    </header>
    <div class="container section">
      <section class="woce-panel">
        <p>{line_intro(label)}</p>
        {related_html}
      </section>
      <section class="woce-panel" aria-labelledby="occ-title">
        <h2 id="occ-title">Occupations recorded in this index</h2>
        {occupation_table(cruises, f"Indexed cruises with exact line label {label}") if cruises else "<p>No indexed cruise records this exact line label.</p>"}
      </section>
      <section class="woce-panel" aria-labelledby="later-title">
        <h2 id="later-title">Later CCHDO cruises on this exact line</h2>
        {later_html}
      </section>
      <p class="index-foot">{INDEX_NOTE}</p>
    </div>
"""
    slug = line_slugs[label]
    return chrome(
        f"Line {label} | oceandata.org",
        f"WOCE line {label}: occupations recorded in this index, plus later CCHDO cruises on the same exact line.",
        f"https://www.oceandata.org/woce-data/line/{slug}/",
        "/woce-data/line/",
        body,
    )


def indexed_count_text(count: int) -> str:
    return "1 indexed cruise" if count == 1 else f"{count} indexed cruises"


def cruise_count_text(count: int) -> str:
    return "1 cruise" if count == 1 else f"{count} cruises"


def is_other_cchdo_label(label: str, expocodes: set[str]) -> bool:
    return label in expocodes or label == "26AA0009"


def line_index(labels: list[str], counts: dict, line_slugs: dict, expocodes: set[str] | None = None) -> str:
    expocodes = expocodes or set()
    groups = defaultdict(list)
    other = []
    for label in labels:
        if is_other_cchdo_label(label, expocodes):
            other.append(label)
        else:
            groups[label[0].upper() if label else "?"].append(label)
    sections = []
    for key in sorted(groups):
        items = []
        for label in groups[key]:
            items.append(
                f'<li><a href="/woce-data/line/{esc(line_slugs[label])}/">{esc(label)}</a> '
                f"({indexed_count_text(counts.get(label, 0))})</li>"
            )
        sections.append(f"<h2>{esc(key)}</h2><ul class=\"browse-list\">{''.join(items)}</ul>")
    if other:
        items = []
        for label in other:
            items.append(
                f'<li><a href="/woce-data/line/{esc(line_slugs[label])}/">{esc(label)}</a> '
                f"({indexed_count_text(counts.get(label, 0))})</li>"
            )
        sections.append(
            "<h2>Other labels at CCHDO</h2>"
            "<p>CCHDO recorded these labels. I keep them as listed.</p>"
            f"<ul class=\"browse-list\">{''.join(items)}</ul>"
        )
    body = f"""
    <header class="page-mast">
      <div class="container">
        <p class="kicker"><a href="/woce-data/">WOCE data</a></p>
        <h1>WOCE lines</h1>
        <p class="lede">Each recorded line label has a plain page. Related names come from a checked table and are never guessed from spelling.</p>
      </div>
    </header>
    <div class="container section">
      <p>A, P, I and S lines are one-time survey sections. AR, PR, IR and SR lines are repeat sections. Slash labels stay as recorded.</p>
      {''.join(sections)}
      <p class="index-foot">{INDEX_NOTE} {len(labels)} line labels.</p>
    </div>
"""
    return chrome(
        "WOCE lines | oceandata.org",
        "Browse WOCE and successor hydrographic lines recorded in the 1,320 cruise index.",
        "https://www.oceandata.org/woce-data/line/",
        "/woce-data/line/",
        body,
    )


def year_index(years: list[str], counts: dict) -> str:
    items = "".join(
        f'<li><a href="/woce-data/year/{esc(year)}/">{esc(year)}</a> ({cruise_count_text(counts[year])})</li>' for year in years
    )
    body = f"""
    <header class="page-mast">
      <div class="container">
        <p class="kicker"><a href="/woce-data/">WOCE data</a></p>
        <h1>Cruises by start year</h1>
        <p class="lede">Plain lists by CCHDO listed start year.</p>
      </div>
    </header>
    <div class="container section">
      <ul class="browse-list">{items}</ul>
      <p class="index-foot">{INDEX_NOTE}</p>
    </div>
"""
    return chrome(
        "Cruises by year | oceandata.org",
        "Browse the WOCE cruise index by CCHDO listed start year.",
        "https://www.oceandata.org/woce-data/year/",
        "/woce-data/year/",
        body,
    )


def year_page(year: str, cruises: list[dict]) -> str:
    body = f"""
    <header class="page-mast">
      <div class="container">
        <p class="kicker"><a href="/woce-data/year/">Years</a></p>
        <h1>Cruises starting in {esc(year)}</h1>
        <p class="lede">CCHDO listed start year {esc(year)}. Dates are the values recorded in the index.</p>
      </div>
    </header>
    <div class="container section">
      {occupation_table(cruises, f"Indexed cruises with start year {year}")}
      <p class="index-foot">{INDEX_NOTE}</p>
    </div>
"""
    return chrome(
        f"Cruises starting in {year} | oceandata.org",
        f"WOCE and successor cruises with CCHDO listed start year {year}.",
        f"https://www.oceandata.org/woce-data/year/{year}/",
        "/woce-data/year/",
        body,
    )


def ship_index(ships: list[tuple[str, str, int, dict]]) -> str:
    items = []
    for name, slug, count, info in ships:
        vessel = ""
        url = info.get("url") or ""
        if url:
            vessel = " " + ext_link(url, "vessel page")
            label = info.get("probable_ship_label") or ""
            if label:
                vessel += f' <span class="probable-ship">{esc(label)}</span>'
            reason = info.get("probable_ship_reason") or ""
            if reason:
                vessel += f" {esc(reason)}"
        items.append(
            f'<li><a href="/woce-data/ship/{esc(slug)}/">{esc(name)}</a> ({cruise_count_text(count)}){vessel}</li>'
        )
    body = f"""
    <header class="page-mast">
      <div class="container">
        <p class="kicker"><a href="/woce-data/">WOCE data</a></p>
        <h1>Cruises by ship</h1>
        <p class="lede">Plain lists by display ship name. When the index records one vessel match for every cruise under that name, the list links the researchvessels.org vessel page. Probable matches keep the probable ship label. Unlinked names stay plain text.</p>
      </div>
    </header>
    <div class="container section">
      <ul class="browse-list">{''.join(items)}</ul>
      <p class="index-foot">{INDEX_NOTE}</p>
    </div>
"""
    return chrome(
        "Cruises by ship | oceandata.org",
        "Browse the WOCE cruise index by ship name.",
        "https://www.oceandata.org/woce-data/ship/",
        "/woce-data/ship/",
        body,
    )


def ship_page(name: str, slug: str, cruises: list[dict], info: dict, related: dict, ship_slugs: dict) -> str:
    vessel_bits = []
    url = info.get("url") or ""
    if url:
        vessel_html_text = ship_vessel_html(name, info)
        if not vessel_html_text.endswith("."):
            vessel_html_text += "."
        vessel_bits.append(f"<p>Vessel page: {vessel_html_text}</p>")
    elif info.get("urls"):
        vessel_bits.append(
            "<p>This recorded name is linked to more than one vessel, or some cruises have no vessel link. "
            "Each cruise row shows the vessel recorded for that cruise. Unlinked rows stay plain text.</p>"
        )
        for vessel_url in info.get("urls") or []:
            vessel_id = vessel_url.rsplit("/", 1)[-1].removesuffix(".html")
            vessel_bits.append(f"<p>Vessel page: {ext_link(vessel_url, vessel_id)}.</p>")
    else:
        vessel_bits.append("<p>No vessel page is recorded for this name. The ship name stays plain text.</p>")
    see_also = see_also_html(name, related, ship_slugs)
    body = f"""
    <header class="page-mast">
      <div class="container">
        <p class="kicker"><a href="/woce-data/ship/">Ships</a></p>
        <h1>{esc(name)}</h1>
        <p class="lede">Indexed cruises recorded for this ship name. Unknown ship names stay unknown.</p>
      </div>
    </header>
    <div class="container section">
      <section class="woce-panel">
        {''.join(vessel_bits)}
        {see_also}
      </section>
      {occupation_table(cruises, f"Indexed cruises for {name}", link_vessels=True)}
      <p class="index-foot">{INDEX_NOTE}</p>
    </div>
"""
    return chrome(
        f"{name} cruises | oceandata.org",
        f"WOCE and successor cruises recorded for {name}.",
        f"https://www.oceandata.org/woce-data/ship/{slug}/",
        "/woce-data/ship/",
        body,
    )


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def reset_dir(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)


def build() -> dict:
    cruises = load_json(DATA_OUT / "cruises.json")
    parameters = load_json(DATA_OUT / "parameters.json")
    later = load_json(DATA_OUT / "later_line_cruises.json")
    related = load_json(RELATED)
    related_ships = load_json(RELATED_SHIPS)
    corrections = load_corrections()
    if len(cruises) != 1320:
        raise SystemExit("Expected 1320 cruises")

    labels = sorted({label for cruise in cruises for label in (cruise.get("woce_lines") or [])} | set(later))
    line_slugs = {label: line_slug(label) for label in labels}
    if len(set(line_slugs.values())) != len(line_slugs):
        raise SystemExit("Line slug collision")

    reset_dir(CRUISE_DIR)
    reset_dir(LINE_DIR)
    reset_dir(YEAR_DIR)
    reset_dir(SHIP_DIR)

    by_line = defaultdict(list)
    by_year = defaultdict(list)
    by_ship = defaultdict(list)
    for cruise in cruises:
        write(CRUISE_DIR / cruise["expocode"] / "index.html", cruise_page(cruise, parameters, corrections, line_slugs))
        for label in cruise.get("woce_lines") or []:
            by_line[label].append(cruise)
        year = (cruise.get("start") or "unknown")[:4]
        by_year[year].append(cruise)
        name = ship_name(cruise) or "unknown"
        by_ship[name].append(cruise)

    for group in (by_line, by_year, by_ship):
        for key in group:
            group[key].sort(key=lambda row: (row.get("start") or "", row["expocode"]))

    write(
        LINE_DIR / "index.html",
        line_index(
            labels,
            {label: len(by_line[label]) for label in labels},
            line_slugs,
            {cruise["expocode"] for cruise in cruises},
        ),
    )
    for label in labels:
        write(
            LINE_DIR / line_slugs[label] / "index.html",
            line_page(label, by_line[label], later.get(label) or [], related, line_slugs),
        )

    years = sorted(by_year)
    write(YEAR_DIR / "index.html", year_index(years, {year: len(by_year[year]) for year in years}))
    for year in years:
        write(YEAR_DIR / year / "index.html", year_page(year, by_year[year]))

    ship_rows = []
    used_slugs = {}
    ship_slugs = {}
    pending_ships = []
    for name in sorted(by_ship, key=lambda value: value.lower()):
        slug = "unknown" if name == "unknown" else ship_slug(name)
        if slug in used_slugs and used_slugs[slug] != name:
            slug = f"{slug}-{len(used_slugs)}"
        used_slugs[slug] = name
        display = name if name != "unknown" else "unknown"
        ship_slugs[display] = slug
        pending_ships.append((display, slug, by_ship[name]))
    for display, slug, cruises in pending_ships:
        info = ship_link_info(cruises)
        ship_rows.append((display, slug, len(cruises), info))
        write(SHIP_DIR / slug / "index.html", ship_page(display, slug, cruises, info, related_ships, ship_slugs))
    write(SHIP_DIR / "index.html", ship_index(ship_rows))

    files = list(SITE.rglob("*"))
    html_files = [path for path in files if path.is_file()]
    total = sum(path.stat().st_size for path in html_files)
    cruise_bytes = sum(path.stat().st_size for path in CRUISE_DIR.rglob("index.html"))
    report = {
        "cruises": 1320,
        "cruise_pages": len(list(CRUISE_DIR.glob("*/index.html"))),
        "line_pages": len(list(LINE_DIR.glob("*/index.html"))),
        "year_pages": len(list(YEAR_DIR.glob("*/index.html"))),
        "ship_pages": len(list(SHIP_DIR.glob("*/index.html"))),
        "html_files_under_woce_data": len(html_files),
        "woce_data_bytes": total,
        "cruise_pages_bytes": cruise_bytes,
        "line_labels": len(labels),
        "corrections": sorted(corrections),
    }
    (TOOLS / "pages_build_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    report = build()
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
