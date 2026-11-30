## 6. Antigravity prompts, ranked by expected impact (each self-contained)

Rules for every prompt:
- Never merge `trial-data` into `main`.
- Bundle all fixes for HV 2 Dec into **one commit**, pushed no later than **Wed 2 Dec 12:00 HKT** (Tue 1 Dec 20:00 PST). Every push to `main` redeploys Render.
- No pushes between 17:10 HKT (R1 minus 90 minutes) and 23:35 HKT (R9 at 22:50 plus 45 minutes).

### P1: Stake only short-priced Pick 1s (highest impact)
```
Repo lelandbondx/golden-stallion-hkjc, main 043e9f6. Verified on frozen files saved BEFORE 043e9f6 (HV 18 Nov, ST 22 Nov, HV 25 Nov, ST 29 Nov; 40 races, official HKJC dividends):
- Pick 1 at freeze odds <= 6.0: 11/25 won, level-stake win ROI +29.8%.
- Pick 1 at freeze odds > 6.0: 0/15 won (-100%).
- All horses flagged win_stake_active=1 under the old EV gate: 1/30 won.
043e9f6 added (p1_odds <= 6.0) as an OR, so EV>1 Pick 1s from 6.1 to 13.0 are still staked (ST 29 Nov under the new rule: 11 stakes, 3 won, -3.2%).
Task:
1. In app.py L1169 (live refresh block) and L1937, run_predictions.py L831, and get_detailed_picks.py L763, make the win-stake test: live odds AND not health risk AND p1_odds <= 6.0. Remove the (p1_prob*p1_odds > 1.0) and cd_dom branches from the WIN decision. Keep them only as a text label ("value at X.X - place/exotics only").
2. Remove the Pick 2 shift (app.py ~L1179-1190 and L1950-1960; run_predictions.py ~L840-860; get_detailed_picks.py ~L770-790): no win stake on any horse except Pick 1 <= 6.0. Picks 2-5 are exotics/place only.
3. Put the threshold in one constant WIN_STAKE_MAX_ODDS = 6.0 in a shared module, imported by all three files, so they cannot drift.
4. Add backtests/staking_rule_check.py. It reads data/frozen_predictions_<date>.json via `git show <sha>:path` from these pre-043e9f6 shas: 20261118 -> 673c7ca, 20261122 -> (last commit before 2026-11-22 04:30Z), 20261125 -> d5f536f, 20261129 -> 3718711. It also reads official dividends and prints, per meeting and in total: stakes, wins, places, win ROI and place ROI for (a) old rule, (b) 043e9f6 rule, (c) <=6.0-only. State the sample size and that it is too small to be conclusive.
Acceptance: paste the script output. Expected totals for (c): 25 bets, 11 wins, +29.8%. pytest passes. Do not change Render.
```

### P2: Stop rewriting history; freeze once; no hand edits on race day
```
Verified:
(a) Commit 043e9f6 regenerated data/frozen_predictions_20261111.json, _20261114.json, _20261118.json and _20261122.json. Pick 1 changed in 7 past races (HV11 R3/R6/R7/R9, ST14 R7, ST22 R2/R3). For example, ST22 R2 SUPER BOOM (won $34.50) became WINNING MONEY. Features such as days_since_last_run and last_horse_rating were recomputed with data from after those races, so the files now leak results.
(b) On 29 Nov there were 4 frozen versions between 11:28 and 12:07 HKT, plus hard-coded per-horse key_runners overrides (ee0868c, 15992be, 96eec28, 3718711). ee0868c silently flipped R5 Pick 1 HORSEPOWER -> RISING FORCE on a 0.0009 model_prob gap.
Task:
1. Restore those four files byte-for-byte from 043e9f6^ (git checkout 043e9f6^ -- <paths>).
2. odds_tracker.save_frozen_predictions (L184): refuse to write if the meeting date is earlier than today in HKT, unless env SILKS_ALLOW_HISTORY_REWRITE=1. Log an error and record_health("frozen_predictions","fail").
3. Pick-1 hysteresis in run_predictions.py: if a frozen Pick 1 already exists for the race and the new rank-1 model_prob exceeds it by < 0.005, keep the existing Pick 1 and set primary_reason suffix "co-top (gap <0.5pt)".
4. Remove the key_runners Pick-5 override (app.py ~L1135-1137, run_predictions.py ~L791-795, get_detailed_picks.py ~L721-725). If a manual override is ever needed, read it from data/manual_overrides_<date>.json. Each entry must have a reason and a timestamp, the override must show as "MANUAL" on the page, and it must be logged in the frozen file under _meta.manual_overrides.
5. Add a _meta block to each frozen file: git sha, generated_at_utc, odds snapshot time, and counts of trial/bot features used.
Acceptance: unit tests for (2) and (3). git diff 043e9f6^ -- the four files is empty. pytest passes.
```

### P3: Prompt C, the meeting-window guard (still not applied; same text as 20 Nov, updated evidence)
```
Verified: .github/workflows/auto_update_data.yml (cron '0 4,10 * * *') is unchanged since 2683d5b. On ST 29 Nov a manual push (16cde25) redeployed Render at 13:50-13:52 HKT, between R3 (13:45) and R4 (14:15). On HV 18 Nov the automator re-scored R8/R9 mid-meeting (673c7ca).
Task:
1. Add a first workflow step that reads data/last_scraped_meeting.json. If now (UTC) falls between (first race of any meeting dated today in HKT - 90 min) and (last race + 45 min), set in_meeting=true.
2. If in_meeting: skip Sync All Telemetry, Train Model & Generate Live Predictions, and both commit/push steps, and log "Skipped: live meeting window". Allow an override via workflow_dispatch input force=true.
3. run_predictions.py must never overwrite a frozen race entry once that meeting's first race is within 90 minutes, unless should_defrost_predictions (odds_tracker.py L244) is true for a scratching or going change.
4. Add scripts/meeting_guard.py with the same check, plus a local git pre-push hook that refuses to push to main inside the window unless FORCE_MEETING_PUSH=1.
5. Tests: inside/outside the window, no meeting, and a malformed time (default: don't skip, warn).
Acceptance:
- HV 2026-12-02 (R1 18:40, R9 22:50 HKT): 09:15Z gives true; 08:00Z gives false; 15:40Z gives false.
- ST 2026-11-29: 05:50Z gives true.
```

### P4: Prompt B, the trial loader, plus use the trial_bot feed in the prediction run (shadow first)
```
Verified at the ST 29 Nov freeze (data/automated_feeds_telemetry.json in ee0868c): trial_bot record_count 48, rejected_incomplete 226. Only 9 of 141 declared runners got any trial input. data/automated_feeds.py is unchanged since 3f8e2ef. load_trial_bot_feed (~L149-155) rejects any record whose best_trial_speed_diff is None, but process_trials.py omits that key for non-winners. The overnight snapshot has no "[Bot Feeds] Mode=" line, so run_predictions.py ran with SILKS_BOT_FEEDS off and the trial-data trial_bot feed (155/155 runners for 29 Nov) was not merged. app.py L15-18 forces live mode, but run_predictions.py does not.
Task:
1. Accept records without best_trial_speed_diff. Keep validating best_trial_pos_ratio in [0,1]. Omit the speed key rather than writing None or 0.0. poor_finish_flag: use the explicit flag if present; else (pos_ratio >= 0.90 and speed <= -1.0) when speed is known; else (pos_ratio >= 0.90). The recent-window filter must not dereference a missing speed.
2. tests/test_automated_feeds_trials.py: missing speed accepted with the key omitted; pos_ratio 1.5 rejected; the current engineered_trial_features.json gives >= 240 accepted (print the number). Add it to the pytest line in auto_update_data.yml.
3. run_predictions.py: read SILKS_BOT_FEEDS from env with default "shadow". In shadow mode, compute bot_* trial fields and write them into the frozen file, but DO NOT change gs_score. Print "[Bot Feeds] Mode=<mode> trial rows for target meeting=<n>/<declared>" in the snapshot header.
4. Honest-evidence note: across HV18, ST22, HV25 and ST29, our speed_fast flag won 4/57 (7.0%) against 8.4% for unflagged runners, and placed 31.6% against 23.4%. So do NOT add a win-score bonus for it until backtests/bot_feeds_backtest.py shows a gain over at least 4 meetings. Report the top-1 win %, top-3 %, and win/place ROI per arm.
Acceptance: paste accepted/rejected counts and the HV 2 Dec coverage line (for example 108/108 after the trial bot publishes the 2 Dec file).
```

### P5: Make "confidence" mean something
```
Verified: run_predictions.py L728 sets confidence = 15 + (p - p_min)/(p_max - p_min) * 70 within each race. The top horse is therefore always 85 (74 in Class 5, L734). Pick 1 showed 85% in 33 of the last 40 races, and runners shown at 85% won 25% (9/36).
Task:
1. Keep the internal rank score, but rename the UI label from "Conf: 85%" to "Win chance: X%", where X = 100 * model_prob / sum(model_prob in race), rounded.
2. Add a race-level "Open race" badge when the top normalised probability is below 0.20 or the gap between the top two is below 0.01.
3. Update every place that prints "Conf:" (run_predictions.py L148, L915; app.py pick cards).
Acceptance: a screenshot or text of the R1-R9 HV 2 Dec cards showing different win-chance values. pytest passes.
```

### P6: Prompt A, stop the 60-second stall and print the real config (still not applied; riskier since 5b2f878 forces live mode)
```
Verified: app.py L15-18 (5b2f878) forces SILKS_BOT_FEEDS=live and SILKS_BOT_LIVE_TRIALS/STEWARD/REPLAY=1. app.py L564-566 fetch_bot_feeds_cached calls load_bot_feeds(...) without retry_delay_s, so it uses the default 60 s (bot_feeds_import.py L764, L804). If any bot folder fails validation, Streamlit requests stall about 60 s. Render also logged "KeyError: 'odds_tracker'" at app.py L10 during the ST 29 Nov meeting (04:25:44Z and 05:42:44Z).
Task:
1. Pass retry_delay_s=0 in app.py L566. Cache a failed folder as "failed until its manifest changes" (key on the manifest sha256 or run_time).
2. Write the effective config into every frozen file's _meta and the snapshot header: SILKS_BOT_FEEDS, each SILKS_BOT_LIVE_* flag, per-folder status, and the count of runners whose score changed because of bot data. Print it once at app start to stdout (visible in Render logs).
3. Replace the forced os.environ.setdefault block (L15-18) with explicit env reads. The default is "shadow" until P4's backtest supports live.
4. Investigate the KeyError 'odds_tracker' on rerun. It is likely a sys.modules / patch_index side effect. Import odds_tracker inside a try and re-import on KeyError, and add a test that runs the script twice in one process.
Acceptance: unit test showing a failing folder returns in under 1 s and is not refetched within TTL. pytest passes. Do not change Render env yourself.
```

### P7 (lower): Don't advertise unproven tickets
```
Verified over ST22/HV25/ST29: "Direct 1-2 Q" (added in 043e9f6, app.py L2684/L2704) hit 1/31 (-42.6%). The Quinella box of Picks 1-3 returned -63.1%. The Trio box returned -34.6% overall (+34.5% on 29 Nov only).
Task: show the Direct 1-2 Q under "experimental" rather than as an "Official Window Ticket". Under the ticket bar, add a small running ledger computed from data/meeting_results_*.json: hits and ROI per ticket type over the last 5 meetings.
```

D and E (from the 20 Nov audit) remain open but are lower priority. P4 step 4 covers the useful part of D.

