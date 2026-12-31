import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import ui_display_helpers as udh

HKT = timezone(timedelta(hours=8))


class TestUiDisplayHelpers(unittest.TestCase):
    def test_20261206_archive_exists_and_totals_match_verified_dividends(self):
        archives = udh.load_archived_meeting_results("data")
        key = ("2026-12-06", "SHA TIN")
        self.assertIn(key, archives)
        arch = archives[key]
        s = arch["summary"]
        self.assertEqual(s["total_races"], 11)
        self.assertEqual(s["winners_captured"], 7)
        self.assertEqual(s["pick1_places"], 7)
        self.assertEqual(s["q4_hits"], 6)
        self.assertEqual(s["quartet5_hits"], 2)
        self.assertEqual(s["core_staked"], 3740)
        self.assertAlmostEqual(s["core_returned"], 8422.0)
        self.assertAlmostEqual(s["core_roi_pct"], 125.2)
        self.assertAlmostEqual(arch["races"]["4"]["dividends"]["quartet"], 18636.0)
        self.assertAlmostEqual(arch["races"]["9"]["dividends"]["quartet"], 5457.0)
        self.assertAlmostEqual(arch["races"]["7"]["dividends"]["tierce"], 3162.0)

    def test_merge_reconstructs_archived_meeting_when_live_feed_advances(self):
        archives = udh.load_archived_meeting_results("data")
        upcoming_hv = [
            {
                "venue": "Happy Valley",
                "date": "2026-12-09",
                "status": "UPCOMING",
                "going": "GOOD",
                "course": "B",
                "races": [
                    {
                        "race_no": 1,
                        "time": "2026-12-09T18:40:00+08:00",
                        "class_dist": "Class 5 - 1200m",
                        "track": "TURF",
                        "course": "B",
                        "going": "GOOD",
                        "runners": [{"no": 1, "name": "SAMPLE HORSE"}],
                    }
                ],
            }
        ]
        merged = udh.merge_archived_meetings(upcoming_hv, archives, data_dir="data")
        dates_venues = [(m["date"], m["venue"]) for m in merged]
        self.assertIn(("2026-12-09", "Happy Valley"), dates_venues)
        self.assertIn(("2026-12-06", "Sha Tin"), dates_venues)
        st_m = next(m for m in merged if m["date"] == "2026-12-06")
        self.assertTrue(st_m["_results_archived"])
        self.assertEqual(len(st_m["races"]), 11)

    def test_30_hour_auto_switch_boundary_exact(self):
        archives = udh.load_archived_meeting_results("data")
        upcoming_hv = [
            {
                "venue": "Happy Valley",
                "date": "2026-12-09",
                "status": "UPCOMING",
                "going": "GOOD",
                "course": "B",
                "races": [
                    {
                        "race_no": 1,
                        "time": "2026-12-09T18:40:00+08:00",
                        "class_dist": "Class 5 - 1200m",
                        "runners": [{"no": 1, "name": "TEST RUNNER"}],
                    }
                ],
            }
        ]
        merged = udh.merge_archived_meetings(upcoming_hv, archives, data_dir="data")

        # 30.1 hours before 2026-12-09 18:40 HKT -> Tuesday 2026-12-08 12:34 HKT -> Hold Results Mode
        t_hold = datetime(2026, 12, 8, 12, 34, tzinfo=HKT)
        idx_hold, ctx_hold = udh.resolve_default_meeting_index(merged, now_hkt=t_hold, data_dir="data")
        self.assertEqual(merged[idx_hold]["date"], "2026-12-06")
        self.assertEqual(ctx_hold["mode"], "results")
        self.assertGreater(ctx_hold["hours_to_r1"], 30.0)

        # 29.9 hours before 2026-12-09 18:40 HKT -> Tuesday 2026-12-08 12:46 HKT -> Auto-flip to Upcoming
        t_flip = datetime(2026, 12, 8, 12, 46, tzinfo=HKT)
        idx_flip, ctx_flip = udh.resolve_default_meeting_index(merged, now_hkt=t_flip, data_dir="data")
        self.assertEqual(merged[idx_flip]["date"], "2026-12-09")
        self.assertEqual(ctx_flip["mode"], "upcoming")
        self.assertEqual(ctx_flip["reason"], "within_30h_window")

        # Race day morning 2026-12-09 09:00 HKT -> Always Upcoming/Live Race Mode
        t_raceday = datetime(2026, 12, 9, 9, 0, tzinfo=HKT)
        idx_rd, ctx_rd = udh.resolve_default_meeting_index(merged, now_hkt=t_raceday, data_dir="data")
        self.assertEqual(merged[idx_rd]["date"], "2026-12-09")
        self.assertEqual(ctx_rd["mode"], "upcoming")

    def test_does_not_revert_to_stale_archive_after_unarchived_meeting(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            # Create older archive 2026-12-06 AND an unarchived intermediate frozen file 2026-12-09
            arch_path = os.path.join(tmpdir, "meeting_results_20261206.json")
            with open(arch_path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "date": "2026-12-06",
                        "venue": "Sha Tin",
                        "races_meta": [{"race_no": 1, "time": "2026-12-06T12:45:00+08:00"}],
                    },
                    f,
                )
            with open(os.path.join(tmpdir, "frozen_predictions_20261206.json"), "w", encoding="utf-8") as f:
                json.dump({"Sha Tin_R1": [{"no": 1, "name": "H1"}]}, f)
            with open(os.path.join(tmpdir, "frozen_predictions_20261209.json"), "w", encoding="utf-8") as f:
                json.dump({"Happy Valley_R1": [{"no": 1, "name": "H2"}]}, f)

            archives = udh.load_archived_meeting_results(tmpdir)
            upcoming_sun = [
                {
                    "venue": "Sha Tin",
                    "date": "2026-12-13",
                    "status": "UPCOMING",
                    "races": [{"race_no": 1, "time": "2026-12-13T12:45:00+08:00", "runners": [{"no": 1, "name": "X"}]}],
                }
            ]
            merged = udh.merge_archived_meetings(upcoming_sun, archives, data_dir=tmpdir)
            # On Thursday 2026-12-10 afternoon, Dec 9 already raced -> do NOT revert back to Dec 6
            t_thu = datetime(2026, 12, 10, 14, 0, tzinfo=HKT)
            idx, ctx = udh.resolve_default_meeting_index(merged, now_hkt=t_thu, data_dir=tmpdir)
            self.assertEqual(merged[idx]["date"], "2026-12-13")
            self.assertEqual(ctx["mode"], "upcoming")

    def test_banner_overlay_data_auto_updates_per_meeting(self):
        hv_meeting = {
            "venue": "Happy Valley",
            "date": "2026-12-09",
            "going": "GOOD TO FIRM",
            "course": "C+3",
        }
        races_live = [
            {"race_no": 1, "time": "2026-12-09T18:40:00+08:00", "runners": [{"no": 1, "win_odds": 3.4}]}
        ]
        bot_rep = {"gate_status": "ok", "declared_runners": 98, "folders": {"trial_bot": {"matched_total": 98}}}
        ov_live = udh.build_banner_overlay_data(hv_meeting, races_live, is_results_mode=False, bot_report=bot_rep)
        self.assertIn("HAPPY VALLEY VIP TERMINAL", ov_live["venue_line"])
        self.assertIn("DEC 9", ov_live["venue_line"])
        self.assertIn("GOOD TO FIRM (C+3)", ov_live["venue_line"])
        self.assertEqual(ov_live["status_pill"], "LIVE HKJC ODDS")
        self.assertEqual(ov_live["status_tone"], "live")
        self.assertEqual(ov_live["bot_pill"], "AI BOTS SYNCED · 98/98 ✓")

        ov_res = udh.build_banner_overlay_data(hv_meeting, races_live, is_results_mode=True, bot_report=bot_rep)
        self.assertEqual(ov_res["status_tone"], "results")
        self.assertIn("OFFICIAL RESULTS VERIFIED", ov_res["status_pill"])

    def test_ticket_copy_text_formatting(self):
        txt = udh.build_race_ticket_copy_text("Sha Tin", 9, [5, 11, 1, 2, 10], [5, 11, 1, 2, 10], is_win_active=True)
        self.assertEqual(txt, "ST R9 | WIN+PL #5 | 1-2 Q: 5-11 | Q-Box(1-4): 5-11-1-2 | Trio/F4: 5-11-1-2-10 | Dual: #5+#10")

    def test_results_best_three_surfaces_dec06_pick1_winners(self):
        arch = udh.load_archived_meeting_results("data")[("2026-12-06", "SHA TIN")]
        mtg = udh.reconstruct_meeting_from_archive(arch, "data")
        # Populate card_rank/gs_score as app does from frozen predictions
        with open(os.path.join(PROJECT_ROOT, "data", "frozen_predictions_20261206.json"), "r", encoding="utf-8") as f:
            frozen = json.load(f)
        for race in mtg["races"]:
            race["processed_runners"] = frozen[f"Sha Tin_R{race['race_no']}"]
        locks = udh.select_results_best_bets(mtg["races"], arch, max_picks=3)
        self.assertEqual(len(locks), 3)
        self.assertEqual([x["pick_rank"] for x in locks], [1, 1, 1])
        self.assertEqual({x["race_no"] for x in locks}, {2, 8, 9})
        self.assertEqual({x["runner"]["name"] for x in locks}, {"BUSTLING CITY", "ORIENTAL SURPRISE", "GRAND PATCH"})

    def test_upcoming_best_bets_selects_2_or_max_3_excluding_vet_risks(self):
        def mk_race(rno, cls, p1_odds, p1_gs, p2_gs, vet=False):
            return {
                "race_no": rno,
                "class_dist": cls,
                "time": f"2026-12-09T19:{10+rno}:00+08:00",
                "processed_runners": [
                    {"no": 1, "name": f"H{rno}A", "card_rank": 1, "gs_score": p1_gs, "win_odds": p1_odds, "confidence": 85, "has_health_risk": vet, "win_stake_active": p1_odds <= 6.0 and not vet},
                    {"no": 2, "name": f"H{rno}B", "card_rank": 2, "gs_score": p2_gs, "win_odds": 8.0, "confidence": 75, "has_health_risk": False},
                ],
            }

        # Only 2 Tier-A runners qualify cleanly (R4 blocked by vet risk; R5 longshot 11.0)
        races_2 = [
            mk_race(1, "Class 4 - 1200m", 2.4, 21.0, 15.0, vet=False),
            mk_race(2, "Class 3 - 1650m", 3.1, 18.5, 16.0, vet=False),
            mk_race(3, "Class 3 - 1200m", 4.0, 14.2, 13.0, vet=False),  # Tier B (< 15 GS)
            mk_race(4, "Class 2 - 1200m", 1.9, 25.0, 14.0, vet=True),   # Health risk -> excluded!
            mk_race(5, "Class 4 - 1800m", 11.0, 16.5, 15.5, vet=False),
        ]
        res_2 = udh.select_upcoming_best_bets(races_2, max_picks=3, min_picks=2)
        self.assertFalse(res_2["is_premarket"])
        self.assertEqual([p["race_no"] for p in res_2["picks"]], [1, 2])
        self.assertNotIn(4, [p["race_no"] for p in res_2["picks"]])

        # When 4 Tier-A runners qualify, cap strictly at 3 (ranked by GS + separation gap + price: R1, R6, R7)
        races_4 = races_2 + [
            mk_race(6, "Class 3 - 1000m", 2.9, 19.0, 14.0, vet=False),
            mk_race(7, "Class 4 - 1200m", 3.8, 17.5, 13.0, vet=False),
        ]
        res_3 = udh.select_upcoming_best_bets(races_4, max_picks=3, min_picks=2)
        self.assertEqual(len(res_3["picks"]), 3)
        self.assertEqual({p["race_no"] for p in res_3["picks"]}, {1, 6, 7})

        # Pre-market mode (all placeholder 20.0 odds) flags cleanly
        races_pm = [
            mk_race(1, "Class 5 - 1200m", 20.0, 19.0, 15.0),
            mk_race(2, "Class 3 - 1650m", 20.0, 18.0, 14.0),
            mk_race(3, "Class 4 - 1200m", 20.0, 16.8, 13.0),
        ]
        res_pm = udh.select_upcoming_best_bets(races_pm, max_picks=3, min_picks=2)
        self.assertTrue(res_pm["is_premarket"])
        self.assertGreaterEqual(len(res_pm["picks"]), 2)
        self.assertLessEqual(len(res_pm["picks"]), 3)

    def test_results_best_exotics_returns_pure_odds_without_dollar_signs(self):
        arch = udh.load_archived_meeting_results("data")[("2026-12-06", "SHA TIN")]
        mtg = udh.reconstruct_meeting_from_archive(arch, "data")
        with open(os.path.join(PROJECT_ROOT, "data", "frozen_predictions_20261206.json"), "r", encoding="utf-8") as f:
            frozen = json.load(f)
        for race in mtg["races"]:
            race["processed_runners"] = frozen[f"Sha Tin_R{race['race_no']}"]

        locks = udh.select_results_best_bets(mtg["races"], arch, max_picks=3)
        exotics = udh.select_results_best_exotics(mtg["races"], arch, max_bets=3)
        self.assertEqual(len(exotics), 3)
        # Top 3 cashed exotics on Dec 6 are R4 (1,863.6x Quartet), R9 (545.7x Quartet), R7 (316.2x Tierce)
        self.assertEqual([e["race_no"] for e in exotics], [4, 9, 7])
        self.assertEqual(exotics[0]["headline_odds"], "1,863.6x")
        self.assertEqual(exotics[1]["headline_odds"], "545.7x")
        self.assertEqual(exotics[2]["headline_odds"], "316.2x")

        # Strict zero '$' sign enforcement across top cards & archive pills
        for l in locks:
            self.assertNotIn("$", l["reason"])
        for e in exotics:
            self.assertNotIn("$", e["headline_odds"])
            self.assertNotIn("$", e["detail_line"])
        for rno_s, r_res in arch["races"].items():
            self.assertNotIn("$", r_res.get("pill_label", ""))
            for cb in r_res.get("cashed_badges", []):
                self.assertNotIn("$", cb.get("label", ""))

    def test_upcoming_best_exotics_builds_safe_qpl_core_qin_and_10x_forecast(self):
        def mk_ex_race(rno, p_probs, p_odds, vet1=False):
            return {
                "race_no": rno,
                "class_dist": "Class 3 - 1200m",
                "time": f"2026-12-09T19:{10+rno}:00+08:00",
                "processed_runners": [
                    {
                        "no": i + 1,
                        "name": f"H{rno}_{i+1}",
                        "card_rank": i + 1,
                        "model_prob": pr,
                        "gs_score": pr * 100.0,
                        "win_odds": od,
                        "odds_missing": False,
                        "has_health_risk": (vet1 and i == 0),
                    }
                    for i, (pr, od) in enumerate(zip(p_probs, p_odds))
                ],
            }

        races = [
            mk_ex_race(1, [0.22, 0.16, 0.14, 0.12, 0.04], [2.8, 5.2, 6.5, 8.0, 18.0]),  # Q-comp=60, FCT P1(2.8)->P2(5.2)=10.5x, P3=13.1x, P4=16.1x
            mk_ex_race(2, [0.25, 0.20, 0.15, 0.10, 0.03], [2.1, 4.0, 6.0, 9.0, 22.0], vet1=True),  # vet risk Top2 -> excluded
            mk_ex_race(3, [0.18, 0.15, 0.12, 0.11, 0.08], [4.5, 6.0, 7.5, 9.0, 12.0]),
            mk_ex_race(4, [0.24, 0.18, 0.14, 0.11, 0.05], [2.9, 4.8, 6.8, 8.8, 16.0]),  # highest Top-3 (56%) & Top-2 (42%)
        ]
        res = udh.select_upcoming_best_exotics(races, max_bets=3, min_bets=2)
        self.assertFalse(res["is_premarket"])
        self.assertEqual(len(res["bets"]), 3)
        self.assertEqual([b["bet_type"] for b in res["bets"]], ["qpl_safe", "quinella_core", "forecast_10x"])

        # Healthy races diversified across all 3 distinct bets; vet-risk R2 strictly excluded!
        self.assertNotIn(2, [b["race_no"] for b in res["bets"]])
        self.assertEqual(len({b["race_no"] for b in res["bets"]}), 3)

        # Bet 1: Safe Quinella Place (QPL) — Top 3 runners
        b1 = res["bets"][0]
        self.assertEqual(len(b1["box_runners"]), 3)
        self.assertIn("QPL", b1["headline_pool"])

        # Bet 2: Core Quinella — Top 4 runners
        b2 = res["bets"][1]
        self.assertEqual(len(b2["box_runners"]), 4)
        self.assertIn("QUINELLA", b2["headline_pool"])

        # Bet 3: Forecast Box (1-4) (12 Combos) on #1 Win Lock race (R4, GS 24, +6 gap) + Banker fallback option
        b3 = res["bets"][2]
        self.assertEqual(b3["race_no"], 4)
        self.assertIn("FORECAST BOX", b3["headline_pool"])
        self.assertEqual(len(b3["box_runners"]), 4)
        self.assertIn("anchor_runner", b3)
        self.assertEqual([r["no"] for r in b3["partner_runners"]], [2, 3, 4])
        self.assertIn("FCT Box(4):", b3["detail_line"])
        self.assertIn("12 Combos", b3["detail_line"])
        self.assertIn("Banker:", b3["detail_line"])
        self.assertIn("Est.", b3["detail_line"])

        for b in res["bets"]:
            self.assertNotIn("$", b["detail_line"])
            self.assertNotIn("$", b["badge_text"])

    def test_shimmer_only_on_pick1_prorace_and_winner_postrace(self):
        # Pre-race / Upcoming: only Pick 1 shines
        self.assertTrue(udh.should_use_crown_shimmer(1, is_results_mode=False, actual_pla=None))
        self.assertFalse(udh.should_use_crown_shimmer(2, is_results_mode=False, actual_pla=None))
        self.assertFalse(udh.should_use_crown_shimmer(4, is_results_mode=False, actual_pla=None))

        # Post-race: ONLY the winning pick shines (even if it was Pick 4), NEVER losing Pick 1
        self.assertFalse(udh.should_use_crown_shimmer(1, is_results_mode=True, actual_pla=4))
        self.assertFalse(udh.should_use_crown_shimmer(1, is_results_mode=True, actual_pla=None))
        self.assertTrue(udh.should_use_crown_shimmer(4, is_results_mode=True, actual_pla=1))
        self.assertTrue(udh.should_use_crown_shimmer(1, is_results_mode=True, actual_pla=1))

    def test_vip_password_gate_helpers(self):
        self.assertEqual(udh.DEFAULT_VIP_ACCESS_PASSWORD, "DONKEY1337")
        self.assertTrue(udh.verify_vip_password("DONKEY1337"))
        self.assertTrue(udh.verify_vip_password("donkey1337"))
        self.assertTrue(udh.verify_vip_password("  Donkey1337  "))
        self.assertFalse(udh.verify_vip_password("BLUE333"))
        self.assertFalse(udh.verify_vip_password("BOXER333"))
        self.assertFalse(udh.verify_vip_password("BOXER"))
        self.assertFalse(udh.verify_vip_password("BLUEXMAS"))
        self.assertFalse(udh.verify_vip_password("BABYBLUE"))
        self.assertFalse(udh.verify_vip_password("POWDERBLUE"))
        self.assertFalse(udh.verify_vip_password("SILKYSMOOTH"))
        self.assertFalse(udh.verify_vip_password("WRONGPASS"))
        self.assertFalse(udh.verify_vip_password(""))
        self.assertFalse(udh.verify_vip_password(None))

        tok = udh.compute_vip_session_token()
        self.assertEqual(len(tok), 20)
        self.assertNotIn("DONKEY1337", tok.upper())
        self.assertTrue(udh.verify_vip_session_token(tok))
        self.assertTrue(udh.verify_vip_session_token([tok]))
        self.assertFalse(udh.verify_vip_session_token("00000000000000000000"))
        self.assertFalse(udh.verify_vip_session_token(""))

    def test_hko_track_weather_parser_happy_valley_and_shatin(self):
        sample_storm = {
            "temperature": {"data": [{"place": "Happy Valley", "value": 24}, {"place": "Sha Tin", "value": 23}]},
            "rainfall": {"data": [{"place": "Wan Chai", "max": 7}, {"place": "Sha Tin", "max": 0}]},
            "humidity": {"data": [{"value": 96}]},
            "icon": [63],
            "warningMessage": ["The Thunderstorm Warning has been issued."],
        }
        hv = udh.parse_hko_track_weather(sample_storm, "Happy Valley")
        self.assertTrue(hv["ok"])
        self.assertEqual(hv["station"], "Happy Valley")
        self.assertEqual(hv["temp_c"], 24)
        self.assertEqual(hv["rain_mm"], 7.0)
        self.assertTrue(hv["is_wet_or_warn"])
        self.assertIn("24°C", hv["headline"])
        self.assertIn("7mm/h", hv["headline"])
        self.assertIn("Thunderstorm Warning", hv["subline"])

        sample_dry = {
            "temperature": {"data": [{"place": "Happy Valley", "value": 22}, {"place": "Sha Tin", "value": 21}]},
            "rainfall": {"data": [{"place": "Wan Chai", "max": 0}, {"place": "Sha Tin", "max": 0}]},
            "humidity": {"data": [{"value": 65}]},
            "icon": [50],
            "warningMessage": [],
        }
        st_wx = udh.parse_hko_track_weather(sample_dry, "Sha Tin")
        self.assertTrue(st_wx["ok"])
        self.assertEqual(st_wx["station"], "Sha Tin")
        self.assertEqual(st_wx["temp_c"], 21)
        self.assertFalse(st_wx["is_wet_or_warn"])
        self.assertIn("21°C", st_wx["headline"])
        self.assertIn("Dry", st_wx["headline"])

        fb = udh.parse_hko_track_weather(None, "Happy Valley")
        self.assertFalse(fb["ok"])
        self.assertEqual(fb["station"], "Happy Valley")

    def test_whr_youtube_live_vs_videos_resolver(self):
        live_html = '<link rel="canonical" href="https://www.youtube.com/watch?v=abc123XYZ"> "isLive":true'
        res_live = udh.parse_youtube_live_status(live_html)
        self.assertTrue(res_live["is_live"])
        self.assertEqual(res_live["url"], "https://www.youtube.com/watch?v=abc123XYZ")

        offline_html = '<link rel="canonical" href="https://www.youtube.com/channel/UCSuzEzGo0zIK0wcpr8j46QQ"> "isLive":false'
        res_off = udh.parse_youtube_live_status(offline_html)
        self.assertFalse(res_off["is_live"])
        self.assertEqual(res_off["url"], "https://www.youtube.com/@WHR-HK/videos")

        res_none = udh.parse_youtube_live_status(None)
        self.assertFalse(res_none["is_live"])
        self.assertEqual(res_none["url"], "https://www.youtube.com/@WHR-HK/videos")

    def test_win_locks_require_separation_gap_over_co_favorite_dead_heats(self):
        def mk_r(rno, p1_odds, p1_gs, p2_gs):
            return {
                "race_no": rno,
                "class_dist": "Class 3 - 1650m",
                "time": f"2026-12-16T20:{10+rno}:00+08:00",
                "processed_runners": [
                    {"no": 1, "name": f"LOCK_{rno}", "card_rank": 1, "gs_score": p1_gs, "win_odds": p1_odds, "confidence": 85, "has_health_risk": False, "win_stake_active": 1},
                    {"no": 2, "name": f"DANGER_{rno}", "card_rank": 2, "gs_score": p2_gs, "win_odds": 6.5, "confidence": 80, "has_health_risk": False},
                ],
            }

        # R8 has only +0.4 GS gap (co-favorite race better suited for Quinella), while R3 (+4.7), R6 (+4.0), R7 (+2.2) have clear solo separation
        races = [
            mk_r(3, 2.7, 24.2, 19.5),
            mk_r(6, 4.2, 17.7, 13.7),
            mk_r(7, 5.5, 17.0, 14.8),
            mk_r(8, 5.0, 18.7, 18.3),  # +0.4 GS gap -> must NOT displace R7 (+2.2 GS gap) as a solo Tier A Win Lock
        ]
        res = udh.select_upcoming_best_bets(races, max_picks=3, min_picks=2)
        self.assertEqual([p["race_no"] for p in res["picks"]], [3, 6, 7])
        for p in res["picks"]:
            self.assertIn("GS Gap", p["reason"])
            self.assertNotIn(f"GS {p['gs_score']:.1f}", p["reason"])

    def test_steward_recurrence_blocked_from_vip_win_locks(self):
        """Steward-flagged repeat bleeders / cardiac risks stay in Top 5 exotics but never take VIP solo Win Locks."""
        races = [
            {
                "race_no": 5,
                "class_dist": "Class 4 - 1200m",
                "runners": [
                    {"no": 3, "name": "UNSTOPPAPLE", "code": "L205", "gs_score": 21.0, "card_rank": 1, "win_odds": 3.5, "confidence": 85, "has_health_risk": False, "win_stake_active": 0},
                    {"no": 2, "name": "GOLDEN CHAMP", "code": "K100", "gs_score": 16.0, "card_rank": 2, "win_odds": 6.1, "confidence": 76, "has_health_risk": False, "win_stake_active": 0},
                ],
            },
            {
                "race_no": 3,
                "class_dist": "Class 4 - 1000m",
                "runners": [
                    {"no": 2, "name": "SUPER BOOM", "code": "M005", "gs_score": 19.7, "card_rank": 1, "win_odds": 2.8, "confidence": 85, "has_health_risk": False, "win_stake_active": 1},
                    {"no": 4, "name": "FLOWING RICHES", "code": "K293", "gs_score": 11.8, "card_rank": 2, "win_odds": 6.5, "confidence": 68, "has_health_risk": False, "win_stake_active": 0},
                ],
            },
            {
                "race_no": 9,
                "class_dist": "Class 3 - 1400m",
                "runners": [
                    {"no": 2, "name": "YOUNG ARCHER", "code": "L478", "gs_score": 17.8, "card_rank": 1, "win_odds": 3.6, "confidence": 85, "has_health_risk": False, "win_stake_active": 1},
                    {"no": 1, "name": "RIDING TOGETHER", "code": "K081", "gs_score": 16.0, "card_rank": 2, "win_odds": 5.0, "confidence": 79, "has_health_risk": False, "win_stake_active": 0},
                ],
            },
        ]
        steward_risks = {"L205": {"horse_code": "L205", "name": "UNSTOPPAPLE", "recurrence_reason": "2 tracheal bleeds in 60d"}}
        res = udh.select_upcoming_best_bets(races, max_picks=3, min_picks=2, steward_risks=steward_risks)
        self.assertEqual([p["race_no"] for p in res["picks"]], [3, 9])
        self.assertNotIn("UNSTOPPAPLE", [p.get("horse_name") or (p.get("runner") or {}).get("name") for p in res["picks"]])

    def test_steward_recurrence_forwarded_in_upcoming_best_exotics(self):
        """Steward-flagged runners must not be chosen as Forecast Banker anchor or Safe QPL/Core QIN Top-2 when healthy races exist."""
        def mk_full_race(rno, p1_code, p1_name, p1_gs, p1_odds):
            return {
                "race_no": rno,
                "class_dist": "Class 4 - 1600m",
                "time": f"2027-01-01T1{rno}:00:00+08:00",
                "processed_runners": [
                    {"no": 1, "code": p1_code, "name": p1_name, "card_rank": 1, "gs_score": p1_gs, "model_prob": p1_gs / 100.0, "win_odds": p1_odds, "confidence": 85, "has_health_risk": False},
                    {"no": 2, "code": f"A{rno}02", "name": f"H2_{rno}", "card_rank": 2, "gs_score": 16.0, "model_prob": 0.16, "win_odds": 7.5, "confidence": 75, "has_health_risk": False},
                    {"no": 3, "code": f"A{rno}03", "name": f"H3_{rno}", "card_rank": 3, "gs_score": 13.0, "model_prob": 0.13, "win_odds": 9.0, "confidence": 65, "has_health_risk": False},
                    {"no": 4, "code": f"A{rno}04", "name": f"H4_{rno}", "card_rank": 4, "gs_score": 11.0, "model_prob": 0.11, "win_odds": 11.0, "confidence": 55, "has_health_risk": False},
                    {"no": 5, "code": f"A{rno}05", "name": f"H5_{rno}", "card_rank": 5, "gs_score": 7.0, "model_prob": 0.07, "win_odds": 15.0, "confidence": 40, "has_health_risk": False},
                ],
            }

        races = [
            mk_full_race(6, "L268", "QUANTUM LEGEND", 26.0, 3.5),
            mk_full_race(3, "L112", "PACKING FIGHTER", 24.0, 2.5),
            mk_full_race(8, "L411", "SOLID STATE", 22.0, 3.3),
            mk_full_race(10, "L171", "POWER OF VITAM", 21.0, 4.5),
        ]
        steward_risks = {"L268": {"horse_code": "L268", "name": "QUANTUM LEGEND", "recurrence_reason": "bleed within 90d"}}
        ex = udh.select_upcoming_best_exotics(races, max_bets=3, min_bets=2, steward_risks=steward_risks)
        chosen_rnos = [b["race_no"] for b in ex["bets"]]
        self.assertEqual(len(chosen_rnos), 3)
        self.assertNotIn(6, chosen_rnos)


if __name__ == "__main__":
    unittest.main()
