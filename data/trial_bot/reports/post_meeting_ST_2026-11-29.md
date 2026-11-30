# Silks AI: post-meeting review, Sha Tin Sun 29 Nov 2026 (11 races)

Written Mon 30 Nov 2026 about 11:20 PST (Tue 1 Dec 03:20 HKT). Read-only: nothing was pushed, deployed, or changed on Render.
Working files and scripts are in `/workspace/silks-review-ST-20261129/`: `score2.py`, `exotics.py`, `trend.py`, `trialflags.py`, `cards.py`, `trio_trend.py`, `v/` (every frozen version), and `livep/results.json`.

## Sources
- **Picks.** `data/frozen_predictions_20261129.json` on `main`, every committed version. The final version is `3718711`, and it is identical to the file on `main` HEAD today.
- **Results.** HKJC LocalResults pages for R1–R11, fetched again today (30 Nov, 10:48 PST). They match the copy saved on 29 Nov exactly, except that scratched rows are now labelled `WV`. Dividends are per HK$10.
- **Trial feed.** Our feed at `hkjc_trial_reviews/silks_feed/meeting_2026-11-29_ST.csv` (155 rows, 18 speed-fast flags).
- **Render.** `list_deploys` and `list_logs` for srv-db76hcmi0phs738oclq0.

## 1. What was live, and when (HKT = UTC+8)

| Commit | HKT | What changed |
|---|---|---|
| `3685918` (automator) | Sat 28 Nov 20:48 | Data only. No 29 Nov freeze yet. |
| `b07f03f` (Leland) | Sun 29 Nov 11:28 | First `frozen_predictions_20261129.json`. Snapshot header shows TRIAL_BOT with 48 records, file dated 27 Nov 00:47 HKT. |
| `ee0868c` | 11:43 | "Elevate R8 KINDHEARTED". This added a hard-coded `key_runners` override for Pick 5 in app.py and run_predictions.py. **It also flipped R5 Pick 1 from HORSEPOWER to RISING FORCE**, which the commit message does not mention (model_prob 0.1807 vs 0.1798). |
| `15992be` | 11:43 | Same `key_runners` change in get_detailed_picks.py. |
| `96eec28` | 11:55 | Manual R8 order lock: 6-11-8-1-5. |
| `3718711` | 12:07 (deploy live 12:09) | Manual R8 order: 6-8-11-1-4. **This is the final frozen version**, 36 minutes before R1 at 12:45. |
| `16cde25` | **13:50 (deploy 13:50–13:52)** | **Mid-meeting push and redeploy**, between R3 (13:45) and R4 (14:15). It changed `last_scraped_meeting.json` and one baseline odd. The frozen file was untouched. |
| `ab1f2df` (automator) | 21:02 | After the last race (R11 at 18:20). Frozen file untouched. |
| `8b187c0` | Mon 30 Nov 00:27 | Leland compiled `meeting_results_20261129.json`. |
| `043e9f6` | **Tue 1 Dec 02:47 (live 02:48)** | Turns on win stakes for Pick 1 at odds ≤6.0, adds a "Direct 1-2 Q" ticket, widens the ST gate penalty to draw ≥10, primes HV 2 Dec, and **regenerates historical frozen files for 11, 14, 18 and 22 Nov** (see §4). |

## 2. Headline results (final frozen picks `3718711`, HK$10 level stakes, official dividends)

| Measure | Result |
|---|---|
| **Pick 1 win** | **3/11.** R1 THE ALL ROUNDER $58.00, R7 PACKING FIGHTER $15.50, R8 PEJIBAYE $33.00. That is $106.50 back on $110 = **−3.2%** |
| Pick 1 place | 4/11 (the three winners plus R11 YOUNG ARCHER 3rd, $16.50). $61.00 back on $110 = **−44.5%** |
| **"WIN STAKE ACTIVE" bets** (8: R2 GIANT LEAP, R4 CALIFORNIA WAVES, R5 RISING FORCE, R6 TYCOON EXPRESS, R7 BABY SAKURA, R9 TAGLINE, R10 AKASHVANI, R11 YOUNG ARCHER) | **0/8 won (−100%)**. Placed 2/8 (AKASHVANI 2nd $20.00, YOUNG ARCHER 3rd $16.50), so place ROI was −54.4% |
| Pick 1 with no win stake (R1, R3, R4, R7, R8, R10) | **3 of the 6 won.** Every winner Silks picked was one it told users *not* to back |
| Winner's Silks rank by race | 1, 2, 3, 7, 6, 3, 1, 1, 4, 9, 8. The winner was in the top 3 in 6/11 races |
| Big winners Silks missed | R4 SAMARKAND $366 (rank 7), R5 JUMBO TREASURE $112.50 (rank 6), R9 FLYING LUCK $157 (rank 4), R10 ENTERPRISE TRIUMPH $883.50 (rank 9), R11 SPICY STANDARD $159 (rank 8) |
| Quinella box of Picks 1–3 (33 combinations) | 1 hit (R8 6-11, $70). $70 back on $330 = −78.8% |
| QP box of Picks 1–3 | $165.50 back on $330 = −49.8% |
| **Trio box** (Picks 1–5 plus class droppers, 135 combinations) | 3 hits: R5 $413, R7 $1,261, R8 $142. $1,816 back on $1,350 = **+34.5%** |
| Pick 5 "sleeper" | Won 1/11 (JUMBO TREASURE $112.50, +2.3%). Placed 4/11 (+36.4% place) |
| "Direct 1-2 Q" (new in `043e9f6`), tested on 29 Nov | 0/11 |
| Confidence | Pick 1 showed **85% in 10/11 races** (74% in the Class 5 R1). Across 4 meetings, runners shown at 85% won 25% of the time (9/36) |
| Placeholder odds | None at freeze. All 141 runners had `odds_missing=false`, with no 20.0 placeholders. Freeze-time odds were close to the final SP |
| Scratched horses in picks | **None.** POWER OF VITAM (R9), TRIPLE FORTUNE (R10), YEE CHEONG BRIGHT (R11) and the race-day withdrawal GOLD LIGHTAN (R8, WV) were all absent from the frozen file. R10 #12 was ENTERPRISE TRIUMPH, correctly matched by name |

Caveats:
- The app recomputes stakes and Pick 5 from live odds (app.py ~L1120–1190). What users saw late in the betting could therefore differ from the frozen file, and there is no log of the page as served.
- Trio-box membership is rebuilt from frozen `card_rank` plus class-dropper flags. It matches the snapshot ticket lines (for example, R7 Trio box 5,4,2,9,3,7,10).
- R8: the manual changes helped. The 11:28 version's Quinella box (6,1,5) and Trio box (6,1,5,11,4) would both have missed. The final box (6,8,11 / 6,8,11,1,4) hit both.

## 3. Trend over the 4 meetings we have numbers for

Final frozen versions saved before `043e9f6` rewrote history.

| Meeting | Pick 1 win | Pick 1 win ROI | Pick 1 place | Win-staked bets | Winner in top 3 | Pick 1 shown at 85% |
|---|---|---|---|---|---|---|
| HV 18 Nov | 4/9 | **+42.2%** | 5/9 | 1/6 won, −49.2% | 4/9 | 7/9 |
| ST 22 Nov | 4/11 | −18.2% | 7/11 | **0/8** | 4/11 | 9/11 |
| HV 25 Nov | 0/9 | −100% | 4/9 | **0/8** | 3/9 | 7/9 |
| ST 29 Nov | 3/11 | −3.2% | 4/11 | **0/8** | 6/11 | 10/11 |
| **Total** | 11/40 | **−18.9%** | 20/40 | **1/30 won** | 17/40 | 33/40 |

**Pick 1 split by freeze-time odds, all 4 meetings:**
- **≤ 6.0: 11/25 won, win ROI +29.8%.** By meeting: HV18 4/6, ST22 4/8, HV25 0/5, ST29 3/6.
- **> 6.0: 0/15 won, win ROI −100%** (place ROI −35.3%).

**Calibration, 488 runners:**
- model_prob is well calibrated in the middle range (for example, the 10–15% bucket won 14.0%).
- It is compressed: no runner gets more than about 26%.
- Log-loss is 0.255 for the model against 0.236 for the final market. The market uses final odds, so it has an information edge.
- "Confidence" is **min-max scaled inside each race** (run_predictions.py L728: `15 + (p − p_min)/(p_max − p_min) × 70`, with Class 5 clipped to 74 at L734). The top horse therefore always shows 85% by construction. It is a rank, not a probability.

**Exotics:**
- Trio box over 3 meetings (ST22, HV25, ST29) returned −34.6% on $3,450. By meeting: −90.4%, −66.5%, then +34.5%.
- Quinella box of Picks 1–3 over the same 3 meetings: −63.1%.
- Direct 1-2 Q over the same 3 meetings: 1/31 hits ($178 at HV25), −42.6%.
- Pick 5 over 4 meetings: won 3/40, placed 7/40.

**Longshots:** runners Silks rated EV>1 at odds above 13 returned +75.2% (93 bets, 5 winners). Four of those five winners came on 29 Nov, and ENTERPRISE TRIUMPH's $883.50 alone carries it. Without that horse the figure is −19.8%. **Do not act on this yet.**

## 4. Why Silks lost ground (evidence-based, most important first)

1. **Staking was backwards.**
   - The EV gate (`model_prob × odds > 1`, odds ≤13) put win stakes on longer-priced horses where the model's compressed probabilities look like value. Short-priced Pick 1s got none.
   - On 29 Nov: staked horses 0/8; unstaked Pick 1s 3/6.
   - Over 4 meetings: staked 1/30. Pick 1 above 6.0 was 0/15; Pick 1 at 6.0 or under was 11/25 (+29.8%).
   - `043e9f6` adds the ≤6.0 stake but **still stakes EV>1 Pick 1s up to 13.0** (app.py L1169, L1937; run_predictions.py L831; get_detailed_picks.py L763).
   - Under the new rule, 29 Nov would have staked all 11 Pick 1s and returned −3.2%. Staking only the ≤6.0 Pick 1s would have returned +77.5% that day and +29.8% over all 4 meetings.
   - The sample is small: 25 bets, and HV25 went 0/5.
2. **Picks were changed by hand on race morning, and the record was rewritten afterwards.**
   - Four frozen versions went out between 11:28 and 12:07 HKT, with hard-coded per-horse overrides (`key_runners`, R8 order locks).
   - One commit about R8 silently flipped R5 Pick 1 on a 0.0009 probability gap. HORSEPOWER (2nd, place $17.50) became RISING FORCE (8th).
   - A further push redeployed the app at 13:50 HKT, mid-meeting. Prompt C is still not applied.
   - `043e9f6` then regenerated `frozen_predictions_20261111/14/18/22.json`. Pick 1 changed in 7 past races, including ST22 R2, where SUPER BOOM (won) was replaced by WINNING MONEY, and ST22 R3.
   - Those files now contain features computed after those races. **Any backtest that reads them is contaminated (look-ahead leakage)**, and the published track record no longer reflects what users saw.
3. **Trial data still barely reaches scoring.** Prompt B is not applied: `data/automated_feeds.py` is unchanged since `3f8e2ef` (13 Nov).
   - Telemetry at the 29 Nov freeze: trial_bot `record_count 48`, `rejected_incomplete 226`, file dated 27 Nov.
   - Only **9 of 141** declared runners got trial input (CONGHUA GALAXY, DARYL FLASH, ENTERPRISE TRIUMPH, FRANCIS MEYNELL, GOD OF PI, GOOD LUCK HAPPY, MIGHTY STEED, PEJIBAYE, SIX PACK).
   - The prediction run printed no `[Bot Feeds] Mode=` line, so our 155-row trial-data feed was not merged into the frozen picks.
   - The `barrier_trials_scraper` health has said "warn: No new trials scraped", last success 17 Nov.
   - **Honest caveat:** across 4 meetings our trial flags do *not* raise win rate on their own.
     - speed-fast: 4/57 won (7.0%) against 8.4% for unflagged runners. They did place more often: 31.6% against 23.4%.
     - On 29 Nov, 6 of the 17 fast-flag runners placed: KING'S ARROW 2nd, JUMBO TREASURE 1st ($112.50), MIGHTY MASTS 3rd, CENTRAL BANK 2nd, KINDHEARTED 3rd, REGENERATION 2nd. GARRIX was 6th and DARYL FLASH 7th.
   - Fixing the loader is necessary, but it should be shadow-tested before it is given weight. It is not a guaranteed fix.
4. **Confidence is meaningless as shown.** 85% on 33/40 Pick 1s, and the actual win rate at 85% is 25%. That misleads users, and because the scaling is relative within each race it cannot express "this race is open".
5. **Longshot winners (R4, R10, R11 ranked 7–9) and noise.** 5 of the 11 winners paid more than $100. Over 4 meetings the favourite won only 14/40. Part of 29 Nov is simply variance. Silks did put R5 and R10's eventual placegetters in its boxes, but it has no reliable longshot signal (see §3).

Minor:
- Render logged `KeyError: 'odds_tracker'` (app.py L10 `import odds_tracker`, "Uncaught app execution") at **12:25 and 13:42 HKT on 29 Nov**, so some page loads crashed during the meeting.
- There were Grok crosscheck warnings every 15 minutes (58 diffs, benign).
- At 11:32 HKT an old instance logged `BOT FEEDS COVERAGE GATE FAIL 2026-11-25 HV`.
- All 15 deploys since 28 Nov succeeded. The live deploy is `dep-dc6s9brm8hqs73cab580` (`043e9f6`), live since 02:48 HKT on 1 Dec.

## 5. Prompt status on `main` (HEAD `043e9f6`)

| Prompt | Status | Evidence |
|---|---|---|
| **B** trial loader | **NOT applied** | automated_feeds.py last changed `3f8e2ef`. L149–155 still rejects records where speed is None. 48/274 accepted. |
| **C** meeting-window guard | **NOT applied** | `.github/workflows/auto_update_data.yml` last changed `2683d5b`. A manual push on 29 Nov caused a mid-meeting redeploy at 13:50 HKT. |
| **A** retry stall / config header | **NOT applied, and riskier now** | app.py L564–566 still calls `load_bot_feeds(...)` with the default `retry_delay_s=60`. Since `5b2f878` (24 Nov), app.py L15–18 forces `SILKS_BOT_FEEDS=live` and all `SILKS_BOT_LIVE_*=1` in code. No run header records the effective config. |
| **D** shadow backtest, age cap, pending | NOT applied | No 120-day cap or `pending` handling in bot_feeds_import.py. No backtest or test commits since 20 Nov. |
| **E** prerace reader | NOT applied | No reader exists. |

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

## 7. Must be done before HV Wed 2 Dec. First race 18:40 HKT = Wed 2 Dec 02:40 PST (05:40 EST); R9 at 22:50 HKT.
1. **Decide on P1 and P2 now.** `043e9f6` is already live, so on Wednesday Silks will stake **every** Pick 1 that is ≤6.0, and every EV>1 Pick 1 up to 13.0. If P1 is applied, ship it with P2, P3, P4 (shadow), P5 and P6 in **one** commit **by Wed 2 Dec 12:00 HKT (Tue 1 Dec 20:00 PST)**.
2. **Re-freeze with real odds.** `data/frozen_predictions_20261202.json` currently has **108/108 runners at placeholder 20.0 and odds_missing=true**, so no stakes are active. The final freeze should run once, between **16:40 and 17:10 HKT** (00:40–01:10 PST Wed). It must be **one** freeze, with no hand edits after it.
3. **No pushes to `main` from 17:10 HKT until 23:35 HKT** (01:10–07:35 PST Wed). The automator cron (04:00 and 10:00 UTC, which is 12:00 and 18:00 HKT) can fire at 10:00Z = 18:00 HKT. Recent runs have started around 12:45–15:00 UTC, which is after the meeting. Without P3 there is no guard.
4. **Trial feed.** Our trial bot's next run (Tue 1 Dec 06:00 HKT = Mon 30 Nov 14:00 PST) should pick up the HV 2 Dec card. On 29 Nov the push to `trial-data` failed because the approval expired, so it needs a live approval. Even when it is published, Silks won't use it unless P4 is applied.
5. **Undo the history rewrite** (P2 step 1), so that any backtest Antigravity runs isn't contaminated.

## Not verified / not found
- I couldn't verify what the live page actually showed during the meeting. The app re-derives stakes and Pick 5 from live odds, and there is no served-page log.
- I couldn't check Render dashboard env vars; the connector can't read them. The code forces live mode regardless.
- I only have dividends for HV 18 Nov as WIN and PLACE (no Q or Trio), so its exotics aren't scored. ST 14 Nov and HV 11 Nov aren't included.
- All ROI figures are for a single meeting or 4 meetings (40 races). The sample is far too small for firm conclusions; read them as directional.
