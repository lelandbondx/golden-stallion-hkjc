# grok_rising EV flag feed schema (schema_version 1.0)

Produced by Grok Rising after each HKJC meeting cycle, from Trial Bot, Replay Bot, and Steward Bot outputs. This folder holds structured EV-relevant trial, replay, and medical flags for Silks.AI import and team review.

This feed contains facts only. It does not include probabilities, rankings, or stakes, and it does not change them.

## Files

| File | Content |
|---|---|
| `<YYYY-MM-DD>_<HV\|ST>.csv` / `.json` | One row per horse flag for that meeting |
| `<YYYY-MM-DD>_<HV\|ST>.md` | Human-readable team-review summary for that meeting (copied from the source summary) |
| `schema.md` | Column descriptions, row key, allowed values, and column policy |
| `manifest.json` | Written last, in its own commit: run timestamps (HKT and UTC), files, row counts, completeness, source paths, checksums (`sha256`) and byte sizes (`size_bytes`, added 2026-11-25). If the manifest is older than the data files, treat the feed as incomplete. |

JSON meeting files have the shape `{"rows":[...]}`. Missing numeric `race_no` is `null` in JSON and an empty cell in CSV. Missing or inapplicable strings are empty (`""` / empty CSV cell). Booleans are JSON `true` / `false` and CSV `true` / `false`. Unknown values are left empty; placeholders are never invented.

## Row key

Identity fields specified for import: `meeting_date`, `venue`, `race_no`, `horse_name` (UPPERCASE, trimmed), `horse_code` (HKJC brand number).

A horse may have more than one flag, so the unique row key is:

`meeting_date` + `venue` + `race_no` + `horse_name` + `horse_code` + `flag_type`

`race_no` may be empty when the source record has no race number (for example a clearance or eligibility flag that is not tied to a race in that meeting).

## Columns

Columns are listed in file order. This is an append-only schema: new columns may be appended at the end; existing columns are never renamed or dropped.

| Column | Type | Description |
|---|---|---|
| meeting_date | string, ISO `YYYY-MM-DD` | Meeting date |
| venue | string | `HV` (Happy Valley) or `ST` (Sha Tin) |
| race_no | integer or empty | Race number on the card, if the source record has one |
| horse_name | string | Horse name, UPPERCASE, trimmed |
| horse_code | string | Permanent HKJC brand number (for example `K308`) |
| flag_type | string | Kind of flag. Allowed: `trial`, `trip_excuse`, `medical`, `regulatory`, `gear` |
| direction | string | How the flag reads for later cards. Allowed: `upgrade_candidate`, `caution`, `neutral` |
| priority | string | Review priority. Allowed: `high`, `normal` |
| clearance_required | boolean | `true` if official clearance (trial and/or vet exam) is required before the horse races again |
| verified | boolean | `true` if the flag was verified against its cited source |
| evidence | string | Source evidence text, facts only. Copied from the source record with trimming only; not rewritten |
| source_url | string | HTTP/HTTPS URL taken from the source field when one is present; otherwise empty |
| source_ref | string | Original source path or text, trimmed only. May be a URL, a local path, or both |
| generated_at | string, ISO 8601 | Timestamp on the source summary record when that flag was generated |
| retrieved_at_hkt | string, ISO 8601 with `+08:00` | Time these feed files were built, Hong Kong Time |
| retrieved_at_utc | string, ISO 8601 with `+00:00` | The same build time in UTC |

## Column policy

Append-only. Do not rename or drop columns. If a new field is needed, append it after `retrieved_at_utc` and document it in this file. Older rows leave new columns empty.

## Out of scope

No `model_prob`, `raw_model_prob`, `implied_prob`, `win_odds`, `gs_rank`, `card_rank`, `win_stake_active`, `kelly_stake`, or any other probability, ranking, or stake field is stored in this feed.

## Addendum 2026-12-06 (append-only; no earlier text changed)

Conventions used from the `2026-12-06_ST` files onward. No columns, allowed values or file names change.

- `flag_type=trip_excuse` covers all replay excuses (`traffic`, `wide_no_cover`, `blocked`, `checked`, `hampered`). The importer also accepts `traffic` and `wide_no_cover` as `flag_type`, but this feed does not use them because they are not in the allowed list above. A `trip_excuse` row is withheld for any runner the Steward Bot pre-race audit lists as a vet-risk runner.
- `trip_excuse` `priority=high` means a top-3 finish, a margin of 1.5 lengths or less (official LBW), or a top-3 last 400m in the official sectional table of the excuse run. The basis is written in `source_ref` as `priority_basis=`.
- `trial` rows come from the Trial Bot declared-trial flags, one row per horse: `upgrade_candidate` = fast outlier and/or quality opposition with no poor-finish, stale or slow flag; `caution` = poor finish, stale or slow outlier with no favourable flag; `neutral` = both. `priority=high` only when fast outlier and quality opposition are both set and the horse has no `medical` caution row. Opposition ratings are current HKJC ratings at the Trial Bot run date, not as-of-trial.
- `medical` `caution` rows from the Steward Bot pre-race audit use `clearance_required=false` when the Steward ledger shows no active requirement and the horse is a declared runner.
- Only declared runners get rows; standbys are listed in the `.md` only.

## Addendum 2026-12-07 (append-only; no earlier text changed)

- `2026-12-06_ST.csv/.json/.md` now hold the **post-meeting** flags for Sha Tin 6 Dec 2026 (120 rows), the same canonical `YYYY-MM-DD_V` name used for every other meeting. The pre-race version (145 rows) is superseded and stays in git history at trial-data `af482cc`. It is not kept as a separate file, because the importer combines every CSV listed in `manifest.json`, and a second file with `meeting_date=2026-12-06` would double-count that meeting as prior evidence for later cards.
- The addendum 2026-12-06 conventions above applied to the pre-race file only. Post-meeting files follow the conventions used up to `2026-12-02_HV`:
  - `trip_excuse` rows come from the official stewards report, cross-checked with Replay Bot trip notes.
  - `priority=high` means official trouble plus a top-3 finish, or beaten 2 lengths or less, or a top-3 last 400m with a margin of 4 lengths or less. Trouble at the start alone (jumped only fairly, start contact) does not make a row high.
  - `verified=false` marks claims that are replay-only (not in official data).
- Rows with empty `race_no` carry evidence outside this meeting's races, published or checked at this meeting: newer official barrier trials, carry-over open requirements, and whip offences from an earlier meeting published in this report. `meeting_date` is still the meeting the summary covers.
- No columns, allowed values or file names change.

## Addendum 2026-12-09 (append-only; no earlier text changed)

Conventions used in `2026-12-09_HV` (pre-race file, same conventions as the 2026-12-06 pre-race addendum unless stated). No columns, allowed values or file names change.

- `trip_excuse` rows use the runner's most recent replay-ledger run. They are withheld when the horse has a later official start in the ledger meetings, or when the horse is a health-risk runner in the Steward Bot pre-race audit or has an active requirement.
- `verified=false` is used on a `trip_excuse` row when the excuse is a replay observation only and the cited stewards report does not corroborate it. Such rows keep their `upgrade_candidate` direction and priority, and say so in `evidence`.
- `regulatory` rows are used for an open stalls-test or other steward requirement (`clearance_required=true` while the requirement is not shown as passed on HKJC pages).
- `medical` rows for the Steward Bot health-risk runners carry `priority=high` and no upgrade rows are written for those horses. `clearance_required=true` only where the ledger status is pending or open and no clearance is recorded.
- Only declared runners get rows; standbys and withdrawn horses do not.

## Addendum 2026-12-13 (append-only; no earlier text changed)

Conventions used in `2026-12-13_ST` (post-meeting). They follow the 2026-12-07 post-meeting addendum. No columns, allowed values or file names change.

- `trip_excuse` rows whose only official trouble is at the start, or whose only "trouble" is a rider-reported position with no stewards incident, stay `priority=normal` even when the size rule would make them high. The reason is written in `source_ref` as `priority_basis=`.
- Horses with an official clearance requirement get a `medical` row (veterinary examination and/or performance-related barrier trial) or a `regulatory` row (barrier-manners trial only), with `clearance_required=true` and `priority=high`. No separate `trip_excuse` row is written for them; any trouble is quoted in `evidence`.
- `gear` rows use the declared gear from the Trial Bot race-morning file (HKJC racecard), for first-time (`1`) or removed (`-`) items only.
- `trial` rows with empty `race_no` are official barrier trials newer than the previous summary, for horses on the next meeting's published entries (not declarations). `direction=caution` when the official comment reports no early speed, racing at the rear or weakening; otherwise `neutral`.

## Addendum 2026-12-16 (append-only; no earlier text changed)

Conventions used in `2026-12-16_HV` (pre-race file). They follow the 2026-12-09 addendum except for the points below. No columns, allowed values or file names change.

- **Priority rule change.** `trip_excuse` rows are `priority=high` when the run finished in the top 4 (previously top 3), or the official margin was 1.5 lengths or less, or the horse had a top-3 last 400m in the official sectional table of that run (used as the elite-closing test). The basis is written in `source_ref` as `priority_basis=`. This applies from this file on; earlier files are not recalculated.
- **Trial freshness.** A `trial` row is `upgrade_candidate` only when the latest declared trial is 30 days old or less, it is a fast outlier and/or against quality opposition, and it has no poor-finish, stale or slow flag. Older trials are never upgraded; a stale, poor or slow trial is a `caution`.
- **Medical rows** are written for every declared runner the Steward Bot pre-race audit marks `recommended_has_health_risk=true` (`priority=high`, `direction=caution`). A runner on an outside list but not flagged by the audit gets no `medical` row; where such a runner has an upgrade row, `evidence` quotes the official vet entries.
- `clearance_required=false` on a `medical` row when the official record shows Passed dates or states no requirement (EVERSTAR: roarer 20/05/2026, no Passed Date, ledger `no_requirement`).
- No `regulatory` rows in this file: no declared runner had an open requirement.

## Addendum 2026-12-16, post-meeting (append-only; no earlier text changed)

`2026-12-16_HV.csv/.json/.md` now hold the **post-meeting** flags for Happy Valley 16 Dec 2026. The pre-race version (108 rows) is superseded and stays in git history at trial-data `b5ab94b` (manifest `057c652`), for the reason given in the 2026-12-07 addendum. The post-meeting rows follow the 2026-12-07 and 2026-12-13 post-meeting conventions (the top-4 rule in the pre-race addendum above applies to pre-race files only). Additions:

- `trip_excuse` rows whose only "trouble" is the ride itself (pace pressure or tactics criticised by the stewards, no interference), or trouble the horse caused itself, stay `priority=normal`; the reason is written in `source_ref` as `priority_basis=`. Positioning from a wide barrier alone gets no row.
- Runners that carried a pre-race `medical` caution row and had no new official finding get a post-meeting `medical` row with `direction=neutral`, `priority=normal`, `clearance_required=false`, recording the outcome.
- General items in the stewards' report about earlier meetings (concluded inquiries, further veterinary assessments, whip offences) get rows with empty `race_no`.
- When Replay Bot trip notes for the meeting are not yet published, rows use the official stewards' report, results and sectionals only, and `source_ref` says so.
- No columns, allowed values or file names change.

## Addendum 2026-12-20, pre-race (append-only; no earlier text changed)

Conventions used in `2026-12-20_ST` (pre-race file for Sha Tin Sun 20 Dec 2026, built on declaration day). They follow the 2026-12-16 pre-race addendum except for the points below. No columns, allowed values or file names change.

- **Declared field.** Only declared runners get rows (148 declared; no scratchings and no promoted standbys on the HKJC Changes page at build time). The 22 standbys are listed in the `.md` only.
- **trip_excuse** rows use the runner's most recent qualifying excuse in `data/replay/all_trip_notes.csv` (`traffic`, `wide_no_cover`, `blocked`, `checked`, `hampered`), including the Replay Bot Nov 4-22 backfill. A row is withheld when the horse has a later official start in the ledger meetings, or when Steward Bot marks it `recommended_has_health_risk=true` or it has an active requirement. `priority=high` for a top-4 finish, official margin 1.5 lengths or less, or top-3 last 400m in that run. `verified=false` for replay-only excuses. Win odds are not written in `evidence`.
- **trial** rows: `upgrade_candidate` only when the latest declared trial is 30 days old or less, is a fast outlier and/or against quality opposition, and has no poor-finish, stale or slow flag; `priority=high` only when both fast outlier and quality opposition are set. Favourable trials older than 30 days with no unfavourable flag get no row.
- **medical** rows (`caution`, `priority=high`) are written for every declared runner Steward Bot marks `recommended_has_health_risk=true` in `data/steward/prerace/ST-20261220.json`, and no upgrade rows are written for those runners. Runners with vet entries that Steward Bot does not flag get no `medical` row.
- **gear** rows (`neutral`, `priority=normal`, `verified=true`) use the declared gear from `data/trial_bot/meeting_2026-12-20_ST.csv` (HKJC racecard), for first-time (`1`) or removed (`-`) items only, as in the 2026-12-13 addendum.
- No `regulatory` rows: no declared runner had an open requirement.
- Declared runners with no qualifying flag get no row; the `.md` lists them.

## Addendum 2026-12-20, race morning (append-only; no earlier text changed)

`2026-12-20_ST` was rebuilt on race morning (Sun 20 Dec 2026) and replaces the declaration-day pre-race file in place. No columns, allowed values or file names change.

- **Declared field.** The HKJC Changes page records R10 LUCKY WITH YOU scratched (18/12 17:13) and standby VICTOR THE WINNER promoted. Rows are for the 148 runners declared on the live HKJC racecard, including that promoted standby. The scratched horse gets no row.
- Flag rules are unchanged from the 2026-12-20 pre-race addendum. Trial rows use Trial Bot run `2026-12-19_0606HKT_ST_20261220`.
- Steward Bot `prerace/ST-20261220.json` is present from declaration day and was not updated by a race-morning Steward push before this rebuild. Medical rows still follow `recommended_has_health_risk=true` in that file.

## Addendum 2026-12-20, post-meeting (append-only; no earlier text changed)

`2026-12-20_ST` was rebuilt after the Sha Tin meeting (Sun 20 Dec 2026) and replaces the race-morning file (`a9c4d94`, 162 rows) in place. No columns, allowed values, or file names change.

- **Official sources:** HKJC official results, sectionals, and full Race Incident Report (`RaceReportFull.aspx?RaceDate=2026/12/20&Racecourse=ST`), cross-checked against Replay Bot `data/replay/2026-12-20_ST.csv` (`d9acda1`; all 148 runners, sectionals, and clearance horses match; no `verified=false` rows).
- **Row rules:** Same post-meeting rules as 2026-12-07 / 2026-12-13 / 2026-12-16 addenda. `trip_excuse` `priority=high` requires official trouble plus top-3 finish, OR beaten <=2L, OR top-3 last 400m with margin <=4L; start-only, ride-only, and self-caused trouble stay `normal` (`priority_basis=` recorded in `source_ref`); winners with stewards entries are `neutral`; wide-barrier positioning or bare "jumped only fairly" get no row.
- **Clearances (`clearance_required=true`, `priority=high`, no separate `trip_excuse` row):** 13 `medical` (`caution`) rows - 10 requiring barrier trial + official vet exam (SAINT JOSE PATCH, AUTOMATED, HE WAS ME, KINDHEARTED, GOUKEN, HANG'S WARRIOR, CORNERSTONE, ALMIGHTY LIGHTNING, NYX GLUCK, CONTINENT EXPRESS) and 3 requiring official vet exam only (WINNING NOW, ALL ARE MINE, and withdrawn LUCKY WITH YOU with `race_no=10`) - plus 1 `regulatory` (`caution`) row (CELESTIAL STRIDER, barrier-manners trial only).
- **Pre-race medical caution outcomes:** The 4 pre-race Steward Bot `recommended_has_health_risk=true` runners with no new official finding (AMAZING DUCK, MASTER OF ALL, VIVA CHALEUR, KING OF FIGHTERS) carry a post-meeting `medical` row (`neutral`, `normal`, `clearance_required=false`). (KINDHEARTED received a new `medical` `caution` `high` clearance row.)
- **Regulatory & General:** 13 on-day rider penalties (2 suspensions, 1 severe reprimand, 2 reprimands, 1 fine, 7 warnings) plus 3 General whip-rule items from HV 16/12/2026 (PERFECT PAIRING, FAITHFUL WARRIOR, PERFECT ONE, empty `race_no`), all `regulatory` `neutral` `normal`.
- **Gear & Trials:** 31 `gear` (`neutral`, `normal`) rows for declared first-time/removed gear from Trial Bot `meeting_2026-12-20_ST.csv` (`6b3f42f`); 6 `trial` rows (empty `race_no`) for official barrier trials on 17 Dec ST and 18 Dec Conghua for HV 23 Dec entrants (HAPPY INDEX, CITY GOLD BANNER, WARM CYCLONE, LEAN FLYER, SPECIAL HEDGE, AGENDA; SPECIAL HEDGE `caution` for "Raced at rear", others `neutral`).

## Addendum 2026-12-23, post-meeting (append-only; no earlier text changed)

`2026-12-23_HV` was rebuilt after the Happy Valley meeting (Wed 23 Dec 2026) and replaces the race-morning file (`d985867`, 138 rows) in place. No columns, allowed values, or file names change.

- **Official sources:** HKJC official results (R1-R9), dividends, sectionals, and full Race Incident Report (`RaceReportFull.aspx?RaceDate=2026/12/23&Racecourse=HV`), cross-checked against Replay Bot `data/replay/2026-12-23_HV.csv` (`4d273a8`; 108 runners, official stewards/results/sectionals only, replays not watched; stewards text matches, blank Replay Bot entries correspond to "No report." or "Sent for sampling post-race." on the official page). No `verified=false` rows.
- **Row rules:** Same post-meeting rules as the 2026-12-07 / 2026-12-13 / 2026-12-16 / 2026-12-20 post-meeting addenda. `trip_excuse` `priority=high` requires official trouble plus top-3 finish, OR beaten <=2L, OR top-3 last 400m with margin <=4L; start-only, ride-only, and self-caused trouble stay `normal` (`priority_basis=` recorded in `source_ref`); winners (including dead-heat winners) with stewards entries are `neutral`; horse-caused manners or performance complaints are `trip_excuse` `caution` `normal`; wide-barrier positioning, bare "jumped only fairly", "No report" or sampling only get no row.
- **Clearances (`clearance_required=true`, `priority=high`, no separate `trip_excuse` row):** 3 `medical` (`caution`) rows - PARROT BLESSING (bled from both nostrils; barrier trial + official vet exam), STANLEY EXPRESS and TOURBILLON GOLFER (substantial blood in trachea; official vet exam) - plus 1 `regulatory` (`caution`) row (DAZZLING BLUE, barrier trial around a bend for overall performance and racing manners).
- **Pre-race medical caution outcomes:** The 9 pre-race Steward Bot `recommended_has_health_risk=true` runners had no new official finding and carry a post-meeting `medical` row (`neutral`, `normal`, `clearance_required=false`).
- **Regulatory & General:** 3 on-day rider penalties (1 suspension, 2 warnings) plus 1 General item from the ST 20/12 adjourned inquiry (GULU GOGO, warning, empty `race_no`), all `regulatory` `neutral` `normal`.
- **Gear & Trials:** 10 `gear` (`neutral`, `normal`) rows carried from the race-morning file with the official finish added; 2 `trial` (`neutral`, empty `race_no`) rows for official barrier trials on 22 Dec ST by horses on the ST 26 Dec entries (SELF IMPROVEMENT, GOLDEN DREAM).

## Addendum 2026-12-26, post-meeting (append-only; no earlier text changed)

`2026-12-26_ST` was rebuilt after the Sha Tin meeting (Sat 26 Dec 2026) and replaces the pre-race file (`8a4aadf`, 181 rows) in place. No columns, allowed values, or file names change.

- **Official sources:** HKJC official results (R1-R11), dividends, sectionals, and full Race Incident Report (`RaceReportFull.aspx?RaceDate=2026/12/26&Racecourse=ST`). Replay Bot `data/replay/2026-12-26_ST.csv` was not on trial-data at build time (`latest.json` still 2026-12-23_HV), so rows use the official stewards' report, results and sectionals only. No `verified=false` rows.
- **Declared field:** HKJC Changes page records R1 PHOENIX LIGHT scratched (26/12 12:29) and withdrawn by order of the Stewards acting on veterinary advice. 146 runners finished. PHOENIX LIGHT keeps `race_no=1` on its post-meeting medical clearance row.
- **Row rules:** Same post-meeting rules as the 2026-12-07 / 2026-12-13 / 2026-12-16 / 2026-12-20 / 2026-12-23 post-meeting addenda. `trip_excuse` `priority=high` requires official trouble plus top-3 finish, OR beaten <=2L, OR top-3 last 400m with margin <=4L; start-only, ride-only, and self-caused trouble stay `normal` (`priority_basis=` recorded in `source_ref`); winners with stewards entries are `neutral`; horse-caused manners or performance complaints are `trip_excuse` `caution` `normal`; wide-barrier positioning, bare "jumped only fairly", "No report" or sampling only get no row.
- **Clearances (`clearance_required=true`, `priority=high`, no separate `trip_excuse` row):** 13 `medical` (`caution`) rows and 3 `regulatory` (`caution`) rows (ACE TYCOON parade test; SMILING FLAME and LIONS SPIRIT stalls tests).
- **Pre-race medical caution outcomes:** SEA DIAMOND received a new medical clearance row. The other 5 pre-race Steward Bot `recommended_has_health_risk=true` runners had no new official veterinary requirement and carry a post-meeting `medical` row (`neutral`, `normal`, `clearance_required=false`).
- **Regulatory & General:** 6 on-day rider penalties plus 1 General whip-rule item from HV 23/12/2026 (SUPERB KID, empty `race_no`), all `regulatory` `neutral` `normal`.
- **Gear & Trials:** 29 `gear` (`neutral`, `normal`) rows carried from the pre-race file with the official finish added. No new official barrier-trial results were published for 26/12/2026 ("No information."), so no post-meeting `trial` rows.

## Addendum 2026-12-29, post-meeting (append-only; no earlier text changed)

`2026-12-29_HV` was rebuilt after the Happy Valley meeting (Tue 29 Dec 2026) and replaces the pre-race file (`cc129ec`, 139 rows) in place. No columns, allowed values, or file names change.

- **Official sources:** HKJC official results (R1-R9), dividends, sectionals, and full Race Incident Report (`RaceReportFull.aspx?RaceDate=2026/12/29&Racecourse=HV`), cross-checked against Replay Bot `data/replay/2026-12-29_HV.csv` (`063f464`; stewards text matches, blank Replay Bot entries correspond to sampling-only entries on the official page). No `verified=false` rows.
- **Declared field:** R4 AMAZING GAZE withdrawn on 28.12.26 on veterinary advice and replaced by standby WIN METHOD. R7 FAFA S withdrawn on 27.12.26 on veterinary advice and replaced by standby WITHOUT COMPARE. 108 runners finished. Both withdrawn horses keep their race numbers on post-meeting medical clearance rows.
- **Row rules:** Same post-meeting rules as the 2026-12-07 / 2026-12-13 / 2026-12-16 / 2026-12-20 / 2026-12-23 / 2026-12-26 post-meeting addenda. `trip_excuse` `priority=high` requires official trouble plus top-3 finish, OR beaten <=2L, OR top-3 last 400m with margin <=4L; start-only, ride-only, and self-caused trouble stay `normal` (`priority_basis=` recorded in `source_ref`); winners with stewards entries are `neutral`; horse-caused manners or performance complaints are `trip_excuse` `caution` `normal`; wide-barrier positioning, bare "jumped only fairly", "No report" or sampling only get no row.
- **Clearances (`clearance_required=true`, `priority=high`, no separate `trip_excuse` row):** 5 `medical` (`caution`) rows - GRIT SPIRIT (bled from the right nostril, second occasion, ineligible to run in any future Club race), DOUBLE BINGO and ENDURANCE EXPRESS (substantial blood in trachea; official vet exam), AMAZING GAZE and FAFA S (veterinary withdrawals; official vet exam) - plus 1 `regulatory` (`caution`) row (RISING ELITE, barrier practice and barrier trial for difficulty loading).
- **Other vet findings without a stated requirement:** GOOD JOB and DYNAMIC BROSE found to be roarers. Both `medical` `caution` `normal`, `clearance_required=false`.
- **Pre-race medical caution outcomes:** GOOD JOB had a post-race roarer finding and carries the medical caution row above. The other 7 pre-race medical-caution runners had no new official veterinary requirement and carry a post-meeting `medical` row (`neutral`, `normal`, `clearance_required=false`).
- **Regulatory & General:** 8 on-day rider penalties plus 1 General whip-rule item from ST 26/12/2026 (E HOPEFUL, empty `race_no`), all `regulatory` `neutral` `normal`.
- **Gear & Trials:** 18 `gear` (`neutral`, `normal`) rows carried from the pre-race file with the official finish added. No new official barrier-trial results after 24/12/2026 were listed, so no post-meeting `trial` rows.

## Addendum 2027-01-01, post-meeting (append-only; no earlier text changed)

`2027-01-01_ST` was rebuilt after the Sha Tin meeting (Fri 1 Jan 2027) and replaces the race-morning file (`619c954`, 180 rows) in place. No columns, allowed values, or file names change.

- **Official sources:** HKJC official results (R1-R11), dividends, sectionals, and full Race Incident Report (`RaceReportFull.aspx?RaceDate=2027/01/01&Racecourse=ST`). Replay Bot `data/replay/2027-01-01_ST.csv` was not on trial-data at build time (`latest.json` still 2026-12-29_HV), so rows use the official stewards' report, results and sectionals only. The incident report page states it is interim. No `verified=false` rows.
- **Declared field:** HKJC Changes page records weight and rider changes only. No scratchings and no promoted standbys. 141 runners finished.
- **Row rules:** Same post-meeting rules as the 2026-12-07 / 2026-12-13 / 2026-12-16 / 2026-12-20 / 2026-12-23 / 2026-12-26 / 2026-12-29 post-meeting addenda. `trip_excuse` `priority=high` requires official trouble plus top-3 finish, OR beaten <=2L, OR top-3 last 400m with margin <=4L; start-only, ride-only, and self-caused trouble stay `normal` (`priority_basis=` recorded in `source_ref`); winners with stewards entries are `neutral`; horse-caused manners or performance complaints are `trip_excuse` `caution` `normal`; wide-barrier positioning, bare "jumped only fairly", "No report" or sampling only get no row.
- **Clearances (`clearance_required=true`, `priority=high`, no separate `trip_excuse` row):** 9 `medical` (`caution`) rows - BLUE BARON (substantial blood in trachea; official vet exam), COUNTRY DANCER (substantial blood in trachea; barrier trial + official vet exam), AERIS NOVA and SKY JEWELLERY (bled from both nostrils, second occasion, ineligible to run in any future Club race), TROPHY RAIDER, CRIMSON FLASH and SILVER PATCH (barrier trial + official vet exam), FIRE DRAGON (two consecutive barrier trials + official vet exam), KA YING LEADER (heart condition which requires further assessment; the report does not use the "before being allowed to race again" sentence) - plus 1 `regulatory` (`caution`) row (RAGING WARRIOR, barrier trial for difficulty loading).
- **Pre-race medical caution outcomes:** AERIS NOVA and SKY JEWELLERY received new medical clearance rows. The other 6 pre-race Steward Bot `recommended_has_health_risk=true` runners had no new official veterinary requirement and carry a post-meeting `medical` row (`neutral`, `normal`, `clearance_required=false`).
- **Regulatory & General:** 6 on-day rider-penalty rows (one suspension, one horse with both a severe reprimand and a warning, two reprimands, two warnings) plus 1 General whip-rule item from HV 29/12/2026 (M M HARMONY, empty `race_no`), all `regulatory` `neutral` `normal`.
- **Gear & Trials:** 36 `gear` (`neutral`, `normal`) rows carried from the pre-race file with the official finish added. No official barrier-trial results dated 01/01/2027 were listed, so no post-meeting `trial` rows.
