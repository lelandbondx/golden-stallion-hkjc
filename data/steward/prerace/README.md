# data/steward/prerace/ — pre-race vet audit (advisory)

Advisory, data-only files from Grok Bot for Antigravity and the Silks importer. Nothing here is read by
`bot_feeds_import.py`'s steward contract (which checks `manifest.json`, `records.csv` and `horses_latest.json` only),
and `manifest.json` does not list these files. Use them to repair `data/vet_records.json` / vet features before a meeting.

## Files
- `HV-20261202.json` — `meta` + `horses` (one object per declared runner and standby; 126 rows for HV Wed 2 Dec 2026).
- `HV-20261202.csv` — the same rows, flat (official entries joined into `official_entries_summary`).

## Meta
`generated_at` (PT) / `generated_at_utc`, `meeting` (id, date, venue, races, runners, standbys, first post HKT/PT),
`source` (HKJC racecard + per-horse `ovehorse` pages, and the Silks commit compared), `window`, `risk_rules`, `counts`,
`note` (the 30 Nov Silks vet scrape targeted the ST 29 Nov field, not HV 2 Dec).

## Row fields
| field | meaning |
|---|---|
| horse_code, horse_id, name | HKJC brand code, `HK_YYYY_CODE`, name |
| race, no, standby | race number; saddle-cloth no (runners) or standby order 1/2 (standbys); `true` for standbys |
| silks_vet_status | `missing` (no entry in `data/vet_records.json`), `no_hkjc_but_official_has_entries` (Silks shows "No HKJC veterinary records" but HKJC lists entries), `stale_<N>d` (Silks record older than 3 days at generation), `ok` |
| silks_* | what Silks main currently has: scrape time, latest vet note, bleed counts, `active_vet_risk_penalty`, `has_health_risk`, `gs_rank` (runners only) |
| official_entries / official_entries_summary | every row of the HKJC vet table: date, details, Passed Date (`-`/null = none) |
| official_latest_entry / official_latest_* | the most recent official entry |
| bleed_count_12m_official | trachea-blood + nostril bleeds dated within 365 days before race day 2026-12-02 |
| tracheal_bleed_count_12m_official, nostril_bleed_count_12m_official | split of the above |
| heart_irregularity_12m | heart irregularity entries in the 365-day window |
| lameness_same_leg_12m | max number of lameness/injury entries on one leg in the window |
| recurrence_risk, recurrence_reason | true if any `meta.risk_rules` rule fires, with the dates |
| recommended_has_health_risk | suggested value for Silks `has_health_risk` (blocks the Pick 1 win stake). Cleared entries still count. |
| sources | HKJC ovehorse page and racecard URL |

Counts are recomputed against race day, not scrape day. Official HKJC pages are the source of truth; re-fetch before relying on a row after a later vet event.
