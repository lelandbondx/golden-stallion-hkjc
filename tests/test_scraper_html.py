import json
import os
import sys
from datetime import datetime, timezone, timedelta

import pytest
import requests

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import monitoring.health as health_mod
import scraper
import odds_tracker
import vet_records
from bot_feeds_import import load_steward_prerace_health_risks


SAMPLE_HKJC_RACECARD_HTML = b"""<!DOCTYPE html>
<html>
<head><title>Race Card - The Hong Kong Jockey Club</title></head>
<body>
  <div class="f_fs13">
    <p>Race 1 - THE HAPPY VALLEY TROPHY</p>
    <p>Wednesday, December 2, 2026, Happy Valley, 18:40</p>
    <p>Turf, "A" Course, 1200M, Good</p>
    <p>Prize Money: $1,170,000, Rating: 60-40, Class 4</p>
  </div>
  <table>
    <thead>
      <tr>
        <th>Horse No.</th>
        <th>Last 6 Runs</th>
        <th>Colour</th>
        <th>Horse</th>
        <th>Wt.</th>
        <th>Jockey</th>
        <th>Draw</th>
        <th>Trainer</th>
        <th>Rtg.</th>
      </tr>
    </thead>
    <tbody>
      <tr>
        <td>1</td>
        <td>2/1/4</td>
        <td>B</td>
        <td><a href="/en-us/local/information/horse?horseid=HK_2024_K101">GOLDEN FLASH</a></td>
        <td>130</td>
        <td>Z Purton</td>
        <td>3</td>
        <td>C Fownes</td>
        <td>58</td>
      </tr>
      <tr>
        <td>2</td>
        <td>5/3/2</td>
        <td>CH</td>
        <td><a href="/en-us/local/information/horse?horseid=HK_2024_K202">SILVER ARROW</a></td>
        <td>124</td>
        <td>H Bowman</td>
        <td>7</td>
        <td>J Size</td>
        <td>52</td>
      </tr>
    </tbody>
  </table>
</body>
</html>
"""


def test_parse_race_html_accepts_bytes_on_pandas3():
    parsed = scraper._parse_race_html(SAMPLE_HKJC_RACECARD_HTML, expected_rn=1)
    assert parsed is not None
    assert parsed["date_iso"] == "2026-12-02"
    assert parsed["venue"] == "Happy Valley"
    assert parsed["race"]["race_no"] == 1
    assert parsed["race"]["course"] == "A"
    assert parsed["race"]["going"] == "GOOD"
    assert "1200m" in parsed["race"]["class_dist"]
    runners = parsed["race"]["runners"]
    assert len(runners) == 2
    assert runners[0]["no"] == 1
    assert runners[0]["name"] == "GOLDEN FLASH"
    assert runners[0]["code"] == "K101"
    assert runners[0]["jockey"] == "Z Purton"
    assert runners[0]["trainer"] == "C Fownes"
    assert runners[0]["draw"] == 3
    assert runners[0]["actual_weight"] == 130.0
    assert runners[1]["code"] == "K202"


def test_graphql_timeout_reaches_html_racecard_fallback(monkeypatch, tmp_path):
    called = {"html": 0}

    def fake_post(*args, **kwargs):
        raise requests.exceptions.Timeout("GraphQL timed out")

    def fake_html_fallback(url, headers):
        called["html"] += 1
        return {
            "date": "2099-12-02",
            "venue": "Happy Valley",
            "going": "GOOD",
            "course": "A",
            "races": [{"race_no": 1, "runners": [{"no": 1, "name": "TEST", "code": "K101"}]}],
        }

    monkeypatch.setattr(scraper.requests, "post", fake_post)
    monkeypatch.setattr(scraper, "_scrape_html_racecard", fake_html_fallback)
    monkeypatch.setattr(scraper.time, "sleep", lambda *_: None)
    monkeypatch.setattr(health_mod, "record", lambda *a, **kw: {})

    res = scraper.get_live_meeting_data(force_network=True, cache_path=str(tmp_path / "cache.json"))
    assert called["html"] == 1
    assert res["status"] == "success"
    assert res["source"] == "live"
    assert res["feed_status"] == "ok"


def test_degraded_cache_fallback_marks_feed_degraded_and_scratches(monkeypatch, tmp_path):
    today_hkt = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
    cache_file = tmp_path / "last_scraped_meeting.json"
    cached_payload = {
        "status": "success",
        "meetings": [
            {
                "date": today_hkt,
                "venue": "Happy Valley",
                "going": "GOOD",
                "races": [
                    {
                        "race_no": 1,
                        "runners": [
                            {"no": 1, "name": "ACTIVE RUNNER", "code": "K101", "win_odds": 3.5},
                            {"no": 2, "name": "SCRATCHED RUNNER", "code": "K202", "win_odds": 5.0},
                        ],
                    }
                ],
            }
        ],
    }
    cache_file.write_text(json.dumps(cached_payload), encoding="utf-8")

    # Mock GraphQL activeMeetings failure, HTML failure, and live odds returning SCR for #2
    def fake_post(url, json=None, **kwargs):
        q = (json or {}).get("query", "")
        if "pmPools" in q:
            class FakeResp:
                status_code = 200
                def json(self):
                    return {
                        "data": {
                            "raceMeetings": [
                                {
                                    "pmPools": [
                                        {
                                            "oddsType": "WIN",
                                            "leg": {"races": [1]},
                                            "oddsNodes": [
                                                {"combString": "01", "oddsValue": "4.2"},
                                                {"combString": "02", "oddsValue": "SCR"},
                                            ],
                                        }
                                    ]
                                }
                            ]
                        }
                    }
            return FakeResp()
        raise requests.exceptions.Timeout("GraphQL activeMeetings down")

    health_calls = []
    monkeypatch.setattr(scraper.requests, "post", fake_post)
    monkeypatch.setattr(scraper, "_scrape_html_racecard", lambda *a, **kw: None)
    monkeypatch.setattr(scraper.time, "sleep", lambda *_: None)
    monkeypatch.setattr(health_mod, "record", lambda comp, st, metrics=None, error=None: health_calls.append((comp, st, metrics)))

    # Point scraper's cache lookup directly to our temp cache file with force_network=True
    prod_cache = os.path.join("data", "last_scraped_meeting.json")
    prod_before = open(prod_cache, "rb").read() if os.path.exists(prod_cache) else None

    res = scraper.get_live_meeting_data(force_network=True, cache_path=str(cache_file))
    assert res["status"] == "success"
    assert res["source"] == "degraded_cache"
    assert res["feed_status"] == "degraded"
    assert res.get("degraded_at_hkt")
    runners = res["meetings"][0]["races"][0]["runners"]
    assert len(runners) == 1
    assert runners[0]["no"] == 1
    assert runners[0]["win_odds"] == 4.2
    assert any(comp == "scraper" and (m or {}).get("feed_status") == "degraded" for comp, _, m in health_calls)
    # Guard: test cache_path must NEVER overwrite real data/last_scraped_meeting.json
    if prod_before is not None:
        assert open(prod_cache, "rb").read() == prod_before


def test_select_active_meeting_rejects_past_dates():
    past = {"date": "2020-01-01", "venue": "Sha Tin", "races": [{"race_no": 1}]}
    future = {"date": "2099-12-31", "venue": "Happy Valley", "races": [{"race_no": 1}]}
    assert scraper.select_active_meeting({"meetings": [past]}) is None
    assert scraper.select_active_meeting({"meetings": [past]}, allow_past=True) == past
    assert scraper.select_active_meeting({"meetings": [past, future]}) == future


def test_save_frozen_predictions_refuses_past_date_overwrite(tmp_path, monkeypatch):
    monkeypatch.setattr(odds_tracker, "BASE_DIR", str(tmp_path))
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    past_file = data_dir / "frozen_predictions_20250101.json"
    original = {"Sha Tin_R1": [{"no": 1, "name": "ORIGINAL"}]}
    past_file.write_text(json.dumps(original), encoding="utf-8")

    res = odds_tracker.save_frozen_predictions("2025-01-01", "Sha Tin", 1, [{"no": 1, "name": "OVERWRITTEN"}])
    assert res is False
    assert json.loads(past_file.read_text(encoding="utf-8")) == original


def test_vet_records_fails_on_zero_declared_or_incomplete_coverage(monkeypatch, tmp_path):
    monkeypatch.setattr(vet_records, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(vet_records, "VET_RECORDS_PATH", str(tmp_path / "vet_records.json"))
    monkeypatch.setattr(vet_records, "DECLARED_VET_RECORDS_PATH", str(tmp_path / "declared_vet_records.json"))
    monkeypatch.setattr(vet_records, "discover_meeting_and_stewards_horses", lambda: ({}, set()))
    monkeypatch.setattr(vet_records, "scrape_horse_vet_record", lambda **kw: None)
    monkeypatch.setattr(vet_records, "scrape_overecord_crosscheck", lambda: [])
    monkeypatch.setattr(vet_records, "sync_vet_to_latest_stats", lambda recs: 0)
    recorded = []
    monkeypatch.setattr(health_mod, "record", lambda comp, status, metrics=None, error=None: recorded.append((comp, status, metrics, error)))

    metrics = vet_records.refresh_all_vet_records()
    assert metrics["status"] == "fail"
    assert metrics["horses_declared"] == 0
    assert metrics["declared_coverage_pct"] == 0.0
    assert recorded and recorded[-1][1] == "fail"


def test_load_steward_prerace_health_risks_report_only(tmp_path):
    fixture = {
        "meta": {"meeting": "HV-20261202"},
        "horses": [
            {"horse_code": "L072", "name": "SEA DIAMOND", "recommended_has_health_risk": True, "recurrence_reason": "bleed within 90d"},
            {"horse_code": "K999", "name": "CLEAN HORSE", "recommended_has_health_risk": False},
        ],
    }
    raw = json.dumps(fixture).encode("utf-8")
    res = load_steward_prerace_health_risks(
        "2026-12-02",
        "Happy Valley",
        cache_dir=str(tmp_path),
        transport=lambda folder, rel: raw,
    )
    assert "L072" in res
    assert "SEA DIAMOND" in res
    assert "K999" not in res
    assert res["L072"]["recurrence_reason"] == "bleed within 90d"
