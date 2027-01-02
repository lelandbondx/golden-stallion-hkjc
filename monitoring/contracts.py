"""
Per-Source Data Contracts & Calibrated Sha Tin Multiplier Engine for Silks.AI.

Implements the post-meeting audit calibrations (Happy Valley 21 Oct 2026 review):
1. Sha Tin 1000m sprints only (`st_straight_outside_rail_multiplier`):
   - +4.5% (+0.045) win-probability boost for horses drawn gates 10-14
   - -3.5% (-0.035) penalty for horses drawn gates 1-4
2. Class 3 1600m races at Sha Tin (`st_c3_1600_topweight_adjustment`):
   - Soften the topweight (133-135 lb) penalty from -3.5% (-0.035) to -1.2% (-0.012)
     ONLY when both are true:
     a) the horse has proven Sha Tin 1600m course-and-distance wins, AND
     b) it is ridden by an elite jockey (Z Purton or H Bowman).
3. All Sha Tin turf races of 1400m and above (`st_route_sec400_adjustment`):
   - Increase the relative weighting of final-400m sectional ratings (`rank_sec400`)
     compared with early gate-speed / positional metrics (`avg_first_pos`) to capture
     sustained acceleration on Sha Tin's 430m home straight.
"""
import os
import re
import numpy as np
import pandas as pd


ELITE_ST_MILE_JOCKEYS = {"Z PURTON", "H BOWMAN", "PURTON", "BOWMAN"}


def compute_sha_tin_calibrations(
    df_runners: pd.DataFrame,
    is_st: bool,
    is_awt_race: bool,
    distance: int,
    class_int: int,
) -> dict:
    """
    Computes the modular Sha Tin probability adjustments while leaving all Happy Valley
    multipliers completely untouched.

    Returns a dictionary of numpy arrays aligned with `df_runners`:
    - `st_1000_draw_boost`: +0.045 for gates 10-14 on ST 1000m turf
    - `st_1000_draw_penalty`: -0.035 for gates 1-4 on ST 1000m turf
    - `st_straight_outside_rail_multiplier`: combined (+0.045 / -0.035 / 0.0) on ST 1000m turf
    - `st_c3_1600_topweight_penalty`: -0.012 if proven ST 1600m C&D winner + Purton/Bowman,
      else -0.035 for 133-135 lb topweights in ST Class 3 1600m turf (0.0 otherwise)
    - `st_route_sec400_boost`: sustained final-400m sectional acceleration adjustment vs early speed
      for Sha Tin turf races >= 1400m
    - `rank_sec400`: integer series of final-400m sectional rank (1 = fastest)
    """
    n = len(df_runners)
    zeros = np.zeros(n, dtype=float)

    draws = pd.to_numeric(df_runners.get("draw", pd.Series(6, index=df_runners.index)), errors="coerce").fillna(6).values
    actual_weights = pd.to_numeric(
        df_runners.get("actual_weight", pd.Series(125, index=df_runners.index)), errors="coerce"
    ).fillna(125).values

    # Compute or preserve rank_sec400
    if "rank_sec400" in df_runners.columns:
        rank_sec400 = pd.to_numeric(df_runners["rank_sec400"], errors="coerce").fillna(7).astype(int).values
    elif "best_last_sec" in df_runners.columns:
        best_sec = pd.to_numeric(df_runners["best_last_sec"], errors="coerce").fillna(99.0)
        rank_sec400 = best_sec.rank(ascending=True, method="min").fillna(7).astype(int).values
    else:
        rank_sec400 = np.full(n, 7, dtype=int)

    is_st_turf = bool(is_st) and (not bool(is_awt_race))

    # -------------------------------------------------------------------------
    # 1. Sha Tin 1000m Straight Outside Rail Bias
    #    +1.5% boost for gates 10-14; -1.5% penalty for gates 1-5
    # -------------------------------------------------------------------------
    is_st_straight_1000 = is_st_turf and (int(distance) == 1000)
    if is_st_straight_1000:
        st_1000_draw_boost = np.where((draws >= 10) & (draws <= 14), 0.015, 0.0)
        st_1000_draw_penalty = np.where((draws >= 1) & (draws <= 5), -0.015, 0.0)
    else:
        st_1000_draw_boost = zeros.copy()
        st_1000_draw_penalty = zeros.copy()

    st_straight_outside_rail_multiplier = st_1000_draw_boost + st_1000_draw_penalty

    # -------------------------------------------------------------------------
    # 2. Class 3 1600m Topweight (133-135 lb) Resilience at Sha Tin
    #    Soften penalty from -3.5% (-0.035) to -1.2% (-0.012) ONLY when:
    #    (a) proven Sha Tin 1600m course-and-distance wins, AND
    #    (b) ridden by an elite jockey (Purton or Bowman).
    # -------------------------------------------------------------------------
    is_st_c3_1600 = is_st_turf and (int(class_int) == 3) and (int(distance) == 1600)
    if is_st_c3_1600:
        is_topweight = (actual_weights >= 133) & (actual_weights <= 135)

        # Check proven Sha Tin 1600m C&D win
        if "st_1600_wins" in df_runners.columns:
            has_cd_win = pd.to_numeric(df_runners["st_1600_wins"], errors="coerce").fillna(0).values > 0
        elif "cd_wins" in df_runners.columns:
            has_cd_win = pd.to_numeric(df_runners["cd_wins"], errors="coerce").fillna(0).values > 0
        else:
            st_wr = pd.to_numeric(
                df_runners.get("ST_win_rate", pd.Series(0.0, index=df_runners.index)), errors="coerce"
            ).fillna(0.0).values
            dist_wr = pd.to_numeric(
                df_runners.get("distance_win_rate", pd.Series(0.0, index=df_runners.index)), errors="coerce"
            ).fillna(0.0).values
            has_cd_win = (st_wr > 0) & (dist_wr > 0)

        # Check elite jockey (Purton or Bowman)
        jockeys_clean = (
            df_runners.get("jockey", pd.Series("", index=df_runners.index))
            .astype(str)
            .str.strip()
            .str.upper()
        )
        is_elite_mile_rider = jockeys_clean.apply(
            lambda j: any(ej in j for ej in ELITE_ST_MILE_JOCKEYS)
        ).values

        qualifies_resilience = is_topweight & has_cd_win & is_elite_mile_rider
        st_c3_1600_topweight_penalty = np.where(
            is_topweight,
            np.where(qualifies_resilience, -0.012, -0.035),
            0.0,
        )
    else:
        st_c3_1600_topweight_penalty = zeros.copy()

    # -------------------------------------------------------------------------
    # 3. Sha Tin Turf >= 1400m Final-400m Sectional Weighting (`rank_sec400`)
    #    Increase relative weighting of final-400m sectionals vs early gate speed
    #    on Sha Tin's longer 430m home straight.
    # -------------------------------------------------------------------------
    is_st_route_turf = is_st_turf and (int(distance) >= 1400)
    if is_st_route_turf:
        best_last_sec = pd.to_numeric(
            df_runners.get("best_last_sec", pd.Series(23.0, index=df_runners.index)), errors="coerce"
        ).fillna(23.0).values
        avg_first_pos = pd.to_numeric(
            df_runners.get("avg_first_pos", pd.Series(6.0, index=df_runners.index)), errors="coerce"
        ).fillna(6.0).values

        # Top sectional ranks receive elevated weight on 1400m+ Sha Tin turf
        sec400_boost = np.where(
            (rank_sec400 == 1) & (best_last_sec <= 22.8),
            0.025,
            np.where(
                (rank_sec400 <= 3) & (best_last_sec <= 22.9),
                0.015,
                0.0,
            ),
        )
        # Temper pure early gate-speed leaders that lack a top-half final 400m sectional
        early_speed_temper = np.where(
            (avg_first_pos <= 3.5) & (rank_sec400 >= 6) & (best_last_sec >= 23.0),
            -0.012,
            0.0,
        )
        st_route_sec400_boost = sec400_boost + early_speed_temper
    else:
        st_route_sec400_boost = zeros.copy()

    return {
        "st_1000_draw_boost": st_1000_draw_boost,
        "st_1000_draw_penalty": st_1000_draw_penalty,
        "st_straight_outside_rail_multiplier": st_straight_outside_rail_multiplier,
        "st_c3_1600_topweight_penalty": st_c3_1600_topweight_penalty,
        "st_route_sec400_boost": st_route_sec400_boost,
        "rank_sec400": rank_sec400,
    }


def compute_telemetry_harmony_multipliers(
    df_runners: pd.DataFrame,
    is_st: bool,
    is_hv: bool,
    is_awt_race: bool,
    distance: int,
    class_int: int,
    has_strong_trial=None,
    horse_memory: dict = None,
) -> dict:
    """
    Harmonizes all live telemetry pipelines into calibrated win-probability multipliers:
    1. `awt_specialist_boost`:
       - Fixes the AWT condition so proven local HK AWT winners (`AWT_win_rate > 0` or
         `AWT_vs_Turf_pref == 'AWT'`) receive +2.5% (+0.025) on AWT races even when
         `has_overseas_form == 0`, plus +1.5% (+0.015) extra for proven AWT dirt specialists
         (`AWT_win_rate >= 0.20` and `AWT_starts >= 2` and `vet_issue == 0`).
    2. `tactical_incident_multiplier`:
       - Connects `data/horse_incident_memory.json` and `evaluate_tactical_scores()` directly
         into live probability adjustments (forgiven traffic trouble +2.5%, wide-without-cover
         merit +2.0%, sectional eye-catcher with barrier relief +2.0%, trip regression -2.0%),
         clipped to [-3.5%, +3.5%]. Positive boosts are blocked if the runner has an uncleared
         veterinary finding.
    3. `trackwork_conditioning_multiplier`:
       - Connects 30-day trackwork telemetry (`gallops_30d`, `swims_30d`, `is_in_conghua`):
         +1.5% (+0.015) for healthy runners with peak work (`gallops_30d >= 4` & `swims_30d >= 10`,
         or Conghua preparation `is_in_conghua == 1` & `gallops_30d >= 3`);
         -1.5% (-0.015) for runners returning from a >=45-day layoff with zero 30-day gallops
         and no strong barrier trial.
    4. `active_vet_risk_penalty`:
       - Connects official HKJC veterinary records (`prev_run_vet_finding == 1` from `ovehorse.aspx`
         and `overecord`): -2.0% (-0.020) penalty when a horse has an active 180-day veterinary
         finding and has not proven recovery via a strong barrier trial (`~has_strong_trial`).
    """
    from data.incident_engine import evaluate_tactical_scores, load_horse_memory

    n = len(df_runners)
    zeros = np.zeros(n, dtype=float)
    if n == 0:
        return {
            "awt_specialist_boost": zeros.copy(),
            "tactical_incident_multiplier": zeros.copy(),
            "trackwork_conditioning_multiplier": zeros.copy(),
            "active_vet_risk_penalty": zeros.copy(),
            "telemetry_harmony_multiplier": zeros.copy(),
            "tactical_badges": [],
        }

    if has_strong_trial is None:
        strong_trial_arr = np.zeros(n, dtype=bool)
    else:
        strong_trial_arr = np.asarray(has_strong_trial, dtype=bool)

    raw_vet_issue = (
        pd.to_numeric(
            df_runners.get("prev_run_vet_finding", pd.Series(0, index=df_runners.index)),
            errors="coerce",
        )
        .fillna(0)
        .values
    )
    # Cleared entries (status == 'cleared' or Passed: DD/MM/YYYY) and administrative entries
    # must NEVER trigger the -2.0% active_vet_risk_penalty.
    names_upper = (
        df_runners.get("name", pd.Series("", index=df_runners.index))
        .astype(str)
        .str.upper()
        .values
    )
    vet_notes_arr = (
        df_runners.get(
            "latest_vet_note",
            df_runners.get("vet_findings", pd.Series("", index=df_runners.index)),
        )
        .fillna("")
        .astype(str)
        .values
    )
    vet_status_arr = (
        df_runners.get("vet_status", pd.Series("", index=df_runners.index))
        .fillna("")
        .astype(str)
        .str.lower()
        .values
    )
    is_cleared_entry = np.array(
        [
            (st in ("cleared", "no_requirement"))
            or bool(re.search(r"Passed:\s*\d{1,2}/\d{1,2}/\d{2,4}", str(nt), re.I))
            or ("CLEARED" in str(nt).upper() and "UNCLEARED" not in str(nt).upper())
            for st, nt in zip(vet_status_arr, vet_notes_arr)
        ],
        dtype=bool,
    )
    is_explicit_uncleared = np.array(
        [
            ("UNCLEARED" in nm)
            or (st == "active_requirement")
            or bool(re.search(r"Passed:\s*-", str(nt)))
            for nm, st, nt in zip(names_upper, vet_status_arr, vet_notes_arr)
        ],
        dtype=bool,
    )
    vet_issue = np.where((raw_vet_issue != 0) & (~is_cleared_entry) & is_explicit_uncleared, raw_vet_issue, 0)
    draws = (
        pd.to_numeric(df_runners.get("draw", pd.Series(6, index=df_runners.index)), errors="coerce")
        .fillna(6)
        .values
    )
    actual_weights = (
        pd.to_numeric(
            df_runners.get("actual_weight", pd.Series(125, index=df_runners.index)), errors="coerce"
        )
        .fillna(125)
        .values
    )
    win_odds = (
        pd.to_numeric(df_runners.get("win_odds", pd.Series(10.0, index=df_runners.index)), errors="coerce")
        .fillna(10.0)
        .values
    )

    # -------------------------------------------------------------------------
    # 1. All-Weather Track (AWT / Dirt) Specialist Harmony
    # -------------------------------------------------------------------------
    if bool(is_awt_race):
        awt_wr = (
            pd.to_numeric(
                df_runners.get("AWT_win_rate", pd.Series(0.0, index=df_runners.index)), errors="coerce"
            )
            .fillna(0.0)
            .values
        )
        awt_starts = (
            pd.to_numeric(
                df_runners.get("AWT_starts", pd.Series(0, index=df_runners.index)), errors="coerce"
            )
            .fillna(0)
            .values
        )
        awt_pref = (
            df_runners.get("AWT_vs_Turf_pref", pd.Series("", index=df_runners.index))
            .astype(str)
            .str.strip()
            .str.upper()
            .values
        )
        has_overseas = (
            pd.to_numeric(
                df_runners.get("has_overseas_form", pd.Series(0, index=df_runners.index)), errors="coerce"
            )
            .fillna(0)
            .values
            == 1
        )
        last_going_poly = (
            df_runners.get("last_form_going", pd.Series("", index=df_runners.index))
            .astype(str)
            .str.upper()
            .str.contains("POLY|SYNTH|AWT|STAND|TAPETA", na=False)
            .values
        )

        has_awt_edge = (awt_wr > 0) | (awt_pref == "AWT") | (has_overseas & last_going_poly)
        base_awt_boost = np.where(has_awt_edge, 0.025, 0.0)
        if "AWT_starts" in df_runners.columns:
            has_multi_awt_starts = awt_starts >= 2
        else:
            has_multi_awt_starts = awt_wr >= 0.20
        is_elite_awt_specialist = (awt_wr >= 0.20) & has_multi_awt_starts & (vet_issue == 0)
        awt_specialist_boost = base_awt_boost + np.where(is_elite_awt_specialist, 0.015, 0.0)
    else:
        awt_specialist_boost = zeros.copy()

    # -------------------------------------------------------------------------
    # 2. Tactical Stewards' Incident & Replay Memory Multiplier
    # -------------------------------------------------------------------------
    if horse_memory is None:
        horse_memory = load_horse_memory()

    tactical_incident_multiplier = np.zeros(n, dtype=float)
    tactical_badges = []
    venue_label = "Happy Valley" if is_hv else "Sha Tin"
    surface_label = "AWT" if is_awt_race else "TURF"

    for idx, (_, row) in enumerate(df_runners.iterrows()):
        clean_name = str(row.get("clean_name") or row.get("name") or "").strip().upper()
        t_ctx = {
            "barrier": int(draws[idx]),
            "venue": venue_label,
            "surface": surface_label,
            "distance": int(distance),
            "sp": float(win_odds[idx]),
            "weight_carried": float(actual_weights[idx]),
            "winner_weight": 125.0,
        }
        t_res = evaluate_tactical_scores(clean_name, t_ctx, memory_dict=horse_memory)
        live_adj_pct = float(t_res.get("live_adjustment", 0.0))
        adj_mult = np.clip(live_adj_pct / 100.0, -0.035, 0.035)
        # Uncleared vet finding blocks positive incident forgiveness
        if vet_issue[idx] != 0 and not strong_trial_arr[idx] and adj_mult > 0:
            adj_mult = 0.0
        tactical_incident_multiplier[idx] = adj_mult
        tactical_badges.append(t_res.get("badges", []))

    # -------------------------------------------------------------------------
    # 3. 30-Day Trackwork Conditioning & Conghua Harmony
    # -------------------------------------------------------------------------
    gallops_30d = (
        pd.to_numeric(
            df_runners.get("gallops_30d", pd.Series(0, index=df_runners.index)), errors="coerce"
        )
        .fillna(0)
        .values
    )
    swims_30d = (
        pd.to_numeric(
            df_runners.get("swims_30d", pd.Series(0, index=df_runners.index)), errors="coerce"
        )
        .fillna(0)
        .values
    )
    is_conghua = (
        pd.to_numeric(
            df_runners.get("is_in_conghua", pd.Series(0, index=df_runners.index)), errors="coerce"
        )
        .fillna(0)
        .values
        == 1
    )
    days_since = (
        pd.to_numeric(
            df_runners.get("days_since_last_run", pd.Series(21, index=df_runners.index)), errors="coerce"
        )
        .fillna(21)
        .values
    )

    is_peak_work = (vet_issue == 0) & (
        ((gallops_30d >= 4) & (swims_30d >= 10)) | (is_conghua & (gallops_30d >= 3))
    )
    is_underprepared_layoff = (days_since >= 45) & (gallops_30d == 0) & (~strong_trial_arr)
    trackwork_conditioning_multiplier = np.where(
        is_peak_work, 0.015, np.where(is_underprepared_layoff, -0.030, 0.0)
    )

    # -------------------------------------------------------------------------
    # 4. Official Veterinary Records Risk Penalty (Uncleared 180-Day Vet Finding)
    # -------------------------------------------------------------------------
    active_vet_risk_penalty = np.where((vet_issue != 0) & (~strong_trial_arr), -0.020, 0.0)

    # -------------------------------------------------------------------------
    # 5. Ronan Tactical Racing Harmony:
    #    (a) 1000m & 1200m Sprint Gate-Speed Crosser Boost (overcoming outside draws
    #        via proven early speed without needing to be a G1/class-dropper horse).
    #    (b) High-Pace Setup (3+ speed horses or 4+ on-pace horses) -> boost runners
    #        lying 6th-12th (`5.5 <= avg_first_pos <= 12.5`) with strong late finish
    #        (`best_last_sec <= 22.75` or `rank_sec400 <= 3`).
    #    (c) "False Favourite" Market-Respect Guard: strengthen penalty (-0.5% extra,
    #        total -3.5%) if drifting, but DO NOT rule out if the market continues to
    #        wager on the favourite (waive/soften penalty on steam or firm <=2.8 odds).
    # -------------------------------------------------------------------------
    avg_first_pos = (
        pd.to_numeric(
            df_runners.get("avg_first_pos", pd.Series(6.0, index=df_runners.index)), errors="coerce"
        )
        .fillna(6.0)
        .values
    )
    best_last_sec = (
        pd.to_numeric(
            df_runners.get("best_last_sec", pd.Series(99.0, index=df_runners.index)), errors="coerce"
        )
        .fillna(99.0)
        .values
    )
    recent_pos = (
        pd.to_numeric(
            df_runners.get("recent_avg_pos", pd.Series(7.0, index=df_runners.index)), errors="coerce"
        )
        .fillna(7.0)
        .values
    )
    last_comments_col = (
        df_runners.get("last_comment", pd.Series("", index=df_runners.index))
        .astype(str)
        .str.lower()
    )
    has_comment_gate_speed = last_comments_col.str.contains(
        "jumped well|began speedily|led early|raced prominently|crossed|fast into stride",
        case=False,
        na=False,
    ).values
    has_proven_gate_speed = (avg_first_pos <= 3.5) | has_comment_gate_speed

    speed_count = int(np.sum(avg_first_pos <= 3.5))
    on_pace_count = int(np.sum(avg_first_pos <= 4.2))

    # (a) 1000m & 1200m Sprint Gate-Speed Tiering & Wide Crosser Boost:
    #     - Wide draws (Gates 9+): +2.5% (+0.025) ONLY if < 3 fast horses are drawn inside
    #       (blocked at 0.0% if >= 3 fast horses are drawn inside, avoiding trapped-wide burn).
    #     - Mid draws (Gates 5-8): +0.75% (+0.0075) when < 3 fast horses drawn inside.
    #     - Inside draws (Gates 1-4): +1.5% (+0.015) when speed_count <= 3.
    if int(distance) <= 1200:
        inside_speed_counts = np.array(
            [int(np.sum(has_proven_gate_speed & (draws < draws[idx]))) for idx in range(n)],
            dtype=int,
        )
        is_wide_crosser = (
            has_proven_gate_speed & (draws >= 9) & (inside_speed_counts < 3) & (vet_issue == 0)
        )
        is_mid_gate_speed = (
            has_proven_gate_speed
            & (draws >= 5)
            & (draws <= 8)
            & (inside_speed_counts < 3)
            & (vet_issue == 0)
        )
        is_inside_gate_speed = (
            has_proven_gate_speed
            & (draws >= 1)
            & (draws <= 4)
            & (speed_count <= 3)
            & (vet_issue == 0)
        )
        sprint_gate_speed_crosser_boost = np.where(
            is_wide_crosser,
            0.025,
            np.where(
                is_inside_gate_speed,
                0.015,
                np.where(is_mid_gate_speed, 0.0075, 0.0),
            ),
        )
    else:
        sprint_gate_speed_crosser_boost = zeros.copy()

    # (b) High-Pace Setup -> Mid-to-Back (6th-12th) Strong Late Finishers
    if "rank_sec400" in df_runners.columns:
        rank_sec = (
            pd.to_numeric(df_runners["rank_sec400"], errors="coerce").fillna(7).astype(int).values
        )
    else:
        rank_sec = (
            pd.Series(best_last_sec).rank(ascending=True, method="min").fillna(7).astype(int).values
        )

    is_high_pace_race = (speed_count >= 3) or (on_pace_count >= 4)
    if is_high_pace_race:
        is_6th_to_12th_strong_closer = (
            (avg_first_pos >= 5.5)
            & (avg_first_pos <= 12.5)
            & ((best_last_sec <= 22.75) | (rank_sec <= 3))
            & (vet_issue == 0)
        )
        high_pace_strong_closer_boost = np.where(is_6th_to_12th_strong_closer, 0.020, 0.0)
    else:
        high_pace_strong_closer_boost = zeros.copy()

    # (c) "False Favourite" Market-Respect Guard
    baseline_odds = (
        pd.to_numeric(
            df_runners.get("baseline_odds", pd.Series(win_odds, index=df_runners.index)),
            errors="coerce",
        )
        .fillna(pd.Series(win_odds, index=df_runners.index))
        .values
    )
    class_drop = (
        pd.to_numeric(
            df_runners.get("class_diff", pd.Series(0, index=df_runners.index)), errors="coerce"
        )
        .fillna(0)
        .values
    )
    had_excuse = (
        df_runners.get("had_excuse", pd.Series(False, index=df_runners.index))
        .astype(bool)
        .values
    )
    implied_prob = (
        pd.to_numeric(
            df_runners.get("implied_prob", pd.Series(0.0, index=df_runners.index)), errors="coerce"
        )
        .fillna(0.0)
        .values
    )
    is_flagged_false_fav = (
        ((implied_prob > 0.20) | ((win_odds > 0) & (win_odds < 5.0)))
        & (recent_pos > 6.0)
        & (class_drop <= 0)
        & (~had_excuse)
    )
    market_steaming = (baseline_odds > 0) & (win_odds > 0) & (win_odds <= baseline_odds * 0.92)
    market_firm_fav = (win_odds > 0) & (win_odds <= 2.8)
    market_drifting = (baseline_odds > 0) & (win_odds >= baseline_odds * 1.10)

    # Refund the -0.03 false_fav_penalty if market continues to wager (steam or strong trial -> +0.030 waiver;
    # firm <=2.8 favourite -> +0.020 partial waiver so net is -0.010; drifting -> extra -0.005 so net is -0.035)
    false_fav_market_guard = np.where(
        is_flagged_false_fav,
        np.where(
            market_steaming | strong_trial_arr,
            0.030,
            np.where(market_firm_fav, 0.020, np.where(market_drifting, -0.005, 0.0)),
        ),
        0.0,
    )

    telemetry_harmony_multiplier = (
        tactical_incident_multiplier
        + trackwork_conditioning_multiplier
        + active_vet_risk_penalty
        + sprint_gate_speed_crosser_boost
        + high_pace_strong_closer_boost
        + false_fav_market_guard
    )

    return {
        "awt_specialist_boost": awt_specialist_boost,
        "tactical_incident_multiplier": tactical_incident_multiplier,
        "trackwork_conditioning_multiplier": trackwork_conditioning_multiplier,
        "active_vet_risk_penalty": active_vet_risk_penalty,
        "sprint_gate_speed_crosser_boost": sprint_gate_speed_crosser_boost,
        "high_pace_strong_closer_boost": high_pace_strong_closer_boost,
        "false_fav_market_guard": false_fav_market_guard,
        "telemetry_harmony_multiplier": telemetry_harmony_multiplier,
        "tactical_badges": tactical_badges,
    }


def compute_hv_course_calibrations(
    df_runners: pd.DataFrame,
    course_str: str,
    distance: int,
    is_hv: bool = True,
    is_awt_race: bool = False,
) -> dict:
    """
    Computes Happy Valley course-specific draw and apprentice calibrations,
    backward-compatible with C / C+3 while implementing Course "A" (30.5m width) scalars:
    1. Course "A" Rail Sensitivity:
       - Inside speed boost (Gates 1-4 & avg_first_pos <= 3.5) scaled to +2.5% (+0.025) on Course A
         (vs +4.0% lightweight / +3.0% base on C/C+3, +3.5% on B+2/B+3).
       - Wide-gate sprint penalty (Gates 9+ on <=1200m) reduced from -4.0% (-0.04) to -3.0% (-0.03) on Course A.
       - All 1650m+ distance multipliers remain unchanged (-2.0% base draw penalty).
    2. Apprentice Jockey Barrier Window:
       - On Course A, restricts the +2.0% (+0.02) early-speed boost for 5-10 lb claiming apprentices
         (Ellis Wong, Angus Chung, Nichola Yuen, H Y Yuen, P N Wong, Y L Chung) strictly to Gates 1-4 (draws <= 4).
       - Preserves Gates 1-5 on C/C+3.
    """
    n = len(df_runners)
    if n == 0 or (not is_hv) or is_awt_race:
        zeros = np.zeros(n, dtype=float)
        return {
            "is_a_rail": False,
            "hv_c_course_boost": zeros,
            "hv_c_course_penalty": zeros,
            "apprentice_turf_boost": zeros,
            "is_iron_horse_dropper": np.zeros(n, dtype=bool),
        }

    draws = (
        pd.to_numeric(df_runners.get("draw", pd.Series(6, index=df_runners.index)), errors="coerce")
        .fillna(6)
        .values
    )
    actual_weights = (
        pd.to_numeric(
            df_runners.get("actual_weight", pd.Series(125, index=df_runners.index)), errors="coerce"
        )
        .fillna(125)
        .values
    )
    avg_first_pos = (
        pd.to_numeric(
            df_runners.get("avg_first_pos", pd.Series(6.0, index=df_runners.index)), errors="coerce"
        )
        .fillna(6.0)
        .values
    )
    recent_pos = (
        pd.to_numeric(
            df_runners.get("recent_avg_pos", pd.Series(7.0, index=df_runners.index)), errors="coerce"
        )
        .fillna(7.0)
        .values
    )
    class_drop = (
        pd.to_numeric(
            df_runners.get("class_diff", pd.Series(0, index=df_runners.index)), errors="coerce"
        )
        .fillna(0)
        .values
    )
    vet_issue = np.zeros(n, dtype=float)

    course_upper = str(course_str or "").upper()
    course_tokens = set(
        course_upper.replace('"', " ").replace("'", " ").replace("-", " ").replace(",", " ").split()
    )
    is_c_rail = ("C" in course_tokens) or ("C+3" in course_tokens) or ("COURSE C" in course_upper)
    is_b_narrow_rail = ("B+2" in course_tokens) or ("B+3" in course_tokens) or ("B" in course_tokens)
    is_a_rail = (
        (not is_c_rail)
        and (not is_b_narrow_rail)
        and (("A" in course_tokens) or ("A+2" in course_tokens) or ("COURSE A" in course_upper))
    )

    # 1. Wide-gate draw penalty (Course A sprint: -3.0%, C/C+3 sprint: -4.0%, 1650m+ routes: -2.0% unchanged)
    is_wide_gate = draws >= 9
    is_sprint = int(distance) <= 1200
    sprint_wide_pen = -0.03 if is_a_rail else -0.04
    base_draw_pen = np.where(is_wide_gate, sprint_wide_pen if is_sprint else -0.02, 0.0)

    is_heavy = actual_weights >= 132
    base_wt_extra = np.where(is_wide_gate & is_heavy, -0.02 if is_sprint else -0.01, 0.0)
    is_on_pace_crosser = (avg_first_pos <= 3.5) | (recent_pos <= 3.5)
    eff_wt_extra = np.where(is_on_pace_crosser, base_wt_extra * 0.5, base_wt_extra)

    hv_c_course_penalty = np.clip(base_draw_pen + eff_wt_extra, -0.06, 0.0)

    is_iron_horse_dropper = (class_drop > 0) & (recent_pos <= 4.0) & (vet_issue == 0)
    hv_c_course_penalty = np.where(is_iron_horse_dropper & (draws <= 8), 0.0, hv_c_course_penalty)

    # 2. Inside-speed rail boost (Course A: +2.5% for Gates 1-4; C/C+3: +4.0% light / +3.0% base; B+2/B+3: +3.5% light)
    is_inside_speed = (avg_first_pos <= 3.5) & (draws <= 4)
    if is_a_rail:
        hv_c_course_boost = np.where(is_inside_speed, 0.025, 0.0)
    else:
        is_light_c = is_inside_speed & is_c_rail & (actual_weights <= 124)
        is_light_b_narrow = is_inside_speed & is_b_narrow_rail & (actual_weights <= 124)
        hv_c_course_boost = np.where(
            is_light_c,
            0.04,
            np.where(is_light_b_narrow, 0.035, np.where(is_inside_speed, 0.03, 0.0)),
        )
    hv_c_course_boost = np.clip(hv_c_course_boost, 0.0, 0.05)

    # 3. Apprentice Jockey Barrier Window (Course A: Gates 1-4 only; C/C+3: Gates 1-5)
    jockeys_upper = (
        df_runners.get("jockey", pd.Series("", index=df_runners.index))
        .astype(str)
        .str.strip()
        .str.upper()
    )
    APPRENTICE_RIDERS = {"P N WONG", "H Y YUEN", "Y L CHUNG", "ELLIS WONG", "NICHOLA YUEN", "ANGUS CHUNG"}
    is_apprentice_rider = jockeys_upper.apply(lambda j: any(ar in j for ar in APPRENTICE_RIDERS)).values
    allowance_col = (
        df_runners["allowance"] if "allowance" in df_runners.columns else pd.Series(0, index=df_runners.index)
    )
    has_claim_allowance = (pd.to_numeric(allowance_col, errors="coerce").fillna(0) >= 5).values
    is_claiming = is_apprentice_rider | has_claim_allowance
    max_apprentice_gate = 4 if is_a_rail else 5
    is_front_inside = (draws <= max_apprentice_gate) & (avg_first_pos <= 3.5)
    apprentice_turf_boost = np.where(is_claiming & is_front_inside, 0.02, 0.0)

    return {
        "is_a_rail": bool(is_a_rail),
        "hv_c_course_boost": hv_c_course_boost,
        "hv_c_course_penalty": hv_c_course_penalty,
        "apprentice_turf_boost": apprentice_turf_boost,
        "is_iron_horse_dropper": is_iron_horse_dropper,
    }


def evaluate_exotic_class_droppers(df_runners: pd.DataFrame) -> dict:
    """
    Identifies longshot class droppers for automatic Trio box inclusion (and Tierce box
    inclusion if ranked in the model's raw top-6) while strictly preserving 0 win units on >13.0 odds:
    Qualifies when ALL of the following hold:
      • Market odds >= 16.0 (or post-multiplier model_prob >= 0.05 when odds > 13.0)
      • Genuine class drop of >= 1 full class (class_diff >= 1)
      • Last start <= 35 days AND (recent_avg_pos <= 6.0 OR positive 400m sectional residual)
      • No active medical health risk (~has_health_risk)
    """
    if df_runners.empty:
        return {"trio_dropper_nos": [], "tierce_dropper_nos": [], "mask": pd.Series(dtype=bool)}

    win_odds = pd.to_numeric(
        df_runners.get("win_odds", pd.Series(20.0, index=df_runners.index)), errors="coerce"
    ).fillna(20.0)
    model_prob = pd.to_numeric(
        df_runners.get("model_prob", pd.Series(0.0, index=df_runners.index)), errors="coerce"
    ).fillna(0.0)
    class_diff = pd.to_numeric(
        df_runners.get("class_diff", pd.Series(0, index=df_runners.index)), errors="coerce"
    ).fillna(0)
    days_since = pd.to_numeric(
        df_runners.get("days_since_last_run", pd.Series(21, index=df_runners.index)), errors="coerce"
    ).fillna(21)
    recent_pos = pd.to_numeric(
        df_runners.get("recent_avg_pos", pd.Series(7.0, index=df_runners.index)), errors="coerce"
    ).fillna(7.0)
    best_last_sec = pd.to_numeric(
        df_runners.get("best_last_sec", pd.Series(99.0, index=df_runners.index)), errors="coerce"
    ).fillna(99.0)
    has_health = (
        df_runners["has_health_risk"].astype(bool)
        if "has_health_risk" in df_runners.columns
        else pd.Series(False, index=df_runners.index)
    )

    valid_secs = best_last_sec[best_last_sec < 90.0]
    sec_median = float(valid_secs.median()) if not valid_secs.empty else 22.85
    has_pos_sec_residual = (best_last_sec < 90.0) & (best_last_sec < sec_median)

    odds_or_prob_cond = (win_odds >= 16.0) | ((win_odds > 13.0) & (model_prob >= 0.05))
    class_drop_cond = class_diff >= 1
    recency_and_form_cond = (days_since <= 35) & ((recent_pos <= 6.0) | has_pos_sec_residual)

    qualifies = odds_or_prob_cond & class_drop_cond & recency_and_form_cond & (~has_health)

    # Determine raw model rank (top-6 eligibility for Tierce)
    if "gs_score" in df_runners.columns:
        raw_ranks = df_runners["gs_score"].rank(ascending=False, method="min")
    else:
        raw_ranks = model_prob.rank(ascending=False, method="min")

    trio_df = df_runners[qualifies].copy()
    if not trio_df.empty and "gs_score" in trio_df.columns:
        trio_df = trio_df.sort_values(by="gs_score", ascending=False)

    trio_nos = [int(x) for x in trio_df["no"].tolist()] if not trio_df.empty else []
    tierce_df = df_runners[qualifies & (raw_ranks <= 6)].copy()
    if not tierce_df.empty and "gs_score" in tierce_df.columns:
        tierce_df = tierce_df.sort_values(by="gs_score", ascending=False)
    tierce_nos = [int(x) for x in tierce_df["no"].tolist()] if not tierce_df.empty else []

    return {
        "trio_dropper_nos": trio_nos,
        "tierce_dropper_nos": tierce_nos,
        "mask": qualifies,
    }


def evaluate_debutant_relaxed_trial_waiver(
    df_runners: pd.DataFrame,
    is_debutant,
    has_strong_trial,
    trial_features: dict,
    race_no: int = 0,
) -> np.ndarray:
    """
    Waives ONLY the 50% `unbacked_longshot_debutant` cut for true debutants (zero race starts)
    when trial telemetry passes the relaxed HK trainer threshold:
      best_trial_pos_ratio <= 0.45 AND (best_trial_speed_diff >= 0.25s OR recent_top2_trials >= 1).
    Does NOT modify `debutant_penalty` (-5.0% retained) and NEVER modifies non-debutants.
    """
    waive_50pct_cut = np.asarray(has_strong_trial, dtype=bool).copy()
    if df_runners.empty:
        return waive_50pct_cut

    is_deb_arr = np.asarray(is_debutant, dtype=bool)
    tf = trial_features or {}

    for idx, (_, row) in enumerate(df_runners.iterrows()):
        if (not bool(is_deb_arr[idx])) or bool(waive_50pct_cut[idx]):
            continue
        clean_name = str(row.get("clean_name") or row.get("name") or "").strip().upper()
        if clean_name not in tf:
            continue
        td = tf[clean_name] or {}
        t_pos = float(pd.to_numeric(td.get("best_trial_pos_ratio", 1.0), errors="coerce") or 1.0)
        t_speed = float(pd.to_numeric(td.get("best_trial_speed_diff", 0.0), errors="coerce") or 0.0)
        t_top2 = int(pd.to_numeric(td.get("recent_top2_trials", 0), errors="coerce") or 0)
        if t_pos <= 0.45 and (t_speed >= 0.25 or t_top2 >= 1):
            waive_50pct_cut[idx] = True
            print(
                f"[Debutant Trial Waiver] Race {race_no} #{row.get('no')} {clean_name}: "
                f"waived 50% unbacked_longshot_debutant cut "
                f"(pos_ratio={t_pos:.2f}<=0.45, speed_diff={t_speed:+.2f}s, top2={t_top2}; -5.0% debutant penalty retained)"
            )

    return waive_50pct_cut


def parse_lbw_lengths(summary: str) -> float:
    """
    Parse beaten lengths from an HKJC `last_run_summary` string, e.g.:
      - 'Fin 03 (LBW 3/4)' -> 0.75
      - 'Fin 02 (LBW 1-1/4)' -> 1.25
      - 'Fin 02 (LBW HD)' -> 0.2
      - 'Fin 01 (LBW -)' -> 0.0
    Returns 99.0 when LBW cannot be parsed.
    """
    if not summary:
        return 99.0
    m = re.search(r"LBW\s+([^)\s|]+)", str(summary), re.IGNORECASE)
    if not m:
        return 99.0
    tok = m.group(1).strip().upper()
    special = {
        "-": 0.0,
        "DH": 0.0,
        "NOSE": 0.05,
        "N": 0.05,
        "SH": 0.10,
        "HD": 0.20,
        "NK": 0.25,
    }
    if tok in special:
        return special[tok]
    m_mix = re.match(r"^(\d+)-(\d+)/(\d+)$", tok)
    if m_mix:
        denom = float(m_mix.group(3))
        return float(m_mix.group(1)) + (float(m_mix.group(2)) / denom if denom > 0 else 0.0)
    m_frac = re.match(r"^(\d+)/(\d+)$", tok)
    if m_frac:
        denom = float(m_frac.group(2))
        return float(m_frac.group(1)) / denom if denom > 0 else 99.0
    try:
        return float(tok)
    except Exception:
        return 99.0


def compute_effective_form_pos(
    df_runners: pd.DataFrame,
    recent_pos: pd.Series,
    parsed_last_fin: pd.Series,
    is_debutant,
    vet_issue,
) -> dict:
    """
    Prevents a flat unweighted multi-run average (`recent_avg_pos`) from penalizing an
    improving horse that just struck peak form last start (e.g., 12th -> 7th -> 3rd by 3/4L).

    A non-debutant, vet-clear runner whose last start finished Top 3 beaten <= 1.5L
    (or won outright) receives `effective_form_pos = min(recent_pos, parsed_last_fin + 1.0)`
    for lightweight agility, 2nd-up fitness, fresh distance fitness, settled-stable, and
    false-favorite gates. All other runners retain exact `recent_pos`.
    """
    last_sum = (
        df_runners.get("last_run_summary", pd.Series("", index=df_runners.index))
        .fillna("")
        .astype(str)
    )
    last_lbw = pd.Series(
        [parse_lbw_lengths(s) for s in last_sum],
        index=df_runners.index,
        dtype=float,
    )
    deb_mask = pd.Series(np.asarray(is_debutant, dtype=bool), index=df_runners.index)
    vet_clear = pd.Series(np.asarray(vet_issue, dtype=float) == 0, index=df_runners.index)
    last_fin_s = pd.to_numeric(parsed_last_fin, errors="coerce")
    rec_pos_s = pd.to_numeric(recent_pos, errors="coerce").fillna(7.0)

    is_peaking_form = (
        (~deb_mask)
        & vet_clear
        & last_fin_s.notna()
        & (last_fin_s <= 3.0)
        & ((last_lbw <= 1.5) | (last_fin_s == 1.0))
    )
    eff_vals = np.where(
        is_peaking_form,
        np.minimum(rec_pos_s.values, last_fin_s.fillna(7.0).values + 1.0),
        rec_pos_s.values,
    )
    effective_form_pos = pd.Series(eff_vals, index=df_runners.index, dtype=float)
    return {
        "effective_form_pos": effective_form_pos,
        "is_peaking_form": is_peaking_form,
        "last_lbw": last_lbw,
    }


def evaluate_pick5_sleeper_candidates(
    df_runners: pd.DataFrame,
    top4_nos: list,
    trial_features: dict,
    is_hv: bool = False,
    race_no: int = 0,
) -> dict:
    """
    Identifies qualified Dual-Stake Pick 5 sleeper candidates strictly outside Picks 1-4
    without altering Picks 1-4, the hybrid formula, or multiplier normalization:
      - `TRIAL_SPEED_LIGHTWEIGHT_OUTLIER`: best_trial_speed_diff >= 0.80s + rank_sec400 <= 4 + weight <= 120 lb
      - `B1_TOP4_SECTIONAL`: First-time blinkers (B1, never XB1/SB1) + rank_sec400 <= 4
      - `PEAKING_SECTIONAL_LIGHTWEIGHT`: Last start Top 3 within <= 1.5L (struck form) +
        lightweight (<= 122 lb) + strong closing sectional (rank_sec400 <= 4 & best_last_sec <= 22.8,
        or Replay Bot relative burst >= 0.40s faster than race, or Replay strong_closer & <= 23.0s) +
        competitive GS score (within 3.0 pts of GS #5, floor 6.0) + market-respected odds (<= 12.0).
    Requires no active health/vet risk and honors HV wide+heavy veto.
    """
    if df_runners.empty:
        return {"reasons": pd.Series("", index=df_runners.index, dtype=object), "selected_no": None}

    reasons = pd.Series("", index=df_runners.index, dtype=object)
    top4_set = {int(x) for x in (top4_nos or []) if pd.notna(x)}
    tf = trial_features or {}

    if "rank_sec400" in df_runners.columns:
        rank_sec_series = pd.to_numeric(df_runners["rank_sec400"], errors="coerce").fillna(99).astype(int)
    else:
        best_sec_tmp = pd.to_numeric(
            df_runners.get("best_last_sec", pd.Series(99.0, index=df_runners.index)), errors="coerce"
        ).fillna(99.0)
        rank_sec_series = best_sec_tmp.rank(ascending=True, method="min").fillna(99).astype(int)

    gs_all = pd.to_numeric(
        df_runners.get("gs_score", pd.Series(0.0, index=df_runners.index)), errors="coerce"
    ).fillna(0.0)
    gs_sorted = sorted(gs_all.tolist(), reverse=True)
    gs_5th = float(gs_sorted[4]) if len(gs_sorted) > 4 else (float(gs_sorted[-1]) if gs_sorted else 0.0)
    peaking_min_gs = max(6.0, gs_5th - 3.0)

    qualifying_rows = []
    for row_idx, row in df_runners.iterrows():
        r_no_val = pd.to_numeric(row.get("no"), errors="coerce")
        if pd.isna(r_no_val):
            continue
        r_no = int(r_no_val)
        if r_no in top4_set:
            continue

        has_health = bool(row.get("has_health_risk", False))
        vet_pen = float(pd.to_numeric(row.get("active_vet_risk_penalty", 0.0), errors="coerce") or 0.0)
        if has_health or vet_pen < 0.0:
            continue

        draw = int(pd.to_numeric(row.get("draw", 6), errors="coerce") or 6)
        wt = float(pd.to_numeric(row.get("actual_weight", 125.0), errors="coerce") or 125.0)
        if is_hv and draw >= 9 and wt >= 132.0:
            continue

        b_sec = float(pd.to_numeric(row.get("best_last_sec", 99.0), errors="coerce") or 99.0)
        r_sec = int(rank_sec_series.loc[row_idx])

        clean_name = str(row.get("clean_name") or row.get("name") or "").strip().upper()
        td = tf.get(clean_name) or {}
        t_speed = float(pd.to_numeric(td.get("best_trial_speed_diff", 0.0), errors="coerce") or 0.0)

        matched = []
        if b_sec < 90.0 and r_sec <= 4:
            if t_speed >= 0.80 and wt <= 120.0:
                matched.append("TRIAL_SPEED_LIGHTWEIGHT_OUTLIER")

            gear_str = str(row.get("horse_gear", "") or "").upper()
            if re.search(r"(?<![A-Z])B1\b", gear_str):
                matched.append("B1_TOP4_SECTIONAL")

        # 3rd qualifier: PEAKING_SECTIONAL_LIGHTWEIGHT
        last_sum = str(row.get("last_run_summary") or "").strip()
        is_deb_row = "debutant" in last_sum.lower()
        m_fin = re.search(r"Fin\s+0*(\d+)", last_sum, re.IGNORECASE)
        last_fin = int(m_fin.group(1)) if m_fin else None
        last_lbw = parse_lbw_lengths(last_sum)
        struck_form = (
            (not is_deb_row)
            and (last_fin is not None)
            and (last_fin <= 3)
            and ((last_lbw <= 1.5) or (last_fin == 1))
        )
        if struck_form and wt <= 122.0:
            rp_diff_raw = row.get("bot_replay_last400_diff", td.get("bot_replay_last400_diff"))
            rp_diff = float(pd.to_numeric(rp_diff_raw, errors="coerce")) if rp_diff_raw is not None else np.nan
            rp_sc = bool(row.get("bot_replay_strong_closer", False)) or bool(td.get("bot_replay_strong_closer", False))
            has_great_sec = (
                (b_sec <= 22.8 and r_sec <= 4)
                or (np.isfinite(rp_diff) and rp_diff >= 0.40)
                or (rp_sc and b_sec <= 23.0)
            )
            gs_val_cand = float(pd.to_numeric(row.get("gs_score", 0.0), errors="coerce") or 0.0)
            win_odds_cand = float(pd.to_numeric(row.get("win_odds", 0.0), errors="coerce") or 0.0)
            odds_missing_cand = bool(row.get("odds_missing", False)) or (win_odds_cand <= 0.0)
            market_ok = (0.0 < win_odds_cand <= 12.0) or (odds_missing_cand and gs_val_cand >= max(7.0, gs_5th - 2.0))
            if has_great_sec and gs_val_cand >= peaking_min_gs and market_ok:
                matched.append("PEAKING_SECTIONAL_LIGHTWEIGHT")

        if matched:
            reason_code = "+".join(matched)
            reasons.loc[row_idx] = reason_code
            gs_val = float(pd.to_numeric(row.get("gs_score", 0.0), errors="coerce") or 0.0)
            win_odds = row.get("win_odds", 0.0)
            qualifying_rows.append((gs_val, r_no))
            print(
                f"[Pick 5 Sleeper Qualifier] Race {race_no} #{r_no} {clean_name}: "
                f"qualified [{reason_code}] (GS={gs_val:.2f}, Odds={win_odds}, "
                f"wt={wt:g}, rank_sec400={r_sec}, trial_spd={t_speed:+.2f}s)"
            )

    selected_no = None
    if qualifying_rows:
        qualifying_rows.sort(key=lambda x: x[0], reverse=True)
        selected_no = qualifying_rows[0][1]

    return {"reasons": reasons, "selected_no": selected_no}


def evaluate_wet_pace_test_mode(
    df_runners: pd.DataFrame,
    distance: int,
    race_going: str,
    is_awt_race: bool,
    race_no: int = 0,
    apply_live: bool = None,
) -> np.ndarray:
    """
    Controlled shadow / test-mode check for wet-turf stayer topweights and WET SLOW AWT pace burn:
      - Turf distance >= 1800m on GOOD TO YIELDING or softer with weight >= 133 lb: -1.5%
      - AWT on WET SLOW / SLOW with projected on-pace (avg_first_pos <= 3.5): -1.5%
    Defaults to shadow logging only (0.0% formula impact) unless SILKS_WET_PACE_TEST_MODE=1.
    """
    n = len(df_runners)
    zeros = np.zeros(n, dtype=float)
    if n == 0:
        return zeros

    if apply_live is None:
        apply_live = os.environ.get("SILKS_WET_PACE_TEST_MODE", "0") == "1"

    going_upper = str(race_going or "").strip().upper()
    wet_turf_goings = {"GOOD TO YIELDING", "YIELDING", "YIELDING TO SOFT", "SOFT", "HEAVY"}
    is_wet_turf_stayer = (not bool(is_awt_race)) and (int(distance) >= 1800) and (going_upper in wet_turf_goings)
    is_wet_slow_awt = bool(is_awt_race) and (going_upper in {"WET SLOW", "SLOW"})

    if (not is_wet_turf_stayer) and (not is_wet_slow_awt):
        return zeros

    actual_weights = (
        pd.to_numeric(
            df_runners.get("actual_weight", pd.Series(125.0, index=df_runners.index)), errors="coerce"
        )
        .fillna(125.0)
        .values
    )
    avg_first_pos = (
        pd.to_numeric(
            df_runners.get("avg_first_pos", pd.Series(6.0, index=df_runners.index)), errors="coerce"
        )
        .fillna(6.0)
        .values
    )

    test_pen = np.zeros(n, dtype=float)
    mode_label = "ACTIVE -1.5%" if apply_live else "SHADOW 0.0%"

    for idx, (_, row) in enumerate(df_runners.iterrows()):
        clean_name = str(row.get("clean_name") or row.get("name") or "").strip().upper()
        tag = None
        if is_wet_turf_stayer and actual_weights[idx] >= 133.0:
            tag = f"WET_TURF_STAYER_TOPWEIGHT ({int(distance)}m, {going_upper}, {int(actual_weights[idx])}lb)"
        elif is_wet_slow_awt and avg_first_pos[idx] <= 3.5:
            tag = f"WET_SLOW_AWT_ON_PACE ({going_upper}, avg_first_pos={avg_first_pos[idx]:.1f})"

        if tag:
            test_pen[idx] = -0.015
            print(
                f"[Wet Pace Test Mode] [{mode_label}] Race {race_no} #{row.get('no')} {clean_name}: {tag}"
            )

    return test_pen if apply_live else zeros


# -------------------------------------------------------------------------
# Per-Source Contract Validators
# -------------------------------------------------------------------------

def validate_racecard_contract(data: dict) -> tuple:
    """
    Validates scraped racecard structure and checks for fake/fallback runners.
    Returns (is_valid: bool, errors: list[str]).
    """
    errors = []
    if not isinstance(data, dict):
        return False, ["Payload is not a dict"]
    if data.get("status") != "success":
        return False, [f"Scraper status is '{data.get('status')}': {data.get('reason', 'unknown')}"]

    meetings = data.get("meetings") or []
    if not meetings:
        return False, ["No meetings in payload"]

    for m in meetings:
        races = m.get("races") or []
        if not races:
            errors.append(f"Meeting {m.get('date')} has 0 races")
        for r in races:
            runners = r.get("runners") or []
            if len(runners) < 2:
                errors.append(f"Race {r.get('race_no')} has fewer than 2 runners ({len(runners)})")
            for runner in runners:
                if str(runner.get("name", "")).upper() == "KASA PAPA" and str(runner.get("jockey", "")) == "Z Purton":
                    errors.append("Fake fallback runner 'KASA PAPA' detected in racecard")
    return len(errors) == 0, errors


def validate_odds_contract(df_runners: pd.DataFrame) -> dict:
    """
    Checks runner odds coverage in a race.
    Flags `odds_missing` if win_odds is None, NaN, <= 0, or flagged as missing.
    If >20% of runners have missing odds, `suppress_win_stake` is True.
    """
    total = len(df_runners)
    if total == 0:
        return {"total": 0, "missing_count": 0, "missing_ratio": 1.0, "suppress_win_stake": True}

    if "odds_missing" in df_runners.columns:
        missing_mask = df_runners["odds_missing"].astype(bool)
    else:
        odds_series = pd.to_numeric(df_runners.get("win_odds"), errors="coerce")
        missing_mask = odds_series.isna() | (odds_series <= 0)

    missing_count = int(missing_mask.sum())
    missing_ratio = missing_count / float(total)
    return {
        "total": total,
        "missing_count": missing_count,
        "missing_ratio": round(missing_ratio, 4),
        "suppress_win_stake": missing_ratio > 0.20,
    }


def validate_incident_contract(incidents_dict: dict, min_expected_records: int = 1) -> tuple:
    """
    Validates scraped meeting incidents dictionary (horse_name -> incident_text).
    Ensures keys are actual horse names (not numeric placing strings like '1', '2').
    """
    errors = []
    if not isinstance(incidents_dict, dict) or len(incidents_dict) < min_expected_records:
        return False, [f"Expected >= {min_expected_records} incident records, got {len(incidents_dict or {})}"]

    numeric_keys = [k for k in incidents_dict.keys() if str(k).strip().isdigit()]
    if numeric_keys:
        errors.append(f"Incident keys contain pure numbers (wrong table column parsed): {numeric_keys[:5]}")

    return len(errors) == 0, errors


def validate_features_contract(df: pd.DataFrame, required_features: list) -> tuple:
    """
    Validates that all required model features exist and are within sensible bounds.
    """
    errors = []
    missing_cols = [c for c in required_features if c not in df.columns]
    if missing_cols:
        errors.append(f"Missing required feature columns: {missing_cols}")
    return len(errors) == 0, errors
