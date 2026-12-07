"""
Read-only UI display, results-archive loading, auto-banner framing text,
and 30-hour pre-meeting mode switching helpers for app.py.

Zero effect on AI model inference, rankings, or staking math.
"""

from __future__ import annotations

import glob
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
            bot_pill = "5 AI BOTS SYNCED ✓"
        else:
            bot_pill = "AI TELEMETRY ACTIVE"
    elif is_results_mode:
        bot_pill = "5 AI BOTS ARCHIVED ✓"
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
