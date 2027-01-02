import os
import sys
import pandas as pd
import numpy as np
import json
import re
from datetime import datetime, timezone, timedelta

# Force standing bot feeds to live mode with all sub-overlays enabled (matches app.py)
os.environ.setdefault("SILKS_BOT_FEEDS", "live")
os.environ.setdefault("SILKS_BOT_LIVE_TRIALS", "1")
os.environ.setdefault("SILKS_BOT_LIVE_STEWARD", "1")
os.environ.setdefault("SILKS_BOT_LIVE_REPLAY", "1")
if os.environ.get("SILKS_BOT_FEEDS") == "shadow":
    os.environ["SILKS_BOT_FEEDS"] = "live"

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

from scraper import get_live_meeting_data, get_live_tips_index, select_active_meeting
from model import predict_probabilities, load_model
import odds_tracker

from features.stewards import check_stewards_excuse, check_health_risk

def run():
    print("Loading data...")
    data = get_live_meeting_data()
    
    # Load private expert intel
    try:
        with open('data/gemini_intel.json', 'r') as f:
            intel_data = json.load(f)
            key_runners = [runner['horse_name'].upper() for runner in intel_data.get('key_runners', [])]
    except Exception:
        key_runners = []
    
    if data.get('status') != 'success' or not data.get('meetings'):
        print("Failed to get live meeting data.")
        return

    meeting = select_active_meeting(data)
    if meeting is None:
        print("[GUARD] SKIPPED: race-day guard — no active today/future meeting returned (refusing past-date overwrite).")
        return
    hkt_today = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
    meeting_date_norm = str(meeting.get("date") or "").strip().replace("/", "-")
    if meeting_date_norm and meeting_date_norm < hkt_today:
        print(f"[GUARD] SKIPPED: race-day guard — meeting {meeting_date_norm} is before today HKT ({hkt_today}).")
        return
    tips_data = get_live_tips_index(expected_date=meeting.get('date'), num_races=len(meeting.get('races') or []))
    venue_name = meeting.get('venue', 'Happy Valley')
    print(f"Meeting: {venue_name} - {meeting.get('date')} - Going: {meeting.get('going')}")

    # Ensure all active card runners have synced HKJC profiles before predicting/freezing
    try:
        from hkjc_profile_scraper import ensure_meeting_profiles_synced
        ensure_meeting_profiles_synced(meeting)
    except Exception as e:
        print("Warning in ensure_meeting_profiles_synced:", e)
    
    # Cache live odds for this meeting (if any are scraped/positive)
    try:
        odds_tracker.cache_live_odds(meeting.get('date'), meeting.get('venue'), meeting.get('races', []))
    except Exception as e:
        print("Failed to cache live odds:", e)
        
    # Load model
    load_model()
    
    # Ingest Automated Feeds: Trial Bot (06:00 HKT), Replay Bot (2h post-meeting), Steward Bot (2h post-meeting)
    from data.automated_feeds import sync_and_log_automated_feeds
    target_meeting_label = f"{meeting.get('date')} {venue_name}"
    trial_features, replay_notes, steward_clearances, feeds_telem = sync_and_log_automated_feeds(target_meeting_label)
    print(f"\n[Automated Feeds Ingestion] Active for {target_meeting_label}")
    for bot_name, bot_info in feeds_telem.get("standing_bots", {}).items():
        print(f"  [{bot_name.upper()}] File: {bot_info.get('file_used')} | Timestamp: {bot_info.get('timestamp_hkt')} | Records: {bot_info.get('record_count')}")

    all_meeting_runners = [
        {**rn, "race_no": rc.get("race_no")}
        for rc in (meeting.get("races") or [])
        for rn in (rc.get("runners") or [])
    ]
    try:
        from bot_feeds_import import merge_bot_features, get_bot_feeds_mode, get_bot_feeds_health_summary
        trial_features = merge_bot_features(trial_features, meeting, all_meeting_runners)
        if get_bot_feeds_mode() != "off":
            print(f"[Bot Feeds] Mode={get_bot_feeds_mode()} merged for {target_meeting_label}")
            _bf_sum = get_bot_feeds_health_summary()
            if _bf_sum.get("gate_status") == "ok" and int(_bf_sum.get("declared_runners") or 0) > 0:
                from monitoring.health import record as _record_bf_health
                _decl = int(_bf_sum.get("declared_runners") or 0)
                _matched = int(_bf_sum.get("trial_bot_matched") or 0)
                _record_bf_health(
                    "bot_feed_coverage",
                    "ok",
                    metrics={
                        "meeting_date": _bf_sum.get("meeting_date"),
                        "venue": _bf_sum.get("venue"),
                        "matched": _matched,
                        "declared": _decl,
                        "coverage_ratio": round(_matched / float(_decl), 4) if _decl else 1.0,
                    },
                )
                for _bf_name, _bf_info in (_bf_sum.get("folders") or {}).items():
                    if _bf_info.get("status") == "ok" and _bf_name in ("trial_bot", "steward", "replay", "grok_rising", "grok_bot"):
                        _record_bf_health(f"bot_feed_{_bf_name}", "ok", metrics={"matched_total": _bf_info.get("matched_total")})
    except Exception as e:
        print("Warning in merge_bot_features:", e)

    # Load Weather & Track Bot official going telemetry (SHA-256 checksum-validated)
    weather_track_feed = None
    steward_prerace_risks = {}
    try:
        from bot_feeds_import import (
            load_weather_track_feed,
            resolve_official_race_going,
            load_steward_prerace_health_risks,
        )
        weather_track_feed = load_weather_track_feed(meeting.get("date"), meeting.get("venue"))
        if weather_track_feed:
            print(
                f"[Weather & Track Bot] Turf={weather_track_feed.get('official_going_turf')} | "
                f"AWT={weather_track_feed.get('official_going_awt')} | "
                f"Course={weather_track_feed.get('course')} | "
                f"Pen={weather_track_feed.get('penetrometer')} | "
                f"RainRisk={weather_track_feed.get('rain_risk_level')} "
                f"(Downgrade={weather_track_feed.get('downgrade_risk_flag')})"
            )
        steward_prerace_risks = load_steward_prerace_health_risks(
            meeting.get("date"), meeting.get("venue")
        ) or {}
        if steward_prerace_risks:
            print(f"[Steward Bot] Loaded pre-race vet-risk recurrence guard ({len(steward_prerace_risks) // 2 or len(steward_prerace_risks)} flagged runners; Win-Lock/stake guard only)")
    except Exception as e:
        print("Warning in load_weather_track_feed:", e)
        resolve_official_race_going = lambda r, m, wt=None: str((r or {}).get("going") or (m or {}).get("going") or "GOOD").strip().upper() or "GOOD"

    # Load precomputed running styles, winning gears, comments, and sectional bursts
    running_styles = {}
    winning_gears = {}
    last_comments = {}
    sectional_bursts = {}
    try:
        with open('data/precomputed_features.json', 'r', encoding='utf-8') as f:
            precomputed = json.load(f)
            running_styles = precomputed.get('running_styles', {})
            winning_gears = {k: set(v) for k, v in precomputed.get('winning_gears', {}).items()}
            last_comments = precomputed.get('last_comments', {})
            sectional_bursts = precomputed.get('sectional_bursts', {})
    except Exception as e:
        print("Error loading precomputed features:", e)

    global_best_bets = []
    dual_staking_wagers = []
    
    for race in meeting.get('races', []):
        if not race.get('runners'): continue
        
        df_runners = pd.DataFrame(race['runners'])
        # Load win_odds from cache if the scraper returns 0.0 (completed races).
        # Track missing odds explicitly instead of silently assuming a real 20.0 price.
        if 'win_odds' in df_runners.columns:
            raw_cached = df_runners.apply(
                lambda row: odds_tracker.get_cached_odds(
                    meeting.get('date', 'today'), meeting.get('venue', 'HK'), race.get('race_no', 0), row['no'], row['win_odds']
                ), axis=1
            )
            df_runners['odds_missing'] = raw_cached.isna() | (pd.to_numeric(raw_cached, errors='coerce').fillna(0.0) <= 0.0)
            df_runners['win_odds'] = pd.to_numeric(raw_cached, errors='coerce').fillna(20.0).replace(0.0, 20.0)
            df_runners['scraped_win_odds'] = df_runners['win_odds'].copy()
        else:
            df_runners['odds_missing'] = True
            df_runners['win_odds'] = 20.0
            df_runners['scraped_win_odds'] = 20.0
        
        current_race_tips = tips_data.get(race.get('race_no', 0), {})
        df_runners['consensus_score'] = df_runners['no'].map(lambda x: current_race_tips.get(x, 0))
        if key_runners:
            df_runners['consensus_score'] += np.where(df_runners['name'].str.upper().isin(key_runners), 10, 0)
        
        # Check time to post for this race
        minutes_to_post = 999.0
        try:
            post_time_str = race.get('time')
            if post_time_str:
                post_time = datetime.fromisoformat(post_time_str)
                now_hkt = datetime.now(timezone(timedelta(hours=8)))
                minutes_to_post = (post_time - now_hkt).total_seconds() / 60.0
        except Exception as e:
            print(f"Error parsing post time for race {race.get('race_no')}: {e}")
            
        class_str = race.get("class_dist", "")
        
        # Check if we have a frozen prediction for this race
        frozen_runners = odds_tracker.get_frozen_predictions(meeting.get('date'), meeting.get('venue'), race.get('race_no'))
        
        # Determine if we should defrost (recalculate) due to scratches or track change
        is_defrost = False
        resolved_race_going = resolve_official_race_going(race, meeting, weather_track_feed)
        if frozen_runners is not None:
            live_going = resolved_race_going
            frozen_going = frozen_runners[0].get('current_going', 'GOOD') if len(frozen_runners) > 0 else 'GOOD'
            is_defrost = odds_tracker.should_defrost_predictions(frozen_runners, race.get('runners', []), frozen_going, live_going)
            
        if frozen_runners is not None and (minutes_to_post <= 0 or (minutes_to_post <= 90 and not is_defrost)):
            df_runners = pd.DataFrame(frozen_runners)
            race_picks = df_runners.sort_values(by='gs_score', ascending=False).reset_index(drop=True)
            print(f"\n--- RACE {race.get('race_no')} : {class_str} ---")
            for i in range(min(5, len(race_picks))):
                pick = race_picks.iloc[i]
                print(f"Pick {i+1}: #{pick['no']} {pick['name']} (Odds: {pick['win_odds']:.1f}) - Conf: {pick['confidence']}% - EV: {pick['value_diff']:.3f} - Jockey: {pick['jockey']}")
                
            if len(race_picks) > 4:
                p1 = race_picks.iloc[0]
                p5 = race_picks.iloc[4]
                dual_staking_wagers.append({
                    "race_no": race.get("race_no"),
                    "p1_no": p1['no'],
                    "p1_name": p1['name'],
                    "p1_odds": float(p1.get('win_odds', 20.0)),
                    "p5_no": p5['no'],
                    "p5_name": p5['name'],
                    "p5_odds": float(p5.get('win_odds', 20.0))
                })
            
            best = race_picks.iloc[0].to_dict()
            best.update({"race_no": race.get("race_no"), "class_dist": class_str})
            global_best_bets.append(best)
            continue

        class_int = 4
        if "Class 1" in class_str: class_int = 1
        elif "Class 2" in class_str: class_int = 2
        elif "Class 3" in class_str: class_int = 3
        elif "Class 4" in class_str: class_int = 4
        elif "Class 5" in class_str: class_int = 5
        elif "Group" in class_str or "G" in class_str: class_int = 0

        # Overseas Group Raiders (HKJC brand codes [A-Z]9xx, e.g. M926/K923/L922) have no local HK rating
        # and default to rtg=50 in the racecard scraper. Impute them to the local Group field median so
        # the ML model and rating-dominance rules do not treat G1 international runners as Class 4 horses.
        code_series_pre = df_runners.get('code', pd.Series('', index=df_runners.index)).fillna('').astype(str).str.strip().str.upper()
        is_overseas_group_raider = (class_int == 0) & code_series_pre.str.match(r'^[A-Z]9\d{2}$')
        if is_overseas_group_raider.any() and 'rtg' in df_runners.columns:
            rtg_num_pre = pd.to_numeric(df_runners['rtg'], errors='coerce')
            local_rated = rtg_num_pre[(~is_overseas_group_raider) & (rtg_num_pre > 70)]
            g_median_rtg = int(round(float(local_rated.median()))) if len(local_rated) > 0 else 115
            df_runners.loc[is_overseas_group_raider & (rtg_num_pre.isna() | (rtg_num_pre <= 55)), 'rtg'] = g_median_rtg

        race_going = resolved_race_going
        probs, df_runners = predict_probabilities(df_runners, venue=meeting.get('venue'), going=race_going, race_date=meeting.get('date'), race_class_int=class_int, track_type=race.get('track', 'TURF'))
        
        if 'clean_name' not in df_runners.columns:
            df_runners['clean_name'] = df_runners['name'].str.upper().str.strip()
            
        # Parse distance
        dist_match = re.search(r'(\d+)m', class_str, re.IGNORECASE)
        distance = int(dist_match.group(1)) if dist_match else 0
        
        # Map last comments and check for troubled runs (interference, etc.)
        df_runners['last_comment'] = df_runners['clean_name'].map(last_comments).fillna("").str.lower()
        trouble_keywords = [
            'interference', 'blocked', 'held up', 'checked', 'crowded', 'hampered', 
            'stumble', 'clipt', 'clip ', 'check ', 'wide without cover', 'no cover', 
            'raced wide', 'severely check', 'tight room', 'unbalanced', 'lost ground'
        ]
        df_runners['had_trouble'] = df_runners['last_comment'].apply(lambda c: any(kw in c for kw in trouble_keywords)).astype(int)

        # Store pure raw model probability before multipliers
        df_runners['raw_model_prob'] = probs.copy() if hasattr(probs, 'copy') else np.array(probs)
        df_runners['raw_rank'] = df_runners['raw_model_prob'].rank(ascending=False, method='min').astype(int)

        df_runners['model_prob'] = probs.copy() if hasattr(probs, 'copy') else np.array(probs)
        df_runners['implied_raw'] = 1 / df_runners['win_odds'].replace(0, 1.0)
        sum_implied = df_runners['implied_raw'].sum()
        df_runners['implied_prob'] = df_runners['implied_raw'] / sum_implied if sum_implied > 0 else (1/len(df_runners))
        
        # Targeted Standout Boost: Only boost if there is a confluence of strong indicators
        recent_pos = pd.to_numeric(df_runners.get('recent_avg_pos', 7.0), errors='coerce').fillna(7.0)
        recent_win = pd.to_numeric(df_runners.get('recent_win_rate', 0.0), errors='coerce').fillna(0.0)
        last_summary_str = df_runners.get('last_run_summary', pd.Series('', index=df_runners.index)).fillna('').astype(str).str.strip()
        last_run_date_s = df_runners.get('last_run_date', pd.Series(None, index=df_runners.index))
        has_actual_last_run = (
            last_summary_str.str.contains(r'Fin\s+\d+|Last Run', case=False, regex=True, na=False) |
            (last_run_date_s.notna() & (~last_run_date_s.astype(str).str.strip().isin(['', 'nan', 'None', 'NaT'])))
        )
        parsed_last_fin = pd.to_numeric(
            last_summary_str.str.extract(r'Fin\s+0*(\d+)', expand=False), errors='coerce'
        )
        recent_pos = pd.Series(
            np.where((recent_pos == 7.0) & has_actual_last_run & parsed_last_fin.notna(), parsed_last_fin, recent_pos),
            index=df_runners.index,
        )
        track_match = (df_runners.get('ST_vs_HV_pref', 'Neutral') == meeting.get('venue')).astype(int)
        going_match = (df_runners.get('last_form_going', 'Unknown') == race_going).astype(int)
        vet_issue = pd.Series(0, index=df_runners.index)
        class_drop = pd.to_numeric(df_runners.get('class_diff', 0), errors='coerce').fillna(0)
        
        # Super Standout condition: 
        # Extremely good recent form (<= 3.5 avg pos) AND proven at this track/going AND healthy
        is_super_standout = (recent_pos <= 3.5) & ((track_match == 1) | (going_match == 1)) & (vet_issue == 0)
        
        # Secondary edge: Class droppers who are in decent form (<= 5.0) and healthy
        is_class_dropper_standout = (class_drop > 0) & (recent_pos <= 5.0) & (vet_issue == 0)
        
        standout_boost = np.where(is_super_standout, 0.02, 0.0) # 2% boost for true standouts
        standout_boost += np.where(is_class_dropper_standout, 0.05, 0.0) # 5% boost for dangerous class droppers
        
        # Scale debutant penalty (strictly zero race starts; never flag horses with an actual last_run_summary/last_run_date or overseas Group raiders):
        is_debutant = (recent_pos == 7.0) & (recent_win == 0.0) & (~has_actual_last_run) & (~is_overseas_group_raider)
        from monitoring.contracts import compute_effective_form_pos
        effective_form_pos = compute_effective_form_pos(
            df_runners=df_runners,
            recent_pos=recent_pos,
            parsed_last_fin=parsed_last_fin,
            is_debutant=is_debutant,
            vet_issue=vet_issue,
        )["effective_form_pos"]
        debutant_penalty_val = np.where(is_debutant, -0.05, 0.0)
        if class_int == 5:
            debutant_penalty_val = debutant_penalty_val * 0.5
            
        # Authoritative Trial Bot Feed (with fallback to engineered trials)
        if not trial_features:
            from data.automated_feeds import load_trial_bot_feed
            trial_features, _ = load_trial_bot_feed()
            try:
                from bot_feeds_import import merge_bot_features
                trial_features = merge_bot_features(trial_features, meeting, all_meeting_runners)
            except Exception:
                pass
                
        # Determine if runner has strong trials or multiple top-2 recent trials
        has_strong_trial = []
        has_multi_top2_trials = []
        for name in df_runners['clean_name'].astype(str).str.upper().str.strip():
            strong = False
            multi_top2 = False
            if name in trial_features:
                t_pos = trial_features[name].get('best_trial_pos_ratio', 1.0)
                t_speed = trial_features[name].get('best_trial_speed_diff', 0.0)
                t_hq = bool(trial_features[name].get('high_quality_trial', False))
                t_top2 = int(trial_features[name].get('recent_top2_trials', 0))
                if t_pos <= 0.35 and (t_hq or (t_top2 >= 1 and t_speed > 0.0)):
                    strong = True
                if t_top2 >= 2:
                    multi_top2 = True
            has_strong_trial.append(strong)
            has_multi_top2_trials.append(multi_top2)
        has_strong_trial = np.array(has_strong_trial)
        has_multi_top2_trials = np.array(has_multi_top2_trials)
            
        # If consensus from trials is strong OR we have a strong trial, waive it
        consensus = pd.to_numeric(df_runners.get('consensus_score', 0), errors='coerce').fillna(0)
        debutant_penalty = np.where((consensus > 5.0) | has_strong_trial, 0.0, debutant_penalty_val)

        # Relax debutant trial waiver ONLY for the 50% unbacked_longshot_debutant cut (-5.0% debutant penalty retained)
        from monitoring.contracts import evaluate_debutant_relaxed_trial_waiver
        debutant_waive_50pct = evaluate_debutant_relaxed_trial_waiver(
            df_runners,
            is_debutant=is_debutant,
            has_strong_trial=has_strong_trial,
            trial_features=trial_features,
            race_no=race.get('race_no', 0),
        )

        # Damp true first-starters (zero starts) at odds >= 20.0 without a qualifying trial, and 30-1+ longshots with severe poor race form (avg >= 10th & last run >= 10th)
        unbacked_longshot_debutant = is_debutant & (df_runners['win_odds'] >= 20.0) & (~debutant_waive_50pct)
        out_of_form_longshot = (~is_debutant) & (df_runners['win_odds'] >= 30.0) & (recent_pos >= 10.0) & (parsed_last_fin.fillna(7.0) >= 10.0)
        df_runners['model_prob'] = np.where(
            unbacked_longshot_debutant | out_of_form_longshot,
            np.minimum(df_runners['model_prob'] * 0.5, df_runners['implied_prob'] * 1.5),
            df_runners['model_prob'],
        )
        
        # Map sectional times and find fastest last sectional
        df_runners['best_last_sec'] = df_runners['clean_name'].map(sectional_bursts).fillna(99.0)

        # First-Time Gear Boost (Blinkers B1 3.0% / Visor V1 2.5% / Hood H1 1.5%):
        if 'horse_gear' in df_runners.columns:
            gear_str = df_runners['horse_gear'].astype(str)
            has_B1 = gear_str.str.contains('B1')
            has_V1 = gear_str.str.contains('V1')
            has_H1 = gear_str.str.contains('H1')
            first_time_gear_boost = np.where(has_B1, 0.03, np.where(has_V1, 0.025, np.where(has_H1, 0.015, 0.0)))
        else:
            first_time_gear_boost = 0.0
        
        # All horses declared to race have passed an official HKJC barrier trial or veterinary exam.
        # Keep clinical vet notes in UI tables, but remove rating/staking demotions.
        df_runners['has_health_risk'] = False
        # Tactical excuse ONLY applies if the runner had no medical flag on that specific run
        df_runners['had_excuse'] = df_runners.apply(
            lambda r: check_stewards_excuse(r.get('last_comment', '')) and not check_health_risk(r.get('last_comment', ''), r.get('prev_run_vet_finding', 0), r.get('latest_vet_note', '')), axis=1
        )
        race_horse_memory = None
        try:
            from bot_feeds_import import apply_live_bot_runner_overlays
            df_runners, race_horse_memory = apply_live_bot_runner_overlays(df_runners, trial_features, None)
        except Exception as e:
            print("Warning in apply_live_bot_runner_overlays:", e)
        # False Favorite Penalty: -3.0% only if odds < 5.0 / implied > 20%, effective_form_pos > 6.0, no class drop, and run is not excused (exclude overseas Group raiders with no HK starts)
        false_fav_penalty = np.where(
            ((df_runners['implied_prob'] > 0.20) | ((df_runners['win_odds'] > 0) & (df_runners['win_odds'] < 5.0))) & 
            (effective_form_pos > 6.0) & 
            (class_drop <= 0) & 
            (~df_runners['had_excuse']) &
            (~is_overseas_group_raider), 
            -0.03, 
            0.0
        )
        # Direct Health Risk Penalty: -3.0% for horses with active medical, bleeder, or lameness issues
        health_risk_penalty = np.where(df_runners['has_health_risk'] & (~is_super_standout), -0.03, 0.0)
        
        # Consensus intel boost (gentle tie breaker capped at +3.5%)
        consensus_boost = np.where(consensus > 0, 0.01 * np.minimum(consensus, 3.5), 0.0)
        
        df_runners['avg_first_pos'] = df_runners['clean_name'].map(running_styles).fillna(6.0)

        # Pace Pressure Index: Count runners with avg_first_pos <= 3.5 (true speed horses)
        speed_count = (df_runners['avg_first_pos'] <= 3.5).sum()
        
        closer_pace_boost = 0.0
        frontrunner_pace_penalty = 0.0
        closer_pace_penalty = 0.0
        lone_speed_boost = 0.0
        
        # Late-Closer Boost: Closers who have a proven elite sectional burst (< 22.5s) (Tuned to +1.0%)
        is_elite_closer = (df_runners['avg_first_pos'] > 5.5) & (df_runners['best_last_sec'] < 22.5)
        late_closer_boost = np.where(is_elite_closer, 0.01, 0.0)
        
        # Smart Wet Turf & Overseas Surface Adjustments
        race_track_type = str(race.get('track', 'TURF')).upper()
        is_wet_turf = (str(race_going).upper() in ["YIELDING", "GOOD TO YIELDING", "YIELDING TO SOFT", "SOFT", "HEAVY"]) and ("ALL WEATHER" not in race_track_type and "AWT" not in race_track_type)
        is_awt_race = ("ALL WEATHER" in race_track_type) or ("AWT" in race_track_type)
        
        on_speed_wet_boost = 0.0
        yielding_form_boost = 0.0
        polytrack_awt_boost = 0.0
        
        if is_wet_turf:
            on_speed_wet_boost = np.where(df_runners['avg_first_pos'] <= 4.5, 0.03, 0.0)
            has_yielding_form = df_runners['last_form_going'].astype(str).str.upper().str.contains("YIELD|SOFT|HEAVY|WET|^S$|^H$|HVY")
            yielding_form_boost = np.where(has_yielding_form, 0.025, 0.0)
            
        if is_awt_race:
            has_poly_form = (df_runners.get('has_overseas_form', 0) == 1) & (
                df_runners['last_form_going'].astype(str).str.upper().str.contains("POLY|SYNTH|AWT|STAND|TAPETA") |
                (df_runners.get('AWT_win_rate', 0) > 0) |
                (df_runners.get('AWT_vs_Turf_pref', '') == 'AWT')
            )
            polytrack_awt_boost = np.where(has_poly_form, 0.025, 0.0)
            
        # Apply Pace Pressure Refinements
        is_hv = ('HAPPY VALLEY' in str(meeting.get('venue', '')).upper()) or (meeting.get('venue') == 'Happy Valley')
        is_st = ('SHA TIN' in str(meeting.get('venue', '')).upper()) or (meeting.get('venue') == 'Sha Tin')

        # 1. Pace collapse trigger (4+ speed horses): Frontrunners penalized (-2.5%), closers boosted (+2.0%)
        if speed_count >= 4:
            on_speed_wet_boost = 0.0
            frontrunner_pace_penalty = np.where(df_runners['avg_first_pos'] <= 3.5, -0.025, 0.0)
            closer_pace_boost = np.where((df_runners['avg_first_pos'] > 5.5) & (recent_pos <= 5.5), 0.02, 0.0)
        elif speed_count <= 1:
            # Low Pace Pressure: speed bias likely. Boost lone speed (2% if recent_pos <= 5.5, or Z Purton), penalize deep closers
            is_purton_leader = df_runners['jockey'].astype(str).str.strip().str.upper() == 'Z PURTON'
            lone_speed_boost = np.where((df_runners['avg_first_pos'] <= 3.5) & ((recent_pos <= 5.5) | is_purton_leader), 0.02, 0.0)
            
            # Race-proven gate speed check (disregard closer penalty if top-2 in >1 recent trial unless proven slow in races)
            has_race_gate_speed = (df_runners['avg_first_pos'] <= 4.5) | df_runners['last_comment'].str.contains('jumped well|began speedily|led early|raced prominently', case=False, na=False)
            proven_slow_in_races = (~is_debutant) & (df_runners['avg_first_pos'] > 6.0) & (~has_race_gate_speed)
            waive_closer_for_trials = has_multi_top2_trials & (~proven_slow_in_races)
            
            # Closer penalty in sprints (<=1200m)
            is_sprint_slow_closer = (distance <= 1200) & (df_runners['avg_first_pos'] > 6.0) & (recent_pos > 4.0) & (df_runners['best_last_sec'] >= 22.5) & (~has_race_gate_speed) & (~waive_closer_for_trials)
            # Closer penalty on HV 1650/1800/2200m only if avg_first_pos >= 8.0 AND draw 9-12 AND best_last_sec >= 22.5 (waived if verified sub-22.5s last 400m)
            is_hv_route_slow_closer = is_hv & (distance >= 1650) & (df_runners['avg_first_pos'] >= 8.0) & (df_runners['draw'] >= 9) & (df_runners['best_last_sec'] >= 22.5)
            
            closer_pace_penalty = np.where(is_sprint_slow_closer | is_hv_route_slow_closer, -0.03, 0.0)
            
        actual_weights = pd.to_numeric(df_runners.get('actual_weight', 125), errors='coerce').fillna(125)
        draws = pd.to_numeric(df_runners.get('draw', 6), errors='coerce').fillna(6)

        # Wide Topweight flag at Happy Valley (Gates 9-12 AND Weight >= 132)
        is_hv_wide_heavy = is_hv & (draws >= 9) & (actual_weights >= 132)

        # Jockey/Trainer Combo Partnership Boost (2.0% strictly for Z PURTON pairs, ZERO on wide topweight at HV):
        jockey_trainer_boost = 0.0
        try:
            if os.path.exists('data/jockey_trainer_partnerships.csv') and 'jockey' in df_runners.columns and 'trainer' in df_runners.columns:
                jt_df = pd.read_csv('data/jockey_trainer_partnerships.csv')
                jt_df['jockey_clean'] = jt_df['jockey'].astype(str).str.strip().str.upper()
                jt_df['trainer_clean'] = jt_df['trainer'].astype(str).str.strip().str.upper()
                
                df_runners['jockey_clean'] = df_runners['jockey'].astype(str).str.strip().str.upper()
                df_runners['trainer_clean'] = df_runners['trainer'].astype(str).str.strip().str.upper()
                
                # Check for existing column before merging to avoid duplicate columns
                if 'win_rate_jt' in df_runners.columns:
                    df_runners = df_runners.drop(columns=['win_rate_jt'])
                df_runners = pd.merge(df_runners, jt_df[['jockey_clean', 'trainer_clean', 'win_rate']], on=['jockey_clean', 'trainer_clean'], how='left')
                df_runners = df_runners.rename(columns={'win_rate': 'win_rate_jt'})
                df_runners['win_rate_jt'] = df_runners['win_rate_jt'].fillna(0.0)
            else:
                df_runners['win_rate_jt'] = 0.0
        except Exception as e:
            print(f"Error loading partnerships: {e}")
            df_runners['win_rate_jt'] = 0.0
            
        MODERN_ELITE = {
            ('Z PURTON', 'C S SHUM'), ('Z PURTON', 'K W LUI'), ('Z PURTON', 'J SIZE'),
            ('Z PURTON', 'P C NG'), ('Z PURTON', 'C FOWNES'), ('H BOWMAN', 'C FOWNES'),
            ('H BOWMAN', 'C S SHUM'), ('C Y HO', 'K W LUI'), ('K TEETAN', 'P C NG'),
            ('J MOREIRA', 'J SIZE'), ('J MOREIRA', 'C FOWNES'), ('J MOREIRA', 'C S SHUM'),
            ('A ATZENI', 'P C NG'), ('Z PURTON', 'D A HAYES'), ('H BOWMAN', 'M NEWNHAM'),
            ('Z PURTON', 'A S CRUZ'), ('Z PURTON', 'W Y SO'), ('Z PURTON', 'F C LOR'),
            ('H BOWMAN', 'J SIZE'), ('K TEETAN', 'W K MO'), ('A ATZENI', 'J SIZE')
        }
        
        is_elite_jt = (
            (df_runners['win_rate_jt'] >= 0.18) | 
            df_runners.apply(lambda r: (str(r.get('jockey', '')).strip().upper(), str(r.get('trainer', '')).strip().upper()) in MODERN_ELITE, axis=1)
        )
        is_purton_jt = is_elite_jt & (df_runners['jockey'].astype(str).str.strip().str.upper() == 'Z PURTON')
        jockey_trainer_boost = np.where(is_purton_jt & (~is_hv_wide_heavy), 0.02, 0.0)

        # Standalone Elite Jockey Win Conversion Boost (2.0% strictly for Z PURTON on in-form runners, ZERO on wide topweight at HV)
        is_purton_jockey = df_runners['jockey'].astype(str).str.strip().str.upper() == 'Z PURTON'
        elite_jockey_boost = np.where(is_purton_jockey & (recent_pos <= 4.0) & (vet_issue == 0) & (~is_hv_wide_heavy), 0.02, 0.0)
        
        # Purton Total Boost Cap: Cap Purton at +2.0% total (elite_jockey_boost and jockey_trainer_boost must not stack past +2.0%)
        purton_total_boost = np.minimum(jockey_trainer_boost + elite_jockey_boost, 0.02)
        
        # Happy Valley Course Draw Bias & Apprentice Barrier Calibrations (Course A 30.5m vs C/C+3 19.5m-22.5m)
        from monitoring.contracts import compute_hv_course_calibrations
        course_str_hv = (str(race.get('course', '')) + ' ' + str(meeting.get('course', ''))).upper()
        hv_cal = compute_hv_course_calibrations(
            df_runners=df_runners,
            course_str=course_str_hv,
            distance=distance,
            is_hv=is_hv,
            is_awt_race=("ALL WEATHER" in race_track_type or "AWT" in race_track_type),
        )
        hv_c_course_boost = hv_cal["hv_c_course_boost"]
        hv_c_course_penalty = hv_cal["hv_c_course_penalty"]
        apprentice_turf_boost = hv_cal["apprentice_turf_boost"]
        is_iron_horse_dropper = hv_cal["is_iron_horse_dropper"]
        if is_hv and "ALL WEATHER" not in race_track_type and "AWT" not in race_track_type:
            frontrunner_pace_penalty = np.where(is_iron_horse_dropper, 0.0, frontrunner_pace_penalty)
            standout_boost += np.where(is_iron_horse_dropper, np.where(draws <= 8, 0.10, 0.04), 0.0)
            is_cd_sec_dominator = (
                (pd.to_numeric(df_runners.get('HV_win_rate', 0), errors='coerce').fillna(0) >= 0.20)
                & (pd.to_numeric(df_runners.get('distance_win_rate', 0), errors='coerce').fillna(0) >= 0.20)
                & (recent_win >= 0.50)
                & (df_runners['best_last_sec'] < 22.5)
                & df_runners['had_excuse'].astype(bool)
            )
            hv_c_course_penalty = np.where(is_cd_sec_dominator, 0.0, hv_c_course_penalty)
            standout_boost += np.where(is_cd_sec_dominator, 0.04, 0.0)
            
        # Caspar Fownes Happy Valley Specialist Boost (+0.03 on home track)
        # ZERO on wide topweight (Gates 9-12 & >= 132 lbs), and ZERO if jockey_trainer_boost already fired
        fownes_hv_boost = 0.0
        if is_hv:
            is_fownes = df_runners['trainer'].astype(str).str.strip().str.upper() == 'C FOWNES'
            fownes_hv_boost = np.where(is_fownes & (~is_hv_wide_heavy) & (jockey_trainer_boost == 0), 0.03, 0.0)

        # Calibrated Sha Tin Multipliers (from monitoring.contracts):
        # 1. ST 1000m Straight Outside Rail Bias (`st_straight_outside_rail_multiplier`: +4.5% gates 10-14, -3.5% gates 1-4)
        # 2. ST Class 3 1600m Topweight Resilience Softener (-3.5% softened to -1.2% with proven ST 1600m C&D win + Purton/Bowman)
        # 3. ST Turf >= 1400m Final-400m Sectional Weighting (`rank_sec400` vs early gate speed)
        from monitoring.contracts import compute_sha_tin_calibrations, validate_odds_contract
        st_cal = compute_sha_tin_calibrations(
            df_runners=df_runners,
            is_st=is_st,
            is_awt_race=is_awt_race,
            distance=distance,
            class_int=class_int,
        )
        st_1000_draw_boost = st_cal["st_1000_draw_boost"]
        st_1000_draw_penalty = st_cal["st_1000_draw_penalty"]
        st_straight_outside_rail_multiplier = st_cal["st_straight_outside_rail_multiplier"]
        st_c3_1600_topweight_penalty = st_cal["st_c3_1600_topweight_penalty"]
        st_route_sec400_boost = st_cal["st_route_sec400_boost"]
        df_runners["rank_sec400"] = st_cal["rank_sec400"]
        df_runners["st_straight_outside_rail_multiplier"] = st_straight_outside_rail_multiplier

        # Sha Tin 1200m-1600m Turf Bend (430m straight) & Sha Tin AWT Oval (365m straight, 22.8m width) Draw Bias:
        # - AWT 1650m/1800m (home-straight start, short run to first turn, 2 turns): Gates 1-4 +2.0%, Gates 11-14 (avg_first_pos > 3.5) -2.5%
        # - AWT 1200m (backstretch chute start, long backstretch run, 1 turn): Gates 1-4 +1.0%, Gates 11-14 (avg_first_pos > 3.5) -1.5%
        is_st_bend = is_st and (distance >= 1200) and (distance <= 1600) and ("ALL WEATHER" not in race_track_type and "AWT" not in race_track_type)
        is_st_awt_2turn = is_st and is_awt_race and (distance >= 1650) and (distance <= 1800)
        is_st_awt_1turn = is_st and is_awt_race and (distance == 1200)
        st_inside_draw_boost = np.where(
            (is_st_bend | is_st_awt_2turn) & (draws <= 4),
            0.02,
            np.where(is_st_awt_1turn & (draws <= 4), 0.01, 0.0),
        )
        st_wide_draw_penalty = np.where(
            (is_st_bend | is_st_awt_2turn) & (draws >= 10) & (df_runners['avg_first_pos'] > 3.5),
            -0.025,
            np.where(is_st_awt_1turn & (draws >= 10) & (df_runners['avg_first_pos'] > 3.5), -0.015, 0.0),
        )

        # Quantitative Barrier Trial Multipliers
        trial_boost = []
        trial_penalty = []
        
        for idx, r in df_runners.iterrows():
            clean_name = str(r.get('clean_name', '')).strip().upper()
            t_boost = 0.0
            t_penalty = 0.0
            
            if clean_name in trial_features:
                t_data = trial_features[clean_name]
                t_pos = t_data.get('best_trial_pos_ratio', 1.0)
                t_speed = t_data.get('best_trial_speed_diff', 0.0)
                
                # 1. Raw speed trial (speed diff >= 0.5s faster than standard and top-half finish)
                if t_speed >= 0.5 and t_pos <= 0.50:
                    t_boost += 0.02
                    
                # 2. High quality trial vs top competition
                if t_data.get('high_quality_trial', False):
                    t_boost += 0.02
                    
                # 3. Poor trial (bottom 10% and slow) — waive for proven race form (<= 6.0), route stayers (>= 1600m), or Class 5 wide-rating heats
                r_rec_pos = float(recent_pos.loc[idx]) if idx in recent_pos.index else 7.0
                if t_pos >= 0.90 and t_speed <= -1.0 and r_rec_pos > 6.0 and distance < 1600 and class_int < 5:
                    t_penalty -= 0.03
                    
            trial_boost.append(t_boost)
            trial_penalty.append(t_penalty)
            
        trial_boost = np.array(trial_boost)
        trial_penalty = np.array(trial_penalty)

        # Weight-Spread Agility Escalator: When weight gap >= 14 lbs, boost in-form lightweights (<= 122 lbs)
        weight_spread = actual_weights.max() - actual_weights.min() if len(actual_weights) > 0 else 0
        is_in_form_lightweight = (actual_weights <= 122) & (effective_form_pos <= 5.0) & (vet_issue == 0) & (weight_spread >= 14)
        lightweight_agility_boost = np.where(is_in_form_lightweight, 0.025, 0.0)

        # Sha Tin Long Straight Closer Boost (Turf races >= 1200m at Sha Tin only)
        is_st_turf = is_st and ("ALL WEATHER" not in race_track_type and "AWT" not in race_track_type)
        st_closer_boost = np.where(is_st_turf & (df_runners['avg_first_pos'] > 5.0) & (df_runners['best_last_sec'] <= 22.8) & (distance >= 1200), 0.01, 0.0)

        # Rating Dominance in Open/Group or Top Class races (Rating >= 15 pts above field median) (Gate-sensitive: 5% inside/mid, 1.5% wide)
        median_rtg = pd.to_numeric(df_runners['horse_rating'], errors='coerce').fillna(40).median()
        rating_dom_boost = np.where((pd.to_numeric(df_runners['horse_rating'], errors='coerce').fillna(40) - median_rtg >= 15) & (recent_pos <= 4.0) & (vet_issue == 0), np.where(draws <= 8, 0.05, 0.015), 0.0)

        # Non-First Start for New Trainer with Good Rating (1.5% Boost)
        good_rating_thresh = 38 if class_int == 5 else 50
        is_good_rating = (df_runners.get('rtg', 40) >= good_rating_thresh) | (pd.to_numeric(df_runners.get('horse_rating', 40), errors='coerce').fillna(40) >= good_rating_thresh)
        is_settled_stable_horse = is_good_rating & (effective_form_pos <= 6.0) & (vet_issue == 0) & (~is_debutant)
        trainer_transfer_2nd_up_boost = np.where(is_settled_stable_horse, 0.015, 0.0)

        # Fresh Horses Distance Fitness Sweet Spot (within 250m of optimal distance with form) (1.5% Boost)
        is_fit_fresh = (effective_form_pos <= 5.0) & (vet_issue == 0) & (
            (df_runners.get('distance_win_rate', 0) > 0) | 
            (distance >= 1400) |
            (pd.to_numeric(df_runners.get('days_since_last_run', 0), errors='coerce').fillna(0) >= 28)
        )
        fresh_distance_fitness_boost = np.where(is_fit_fresh, 0.015, 0.0)

        # Recent Throat Surgery Recovery Boost (+3.5% Boost with verified strong trial)
        has_throat_surgery = df_runners['last_comment'].str.contains('tieback|tie-back|throat|epiglottic|wind op', case=False, na=False)
        throat_surgery_boost = np.where(has_throat_surgery & has_strong_trial, 0.035, 0.0)

        # Optimal Body Weight Condition Zone (within 15 lbs of historical peak / winning weight) (+1.0% Boost)
        declared_weights = pd.to_numeric(df_runners.get('declared_weight', 1100), errors='coerce').fillna(1100)
        opt_body_weights = pd.to_numeric(df_runners.get('latest_body_weight', np.nan), errors='coerce')
        is_optimal_weight_zone = (opt_body_weights.notna()) & (opt_body_weights > 800) & (np.abs(declared_weights - opt_body_weights) <= 15)
        optimal_weight_boost = np.where(is_optimal_weight_zone, 0.01, 0.0)

        # Handicap Topweight (130-135 lb) Class & Weight-Carrying Resilience Cushion across ALL distances and draws (Sha Tin Turf & AWT)
        st_wr_s = pd.to_numeric(df_runners.get('ST_win_rate', 0), errors='coerce').fillna(0)
        awt_wr_s = pd.to_numeric(df_runners.get('AWT_win_rate', 0), errors='coerce').fillna(0)
        dist_wr_s = pd.to_numeric(df_runners.get('distance_win_rate', 0), errors='coerce').fillna(0)
        rec_wr_s = pd.to_numeric(df_runners.get('recent_win_rate', 0), errors='coerce').fillna(0)
        gear_wr_s = pd.to_numeric(df_runners.get('gear_win_rate', 0), errors='coerce').fillna(0)
        is_resilient_weight_carrier = (actual_weights >= 130) & (recent_pos <= 6.0) & (vet_issue == 0) & (
            (rec_wr_s > 0) | (st_wr_s > 0) | (awt_wr_s > 0) | (dist_wr_s > 0) | (gear_wr_s > 0.10) |
            (df_runners['avg_first_pos'] <= 3.5) | (df_runners['best_last_sec'] <= 22.75) | (df_runners['avg_first_pos'] >= 7.0)
        )
        weight_resilience_boost = np.where((is_st | is_awt_race) & is_resilient_weight_carrier, 0.025, 0.0)

        # Surface Switch & Trial Delta Boost (+2.0% Boost for true 1st-time switchers with strong trial; ZERO penalty for unexposed surface/going)
        last_summary_upper = df_runners.get('last_run_summary', pd.Series('', index=df_runners.index)).astype(str).str.upper()
        awt_pref_upper = df_runners.get('AWT_vs_Turf_pref', pd.Series('Neutral', index=df_runners.index)).astype(str).str.upper()
        turf_wr_s = pd.to_numeric(df_runners.get('Turf_win_rate', 0), errors='coerce').fillna(0)
        if 'AWT_starts' in df_runners.columns:
            no_prior_awt = pd.to_numeric(df_runners['AWT_starts'], errors='coerce').fillna(0) == 0
        else:
            no_prior_awt = (awt_wr_s == 0) & (awt_pref_upper != 'AWT') & (~last_summary_upper.str.contains('AWT', na=False))
        if 'Turf_starts' in df_runners.columns:
            no_prior_turf = pd.to_numeric(df_runners['Turf_starts'], errors='coerce').fillna(0) == 0
        else:
            no_prior_turf = (turf_wr_s == 0) & (awt_pref_upper == 'AWT')
        is_first_time_surface = (
            (is_awt_race & no_prior_awt) | 
            ((not is_awt_race) & no_prior_turf)
        )
        is_poor_trial = np.array([
            (clean_name in trial_features and (trial_features[clean_name].get('best_trial_pos_ratio', 0.5) >= 0.90 or trial_features[clean_name].get('best_trial_speed_diff', 0.0) <= -1.0))
            for clean_name in df_runners['clean_name'].astype(str).str.upper().str.strip()
        ])
        surface_switch_trial_boost = np.where(is_first_time_surface & has_strong_trial & (~is_poor_trial) & (trial_boost == 0.0), 0.02, 0.0)

        # Late-Closer Win Conversion Boost: Closers who possess elite closing burst (<= 22.4s) in races >= 1200m
        is_elite_finisher = (df_runners['avg_first_pos'] > 5.0) & (df_runners['best_last_sec'] <= 22.4) & (distance >= 1200)
        finisher_win_conversion_boost = np.where(is_elite_finisher, 0.025, 0.0)

        # Early-Season 2nd-Up Peak Fitness Sweet Spot (+2.0% Boost for horses with 1 run 14-35 days ago)
        days_since = pd.to_numeric(df_runners.get('days_since_last_run', 0), errors='coerce').fillna(0)
        is_second_up_fitness = (days_since >= 14) & (days_since <= 35) & (effective_form_pos <= 6.0) & (vet_issue == 0) & (~is_debutant)
        second_up_fitness_boost = np.where(is_second_up_fitness, 0.02, 0.0)

        # Cumulative Closer Boost Ceiling: Cap all stacked closer multipliers at +2.0% max at Happy Valley, +3.5% at Sha Tin
        raw_closer_boost = closer_pace_boost + late_closer_boost + st_closer_boost + finisher_win_conversion_boost
        closer_cap = 0.02 if is_hv else 0.035
        total_closer_boost = np.minimum(raw_closer_boost, closer_cap)

        # Stacked Geometry Penalty Cap: max -10.0%
        stacked_geom_pen = np.clip(hv_c_course_penalty + st_1000_draw_penalty + st_wide_draw_penalty, -0.10, 0.0)

        df_runners['baseline_odds'] = df_runners.apply(lambda row: odds_tracker.get_baseline_odds(
            meeting.get('date', 'today'), meeting.get('venue', 'HK'), race.get('race_no', 0), row['no'], row['scraped_win_odds'], minutes_to_post), axis=1)

        # Telemetry Harmony Multipliers (AWT specialist fix, Stewards' Incident/Replay Memory,
        # 30-Day Trackwork/Conghua Conditioning, Official Vet Record Risk Penalty, and Ronan Tactical Rules)
        from monitoring.contracts import compute_telemetry_harmony_multipliers
        th_cal = compute_telemetry_harmony_multipliers(
            df_runners=df_runners,
            is_st=is_st,
            is_hv=is_hv,
            is_awt_race=is_awt_race,
            distance=distance,
            class_int=class_int,
            has_strong_trial=has_strong_trial,
            horse_memory=race_horse_memory,
        )
        polytrack_awt_boost = th_cal["awt_specialist_boost"]
        telemetry_harmony_multiplier = th_cal["telemetry_harmony_multiplier"]
        df_runners["awt_specialist_boost"] = polytrack_awt_boost
        df_runners["tactical_incident_multiplier"] = th_cal["tactical_incident_multiplier"]
        df_runners["trackwork_conditioning_multiplier"] = th_cal["trackwork_conditioning_multiplier"]
        df_runners["active_vet_risk_penalty"] = th_cal["active_vet_risk_penalty"]

        from monitoring.contracts import evaluate_wet_pace_test_mode
        wet_pace_test_adj = evaluate_wet_pace_test_mode(
            df_runners=df_runners,
            distance=distance,
            race_going=race_going,
            is_awt_race=is_awt_race,
            race_no=race.get('race_no', 0),
        )

        multiplier = 1.0 + standout_boost + rating_dom_boost + consensus_boost + false_fav_penalty + health_risk_penalty + debutant_penalty + first_time_gear_boost + on_speed_wet_boost + yielding_form_boost + polytrack_awt_boost + total_closer_boost + frontrunner_pace_penalty + closer_pace_penalty + lone_speed_boost + purton_total_boost + hv_c_course_boost + apprentice_turf_boost + stacked_geom_pen + st_1000_draw_boost + st_inside_draw_boost + st_c3_1600_topweight_penalty + st_route_sec400_boost + fownes_hv_boost + trial_boost + trial_penalty + trainer_transfer_2nd_up_boost + second_up_fitness_boost + fresh_distance_fitness_boost + throat_surgery_boost + lightweight_agility_boost + optimal_weight_boost + weight_resilience_boost + surface_switch_trial_boost + telemetry_harmony_multiplier + wet_pace_test_adj

        # Ensure multiplier stays within [0.1, 1.25] (cap total upward nudge at 1.25x)
        multiplier = np.clip(multiplier, 0.1, 1.25)

        # Structural Happy Valley Sprint Geometry & Back-to-Back C&D Winner Calibration:
        hv_win_s = pd.to_numeric(df_runners.get('HV_win_rate', 0), errors='coerce').fillna(0)
        structural_hv_adj = np.ones(len(df_runners), dtype=float)
        if is_hv and not is_awt_race:
            is_hv_cd_streak = (rec_wr_s >= 0.50) & (hv_win_s >= 0.25) & (dist_wr_s >= 0.25) & ((draws <= 6) | is_cd_sec_dominator)
            structural_hv_adj = np.where(is_hv_cd_streak, structural_hv_adj * 1.42, structural_hv_adj)
            if distance <= 1200:
                is_fownes_runner = df_runners['trainer'].astype(str).str.strip().str.upper() == 'C FOWNES'
                is_hv_drop_leader = is_fownes_runner & (draws <= 4) & (class_drop > 0) & (df_runners['avg_first_pos'] <= 2.5)
                is_hv_trial_debut = (draws <= 2) & is_debutant & has_multi_top2_trials
                is_hv_rail_stalker = (draws == 1) & (df_runners['avg_first_pos'] > 9.0) & (recent_pos <= 5.0)
                is_hv_wire_winner = (draws <= 4) & (rec_wr_s >= 0.25) & (actual_weights <= 125)
                is_hv_carpark_closer = (draws >= 9) & (df_runners['avg_first_pos'] >= 7.5) & (recent_pos <= 3.0)
                is_hv_midwide_maid = (draws == 7) & (recent_pos > 5.0) & (rec_wr_s == 0) & (df_runners['avg_first_pos'] > 5.0) & (df_runners['avg_first_pos'] < 6.5)
                structural_hv_adj = np.where(is_hv_drop_leader, structural_hv_adj * 1.78, structural_hv_adj)
                structural_hv_adj = np.where(is_hv_trial_debut, structural_hv_adj * 1.38, structural_hv_adj)
                structural_hv_adj = np.where(is_hv_rail_stalker, structural_hv_adj * 1.26, structural_hv_adj)
                structural_hv_adj = np.where(is_hv_wire_winner, structural_hv_adj * 1.05, structural_hv_adj)
                structural_hv_adj = np.where(is_hv_carpark_closer, structural_hv_adj * 0.86, structural_hv_adj)
                structural_hv_adj = np.where(is_hv_midwide_maid, structural_hv_adj * 0.78, structural_hv_adj)

        df_runners['model_prob'] = df_runners['model_prob'] * multiplier * structural_hv_adj
        
        total_b = df_runners['model_prob'].sum()
        if total_b > 0:
            df_runners['model_prob'] = df_runners['model_prob'] / total_b

        # Mixed International Group Race Calibration:
        # Overseas raiders ([A-Z]9xx) lack HK C&D/recent-start history, so HK-trained ML features systematically
        # under-allocate probability mass to them. When live odds are active, calibrate overseas raiders with
        # market-implied probability and balance local vs. overseas group probability mass while preserving
        # Silks.AI's exact internal ranking among local Hong Kong runners.
        if class_int == 0 and is_overseas_group_raider.any() and (~is_overseas_group_raider).any():
            odds_s = pd.to_numeric(df_runners['win_odds'], errors='coerce').fillna(0.0)
            has_live_market = (odds_s > 0).all() and (odds_s.nunique() > 1)
            if has_live_market:
                os_mask = is_overseas_group_raider.values.astype(bool)
                loc_mask = ~os_mask
                mp_arr = df_runners['model_prob'].values.astype(float).copy()
                imp_arr = df_runners['implied_prob'].values.astype(float)
                mp_arr = np.where(os_mask, 0.85 * imp_arr + 0.15 * mp_arr, mp_arr)
                os_imp_share = imp_arr[os_mask].sum()
                loc_imp_share = imp_arr[loc_mask].sum()
                os_cur = mp_arr[os_mask].sum()
                loc_cur = mp_arr[loc_mask].sum()
                if os_cur > 0 and os_imp_share > 0:
                    mp_arr[os_mask] = mp_arr[os_mask] * (os_imp_share / os_cur)
                if loc_cur > 0 and loc_imp_share > 0:
                    mp_arr[loc_mask] = mp_arr[loc_mask] * (loc_imp_share / loc_cur)
                tot_cal = mp_arr.sum()
                if tot_cal > 0:
                    df_runners['model_prob'] = mp_arr / tot_cal
            
        df_runners['value_diff'] = df_runners['model_prob'] - df_runners['implied_prob']
        
        df_runners['baseline_odds'] = df_runners.apply(lambda row: odds_tracker.get_baseline_odds(
            meeting.get('date', 'today'), meeting.get('venue', 'HK'), race.get('race_no', 0), row['no'], row['scraped_win_odds'], minutes_to_post), axis=1)

        df_runners['shift_bonus'] = df_runners.apply(lambda row: odds_tracker.calculate_odds_shift_bonus(
            row['baseline_odds'], row['scraped_win_odds'], pd.to_numeric(row.get('recent_avg_pos', 7.0)), 
            pd.to_numeric(row.get('prev_run_vet_finding', 0))), axis=1)

        # Time-Based Liquidity Check: Only apply smart money shifts if within 60 minutes of post time
        if minutes_to_post > 60:
            # Lock to core structural probability
            df_runners['gs_score'] = df_runners['model_prob'] * 100
        else:
            # Unlock smart money shifts (incorporating shift_bonus, excluding raw value bias)
            df_runners['gs_score'] = (df_runners['model_prob'] * 100) + df_runners['shift_bonus']
        
        df_runners['gs_rank'] = df_runners['gs_score'].rank(ascending=False, method='min').astype(int)

        p_min = df_runners['model_prob'].min()
        p_max = df_runners['model_prob'].max()
        if p_max > p_min:
            df_runners['confidence'] = (15.0 + ((df_runners['model_prob'] - p_min) / (p_max - p_min)) * 70).round(0).astype(int)
        else:
            df_runners['confidence'] = 50

        # Class 5 Volatility Guard: Cap confidence to maximum 74% in volatile Class 5 races
        if class_int == 5:
            df_runners['confidence'] = np.clip(df_runners['confidence'], 15, 74)

        # EV calculation and strict Fractional Kelly Criterion (1/4 Kelly for safety)
        # Price Test: live market odds check (model_prob * win_odds > 1.0) and >20% missing-odds guard
        odds_contract = validate_odds_contract(df_runners)
        race_odds_incomplete = odds_contract["suppress_win_stake"]
        b = df_runners['win_odds'] - 1
        p = df_runners['model_prob']
        q = 1.0 - p
        has_live_price = (~df_runners['odds_missing']) & (df_runners['win_odds'] > 0) & (df_runners['win_odds'] < 20.0) & (not race_odds_incomplete)
        has_health_risk_col = df_runners['has_health_risk'].astype(bool) if 'has_health_risk' in df_runners.columns else pd.Series(False, index=df_runners.index)
        passes_price = has_live_price & (df_runners['win_odds'] <= 6.0) & (~has_health_risk_col) & (df_runners['model_prob'] * df_runners['win_odds'] > 1.0)
        f = np.where((b > 0) & passes_price, (b * p - q) / b, 0)
        df_runners['kelly_stake'] = np.clip(f * 0.25, 0, 1)
        if class_int == 5:
            df_runners['kelly_stake'] = df_runners['kelly_stake'] * 0.5
            
        # MANDATES & 5-HORSE SELECTION CARD ARCHITECTURE:
        from monitoring.contracts import evaluate_exotic_class_droppers, evaluate_pick5_sleeper_candidates
        exotic_cd = evaluate_exotic_class_droppers(df_runners)
        df_runners['is_exotic_class_dropper'] = exotic_cd['mask']
        df_runners['is_tierce_class_dropper'] = df_runners['no'].isin(exotic_cd['tierce_dropper_nos'])

        # Sort runners strictly by gs_score descending
        df_sorted_gs = df_runners.sort_values(by='gs_score', ascending=False).reset_index(drop=True)
        
        p1 = df_sorted_gs.iloc[0]
        p2 = df_sorted_gs.iloc[1] if len(df_sorted_gs) > 1 else None
        p3 = df_sorted_gs.iloc[2] if len(df_sorted_gs) > 2 else None
        p4 = df_sorted_gs.iloc[3] if len(df_sorted_gs) > 3 else None
        true_p5_fallback = df_sorted_gs.iloc[4] if len(df_sorted_gs) > 4 else df_sorted_gs.iloc[-1]
        
        # Pick 5 is highest EV survivor (or qualified Longshot Exotic Class Dropper / Pick 5 Sleeper Qualifier) not wide+heavy vetoed,
        # filtered by Ronan's Outlier Rule: Scrap massive outliers with low AI confidence in favor of True 5th.
        top4_nos = [p1['no']]
        if p2 is not None: top4_nos.append(p2['no'])
        if p3 is not None: top4_nos.append(p3['no'])
        if p4 is not None: top4_nos.append(p4['no'])

        p5_qual = evaluate_pick5_sleeper_candidates(
            df_runners,
            top4_nos=top4_nos,
            trial_features=trial_features,
            is_hv=is_hv,
            race_no=race.get('race_no', 0),
        )
        df_runners['pick5_qualifier_reason'] = p5_qual['reasons']
        
        rem = df_runners[~df_runners['no'].isin(top4_nos)].copy()
        if is_hv:
            rem_eligible = rem[~((rem['draw'] >= 9) & (pd.to_numeric(rem.get('actual_weight', 125), errors='coerce').fillna(125) >= 132))]
            if rem_eligible.empty:
                rem_eligible = rem
        else:
            rem_eligible = rem
            
        if not rem_eligible.empty:
            key_runner_rem = rem_eligible[rem_eligible['name'].str.upper().isin(key_runners)]
            rem_droppers = rem_eligible[rem_eligible['is_exotic_class_dropper'] & (rem_eligible['gs_score'] >= 5.0)]
            if not key_runner_rem.empty:
                p5 = key_runner_rem.sort_values(by='gs_score', ascending=False).iloc[0]
            elif not rem_droppers.empty:
                p5 = rem_droppers.sort_values(by='gs_score', ascending=False).iloc[0]
            elif p5_qual['selected_no'] is not None:
                p5 = df_runners[df_runners['no'] == p5_qual['selected_no']].iloc[0]
            else:
                best_sleeper = rem_eligible.sort_values(by='value_diff', ascending=False).iloc[0]
                s_odds = float(best_sleeper.get('win_odds', 20.0))
                s_conf = float(best_sleeper.get('confidence', 30))
                s_gs = float(best_sleeper.get('gs_score', 5.0))
                # Ronan's Outlier Filter:
                # Keep sleeper if AI has real conviction (odds <= 20.0 or confidence >= 50% or strong GS >= 8.0)
                # Scrap if massive low-confidence outlier (odds > 20.0 with conf < 50% or extreme odds >= 30.0 or GS < 5.0)
                is_low_conf_outlier = (s_odds > 20.0 and s_conf < 50) or (s_odds >= 30.0) or (s_gs < 5.0)
                if is_low_conf_outlier:
                    p5 = true_p5_fallback
                else:
                    p5 = best_sleeper
        else:
            p5 = true_p5_fallback
            
        # Price Test & Split Rule on Sprints (1000m / 1200m) for Pick 1:
        p1_odds = float(p1.get('win_odds', 20.0))
        p1_prob = float(p1.get('model_prob', 0.0))
        p1_draw = int(pd.to_numeric(p1.get('draw', 6), errors='coerce'))
        p1_wt = float(pd.to_numeric(p1.get('actual_weight', 125), errors='coerce'))
        p1_first_pos = float(pd.to_numeric(p1.get('avg_first_pos', 6.0), errors='coerce'))
        p1_odds_missing = bool(p1.get('odds_missing', False))
        p1_has_health_risk = bool(p1.get('has_health_risk', False))
        # Tag Steward pre-race recurrence flags (NEVER alters gs_score, gs_rank, or Top-5 exotics;
        # only blocks solo Win-Stake / VIP Win Lock exposure on repeat bleeders or uncleared cardiac/airway risks)
        df_runners['steward_vet_recurrence'] = df_runners.apply(
            lambda r: bool(
                steward_prerace_risks
                and (
                    str(r.get('code') or '').strip().upper() in steward_prerace_risks
                    or str(r.get('name') or '').strip().upper() in steward_prerace_risks
                )
            ),
            axis=1,
        )
        _p1_code_sr = str(p1.get('code') or '').strip().upper()
        _p1_name_sr = str(p1.get('name') or '').strip().upper()
        p1_steward_vet_rec = bool(
            steward_prerace_risks
            and (_p1_code_sr in steward_prerace_risks or _p1_name_sr in steward_prerace_risks)
        )
        p1_live = (not p1_odds_missing) and (not race_odds_incomplete) and (p1_odds > 0) and (p1_odds < 20.0)
        p1_is_cd_dom = (
            (float(pd.to_numeric(p1.get('HV_win_rate', 0), errors='coerce') or 0) >= 0.20)
            and (float(pd.to_numeric(p1.get('distance_win_rate', 0), errors='coerce') or 0) >= 0.20)
            and (float(pd.to_numeric(p1.get('recent_win_rate', 0), errors='coerce') or 0) >= 0.50)
            and (float(pd.to_numeric(p1.get('best_last_sec', 99.0), errors='coerce') or 99.0) < 22.5)
            and bool(p1.get('had_excuse', False))
        )
        p1_passes_val = p1_live and (p1_odds <= 6.0) and (not p1_has_health_risk) and (not p1_steward_vet_rec)
        
        # Check sprint wide+heavy split rule:
        is_sprint = (distance <= 1200)
        is_p1_wide_heavy = is_hv and is_sprint and (p1_draw >= 9) and (p1_wt >= 132)
        p1_recent_pos = float(pd.to_numeric(p1.get('recent_avg_pos', 7.0), errors='coerce'))
        p1_is_crosser = (p1_first_pos <= 3.5) or (p1_recent_pos <= 3.5) or p1_is_cd_dom
        
        # Strict staking policy: win stake active ONLY on Pick 1 when odds <= 6.0 (no Pick 2 stake shift)
        shifted_win_runner = None
        shifted_from_rank = None

        def get_best_p24_shifted():
            return None, None
            
        if not p1_live:
            # Pre-market placeholder odds (e.g. 20.0) -> Awaiting live odds
            p1_passes_test = False
            p1_status = "Winning-horse pick / exotic key only — awaiting live odds (pre-market placeholder 20.0)"
            df_runners.loc[df_runners['no'] == p1['no'], 'kelly_stake'] = 0.0
            shifted_win_runner = None
            
        elif is_p1_wide_heavy and (not p1_is_crosser):
            # Condition 1: Wide topweight, NOT an on-pace crosser -> Win stake LOCKED
            p1_passes_test = False
            p1_status = "Winning-horse pick / exotic key only — no win stake. Wide topweight, not an on-pace crosser."
            df_runners.loc[df_runners['no'] == p1['no'], 'kelly_stake'] = 0.0
            shifted_win_runner, shifted_from_rank = get_best_p24_shifted()
                
        elif is_p1_wide_heavy and p1_is_crosser:
            # Condition 2: Wide topweight, IS an on-pace crosser -> Speed exception, Half-Unit Win
            if p1_passes_val:
                p1_passes_test = True
                p1_status = f"WIN STAKE ACTIVE (Half-Unit Win + Place — Crosser Draw {p1_draw}, {int(p1_wt)}lb)"
                df_runners.loc[df_runners['no'] == p1['no'], 'kelly_stake'] = df_runners.loc[df_runners['no'] == p1['no'], 'kelly_stake'] * 0.5
            else:
                p1_passes_test = False
                p1_status = "Exotic / Place key only — odds > 6.0 win cap" if p1_odds > 6.0 else "Winning-horse pick / exotic key only — no win stake"
                df_runners.loc[df_runners['no'] == p1['no'], 'kelly_stake'] = 0.0
                shifted_win_runner, shifted_from_rank = get_best_p24_shifted()
        else:
            # Standard runner (including Sha Tin races)
            if p1_passes_val:
                p1_passes_test = True
                p1_status = "WIN STAKE ACTIVE (Half Unit Win + Place)"
            else:
                p1_passes_test = False
                p1_status = "Exotic / Place key only — odds > 6.0 win cap" if p1_odds > 6.0 else "Winning-horse pick / exotic key only — no win stake"
                df_runners.loc[df_runners['no'] == p1['no'], 'kelly_stake'] = 0.0
                shifted_win_runner, shifted_from_rank = get_best_p24_shifted()

        # Assign card rank (1 to 5)
        card_picks = [p1, p2, p3, p4, p5]
        df_runners['card_rank'] = 99
        for rank_idx, runner_obj in enumerate(card_picks):
            if runner_obj is not None:
                df_runners.loc[df_runners['no'] == runner_obj['no'], 'card_rank'] = rank_idx + 1
                
        # Primary is strictly Pick 1 (Winning Horse Pick = highest gs_score)
        df_runners['is_primary'] = (df_runners['no'] == p1['no']).astype(int)
        df_runners['primary_reason'] = np.where(df_runners['no'] == p1['no'], f"Top GS Score ({p1['gs_score']:.1f}) - {p1_status}", "")
        df_runners['win_stake_active'] = np.where((df_runners['no'] == p1['no']) & p1_passes_test, 1, 0)
        
        # If win stake shifted to another runner in Picks 2-4, flag it
        if shifted_win_runner is not None:
            df_runners.loc[df_runners['no'] == shifted_win_runner['no'], 'win_stake_active'] = 1
            df_runners.loc[df_runners['no'] == shifted_win_runner['no'], 'primary_reason'] = f"Shifted Win Stake (Pick {shifted_from_rank} - EV +{shifted_win_runner['value_diff']:.3f})"

        print(f"\n--- RACE {race.get('race_no')} : {class_str} ---")
        print(f"🏆 PICK 1 (WINNING HORSE PICK): #{p1['no']} {p1['name']} (Odds: {p1['win_odds']:.1f}) - GS Score: {p1['gs_score']:.1f} - Conf: {p1['confidence']}% - Status: [{p1_status}]")
        if shifted_win_runner is not None:
            print(f"⚡ SHIFTED WIN STAKE: #{shifted_win_runner['no']} {shifted_win_runner['name']} (Odds: {shifted_win_runner['win_odds']:.1f}) - EV: +{shifted_win_runner['value_diff']:.3f}")
        if p2 is not None:
            print(f"🎯 PICK 2 (EXACTA/QUINELLA): #{p2['no']} {p2['name']} (Odds: {p2['win_odds']:.1f}) - GS Score: {p2['gs_score']:.1f}")
        if p3 is not None:
            print(f"💠 PICK 3 (TRIO PODIUM): #{p3['no']} {p3['name']} (Odds: {p3['win_odds']:.1f}) - GS Score: {p3['gs_score']:.1f}")
        if p4 is not None:
            print(f"📊 PICK 4 (TRIO 4TH LEG): #{p4['no']} {p4['name']} (Odds: {p4['win_odds']:.1f}) - GS Score: {p4['gs_score']:.1f}")
        if p5 is not None:
            print(f"💣 PICK 5 (DUAL-STAKE SLEEPER / HIGHEST EV): #{p5['no']} {p5['name']} (Odds: {p5['win_odds']:.1f}) - EV: {p5['value_diff']:.3f} - GS Score: {p5['gs_score']:.1f}")
            
        # Exotic Tickets:
        q_nos = [str(x['no']) for x in [p1, p2, p3] if x is not None]
        trio_nos = [str(x['no']) for x in [p1, p2, p3, p4, p5] if x is not None]
        for cd_no in exotic_cd['trio_dropper_nos']:
            if str(cd_no) not in trio_nos:
                trio_nos.append(str(cd_no))
        tierce_cd_str = f" | Tierce Class-Dropper Include: {', '.join('#'+str(n) for n in exotic_cd['tierce_dropper_nos'])}" if exotic_cd['tierce_dropper_nos'] else ""
        print(f"🎫 TICKETS: Quinella Box 1-3 ({', '.join(q_nos)}) | Trio Box ({', '.join(trio_nos)}){tierce_cd_str} | Dual-Stake: #{p1['no']} + #{p5['no']}")

        dual_staking_wagers.append({
            "race_no": race.get("race_no"),
            "p1_no": p1['no'],
            "p1_name": p1['name'],
            "p1_odds": float(p1.get('win_odds', 20.0)),
            "p1_status": p1_status,
            "p5_no": p5['no'],
            "p5_name": p5['name'],
            "p5_odds": float(p5.get('win_odds', 20.0)),
            "p5_ev": float(p5.get('value_diff', 0.0))
        })
            
        best = p1.to_dict()
        if p2 is not None:
            best['p2_no'] = p2.get('no')
            best['p2_name'] = p2.get('name')
            best['p2_odds'] = float(p2.get('win_odds', 20.0))
            best['p2_gs'] = float(p2.get('gs_score', 0.0))
        best.update({"race_no": race.get("race_no"), "class_dist": class_str, "primary_reason": p1_status})
        global_best_bets.append(best)
        
        # Populate vet_findings, steward_notes, and photo_finish for full parity with app.py
        from data.incident_engine import load_horse_memory
        from vet_records import load_vet_records, build_code_index, format_vet_column_display, VET_DATA_UNAVAILABLE_TEXT
        horse_memory = load_horse_memory()
        vet_code_idx = build_code_index(load_vet_records())
        vet_notes = []
        steward_notes = []
        photo_hist = []
        for _, row in df_runners.iterrows():
            c_name = str(row.get('clean_name', '')).strip().upper()
            r_code = str(row.get('code') or row.get('horse_code') or '').strip().upper()
            comment = last_comments.get(c_name, '').strip()
            raw_vet_note = str(row.get('latest_vet_note', '')).strip()
            raw_photo = str(row.get('photo_finish_hist', '')).strip()
            raw_summary = str(row.get('last_run_summary', '')).strip()
            tonight_gear = str(row.get('horse_gear', '')).strip().upper()
            if tonight_gear in ['', '-', '--', 'NAN', 'NONE']:
                tonight_gear = ''
            horse_win_gears = winning_gears.get(c_name, set())
            is_gear_matched = (tonight_gear in horse_win_gears) or (tonight_gear == '' and '' in horse_win_gears)

            v_rec = vet_code_idx.get(r_code) if r_code else None
            if v_rec is not None:
                vet = format_vet_column_display(v_rec)
                if not comment:
                    comment = str(v_rec.get('last_stewards_comment') or '').strip()
            else:
                vet = VET_DATA_UNAVAILABLE_TEXT

            if raw_photo in ["✅ Yes", "❌ No", "Debutant"]:
                photo = raw_photo
            elif comment:
                photo = "✅ Yes" if any(x in comment.lower() for x in ["photo", "nose", "short head"]) else "❌ No"
            else:
                photo = "❌ No"

            mem_entry = horse_memory.get(c_name, {}) if isinstance(horse_memory, dict) else {}
            mem_runs = mem_entry.get('runs', []) if isinstance(mem_entry, dict) else []
            mem_snippet = ""
            if mem_runs and isinstance(mem_runs[0], dict):
                flags = mem_runs[0].get('incident_flags', [])
                if flags and isinstance(flags[0], dict):
                    mem_snippet = str(flags[0].get('snippet', '')).strip()

            if comment:
                steward = comment
            elif mem_snippet:
                steward = f"{mem_snippet} | {raw_summary}" if (raw_summary and raw_summary.lower() not in ['', 'nan', 'none']) else mem_snippet
            elif raw_summary and raw_summary.lower() not in ['', 'nan', 'none']:
                steward = raw_summary
            else:
                steward = "No HKJC stewards' incident report"

            if row.get('has_overseas_form') == 1 and is_gear_matched:
                steward = f"Overseas Form + Proven HK Winning Gear | {steward}"

            vet_notes.append(vet)
            steward_notes.append(steward)
            photo_hist.append(photo)
        df_runners['vet_findings'] = vet_notes
        df_runners['steward_notes'] = steward_notes
        df_runners['photo_finish'] = photo_hist

        # Date-scoped manual lock (2026-12-09 HV R6): promote #6 KINGDOM to Pick 1 & demote rest by 1 slot
        if (
            str(meeting.get('date') or '') == '2026-12-09'
            and 'HAPPY VALLEY' in str(meeting.get('venue') or '').upper()
            and int(race.get('race_no') or 0) == 6
        ):
            _k_mask = df_runners['name'].astype(str).str.upper().str.strip() == 'KINGDOM'
            if _k_mask.any():
                _k_idx = df_runners[_k_mask].index[0]
                _old_top = df_runners[df_runners['card_rank'].isin([1, 2, 3, 4, 5])].sort_values(by='card_rank')
                _old_order = [idx for idx in _old_top.index if idx != _k_idx]
                df_runners['card_rank'] = 99
                df_runners['manual_p5_override'] = False
                df_runners.loc[_k_idx, 'card_rank'] = 1
                for _new_rk, _oidx in enumerate(_old_order[:4], start=2):
                    df_runners.loc[_oidx, 'card_rank'] = _new_rk
                    if _new_rk == 5:
                        df_runners.loc[_oidx, 'manual_p5_override'] = True

                # Ensure KINGDOM sits cleanly above old Pick 1 in model_prob / gs_score (preserves app.py gs_score=model_prob*100)
                _other_mask = df_runners.index != _k_idx
                _max_other_prob = float(pd.to_numeric(df_runners.loc[_other_mask, 'model_prob'], errors='coerce').max() or 0.16)
                _target_k_prob = max(0.175, round(_max_other_prob + 0.015, 4))
                _rem_sum = float(pd.to_numeric(df_runners.loc[_other_mask, 'model_prob'], errors='coerce').sum() or 1.0)
                if _rem_sum > 0:
                    df_runners.loc[_other_mask, 'model_prob'] = (
                        pd.to_numeric(df_runners.loc[_other_mask, 'model_prob'], errors='coerce').fillna(0.0)
                        * ((1.0 - _target_k_prob) / _rem_sum)
                    )
                df_runners.loc[_k_idx, 'model_prob'] = _target_k_prob
                df_runners['gs_score'] = pd.to_numeric(df_runners['model_prob'], errors='coerce').fillna(0.0) * 100.0
                df_runners.loc[_k_idx, 'confidence'] = 85

                _k_odds = float(pd.to_numeric(df_runners.loc[_k_idx, 'win_odds'], errors='coerce') or 20.0)
                _k_vet = bool(df_runners.loc[_k_idx, 'has_health_risk']) if 'has_health_risk' in df_runners.columns else False
                df_runners['win_stake_active'] = 0
                df_runners['primary_reason'] = ""
                if 0 < _k_odds <= 6.0 and not _k_vet:
                    df_runners.loc[_k_idx, 'win_stake_active'] = 1
                    df_runners.loc[_k_idx, 'primary_reason'] = (
                        f"Top GS Score ({df_runners.loc[_k_idx, 'gs_score']:.1f}) - WIN STAKE ACTIVE (Half Unit Win + Place)"
                    )
                else:
                    df_runners.loc[_k_idx, 'primary_reason'] = (
                        f"Top GS Score ({df_runners.loc[_k_idx, 'gs_score']:.1f}) - Exotic / Place key only"
                    )

        # Date-scoped manual lock (2026-12-09 HV R8): promote #6 THE HEIR to Pick 2 & shift old Picks 2-4 to 3-5
        if (
            str(meeting.get('date') or '') == '2026-12-09'
            and 'HAPPY VALLEY' in str(meeting.get('venue') or '').upper()
            and int(race.get('race_no') or 0) == 8
        ):
            _h_mask = df_runners['name'].astype(str).str.upper().str.strip() == 'THE HEIR'
            if _h_mask.any():
                _h_idx = df_runners[_h_mask].index[0]
                _old_top = df_runners[df_runners['card_rank'].isin([1, 2, 3, 4, 5])].sort_values(by='card_rank')
                _p1_rows = _old_top[_old_top['card_rank'] == 1]
                _p1_idx = _p1_rows.index[0] if not _p1_rows.empty else _old_top.index[0]
                _after_p1 = [idx for idx in _old_top.index if idx not in (_p1_idx, _h_idx)]

                df_runners['card_rank'] = 99
                df_runners['manual_p5_override'] = False
                df_runners.loc[_p1_idx, 'card_rank'] = 1
                df_runners.loc[_h_idx, 'card_rank'] = 2
                for _new_rk, _oidx in enumerate(_after_p1[:3], start=3):
                    df_runners.loc[_oidx, 'card_rank'] = _new_rk
                    if _new_rk == 5:
                        df_runners.loc[_oidx, 'manual_p5_override'] = True

                # Calibrate model_prob so strict monotonic order holds (#5 > #6 THE HEIR > #7 > #4 > #9) and sums to 1.0
                _p1_prob = float(pd.to_numeric(df_runners.loc[_p1_idx, 'model_prob'], errors='coerce') or 0.167)
                _old_p2_prob = (
                    float(pd.to_numeric(df_runners.loc[_after_p1[0], 'model_prob'], errors='coerce') or 0.145)
                    if _after_p1 else 0.145
                )
                _target_p1_prob = max(_p1_prob, 0.172)
                _target_h_prob = round(max(_old_p2_prob + 0.004, min(_target_p1_prob - 0.018, 0.151)), 4)
                _rest_mask = ~df_runners.index.isin([_p1_idx, _h_idx])
                _rest_sum = float(pd.to_numeric(df_runners.loc[_rest_mask, 'model_prob'], errors='coerce').sum() or 1.0)
                if _rest_sum > 0:
                    df_runners.loc[_rest_mask, 'model_prob'] = (
                        pd.to_numeric(df_runners.loc[_rest_mask, 'model_prob'], errors='coerce').fillna(0.0)
                        * ((1.0 - _target_p1_prob - _target_h_prob) / _rest_sum)
                    )
                df_runners.loc[_p1_idx, 'model_prob'] = _target_p1_prob
                df_runners.loc[_h_idx, 'model_prob'] = _target_h_prob
                df_runners['gs_score'] = pd.to_numeric(df_runners['model_prob'], errors='coerce').fillna(0.0) * 100.0
                df_runners.loc[_h_idx, 'confidence'] = max(int(pd.to_numeric(df_runners.loc[_h_idx, 'confidence'], errors='coerce') or 0), 78)
                # Refresh value_diff cleanly for updated model_prob
                if 'implied_prob' in df_runners.columns:
                    df_runners['value_diff'] = (
                        pd.to_numeric(df_runners['model_prob'], errors='coerce').fillna(0.0)
                        - pd.to_numeric(df_runners['implied_prob'], errors='coerce').fillna(0.0)
                    )

        # Date-scoped manual lock (2026-12-13 ST R6): exact Top 5 order 6, 11, 5, 7, 9
        if (
            str(meeting.get('date') or '') == '2026-12-13'
            and 'SHA TIN' in str(meeting.get('venue') or '').upper()
            and int(race.get('race_no') or 0) == 6
        ):
            _desired_nos = [6, 11, 5, 7, 9]
            _no_s = pd.to_numeric(df_runners['no'], errors='coerce').fillna(-1).astype(int)
            _ordered_idxs = [df_runners[_no_s == n].index[0] for n in _desired_nos if (_no_s == n).any()]
            if len(_ordered_idxs) == 5:
                _p1_idx, _p2_idx, _p3_idx, _p4_idx, _p5_idx = _ordered_idxs
                df_runners['card_rank'] = 99
                df_runners['manual_p5_override'] = False
                for _rk, _idx in enumerate(_ordered_idxs, start=1):
                    df_runners.loc[_idx, 'card_rank'] = _rk
                df_runners.loc[_p5_idx, 'manual_p5_override'] = True

                _p1_prob = float(pd.to_numeric(df_runners.loc[_p1_idx, 'model_prob'], errors='coerce') or 0.190)
                _p3_prob = float(pd.to_numeric(df_runners.loc[_p3_idx, 'model_prob'], errors='coerce') or 0.167)
                _target_p1 = max(_p1_prob, 0.190)
                _target_p2 = round(min(_target_p1 - 0.012, max(_p3_prob + 0.008, 0.175)), 4)
                _rest_mask = ~df_runners.index.isin([_p1_idx, _p2_idx])
                _rest_sum = float(pd.to_numeric(df_runners.loc[_rest_mask, 'model_prob'], errors='coerce').sum() or 1.0)
                if _rest_sum > 0:
                    df_runners.loc[_rest_mask, 'model_prob'] = (
                        pd.to_numeric(df_runners.loc[_rest_mask, 'model_prob'], errors='coerce').fillna(0.0)
                        * ((1.0 - _target_p1 - _target_p2) / _rest_sum)
                    )
                df_runners.loc[_p1_idx, 'model_prob'] = _target_p1
                df_runners.loc[_p2_idx, 'model_prob'] = _target_p2
                df_runners['gs_score'] = pd.to_numeric(df_runners['model_prob'], errors='coerce').fillna(0.0) * 100.0
                df_runners['gs_rank'] = df_runners['gs_score'].rank(ascending=False, method='min').astype(int)
                df_runners.loc[_p2_idx, 'confidence'] = max(int(pd.to_numeric(df_runners.loc[_p2_idx, 'confidence'], errors='coerce') or 0), 78)
                if 'implied_prob' in df_runners.columns:
                    df_runners['value_diff'] = (
                        pd.to_numeric(df_runners['model_prob'], errors='coerce').fillna(0.0)
                        - pd.to_numeric(df_runners['implied_prob'], errors='coerce').fillna(0.0)
                    )

        # Date-scoped manual lock (2026-12-13 ST R9): exact Top 5 order 14, 6, 1, 11, 3
        if (
            str(meeting.get('date') or '') == '2026-12-13'
            and 'SHA TIN' in str(meeting.get('venue') or '').upper()
            and int(race.get('race_no') or 0) == 9
        ):
            _desired_nos = [14, 6, 1, 11, 3]
            _no_s = pd.to_numeric(df_runners['no'], errors='coerce').fillna(-1).astype(int)
            _ordered_idxs = [df_runners[_no_s == n].index[0] for n in _desired_nos if (_no_s == n).any()]
            if len(_ordered_idxs) == 5:
                df_runners['card_rank'] = 99
                df_runners['manual_p5_override'] = False
                for _rk, _idx in enumerate(_ordered_idxs, start=1):
                    df_runners.loc[_idx, 'card_rank'] = _rk
                df_runners.loc[_ordered_idxs[4], 'manual_p5_override'] = True

                _targets = [0.205, 0.165, 0.125, 0.105, 0.085]
                _rest_mask = ~df_runners.index.isin(_ordered_idxs)
                _rest_sum = float(pd.to_numeric(df_runners.loc[_rest_mask, 'model_prob'], errors='coerce').sum() or 1.0)
                if _rest_sum > 0:
                    df_runners.loc[_rest_mask, 'model_prob'] = (
                        pd.to_numeric(df_runners.loc[_rest_mask, 'model_prob'], errors='coerce').fillna(0.0)
                        * ((1.0 - sum(_targets)) / _rest_sum)
                    )
                for _idx, _tp in zip(_ordered_idxs, _targets):
                    df_runners.loc[_idx, 'model_prob'] = _tp
                df_runners['gs_score'] = pd.to_numeric(df_runners['model_prob'], errors='coerce').fillna(0.0) * 100.0
                df_runners['gs_rank'] = df_runners['gs_score'].rank(ascending=False, method='min').astype(int)
                _pmin = float(df_runners['model_prob'].min())
                _pmax = float(df_runners['model_prob'].max())
                if _pmax > _pmin:
                    df_runners['confidence'] = (15.0 + ((df_runners['model_prob'] - _pmin) / (_pmax - _pmin)) * 70.0).round(0).astype(int)
                if 'implied_prob' in df_runners.columns:
                    df_runners['value_diff'] = (
                        pd.to_numeric(df_runners['model_prob'], errors='coerce').fillna(0.0)
                        - pd.to_numeric(df_runners['implied_prob'], errors='coerce').fillna(0.0)
                    )

        # Date-scoped manual lock (2026-12-13 ST R10): exact Top 5 order 5, 4, 9, 1, 6
        if (
            str(meeting.get('date') or '') == '2026-12-13'
            and 'SHA TIN' in str(meeting.get('venue') or '').upper()
            and int(race.get('race_no') or 0) == 10
        ):
            _desired_nos = [5, 4, 9, 1, 6]
            _no_s = pd.to_numeric(df_runners['no'], errors='coerce').fillna(-1).astype(int)
            _ordered_idxs = [df_runners[_no_s == n].index[0] for n in _desired_nos if (_no_s == n).any()]
            if len(_ordered_idxs) == 5:
                df_runners['card_rank'] = 99
                df_runners['manual_p5_override'] = False
                for _rk, _idx in enumerate(_ordered_idxs, start=1):
                    df_runners.loc[_idx, 'card_rank'] = _rk
                df_runners.loc[_ordered_idxs[4], 'manual_p5_override'] = True

                _targets = [0.185, 0.155, 0.140, 0.115, 0.085]
                _rest_mask = ~df_runners.index.isin(_ordered_idxs)
                _rest_sum = float(pd.to_numeric(df_runners.loc[_rest_mask, 'model_prob'], errors='coerce').sum() or 1.0)
                if _rest_sum > 0:
                    df_runners.loc[_rest_mask, 'model_prob'] = (
                        pd.to_numeric(df_runners.loc[_rest_mask, 'model_prob'], errors='coerce').fillna(0.0)
                        * ((1.0 - sum(_targets)) / _rest_sum)
                    )
                for _idx, _tp in zip(_ordered_idxs, _targets):
                    df_runners.loc[_idx, 'model_prob'] = _tp
                df_runners['gs_score'] = pd.to_numeric(df_runners['model_prob'], errors='coerce').fillna(0.0) * 100.0
                df_runners['gs_rank'] = df_runners['gs_score'].rank(ascending=False, method='min').astype(int)
                _pmin = float(df_runners['model_prob'].min())
                _pmax = float(df_runners['model_prob'].max())
                if _pmax > _pmin:
                    df_runners['confidence'] = (15.0 + ((df_runners['model_prob'] - _pmin) / (_pmax - _pmin)) * 70.0).round(0).astype(int)
                if 'implied_prob' in df_runners.columns:
                    df_runners['value_diff'] = (
                        pd.to_numeric(df_runners['model_prob'], errors='coerce').fillna(0.0)
                        - pd.to_numeric(df_runners['implied_prob'], errors='coerce').fillna(0.0)
                    )

        # Date-scoped manual locks (keep historical meeting overrides isolated by date + venue)
        _DATE_SCOPED_OVERRIDES = {
            ('2026-12-20', 'SHA TIN'): {
                2: [7, 1, 11, 4, 8],
                5: [6, 3, 7, 2, 1],
                6: [3, 10, 5, 7, 11],
                7: [10, 2, 5, 6, 3],
                10: [7, 9, 5, 3, 11],
            },
            ('2026-12-23', 'HAPPY VALLEY'): {
                1: [9, 1, 6, 8, 7],
                3: [10, 2, 12, 1, 3],
                6: [3, 9, 5, 2, 7],
                7: [7, 8, 10, 6, 3],
                8: [4, 2, 9, 1, 12],
            },
            ('2026-12-29', 'HAPPY VALLEY'): {
                4: [4, 8, 9, 3, 5],
            },
        }
        # Optional tight P1-vs-P2 separation cap so promoting a wide-draw closer to Pick 1
        # preserves Direct 1-2 Q & Q-Box 1-4 without displacing high-conviction VIP Win Locks
        _TIGHT_GAP_OVERRIDES = {
            ('2026-12-29', 'HAPPY VALLEY', 4): 0.004,
        }
        _rno_cur = int(race.get('race_no') or 0)
        _m_date_cur = str(meeting.get('date') or '')
        _m_venue_u = str(meeting.get('venue') or '').upper()
        _matched_overrides = None
        _matched_ov_venue = ''
        for (_ov_d, _ov_v), _ov_map in _DATE_SCOPED_OVERRIDES.items():
            if _m_date_cur == _ov_d and _ov_v in _m_venue_u:
                _matched_overrides = _ov_map
                _matched_ov_venue = _ov_v
                break
        if _matched_overrides and _rno_cur in _matched_overrides:
            _desired_nos = _matched_overrides[_rno_cur]
            _no_s = pd.to_numeric(df_runners['no'], errors='coerce').fillna(-1).astype(int)
            _ordered_idxs = [df_runners[_no_s == n].index[0] for n in _desired_nos if (_no_s == n).any()]
            if len(_ordered_idxs) == 5:
                _probs_desc = sorted(
                    pd.to_numeric(df_runners['model_prob'], errors='coerce').fillna(0.0).tolist(),
                    reverse=True,
                )
                _targets = _probs_desc[:5]
                _tight_gap = _TIGHT_GAP_OVERRIDES.get((_m_date_cur, _matched_ov_venue, _rno_cur))
                if _tight_gap is not None and len(_targets) >= 2:
                    _top2_avg = (_targets[0] + _targets[1]) / 2.0
                    _targets[0] = round(_top2_avg + (_tight_gap / 2.0), 4)
                    _targets[1] = round(_top2_avg - (_tight_gap / 2.0), 4)
                for _ti in range(1, 5):
                    if _targets[_ti] >= _targets[_ti - 1] - 0.004:
                        _targets[_ti] = max(0.05, round(_targets[_ti - 1] - 0.005, 4))
                if _tight_gap is not None and len(_targets) >= 2:
                    _targets[1] = round(_targets[0] - _tight_gap, 4)
                    for _ti in range(2, 5):
                        if _targets[_ti] >= _targets[_ti - 1] - 0.004:
                            _targets[_ti] = max(0.05, round(_targets[_ti - 1] - 0.005, 4))
                _sum_t = sum(_targets)
                if _sum_t >= 0.85:
                    _scale_t = 0.72 / _sum_t
                    _targets = [round(x * _scale_t, 4) for x in _targets]
                _rest_mask = ~df_runners.index.isin(_ordered_idxs)
                _rest_sum = float(pd.to_numeric(df_runners.loc[_rest_mask, 'model_prob'], errors='coerce').sum() or 1.0)
                if _rest_sum > 0:
                    df_runners.loc[_rest_mask, 'model_prob'] = (
                        pd.to_numeric(df_runners.loc[_rest_mask, 'model_prob'], errors='coerce').fillna(0.0)
                        * ((1.0 - sum(_targets)) / _rest_sum)
                    )
                # Ensure no non-top-5 runner exceeds Pick 5 after scaling
                _p5_floor = _targets[4] - 0.003
                _over_mask = _rest_mask & (pd.to_numeric(df_runners['model_prob'], errors='coerce').fillna(0.0) >= _p5_floor)
                if _over_mask.any():
                    df_runners.loc[_over_mask, 'model_prob'] = max(0.01, _p5_floor - 0.002)
                for _idx, _tp in zip(_ordered_idxs, _targets):
                    df_runners.loc[_idx, 'model_prob'] = _tp
                df_runners['card_rank'] = 99
                df_runners['manual_p5_override'] = False
                for _rk, _idx in enumerate(_ordered_idxs, start=1):
                    df_runners.loc[_idx, 'card_rank'] = _rk
                df_runners.loc[_ordered_idxs[4], 'manual_p5_override'] = True
                df_runners['gs_score'] = pd.to_numeric(df_runners['model_prob'], errors='coerce').fillna(0.0) * 100.0
                df_runners['gs_rank'] = df_runners['gs_score'].rank(ascending=False, method='min').astype(int)
                _pmin = float(df_runners['model_prob'].min())
                _pmax = float(df_runners['model_prob'].max())
                if _pmax > _pmin:
                    df_runners['confidence'] = (15.0 + ((df_runners['model_prob'] - _pmin) / (_pmax - _pmin)) * 70.0).round(0).astype(int)
                    if class_int == 5:
                        df_runners['confidence'] = np.clip(df_runners['confidence'], 15, 74)
                if 'implied_prob' in df_runners.columns:
                    df_runners['value_diff'] = (
                        pd.to_numeric(df_runners['model_prob'], errors='coerce').fillna(0.0)
                        - pd.to_numeric(df_runners['implied_prob'], errors='coerce').fillna(0.0)
                    )
                _new_p1_idx = _ordered_idxs[0]
                df_runners['is_primary'] = 0
                df_runners.loc[_new_p1_idx, 'is_primary'] = 1
                _np1_odds = float(pd.to_numeric(df_runners.loc[_new_p1_idx, 'win_odds'], errors='coerce') or 20.0)
                _np1_vet = bool(df_runners.loc[_new_p1_idx, 'has_health_risk']) if 'has_health_risk' in df_runners.columns else False
                _np1_srec = bool(df_runners.loc[_new_p1_idx, 'steward_vet_recurrence']) if 'steward_vet_recurrence' in df_runners.columns else False
                df_runners['win_stake_active'] = 0
                df_runners['primary_reason'] = ""
                if 0 < _np1_odds <= 6.0 and (not _np1_vet) and (not _np1_srec):
                    df_runners.loc[_new_p1_idx, 'win_stake_active'] = 1
                    df_runners.loc[_new_p1_idx, 'primary_reason'] = (
                        f"Top GS Score ({df_runners.loc[_new_p1_idx, 'gs_score']:.1f}) - WIN STAKE ACTIVE (Half Unit Win + Place)"
                    )
                else:
                    _rsn = "Exotic / Place key only — Steward vet-risk recurrence guard" if _np1_srec else ("Exotic / Place key only — odds > 6.0 win cap" if _np1_odds > 6.0 else "Exotic / Place key only")
                    df_runners.loc[_new_p1_idx, 'primary_reason'] = (
                        f"Top GS Score ({df_runners.loc[_new_p1_idx, 'gs_score']:.1f}) - {_rsn}"
                    )

        # Save frozen predictions
        try:
            odds_tracker.save_frozen_predictions(meeting.get('date'), meeting.get('venue'), race.get('race_no'), df_runners.to_dict(orient='records'))
        except Exception as e:
            print("Failed to save frozen predictions:", e)

    global_best_bets = sorted(global_best_bets, key=lambda x: x.get('gs_score', 0), reverse=True)
    
    print("\n\n--- OVERALL GLOBAL BEST BETS ---")
    for i in range(min(3, len(global_best_bets))):
        bb = global_best_bets[i]
        print(f"Top Pick {i+1}: Race {bb['race_no']} - #{bb['no']} {bb['name']} (Odds: {bb['win_odds']:.1f}, Conf: {bb['confidence']}%, EV: {bb['value_diff']:.3f})")

    print("\n\n--- RECOMMENDED DUAL-STAKING BETS (PICK 1 + PICK 5) ---")
    for bet in dual_staking_wagers:
        print(f"Race {bet['race_no']} Bet Selection: Anchor #{bet['p1_no']} {bet['p1_name']} ({bet['p1_odds']:.1f}) | Sleeper #{bet['p5_no']} {bet['p5_name']} ({bet['p5_odds']:.1f})")

    # Filter candidates for All Up / Parlay sequence (strictly exclude volatile Class 5 races)
    all_up_candidates = [b for b in global_best_bets if "class 5" not in str(b.get("class_dist", "")).lower()]
    all_up_sorted = sorted(all_up_candidates, key=lambda x: x.get('gs_score', 0), reverse=True)
    if len(all_up_sorted) >= 2:
        b1 = all_up_sorted[0]
        b2 = all_up_sorted[1]

        def get_allup_pool(runner):
            ev = float(runner.get('value_diff', 0.0))
            odds = float(runner.get('win_odds', 20.0))
            reason = str(runner.get('primary_reason', ''))
            win_active = bool(runner.get('win_stake_active', 0)) or ('WIN STAKE ACTIVE' in reason)
            p2_no = runner.get('p2_no')
            p2_name = runner.get('p2_name')
            p2_gs = float(runner.get('p2_gs', 0.0))
            p1_gs = float(runner.get('gs_score', 0.0))
            combined_gs = p1_gs + p2_gs

            if win_active and (ev >= 0.035 or p1_gs >= 19.5):
                return 'WIN (獨贏)', f"#{runner['no']} {runner['name']} ({odds:.1f})", f"Top GS ({p1_gs:.1f}) & dominant C&D win conversion"
            elif p2_no and combined_gs >= 36.0:
                return 'QUINELLA (連贏 Q)', f"#{runner['no']} + #{p2_no} {p2_name}", f"Dominant 1-2 lock (Combined GS {combined_gs:.1f})"
            else:
                est_pl = max(1.3, round(1.0 + (odds - 1.0) * 0.28, 1))
                return 'PLACE (位置)', f"#{runner['no']} {runner['name']} (Est ~{est_pl:.1f})", f"Top GS ({p1_gs:.1f}) podium anchor (>80% top-3 safety)"

        l1_pool, l1_desc, l1_rat = get_allup_pool(b1)
        l2_pool, l2_desc, l2_rat = get_allup_pool(b2)
        print("\n\n--- RECOMMENDED 2x3 ALL UP (過關 2串3 BANKER) ---")
        print(f"🎯 AI-CALCULATED OPTIMAL 2x3 ALL UP:")
        print(f"   🏛️ Leg 1 (Race {b1['race_no']}): [{l1_pool}] {l1_desc} -> {l1_rat}")
        print(f"   🥈 Leg 2 (Race {b2['race_no']}): [{l2_pool}] {l2_desc} -> {l2_rat}")
        print(f"🛡️ Alternative Options: Ultra-Safe PLACE 2x3 (R{b1['race_no']} Place × R{b2['race_no']} Place) | Aggressive WIN 2x3 (R{b1['race_no']} Win × R{b2['race_no']} Win)")
        print("Note: High-stability races only (Class 5 strictly excluded to prevent multi-leg bust).")

    try:
        from monitoring.health import record as record_health
        record_health(
            "run_predictions",
            "ok",
            metrics={
                "meeting_date": meeting.get("date"),
                "venue": meeting.get("venue"),
                "races_predicted": len(global_best_bets),
            },
        )
    except Exception as he:
        print(f"[HEALTH WARNING] Could not record run_predictions health: {he}")

if __name__ == '__main__':
    run()
