# Silks AI readiness audit: HV Wed 2 Dec 2026 (read-only). Audit time about 10:00 HKT 2 Dec
Nothing was pushed or deployed, and no Render setting was changed. The clone used for the audit is at /workspace/readiness_hv1202/repo.

## Main since 29 Nov
Leland pushed `043e9f6` at 02:47 HKT on 1 Dec. The Automator pushed `f4fe717` (vet records) and `2a8df3d` (data and predictions) at 06:17 and 06:21 HKT on 2 Dec. **There is no Antigravity commit after the review.** On trial-data, the HV feed is in 6971c25, 11b1a02 and ae2e230.

## Prompt status (code on main, HEAD 2a8df3d; code last changed in 043e9f6)
| P | Status | Evidence |
|---|---|---|
| P1 stake only <=6.0 | NOT APPLIED | app.py L1169 and L1937, run_predictions.py L831 and get_detailed_picks.py L763 still use `(o<=6.0) or (p*o>1.0) or (cd_dom and o>=2.2)` with a 13.0 cap. The Pick 2 shift is still at app.py L1179-1188 and L2011. |
| P2 history/freeze | NOT APPLIED | The frozen files for 11/14/18/22 Nov were last changed by 043e9f6. save_frozen_predictions (odds_tracker L184) has no date guard. key_runners is still used (app L1135, run_predictions L791, get_detailed_picks L723). There is no 0.005 tie rule. |
| P3 meeting guard | NOT APPLIED | The workflows were last changed in 2683d5b (17 Nov). The cron is `0 4,10 * * *` with no guard, and it pushes to main twice per run. |
| P4 trial loader | NOT APPLIED | automated_feeds.py L149-155 is unchanged. Telemetry on 2 Dec at 06:17 HKT shows 48 loaded and 226 rejected. |
| P5 confidence | NOT APPLIED | app.py L1852 still uses 15+70*scaled. Pick 1 is 85 in R3-R9 and 74 in R1-R2 (the Class 5 cap). |
| P6 stall / KeyError | NOT APPLIED | app.py L564-566 still calls load_bot_feeds with the default retry_delay_s=60. L15-20 still forces live mode, including shadow->live. The last KeyError 'odds_tracker' was at 12:25 and 13:42 HKT on 29 Nov; none since. |
| P7 Direct 1-2 Q | NOT APPLIED | The label is still shown (app.py L2704). |

## Render
- The live deploy is dep-dc7kgsgjo6nc73b5rpf0, commit 2a8df3d. It succeeded and went live at 06:23 HKT on 2 Dec.
- / returns 200, ?health=1 returns 200, and _stcore/health returns "ok".
- No Traceback, KeyError or Uncaught errors since that deploy.
- The old instance logged "BOT FEEDS COVERAGE GATE FAIL 2026-12-02 HV: No trial_bot rows" at 06:20 HKT. When I ran load_bot_feeds locally at 10:00 HKT, the gate was OK: trial_bot 108/108 at 100%, steward 5, replay 50, grok_rising 25.
- I could not see the rendered page: Streamlit needs JS and the agent API is disabled (403).

## Frozen picks: data/frozen_predictions_20261202.json (2a8df3d, 06:21 HKT 2 Dec)
- 9 races x 12 runners, with real early odds: no 20.0 placeholders and odds_missing=0. Every race has exactly 1 stake, the Pick 1.
- All 108 runners match the HKJC racecard by number, code and jockey.
- The HKJC changes page at about 10:01 HKT lists no changes for Races 1-9.

| R | Time | Pick 1 | Odds | Conf |
|---|---|---|---|---|
| R1 | 18:40 | #10 LEAN MASTER | 5.9 | 74 |
| R2 | 19:10 | #9 ONLY U | 5.2 | 74 |
| R3 | 19:40 | #1 LUCKY MCQUEEN | 4.0 | 85 |
| R4 | 20:10 | #8 STAR BROSE | 4.3 | 85 |
| R5 | 20:40 | #3 GALLANT DESIGN | 3.1 | 85 |
| R6 | 21:10 | #7 JOKER ORBIT | 3.8 | 85 |
| R7 | 21:45 | #5 MASK WARRIOR | 7.8 | 85 |
| R8 | 22:15 | #1 GRAND EAGLE | 5.7 | 85 |
| R9 | 22:50 | #4 PRESTIGE GOOD | 4.4 | 85 |

R7 is staked above 6.0 because of the EV rule. In R7, Pick 1 and Pick 2 (#3 LUCKY CANDY) are both at 7.8.

## CRITICAL: live data feed
- I tested from the box at 10:02 HKT. HKJC GraphQL `activeMeetings` returns `WHITELIST_ERROR` with null data. The Actions run at 06:21 HKT logged scraper FAIL "Connection timeout". pipeline_health overall_status is fail, with the last scraper success at 02:46 HKT on 1 Dec.
- The HTML fallback (scraper.py L436, `pd.read_html(html_bytes)`) breaks on pandas 3.x: "[Errno 2] No such file or directory: b'<html...". Render installed pandas 3.1.2 (build log, 06:21 HKT).
- The WIN odds query (ODDS_GRAPHQL_QUERY) DOES work: R1 odds were live at 10:02:52 HKT.
- **Effect:** the live app may never get fresh odds, scratchings, jockey changes or going, and may keep serving the cached data/last_scraped_meeting.json. Scratch-triggered defrost depends on that same feed.
- Not verified on Render itself: the logs show no scraper messages either way.

## Automator risk
- Scheduled runs over the last 15 days started between 20:16 and 22:54 HKT (12:16Z-14:54Z) in 13 cases; on 1 Dec it started at 06:14 HKT on 2 Dec.
- If tonight's 10:00Z run is late again, it will commit data/ to main mid-meeting. That redeploys Render, and run_predictions re-scores and overwrites every race more than 60 minutes from post (run_predictions L142).
- The earlier review wrongly said these run times were "after the meeting". That holds for Sha Tin day meetings, not Happy Valley night meetings.
