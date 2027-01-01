# WOCE cruise index pipeline

Milestone 1 of the WOCE rebuild. This folder builds a cruise index from saved
source snapshots. Nothing on the public site links to the generated files yet.

Do not create a `woce/` folder. On the live site, `/woce` already serves
`woce.html`.

## Rebuild from saved snapshots

```
python3 tools/woce/build.py
python3 tools/woce/check.py
```

`build.py` reads `tools/woce/snapshots/` and writes `data/woce/`. It does not
fetch live sources. `check.py` rebuilds from the same snapshots and compares
output hashes.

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
repeated errors stop the run.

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
