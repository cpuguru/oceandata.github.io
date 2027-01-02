# Float and drifter flag mapping

Methods note for later WOCE float and drifter builds. This note records the approved quality words. It does not start those builds.

## Approval

Doug approved option 1 for calls A through O on 1 January 2027 at 9:40 PM ET. All 15 recommended options are approved for the later float and drifter builds.

This does not change pull request 34 or the hydrography fix. Do not start float or drifter builds until the hydrography pilot passes.

Decision note: `/cursor/stores/bc-0673b4d2-d6bc-556e-8a6e-8152f4fb0f41/internal/job3_flag_mapping_decision.md`

## Eight words

The eight words are `good`, `probably_good`, `questionable`, `bad`, `changed`, `interpolated`, `missing`, and `not_checked`.

Source codes stay in `_flag_orig`. Always keep the original source codes next to the plain label.

## Two conditions

1. Undocumented unused float quality digits 4 and 8 get no preassigned label. If they appear, stop and report, like any other unexpected code. Doug's condition overrides the draft labels for float quality digits 4 and 8. Those digits get no preassigned label. If they appear, stop and report.

2. Read units from each file. ASCII float velocities are cm/s. netCDF float files declare m/s. Keep original source codes next to the plain label.

## Approved option 1 choices

| Call | Approved option 1 |
| --- | --- |
| A | Filled gaps are interpolated, changed, or not_checked, by method. Codes 01 and 03 become interpolated, 04 becomes changed, and 09 becomes not_checked. |
| B | Float quality 1 and 2 is questionable, even when the value was also interpolated. This beats the method. |
| C | Float quality 3 is not_checked, except positions and velocities in AMUSE and WDBE, which stay questionable. |
| D | Draft option 1: float quality 4 and 5 are probably_good, and 6 to 9 are good. Condition 1 overrides digits 4 and 8: those digits get no preassigned label. Quality 5 is probably_good. Quality 6, 7, and 9 are good. |
| E | Splined values are interpolated. |
| F | Manual edits and averages are changed. |
| G | Float velocities with method 0, 1, or 2 are kept as real values, not missing or interpolated. Use the quality digit. |
| H | Temperature and pressure grades in AMUSE and WDBE are not_checked, and so are velocity grades 6 and 7. The original grade stays in `_flag_orig`. |
| I | GTSPP and Argo code 3 is questionable, not bad. |
| J | All drifter positions, velocities, and temperatures on the 6 hour grid are interpolated. |
| K | Temperatures from the 23 listed drifters are questionable, for temperature only. |
| L | Hourly drifter temperature codes follow the table in section 4. Code 2 is bad. |
| M | Hourly drifter temperature code 5 is good, with a note that the value is an estimate. |
| N | Argo code 1 is good in real time and delayed mode, with the data mode shown beside it. |
| O | Argo code 8 is interpolated. Say in the help text that some of these values are extrapolated. |

C and G matter most. If C, D, or G is used, the float line in the round 7 checklist needs to change.

## 1. WOCE subsurface floats, two digit codes

The tens digit is quality and the units digit is method. Definitions are from the float format page and `quality.doc` in `p16net.zip`.

Apply these steps in order. The first match wins.

1. The value is a missing code: missing.
2. The quality digit is 1 or 2: questionable. Skip this step for temperature and pressure in AMUSE and WDBE, as explained in call H.
3. The method is interpolated or splined: interpolated. For velocity, only splined counts.
4. The method is manual edit or averaged: changed.
5. Otherwise use the quality digit.

### Quality digit

| Digit | Documented meaning | Approved word | Call |
| --- | --- | --- | --- |
| 0 | Missing, or a gap that was filled in | missing if there is no value, otherwise by method | A |
| 1 | Lowest quality. In the files: location doubtful. | questionable | B |
| 2 | Low. In the files: aground, or the poorest position class. | questionable | B |
| 3 | Below average on paper. In the files: mostly no code recorded. | not_checked, except AMUSE and WDBE position and velocity, which stay questionable | C |
| 4 | No meaning given, and not found in the files | no preassigned label. If it appears, stop and report. | condition 1 |
| 5 | Average, called normal in the examples | probably_good | D |
| 6 | Called good in the examples | good | D |
| 7 | Called very good in the examples | good | D |
| 8 | No meaning given, and not found in the files | no preassigned label. If it appears, stop and report. | condition 1 |
| 9 | Highest, and not found in the files | good | none |

The draft table proposed probably_good for digit 4 and good for digit 8. Doug's condition overrides those two rows.

No float value becomes bad from this scheme, because the scheme has no code that clearly means bad.

### Method digit for time, position, temperature, and pressure

| Digit | Documented meaning | Approved word | Call |
| --- | --- | --- | --- |
| 0 | Missing | missing | none |
| 1 | Interpolated | interpolated | none |
| 2 | Not defined here, and not found in the files | stop and report | none |
| 3 | Splined | interpolated | E |
| 4 | Manual edit | changed | F |
| 5 | Filtered or averaged | changed | F |
| 9 | Original value | use the quality digit | none |

### Method digit for velocity

| Digit | Documented meaning | Approved word | Call |
| --- | --- | --- | --- |
| 0 | Missing, but about 320,000 present velocities carry it | use the quality digit | G |
| 1 | Backward difference. This is not interpolation. | use the quality digit | G |
| 2 | Forward difference | use the quality digit | G |
| 3 | Splined | interpolated | E |
| 4 | Manual edit, not found in the files | changed | F |
| 5 | Filtered or averaged | changed | F |

Any other unexpected method digit: stop and report.

## 2. WOCE profiling floats, GTSPP codes

Definitions are from the GTSPP flag table.

| Code | Documented meaning | Approved word | Call |
| --- | --- | --- | --- |
| 0 | No quality control done | not_checked | none |
| 1 | Good | good | none |
| 2 | Probably good | probably_good | none |
| 3 | Probably bad, suspect | questionable | I |
| 4 | Bad | bad | none |
| 5 | Changed, original kept in the history | changed | none |
| 1000 | Missing code in the DVD float files | missing | none |

In the three profile archives opened for the draft, and in all 161 trajectory files from `davis_trj.zip`, every quality flag is 0. Their readme says the data were not reviewed. Those values should read not_checked. The other profiling float archives were not opened, so their flags may not all be 0.

Trajectory files also hold `position_accuracy`, which is a location class. Keep it in its own column and do not turn it into a word. All 11,701 rows hold 9, its filler.

## 3. WOCE surface drifters

The DVD drifter files have no quality flags. Positions are interpolated to 6 hour steps, and large gaps are filled too. The notes leave it to the user to decide how large an error is acceptable.

| Value | What is documented | Approved word | Call |
| --- | --- | --- | --- |
| Position | Interpolated, with error estimates | interpolated | J |
| Velocity | Computed from the positions on either side | interpolated | J |
| Temperature | Interpolated | interpolated | J |
| Temperature on the 23 listed drifters | Lost precision from a manufacturing fault | questionable | K |
| First and last velocity of each drifter | Not computed | missing | none |
| Drogue on or off | A fact about the drifter | no word, keep its own column | none |

Show the error estimates beside the interpolated word.

## 4. Global Drifter Program, the successor

The 6 hour product has no flag column, so use the same words as section 3. The fill value -999999 is missing.

The hourly product grades temperature from 0 to 5, where 5 is best. Definitions are from Elipot and others, 2022.

| Code | Total and non-diurnal temperature | Approved word | Diurnal part | Approved word |
| --- | --- | --- | --- | --- |
| 0 | No estimate | missing | No estimate | missing |
| 1 | Estimate without an uncertainty | questionable | Same | questionable |
| 2 | Whole range outside -2 to 50 C | bad | Meets none of three tests | bad |
| 3 | Estimate outside, range partly inside | questionable | Meets the first test only | questionable |
| 4 | Estimate inside, range partly outside | probably_good | Meets two tests | questionable |
| 5 | Whole range inside | good | Meets all three tests | good |

Call L approves this table. Call M: code 5 is good, with a note that the value is an estimate.

## 5. Argo, the successor for profiling floats

Definitions are from the Argo tables for real time and delayed mode data.

| Code | Documented meaning | Approved word | Call |
| --- | --- | --- | --- |
| 0 | No quality control done | not_checked | none |
| 1 | Good | good | N |
| 2 | Probably good | probably_good | none |
| 3 | Probably bad, may be adjustable | questionable | I |
| 4 | Bad | bad | none |
| 5 | Value changed | changed | none |
| 6, 7 | Not in the current tables | stop and report | none |
| 8 | Estimated, by interpolation, extrapolation, or another method | interpolated | O |
| 9 | Missing | missing | none |
| blank | Filler | missing | none |

Show a caution for code 3, because Argo says code 3 needs scientific adjustment before use.

Three Argo codes should not become words:

- Profile letters A to F give the share of good values in a whole profile.
- Position accuracy gives a radius or a positioning system.
- Time status says where a time came from.

## Sources named in the approved draft

- Float format page: https://www.ncei.noaa.gov/data/oceans/archive/arc0116/0000841/1.1/data/0-data/wocedata_1/woce-ssf/format.htm
- `quality.doc` in p16net.zip: https://www.ncei.noaa.gov/data/oceans/archive/arc0116/0000841/1.1/data/0-data/wocedata_1/woce-ssf/data/p16net.zip
- GTSPP flag table: https://www.ncei.noaa.gov/data/oceans/archive/arc0116/0000841/1.1/data/0-data/wocedata_1/woce-uot/document/qcflags.htm
- Profiling float folder: https://www.ncei.noaa.gov/data/oceans/archive/arc0116/0000841/1.1/data/0-data/wocedata_1/pfloat/
- Drifter readme: https://www.ncei.noaa.gov/data/oceans/archive/arc0116/0000841/1.1/data/0-data/wocedata_1/svp/readme.txt
- Drifter data notes: https://www.ncei.noaa.gov/data/oceans/archive/arc0116/0000841/1.1/data/0-data/wocedata_1/svp/krig/notedata.htm
- GDP 6 hour variable list: https://erddap.aoml.noaa.gov/gdp/erddap/info/drifter_6hour_qc/index.html
- Elipot and others, 2022: https://doi.org/10.1038/s41597-022-01670-2
- Argo real time flags: https://vocab.nerc.ac.uk/collection/RR2/current/
- Argo delayed mode flags: https://vocab.nerc.ac.uk/collection/RD2/current/
- Argo profile letters: https://vocab.nerc.ac.uk/collection/RP2/current/
- Argo position accuracy: https://vocab.nerc.ac.uk/collection/R05/current/
- Argo time status: https://vocab.nerc.ac.uk/collection/R19/current/

## Not verified in the draft

- The filler explanation for quality 3 is a conclusion from the files. Text and netCDF files were compared for 4 of the 69 experiments: P16, AMUSE, DBTRE, and ABACO. WDBE could not be paired because its file names differ.
- The reason velocities carry method 0 is not explained in any page found for the draft.
- Some missing values carry a code other than 0, such as 1,598 temperatures with code 39. That is why step 1 looks at the value first.
- The other profiling float archives were not opened, so their flags may not all be 0.

## Build hold

Do not start float or drifter builds until the hydrography pilot passes. This note is for those later builds. It does not change pull request 34.
