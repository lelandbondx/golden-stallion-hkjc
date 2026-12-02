# URGENT Antigravity prompts for Happy Valley, Wed 2 Dec 2026 (first race 18:40 HKT, last 22:50 HKT)

Evidence: /workspace/silks_report/readiness_HV_2026-12-02.md (also on branch trial-data under data/trial_bot/reports/ once pushed).
Rules: never merge trial-data into main. Do ALL of P8, P9 (and P1 if wanted) in ONE commit to main, pushed no later than 12:00 HKT on 2 Dec. After that, no pushes to main from 17:10 to 23:35 HKT. Do not hand-edit picks after the freeze. Reply with the commit SHA.

## P8 - Fix the live HKJC feed fallback (critical)

Problem: scraper.py `_scrape_html_racecard` -> `_parse_race_html` (about L439) calls `pd.read_html(html_bytes)` with raw bytes. On pandas 3.x (Render installed 3.1.2) this raises "[Errno 2] No such file or directory: b'<html...". HKJC's GraphQL meetings query currently returns WHITELIST_ERROR, so this HTML fallback is the only live path, and it is broken. The last successful scrape was 02:46 HKT on 1 Dec, so scratchings, jockey changes and going changes may not be detected tonight.

Do exactly this:
1. In scraper.py add `import io` at the top. Change `dfs = pd.read_html(html_bytes)` to:
   `html_text = html_bytes.decode("utf-8", "replace") if isinstance(html_bytes, (bytes, bytearray)) else str(html_bytes)`
   `dfs = pd.read_html(io.StringIO(html_text))`
   Search the whole repo (`grep -rn "read_html" .`) and apply the same fix to every other call.
2. Keep the working odds query (ODDS_GRAPHQL_QUERY) as is; it still returns live win odds. Treat a runner with odds "SCR" or a missing price as scratched.
3. If both the GraphQL meetings query and the HTML parse fail, do NOT silently serve stale data as live: rebuild the runner list from data/last_scraped_meeting.json, refresh only the odds via the odds query, and write `"feed_status": "degraded"` plus the HKT time into data/pipeline_health.json, and show a visible "Live card feed degraded - check HKJC changes page for scratchings" banner in app.py.
4. Add a test (tests/test_scraper_html.py) that feeds a saved HKJC racecard HTML snippet as bytes into `_parse_race_html` and asserts it returns runners without raising. Run `pytest tests -q` before committing.
5. Do not change scoring, staking or frozen picks in this prompt.

## P9 - Meeting guard for the automator (critical)

Problem: .github/workflows/auto_update_data.yml has cron `0 4,10 * * *` (12:00 and 18:00 HKT) and no guard. In practice runs have started between 20:16 and 22:54 HKT, which is mid-meeting at Happy Valley. A run trains, re-runs run_predictions.py (re-scores every race more than 60 minutes from post), commits to main and redeploys Render. The final commit step uses `if: always()`.

Do exactly this:
1. Add a first step `guard` (id: guard) after checkout that computes the current time in HKT (`TZ=Asia/Hong_Kong date`) and the meeting date. Set output `skip=true` when ALL are true: a frozen_predictions_<YYYYMMDD>.json file exists for today's HKT date (a race day), and the HKT time is between 16:30 and 23:59. Otherwise `skip=false`. Always honour a manual `workflow_dispatch` input `force=true` to override.
2. Add `if: steps.guard.outputs.skip != 'true'` to EVERY following step, including the final commit step (change `if: always()` to `if: always() && steps.guard.outputs.skip != 'true'`) and the health check.
3. Also in run_predictions.py: refuse to overwrite any frozen_predictions file for a date earlier than today HKT, and refuse to re-score any race within 90 minutes of post or already run.
4. Print "SKIPPED: race-day guard" in the job log when skipping.
5. Run any workflow lint available, and `pytest tests -q`.

## P1 (optional, from the 30 Nov review): stake only top picks priced 6.0 or less

See /workspace/silks_report/antigravity_prompts_2026-11-30.md for the full text. Tonight it would remove the R7 stake (Pick 1 MASK WARRIOR at 7.8). Leland decides whether to include it. If included, make no other staking changes and do not regenerate past frozen files.
