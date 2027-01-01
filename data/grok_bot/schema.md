# data/grok_bot schema (v1)

Grok Bot's per-horse EV flag summaries for Silks AI, one JSON + Markdown pair per meeting, plus `all_ev_records.csv` combining every meeting.

Each JSON file: `{meeting_date, venue, generated_at, records: [...]}`. Each record / CSV row:

| column | type | meaning |
|---|---|---|
| meeting_date | YYYY-MM-DD | HK meeting date |
| venue | ST or HV | racecourse |
| race_no | int or blank | race number; blank when the note is about eligibility, not a specific race |
| horse_name | upper-case string | horse name |
| horse_code | string | HKJC brand code, e.g. J501 |
| flag_type | string | one of `trial`, `trip_excuse`, `medical`, `regulatory`, `gear` (same list as `data/grok_rising`) |
| direction | upgrade_candidate / caution / neutral | how the flag reads for later cards (same values as `data/grok_rising`) |
| priority | high / normal | importance |
| clearance_required | bool | horse needs a vet or trial clearance before running |
| evidence | string | what was found |
| source | string | where the evidence came from; copied from grok_rising `source_ref` |
| verified | bool | evidence confirmed against an official source |
| generated_at | ISO 8601 with offset | when the source record was generated; copied unchanged from grok_rising |

Join key for the app: (meeting_date, venue, race_no, horse_code), falling back to horse_name.

## Mirror note (2026-12-06)

From the 2026-12-06 ST build, `data/grok_bot/` is a one-to-one mirror of the canonical rows in `data/grok_rising/` (the per-meeting `.json` rows). The key `(meeting_date, horse_code, flag_type)` and the values `(direction, priority, verified)` are identical for every row. `source` is grok_rising's `source_ref`; grok_rising's `source_url`, `retrieved_at_hkt` and `retrieved_at_utc` columns are not carried here. `all_ev_records.csv` has the 13 columns above, in this order, with LF line endings. Booleans in the CSV are lowercase `true` / `false` (earlier builds wrote `True` / `False`); the JSON files use native booleans. No column was renamed or dropped. Blank `race_no` is kept blank, never filled.

## Mirror note 2026-12-06 (post-meeting)

- `2026-12-06_ST` now mirrors grok_rising's post-meeting file (120 rows), replacing the pre-race version (145 rows), which stays in git history. Rows with empty `race_no` follow grok_rising's schema addendum 2026-12-07. No columns change.

## Mirror note 2026-12-14

- `2026-12-09_HV` now mirrors grok_rising's post-meeting file (116 rows), replacing the pre-race version (117 rows), which stays in git history. In it, the trip_excuse and trial rows for Turin Champions, Looking Bright and Danica's Choice are copied exactly as grok_rising has them (verified=true).
- `2026-12-13_ST` added (113 rows, post-meeting) and `2026-12-16_HV` added (108 rows, pre-race), both copied unchanged from grok_rising.
- `data/grok_bot/` is again a one-to-one mirror of every meeting in `data/grok_rising/` (869 rows over 11 meetings; 0 diffs on (meeting_date, horse_code, flag_type) and (direction, priority, verified)). No columns change.

## Mirror note 2026-12-16 (post-meeting)

- `2026-12-16_HV` now mirrors grok_rising's post-meeting file (113 rows), replacing the pre-race version (108 rows), which stays in git history. The per-meeting `.md` is copied unchanged; the `.json` keeps this folder's layout, with `source` copied from grok_rising `source_ref` and every value otherwise unchanged.
- `data/grok_bot/` is again a one-to-one mirror of every meeting in `data/grok_rising/` (874 rows over 11 meetings; 0 diffs on (meeting_date, horse_code, flag_type) and (direction, priority, verified)). No columns change.

## Mirror note 2026-12-17

- `2026-12-20_ST` added (161 rows, grok_rising's pre-race declaration-day file), copied unchanged from grok_rising. The per-meeting `.md` is copied unchanged; the `.json` keeps this folder's layout, with `source` copied from grok_rising `source_ref` and every value otherwise unchanged.
- `data/grok_bot/` is again a one-to-one mirror of every meeting in `data/grok_rising/` (1035 rows over 12 meetings; 0 diffs on (meeting_date, horse_code, flag_type) and (direction, priority, verified)). 108 of the 148 declared runners on the 2026-12-20 ST card have at least one row, the same as grok_rising. No columns change.

## Mirror note 2026-12-20 (race morning)

- `2026-12-20_ST` now mirrors grok_rising's race-morning rebuild (162 rows), replacing the declaration-day pre-race version (161 rows), which stays in git history. The per-meeting `.md` is copied unchanged; the `.json` keeps this folder's layout, with `source` copied from grok_rising `source_ref` and every value otherwise unchanged.
- `data/grok_bot/` is again a one-to-one mirror of every meeting in `data/grok_rising/` (1036 rows over 12 meetings; 0 diffs on (meeting_date, horse_code, flag_type) and (direction, priority, verified)). No columns change.

## Mirror note 2026-12-20 (post-meeting)

- `2026-12-20_ST` now mirrors grok_rising's post-meeting file (159 rows), replacing the race-morning version (162 rows), which stays in git history. The per-meeting `.md` is copied unchanged; the `.json` keeps this folder's layout, with `source` copied from grok_rising `source_ref` and every value otherwise unchanged.
- `data/grok_bot/` is again a one-to-one mirror of every meeting in `data/grok_rising/` (1033 rows over 12 meetings; 0 diffs on (meeting_date, horse_code, flag_type) and (direction, priority, verified)). No columns change.

## Mirror note 2026-12-23 (race morning)

- `2026-12-23_HV` added (138 rows, grok_rising's race-morning pre-race EV flags), copied unchanged from grok_rising. The per-meeting `.md` is copied unchanged; the `.json` keeps this folder's layout, with `source` copied from grok_rising `source_ref` and every value otherwise unchanged.
- `data/grok_bot/` is again a one-to-one mirror of every meeting in `data/grok_rising/` (1171 rows over 13 meetings; 0 diffs on (meeting_date, horse_code, flag_type) and (direction, priority, verified)). 93 of the 108 declared runners on the 2026-12-23 HV card have at least one row, the same as grok_rising; the other 15 have no qualifying flag, so grok_rising writes no row for them. No columns change.

## Mirror note 2026-12-23 (post-meeting)

- `2026-12-23_HV` now mirrors grok_rising's post-meeting file (88 rows), replacing the race-morning version (138 rows), which stays in git history. The per-meeting `.md` is copied unchanged; the `.json` keeps this folder's layout, with `source` copied from grok_rising `source_ref` and every value otherwise unchanged.
- `data/grok_bot/` is again a one-to-one mirror of every meeting in `data/grok_rising/` (1121 rows over 13 meetings; 0 diffs on (meeting_date, horse_code, flag_type) and (direction, priority, verified)). No columns change.

## Mirror note 2026-12-25 (pre-race, 2026-12-26 ST)

- `2026-12-26_ST` added (181 rows, grok_rising's pre-race EV flags), copied unchanged from grok_rising. The per-meeting `.md` is copied unchanged; the `.json` keeps this folder's layout, with `source` copied from grok_rising `source_ref` and every value otherwise unchanged.
- `data/grok_bot/` is again a one-to-one mirror of every meeting in `data/grok_rising/` (1302 rows over 14 meetings; 0 diffs on (meeting_date, horse_code, flag_type) and (direction, priority, verified)). 123 of the 147 declared runners on the 2026-12-26 ST card have at least one row, the same as grok_rising; the other 24 have no qualifying flag, so grok_rising writes no row for them. No columns change. `manifest.json` gains a `status` field set to `"ok"`; every existing field is kept.

## Mirror note 2026-12-26 (post-meeting)

- `2026-12-26_ST` now mirrors grok_rising's post-meeting file (128 rows), replacing the pre-race version (181 rows), which stays in git history. The per-meeting `.md` is copied unchanged; the `.json` keeps this folder's layout, with `source` copied from grok_rising `source_ref` and every value otherwise unchanged.
- `data/grok_bot/` is again a one-to-one mirror of every meeting in `data/grok_rising/` (1249 rows over 14 meetings; 0 diffs on (meeting_date, horse_code, flag_type) and (direction, priority, verified)). No columns change.

## Mirror note 2026-12-28 (pre-race, 2026-12-29 HV)

- `2026-12-29_HV` added (139 rows, grok_rising's pre-race EV flags), copied unchanged from grok_rising. The per-meeting `.md` is copied unchanged; the `.json` keeps this folder's layout, with `source` copied from grok_rising `source_ref` and every value otherwise unchanged.
- `data/grok_bot/` is again a one-to-one mirror of every meeting in `data/grok_rising/` (1388 rows over 15 meetings; 0 diffs on (meeting_date, horse_code, flag_type) and (direction, priority, verified)). 92 of the 108 declared runners on the 2026-12-29 HV card have at least one row, the same as grok_rising; the other 16 have no qualifying flag, so grok_rising writes no row for them. No columns change.

## Mirror note 2026-12-30 (post-meeting 2026-12-29 HV + pre-race 2027-01-01 ST)

- `2026-12-29_HV` now mirrors grok_rising's post-meeting file (113 rows), replacing the pre-race version (139 rows), which stays in git history. `2027-01-01_ST` added (180 rows, grok_rising's pre-race EV flags). The per-meeting `.md` files are copied unchanged; each `.json` keeps this folder's layout, with `source` copied from grok_rising `source_ref` and every value otherwise unchanged.
- `data/grok_bot/` is again a one-to-one mirror of every meeting in `data/grok_rising/` (1542 rows over 16 meetings; 0 diffs on (meeting_date, horse_code, flag_type) and (direction, priority, verified)). 120 of the 141 declared runners on the 2027-01-01 ST card have at least one row, the same as grok_rising; the other 21 have no qualifying flag, so grok_rising writes no row for them. No columns change.

## Mirror note 2027-01-01 (post-meeting)

- `2027-01-01_ST` now mirrors grok_rising's post-meeting file (132 rows), replacing the pre-race version (180 rows), which stays in git history. The per-meeting `.md` is copied unchanged; the `.json` keeps this folder's layout, with `source` copied from grok_rising `source_ref` and every value otherwise unchanged.
- `2026-12-06_ST`: the top-level `generated_at` in the JSON and manifest is corrected from the retained pre-race value 2026-12-05T15:20:00-08:00 to 2026-12-06T13:15:00-05:00, the unchanged value on its 120 post-meeting records.
- `data/grok_bot/` is again a one-to-one mirror of every meeting in `data/grok_rising/` (1494 rows over 16 meetings; 0 diffs on (meeting_date, horse_code, flag_type) and (direction, priority, verified)). No columns change.
