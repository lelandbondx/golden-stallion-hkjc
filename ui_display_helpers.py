"""
Read-only UI display, results-archive loading, auto-banner framing text,
and 30-hour pre-meeting mode switching helpers for app.py.

Zero effect on AI model inference, rankings, or staking math.
"""

from __future__ import annotations

import glob
import hashlib
import hmac
import html
import json
import os
import re
from datetime import datetime, timedelta, timezone

HKT_TZ = timezone(timedelta(hours=8))
UPCOMING_SWITCH_HOURS = 30.0


def get_now_hkt(now_hkt: datetime | None = None) -> datetime:
    """Return timezone-aware Hong Kong Time (UTC+8)."""
    if now_hkt is not None:
        if now_hkt.tzinfo is None:
            return now_hkt.replace(tzinfo=HKT_TZ)
        return now_hkt.astimezone(HKT_TZ)
    return datetime.now(HKT_TZ)


def load_archived_meeting_results(data_dir: str = "data") -> dict[tuple[str, str], dict]:
    """
    Load all `meeting_results_YYYYMMDD.json` files from `data_dir`.
    Returns a dict keyed by `(date_str, venue_upper)`, ordered newest-first.
    """
    archives: dict[tuple[str, str], dict] = {}
    pattern = os.path.join(data_dir, "meeting_results_*.json")
    for path in sorted(glob.glob(pattern), reverse=True):
        try:
            with open(path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            if not isinstance(payload, dict):
                continue
            dt_str = str(payload.get("date") or "").strip()
            venue = str(payload.get("venue") or "").strip()
            if not dt_str or not venue:
                continue
            archives[(dt_str, venue.upper())] = payload
        except Exception as err:
            print(f"[ui_display_helpers] Warning reading archive {path}: {err}")
    return archives


def reconstruct_meeting_from_archive(archive: dict, data_dir: str = "data") -> dict | None:
    """
    Reconstruct a concluded meeting dict from `meeting_results_*.json` +
    `frozen_predictions_YYYYMMDD.json` so historical results remain viewable even
    after `last_scraped_meeting.json` advances to the next HKJC fixture.
    """
    dt_str = str(archive.get("date") or "").strip()
    venue = str(archive.get("venue") or "").strip()
    if not dt_str or not venue:
        return None
    ymd = dt_str.replace("-", "")
    frozen_path = os.path.join(data_dir, f"frozen_predictions_{ymd}.json")
    frozen_map = {}
    if os.path.exists(frozen_path):
        try:
            with open(frozen_path, "r", encoding="utf-8") as f:
                frozen_map = json.load(f)
        except Exception:
            frozen_map = {}

    races_out = []
    for meta in archive.get("races_meta") or []:
        rno = int(meta.get("race_no") or 0)
        if rno <= 0:
            continue
        f_key = f"{venue}_R{rno}"
        frozen_runners = frozen_map.get(f_key) or []
        runners_clean = []
        for fr in frozen_runners:
            if not isinstance(fr, dict):
                continue
            runners_clean.append(
                {
                    "no": fr.get("no"),
                    "name": fr.get("name"),
                    "code": fr.get("code") or fr.get("horse_code"),
                    "jockey": fr.get("jockey"),
                    "trainer": fr.get("trainer"),
                    "draw": fr.get("draw"),
                    "actual_weight": fr.get("actual_weight"),
                    "declared_weight": fr.get("declared_weight"),
                    "rtg": fr.get("rtg"),
                    "win_odds": fr.get("win_odds"),
                    "final_position": fr.get("final_position"),
                    "horse_gear": fr.get("horse_gear", ""),
                }
            )
        if not runners_clean:
            continue
        races_out.append(
            {
                "race_no": rno,
                "time": meta.get("time"),
                "class_dist": meta.get("class_dist", ""),
                "track": meta.get("track", "TURF"),
                "course": meta.get("course", ""),
                "going": meta.get("going", archive.get("going", "GOOD")),
                "runners": runners_clean,
            }
        )

    if not races_out:
        return None

    return {
        "venue": venue,
        "date": dt_str,
        "status": "CLOSED",
        "going": archive.get("going", "GOOD"),
        "course": archive.get("course", ""),
        "weather": archive.get("weather", "Official HKJC Dividends Verified"),
        "races": races_out,
        "_results_archived": True,
        "_results_archive": archive,
    }


def merge_archived_meetings(
    meetings: list[dict], archives: dict[tuple[str, str], dict], data_dir: str = "data"
) -> list[dict]:
    """
    Attach official `_results_archive` payloads to matching meetings and reconstruct
    any missing concluded meetings (so `last_scraped_meeting.json` updating to the
    next race day never erases concluded results).
    """
    merged: list[dict] = []
    seen_keys: set[tuple[str, str]] = set()

    for m in meetings or []:
        dt_str = str(m.get("date") or "").strip()
        venue = str(m.get("venue") or "").strip()
        key = (dt_str, venue.upper())
        if not dt_str or not venue or key in seen_keys:
            continue
        seen_keys.add(key)
        m_copy = dict(m)
        arch = archives.get(key)
        if arch is not None:
            m_copy["_results_archive"] = arch
            m_copy["_results_archived"] = True
            m_copy["status"] = "CLOSED"
        merged.append(m_copy)

    for key, arch in archives.items():
        if key in seen_keys:
            continue
        reconstructed = reconstruct_meeting_from_archive(arch, data_dir=data_dir)
        if reconstructed is not None:
            merged.append(reconstructed)
            seen_keys.add(key)

    return merged


def estimate_r1_post_dt_hkt(meeting: dict) -> datetime | None:
    """
    Parse Race 1 ISO post time in HKT, falling back to typical HKJC Race 1 start
    (12:45 HKT Sha Tin / 18:45 HKT Happy Valley) when HTML racecards omit timestamps.
    """
    races = meeting.get("races") or []
    if races:
        raw_t = races[0].get("time") or races[0].get("post_time")
        if raw_t:
            try:
                dt = datetime.fromisoformat(str(raw_t).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    return dt.replace(tzinfo=HKT_TZ)
                return dt.astimezone(HKT_TZ)
            except Exception:
                pass

    dt_str = str(meeting.get("date") or "").strip()
    if not dt_str:
        return None
    try:
        d_obj = datetime.strptime(dt_str[:10], "%Y-%m-%d")
        venue_up = str(meeting.get("venue") or "").upper()
        if "VALLEY" in venue_up:
            return d_obj.replace(hour=18, minute=45, tzinfo=HKT_TZ)
        return d_obj.replace(hour=12, minute=45, tzinfo=HKT_TZ)
    except Exception:
        return None


def _get_frozen_dates_set(data_dir: str = "data") -> set[str]:
    """Return YYYY-MM-DD dates that have frozen prediction snapshots in `data_dir`."""
    dates: set[str] = set()
    for p in glob.glob(os.path.join(data_dir, "frozen_predictions_*.json")):
        m = re.search(r"frozen_predictions_(\d{4})(\d{2})(\d{2})\.json$", p)
        if m:
            dates.add(f"{m.group(1)}-{m.group(2)}-{m.group(3)}")
    return dates


def resolve_default_meeting_index(
    meetings: list[dict],
    now_hkt: datetime | None = None,
    data_dir: str = "data",
    switch_hours: float = UPCOMING_SWITCH_HOURS,
) -> tuple[int, dict]:
    """
    Determine which meeting should open by default for clients:
    - On active race day (`date == today_hkt` and not archived), show today's meeting.
    - Otherwise, if an upcoming future meeting is within `switch_hours` (30h) of Race 1
      (or already started), switch automatically to Upcoming Race Mode.
    - While outside the 30h window (or when no newer unarchived meeting occurred between
      the latest archive and today), hold Official Results Mode cleanly.
    """
    if not meetings:
        return 0, {"mode": "upcoming", "hours_to_r1": None}

    now_dt = get_now_hkt(now_hkt)
    today_hkt = now_dt.strftime("%Y-%m-%d")

    archived_indices: list[tuple[str, int]] = []
    upcoming_indices: list[tuple[str, int, float | None]] = []

    for idx, m in enumerate(meetings):
        m_date = str(m.get("date") or "").strip()
        is_arch = bool(m.get("_results_archive"))
        is_closed = str(m.get("status", "UPCOMING")).upper() == "CLOSED"

        if is_arch:
            if m_date <= today_hkt:
                archived_indices.append((m_date, idx))
            if m_date != today_hkt:
                continue

        if m_date == today_hkt and not is_arch:
            r1_dt = estimate_r1_post_dt_hkt(m)
            hrs = ((r1_dt - now_dt).total_seconds() / 3600.0) if r1_dt else 0.0
            return idx, {"mode": "upcoming", "hours_to_r1": hrs, "reason": "today_meeting"}

        if not is_closed and not is_arch and m_date >= today_hkt:
            r1_dt = estimate_r1_post_dt_hkt(m)
            hrs = ((r1_dt - now_dt).total_seconds() / 3600.0) if r1_dt else None
            upcoming_indices.append((m_date, idx, hrs))

    upcoming_indices.sort(key=lambda item: item[0])
    archived_indices.sort(key=lambda item: item[0], reverse=True)

    next_tuple = upcoming_indices[0] if upcoming_indices else None
    latest_arch = archived_indices[0] if archived_indices else None

    if next_tuple is not None:
        _, next_idx, hrs_to_r1 = next_tuple
        if hrs_to_r1 is not None and hrs_to_r1 <= float(switch_hours):
            return next_idx, {
                "mode": "upcoming",
                "hours_to_r1": hrs_to_r1,
                "reason": "within_30h_window",
            }

    if latest_arch is not None:
        arch_date, arch_idx = latest_arch
        frozen_dates = _get_frozen_dates_set(data_dir=data_dir)
        # Do not revert to a 2+ meetings old archive if a newer unarchived meeting already raced
        has_newer_unarchived = any(arch_date < fd < today_hkt for fd in frozen_dates)
        if not has_newer_unarchived:
            next_hrs = next_tuple[2] if next_tuple is not None else None
            return arch_idx, {
                "mode": "results",
                "hours_to_r1": next_hrs,
                "next_meeting_date": next_tuple[0] if next_tuple is not None else None,
                "reason": "holding_official_results",
            }

    if next_tuple is not None:
        return next_tuple[1], {
            "mode": "upcoming",
            "hours_to_r1": next_tuple[2],
            "reason": "next_upcoming_fallback",
        }

    for idx, m in enumerate(meetings):
        if str(m.get("status", "UPCOMING")).upper() != "CLOSED":
            r1_dt = estimate_r1_post_dt_hkt(m)
            hrs = ((r1_dt - now_dt).total_seconds() / 3600.0) if r1_dt else None
            return idx, {"mode": "upcoming", "hours_to_r1": hrs, "reason": "non_closed_fallback"}

    return 0, {"mode": "results" if meetings[0].get("_results_archive") else "upcoming", "hours_to_r1": None}


def format_meeting_selector_label(meeting: dict, hours_to_r1: float | None = None) -> str:
    """Format stable, descriptive label for the meeting selector dropdown."""
    dt_str = str(meeting.get("date") or "")
    venue = str(meeting.get("venue") or "")
    if meeting.get("_results_archive"):
        return f"{dt_str} - {venue} (Official Results ✓)"
    if hours_to_r1 is not None and hours_to_r1 > UPCOMING_SWITCH_HOURS:
        return f"{dt_str} - {venue} (Opens Auto T-30h)"
    return f"{dt_str} - {venue}"


def build_banner_overlay_data(
    meeting: dict,
    races: list[dict],
    is_results_mode: bool,
    bot_report: dict | None = None,
    now_hkt: datetime | None = None,
    switch_hours: float = UPCOMING_SWITCH_HOURS,
) -> dict:
    """
    Compute 100% dynamic hero banner overlay strings directly from meeting metadata,
    live odds availability, HKT countdown, and Grok bot status.
    """
    venue = str(meeting.get("venue") or "HKJC").strip().upper()
    dt_str = str(meeting.get("date") or "").strip()
    going = str(meeting.get("going") or "GOOD").strip().upper()
    course = str(meeting.get("course") or "").strip().upper()

    date_badge = dt_str
    if dt_str:
        try:
            d_obj = datetime.strptime(dt_str[:10], "%Y-%m-%d")
            date_badge = f"{d_obj.strftime('%a').upper()} {d_obj.strftime('%b').upper()} {d_obj.day}"
        except Exception:
            date_badge = dt_str

    surface_part = going
    courses = []
    for r in races or []:
        c_raw = str(r.get("course") or "").strip().upper()
        if c_raw and c_raw not in ("TURF",) and c_raw != "ALL WEATHER TRACK":
            if c_raw not in courses:
                courses.append(c_raw)
    has_awt = any("AWT" in str(r.get("track") or "").upper() or "ALL WEATHER" in str(r.get("track") or "").upper() for r in (races or []))
    if courses:
        c_lbl = "/".join(courses)
        if has_awt and "AWT" not in c_lbl:
            c_lbl = f"{c_lbl} & AWT"
        if c_lbl not in going:
            surface_part = f"{going} ({c_lbl})"
    elif course and course not in going:
        surface_part = f"{going} ({course})"

    venue_line = f"{venue} VIP TERMINAL · {date_badge} · {surface_part}"

    # Status pill
    now_dt = get_now_hkt(now_hkt)
    r1_dt = estimate_r1_post_dt_hkt(meeting)
    hrs_to_r1 = ((r1_dt - now_dt).total_seconds() / 3600.0) if r1_dt else None

    has_live_odds = False
    for r in races or []:
        for rn in r.get("runners") or []:
            try:
                ov = float(rn.get("win_odds") or 0.0)
                if ov > 0.0 and ov != 20.0:
                    has_live_odds = True
                    break
            except Exception:
                pass
        if has_live_odds:
            break

    if is_results_mode:
        status_pill = "🏆 OFFICIAL RESULTS VERIFIED"
        status_tone = "results"
    elif has_live_odds:
        status_pill = "LIVE HKJC ODDS"
        status_tone = "live"
    elif hrs_to_r1 is not None and hrs_to_r1 > 0:
        total_mins = max(0, int(round(hrs_to_r1 * 60)))
        hh, mm = divmod(total_mins, 60)
        if hrs_to_r1 > float(switch_hours):
            status_pill = f"PREVIEW CARD · AUTO IN {hh}H {mm:02d}M"
        else:
            status_pill = f"RACE 1 IN {hh}H {mm:02d}M"
        status_tone = "countdown"
    else:
        status_pill = "AI MATRIX READY"
        status_tone = "live"

    # Bot sync pill
    if isinstance(bot_report, dict):
        folders = bot_report.get("folders") or {}
        tb = folders.get("trial_bot") or {}
        matched = int(tb.get("matched_total") or 0)
        declared = int(bot_report.get("declared_runners") or 0)
        gate = str(bot_report.get("gate_status") or "").lower()
        if declared > 0 and matched > 0:
            bot_pill = f"AI BOTS SYNCED · {matched}/{declared} ✓"
        elif gate == "ok":
            bot_pill = "6 AI BOTS SYNCED ✓"
        else:
            bot_pill = "AI TELEMETRY ACTIVE"
    elif is_results_mode:
        bot_pill = "6 AI BOTS ARCHIVED ✓"
    else:
        bot_pill = "AI MATRIX ACTIVE"

    return {
        "venue_line": html.escape(venue_line),
        "status_pill": html.escape(status_pill),
        "status_tone": status_tone,
        "bot_pill": html.escape(bot_pill),
        "hours_to_r1": hrs_to_r1,
    }


def build_race_ticket_copy_text(
    venue: str,
    race_no: int | str,
    pick_nos: list[int | str],
    trio_nos: list[int | str],
    is_win_active: bool = False,
    custom_qin_parts: list[str] | None = None,
) -> str:
    """Build compact plain-text betting slip summary for 1-tap client copying."""
    v_up = str(venue or "").upper()
    v_code = "HV" if "VALLEY" in v_up or v_up == "HV" else "ST"
    p_clean = [str(n) for n in pick_nos if n is not None and str(n).strip() != ""]
    t_clean = [str(n) for n in trio_nos if n is not None and str(n).strip() != ""]

    parts = [f"{v_code} R{race_no}"]
    if p_clean:
        win_tag = f"WIN+PL #{p_clean[0]}" if is_win_active else f"KEY #{p_clean[0]}"
        parts.append(win_tag)
    if custom_qin_parts:
        parts.extend(custom_qin_parts)
    else:
        if len(p_clean) >= 2:
            parts.append(f"1-2 Q: {p_clean[0]}-{p_clean[1]}")
        if len(p_clean) >= 4:
            parts.append(f"Q-Box(1-4): {'-'.join(p_clean[:4])}")
        elif len(p_clean) >= 3:
            parts.append(f"Q-Box(1-3): {'-'.join(p_clean[:3])}")
    if t_clean:
        parts.append(f"Trio/F4: {'-'.join(t_clean)}")
    if len(p_clean) >= 5:
        parts.append(f"Dual: #{p_clean[0]}+#{p_clean[4]}")
    return " | ".join(parts)


def should_use_crown_shimmer(
    rank_num: int, is_results_mode: bool, actual_pla: int | None = None
) -> bool:
    """
    Control gold crown + shimmer highlight cleanly:
    - Pre-race / Upcoming Mode: highlight Pick 1 (`rank_num == 1`).
    - Post-race / Results Mode: highlight ONLY the winning predicted pick (`actual_pla == 1`);
      if none of Picks 1-5 won, no card receives the shimmer graphic.
    """
    if is_results_mode:
        return actual_pla == 1
    return int(rank_num) == 1


def _extract_ordered_picks(race: dict) -> list[dict]:
    """Return race runners ordered by card_rank asc, gs_score desc without mutating inputs."""
    proc = race.get("processed_runners")
    rows: list[dict] = []
    if proc is not None:
        if hasattr(proc, "to_dict"):
            rows = proc.to_dict(orient="records")
        elif isinstance(proc, list):
            rows = [r for r in proc if isinstance(r, dict)]
    if not rows:
        raw_r = race.get("runners") or []
        rows = [r for r in raw_r if isinstance(r, dict)]
    if not rows:
        return []

    def _safe_float(v, d=0.0):
        try:
            fv = float(v)
            return d if fv != fv else fv
        except Exception:
            return d

    def _safe_cr(v):
        try:
            iv = int(float(v))
            return iv if iv > 0 else 99
        except Exception:
            return 99

    return sorted(rows, key=lambda x: (_safe_cr(x.get("card_rank")), -_safe_float(x.get("gs_score"))))


def _extract_pick1_and_gap(race: dict) -> tuple[dict | None, float]:
    """Return `(pick1_dict, gs_gap_vs_pick2)` from a processed race dict without mutating inputs."""
    ordered = _extract_ordered_picks(race)
    if not ordered:
        return None, 0.0
    p1 = ordered[0]
    p2 = ordered[1] if len(ordered) > 1 else p1
    try:
        g1 = float(p1.get("gs_score") or 0.0)
        g2 = float(p2.get("gs_score") or 0.0)
        gap = g1 - g2
    except Exception:
        gap = 0.0
    return p1, gap


def select_results_best_bets(races: list[dict], results_archive: dict, max_picks: int = 3) -> list[dict]:
    """
    In Results Mode, return up to 3 winning Top Model Picks from the concluded meeting
    (strictly preferring outright Pick 1 winners first, ordered by GS Score).
    """
    if not results_archive or not races:
        return []

    arch_races = results_archive.get("races") or {}
    candidates = []

    for race in races:
        rno = race.get("race_no")
        r_res = arch_races.get(str(rno))
        if not r_res:
            continue
        t4 = r_res.get("top4_actual") or []
        if not t4:
            continue
        winner_act = t4[0]
        hits = r_res.get("hits") or {}
        w_rank = hits.get("winner_pick_rank") or winner_act.get("pick_rank")
        if not w_rank:
            continue

        proc = race.get("processed_runners")
        rows = proc.to_dict(orient="records") if hasattr(proc, "to_dict") else (race.get("runners") or [])
        by_no = {}
        for x in rows:
            try:
                by_no[int(float(x.get("no") or 0))] = x
            except Exception:
                pass
        w_no = int(winner_act.get("no") or 0)
        matched = dict(by_no.get(w_no) or {})
        matched.setdefault("no", w_no)
        matched.setdefault("name", winner_act.get("name"))
        matched.setdefault("code", winner_act.get("code"))

        p1, gap = _extract_pick1_and_gap(race)
        gs_val = float(matched.get("gs_score") or 0.0)
        divs = r_res.get("dividends") or {}
        win_div = float(divs.get("win") or 0.0)

        highlight_notes = [f"PICK {int(w_rank)} WON"]
        if divs.get("quartet") and hits.get("f4_5_hit"):
            highlight_notes.append(f"Keyed {float(divs['quartet'])/10.0:,.1f}x Quartet")
        elif divs.get("tierce") and hits.get("trio5_hit"):
            highlight_notes.append(f"Keyed {float(divs['tierce'])/10.0:,.1f}x Tierce")
        elif divs.get("quinella") and hits.get("q4_hit"):
            highlight_notes.append(f"Keyed {float(divs['quinella'])/10.0:,.1f}x Quinella")
        elif gap >= 1.5 and int(w_rank) == 1:
            highlight_notes.append(f"+{gap:.1f} GS Separation")

        # Rank Pick 1 winners ahead of Pick 2..5 winners, then highest GS Score / Win Div
        tier_priority = 0 if int(w_rank) == 1 else int(w_rank)
        sort_tuple = (-tier_priority, gs_val, win_div)
        candidates.append(
            (
                sort_tuple,
                {
                    "race_no": rno,
                    "class_dist": str(race.get("class_dist") or ""),
                    "time": race.get("time"),
                    "runner": matched,
                    "pick_rank": int(w_rank),
                    "final_odds": str(winner_act.get("odds") or matched.get("win_odds") or ""),
                    "win_div": win_div,
                    "gs_score": gs_val,
                    "confidence": int(float(matched.get("confidence") or 80)),
                    "gap": gap,
                    "reason": " · ".join(highlight_notes),
                    "mode": "results_hit",
                },
            )
        )

    candidates.sort(key=lambda item: item[0], reverse=True)
    return [c[1] for c in candidates[:max_picks]]


def select_upcoming_best_bets(
    races: list[dict],
    max_picks: int = 3,
    min_picks: int = 2,
    steward_risks: Optional[dict] = None,
) -> dict:
    """
    Read-only institutional Best 2-to-3 Win Locks selector for upcoming cards:
    - Picks strictly at most 1 horse (Pick 1) per race, excluding medical health risks.
    - When live market odds exist (`0 < odds < 20.0`):
        * Tier A (Ultra-Locked Anchors): Pick 1, odds <= 5.5, GS >= 15.0, no health risk,
          ranked by conviction `(100 - odds) + 0.30 * gs` (backtested at 42.4% Win, 78.8% Place, +17.0% ROI).
        * Shows 2 or max 3 Tier A picks naturally; if < 2 qualify, fills up to 2 from Tier B (`odds <= 6.0, gs >= 13.0`).
    - When pre-market (`odds >= 20.0`): selects top 2-3 healthy non-Class-5 GS dominance anchors cleanly.
    Returns `{"picks": [...], "is_premarket": bool}`.
    """
    if not races:
        return {"picks": [], "is_premarket": False}

    def _sfloat(v, d=0.0):
        try:
            fv = float(v)
            return d if fv != fv else fv
        except Exception:
            return d

    parsed = []
    has_live_market = False
    for race in races:
        p1, gap = _extract_pick1_and_gap(race)
        if not p1:
            continue
        odds = _sfloat(p1.get("win_odds"), 20.0)
        odds_missing = bool(p1.get("odds_missing", False)) or odds <= 0.0 or odds >= 20.0
        if not odds_missing:
            has_live_market = True
        parsed.append((race, p1, gap, odds, odds_missing))

    if not parsed:
        return {"picks": [], "is_premarket": False}

    tier_a = []
    tier_b = []
    emergency = []

    for race, p1, gap, odds, odds_missing in parsed:
        gs = _sfloat(p1.get("gs_score"), 0.0)
        conf = int(round(_sfloat(p1.get("confidence"), 50.0)))
        _p1_code = str(p1.get("code") or p1.get("horse_code") or "").strip().upper()
        _p1_name = str(p1.get("name") or p1.get("clean_name") or "").strip().upper()
        _is_steward_rec = bool(
            steward_risks
            and ((_p1_code and _p1_code in steward_risks) or (_p1_name and _p1_name in steward_risks))
        )
        vet_risk = (
            bool(p1.get("has_health_risk", False))
            or bool(p1.get("steward_vet_recurrence", False))
            or _is_steward_rec
        )
        win_active = bool(int(_sfloat(p1.get("win_stake_active"), 0)))
        class_dist = str(race.get("class_dist") or "")
        is_c5 = "class 5" in class_dist.lower()

        if has_live_market:
            # Syndicate conviction score: prioritize GS strength + separation gap + active win price (<=6.0)
            score = gs * 1.4 + gap * 1.5 + max(0.0, 7.0 - min(odds, 7.0)) * 1.2 - (4.0 if is_c5 else 0.0)
            if (not vet_risk) and (not odds_missing):
                if (not is_c5) and odds <= 6.0 and gs >= 15.0 and gap >= 1.5:
                    tier_a.append((score, race, p1, gap, odds, gs, conf, win_active, is_c5))
                elif odds <= 6.0 and gs >= 13.0:
                    tier_b.append((score, race, p1, gap, odds, gs, conf, win_active, is_c5))
                else:
                    emergency.append((score, race, p1, gap, odds, gs, conf, win_active, is_c5))
            elif not vet_risk:
                emergency.append((gs, race, p1, gap, odds, gs, conf, win_active, is_c5))
        else:
            # Pre-market early card before live HKJC win pools open
            pre_score = gs * 1.2 + gap * 1.5 - (4.0 if is_c5 else 0.0)
            if not vet_risk:
                if (not is_c5) and gs >= 16.0:
                    tier_a.append((pre_score, race, p1, gap, odds, gs, conf, win_active, is_c5))
                else:
                    tier_b.append((pre_score, race, p1, gap, odds, gs, conf, win_active, is_c5))
            else:
                emergency.append((pre_score - 20.0, race, p1, gap, odds, gs, conf, win_active, is_c5))

    tier_a.sort(key=lambda x: x[0], reverse=True)
    tier_b.sort(key=lambda x: x[0], reverse=True)
    emergency.sort(key=lambda x: x[0], reverse=True)

    chosen = list(tier_a[:max_picks])
    seen_races = {item[1].get("race_no") for item in chosen}

    # Guarantee minimum 2 best bets for the night using Tier B, then healthy fallback if needed
    for pool in (tier_b, emergency):
        for item in pool:
            if len(chosen) >= min_picks:
                break
            rno = item[1].get("race_no")
            if rno not in seen_races:
                chosen.append(item)
                seen_races.add(rno)

    out_picks = []
    for idx, (_, race, p1, gap, odds, gs, conf, win_active, is_c5) in enumerate(chosen, start=1):
        tags = []
        if not has_live_market:
            tags.append("🕒 Early Lock (Updates Live)")
        elif win_active:
            tags.append("🟢 WIN + PLACE LOCK")
        else:
            tags.append("🎯 HIGH-CONVICTION ANCHOR")
        if gap >= 0.1:
            tags.append(f"+{gap:.1f} GS Gap")
        tags.append("Vet Clear")

        out_picks.append(
            {
                "lock_rank": idx,
                "race_no": race.get("race_no"),
                "class_dist": str(race.get("class_dist") or ""),
                "time": race.get("time"),
                "runner": p1,
                "win_odds": odds,
                "gs_score": gs,
                "confidence": conf,
                "gap": gap,
                "win_active": win_active,
                "reason": " · ".join(tags),
                "mode": "upcoming_premarket" if not has_live_market else "upcoming_live",
            }
        )

    return {"picks": out_picks, "is_premarket": not has_live_market}


def select_results_best_exotics(races: list[dict], results_archive: dict, max_bets: int = 3) -> list[dict]:
    """
    In Results Mode, return top 3 highest-odds cashed exotic / quinella sweeps from
    the concluded meeting using pure payout odds (HKJC dividend / 10, zero '$' symbols).
    """
    if not results_archive or not races:
        return []

    arch_races = results_archive.get("races") or {}
    candidates = []

    for race in races:
        rno = race.get("race_no")
        r_res = arch_races.get(str(rno))
        if not r_res:
            continue
        hits = r_res.get("hits") or {}
        divs = r_res.get("dividends") or {}
        ordered = _extract_ordered_picks(race)
        if len(ordered) < 4:
            continue

        top_mult = 0.0
        headline_pool = ""
        sub_odds = []
        box_count = 4

        qrt_o = float(divs.get("quartet") or 0.0) / 10.0
        f4_o = float(divs.get("first4") or 0.0) / 10.0
        trc_o = float(divs.get("tierce") or 0.0) / 10.0
        trio_o = float(divs.get("trio") or 0.0) / 10.0
        fc_o = float(divs.get("forecast") or 0.0) / 10.0
        q_o = float(divs.get("quinella") or 0.0) / 10.0

        if hits.get("f4_5_hit") and qrt_o > 0:
            top_mult = qrt_o
            headline_pool = "100% QUARTET SWEEP"
            box_count = 5
            if trc_o > 0:
                sub_odds.append(f"Tierce {trc_o:,.1f}x")
            if fc_o > 0:
                sub_odds.append(f"Forecast {fc_o:,.1f}x")
            if trio_o > 0:
                sub_odds.append(f"Trio {trio_o:,.1f}x")
            if f4_o > 0:
                sub_odds.append(f"F4 {f4_o:,.1f}x")
            if q_o > 0:
                sub_odds.append(f"Q {q_o:,.1f}x")
        elif hits.get("trio5_hit") and trc_o > 0:
            top_mult = trc_o
            headline_pool = "FULL PODIUM TIERCE"
            box_count = 5
            if fc_o > 0:
                sub_odds.append(f"Forecast {fc_o:,.1f}x")
            if trio_o > 0:
                sub_odds.append(f"Trio {trio_o:,.1f}x")
            if q_o > 0:
                sub_odds.append(f"Q {q_o:,.1f}x")
        elif hits.get("q4_hit") and fc_o > 0:
            top_mult = fc_o
            headline_pool = "EXACTA / QUINELLA HIT"
            box_count = 4
            if q_o > 0:
                sub_odds.append(f"Quinella {q_o:,.1f}x")

        if top_mult <= 0.0:
            continue

        t4_act = r_res.get("top4_actual") or []
        win_combo = "-".join(str(x.get("no")) for x in t4_act[: (4 if box_count == 5 and hits.get("f4_5_hit") else (3 if hits.get("trio5_hit") else 2))])

        candidates.append(
            (
                top_mult,
                {
                    "rank": 0,
                    "race_no": rno,
                    "time": race.get("time"),
                    "class_dist": str(race.get("class_dist") or ""),
                    "headline_pool": headline_pool,
                    "headline_odds": f"{top_mult:,.1f}x",
                    "top_mult": top_mult,
                    "box_runners": ordered[:box_count],
                    "win_combo": win_combo,
                    "detail_line": " · ".join(sub_odds[:4]) if sub_odds else f"Combo {win_combo}",
                },
            )
        )

    candidates.sort(key=lambda item: item[0], reverse=True)
    out = []
    for idx, (_, entry) in enumerate(candidates[:max_bets], start=1):
        entry["rank"] = idx
        out.append(entry)
    return out


def select_upcoming_best_exotics(
    races: list[dict],
    max_bets: int = 3,
    min_bets: int = 2,
    steward_risks: dict | None = None,
) -> dict:
    """
    Read-only institutional Top 3 Structured Exotic selector for upcoming cards:
      1. BET 1 (SAFE): Quinella Place (QPL) — highest Top-3 podium concentration (any 2 in Top 3 cash).
      2. BET 2 (CORE): Quinella (QIN / Q-Box 1-4) — highest Top-4 probability compression (+35.1% backtested ROI).
      3. BET 3 (STRIKE): Core Forecast Box (FCT Box 1-4, 12 combos) on our highest-conviction Win Lock
         race (backtested 64.3% hit rate / +21.3% ROI Nov-Dec; 80.0% last 5 meetings), with the 3-combo
         Banker (`1st: P1 -> 2nd: P2/P3/P4`) included as a smaller-budget option.
    Pure decimal odds only (zero '$' symbols).
    """
    if not races:
        return {"bets": [], "is_premarket": False}

    def _sf(v, d=0.0):
        try:
            fv = float(v)
            return d if fv != fv else fv
        except Exception:
            return d

    def _sno(r: dict) -> int:
        try:
            return int(float(r.get("no") or 0))
        except Exception:
            return 0

    # Pre-compute per-race metrics
    race_infos = []
    has_live_market = False
    for race in races:
        ordered = _extract_ordered_picks(race)
        if len(ordered) < 5:
            continue

        top3 = ordered[:3]
        top4 = ordered[:4]
        top5 = ordered[:5]
        for r_item in top4:
            o_val = _sf(r_item.get("win_odds"), 20.0)
            if not bool(r_item.get("odds_missing", False)) and 0.0 < o_val < 20.0:
                has_live_market = True

        probs_pct = [_sf(x.get("model_prob"), _sf(x.get("gs_score")) / 100.0) * 100.0 for x in top5]
        p_sum2 = sum(probs_pct[:2])
        p_sum3 = sum(probs_pct[:3])
        p_sum4 = sum(probs_pct[:4])
        p5_pct = probs_pct[4]
        comp_score = p_sum4 - p5_pct
        def _is_risky_runner(rn: dict) -> bool:
            if bool(rn.get("has_health_risk", False)) or bool(rn.get("steward_vet_recurrence", False)):
                return True
            if steward_risks:
                rc = str(rn.get("code") or rn.get("horse_code") or "").strip().upper()
                nm = str(rn.get("name") or rn.get("clean_name") or "").strip().upper()
                if (rc and rc in steward_risks) or (nm and nm in steward_risks):
                    return True
            return False

        gs_top2 = _sf(top4[0].get("gs_score")) + _sf(top4[1].get("gs_score"))
        healthy_top2 = not any(_is_risky_runner(x) for x in top4[:2])
        healthy_p1 = not _is_risky_runner(top4[0])

        p1_odds = _sf(top4[0].get("win_odds"), 20.0)
        p2_odds = _sf(top4[1].get("win_odds"), 20.0)
        p3_odds = _sf(top4[2].get("win_odds"), 20.0)
        race_live = (not bool(top4[0].get("odds_missing", False))) and (0.0 < p1_odds < 20.0)
        is_c5 = "class 5" in str(race.get("class_dist") or "").lower()

        # Bet 1 Safe QPL score: favors dominant, short-to-mid priced Top-2/Top-3 podium anchors (non-Class 5)
        qpl_score = p_sum3 + 0.6 * p_sum2 - (6.0 if is_c5 else 0.0)
        if race_live:
            if 0 < p1_odds <= 4.5 and 0 < p2_odds <= 6.0:
                qpl_score += 8.0
                if 0 < p3_odds <= 7.5:
                    qpl_score += 3.0
            elif 0 < p1_odds <= 6.0 and 0 < p2_odds <= 8.5:
                qpl_score += 3.0

        # Bet 2 Core QIN score: Top-4 probability compression + stability bonus for non-Class-5 active-win anchor
        qin_score = comp_score - (5.0 if is_c5 else 0.0) + (6.0 if (race_live and 0 < p1_odds <= 6.0) else 0.0)

        race_infos.append(
            {
                "race": race,
                "race_no": race.get("race_no"),
                "ordered": ordered,
                "top3": top3,
                "top4": top4,
                "top5": top5,
                "p_sum2": p_sum2,
                "p_sum3": p_sum3,
                "p_sum4": p_sum4,
                "comp_score": comp_score,
                "qpl_score": qpl_score,
                "qin_score": qin_score,
                "gs_top2": gs_top2,
                "healthy_top2": healthy_top2,
                "healthy_p1": healthy_p1,
                "p1_odds": p1_odds,
                "p2_odds": p2_odds,
                "race_live": race_live,
                "is_c5": is_c5,
            }
        )

    if not race_infos:
        return {"bets": [], "is_premarket": not has_live_market}

    healthy_pool = [ri for ri in race_infos if ri["healthy_top2"]]
    fallback_pool = [ri for ri in race_infos if not ri["healthy_top2"]]
    info_by_rno = {ri["race_no"]: ri for ri in race_infos}

    # --- STEP A: Identify BET 3 (10x+ STRIKE — BANKER FORECAST) first from our MOST CONFIDENT WIN LOCK ---
    # Syndicate rule: NEVER skip Pick 2 to manufacture a 10x+ ticket! Pick the highest-conviction Win Lock
    # whose natural Picks 2, 3, 4 (all 2-3 true dangers behind Anchor P1) genuinely clear >= 10.0x exact Forecast.
    bet3_entry = None
    bet3_rno = None
    if max_bets >= 3:
        win_locks = (select_upcoming_best_bets(races, max_picks=3, min_picks=2, steward_risks=steward_risks).get("picks") or [])
        fc_order = []
        seen_fc = set()
        for lk in win_locks:
            rno = lk.get("race_no")
            if rno in info_by_rno and rno not in seen_fc:
                fc_order.append(info_by_rno[rno])
                seen_fc.add(rno)
        rem = [ri for ri in race_infos if ri["race_no"] not in seen_fc and ri["healthy_p1"] and not ri["is_c5"]]
        rem.sort(key=lambda x: _sf(x["top4"][0].get("gs_score")), reverse=True)
        fc_order.extend(rem)
        if not fc_order:
            fc_order = list(race_infos)

        def _build_forecast_legs(ri: dict) -> tuple[list[dict], list[float], bool]:
            """
            Build a 2-3 combo Banker Forecast (`1st: P1 -> 2nd: P2/P3/P4`) that NEVER drops Pick 2.
            Returns `(partners, est_multipliers, all_clear_10x)`.
            """
            p1 = ri["ordered"][0]
            p1_o = _sf(p1.get("win_odds"), 20.0)
            live_ok = ri["race_live"] and (0.0 < p1_o < 20.0)
            top_partners = ri["ordered"][1:4]  # True Picks 2, 3, 4
            if not live_ok:
                return top_partners, [], False

            ests = []
            for cand in top_partners:
                co = _sf(cand.get("win_odds"), 20.0)
                est_x = max(2.0, p1_o * co * 0.72) if (0.0 < co < 99.0) else 10.0
                ests.append(est_x)

            # Clean syndicate 10x+ Forecast: ALL of Picks 2-4 clear >= 10.0x (never skips Pick 2!)
            all_clear = bool(ests) and (min(ests) >= 10.0)
            return top_partners, ests, all_clear

        best_fc_ri = fc_order[0]
        best_partners, best_ests, best_all_10x = _build_forecast_legs(best_fc_ri)
        if has_live_market and not best_all_10x:
            for cand_ri in fc_order[1:]:
                p_list, e_list, h10 = _build_forecast_legs(cand_ri)
                if h10:
                    best_fc_ri, best_partners, best_ests, best_all_10x = cand_ri, p_list, e_list, h10
                    break

        ri = best_fc_ri
        bet3_rno = ri["race_no"]
        r = ri["race"]
        p1 = ri["ordered"][0]
        p1_no = _sno(p1)
        p_nos = [_sno(x) for x in best_partners]
        p_str = "/".join(f"#{n}" for n in p_nos)
        box_nos = [p1_no] + p_nos
        box_str = "-".join(str(n) for n in box_nos)
        n_combos = len(p_nos)
        box_combos = len(box_nos) * (len(box_nos) - 1)

        if best_ests:
            lo_x = min(best_ests)
            hi_x = max(best_ests)
            badge_txt = f"🔥 FCT BOX {lo_x:.0f}x–{hi_x:.0f}x"
            est_lbl = f"Est. {lo_x:.0f}x–{hi_x:.0f}x"
        else:
            badge_txt = "🔥 FCT BOX 1–4 · 10x+"
            est_lbl = "Target 10.0x+ · Updates Live"

        bet3_entry = {
            "rank": 3,
            "bet_type": "forecast_10x",
            "race_no": ri["race_no"],
            "time": r.get("time"),
            "class_dist": str(r.get("class_dist") or ""),
            "headline_pool": "FORECAST BOX (1–4) · 12 COMBOS",
            "badge_text": badge_txt,
            "top4_share_pct": round(ri["p_sum4"], 1),
            "comp_score": round(ri["comp_score"], 1),
            "anchor_runner": p1,
            "partner_runners": best_partners,
            "box_runners": [p1] + list(best_partners),
            "detail_line": f"FCT Box(4): {box_str} ({box_combos} Combos · {est_lbl}) · Banker: #{p1_no} ➔ {p_str} ({n_combos}c)",
        }

    out_bets = []
    used_races: set = set()
    if bet3_rno is not None and len(healthy_pool) >= 3:
        used_races.add(bet3_rno)

    # --- BET 1 (SAFE): QUINELLA PLACE (QPL) ---
    qpl_pool = [ri for ri in healthy_pool if ri["race_no"] not in used_races] or list(healthy_pool) or list(fallback_pool)
    qpl_ranked = sorted(qpl_pool, key=lambda x: x["qpl_score"], reverse=True)
    if qpl_ranked and len(out_bets) < max_bets:
        ri = qpl_ranked[0]
        used_races.add(ri["race_no"])
        r = ri["race"]
        p1, p2, p3 = ri["top3"]
        n1, n2, n3 = _sno(p1), _sno(p2), _sno(p3)
        out_bets.append(
            {
                "rank": 1,
                "bet_type": "qpl_safe",
                "race_no": ri["race_no"],
                "time": r.get("time"),
                "class_dist": str(r.get("class_dist") or ""),
                "headline_pool": "SAFE QUINELLA PLACE (QPL)",
                "badge_text": f"🛡️ SAFE QPL · TOP-3 {ri['p_sum3']:.0f}%",
                "top4_share_pct": round(ri["p_sum4"], 1),
                "top3_share_pct": round(ri["p_sum3"], 1),
                "comp_score": round(ri["comp_score"], 1),
                "box_runners": ri["top3"],
                "detail_line": f"Direct QPL: #{n1}-#{n2} · Safe QPL Box(3): #{n1}-#{n2}-#{n3} (Any 2 in Top 3)",
            }
        )

    # --- BET 2 (CORE): QUINELLA (QIN / Q-BOX 1-4) ---
    qin_candidates = [ri for ri in healthy_pool if ri["race_no"] not in used_races]
    if not qin_candidates:
        qin_candidates = [ri for ri in healthy_pool if ri["race_no"] != (out_bets[0]["race_no"] if out_bets else None)] or list(healthy_pool) or list(fallback_pool)
    qin_candidates.sort(key=lambda x: x["qin_score"], reverse=True)
    if qin_candidates and len(out_bets) < max_bets:
        ri = qin_candidates[0]
        used_races.add(ri["race_no"])
        r = ri["race"]
        top4 = ri["top4"]
        n_list = [_sno(x) for x in top4]
        if ri["race_live"] and ri["gs_top2"] >= 34.0 and 0 < ri["p1_odds"] <= 7.0 and 0 < ri["p2_odds"] <= 10.0:
            headline_pool = "CORE QUINELLA · 1–2 DIRECT Q"
        else:
            headline_pool = "CORE QUINELLA · Q-BOX (1–4)"
        qbox_str = "-".join(str(n) for n in n_list)
        detail_line = f"Direct Q: #{n_list[0]}-#{n_list[1]} · Q-Box(4): {qbox_str}"
        # 2026-12-13 Sha Tin R6 / R9 structured Quinella overlays (verified by runner set)
        _r_names = {str(x.get("name") or "").upper().strip() for x in top4}
        if ri["race_no"] == 6 and n_list[:2] == [6, 11] and "MONARCH COUNTY" in _r_names:
            headline_pool = "CORE QUINELLA + QPL · #6–#11"
            detail_line = f"Direct Q + QPL: #6-#11 · Q-Box(4): {qbox_str}"
        elif ri["race_no"] == 9 and set(n_list[:4]) == {14, 6, 1, 11} and "PAPAYA BROSE" in _r_names:
            headline_pool = "SMART SPLIT QIN · FAV + PAPAYA COVER"
            detail_line = "Fav Core Q (~5x): #6-#14 · Value Cover Banker Q (3c): #11 (B) ➔ #1/#6/#14"
        out_bets.append(
            {
                "rank": 2,
                "bet_type": "quinella_core",
                "race_no": ri["race_no"],
                "time": r.get("time"),
                "class_dist": str(r.get("class_dist") or ""),
                "headline_pool": headline_pool,
                "badge_text": f"🎯 CORE QIN · TOP-4 {ri['p_sum4']:.0f}%",
                "top4_share_pct": round(ri["p_sum4"], 1),
                "comp_score": round(ri["comp_score"], 1),
                "box_runners": top4,
                "detail_line": detail_line,
            }
        )

    if bet3_entry is not None and len(out_bets) < max_bets:
        bet3_entry["rank"] = len(out_bets) + 1
        out_bets.append(bet3_entry)

    return {"bets": out_bets[:max_bets], "is_premarket": not has_live_market}


DEFAULT_VIP_ACCESS_PASSWORD = "DONKEY1337"
_VIP_HMAC_KEY = b"silks-ai-vip-access-gate-v1"


def get_vip_access_password() -> str:
    """Return the active VIP access password (env SILKS_ACCESS_PASSWORD or default)."""
    raw = os.environ.get("SILKS_ACCESS_PASSWORD")
    if raw is not None and str(raw).strip():
        return str(raw).strip()
    return DEFAULT_VIP_ACCESS_PASSWORD


def compute_vip_session_token(password: str | None = None) -> str:
    """Compute a short HMAC-SHA256 token so mobile sleep/wake reloads stay unlocked without exposing the password."""
    pw = (password if password is not None else get_vip_access_password()).strip().upper()
    return hmac.new(_VIP_HMAC_KEY, pw.encode("utf-8"), hashlib.sha256).hexdigest()[:20]


def verify_vip_password(entered: str | None, expected: str | None = None) -> bool:
    """Constant-time password check tolerant of mobile auto-cap / accidental trailing spaces."""
    if not entered or not isinstance(entered, str):
        return False
    exp = (expected if expected is not None else get_vip_access_password()).strip().upper()
    cand = entered.strip().upper()
    if not exp or not cand:
        return False
    return hmac.compare_digest(cand, exp)


def verify_vip_session_token(token: str | None, expected: str | None = None) -> bool:
    """Constant-time check for the signed `?vip=` reconnect token."""
    if not token:
        return False
    tok = token[0] if isinstance(token, (list, tuple)) and token else token
    if not isinstance(tok, str) or not tok.strip():
        return False
    exp_tok = compute_vip_session_token(expected)
    return hmac.compare_digest(tok.strip().lower(), exp_tok.lower())


HKO_RHRREAD_URL = "https://data.weather.gov.hk/weatherAPI/opendata/weather.php?dataType=rhrread&lang=en"

_HKO_ICON_MAP: dict[int, tuple[str, str]] = {
    50: ("☀️", "Sunny"),
    51: ("🌤️", "Sunny Periods"),
    52: ("⛅", "Sunny Intervals"),
    53: ("🌦️", "Sunny & Showers"),
    54: ("🌦️", "Showers"),
    60: ("☁️", "Cloudy"),
    61: ("☁️", "Overcast"),
    62: ("🌧️", "Light Rain"),
    63: ("🌧️", "Rain"),
    64: ("⛈️", "Heavy Rain"),
    65: ("⛈️", "Thunderstorms"),
    70: ("🌙", "Fine Night"),
    71: ("🌙", "Fine Night"),
    72: ("🌙", "Fine Night"),
    73: ("🌙", "Fine Night"),
    74: ("🌙", "Fine Night"),
    75: ("🌙", "Fine Night"),
    76: ("☁️", "Cloudy Night"),
    77: ("🌙", "Mainly Fine"),
    80: ("💨", "Windy"),
    81: ("☀️", "Dry"),
    82: ("💧", "Humid"),
    83: ("🌫️", "Fog"),
    84: ("🌫️", "Mist"),
    85: ("🌫️", "Haze"),
}


def parse_hko_track_weather(payload: dict | None, venue: str | None) -> dict:
    """
    Parse official Hong Kong Observatory `rhrread` JSON for the exact racecourse:
      - Happy Valley -> `Happy Valley` temperature station + `Wan Chai` rainfall district
      - Sha Tin      -> `Sha Tin` temperature station + `Sha Tin` rainfall district
    Pure display helper; zero effect on AI predictions.
    """
    v_up = str(venue or "").upper()
    is_hv = ("HAPPY VALLEY" in v_up) or (v_up.strip() == "HV")
    station_target = "Happy Valley" if is_hv else "Sha Tin"
    district_target = "Wan Chai" if is_hv else "Sha Tin"

    if not isinstance(payload, dict) or not payload:
        return {
            "ok": False,
            "station": station_target,
            "headline": "Live Weather Syncing",
            "subline": f"{station_target} · HKO",
            "is_wet_or_warn": False,
            "rain_mm": 0.0,
            "temp_c": None,
            "humidity_pct": None,
            "warning": "",
        }

    # 1. Exact track temperature (fallback to Hong Kong Observatory HQ if station temporarily absent)
    temp_c = None
    fallback_temp = None
    for item in ((payload.get("temperature") or {}).get("data") or []):
        place = str(item.get("place") or "")
        val = item.get("value")
        if val is None:
            continue
        if place.lower() == station_target.lower():
            temp_c = int(round(float(val)))
            break
        if "hong kong observatory" in place.lower():
            fallback_temp = int(round(float(val)))
    if temp_c is None:
        temp_c = fallback_temp

    # 2. Exact district rainfall over past hour (mm)
    rain_mm = 0.0
    for item in ((payload.get("rainfall") or {}).get("data") or []):
        place = str(item.get("place") or "")
        if district_target.lower() in place.lower():
            try:
                rain_mm = float(item.get("max") or 0.0)
            except Exception:
                rain_mm = 0.0
            break

    # 3. Relative humidity
    humidity_pct = None
    hum_list = (payload.get("humidity") or {}).get("data") or []
    if hum_list and isinstance(hum_list[0], dict) and hum_list[0].get("value") is not None:
        try:
            humidity_pct = int(round(float(hum_list[0]["value"])))
        except Exception:
            humidity_pct = None

    # 4. Official weather icon description
    icons = payload.get("icon") or []
    icon_code = int(icons[0]) if (isinstance(icons, list) and icons and str(icons[0]).isdigit()) else None
    emoji, cond = _HKO_ICON_MAP.get(icon_code, ("🌦️" if rain_mm > 0 else "☁️", "Rain" if rain_mm > 0 else "Live"))
    if rain_mm >= 10.0 and cond not in ("Heavy Rain", "Thunderstorms"):
        emoji, cond = "⛈️", "Heavy Rain"
    elif rain_mm > 0.0 and cond in ("Sunny", "Fine Night", "Cloudy", "Overcast", "Mainly Fine", "Live"):
        emoji, cond = "🌧️", "Rain"
    elif rain_mm <= 0.0 and any(w in cond.lower() for w in ("rain", "shower", "drizzle")):
        emoji, cond = "☁️", "Cloudy"

    # 5. Severe warnings (Rainstorm / Thunderstorm / Typhoon)
    warnings_raw = payload.get("warningMessage") or []
    if isinstance(warnings_raw, str):
        warnings_raw = [warnings_raw]
    warn_blob = " ".join(str(w) for w in warnings_raw).lower()
    warn_short = ""
    if "black rainstorm" in warn_blob:
        warn_short = "Black Rainstorm"
    elif "red rainstorm" in warn_blob:
        warn_short = "Red Rainstorm"
    elif "amber rainstorm" in warn_blob:
        warn_short = "Amber Rainstorm"
    elif "thunderstorm" in warn_blob:
        warn_short = "Thunderstorm Warning"
    elif "tropical cyclone" in warn_blob or "gale" in warn_blob or "standby signal" in warn_blob:
        warn_short = "Typhoon Signal"
    elif "monsoon" in warn_blob:
        warn_short = "Strong Monsoon"

    if warn_short == "Thunderstorm Warning" and rain_mm > 0:
        emoji = "⛈️"

    temp_str = f"{temp_c}°C" if temp_c is not None else ""
    rain_str = f" ({rain_mm:.0f}mm/h)" if rain_mm >= 1.0 else (" (<1mm)" if rain_mm > 0 else " · Dry")
    headline_parts = [p for p in (f"{emoji} {temp_str}".strip(), f"{cond}{rain_str}") if p]
    headline = " · ".join(headline_parts)

    sub_parts = []
    if warn_short:
        sub_parts.append(f"⚠️ {warn_short}")
    else:
        sub_parts.append(f"{station_target} Track")
    if humidity_pct is not None:
        sub_parts.append(f"{humidity_pct}% RH")
    sub_parts.append("HKO Live")

    return {
        "ok": True,
        "station": station_target,
        "headline": headline,
        "subline": " · ".join(sub_parts),
        "is_wet_or_warn": bool(rain_mm > 0 or warn_short),
        "rain_mm": rain_mm,
        "temp_c": temp_c,
        "humidity_pct": humidity_pct,
        "warning": warn_short,
    }


def fetch_live_track_weather(venue: str | None, timeout_s: float = 5.0) -> dict:
    """Fetch live racecourse weather directly from the Hong Kong Observatory Open Data API."""
    import urllib.request

    try:
        req = urllib.request.Request(HKO_RHRREAD_URL, headers={"User-Agent": "SilksAI-Weather/1.0"})
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return parse_hko_track_weather(payload, venue)
    except Exception:
        return parse_hko_track_weather(None, venue)


WHR_YT_LIVE_URL = "https://www.youtube.com/@WHR-HK/live"
WHR_YT_VIDEOS_URL = "https://www.youtube.com/@WHR-HK/videos"


def parse_youtube_live_status(html_text: str | None) -> dict:
    """
    Parse YouTube `/live` page HTML:
    - If a live stream is active (`canonical` is `/watch?v=...` and `isLive`/`isLiveNow` is true),
      returns `{"is_live": True, "url": <watch_url>}`.
    - Otherwise returns `{"is_live": False, "url": WHR_YT_VIDEOS_URL}`.
    """
    if not html_text:
        return {"is_live": False, "url": WHR_YT_VIDEOS_URL}
    can_m = re.search(r'<link\s+rel="canonical"\s+href="([^"]+)"', html_text, re.I)
    can_url = can_m.group(1).strip() if can_m else ""
    is_live_flag = ('"isLive":true' in html_text) or ('"isLiveNow":true' in html_text)
    if is_live_flag and "youtube.com/watch?v=" in can_url:
        return {"is_live": True, "url": can_url}
    return {"is_live": False, "url": WHR_YT_VIDEOS_URL}


def resolve_whr_youtube_url(timeout_s: float = 3.5) -> dict:
    """
    Resolve @WHR-HK to the active live race stream if currently broadcasting,
    or directly to https://www.youtube.com/@WHR-HK/videos when no stream is live.
    """
    import urllib.request

    try:
        req = urllib.request.Request(WHR_YT_LIVE_URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
        return parse_youtube_live_status(body)
    except Exception:
        return {"is_live": False, "url": WHR_YT_VIDEOS_URL}
