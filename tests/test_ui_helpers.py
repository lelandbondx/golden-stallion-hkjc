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


if __name__ == "__main__":
    unittest.main()
