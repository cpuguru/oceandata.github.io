# WOCE cruise index pipeline

Milestone 1 of the WOCE rebuild. This folder builds a cruise index from saved
source snapshots. Nothing on the public site links to the generated files yet.

Do not create a `woce/` folder. On the live site, `/woce` already serves
`woce.html`.

## Rebuild from saved snapshots

The committed files in `tools/woce/snapshots/` are the CCHDO cruise list,
robots.txt, NOAA inventory, and `cruise_pages.sha256.json`. The 1,320 CCHDO
cruise page copies are kept privately and are not stored in this repository.

Point the build at those page copies:

```
export WOCE_SNAPSHOT_DIR=/path/to/cruise_pages
python3 tools/woce/build.py
python3 tools/woce/check.py
```

`--snapshot-dir` does the same job as `WOCE_SNAPSHOT_DIR`. If the page copies
are absent, `build.py` stops with a message that explains how to point at them
or refetch. `check.py` always validates the committed `data/woce` outputs. The private
rebuild is a separate step:

```
python3 tools/woce/check.py --rebuild --snapshot-dir /path/to/cruise_pages
```

That rebuild verifies the page copies against `cruise_pages.sha256.json` and
compares output hashes.

## Refresh sources

A live refresh is a separate step:

```
python3 tools/woce/fetch.py
python3 tools/woce/build.py
python3 tools/woce/check.py
```

`fetch.py` checks CCHDO `robots.txt` first, then reads the CCHDO cruise list
once, the NOAA 2002 DVD hydrography inventory, and each selected public CCHDO
cruise page. Cruise pages are read one at a time, no faster than one per
second, with a clear user agent. Cached snapshots are reused. HTTP 429 or
repeated errors stop the run. Refetched page copies are written to
`tools/woce/snapshots/cruise_pages/` unless `WOCE_SNAPSHOT_DIR` or
`--snapshot-dir` names another folder. That folder is gitignored.

Saved CCHDO snapshots redact email addresses. The original live SHA-256 values
are recorded in the snapshot manifest and the build report.

## Outputs

Generated files live in `data/woce/`:

- `search.json`: compact search index
- `cruises.json`: full cruise records
- `parameters.json`: current CCHDO bottle and CTD parameter details
- `tracks.json`: track points keyed by expocode
- `later_line_cruises.json`: later CCHDO cruises on the same exact line labels
- `alias_collisions.json`: aliases that match more than one cruise
- `inventory_matches.json`: 2002 DVD inventory matches
- `build_report.json` and `build_report.md`

Unknown values are null. Pressure is stored as pressure. Vessel links use
`https://researchvessels.org/vessels/MV-####.html`. High confidence links and
probable BIOS links come from `vessel_matches_final.csv` and
`cruise_links_final.csv`. Probable links carry the label `probable ship`.

## Cruise and line pages

Milestone 3 writes plain HTML pages from the committed index:

```
python3 tools/woce/build_pages.py
python3 tools/woce/check_pages.py
```

That writes `/woce-data/cruise/{expocode}/`, `/woce-data/line/`,
`/woce-data/year/`, and `/woce-data/ship/`. Pages work without scripts.
CCHDO listed dates stay in the index. Verified date corrections from
`date_corrections_final.csv` are shown beside those listed values.
Ship list and ship pages link a researchvessels.org vessel page only when
every cruise under that display name shares one recorded vessel URL.
Probable matches keep the label `probable ship`. See-also links for ship
name spelling variants come from `related_ships.json`, which is taken from
the checked `cchdo_ship_names` values. Spellings are never guessed.
`check.py` also flags a linked cruise whose start is before the vessel
build year, or more than 45 years after that build year. Build years come
from `vessel_build_years.json`.

## History, streams, documents, and cite

Milestone 4 writes the history and document pages:

```
python3 tools/woce/build_history_pages.py
python3 tools/woce/check_history_pages.py
```

That writes `/woce-data/streams/`, one page per Version 3 stream,
`/woce-data/became/`, `/woce-data/wist/`, `/woce-data/documents/`, and
`/woce-data/about/`. It also adds section links on the landing and search
pages. The site menu lists `WOCE data` under History, next to
`WOCE Data Information Unit`. The generators do not change CSP or
`/css/site.css`.

## Hydrography analysis copies

Milestone 6 stage 1 pulls CCHDO bottle and CTD files for the 1,320 cruise
index and writes derived analysis copies. Bulk files stay out of git.

Rebuild from the repository root with Python 3.12. The stage 1 tree was
built with Python 3.12.3 and these packages:

```
python3 -m pip install pyarrow==27.0.0 zarr==3.5.0 netCDF4==1.7.6 numpy==2.6.0
```

`pandas` and `xarray` are not required for the rebuild. Run the commands
from `tools/woce`, in this order:

```
cd tools/woce
python3 fetch_hydro.py
python3 build_hydro.py
python3 prepare_derived_upload.py
python3 build_hydro_pages.py
python3 check_hydro.py
```

`fetch_hydro.py` reads CCHDO `robots.txt` first, then
`https://www.oceandata.org/data/woce/cruises.json` and the CCHDO file list.
It downloads one preferred bottle or CTD file at a time, no faster than one
request per second, with a clear user agent. Cached files are reused. HTTP
429 or repeated errors stop the run.

`build_hydro.py` writes derived Parquet and Zarr partitioned by every WOCE
line on the cruise and by start year, with an unassigned partition, plus
one STAC record per cruise. It removes the temporary monolithic Parquet
files and the per-cruise Parquet folders after the split.

`prepare_derived_upload.py` rewrites STAC derived asset links from
`tools/woce/hydro_config.json` and writes the checksum manifest. The public
base URL lives only in that config file. The previous host copy is
2,205,959,250 bytes in 63,377 objects and is out of date until a new upload.

`build_hydro_pages.py` writes the methods and provenance pages.
`check_hydro.py` validates the local tree.

Original files stay in the local cache only. Parquet, Zarr, and STAC stay
under `data/woce/hydro/` and are gitignored. A host copy holds only those
derived files and links every original file at CCHDO. The draft pages are
`/woce-data/hydrography/methods/` and
`/woce-data/hydrography/provenance/`. They are not linked from the public
menu. Example notebooks are `notebooks/woce_hydro_python.ipynb` and
`notebooks/woce_hydro_r.ipynb`.
