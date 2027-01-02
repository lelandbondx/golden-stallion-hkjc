"""
Unit & Integration Tests for Read-Only Multi-Bot Feeds Importer (`bot_feeds_import.py`)
and Trial Processing Bugfixes (`process_trials.py`).
Uses offline fixtures copied from `trial-data @ b144f26` under `tests/fixtures/bot_feeds/`.
Never writes into `data/`.
"""

import copy
import csv
import io
import json
import logging
import math
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import bot_feeds_import as bfi
import data.automated_feeds as automated_feeds
import process_trials

FIXTURE_ROOT = os.path.join(REPO_ROOT, "tests", "fixtures", "bot_feeds")


def make_fixture_transport(overrides=None, missing_paths=None):
    overrides = overrides or {}
    missing_paths = set(missing_paths or ())

    def _transport(folder: str, relpath: str) -> bytes:
        key = f"{folder}/{relpath}"
        if key in missing_paths:
            raise FileNotFoundError(key)
        if key in overrides:
            val = overrides[key]
            return val() if callable(val) else val
        path = os.path.join(FIXTURE_ROOT, folder, relpath)
        if not os.path.exists(path):
            raise FileNotFoundError(path)
        with open(path, "rb") as f:
            return f.read()

    return _transport


class TestBotFeedsImport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache_dir = self.tmp.name
        bfi._MEM_MEETING_CACHE.clear()
        with open(os.path.join(FIXTURE_ROOT, "st_20261114_meeting_72f7759.json"), "r", encoding="utf-8") as f:
            self.st_meeting = json.load(f)
        self.st_runners = [
            {**rn, "race_no": rc["race_no"]}
            for rc in self.st_meeting["races"]
            for rn in rc["runners"]
        ]
        self._env_backup = dict(os.environ)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env_backup)
        bfi._MEM_MEETING_CACHE.clear()
        self.tmp.cleanup()

    def test_01_sha256_mismatch_rejects_and_keeps_cache(self):
        """sha256 mismatch retries once, logs health fail, and preserves last good cache."""
        transport_ok = make_fixture_transport()
        with patch.object(bfi, "record_health") as mock_hlth:
            parsed1, meta1 = bfi.fetch_bot_folder(
                "steward", cache_dir=self.cache_dir, transport_fn=transport_ok, retry_delay_s=0.0
            )
            self.assertIsNotNone(parsed1)
            self.assertEqual(meta1["status"], "ok")
            mock_hlth.assert_not_called()

            attempts = {"n": 0}

            def _bad_records():
                attempts["n"] += 1
                with open(os.path.join(FIXTURE_ROOT, "steward", "records.csv"), "rb") as f:
                    return f.read() + b"\n"

            transport_bad = make_fixture_transport(overrides={"steward/records.csv": _bad_records})
            parsed2, meta2 = bfi.fetch_bot_folder(
                "steward", cache_dir=self.cache_dir, transport_fn=transport_bad, retry_delay_s=0.0
            )
            self.assertEqual(attempts["n"], 2)  # initial + 1 retry
            self.assertEqual(meta2["status"], "stale_cache")
            self.assertIsNotNone(parsed2)
            self.assertEqual(len(parsed2["records_rows"]), 174)
            mock_hlth.assert_called()
            self.assertEqual(mock_hlth.call_args[0][0], "bot_feed_steward")
            self.assertEqual(mock_hlth.call_args[0][1], "fail")

    def test_02_row_count_mismatch_rejects_and_keeps_cache(self):
        """Row-count mismatch fails validation and preserves last good cache."""
        transport_ok = make_fixture_transport()
        bfi.fetch_bot_folder("replay", cache_dir=self.cache_dir, transport_fn=transport_ok, retry_delay_s=0.0)

        with open(os.path.join(FIXTURE_ROOT, "replay", "manifest.json"), "r", encoding="utf-8") as f:
            bad_manifest = json.load(f)
        bad_manifest["total_rows"] = 999

        transport_bad = make_fixture_transport(
            overrides={"replay/manifest.json": json.dumps(bad_manifest).encode("utf-8")}
        )
        with patch.object(bfi, "record_health") as mock_hlth:
            parsed, meta = bfi.fetch_bot_folder(
                "replay", cache_dir=self.cache_dir, transport_fn=transport_bad, retry_delay_s=0.0
            )
            self.assertEqual(meta["status"], "stale_cache")
            self.assertEqual(len(parsed["all_rows"]), 255)
            mock_hlth.assert_called_with("bot_feed_replay", "fail", metrics={"ref": "trial-data"}, error=unittest.mock.ANY)

    def test_03_absent_optional_manifest_files_warn_only(self):
        """trial_bot JSONs listed in manifest sha256 but absent produce a warning, not failure."""
        transport = make_fixture_transport()
        with patch.object(bfi, "record_health") as mock_hlth:
            parsed, meta = bfi.fetch_bot_folder(
                "trial_bot", cache_dir=self.cache_dir, transport_fn=transport, retry_delay_s=0.0
            )
            self.assertIsNotNone(parsed)
            self.assertEqual(meta["status"], "ok")
            mock_hlth.assert_not_called()
            warn_txt = " ".join(meta["warnings"])
            self.assertIn("declared_trials_latest.json", warn_txt)
            self.assertIn("meeting_2026-11-14_ST.json", warn_txt)

    def test_04_missing_required_column_fails_that_folder_only(self):
        """Missing required column rejects only that folder; other folders still load."""
        with open(os.path.join(FIXTURE_ROOT, "grok_rising", "manifest.json"), "r", encoding="utf-8") as f:
            gm = json.load(f)

        # Strip required `evidence` column from one grok_rising CSV while leaving grok_rising empty
        with open(os.path.join(FIXTURE_ROOT, "grok_rising", "2026-11-14_ST.csv"), "r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
            cols = [c for c in rows[0].keys() if c != "evidence"]
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({k: r[k] for k in cols})
        bad_bytes = buf.getvalue().encode("utf-8")
        gm["sha256"]["2026-11-14_ST.csv"] = bfi._sha256_bytes(bad_bytes)

        transport = make_fixture_transport(
            overrides={
                "grok_rising/2026-11-14_ST.csv": bad_bytes,
                "grok_rising/manifest.json": json.dumps(gm).encode("utf-8"),
            }
        )
        with patch.object(bfi, "record_health") as mock_hlth:
            feats, rep = bfi.load_bot_feeds(
                "2026-11-14",
                "ST",
                self.st_runners,
                cache_dir=self.cache_dir,
                transport_fn=transport,
                retry_delay_s=0.0,
            )
            self.assertEqual(rep["folders"]["grok_rising"]["status"], "fail")
            self.assertIn("evidence", rep["folders"]["grok_rising"]["error"])
            self.assertEqual(rep["folders"]["trial_bot"]["status"], "ok")
            self.assertEqual(rep["folders"]["trial_bot"]["matched_total"], 153)
            self.assertEqual(rep["gate_status"], "ok")
            mock_hlth.assert_called()

    def test_05_boolean_parsing(self):
        self.assertIs(bfi.parse_tri_bool("True"), True)
        self.assertIs(bfi.parse_tri_bool("true"), True)
        self.assertIs(bfi.parse_tri_bool("False"), False)
        self.assertIs(bfi.parse_tri_bool("false"), False)
        self.assertIsNone(bfi.parse_tri_bool("unknown"))
        self.assertIsNone(bfi.parse_tri_bool(""))
        self.assertIsNone(bfi.parse_tri_bool("missing"))

    def test_06_horse_name_normalization(self):
        self.assertEqual(bfi.normalize_horse_name("lady\u2019s love "), "LADY'S LOVE")
        self.assertEqual(bfi.normalize_horse_name("  glorious   st  paul\u2019s "), "GLORIOUS ST PAUL'S")

    def test_07_steward_meeting_id_parsing(self):
        self.assertEqual(bfi.parse_steward_meeting_id("HV-20261111"), ("2026-11-11", "HV"))
        self.assertEqual(bfi.parse_steward_meeting_id("ST-20261114-precheck"), ("2026-11-14", "ST"))

    def test_08_replay_finish_parsing(self):
        self.assertEqual(bfi.parse_replay_finish("7 DH"), (7, True))
        self.assertEqual(bfi.parse_replay_finish("1"), (1, False))
        self.assertEqual(bfi.parse_replay_finish(""), (None, False))

        # Check end-to-end replay feature extraction
        out_dh = bfi._extract_replay_features([{"meeting_date": "2026-11-11", "race_no": "3", "finish": "7 DH", "flags": "traffic", "traffic": "true", "wide_no_cover": "false", "slow_away": "false"}])
        self.assertEqual(out_dh["bot_replay_finish"], 7)
        self.assertIs(out_dh["bot_replay_dead_heat"], True)
        out_blank = bfi._extract_replay_features([{"meeting_date": "2026-11-11", "race_no": "3", "finish": "", "flags": "", "traffic": "", "wide_no_cover": "", "slow_away": ""}])
        self.assertNotIn("bot_replay_finish", out_blank)

    def test_09_join_by_code_and_logged_name_fallback(self):
        """Joins by horse_code first; falls back to normalized name & logs when code absent."""
        transport = make_fixture_transport()
        sample_runners = [
            {"race_no": 1, "no": 1, "name": "ALMIGHTY WARRIOR", "code": "L245"},
            {"race_no": 1, "no": 2, "name": "happy pegasus"},  # no code -> fallback
        ]
        with patch.object(bfi, "record_health"), self.assertLogs("bot_feeds_import", level="INFO") as cm:
            feats, rep = bfi.load_bot_feeds(
                "2026-11-14",
                "ST",
                sample_runners,
                cache_dir=self.cache_dir,
                transport_fn=transport,
                retry_delay_s=0.0,
            )
        tb = rep["folders"]["trial_bot"]
        self.assertEqual(tb["matched_by_code"], 1)
        self.assertEqual(tb["matched_by_name"], 1)
        self.assertIn("ALMIGHTY WARRIOR", feats)
        self.assertIn("HAPPY PEGASUS", feats)
        self.assertTrue(any("Bot Feeds Name Fallback" in msg and "HAPPY PEGASUS" in msg for msg in cm.output))

    def test_10_trial_bot_meeting_mismatch_fails_gate(self):
        """ST 14 Nov CSV with target HV 18 Nov produces no trial_bot features and fails gate."""
        transport = make_fixture_transport()
        hv_runners = [{"race_no": 1, "no": 1, "name": "ALMIGHTY WARRIOR", "code": "L245"}]
        with patch.object(bfi, "record_health") as mock_hlth:
            feats, rep = bfi.load_bot_feeds(
                "2026-11-18",
                "HV",
                hv_runners,
                cache_dir=self.cache_dir,
                transport_fn=transport,
                retry_delay_s=0.0,
            )
            self.assertEqual(rep["folders"]["trial_bot"]["matched_total"], 0)
            self.assertEqual(rep["folders"]["trial_bot"]["rows_for_target_meeting"], 0)
            self.assertEqual(rep["gate_status"], "fail")
            self.assertNotIn("bot_trial_pos", feats.get("ALMIGHTY WARRIOR", {}))
            mock_hlth.assert_called()

    def test_11_coverage_gate_and_strict_exception(self):
        """3 declared + 1 standby with 2 matched -> 66.7% fail, standby excluded, strict raises."""
        runners = [
            {"race_no": 1, "no": 1, "name": "H1", "code": "A001"},
            {"race_no": 1, "no": 2, "name": "H2", "code": "A002"},
            {"race_no": 1, "no": 3, "name": "H3", "code": "A003"},
            {"race_no": 1, "no": "", "name": "H4_SB", "code": "A004", "runner_status": "standby", "standby_order": "1"},
        ]
        feats = {"H1": {"bot_trial_pos": 1}, "H2": {"bot_trial_pos": 2}}
        match_stats = {
            "trial_bot": {
                "matched_by_code": 2,
                "matched_by_name": 0,
                "unmatched": ["R1-3 H3 (A003)"],
                "fresh": 2,
                "stale": 0,
                "missing_trial": 1,
                "rows_for_target_meeting": 2,
            }
        }
        with patch.object(bfi, "record_health") as mock_hlth:
            rep = bfi.check_bot_coverage(
                "2026-11-18", "HV", runners, feats, threshold=0.95, match_stats=match_stats, cache_dir=self.cache_dir
            )
            self.assertEqual(rep["declared_runners"], 3)
            self.assertEqual(rep["standby_runners"], 1)
            self.assertAlmostEqual(rep["folders"]["trial_bot"]["coverage_ratio"], 0.6667, places=3)
            self.assertEqual(rep["gate_status"], "fail")
            self.assertEqual(rep["folders"]["trial_bot"]["unmatched"], ["R1-3 H3 (A003)"])
            mock_hlth.assert_called()

            os.environ["BOT_COVERAGE_STRICT"] = "1"
            with self.assertRaises(RuntimeError):
                bfi.check_bot_coverage(
                    "2026-11-18", "HV", runners, feats, threshold=0.95, match_stats=match_stats, cache_dir=self.cache_dir
                )

    def test_12_real_fixture_153_declared_matched(self):
        """Real trial-data @ b144f26 fixture matches 153/153 declared runners for ST 14 Nov."""
        transport = make_fixture_transport()
        with patch.object(bfi, "record_health") as mock_hlth:
            feats, rep = bfi.load_bot_feeds(
                "2026-11-14",
                "ST",
                self.st_runners,
                cache_dir=self.cache_dir,
                transport_fn=transport,
                retry_delay_s=0.0,
            )
            self.assertEqual(rep["declared_runners"], 153)
            self.assertEqual(rep["folders"]["trial_bot"]["matched_total"], 153)
            self.assertEqual(rep["folders"]["trial_bot"]["coverage_ratio"], 1.0)
            self.assertEqual(rep["gate_status"], "ok")
            mock_hlth.assert_not_called()

    def test_13_empty_median_omits_speed_vs_median(self):
        """Runner with empty median_sec (BEAUTY WAVES H294) has no bot_trial_speed_vs_median_sec key."""
        transport = make_fixture_transport()
        with patch.object(bfi, "record_health"):
            feats, _ = bfi.load_bot_feeds(
                "2026-11-14",
                "ST",
                self.st_runners,
                cache_dir=self.cache_dir,
                transport_fn=transport,
                retry_delay_s=0.0,
            )
        self.assertIn("BEAUTY WAVES", feats)
        bw = feats["BEAUTY WAVES"]
        self.assertNotIn("bot_trial_speed_vs_median_sec", bw)
        self.assertNotIn("bot_flag_fast", bw)
        self.assertNotIn("bot_flag_slow", bw)
        self.assertEqual(bw.get("bot_trial_median_n"), 3)
        self.assertNotEqual(bw["bot_sources"]["trial_bot"], bw["bot_sources"]["steward"])

    def test_14_no_core_or_bot_key_ever_none(self):
        """Neither shadow nor live mode ever sets a core key or bot key to None or NaN."""
        transport = make_fixture_transport()
        os.environ["SILKS_BOT_FEEDS_CACHE"] = self.cache_dir
        for mode, live_trials in [("shadow", "0"), ("live", "1")]:
            os.environ["SILKS_BOT_FEEDS"] = mode
            os.environ["SILKS_BOT_LIVE_TRIALS"] = live_trials
            merged = bfi.merge_bot_features(
                {},
                self.st_meeting,
                self.st_runners,
                cache_dir=self.cache_dir,
                transport_fn=transport,
                retry_delay_s=0.0,
            )
            self.assertGreaterEqual(len(merged), 153)
            for hname, hdict in merged.items():
                for k, v in hdict.items():
                    self.assertIsNotNone(v, f"{mode}: {hname}.{k} must never be None")
                    if isinstance(v, float):
                        self.assertFalse(math.isnan(v), f"{mode}: {hname}.{k} must never be NaN")

    def test_15_load_trial_bot_feed_list_rejects_missing_position(self):
        """Regression guard: data/automated_feeds.py list branch rejects items missing position."""
        tmp_json = os.path.join(self.cache_dir, "bad_trial_list.json")
        payload = [
            {"horse": "BAD HORSE", "total_runners": 10, "speed_diff": 0.4},  # missing position
            {"horse": "GOOD HORSE", "position": 1, "total_runners": 10, "speed_diff": 0.6},
        ]
        with open(tmp_json, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        with patch.object(automated_feeds, "TRIAL_BOT_CANDIDATES", [tmp_json]):
            tf, meta = automated_feeds.load_trial_bot_feed()
        self.assertNotIn("BAD HORSE", tf)
        self.assertIn("GOOD HORSE", tf)
        self.assertEqual(meta["rejected_incomplete"], 1)

    def test_16_grok_bot_vs_rising_no_double_count_and_diff_logged(self):
        """grok_bot identical keys produce zero diff and no double-counting; diffs log warning."""
        transport = make_fixture_transport()
        hv_plus_runners = [{"race_no": 1, "no": 1, "name": "WINNING BEAUTY", "code": "K230"}]
        # On 2026-11-18, grok_rising has 2026-11-14 ST + 2026-11-11 HV rows.
        # Quick Check on any runner in grok_rising (CIRCUIT DUFFY J501 from ST 2026-11-14).
        test_runners = [{"race_no": 1, "no": 1, "name": "CIRCUIT DUFFY", "code": "J501"}]
        with patch.object(bfi, "record_health"):
            feats, rep = bfi.load_bot_feeds(
                "2026-11-18",
                "HV",
                test_runners,
                cache_dir=self.cache_dir,
                transport_fn=transport,
                retry_delay_s=0.0,
            )
        self.assertEqual(rep["folders"]["grok_bot_crosscheck"]["diff_count"], 0)
        # J501 has exactly 1 flag in 2026-11-14_ST.csv -> must NOT be doubled to 2
        self.assertEqual(len(feats["CIRCUIT DUFFY"]["bot_ev_flags"]), 1)

        # Now inject a differing priority in grok_bot/all_ev_records.csv
        with open(os.path.join(FIXTURE_ROOT, "grok_bot", "all_ev_records.csv"), "r", encoding="utf-8") as f:
            gb_rows = list(csv.DictReader(f))
            gb_cols = list(gb_rows[0].keys())
        gb_rows[0]["priority"] = "critical"
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=gb_cols)
        w.writeheader()
        w.writerows(gb_rows)

        transport_diff = make_fixture_transport(overrides={"grok_bot/all_ev_records.csv": buf.getvalue().encode("utf-8")})
        with patch.object(bfi, "record_health"), self.assertLogs("bot_feeds_import", level="WARNING") as cm:
            _, rep_diff = bfi.load_bot_feeds(
                "2026-11-18",
                "HV",
                test_runners,
                cache_dir=os.path.join(self.cache_dir, "diff_run"),
                transport_fn=transport_diff,
                retry_delay_s=0.0,
            )
        self.assertGreater(rep_diff["folders"]["grok_bot_crosscheck"]["diff_count"], 0)
        self.assertTrue(any("Grok Feed Crosscheck" in msg for msg in cm.output))

    def test_17_off_mode_returns_trial_features_unchanged(self):
        os.environ["SILKS_BOT_FEEDS"] = "off"
        base = {"MY HORSE": {"best_trial_pos_ratio": 0.25}}

        def _should_not_be_called(*args, **kwargs):
            raise AssertionError("Transport must not be called in off mode")

        res = bfi.merge_bot_features(base, self.st_meeting, self.st_runners, transport_fn=_should_not_be_called)
        self.assertIs(res, base)

    def test_18_shadow_mode_byte_identical_race_scoring(self):
        """off mode vs shadow mode produces byte-identical model_prob and gs_score on ST 14 Nov R1."""
        with open(os.path.join(FIXTURE_ROOT, "st_20261114_r1_72f7759.json"), "r", encoding="utf-8") as f:
            r1_frozen = json.load(f)
        with open(os.path.join(REPO_ROOT, "data", "engineered_trial_features.json"), "r", encoding="utf-8") as f:
            base_tf = json.load(f)

        from monitoring.contracts import (
            evaluate_debutant_relaxed_trial_waiver,
            evaluate_pick5_sleeper_candidates,
            compute_telemetry_harmony_multipliers,
        )
        transport = make_fixture_transport()
        os.environ["SILKS_BOT_FEEDS_CACHE"] = self.cache_dir

        def _score_race(mode: str):
            os.environ["SILKS_BOT_FEEDS"] = mode
            bfi._MEM_MEETING_CACHE.clear()
            tf = bfi.merge_bot_features(
                base_tf,
                self.st_meeting,
                self.st_runners,
                cache_dir=self.cache_dir,
                transport_fn=transport,
                retry_delay_s=0.0,
            )
            df = pd.DataFrame(copy.deepcopy(r1_frozen))
            df["clean_name"] = df["name"].astype(str).str.upper().str.strip()
            df["model_prob"] = pd.to_numeric(df["raw_model_prob"], errors="coerce")
            is_deb = np.ones(len(df), dtype=bool)
            has_strong = np.array(
                [
                    (
                        nm in tf
                        and tf[nm].get("best_trial_pos_ratio", 1.0) <= 0.35
                        and (bool(tf[nm].get("high_quality_trial", False)) or (int(tf[nm].get("recent_top2_trials", 0)) >= 1 and tf[nm].get("best_trial_speed_diff", 0.0) > 0.0))
                    )
                    for nm in df["clean_name"]
                ],
                dtype=bool,
            )
            waive = evaluate_debutant_relaxed_trial_waiver(df, is_deb, has_strong, tf, race_no=1)
            probs = np.where((df["win_odds"] >= 20.0) & (~waive), df["model_prob"] * 0.5, df["model_prob"])
            t_adj = np.array(
                [
                    (0.02 if (nm in tf and tf[nm].get("best_trial_speed_diff", 0.0) >= 0.5 and tf[nm].get("best_trial_pos_ratio", 1.0) <= 0.50) else 0.0)
                    + (0.02 if (nm in tf and tf[nm].get("high_quality_trial", False)) else 0.0)
                    for nm in df["clean_name"]
                ],
                dtype=float,
            )
            df, mem = bfi.apply_live_bot_runner_overlays(df, tf, None)
            th = compute_telemetry_harmony_multipliers(df, is_st=True, is_hv=False, is_awt_race=False, distance=1200, class_int=4, has_strong_trial=has_strong, horse_memory=mem)
            mult = np.clip(1.0 + t_adj + th["telemetry_harmony_multiplier"], 0.1, 1.25)
            adj = probs * mult
            final_probs = adj / adj.sum()
            gs = final_probs * 100.0
            df["gs_score"] = gs
            p5 = evaluate_pick5_sleeper_candidates(df, df.sort_values("gs_score", ascending=False)["no"].head(4).tolist(), tf, is_hv=False, race_no=1)
            return final_probs, gs, p5["selected_no"]

        with patch.object(bfi, "record_health"):
            p_off, g_off, p5_off = _score_race("off")
            p_shd, g_shd, p5_shd = _score_race("shadow")

        self.assertTrue(np.array_equal(p_off, p_shd))
        self.assertTrue(np.array_equal(g_off, g_shd))
        self.assertEqual(p5_off, p5_shd)

    def test_19_process_trials_bugfixes(self):
        """Dec/Jan rollover works, future trials rejected, winner-only total_time, missing speed_diff omitted."""
        with tempfile.TemporaryDirectory() as td:
            old_cwd = os.getcwd()
            os.chdir(td)
            try:
                os.makedirs("data", exist_ok=True)
                pd.DataFrame([
                    # Year rollover: 20/12 prior to 2026-01-10 -> 20 days ago, winner -> valid speed_diff
                    {"date": "20/12", "group": 1, "distance": 1200, "track": "SHA TIN AWT", "position": 1, "total_runners": 10, "jockey": "Z PURTON", "splits": "", "total_time": "1.09.50", "horse_name": "DEC ROLLOVER WINNER", "race_no": 1},
                    # Future trial relative to meeting_date 2026-01-10 -> rejected!
                    {"date": "15/01", "group": 2, "distance": 1200, "track": "SHA TIN AWT", "position": 1, "total_runners": 10, "jockey": "Z PURTON", "splits": "", "total_time": "1.09.00", "horse_name": "FUTURE ONLY HORSE", "race_no": 1},
                    # Position 4 with only batch winner's total_time -> must NOT assign speed_diff = 0.0 or use batch time
                    {"date": "02/01", "group": 3, "distance": 1200, "track": "SHA TIN AWT", "position": 4, "total_runners": 10, "jockey": "A ATZENI", "splits": "", "total_time": "1.09.50", "horse_name": "NON WINNER BATCH TIME", "race_no": 2},
                    # Winner at unmapped distance 1548 -> best_trial_speed_diff omitted (never 0.0)
                    {"date": "02/01", "group": 4, "distance": 1548, "track": "SHA TIN TURF", "position": 1, "total_runners": 10, "jockey": "Z PURTON", "splits": "", "total_time": "1.34.00", "horse_name": "UNMAPPED DIST HORSE", "race_no": 3},
                ]).to_csv("data/latest_trial_stats.csv", index=False)

                with patch("monitoring.health.record"):
                    out = process_trials.process_trials("2026-01-10")
            finally:
                os.chdir(old_cwd)

        self.assertIn("DEC ROLLOVER WINNER", out)
        self.assertAlmostEqual(out["DEC ROLLOVER WINNER"]["best_trial_speed_diff"], 1.0, places=2)
        self.assertNotIn("FUTURE ONLY HORSE", out)
        self.assertIn("NON WINNER BATCH TIME", out)
        self.assertNotIn("best_trial_speed_diff", out["NON WINNER BATCH TIME"])
        self.assertIn("UNMAPPED DIST HORSE", out)
        self.assertNotIn("best_trial_speed_diff", out["UNMAPPED DIST HORSE"])

    def test_20_replay_overlay_memory_matching_race_date_merges_without_duplicate(self):
        """Existing memory with race_date matching replay meeting date merges incident flags without duplicate run."""
        df = pd.DataFrame([{
            "clean_name": "BEAUTY JOY",
            "name": "BEAUTY JOY",
            "has_health_risk": False,
            "had_excuse": False,
        }])
        tf = {
            "BEAUTY JOY": {
                "bot_replay_meeting_date": "2026-11-08",
                "bot_replay_wide_no_cover": True,
                "bot_replay_flags": ["wide_no_cover"],
                "bot_replay_finish": 13,
                "bot_replay_draw": 9,
                "bot_replay_win_odds": 31.0,
                "bot_replay_vet_finding": "A veterinary inspection immediately following the race did not show any significant findings.",
            }
        }
        mem = {
            "BEAUTY JOY": {
                "runs": [{
                    "race_date": "2026-11-08",
                    "race_id": "20261108_R8",
                    "finish_pos": 13,
                    "barrier": 9,
                    "sp": 31.0,
                    "beaten_lengths": 8.0,
                    "interference_severity": 0,
                    "incident_flags": [],
                }]
            }
        }
        with patch.dict(os.environ, {"SILKS_BOT_FEEDS": "live", "SILKS_BOT_LIVE_REPLAY": "1"}):
            df_out, mem_out = bfi.apply_live_bot_runner_overlays(df, tf, mem)

        self.assertTrue(df_out["had_excuse"].iloc[0])
        runs = mem_out["BEAUTY JOY"]["runs"]
        self.assertEqual(len(runs), 1, "Must not add a duplicate run when meeting date already matches race_date")
        self.assertEqual(runs[0]["beaten_lengths"], 8.0, "Must preserve real beaten_lengths instead of placeholder")
        self.assertTrue(any(f["flag"] == "wide_no_cover" for f in runs[0]["incident_flags"]))

    def test_21_replay_overlay_negative_vet_allows_excuse_positive_or_clearance_blocks(self):
        """Negative vet text allows had_excuse=True; positive findings or clearance text block had_excuse."""
        # Case A: Negative inspection text -> had_excuse is True
        df_a = pd.DataFrame([{"clean_name": "RUNNER A", "name": "RUNNER A", "had_excuse": False}])
        tf_a = {
            "RUNNER A": {
                "bot_replay_meeting_date": "2026-11-14",
                "bot_replay_traffic": True,
                "bot_replay_finish": 4,
                "bot_replay_vet_finding": "A veterinary inspection immediately following the race did not show any significant findings.",
            }
        }
        with patch.dict(os.environ, {"SILKS_BOT_FEEDS": "live", "SILKS_BOT_LIVE_REPLAY": "1"}):
            df_out_a, _ = bfi.apply_live_bot_runner_overlays(df_a, tf_a, {})
        self.assertTrue(df_out_a["had_excuse"].iloc[0], "Negative vet findings text must NOT block excuse")

        # Case B: Positive finding (lame) -> had_excuse remains False
        df_b = pd.DataFrame([{"clean_name": "RUNNER B", "name": "RUNNER B", "had_excuse": False}])
        tf_b = {
            "RUNNER B": {
                "bot_replay_meeting_date": "2026-11-14",
                "bot_replay_traffic": True,
                "bot_replay_finish": 5,
                "bot_replay_vet_finding": "Veterinary examination showed horse was lame in right front leg.",
            }
        }
        with patch.dict(os.environ, {"SILKS_BOT_FEEDS": "live", "SILKS_BOT_LIVE_REPLAY": "1"}):
            df_out_b, _ = bfi.apply_live_bot_runner_overlays(df_b, tf_b, {})
        self.assertFalse(df_out_b["had_excuse"].iloc[0], "Positive vet finding must block excuse")

        # Case C: Clearance text required -> had_excuse remains False
        df_c = pd.DataFrame([{"clean_name": "RUNNER C", "name": "RUNNER C", "had_excuse": False}])
        tf_c = {
            "RUNNER C": {
                "bot_replay_meeting_date": "2026-11-14",
                "bot_replay_traffic": True,
                "bot_replay_finish": 6,
                "bot_replay_vet_finding": "A veterinary inspection did not show any significant findings.",
                "bot_replay_clearance_text": "Official veterinary examination required before racing.",
            }
        }
        with patch.dict(os.environ, {"SILKS_BOT_FEEDS": "live", "SILKS_BOT_LIVE_REPLAY": "1"}):
            df_out_c, _ = bfi.apply_live_bot_runner_overlays(df_c, tf_c, {})
        self.assertFalse(df_out_c["had_excuse"].iloc[0], "Clearance text requirement must block excuse")

    def test_22_replay_overlay_new_date_creates_run_without_placeholders(self):
        """When creating a new run for a date not in memory, uses race_date + race_id and omits unknown fields."""
        df = pd.DataFrame([{"clean_name": "NEW HORSE", "name": "NEW HORSE", "had_excuse": False}])
        tf = {
            "NEW HORSE": {
                "bot_replay_meeting_date": "2026-11-18",
                "bot_replay_traffic": True,
                "bot_replay_finish": 3,
                "bot_replay_draw": 4,
            }
        }
        with patch.dict(os.environ, {"SILKS_BOT_FEEDS": "live", "SILKS_BOT_LIVE_REPLAY": "1"}):
            _, mem_out = bfi.apply_live_bot_runner_overlays(df, tf, {})

        self.assertIn("NEW HORSE", mem_out)
        runs = mem_out["NEW HORSE"]["runs"]
        self.assertEqual(len(runs), 1)
        run = runs[0]
        self.assertEqual(run["race_date"], "2026-11-18")
        self.assertIn("race_id", run)
        self.assertEqual(run["finish_pos"], 3)
        self.assertEqual(run["barrier"], 4)
        # Verify placeholders are omitted
        self.assertNotIn("beaten_lengths", run)
        self.assertNotIn("early_pos", run)
        self.assertNotIn("ground_saved_score", run)

    def test_23_load_weather_track_feed_validates_checksum_and_fields(self):
        """Weather & Track Bot feed validates SHA-256 checksums, parses penetrometer/rain risk, and fails safe on mismatch."""
        payload = {
            "schema_version": "1.0",
            "bot": "weather_track",
            "meeting_date": "2026-12-16",
            "venue": "HV",
            "venue_name": "Happy Valley",
            "retrieved_at_hkt": "2026-12-16T07:00:00+08:00",
            "hkjc_track": {
                "course": "C",
                "official_going_turf": "GOOD",
                "penetrometer": 2.74,
            },
            "hko_weather": {
                "station": "Happy Valley",
                "temp_c": 21.0,
                "humidity_pct": 76.0,
                "rain_mm_last_1h": 0.0,
                "rain_risk_level": "LOW",
                "downgrade_risk_flag": False,
                "active_warnings": [],
            },
        }
        import hashlib
        raw_meeting = json.dumps(payload).encode("utf-8")
        good_sha = hashlib.sha256(raw_meeting).hexdigest()
        manifest = {
            "schema_version": "1.0",
            "feed": "weather_track",
            "status": "ok",
            "sha256": {"2026-12-16_HV.json": good_sha},
        }
        raw_manifest = json.dumps(manifest).encode("utf-8")

        def _ok_transport(folder: str, relpath: str) -> bytes:
            if folder == "weather_track" and relpath == "manifest.json":
                return raw_manifest
            if folder == "weather_track" and relpath == "2026-12-16_HV.json":
                return raw_meeting
            raise FileNotFoundError(relpath)

        res = bfi.load_weather_track_feed("2026-12-16", "Happy Valley", cache_dir=self.cache_dir, transport=_ok_transport)
        self.assertIsNotNone(res)
        self.assertTrue(res["ok"])
        self.assertEqual(res["course"], "C")
        self.assertEqual(res["official_going_turf"], "GOOD")
        self.assertAlmostEqual(res["penetrometer"], 2.74, places=2)
        self.assertEqual(res["rain_risk_level"], "LOW")
        self.assertFalse(res["downgrade_risk_flag"])

        # Corrupted checksum must fail safe and return None (with fresh cache dir)
        bad_manifest = json.dumps({**manifest, "sha256": {"2026-12-16_HV.json": "0" * 64}}).encode("utf-8")
        def _bad_transport(folder: str, relpath: str) -> bytes:
            return bad_manifest if relpath == "manifest.json" else raw_meeting

        with tempfile.TemporaryDirectory() as empty_cache:
            res_bad = bfi.load_weather_track_feed("2026-12-16", "HV", cache_dir=empty_cache, transport=_bad_transport)
            self.assertIsNone(res_bad)

    def test_24_resolve_official_race_going_surface_and_whitelist(self):
        meeting = {"date": "2026-12-16", "venue": "Sha Tin", "going": "GOOD"}
        turf_race = {"race_no": 1, "track": "TURF", "going": "GOOD"}
        awt_race = {"race_no": 2, "track": "ALL WEATHER TRACK", "going": "GOOD"}

        wt_wet = {
            "ok": True,
            "official_going_turf": "Good to Yielding",
            "official_going_awt": "Wet Slow",
        }
        self.assertEqual(bfi.resolve_official_race_going(turf_race, meeting, wt_wet), "GOOD TO YIELDING")
        self.assertEqual(bfi.resolve_official_race_going(awt_race, meeting, wt_wet), "WET SLOW")

        # AWT race must NOT inherit turf going when official_going_awt is null
        wt_turf_only = {"ok": True, "official_going_turf": "YIELDING", "official_going_awt": None}
        self.assertEqual(bfi.resolve_official_race_going(turf_race, meeting, wt_turf_only), "YIELDING")
        self.assertEqual(bfi.resolve_official_race_going(awt_race, meeting, wt_turf_only), "GOOD")

        # Unrecognized/corrupt going string must be rejected by whitelist
        wt_junk = {"ok": True, "official_going_turf": "RAINY MAYBE??", "official_going_awt": "MUDDY"}
        self.assertEqual(bfi.resolve_official_race_going(turf_race, meeting, wt_junk), "GOOD")
        self.assertEqual(bfi.resolve_official_race_going(awt_race, meeting, wt_junk), "GOOD")

        # Fallback cleanly when feed is None
        self.assertEqual(bfi.resolve_official_race_going(turf_race, meeting, None), "GOOD")

    def test_25_grok_rising_prerace_card_accepted_and_postrace_same_day_blocked(self):
        # Pre-race card row for 2026-12-16 citing prior stewards/trials (11:25 HKT sync) -> accepted
        prerace_row = {
            "meeting_date": "2026-12-16",
            "horse_name": "ON THE LASH",
            "horse_code": "J182",
            "flag_type": "trip_excuse",
            "direction": "upgrade_candidate",
            "priority": "high",
            "clearance_required": "false",
            "verified": "true",
            "source_url": "https://racing.hkjc.com/racing/information/English/Reports/RaceReportFull.aspx?RaceDate=2026/12/02&Racecourse=HV",
            "source_ref": "https://racing.hkjc.com/en-us/local/information/racecard?RaceDate=2026/12/16&Racecourse=HV&RaceNo=1",
            "retrieved_at_hkt": "2026-12-16T11:25:10+08:00",
        }
        self.assertTrue(bfi._is_point_in_time_grok_row(prerace_row, "2026-12-16"))

        # Post-race audit row for 2026-12-16 citing same-day RaceReportFull or post-16:30 HKT -> blocked on 2026-12-16
        postrace_row = {
            **prerace_row,
            "source_url": "https://racing.hkjc.com/racing/information/English/Reports/RaceReportFull.aspx?RaceDate=2026/12/16&Racecourse=HV",
            "retrieved_at_hkt": "2026-12-17T01:45:00+08:00",
        }
        self.assertFalse(bfi._is_point_in_time_grok_row(postrace_row, "2026-12-16"))
        # Allowed for future meetings (> 2026-12-16)
        self.assertTrue(bfi._is_point_in_time_grok_row(postrace_row, "2026-12-20"))

        # Latest meeting flags supersede older stale flags for the same runner
        older_row = {
            **prerace_row,
            "meeting_date": "2026-11-11",
            "flag_type": "medical",
            "direction": "caution",
        }
        newer_row = {
            **prerace_row,
            "meeting_date": "2026-12-16",
            "flag_type": "trial",
            "direction": "neutral",
        }
        ev_flags = bfi._extract_ev_flags([older_row, newer_row])
        self.assertEqual(len(ev_flags), 1)
        self.assertEqual(ev_flags[0]["meeting_date"], "2026-12-16")
        self.assertEqual(ev_flags[0]["flag_type"], "trial")

    def test_26_repo_prefixed_manifest_keys_normalized(self):
        """Manifest sha256/row_counts keys prefixed with `data/<folder>/` resolve without duplicate paths."""
        import hashlib

        self.assertEqual(
            bfi._normalize_folder_relpath("grok_rising", "data/grok_rising/2027-01-01_ST.csv"),
            "2027-01-01_ST.csv",
        )
        self.assertEqual(
            bfi._normalize_folder_relpath("grok_rising", "2027-01-01_ST.csv"),
            "2027-01-01_ST.csv",
        )

        cols = list(bfi.REQUIRED_COLUMNS["grok_rising"])
        row_vals = {c: "" for c in cols}
        row_vals.update({
            "meeting_date": "2027-01-01",
            "venue": "ST",
            "race_no": "1",
            "horse_name": "TEST RUNNER",
            "horse_code": "L999",
            "flag_type": "trial",
            "direction": "upgrade_candidate",
            "priority": "high",
            "clearance_required": "false",
            "verified": "true",
        })
        csv_bytes = (",".join(cols) + "\n" + ",".join(row_vals[c] for c in cols) + "\n").encode("utf-8")
        csv_sha = hashlib.sha256(csv_bytes).hexdigest()
        manifest_bytes = json.dumps({
            "status": "ok",
            "run_time_hkt": "2026-12-30T18:03:42+08:00",
            "files": ["data/grok_rising/2027-01-01_ST.csv"],
            "row_counts": {"data/grok_rising/2027-01-01_ST.csv": 1},
            "sha256": {"data/grok_rising/2027-01-01_ST.csv": csv_sha},
        }).encode("utf-8")

        seen_paths = []
        def _transport(folder: str, relpath: str) -> bytes:
            seen_paths.append((folder, relpath))
            if relpath == "manifest.json":
                return manifest_bytes
            if relpath == "2027-01-01_ST.csv":
                return csv_bytes
            raise FileNotFoundError(f"Unexpected path {folder}/{relpath}")

        _, parsed, meta = bfi._validate_and_parse_folder("grok_rising", _transport)
        self.assertEqual(len(parsed["rows"]), 1)
        self.assertIn("2027-01-01_ST.csv", meta["verified_files"])
        self.assertIn(("grok_rising", "2027-01-01_ST.csv"), seen_paths)

    def test_27_replay_extracts_best_last400_and_diff_and_merges_live_only(self):
        """Replay Bot extracts strictly-prior best_last400_sec/diff/strong_closer and merges into best_last_sec only in live replay mode."""
        from unittest import mock

        prior_rows = [
            {
                "meeting_date": "2026-11-22",
                "race_no": "9",
                "finish": "12",
                "horse_last_400m_sec": "22.48",
                "race_last_400m_sec": "22.57",
                "flags": "",
            },
            {
                "meeting_date": "2026-12-16",
                "race_no": "6",
                "finish": "3",
                "horse_last_400m_sec": "22.95",
                "race_last_400m_sec": "23.51",
                "flags": "bumped;strong_closer",
            },
        ]
        feats = bfi._extract_replay_features(prior_rows)
        self.assertAlmostEqual(feats["bot_replay_best_last400_sec"], 22.48, places=2)
        self.assertAlmostEqual(feats["bot_replay_last400_sec"], 22.95, places=2)
        self.assertAlmostEqual(feats["bot_replay_last400_diff"], 0.56, places=2)
        self.assertAlmostEqual(feats["bot_replay_best_last400_diff"], 0.56, places=2)
        self.assertTrue(feats["bot_replay_strong_closer"])
        for k, v in feats.items():
            self.assertIsNotNone(v, f"{k} must never be None")

        tf = {
            "NEGENTROPY": feats,
            "FASTER HORSE": {
                "bot_replay_best_last400_sec": 22.60,
                "bot_replay_last400_diff": 0.20,
            },
        }
        base_df = pd.DataFrame([
            {"clean_name": "NEGENTROPY", "best_last_sec": 99.0, "has_health_risk": False, "had_excuse": False},
            {"clean_name": "FASTER HORSE", "best_last_sec": 22.10, "has_health_risk": False, "had_excuse": False},
        ])

        # Off & shadow modes must leave df_runners completely untouched
        for mode in ("off", "shadow"):
            with mock.patch.dict(os.environ, {"SILKS_BOT_FEEDS": mode, "SILKS_BOT_LIVE_REPLAY": "1"}):
                df_copy = base_df.copy()
                out_df, _ = bfi.apply_live_bot_runner_overlays(df_copy, tf, {})
                self.assertEqual(float(out_df.loc[0, "best_last_sec"]), 99.0)
                self.assertNotIn("bot_replay_last400_diff", out_df.columns)

        # Live replay mode rescues 99.0 -> 22.48 and keeps faster existing 22.10 < 22.60
        with mock.patch.dict(os.environ, {"SILKS_BOT_FEEDS": "live", "SILKS_BOT_LIVE_REPLAY": "1", "SILKS_BOT_LIVE_STEWARD": "0"}):
            df_live = base_df.copy()
            out_df, _ = bfi.apply_live_bot_runner_overlays(df_live, tf, {})
            self.assertAlmostEqual(float(out_df.loc[0, "best_last_sec"]), 22.48, places=2)
            self.assertAlmostEqual(float(out_df.loc[0, "bot_replay_last400_diff"]), 0.56, places=2)
            self.assertTrue(bool(out_df.loc[0, "bot_replay_strong_closer"]))
            self.assertAlmostEqual(float(out_df.loc[1, "best_last_sec"]), 22.10, places=2)


if __name__ == "__main__":
    unittest.main()
