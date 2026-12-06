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
