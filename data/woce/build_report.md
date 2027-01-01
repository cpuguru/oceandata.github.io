# WOCE cruise index build report

Milestone 1 data pipeline. Generated from saved source snapshots.
Old 2002 DVD values are labeled as the 2002 release. Current CCHDO
parameters come from cruise page snapshots and are not filled from old data.

## Selection rule

Every CCHDO cruise with a start date from 1990 through 2002, including Bermuda and Hawaii time series such as BATS, HOT, and Hydrostation S.

CCHDO cruises starting in 2003 or later that are tagged GO-SHIP, GO-SHIP associated, or CLIVAR, or that belong to a collection group whose name contains Repeat. Repeat-tagged Timeseries cruises whose programs are HOT, BATS, or Hydrostation S are excluded unless they are GO-SHIP or CLIVAR. LINE-W cruise 32OC20080510 is kept: it is Atlantic Repeat hydrography, and keeping it restores the approved 1,320 cruise set.

Era cruises: 1146.
Later cruises: 174.
Selected cruises: 1320.
CCHDO cruises with no start date left out: 48.

## Counts

- cruises: 1320
- tracks: 1210
- with_aliases: 1005
- with_dois: 180
- with_ports: 14
- with_license: 9
- high_confidence_vessel_links: 924
- probable_vessel_links: 336
- unlinked_vessel: 60
- with_dvd_2002_hydrography: 289
- with_cchdo_current_parsed: 1320
- with_cchdo_bottle_or_ctd: 1207
- era_1990_2002: 1146
- later_repeat: 174
- without_tracks: 110
- without_ship: 363

## Expected count comparison

- high_confidence_vessel_links: expected 601, actual 924.
  Reason: The original expected 601 high links came from an earlier match table. Doug White approved vessel_matches_final.csv and cruise_links_final.csv on December 31, 2026. High links now include the previously high set plus 341 verified upgrades, including Moana Wave to MV-0051. Probable BIOS links are counted separately.

## Sources

### cchdo_cruise_all

- url: https://cchdo.ucsd.edu/api/v1/cruise/all
- retrieved_at: 2027-01-01T01:33:28+00:00
- status: 200
- sha256: d1d898913e5ab749248bbd65343df7c6a4ec1c3bd04a7f2b0c4687dae6e4f489
- snapshot_sha256: cf40c1ace3dc3753e49182d66e583db62c3054d58b6a5d0869c00bfece20dc15
- records: 2560
- snapshot_note: Saved snapshot redacts participant emails, license contact names, and license emails. The original SHA-256 is the live response.

### cchdo_cruise_pages

- url_template: https://cchdo.ucsd.edu/cruise/{expocode}
- fetched: 1320
- cached: 0
- failed: 0
- pages: 1320
- pages_with_sha256: 1320
- first_retrieved_at: 2027-01-01T01:37:23+00:00
- last_retrieved_at: 2027-01-01T02:04:27+00:00
- note: Per-page retrieval times and SHA-256 values are in tools/woce/snapshots/manifest.json.

### cchdo_robots

- url: https://cchdo.ucsd.edu/robots.txt
- retrieved_at: 2027-01-01T01:33:28+00:00
- status: 200
- sha256: 9a11a6e0e19e6f7fd887d38c9fdbddf7d9acec88c40e0a423e617adb2b7f4986
- note: User-agent * Disallow is empty, so nothing is disallowed.

### noaa_whp_inventory

- url: https://www.nodc.noaa.gov/archive/arc0116/0000841/1.1/data/0-data/wocedata_1/whp/whp_inventory.txt
- retrieved_at: 2027-01-01T01:36:14+00:00
- status: 200
- sha256: f00c55a10ec9b752cd5b5cde112c0693ad70c462879c9fa56ef7b07320446ff8
- snapshot_sha256: 0b2ae2a38795176c50824beba9fdee29e3006c13c53dabe650da799c5d600e77

### vessel_matches

- url: attached vessel_matches_final.csv
- sha256: 1e23942b636a681cd7e215a2d6ec1e2e7c8a94c5f7af3c3f67a345a6ffeec49c
- note: Approved replacement for vessel_matches.csv. High confidence rows are used for cruises not listed in cruise_links_final.csv. Moana Wave links to MV-0051. Canonical vessel URL form is https://researchvessels.org/vessels/MV-####.html.

### cruise_links

- url: attached cruise_links_final.csv
- sha256: 42ce93b3fab9c2fa4946af9af9108a5202826b3d70dc50985317c41e86cbef61
- note: Per-cruise researchvessels.org links added to the index. 341 high and 336 probable. Probable BIOS links carry the label probable ship.

## Failed fetches

- noaa_whp_inventory: https://www.nodc.noaa.gov/archive/arc0116/0000841/1.1/data/0-data/wocedata_1/whp/whp_inventory.txt status None error The read operation timed out
- noaa_whp_inventory: https://www.nodc.noaa.gov/archive/arc0116/0000841/1.1/data/0-data/wocedata_1/whp/whp_inventory.txt status 503 error HTTP Error 503: Service Unavailable

## Cruise page snapshots

- missing snapshots: 0
- unparsed pages: 0

## Inventory

- rows: 37916
- rows with missing WOCE_ID recovered: 108
- match methods: {"alias": 2003, "exact": 33712, "unmatched": 2201}

## Sizes

- alias_collisions.json: 1930 bytes uncompressed, 651 bytes gzip
- cruises.json: 2143283 bytes uncompressed, 174837 bytes gzip
- inventory_matches.json: 35782 bytes uncompressed, 3554 bytes gzip
- later_line_cruises.json: 80301 bytes uncompressed, 8046 bytes gzip
- parameters.json: 2696884 bytes uncompressed, 236806 bytes gzip
- search.json: 1283650 bytes uncompressed, 106259 bytes gzip
- tracks.json: 1076610 bytes uncompressed, 354531 bytes gzip

## Checks

- JSON valid: True
- email addresses in outputs: 0
- unknown stored as the string none: 0
- search gzip under 150 KB: True

## Notes

- Current CCHDO parameters are read from public cruise pages, not from the 2002 DVD inventory.
- If a cruise page snapshot is missing or unparsed, current parameters stay null.
- License fields keep the license value only. Contact names and emails are omitted.
- Unknown values are null. The string none is not used for missing data.
- 2002 DVD links are taken from inventory file_path and file names, never built from line names.
- Nothing on the public site links to these files in milestone 1.
