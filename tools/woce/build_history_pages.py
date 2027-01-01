#!/usr/bin/env python3
"""Generate milestone 4 WOCE history, stream, document, and cite pages."""
from __future__ import annotations

import csv
import hashlib
import html
from pathlib import Path

from woce_common import DATA_OUT, ROOT, TOOLS

SITE = ROOT / "woce-data"
N1 = "https://www.nodc.noaa.gov/archive/arc0116/0000841/1.1/data/0-data/wocedata_1/"
N2 = "https://www.nodc.noaa.gov/archive/arc0116/0000841/1.1/data/0-data/wocedata_2/"
NCEI = "https://www.ncei.noaa.gov/archive/accession/0000841"
NCEI_GDR = "https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.nodc:NODC-WOCE-GDR"
DAC = N1 + "dac_table.htm"
SEARCH_SHA = "71bc15bc58511eaa1e8b61ae505ea5a078245afd9865804daa0b5c9bb56b833a"
SOURCE_DATE = "1 January 2027"

NAV_ITEMS = [
    ("/woce-data/search/", "Find a cruise"),
    ("/woce-data/line/", "Lines"),
    ("/woce-data/streams/", "Data streams"),
    ("/woce-data/documents/", "Documents"),
    ("/woce-data/became/", "What WOCE became"),
    ("/woce.html", "The story"),
    ("/woce-data/about/", "Cite"),
]


def esc(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def ext_link(url: str, label: str) -> str:
    return (
        f'<a href="{esc(url)}" target="_blank" rel="noopener">{esc(label)}'
        f'<span class="visually-hidden"> (opens in a new tab)</span></a>'
    )


def chrome(title: str, description: str, canonical: str, current: str, body: str) -> str:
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
          <p class="footer-meta">Copyright <a href="https://cpu-guru.com" target="_blank" rel="noopener">CPU Guru LLC<span class="visually-hidden"> (opens in a new tab)</span></a> 2026</p>
        </div>
      </div>
    </div>
  </footer>
  <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/js/bootstrap.bundle.min.js" integrity="sha384-YvpcrYf0tY3lHB60NNkmXc5s9fDVZLESaAA55NDzOxhy9GkcIdslK1eN7N6jIeHz" crossorigin="anonymous"></script>
  <script src="/js/site.js"></script>
</body>
</html>
"""


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


STREAMS = [
    {
        "slug": "hydrography",
        "title": "Hydrography",
        "measured": "Full depth CTD profiles and water samples. Version 3 lists temperature, salinity, oxygen, pressure, nutrients and tracers. The summary table counts 38,001 stations plus time series.",
        "center": "The WHP Office and DAC assembled CTD and water sample data. The office was at Woods Hole Oceanographic Institution from 1989 and later at Scripps Institution of Oceanography. The WHP Special Analysis Center at BSH in Germany produced a globally consistent hydrographic data set.",
        "copy_2002": [(N1 + "whp/welcome.htm", "WHP welcome and data organization"), (N1 + "whp/whp_inventory.txt", "2002 DVD hydrography inventory"), (N1 + "diu/whp/index.htm", "DIU hydrography summary")],
        "today": [( "https://cchdo.ucsd.edu/", "CCHDO"), ("https://woceatlas.ucsd.edu/", "WHP atlases")],
        "limits": "This cruise index covers hydrography. Current bottle and CTD files are at CCHDO. The 2002 DVD files are a fixed historical release. Related today does not mean the same data, updated.",
        "cite": "Cite the CCHDO cruise record for current files, and NCEI accession 0000841 for the 2002 release. Follow CCHDO citation guidance.",
        "search": True,
    },
    {
        "slug": "upper-ocean-thermal",
        "title": "Upper ocean thermal",
        "measured": "XBT and other upper ocean temperature profiles. Version 3 lists 914,951 profiles.",
        "center": "The Upper Ocean Thermal DAC was NODC in the USA, MEDS in Canada, and Brest in France. Science quality control was at AOML, Scripps and CSIRO, within GTSPP.",
        "copy_2002": [(N1 + "woce-uot/overview.htm", "Upper Ocean Thermal overview")],
        "today": [("https://www.ncei.noaa.gov/products/global-temperature-and-salinity-profile-programme", "GTSPP at NCEI")],
        "limits": "XBT depths needed fall rate corrections. The cruise search on this site does not search XBT records. Related today does not mean the same data, updated.",
        "cite": "Cite the originators and the Version 3 DVD booklet for the 2002 copy. Cite GTSPP or the current provider for later profiles.",
        "search": False,
    },
    {
        "slug": "profiling-floats",
        "title": "Profiling floats",
        "measured": "Profiling float temperature and salinity. Version 3 lists 31,933 profiles from floats deployed between 1994 and 2001, as available for Version 3.",
        "center": "MEDS in Canada assembled the Version 3 profiling float set. Those data were checked only by the originators.",
        "copy_2002": [(N1 + "pfloat/welcome.htm", "Profiling float data, Version 3.0")],
        "today": [("https://argo.ucsd.edu/", "Argo")],
        "limits": "Originator only checks. Argo is the related float program today. Related today does not mean the same data, updated. This site does not search float records.",
        "cite": "Cite the Version 3 profiling float documentation for the 2002 copy, and Argo for current float data.",
        "search": False,
    },
    {
        "slug": "subsurface-floats",
        "title": "Subsurface floats",
        "measured": "Acoustically and satellite tracked floats, plus historical float data. Version 3 lists 2,526 floats. ALACE floats surfaced about weekly to report position.",
        "center": "The Subsurface Float DAC was at Woods Hole Oceanographic Institution.",
        "copy_2002": [(N1 + "woce-ssf/bigindex.htm", "Subsurface float index on the Version 3 DVD")],
        "today": [("https://argo.ucsd.edu/about/history-of-argo/", "Argo history")],
        "limits": "The Version 3 folder includes historical floats. About 1,000 ALACE type floats were deployed by WOCE, according to Argo's history. Related today does not mean the same data, updated.",
        "cite": "Cite the Version 3 subsurface float documentation for the 2002 copy.",
        "search": False,
    },
    {
        "slug": "drifters",
        "title": "Surface drifters",
        "measured": "Surface velocity and sea surface temperature from the Surface Velocity Programme, shared with TOGA. Version 3 lists 59 basin and year files.",
        "center": "The Surface Drifter DAC was NOAA AOML and MEDS. AOML assembled and quality controlled drifter data. MEDS archived and distributed it.",
        "copy_2002": [(N1 + "svp/welcome.htm", "WOCE Surface Velocity Program Data, Version 3.0")],
        "today": [("https://web.archive.org/web/20261010235745/https://www.aoml.noaa.gov/phod/gdp/", "Global Drifter Program, archived copy, loaded on 1 January 2027")],
        "limits": "The drifter folder covers 1979 to 2000, so it includes older data. The live AOML page returned HTTP 403 to a check on 1 January 2027, so this page cites the Wayback copy. Related today does not mean the same data, updated.",
        "cite": "Cite the Version 3 SVP documentation for the 2002 copy, and the Global Drifter Program for later drifter data.",
        "search": False,
    },
    {
        "slug": "current-meters",
        "title": "Current meters",
        "measured": "Long records of currents, including boundary currents and passages. Version 3 lists 2,243 records. The same table notes 1,965 current meters plus thermistor chain data.",
        "center": "The Current Meter DAC was at Oregon State University. Arrays were named ACM, PCM, ICM and SCM by ocean.",
        "copy_2002": [(N1 + "cmdac/welcome.htm", "Current Meter DAC welcome")],
        "today": [],
        "limits": "This site does not search current meter records. No single successor service is named in the history report used for this rebuild. Related today, where a later holding exists, does not mean the same data, updated.",
        "cite": "Cite the Version 3 current meter documentation and the originators.",
        "search": False,
    },
    {
        "slug": "shipboard-adcp",
        "title": "Shipboard ADCP",
        "measured": "Upper ocean currents measured underway, using GPS navigation. Version 3 lists 552 cruises.",
        "center": "The Shipboard ADCP DAC was the Japan Oceanographic Data Center and the University of Hawaii.",
        "copy_2002": [(N1 + "sadcp/welcome.htm", "Shipboard ADCP welcome")],
        "today": [],
        "limits": "The Version 3 folder includes all available cruises from the Joint Archive for SADCP, not only WOCE cruises. One sampled Version 3 ADCP file had EXPOCODE and WOCE_ID set to none. The history report used for this rebuild does not name one current replacement service. Related today does not mean the same data, updated.",
        "cite": "Cite the Version 3 shipboard ADCP documentation and the originators.",
        "search": False,
    },
    {
        "slug": "surface-meteorology",
        "title": "Surface meteorology and fluxes",
        "measured": "Weather observations on WOCE cruises and gridded flux fields. Version 3 lists 6,479 cruise days of surface meteorology.",
        "center": "The Surface Meteorology DAC and Surface Flux SAC were at COAPS, Florida State University.",
        "copy_2002": [(N1 + "wocemet/welcome.html", "Surface meteorology welcome"), (N1 + "woceflux/welcome.html", "Surface flux welcome")],
        "today": [],
        "limits": "This site does not search meteorology records. The history report does not name one current replacement service. Related today does not mean the same data, updated.",
        "cite": "Cite the Version 3 meteorology and flux documentation and COAPS.",
        "search": False,
    },
    {
        "slug": "sea-level-fast",
        "title": "Sea level, fast delivery",
        "measured": "Near real time tide gauge data supporting altimetry and transport estimates. Version 3 lists 390 stations.",
        "center": "The Sea Level DAC for fast delivery was the University of Hawaii Sea Level Center.",
        "copy_2002": [(N2 + "sl_fast/welcome.htm", "Fast delivery sea level welcome")],
        "today": [("https://uhslc.soest.hawaii.edu/", "University of Hawaii Sea Level Center")],
        "limits": "The fast delivery folder holds 390 stations, while the WOCE fast delivery set was about 125 sites. Sea level data had no restrictions under the WOCE data policy. Related today does not mean the same data, updated.",
        "cite": "Cite the Version 3 fast delivery documentation for the 2002 copy, and UHSLC for later holdings.",
        "search": False,
    },
    {
        "slug": "sea-level-delayed",
        "title": "Sea level, delayed mode",
        "measured": "Quality controlled delayed mode sea level. Version 3 lists 162 stations.",
        "center": "The Sea Level DAC for delayed mode was the British Oceanographic Data Centre.",
        "copy_2002": [(N2 + "slevel_dm/welcome.htm", "Delayed mode sea level welcome")],
        "today": [("https://www.bodc.ac.uk/", "British Oceanographic Data Centre")],
        "limits": "This site does not search sea level records. Related today does not mean the same data, updated.",
        "cite": "Cite the Version 3 delayed mode documentation for the 2002 copy, and BODC for later holdings.",
        "search": False,
    },
    {
        "slug": "bathymetry",
        "title": "Bathymetry",
        "measured": "Along track depth soundings from WOCE cruises. Version 3 lists 85 cruises.",
        "center": "The Bathymetry DAC was NOAA National Geophysical Data Center, with the WOCE Data Information Unit at the University of Delaware. The Version 3 product credits NGDC and the DIU, with help from BODC.",
        "copy_2002": [(N2 + "bathymetry/index.htm", "WOCE bathymetry data set, Version 3.0")],
        "today": [],
        "limits": "Bathymetry was added to the data system later. Credit the DIU together with NGDC and BODC. Related today does not mean the same data, updated.",
        "cite": "Cite NGDC, the WOCE DIU at the University of Delaware, and BODC for the Version 3 bathymetry product.",
        "search": False,
    },
    {
        "slug": "surface-salinity",
        "title": "Surface salinity and temperature",
        "measured": "Underway salinity and temperature from research ships and voluntary observing ships. Version 3 lists about 80 cruises. The NODC mirror said thermosalinographs on about 120 cruises.",
        "center": "The Sea Surface Salinity DAC was IRD and IFREMER in Brest, France.",
        "copy_2002": [(N1 + "sss/data_access.htm", "Sea surface salinity data access")],
        "today": [],
        "limits": "The surface salinity data were only checked by the originators. The two cruise counts disagree, so both figures stay visible. Related today does not mean the same data, updated.",
        "cite": "Cite the Version 3 surface salinity documentation and the originators.",
        "search": False,
    },
    {
        "slug": "satellite-winds",
        "title": "Satellite surface winds",
        "measured": "Surface wind stress from satellite scatterometers. Version 3 lists 890 global weekly 100 km grids.",
        "center": "There were no WOCE satellite DACs. Space agencies and their centers handled satellite data, including CERSAT at IFREMER.",
        "copy_2002": [(N2 + "sat_mwf/", "Satellite wind folder on disc 2")],
        "today": [],
        "limits": "The sat_mwf folder listing on 1 January 2027 showed sat_mwf1 and sat_mwf2, with no welcome page at the folder root. This site does not search satellite records. Related today does not mean the same data, updated.",
        "cite": "Cite the Version 3 satellite wind documentation and the originating space agency centers.",
        "search": False,
    },
    {
        "slug": "satellite-sst",
        "title": "Satellite sea surface temperature",
        "measured": "Sea surface temperature from satellites, including AVHRR. Version 3 lists 1,442 global 5 day 50 km grids.",
        "center": "There were no WOCE satellite DACs. Space agencies and their centers handled satellite data.",
        "copy_2002": [(N2 + "sat_sst/welcome.htm", "Satellite SST welcome")],
        "today": [],
        "limits": "This site does not search satellite records. Related today does not mean the same data, updated.",
        "cite": "Cite the Version 3 satellite SST documentation and the originating centers.",
        "search": False,
    },
    {
        "slug": "satellite-sea-level",
        "title": "Satellite sea level",
        "measured": "Sea surface height from satellite altimetry. Version 3 lists 985 global 10 day 50 km grids. TOPEX/Poseidon flew from August 1992. ERS-1 launched in July 1991.",
        "center": "There were no WOCE satellite DACs. PO.DAAC at JPL and AVISO in France handled altimetry products.",
        "copy_2002": [(N2 + "sat_sl/welcome.htm", "Satellite sea level welcome")],
        "today": [("https://ecco-group.org/", "ECCO")],
        "limits": "TOPEX/Poseidon altimetry continued through later altimeter missions and ocean state estimation. ECCO traces its origins to WOCE. Related today does not mean the same data, updated.",
        "cite": "Cite the Version 3 satellite sea level documentation for the 2002 copy, and the current altimeter or ECCO product you use.",
        "search": False,
    },
]


def stream_page(stream: dict) -> str:
    copies = "".join(f"<li>{ext_link(url, label)}</li>" for url, label in stream["copy_2002"])
    if stream["today"]:
        today = "".join(f"<li>{ext_link(url, label)}</li>" for url, label in stream["today"])
        today_html = f"<ul class=\"browse-list\">{today}</ul>"
    else:
        today_html = "<p>The history report used for this rebuild does not name one current replacement service for this stream. Use the 2002 NOAA copy and the originating center.</p>"
    search_note = (
        '<p>Hydrographic cruises can be found in <a href="/woce-data/search/">the cruise search</a>.</p>'
        if stream["search"]
        else "<p>This site does not search this stream. The page points to the 2002 copy and to related services.</p>"
    )
    body = f"""
    <header class="page-mast">
      <div class="container">
        <p class="kicker"><a href="/woce-data/streams/">Data streams</a></p>
        <h1>{esc(stream["title"])}</h1>
        <p class="lede">What was measured, which center assembled it, the 2002 copy at NOAA, the related service today, known limits, and how to cite it. Related today does not mean the same data, updated.</p>
      </div>
    </header>
    <div class="container section">
      <section class="woce-panel">
        <h2>What was measured</h2>
        <p>{esc(stream["measured"])}</p>
        <p>Holdings counts come from the {ext_link(DAC, "Version 3 summary table")}. Those figures are DVD holdings, not counts of what WOCE itself collected.</p>
      </section>
      <section class="woce-panel">
        <h2>Which center assembled it</h2>
        <p>{esc(stream["center"])}</p>
      </section>
      <section class="woce-panel">
        <h2>The 2002 copy at NOAA</h2>
        <ul class="browse-list">{copies}</ul>
        <p>NCEI accession {ext_link(NCEI, "0000841")} holds the Version 3 DVD contents.</p>
      </section>
      <section class="woce-panel">
        <h2>Related today</h2>
        {today_html}
        <p>Related today does not mean the same data, updated.</p>
      </section>
      <section class="woce-panel">
        <h2>Known limits</h2>
        <p>{esc(stream["limits"])}</p>
        {search_note}
      </section>
      <section class="woce-panel">
        <h2>How to cite it</h2>
        <p>{esc(stream["cite"])}</p>
        <p>See <a href="/woce-data/about/#cite">Cite this index</a> for the cruise index citation. Cite the original data for any measurements you use.</p>
      </section>
      <p class="index-foot">History text follows the WOCE history report. This page works without scripts. Source check date {SOURCE_DATE}.</p>
    </div>
"""
    return chrome(
        f"{stream['title']} | WOCE data streams | oceandata.org",
        f"{stream['title']}: 2002 NOAA copy, related service today, limits, and citation. Related today does not mean the same data, updated.",
        f"https://www.oceandata.org/woce-data/streams/{stream['slug']}/",
        "/woce-data/streams/",
        body,
    )


def streams_index() -> str:
    items = []
    for stream in STREAMS:
        items.append(
            f'<li><a href="/woce-data/streams/{esc(stream["slug"])}/">{esc(stream["title"])}</a></li>'
        )
    body = f"""
    <header class="page-mast">
      <div class="container">
        <p class="kicker"><a href="/woce-data/">WOCE data</a></p>
        <h1>Data streams</h1>
        <p class="lede">WOCE data moved from investigators to Data Assembly Centers, then to users and the archive. Each stream page says what was measured, which center assembled it, where the 2002 copy is, and what related service exists today.</p>
      </div>
    </header>
    <div class="container section">
      <section class="woce-panel">
        <p>Related today does not mean the same data, updated. The cruise search on this site covers hydrography only. Other streams are described here and linked out.</p>
        <p>The {ext_link(DAC, "Version 3 summary table")} lists the DVD holdings. Counts on the stream pages are those DVD holdings.</p>
        <ul class="browse-list">{''.join(items)}</ul>
      </section>
      <p class="index-foot">This page works without scripts. Source check date {SOURCE_DATE}.</p>
    </div>
"""
    return chrome(
        "WOCE data streams | oceandata.org",
        "WOCE data streams: 2002 NOAA copies, assembly centers, and related services today.",
        "https://www.oceandata.org/woce-data/streams/",
        "/woce-data/streams/",
        body,
    )


def became_page() -> str:
    body = """
    <header class="page-mast">
      <div class="container">
        <p class="kicker"><a href="/woce-data/">WOCE data</a></p>
        <h1>What WOCE became</h1>
        <p class="lede">WOCE ended in 2002. Repeat hydrography, floats, drifters, and the hydrographic office continued in later programs. Related today does not mean the same data, updated.</p>
      </div>
    </header>
    <div class="container section">
      <section class="woce-panel" aria-labelledby="diagram-title">
        <h2 id="diagram-title">Succession diagram</h2>
        <ol class="became-flow">
          <li><span>WOCE</span> <span class="became-arrow" aria-hidden="true">to</span> <span>CLIVAR repeat hydrography</span> <span class="became-arrow" aria-hidden="true">to</span> <span>GO-SHIP</span></li>
          <li><span>WOCE floats</span> <span class="became-arrow" aria-hidden="true">to</span> <span>Argo</span></li>
          <li><span>WOCE drifters</span> <span class="became-arrow" aria-hidden="true">to</span> <span>Global Drifter Program</span></li>
          <li><span>WHP Office</span> <span class="became-arrow" aria-hidden="true">to</span> <span>CCHDO</span></li>
        </ol>
      </section>
      <section class="woce-panel" aria-labelledby="list-title">
        <h2 id="list-title">The same succession as a list</h2>
        <ul class="browse-list">
          <li>WOCE repeat hydrography continued as CLIVAR repeat hydrography, then GO-SHIP. The GO-SHIP panel was formed in 2007 by CLIVAR and IOCCP. <a href="https://go-ship.org/About.html" target="_blank" rel="noopener">About GO-SHIP<span class="visually-hidden"> (opens in a new tab)</span></a></li>
          <li>Profiling ALACE and PALACE floats led to Argo, proposed in 1998 and endorsed by GODAE and CLIVAR. <a href="https://argo.ucsd.edu/about/history-of-argo/" target="_blank" rel="noopener">Argo history<span class="visually-hidden"> (opens in a new tab)</span></a></li>
          <li>Surface Velocity Programme drifters continued in the Global Drifter Program at NOAA AOML. The live AOML page returned HTTP 403 on 1 January 2027, so this page uses the <a href="https://web.archive.org/web/20261010235745/https://www.aoml.noaa.gov/phod/gdp/" target="_blank" rel="noopener">archived copy, loaded on 1 January 2027<span class="visually-hidden"> (opens in a new tab)</span></a>.</li>
          <li>After WOCE, the WHP Office became the CLIVAR and Carbon Hydrographic Data Office. A 2005 CLIVAR panel report records that succession. <a href="https://cchdo.ucsd.edu/" target="_blank" rel="noopener">CCHDO<span class="visually-hidden"> (opens in a new tab)</span></a></li>
        </ul>
        <p>CLIVAR started in 1995 and overlapped WOCE. <a href="https://www.clivar.org/" target="_blank" rel="noopener">CLIVAR<span class="visually-hidden"> (opens in a new tab)</span></a></p>
        <p>The existing history page remains the story of the Data Information Unit: <a href="/woce.html">The WOCE story</a>.</p>
      </section>
      <p class="index-foot">This page works without scripts. History text follows the WOCE history report.</p>
    </div>
"""
    return chrome(
        "What WOCE became | oceandata.org",
        "WOCE to CLIVAR and GO-SHIP, floats to Argo, drifters to the Global Drifter Program, and the WHP Office to CCHDO.",
        "https://www.oceandata.org/woce-data/became/",
        "/woce-data/became/",
        body,
    )


def wist_page() -> str:
    body = """
    <header class="page-mast">
      <div class="container">
        <p class="kicker"><a href="/woce-data/">WOCE data</a></p>
        <h1>WIST, the WOCE Inventory Search Tool</h1>
        <p class="lede">WIST was the Java search tool prepared for the OCEANIC and DIU final data release. The DVD help titles it the WOCE Integrated Search Tool. A September 2002 message expands WIST as the WOCE Inventory Search Tool.</p>
      </div>
    </header>
    <div class="container section">
      <section class="woce-panel" aria-labelledby="credit-title">
        <h2 id="credit-title">Poster credit and roles</h2>
        <p>The November 2002 DIU poster credits four authors: Katherine A Bouton, James Crease, Ferris Webster and Douglas White.</p>
        <p>Katherine A Bouton, James Crease and Ferris Webster were involved in the Version 3 search tool work with me. I designed and developed WIST and its backend. An undergraduate intern, Patrick Conlon, completed assigned implementation tasks, mainly wiring in the searches. On February 12, 2001, I asked Conlon whether he was interested in helping with Java query routines for the various WOCE datasets for the Version 3 discs, and Conlon accepted. On January 7, 2002, I wrote that Conlon would work full time on the Java search engine before the March meeting.</p>
        <p>The original About box is left out of this site.</p>
      </section>
      <section class="woce-panel" aria-labelledby="what-title">
        <h2 id="what-title">What WIST did</h2>
        <p>I designed and developed WIST and its backend. Its purpose was to return the full path names of netCDF files that met the search criteria, so that analysis programs could pull those files from the DVDs, with links to online copies on DODS servers. Searches could use oceanographic parameters, measurement type, dates, depth, and a geographic box entered as coordinates or drawn on a map. WIST required at least one parameter. It offered salinity, temperature, velocity, sea level, wind and bathymetry. It had one hydrography source for salinity and could not separate bottle from CTD. It had no line filter. A DVD help page listed expocodes by WOCE line.</p>
        <p>Development ran mainly from 2001 through September 2002. On September 11, 2002, I wrote that NODC had moved the WIST deadline to September 23, and that September 20 should be Conlon's last day with the DIU. WIST was delivered on the Version 3 DVDs. On November 26, 2002, James Crease wrote that, after the work of getting WIST onto the DVD, it had run without crashes when demonstrated at the WOCE Conference.</p>
        <p>The DVD help is still in the NOAA archive: <a href="https://www.nodc.noaa.gov/archive/arc0116/0000841/1.1/data/0-data/wocedata_1/utils/search_tool/index.htm" target="_blank" rel="noopener">WOCE Integrated Search Tool<span class="visually-hidden"> (opens in a new tab)</span></a>. This site does not run or redistribute the old WIST program. The summer 2002 redesign drafts are hosted on <a href="/woce-data/documents/#host-title">the documents page</a>.</p>
      </section>
      <section class="woce-panel provenance-box" aria-labelledby="poster-title">
        <h2 id="poster-title">November 2002 DIU poster</h2>
        <p>I host this poster as a historical record. The source file was <code>Final WOCE Conference.ppt</code>, dated November 13, 2002. The hosted copy is a two page PDF plus page images.</p>
        <dl class="fact-list">
          <div><dt>Who made it</dt><dd>Katherine Bouton, James Crease, Ferris Webster, and Doug White, for the WOCE Data Information Unit</dd></div>
          <div><dt>When</dt><dd>November 13, 2002</dd></div>
          <div><dt>For what</dt><dd>A DIU poster for the final WOCE conference, including the WIST description</dd></div>
          <div><dt>Why it is hosted</dt><dd>Hosted as a historical record</dd></div>
        </dl>
        <p>Credit the WOCE Data Information Unit and the University of Delaware. Hosted as a historical record.</p>
        <p>Page 1 describes the DIU as the central hub for information about the WOCE distributed data system, with data tracking, OCEANIC, and examples for subsurface floats and Atlantic hydrography. Page 2 describes WIST, the WOCE Inventory Search Tool, including search by location, parameter, and time.</p>
        <p><a href="/woce-data/documents/files/poster/diu-poster-2002-11.pdf">Open the poster PDF</a></p>
        <figure class="hosted-figure">
          <img src="/woce-data/documents/files/poster/diu-poster-2002-11-page-1.png" alt="November 2002 DIU poster, page 1, The WOCE Data Information Unit">
          <figcaption>Poster page 1. Hosted as a historical record.</figcaption>
        </figure>
        <figure class="hosted-figure">
          <img src="/woce-data/documents/files/poster/diu-poster-2002-11-page-2.png" alt="November 2002 DIU poster, page 2, describing WIST">
          <figcaption>Poster page 2. Hosted as a historical record.</figcaption>
        </figure>
      </section>
      <section class="woce-panel" aria-labelledby="held-title">
        <h2 id="held-title">Items held, not published</h2>
        <ul class="browse-list">
          <li>WIST 2.0 screenshot, <code>GUI2.TIF</code>: held. The 1 January 2027 hosting decision covers the poster and the summer 2002 redesign drafts.</li>
          <li>Beta install notes, <code>install_parameter_tool.htm</code>: held for the same reason.</li>
          <li>HSQLDB inventory export, <code>woce_trans.script</code>: used as a pipeline reference only. Not published as a database.</li>
        </ul>
      </section>
      <p class="index-foot">This page works without scripts. Sources: the WOCE history report, Doug White's account of 31 December 2026, and the Version 3 DVD help in the NOAA archive. The OCEANIC mail archive is private and is not linked.</p>
    </div>
"""
    return chrome(
        "WIST, the WOCE Inventory Search Tool | oceandata.org",
        "History of WIST, with the November 2002 poster credit and roles in text.",
        "https://www.oceandata.org/woce-data/wist/",
        "/woce-data/documents/",
        body,
    )


DOCS = [
    ("Scientific Plan for the World Ocean Circulation Experiment, WCRP Publications Series No. 6", "July 1986", "WOCE / WCRP", "WOCE program document. NOAA hosting does not grant a reuse license.", N1 + "wocedocs/sciplan/sciplan.pdf", "living copy"),
    ("WOCE Implementation Plan, Volume I, Detailed Requirements, WCRP-11", "July 1988", "WOCE / WCRP", "WOCE program document. NOAA hosting does not grant a reuse license.", N1 + "wocedocs/impplan/vol1.pdf", "living copy"),
    ("WOCE Implementation Plan, Volume II, Scientific Background, WCRP-12", "July 1988", "WOCE / WCRP", "WOCE program document. NOAA hosting does not grant a reuse license.", N1 + "wocedocs/impplan/vol2.pdf", "living copy"),
    ("Thompson, Crease and Gould, The Origins, Development and Conduct of WOCE, chapter 1.3", "2001", "Ocean Circulation and Climate, on the Version 3 DVDs", "Book chapter reproduced on the DVDs. Link to NOAA.", N1 + "wocedocs/wocebook/Chapter_1.3.pdf", "living copy"),
    ("Ocean Circulation and Climate, WOCE brochure, WOCE Report No. 154/97", "August 1997", "WOCE International Project Office", "WOCE program document. NOAA hosting does not grant a reuse license.", N1 + "wocedocs/brochure97.pdf", "living copy"),
    ("WOCE Data Guide 1997, WOCE Report No. 150/97", "March 1997", "WOCE", "WOCE program document. NOAA hosting does not grant a reuse license.", N1 + "wocedocs/dguide97/data97.pdf", "living copy"),
    ("WOCE Global Data Version 3.0 DVD booklet, WOCE Report No. 180/02", "2002", "WOCE Data Products Committee", "WOCE program document. NOAA hosting does not grant a reuse license.", N1 + "dvd_booklet.pdf", "living copy"),
    ("The WOCE Data System", "2002 DVD edition", "WOCE", "DVD page. Link to NOAA.", N1 + "data_system.htm", "living copy"),
    ("WOCE Data Policy and Practices, revision November 1995", "November 1995", "WOCE", "WOCE program document. Link to NOAA.", N1 + "wocedocs/datapol.htm", "living copy"),
    ("History of the WOCE Global Data Resource", "2002 DVD edition", "WOCE Data Products Committee", "DVD page. Link to NOAA.", N1 + "history.htm", "living copy"),
    ("Summary Table of the WOCE Global Resource 3.0", "2002 DVD edition", "WOCE", "DVD page. Link to NOAA.", DAC, "living copy"),
    ("WOCE Data Information Unit, data tracking and directories", "2002 DVD edition", "DIU, University of Delaware", "Credit the DIU and University of Delaware. Link to NOAA.", N2 + "diu/wdiu.htm", "living copy"),
    ("DIU summary of the Hydrographic Programme", "2002 DVD edition", "DIU, University of Delaware", "Credit the DIU and University of Delaware. Link to NOAA.", N1 + "diu/whp/index.htm", "living copy"),
    ("WHP welcome and data organization", "2002 DVD edition", "WHP Office", "DVD page. Link to NOAA.", N1 + "whp/welcome.htm", "living copy"),
    ("WOCE Integrated Search Tool help", "2002 DVD edition", "DIU / Version 3 discs", "DVD help. This site does not host the WIST program.", N1 + "utils/search_tool/index.htm", "living copy"),
    ("WOCE and Beyond conference program", "November 2002", "WOCE conference", "Conference pages in the NOAA archive.", "https://www.nodc.noaa.gov/archive/arc0116/0000841/1.1/data/0-data/WOCE_conf_2002Nov/agenda.htm", "living copy"),
    ("WOCE bathymetry data set, Version 3.0", "2002 DVD edition", "NGDC and the WOCE DIU, with BODC", "Credit NGDC, the DIU, University of Delaware, and BODC.", N2 + "bathymetry/index.htm", "living copy"),
    ("International WOCE Publications list", "2002 DVD edition", "WOCE International Project Office", "DVD page. Link to NOAA.", N1 + "wocedocs/ipo_pubs.htm", "living copy"),
    ("WOCE AIMS strategy, executive summary", "AIMS phase", "WOCE", "DVD page. Link to NOAA.", N1 + "wocedocs/aims/aims1.htm", "living copy"),
    ("WCRP Joint Scientific Committee, 23rd session report", "2002", "WCRP", "WCRP document. Link to the living copy.", "https://www.wcrp-climate.org/documents/jsc23report.pdf", "living copy"),
    ("U.S. WOCE home page", "updated 14 August 1996", "U.S. WOCE, UC San Diego", "Living copy at UC San Diego.", "https://sam.ucsd.edu/WOCE/uswoce.html", "living copy"),
    ("CLIVAR Southern Ocean panel report, ICPO publication 98", "2005", "CLIVAR", "CLIVAR document. Link rather than copy.", "https://www.clivar.org/sites/default/files/documents/icpo_pub_98.pdf", "living copy"),
    ("WOCE and the Data Information Unit", "site history page", "oceandata.org", "Page already on this site.", "https://www.oceandata.org/woce.html", "living copy"),
    ("GOSIC history", "site history page", "oceandata.org", "Page already on this site.", "https://www.oceandata.org/gosic.html", "living copy"),
]

LOST_CSV = TOOLS / "lost_documents_catalog.csv"
CHECKED_LABEL = "Archived copy, checked January 1, 2027"
ITEM5_URL = "https://web.archive.org/web/19980208202828/http://www.soc.soton.ac.uk/OTHERS/woceipo/wconf/abstracts.html"


def lost_origin(url: str) -> str:
    if "diu.cms.udel.edu" in url or "wocediu.org" in url:
        return "DIU or OCEANIC, University of Delaware"
    if "woce.nodc.noaa.gov" in url:
        return "NODC mirror of the DIU site"
    if "soton.ac.uk" in url:
        return "WOCE International Project Office, Southampton"
    if "tamu.edu" in url:
        return "U.S. WOCE, Texas A&M University"
    return "Original WOCE site"


def lost_rows() -> str:
    rows = []
    with LOST_CSV.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            item = row["item"].strip()
            if item == "31":
                continue
            title = row["title"].strip()
            url = row["wayback_url"].strip()
            note = row["what_the_capture_shows"].strip()
            origin = lost_origin(url)
            rights = "Link out to the Wayback capture. Do not rehost. Credit the origin named here."
            if item == "28":
                rights = "Not linked. No usable archived copy. Credit the origin named here."
            if item == "5":
                url = ITEM5_URL
                note = "Best capture is the redirected 19980208 URL. " + note
            if item == "4":
                note = "tar.gz download. Linked here and not unpacked or committed. " + note
            if item == "9":
                note = "Original site error: the archived page is titled Bathymetry Updates, but its content is about drifters. " + note
            if item == "28":
                title_html = esc(title)
                kind = "no usable archived copy"
                note = "The capture is an archived 404. It is not linked as a working capture."
                rows.append(
                    "<tr>"
                    f'<td data-label="Item">{esc(item)}</td>'
                    f'<td data-label="Title">{title_html}</td>'
                    f'<td data-label="Origin">{esc(origin)}</td>'
                    f'<td data-label="Rights">{esc(rights)}</td>'
                    f'<td data-label="Copy">{esc(kind)}</td>'
                    f'<td data-label="Note">{esc(note)}</td>'
                    "</tr>"
                )
                continue
            rows.append(
                "<tr>"
                f'<td data-label="Item">{esc(item)}</td>'
                f'<td data-label="Title">{ext_link(url, title)}</td>'
                f'<td data-label="Origin">{esc(origin)}</td>'
                f'<td data-label="Rights">{esc(rights)}</td>'
                f'<td data-label="Copy">{esc(CHECKED_LABEL)}</td>'
                f'<td data-label="Note">{esc(note)}</td>'
                "</tr>"
            )
    return "".join(rows)


def documents_page() -> str:
    rows = []
    for title, date, origin, rights, url, kind in DOCS:
        local = url.startswith("https://www.oceandata.org/")
        link = f'<a href="{esc(url)}">{esc(title)}</a>' if local else ext_link(url, title)
        rows.append(
            "<tr>"
            f'<td data-label="Title">{link}</td>'
            f'<td data-label="Date">{esc(date)}</td>'
            f'<td data-label="Origin">{esc(origin)}</td>'
            f'<td data-label="Rights">{esc(rights)}</td>'
            f'<td data-label="Copy">{esc(kind)}</td>'
            "</tr>"
        )
    body = f"""
    <header class="page-mast">
      <div class="container">
        <p class="kicker"><a href="/woce-data/">WOCE data</a></p>
        <h1>Documents archive</h1>
        <p class="lede">A catalog of WOCE documents: title, date, origin, rights, and whether the link goes to a living copy, a web archive copy, or a copy kept here. Copies are kept only for otherwise lost items.</p>
      </div>
    </header>
    <div class="container section">
      <section class="woce-panel">
        <p>This table lists living copies from the NOAA Version 3 archive, the history report, and pages already on this site. The November 2002 poster and the summer 2002 redesign drafts are hosted below as historical records. NOAA hosting does not grant a reuse license. Credit the DIU and University of Delaware for DIU pages.</p>
        <div class="browse-table-wrap">
          <table class="results-table doc-table">
            <caption>WOCE documents cataloged from sourced records</caption>
            <thead>
              <tr>
                <th scope="col">Title</th>
                <th scope="col">Date</th>
                <th scope="col">Origin</th>
                <th scope="col">Rights</th>
                <th scope="col">Copy</th>
              </tr>
            </thead>
            <tbody>
              {''.join(rows)}
            </tbody>
          </table>
        </div>
      </section>
      <section class="woce-panel" aria-labelledby="lost-title">
        <h2 id="lost-title">Otherwise lost documents</h2>
        <p>These Wayback captures were checked in a real browser on January 1, 2027. Working captures are labeled Archived copy, checked January 1, 2027. Item 28, WOCE committees, is an archived 404 and is listed as no usable archived copy. These captures are linked, not rehosted.</p>
        <div class="browse-table-wrap">
          <table class="results-table doc-table">
            <caption>Lost WOCE documents linked to checked Wayback captures</caption>
            <thead>
              <tr>
                <th scope="col">Item</th>
                <th scope="col">Title</th>
                <th scope="col">Origin</th>
                <th scope="col">Rights</th>
                <th scope="col">Copy</th>
                <th scope="col">Note</th>
              </tr>
            </thead>
            <tbody>
              {lost_rows()}
            </tbody>
          </table>
        </div>
      </section>
      <section class="woce-panel provenance-box" aria-labelledby="host-title">
        <h2 id="host-title">Hosted historical records</h2>
        <article>
          <h3>November 2002 DIU poster</h3>
          <p>I host this poster as a historical record. Source file: <code>Final WOCE Conference.ppt</code>, dated November 13, 2002.</p>
          <p>Who made it: Katherine Bouton, James Crease, Ferris Webster, and Doug White, for the WOCE Data Information Unit. When: November 13, 2002. For what: a DIU poster for the final WOCE conference. Hosted as a historical record. Credit the WOCE DIU and the University of Delaware.</p>
          <p><a href="/woce-data/documents/files/poster/diu-poster-2002-11.pdf">Poster PDF</a>, <a href="/woce-data/documents/files/poster/diu-poster-2002-11-page-1.png">page 1 image</a>, <a href="/woce-data/documents/files/poster/diu-poster-2002-11-page-2.png">page 2 image</a>. The WIST page also shows the poster.</p>
          <figure class="hosted-figure">
            <img src="/woce-data/documents/files/poster/diu-poster-2002-11-page-1.png" alt="November 2002 DIU poster, page 1">
            <figcaption>Poster page 1. Hosted as a historical record.</figcaption>
          </figure>
        </article>
        <article>
          <h3>Summer 2002 redesign drafts</h3>
          <p>I host these redesign drafts as a historical record. They were never published. The contact pages <code>about2.htm</code> and <code>offices2.htm</code> were left out. This site does not create a <code>woce/</code> folder, because <code>/woce</code> already serves the history page.</p>
          <p>Who made it: the WOCE Data Information Unit at the University of Delaware. When: summer 2002. For what: a planned redesign of the DIU site. Hosted as a historical record. Credit the WOCE DIU and the University of Delaware.</p>
          <p>The home page photo is credited on the redesign page to the NOAA Corps Collection (Commander John Bortniak).</p>
          <p><a href="/woce-data/documents/files/redesign-2002/redesign-2002-drafts.pdf">Redesign drafts PDF</a></p>
          <ul class="browse-list">
            <li><a href="/woce-data/documents/files/redesign-2002/redesign-2002-01-home.png">Home</a></li>
            <li><a href="/woce-data/documents/files/redesign-2002/redesign-2002-02-about-woce.png">About WOCE</a></li>
            <li><a href="/woce-data/documents/files/redesign-2002/redesign-2002-03-data-summaries.png">Data Summaries</a></li>
            <li><a href="/woce-data/documents/files/redesign-2002/redesign-2002-04-documents.png">Documents</a></li>
            <li><a href="/woce-data/documents/files/redesign-2002/redesign-2002-05-models.png">Models</a></li>
            <li><a href="/woce-data/documents/files/redesign-2002/redesign-2002-06-results.png">Results</a></li>
            <li><a href="/woce-data/documents/files/redesign-2002/redesign-2002-07-offices.png">Offices</a></li>
            <li><a href="/woce-data/documents/files/redesign-2002/redesign-2002-08-whos-who.png">Who's Who</a></li>
            <li><a href="/woce-data/documents/files/redesign-2002/redesign-2002-09-software.png">Software</a></li>
          </ul>
          <figure class="hosted-figure">
            <img src="/woce-data/documents/files/redesign-2002/redesign-2002-01-home.png" alt="Summer 2002 DIU redesign draft of the home page">
            <figcaption>Home page draft. Photo courtesy of NOAA Corps Collection (Commander John Bortniak). Hosted as a historical record.</figcaption>
          </figure>
        </article>
      </section>
      <section class="woce-panel">
        <h2>Held, not published</h2>
        <ul class="browse-list">
          <li>WIST 2.0 screenshot, <code>GUI2.TIF</code></li>
          <li>Beta install notes, <code>install_parameter_tool.htm</code></li>
          <li>HSQLDB inventory export, <code>woce_trans.script</code></li>
          <li>Spring 2002 Version 3 working copy, <code>diudvd.zip</code></li>
          <li>Float position maps</li>
          <li>OCEANIC splash image</li>
        </ul>
        <p>See also <a href="/woce-data/wist/">the WIST page</a>.</p>
      </section>
      <p class="index-foot">This page works without scripts. Living NOAA and successor links were checked on {SOURCE_DATE}.</p>
    </div>
"""
    return chrome(
        "WOCE documents archive | oceandata.org",
        "Catalog of WOCE documents with living copies, archive copies, and hosted historical records.",
        "https://www.oceandata.org/woce-data/documents/",
        "/woce-data/documents/",
        body,
    )


def about_page() -> str:
    body = f"""
    <header class="page-mast">
      <div class="container">
        <p class="kicker"><a href="/woce-data/">WOCE data</a></p>
        <h1>About this WOCE cruise index</h1>
        <p class="lede">Coverage, method, index version, corrections, and how to cite. Doug White, CPU Guru LLC.</p>
      </div>
    </header>
    <div class="container section">
      <section class="woce-panel" aria-labelledby="coverage-title">
        <h2 id="coverage-title">Coverage</h2>
        <p>The index holds 1,320 hydrographic cruises from the 1 January 2027 CCHDO snapshot. 1,146 started from 1990 through 2002, including Bermuda and Hawaii time series. 174 later cruises are tagged GO-SHIP, GO-SHIP associated, or CLIVAR, or belong to a collection group whose name contains Repeat. 48 CCHDO cruises with no start date were left out.</p>
        <ul class="browse-list">
          <li>1,210 cruises have tracks. 110 have no positions.</li>
          <li>1,005 cruises have aliases. 180 have DOIs. 14 have ports. 9 have a license value.</li>
          <li>289 cruises have 2002 DVD hydrography details.</li>
          <li>363 cruises have no ship name.</li>
          <li>Unknown stays unknown. A missing license is not CC0.</li>
        </ul>
        <p>This index does not search mooring, float, drifter, sea level or satellite records. Those streams are described on the <a href="/woce-data/streams/">data streams</a> pages.</p>
      </section>
      <section class="woce-panel" aria-labelledby="method-title">
        <h2 id="method-title">Method</h2>
        <p>I built this cruise index so a researcher can find a WOCE or successor hydrographic cruise and then open the current files at CCHDO or the 2002 release at NCEI. I started from the CCHDO cruise list retrieved on 1 January 2027. I kept the 1,320 cruise set described above.</p>
        <p>I read each selected public CCHDO cruise page, no faster than one page per second, and I stored current bottle and CTD parameters from those pages. I matched 2002 hydrography details from the NOAA DVD inventory. I did not build 2002 links from line names. Pressure stays pressure in dbar. I did not convert pressure to depth.</p>
        <p>CCHDO listed dates stay in the index. Six verified date corrections are shown beside the listed values on the cruise pages. Those corrections were reported to CCHDO on 1 January 2027. Related line names come from a checked table. Only SR1B and SR01B are linked as a checked spelling pair.</p>
        <p>I designed and developed WIST and its backend for the Version 3 DVDs. This search is a separate tool. It is not the old WIST program. I do not run or redistribute WIST on this site.</p>
        <p>The cruise records release on this site follows a version, date and checksum pattern. This index uses the same pattern. No DOI is minted for the index in this release.</p>
      </section>
      <section class="woce-panel" aria-labelledby="version-title">
        <h2 id="version-title">Index version</h2>
        <dl class="fact-list">
          <div><dt>Version</dt><dd>1.0.0</dd></div>
          <div><dt>Source snapshot date</dt><dd>1 January 2027</dd></div>
          <div><dt>search.json SHA-256</dt><dd><code>{SEARCH_SHA}</code></dd></div>
          <div><dt>Cruise count</dt><dd>1,320</dd></div>
        </dl>
        <p>Refresh cadence planned for this index is twice a year by hand. A failed fetch is reported and is not replaced with old data presented as current.</p>
      </section>
      <section class="woce-panel" id="cite" aria-labelledby="cite-title">
        <h2 id="cite-title">Cite this version</h2>
        <p>Cite this index for the cruise list and the pages on this site. Cite the original records for any measurements you use. Current cruise files: <a href="https://cchdo.ucsd.edu/citation" target="_blank" rel="noopener">CCHDO citation guidance<span class="visually-hidden"> (opens in a new tab)</span></a>. The 2002 release: NCEI accession 0000841.</p>
        <h3>APA</h3>
        <pre class="cite-box">White, D. (2027, January 1). WOCE cruise index (Version 1.0.0) [Data set]. CPU Guru LLC. https://www.oceandata.org/woce-data/about/</pre>
        <h3>BibTeX</h3>
        <pre class="cite-box">@misc{{white_woce_index_v1,
  author = {{White, Doug}},
  title = {{WOCE cruise index}},
  publisher = {{CPU Guru LLC}},
  year = {{2027}},
  version = {{1.0.0}},
  howpublished = {{Data set}},
  url = {{https://www.oceandata.org/woce-data/about/}}
}}</pre>
        <h3>CFF</h3>
        <pre class="cite-box">cff-version: 1.2.0
message: "Please cite this index version and the original cruise records you use."
type: dataset
title: "WOCE cruise index"
authors:
  - family-names: "White"
    given-names: "Doug"
    affiliation: "CPU Guru LLC"
version: "1.0.0"
date-released: "2027-01-01"
url: "https://www.oceandata.org/woce-data/about/"
abstract: "Index of 1,320 WOCE and successor hydrographic cruises. Current files are at CCHDO. The 2002 release is NCEI accession 0000841."
</pre>
      </section>
      <p class="index-foot">This page works without scripts. Index of 1,320 cruises. Source snapshot date {SOURCE_DATE}.</p>
    </div>
"""
    return chrome(
        "About and cite the WOCE cruise index | oceandata.org",
        "Coverage, method, version, and citation for the WOCE cruise index on oceandata.org.",
        "https://www.oceandata.org/woce-data/about/",
        "/woce-data/about/",
        body,
    )


def patch_nav(path: Path, current: str | None) -> None:
    text = path.read_text(encoding="utf-8")
    start = text.find('<nav class="woce-section-nav"')
    end = text.find("</nav>", start)
    if start < 0 or end < 0:
        raise SystemExit(f"Section nav missing in {path}")
    items = []
    for href, label in [
        ("/woce-data/search/", "Find a cruise"),
        ("/woce-data/line/", "Lines"),
        ("/woce-data/year/", "Years"),
        ("/woce-data/ship/", "Ships"),
        ("/woce-data/streams/", "Data streams"),
        ("/woce-data/documents/", "Documents"),
        ("/woce-data/became/", "What WOCE became"),
        ("/woce.html", "The WOCE story"),
        ("/woce-data/about/", "Cite"),
    ]:
        current_attr = ' aria-current="page"' if current and href == current else ""
        items.append(f'        <li><a href="{href}"{current_attr}>{label}</a></li>')
    new_nav = (
        '<nav class="woce-section-nav" aria-label="WOCE data section">\n'
        '    <div class="container">\n'
        "      <ul>\n"
        + "\n".join(items)
        + "\n      </ul>\n"
        "    </div>\n"
        "  </nav>"
    )
    text = text[:start] + new_nav + text[end + len("</nav>") :]
    path.write_text(text, encoding="utf-8", newline="\n")


def patch_landing() -> None:
    path = SITE / "index.html"
    patch_nav(path, None)
    text = path.read_text(encoding="utf-8")
    old = "Each cruise and line has a plain page. Data streams, documents, and the about and cite pages are later milestones."
    new = (
        'Each cruise and line has a plain page. See <a href="/woce-data/streams/">data streams</a>, '
        '<a href="/woce-data/became/">what WOCE became</a>, <a href="/woce-data/documents/">documents</a>, '
        '<a href="/woce-data/wist/">WIST</a>, and <a href="/woce-data/about/">cite this index</a>.'
    )
    if old in text:
        text = text.replace(old, new)
    elif new not in text:
        raise SystemExit("Landing milestone sentence not found")
    path.write_text(text, encoding="utf-8", newline="\n")


def main() -> None:
    digest = hashlib.sha256((DATA_OUT / "search.json").read_bytes()).hexdigest()
    if digest != SEARCH_SHA:
        raise SystemExit(f"search.json SHA-256 changed: {digest}")
    write(SITE / "streams" / "index.html", streams_index())
    for stream in STREAMS:
        write(SITE / "streams" / stream["slug"] / "index.html", stream_page(stream))
    write(SITE / "became" / "index.html", became_page())
    write(SITE / "wist" / "index.html", wist_page())
    write(SITE / "documents" / "index.html", documents_page())
    write(SITE / "about" / "index.html", about_page())
    patch_landing()
    patch_nav(SITE / "search" / "index.html", "/woce-data/search/")
    print("wrote milestone 4 pages")


if __name__ == "__main__":
    main()
