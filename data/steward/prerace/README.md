# data/steward/prerace/ — pre-race vet audit (advisory)

Advisory, data-only files from Grok Bot for Antigravity and the Silks importer. Nothing here is read by
`bot_feeds_import.py`'s steward contract (which checks `manifest.json`, `records.csv` and `horses_latest.json` only).
Use them to display recurrence / health-risk badges and to repair `data/vet_records.json` before a meeting.
These files are not picks or probabilities.

## Files
- `HV-20261202.json` / `.csv` — Happy Valley Wed 2 Dec 2026 (126 runners + standbys). Snapshot as at 30 Nov 2026; `silks_vet_status` in that file may be stale after later scrapes.
- `ST-20261206.json` / `.csv` — Sha Tin Sun 6 Dec 2026. `meta` + `horses` (one object per declared runner and standby).
- `HV-20261209.json` / `.csv` — Happy Valley Wed 9 Dec 2026. 123 card horses (108 declared + 15 standbys). Withdrawn BOLTZ (R3 #9, scratched 07/12 15:29 HKT; standby GALLANT DESIGN promoted) is recorded only in `meta.race_morning_check.withdrawn`. Appends `runner_status` (declared/standby) and `official_vet_page_state` (`vet_table` / `no_information`) to the CSV; `no_information` = pending, not clear.
- `ST-20261213.json` / `.csv` — Sha Tin Sun 13 Dec 2026 (HKIR day). 143 card horses (131 declared + 12 standbys), no scratchings at generation. `meta.race_morning_check` adds `jockey_changes` and `gear_changes_racecard`. 28 visiting HKIR runners (codes x9xx); `no_information` = pending, not clear. Same columns as `HV-20261209.csv`.
- `HV-20261216.json` / `.csv` — Happy Valley Wed 16 Dec 2026 (Course C). 126 card horses (108 declared + 18 standbys), no scratchings or jockey changes at generation. `meta.race_morning_check.user_flagged_audit` lists the 16 owner-flagged runners with every official vet row. `no_information` = pending, not clear. Same columns as `HV-20261209.csv`.
- `ST-20261220.json` / `.csv` — Sha Tin Sun 20 Dec 2026 (Course C+3). Race-morning file: 169 card horses (148 declared + 21 standbys). R10 #1 LUCKY WITH YOU (E356) scratched 18/12 17:13 HKT and is recorded only in `meta.race_morning_check.withdrawn`; standby VICTOR THE WINNER (G404) promoted to R10 #1 and listed to be ridden by P N Wong. `meta.race_morning_check.user_flagged_audit` lists the owner-flagged and reconciled runners with every official vet row. `no_information` = pending, not clear. Same columns as `HV-20261216.csv`.
- `HV-20261223.json` / `.csv` — Happy Valley Wed 23 Dec 2026 (Course C+3), night meeting. Race-day file: 125 card horses (108 declared + 17 standbys), no scratchings, standby promotions, jockey or gear changes on the Changes page at ~09:02 HKT. R8 #6 HAPPY YOUMZAIN (L529) stalls-test requirement cleared, passed_on 10/12/2026 (HKJC Stalls Tests Result: passed with Ring Bit on and must race with that gear; racecard gear blank). `meta.race_morning_check.named_horse_audit` lists the owner-named runners. `no_information` = pending, not clear. Same columns as `HV-20261216.csv`.
- `ST-20261226.json` / `.csv` — Sha Tin Sat 26 Dec 2026 (Turf "A"; R2, R4, R7 on the All Weather Track), day meeting. Pre-race file: 165 card horses (147 declared + 18 standbys), no scratchings, standby promotions, jockey or gear changes on the Changes page at ~10:53 HKT 25/12. 10 superseded ledger rows on declared runners reconciled to cleared (AWESOME FLUKE J050, EMBLAZON K122, TRIPLE FORTUNE L302, SPEEDY TRIDENT K230, SUPERB GUY K323, APEX GLORY L265); 0 active_requirement; 8 recommended_has_health_risk. `meta.race_morning_check.user_flagged_audit` lists runners with recommended_has_health_risk or active_requirement. `no_information` = pending, not clear. Same columns as `HV-20261216.csv`.
- `HV-20261229.json` / `.csv` — Happy Valley Tue 29 Dec 2026 (Turf "A"), night meeting. Pre-race file refreshed 28/12 ~09:50 HKT: 124 card horses (108 declared + 16 standbys). R4 #6 AMAZING GAZE (K444) scratched 28/12 09:19 HKT; standby WIN METHOD (K406) promoted to R4 #6, Z Purton, 133 lbs. R7 #4 FAFA S (L429) scratched 27/12 15:04 HKT; standby WITHOUT COMPARE (L151) promoted to R7 #4, R Ryan, 135 lbs. Withdrawn horses are in `meta.race_morning_check.withdrawn` only. 0 active_requirement on card; 9 recommended_has_health_risk. `meta.race_morning_check.user_flagged_audit` lists runners with recommended_has_health_risk or active_requirement. `no_information` = pending, not clear (52 of 124 vet pages). Same columns as `HV-20261216.csv`.
- This README.

## Meta
`generated_at` (PT) / `generated_at_utc` / `generated_at_hkt`, `meeting` (id, date, venue, races, runners, standbys, first post HKT/PT),
`source` (HKJC racecard, per-horse `ovehorse` pages, overecord, changes, barrier trials, and the Silks file compared), `window`, `risk_rules`, `counts`,
`note`, `race_morning_check` (new entries since the cutoff, scratches, pending sources).

## Row fields
| field | meaning |
|---|---|
| horse_code, horse_id, name | HKJC brand code, `HK_YYYY_CODE`, name |
| race, no, standby | race number; saddle-cloth no (runners) or standby order (standbys); `true` for standbys |
| silks_vet_status | `missing`, `no_hkjc_but_official_has_entries`, `stale_<N>d`, `ok`, or `pending` if the official page could not be parsed |
| silks_* | what Silks main had at generation: latest vet note, bleed counts, `active_vet_risk_penalty`, `has_health_risk`, `gs_rank` (when present in the frozen file) |
| official_entries / official_entries_summary | every row of the HKJC vet table: date, details, Passed Date (`-`/`N/A`/null = none) |
| official_latest_entry / official_latest_* | the most recent official entry |
| bleed_count_12m_official | trachea-blood + nostril bleeds dated within 365 days before race day |
| tracheal_bleed_count_12m_official, nostril_bleed_count_12m_official | split of the above |
| heart_irregularity_12m | heart irregularity entries in the 365-day window |
| lameness_same_leg_12m | max number of lameness/injury entries on one leg in the window |
| recurrence_risk, recurrence_reason | true if any `meta.risk_rules` rule fires, with the dates |
| recommended_has_health_risk | suggested value for Silks `has_health_risk`. Cleared entries still count under the recurrence rules. Uncleared material includes roarer / epiglottic-entrapment / airway rows with no Passed Date, even when a later surgery row is cleared. |
| active_requirement, ledger_status, ledger_open_requirements | from the steward ledger (`horses_latest.json` / open items); `active_requirement` is true only if the ledger still has an open requirement |
| sources | HKJC ovehorse page and racecard URL |

Counts are recomputed against race day, not scrape day. Official HKJC pages are the source of truth. A source that could not be loaded is listed as pending, never as cleared.
- `ST-20270101.json` / `.csv` — Sha Tin Fri 1 Jan 2027 (Turf "B+2"), day meeting. Declaration-day pre-race file: 159 card horses (141 declared + 18 standbys), no scratchings, standby promotions, jockey or gear changes on the Changes page. 0 active_requirement; 8 recommended_has_health_risk (includes AERIS NOVA J534, 3 bleeds in 365d, and SKY JEWELLERY K032, bleed within 90d, after recounting "blood on scope after barrier trial" as a tracheal bleed). 14 older superseded ledger rows for declared runners were edited in place locally by the declaration-day routine; that edit is not approved and is not pushed, and the ledger stays append-only. `meta.race_morning_check.user_flagged_audit` lists runners with recommended_has_health_risk or active_requirement. `no_information` = pending, not clear (73 of 159 vet pages). Same columns as `HV-20261216.csv`.
