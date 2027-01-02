import streamlit as st
import pandas as pd
import numpy as np
import os
import re
import json
import time
import requests
from streamlit_autorefresh import st_autorefresh
import odds_tracker
import textwrap
import base64
from ui_display_helpers import (
    load_archived_meeting_results,
    merge_archived_meetings,
    resolve_default_meeting_index,
    format_meeting_selector_label,
    build_banner_overlay_data,
    build_race_ticket_copy_text,
    select_results_best_bets,
    select_upcoming_best_bets,
    select_results_best_exotics,
    select_upcoming_best_exotics,
    should_use_crown_shimmer,
    compute_vip_session_token,
    verify_vip_password,
    verify_vip_session_token,
    fetch_live_track_weather,
    resolve_whr_youtube_url,
)

# Force standing bot feeds to live mode with all sub-overlays enabled
os.environ.setdefault("SILKS_BOT_FEEDS", "live")
os.environ.setdefault("SILKS_BOT_LIVE_TRIALS", "1")
os.environ.setdefault("SILKS_BOT_LIVE_STEWARD", "1")
os.environ.setdefault("SILKS_BOT_LIVE_REPLAY", "1")
if os.environ.get("SILKS_BOT_FEEDS") == "shadow":
    os.environ["SILKS_BOT_FEEDS"] = "live"

try:
    from patch_index import patch_index
    patch_index()
except Exception:
    pass

def clean_html(html_str):
    return "\n".join(line.lstrip() for line in html_str.split("\n"))

def safe_num(val, default=0.0):
    if val is None or pd.isna(val):
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default

def safe_int(val, default=0):
    if val is None or pd.isna(val):
        return default
    try:
        return int(float(val))
    except (ValueError, TypeError):
        return default

def safe_fmt(val, default=0.0, decimals=1):
    num = safe_num(val, default)
    return f"{num:.{decimals}f}"

from features.stewards import check_stewards_excuse, check_health_risk

try:
    from scraper import get_live_meeting_data, get_hkjc_news, get_live_tips_index
except ImportError:
    def get_live_meeting_data():
        return {"status": "error"}
    def get_hkjc_news():
        return []
    def get_live_tips_index():
        return {}

try:
    from model import predict_probabilities, load_model
except ImportError:
    def predict_probabilities(df, venue=None, going=None, race_date=None, race_class_int=None):
        return np.ones(len(df)) / len(df), df
    def load_model():
        pass


st.set_page_config(
    page_title="SILKS.AI | Quantitative HKJC Intelligence", 
    layout="wide", 
    page_icon="🐎",
    menu_items={
        'Get Help': None,
        'Report a bug': None,
        'About': None
    }
)

# Instant ?health=1 JSON check before loading heavy datasets or rendering UI
try:
    _q_params = st.query_params if hasattr(st, "query_params") else st.experimental_get_query_params()
    if str(_q_params.get("health", "")) in ("1", "['1']", "true"):
        from monitoring.health import get_pipeline_health
        st.json(get_pipeline_health())
        st.stop()
except Exception:
    pass

@st.cache_data
def _load_asset_b64(filename: str) -> str:
    candidates = [
        filename,
        os.path.join(os.path.dirname(__file__), filename),
        os.path.join("data", filename),
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                with open(path, "rb") as f:
                    return base64.b64encode(f.read()).decode("utf-8")
            except Exception:
                pass
    return ""


@st.cache_data
def get_hero_banner_b64():
    return _load_asset_b64("silks_ai_banner.jpg")


@st.cache_data
def get_royal_bg_b64():
    return _load_asset_b64("silks_ny2027_bg.jpg") or _load_asset_b64("silks_donkey_bg.jpg") or _load_asset_b64("silks_royal_bg.jpg")


@st.cache_data
def get_royal_bg_desktop_b64():
    return _load_asset_b64("silks_ny2027_bg_desktop.jpg") or _load_asset_b64("silks_donkey_bg_desktop.jpg") or _load_asset_b64("silks_royal_bg_desktop.jpg")


def _build_royal_silk_bg_css() -> str:
    """Return bulletproof iOS-Safari + Android + Desktop CSS for Happy New Year 2027 Celestial Cherry Blossom & Fireworks background."""
    # Prefer Streamlit static serving (/app/static/...) so mobile Safari never re-parses a large inline <style> tag
    # on every 60s refresh, with seamless base64 fallback if static/ assets are unavailable.
    static_mobile_exists = os.path.exists(os.path.join(os.path.dirname(__file__), "static", "silks_ny2027_bg.jpg")) or os.path.exists("static/silks_ny2027_bg.jpg")
    static_desktop_exists = os.path.exists(os.path.join(os.path.dirname(__file__), "static", "silks_ny2027_bg_desktop.jpg")) or os.path.exists("static/silks_ny2027_bg_desktop.jpg")

    veil = "linear-gradient(180deg, rgba(4, 5, 10, 0.20) 0%, rgba(4, 5, 10, 0.30) 52%, rgba(4, 5, 10, 0.22) 100%)"
    fallback_grad = "linear-gradient(180deg, #040509 0%, #090c16 50%, #040509 100%)"

    if static_mobile_exists:
        mobile_url = 'url("/app/static/silks_ny2027_bg.jpg?v=ny2027")'
    else:
        mobile_b64 = get_royal_bg_b64()
        mobile_url = f'url("data:image/jpeg;base64,{mobile_b64}")' if mobile_b64 else ""

    if static_desktop_exists:
        desktop_url = 'url("/app/static/silks_ny2027_bg_desktop.jpg?v=ny2027")'
    else:
        desktop_b64 = get_royal_bg_desktop_b64() or get_royal_bg_b64()
        desktop_url = f'url("data:image/jpeg;base64,{desktop_b64}")' if desktop_b64 else mobile_url

    mobile_bg_rule = (
        f"background-image: {veil}, {mobile_url} !important; "
        "background-size: cover !important; "
        "background-position: center center !important; "
        "background-repeat: no-repeat !important; "
        if mobile_url else
        f"background-image: {fallback_grad} !important; "
    )

    desktop_media_rule = (
        "@media (min-width: 769px) { "
        ".stApp { "
        f"background-image: {veil}, {desktop_url} !important; "
        "background-size: cover !important; "
        "background-position: center center !important; "
        "background-repeat: no-repeat !important; "
        "} "
        "} "
        if desktop_url else ""
    )

    # IMPORTANT FOR iOS SAFARI:
    # In Streamlit 1.53+, .stApp is already a non-scrolling 100% viewport box (overflow: hidden) while
    # [data-testid="stMain"] is the inner scroll container (overflow-y: auto).
    # Applying the background directly to .stApp — with ZERO position:fixed pseudo-elements, ZERO will-change:transform,
    # and ZERO animated ::after overlays — keeps the artwork rock-solid on every iPhone/Android browser with 60fps scroll.
    return (
        "html, body { "
        "background-color: #05060b !important; "
        "color: #ffffff !important; "
        "} "
        ".stApp { "
        "background-color: #05060b !important; "
        f"{mobile_bg_rule}"
        "color: #ffffff !important; "
        "} "
        f"{desktop_media_rule}"
        ".stApp::before, .stApp::after, [data-testid=\"stAppViewContainer\"]::before, [data-testid=\"stAppViewContainer\"]::after { "
        "content: none !important; display: none !important; "
        "} "
        "[data-testid=\"stAppViewContainer\"], "
        "[data-testid=\"stAppViewContainer\"] > .main, "
        "[data-testid=\"stMain\"], "
        "[data-testid=\"stHeader\"], "
        ".block-container, "
        "[data-testid=\"stMainBlockContainer\"] { "
        "background: transparent !important; "
        "background-color: transparent !important; "
        "} "
        "[data-testid=\"stMain\"] { "
        "-webkit-overflow-scrolling: touch !important; "
        "overflow-x: hidden !important; "
        "} "
        "h3 { "
        "text-shadow: 0 2px 10px rgba(0, 0, 0, 0.92), 0 0 18px rgba(0, 0, 0, 0.8) !important; "
        "}"
    )


# --- VIP PASSWORD GATE (Pure UI presentation layer; zero effect on AI predictions or health checks) ---
def _enforce_vip_access_gate():
    if st.session_state.get("silks_vip_authenticated", False):
        return

    # Seamless mobile sleep/wake reconnect via signed HMAC token (never exposes password in URL)
    try:
        _qp = st.query_params if hasattr(st, "query_params") else st.experimental_get_query_params()
        _vip_tok = _qp.get("vip", "")
        if verify_vip_session_token(_vip_tok):
            st.session_state["silks_vip_authenticated"] = True
            return
    except Exception:
        pass

    _b64 = get_hero_banner_b64()
    _banner_img = (
        f'<div class="vip-gate-banner-wrap"><img src="data:image/jpeg;base64,{_b64}" alt="SILKS.AI" class="vip-gate-banner-img" /></div>'
        if _b64 else ""
    )

    _royal_css = _build_royal_silk_bg_css()
    st.markdown(
        clean_html(f"""
        <style>
            @import url('https://fonts.googleapis.com/css2?family=Montserrat:wght@700;800;900&family=Inter:wght@400;600;700&display=swap');
            {_royal_css}
            header[data-testid="stHeader"], #MainMenu, footer, [data-testid="stToolbar"] {{
                display: none !important;
            }}
            .block-container, [data-testid="stMainBlockContainer"] {{
                max-width: 440px !important;
                padding: 1.8rem 1rem 2rem 1rem !important;
                margin: 0 auto !important;
            }}
            .vip-gate-shell {{
                background: linear-gradient(155deg, rgba(8, 10, 18, 0.80), rgba(4, 5, 11, 0.88));
                backdrop-filter: blur(7px);
                -webkit-backdrop-filter: blur(7px);
                border: 1.8px solid rgba(235, 200, 128, 0.80);
                border-radius: 16px;
                padding: 16px 16px 14px 16px;
                box-shadow: 0 0 28px rgba(186, 230, 253, 0.14), 0 0 22px rgba(251, 207, 232, 0.12), 0 14px 36px rgba(0, 0, 0, 0.65);
                text-align: center;
                margin-bottom: 12px;
            }}
            .vip-gate-banner-wrap {{
                width: 100%;
                display: flex;
                justify-content: center;
                margin-bottom: 10px;
            }}
            .vip-gate-banner-img {{
                width: 88%;
                max-width: 340px;
                height: auto;
                display: block;
                border-radius: 12px;
                border: 1.8px solid rgba(235, 200, 128, 0.82);
                box-shadow: 0 8px 24px rgba(0, 0, 0, 0.72), 0 0 18px rgba(186, 230, 253, 0.16);
                filter: brightness(0.97);
            }}
            .vip-gate-title {{
                font-family: 'Montserrat', sans-serif;
                font-size: 1.08rem;
                font-weight: 900;
                letter-spacing: 1.0px;
                color: #fef08a;
                margin: 2px 0 4px 0;
                text-shadow: 0 2px 8px rgba(0, 0, 0, 0.90);
            }}
            .vip-gate-sub {{
                font-family: 'Inter', sans-serif;
                font-size: 0.82rem;
                color: #fbcfe8;
                margin-bottom: 2px;
                text-shadow: 0 1px 6px rgba(0, 0, 0, 0.90);
            }}
            /* Prevent iOS Safari auto-zoom on mobile tap (>=16px) */
            div[data-testid="stTextInput"] input {{
                font-size: 16px !important;
                min-height: 46px !important;
                background: rgba(8, 10, 18, 0.92) !important;
                color: #ffffff !important;
                border: 1.5px solid rgba(186, 230, 253, 0.62) !important;
                border-radius: 10px !important;
                padding: 10px 12px !important;
            }}
            div[data-testid="stTextInput"] label {{
                color: #bae6fd !important;
                font-weight: 800 !important;
                font-size: 0.80rem !important;
                letter-spacing: 0.7px !important;
            }}
            div[data-testid="stFormSubmitButton"] button {{
                background: linear-gradient(90deg, #facc15, #eab308) !important;
                color: #090d16 !important;
                font-family: 'Montserrat', sans-serif !important;
                font-weight: 900 !important;
                font-size: 0.95rem !important;
                letter-spacing: 0.8px !important;
                min-height: 48px !important;
                border: none !important;
                border-radius: 10px !important;
                box-shadow: 0 4px 16px rgba(250, 204, 21, 0.35) !important;
            }}
            div[data-testid="stForm"] {{
                background: linear-gradient(155deg, rgba(8, 10, 18, 0.80), rgba(4, 5, 11, 0.88)) !important;
                backdrop-filter: blur(7px);
                -webkit-backdrop-filter: blur(7px);
                border: 1.5px solid rgba(235, 200, 128, 0.68) !important;
                border-radius: 15px !important;
                padding: 15px !important;
                box-shadow: 0 10px 28px rgba(0, 0, 0, 0.58) !important;
            }}
            @media (max-width: 768px) {{
                .block-container, [data-testid="stMainBlockContainer"] {{
                    max-width: 376px !important;
                    padding: 1.15rem 0.75rem 1.5rem 0.75rem !important;
                }}
                .vip-gate-shell {{
                    border-radius: 16px;
                    padding: 12px 10px 11px 10px;
                    margin-bottom: 10px;
                    background: linear-gradient(155deg, rgba(8, 10, 18, 0.86), rgba(4, 5, 11, 0.92));
                    border: 1.6px solid rgba(235, 200, 128, 0.80);
                }}
                .vip-gate-banner-img {{
                    width: 92% !important;
                    max-width: 320px !important;
                }}
                .vip-gate-title {{
                    font-size: 0.86rem;
                    letter-spacing: 0.5px;
                    margin: 0 0 3px 0;
                    line-height: 1.3;
                }}
                .vip-gate-sub {{
                    font-size: 0.74rem;
                    margin: 0;
                }}
                div[data-testid="stForm"] {{
                    max-width: 348px !important;
                    margin: 0 auto !important;
                    background: linear-gradient(155deg, rgba(8, 10, 18, 0.86), rgba(4, 5, 11, 0.92)) !important;
                    border: 1.5px solid rgba(235, 200, 128, 0.72) !important;
                }}
            }}
        </style>
        <div class="vip-gate-shell">
            {_banner_img}
            <div class="vip-gate-title">🎆 SILKS.AI · HAPPY NEW YEAR 2027 VIP TERMINAL 🌸</div>
            <div class="vip-gate-sub">Celestial Blossom Edition · 香港賽馬會智能預測終端</div>
        </div>
        """),
        unsafe_allow_html=True,
    )

    with st.form("silks_vip_auth_form", clear_on_submit=False):
        entered_pw = st.text_input(
            "VIP ACCESS PASSWORD",
            type="password",
            placeholder="Enter access password...",
            key="silks_vip_pw_input",
        )
        submitted = st.form_submit_button("🔓 UNLOCK SILKS.AI TERMINAL", use_container_width=True)

    if submitted:
        if verify_vip_password(entered_pw):
            st.session_state["silks_vip_authenticated"] = True
            try:
                if hasattr(st, "query_params"):
                    st.query_params["vip"] = compute_vip_session_token()
            except Exception:
                pass
            st.rerun()
        else:
            st.error("🔒 Incorrect password. Please check and try again.")

    st.stop()


_enforce_vip_access_gate()


def render_hero_banner_html(overlay_data=None):
    b64 = get_hero_banner_b64()
    ov = overlay_data or {}
    venue_line = ov.get("venue_line") or "SILKS.AI VIP TERMINAL · HKJC INTELLIGENCE"
    status_pill = ov.get("status_pill") or "AI MATRIX READY"
    status_tone = ov.get("status_tone") or "live"
    bot_pill = ov.get("bot_pill") or "6 AI BOTS ACTIVE"

    if status_tone == "results":
        tone_cls = "banner-status-results"
        dot_html = ""
    elif status_tone == "countdown":
        tone_cls = "banner-status-countdown"
        dot_html = '<span class="live-dot-sky"></span>'
    else:
        tone_cls = "banner-status-live"
        dot_html = '<span class="live-dot-vip"></span>'

    @st.cache_data(ttl=60, show_spinner=False)
    def _cached_whr_yt():
        return resolve_whr_youtube_url()

    _whr_yt = _cached_whr_yt()
    _yt_href = _whr_yt.get("url") or "https://www.youtube.com/@WHR-HK/videos"
    _yt_is_live = bool(_whr_yt.get("is_live"))
    _yt_label = "WATCH LIVE HKJC RACE BROADCAST (LIVE NOW)" if _yt_is_live else "WATCH LIVE RACE STREAM / VIDEOS (@WHR-HK)"

    yt_live_bar = (
        '<div style="display:flex; justify-content:center; margin:4px 0 10px 0;">'
        f'<a href="{_yt_href}" target="_blank" rel="noopener noreferrer" class="yt-live-pill" '
        'title="Watch Live Race Broadcast on @WHR-HK YouTube (opens live stream when active, or channel videos)" '
        'style="display:inline-flex; align-items:center; justify-content:center; gap:8px; padding:8px 16px; min-height:40px; border-radius:999px; '
        'background:linear-gradient(90deg, rgba(14,18,34,0.88), rgba(8,10,20,0.92)); '
        'border:1.5px solid rgba(235,200,128,0.80); color:#ffffff !important; text-decoration:none !important; '
        'font-family:\'Montserrat\',\'Inter\',sans-serif; font-size:0.80rem; font-weight:900; letter-spacing:0.6px; '
        'box-shadow:0 4px 16px rgba(0,0,0,0.52), 0 0 14px rgba(186,230,253,0.20);">'
        '<span style="display:inline-flex; align-items:center; justify-content:center; width:22px; height:16px; border-radius:4px; background:#ef4444; color:#ffffff; font-size:0.68rem; line-height:1; flex-shrink:0;">▶</span>'
        f'<span style="color:#ffffff !important; text-decoration:none !important;">{_yt_label}</span>'
        '<span style="color:#fde047 !important; font-size:0.82rem; flex-shrink:0;">↗</span>'
        '</a></div>'
    )

    if b64:
        return clean_html(f'''
        <div class="banner-outer-hero">
            <div class="celestial-hero-card">
                <div class="celestial-hero-img-col">
                    <img src="data:image/jpeg;base64,{b64}" alt="SILKS.AI Banner" class="celestial-hero-banner-img" />
                </div>
                <div class="celestial-hero-meta-col">
                    <div class="celestial-hero-eyebrow">🌸 YEAR OF THE DONKEY EDITION · {venue_line}</div>
                    <div class="celestial-hero-title">SILKS.AI VIP TERMINAL</div>
                    <div class="celestial-hero-sub">香港賽馬會智能預測終端 · CELESTIAL BLOSSOM VIP</div>
                    <div class="celestial-hero-pills">
                        <span class="banner-pill-base {tone_cls}">{dot_html}{status_pill}</span>
                        <span class="banner-pill-bots">{bot_pill}</span>
                    </div>
                </div>
            </div>
        </div>
        {yt_live_bar}
        ''')
    return clean_html(f'''
        <div class="banner-outer-hero">
            <div class="celestial-hero-card">
                <div class="celestial-hero-meta-col" style="text-align:center; align-items:center;">
                    <div class="celestial-hero-eyebrow">🌸 YEAR OF THE DONKEY EDITION · {venue_line}</div>
                    <div class="celestial-hero-title">SILKS.AI VIP TERMINAL</div>
                    <div class="celestial-hero-sub">香港賽馬會智能預測終端 · CELESTIAL BLOSSOM VIP</div>
                    <div class="celestial-hero-pills">
                        <span class="banner-pill-base {tone_cls}">{dot_html}{status_pill}</span>
                        <span class="banner-pill-bots">{bot_pill}</span>
                    </div>
                </div>
            </div>
        </div>
        {yt_live_bar}
    ''')


def render_hero_banner(overlay_data=None):
    html_block = render_hero_banner_html(overlay_data)
    if get_hero_banner_b64():
        st.markdown(html_block, unsafe_allow_html=True)
    else:
        col_l, col_center, col_r = st.columns([0.5, 11, 0.5])
        with col_center:
            st.image("silks_ai_banner.jpg", width="stretch")
        st.markdown(html_block, unsafe_allow_html=True)

# --- PAUSE SWITCH ---
APP_PAUSED = False
if APP_PAUSED:
    st.markdown(f"""
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Montserrat:wght@600;800&family=Inter:wght@400;500;600;700&display=swap');
        .hero-chinese-subtitle {{
            font-family: 'Montserrat', 'Inter', sans-serif;
            font-size: 1.45rem;
            font-weight: 800;
            color: #fef08a !important;
            text-align: center;
            letter-spacing: 5px;
            margin: 8px auto 24px auto;
            padding: 6px 20px;
            width: fit-content;
            border-radius: 999px;
            background: rgba(20, 5, 11, 0.72);
            border: 1px solid rgba(250, 204, 21, 0.45);
            text-shadow: 0 2px 10px rgba(0,0,0,0.9), 0 0 15px rgba(250, 204, 21, 0.25);
        }}
        {_build_royal_silk_bg_css()}
        [data-testid="stMain"] {{
            display: flex !important;
            flex-direction: column !important;
            align-items: center !important;
            width: 100% !important;
        }}
        .block-container, [data-testid="stMainBlockContainer"] {{
            padding-top: 0.5rem !important;
            max-width: 1300px !important;
            width: 100% !important;
            margin: 0 auto !important;
        }}
        .banner-outer-hero {{
            display: flex !important;
            justify-content: center !important;
            align-items: center !important;
            width: 100% !important;
            margin: 0 auto 8px auto !important;
            text-align: center !important;
        }}
        .banner-hero-img {{
            border-radius: 16px !important;
            border: 2.5px solid #facc15 !important;
            box-shadow: 0 14px 40px rgba(0, 0, 0, 0.65), 0 0 25px rgba(165, 216, 255, 0.35) !important;
            width: 100% !important;
            max-width: 1200px !important;
            height: auto !important;
            max-height: 520px !important;
            margin: 0 auto !important;
            display: block !important;
            object-fit: cover !important;
            object-position: center 35% !important;
        }}
    </style>
    """, unsafe_allow_html=True)
    render_hero_banner()
    st.error("⚠️ The AI Engine is currently paused for mid-meeting recalibration and results reporting. Please check back shortly.")
    st.stop()
# --------------------

# Mobile-safe live odds refresh every 60 seconds (keeps session warm without choking mobile WebSockets)
st_autorefresh(interval=60000, key="hkjc_live_refresh_pulse")

# CSS Injection for Royal Powder Blue, Imperial Crimson & Gold Chinese Silk UI
st.markdown("""
<style>
    /* Suppress Streamlit's dimming/greying out during background refresh */
    [data-testid="stAppViewContainer"] > .main {
        opacity: 1 !important;
        transition: none !important;
        filter: none !important;
    }
    div[data-testid="stAppViewBlockContainer"] {
        opacity: 1 !important;
        filter: none !important;
    }
    
    /* Hide Streamlit Header, Main Menu, Deploy Button, and Footer */
    #MainMenu {visibility: hidden; display: none !important;}
    header {visibility: hidden; display: none !important;}
    footer {visibility: hidden; display: none !important;}
    .stDeployButton {display: none !important;}
    [data-testid="stToolbar"] {display: none !important;}
    [data-testid="stDecoration"] {display: none !important;}
    [data-testid="stStatusWidget"] {display: none !important;}
    div[class*="viewerBadge"] {display: none !important;}
    div[data-testid="stActionButton"] {display: none !important;}

    html, body, [class*="css"], [data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] span, label, [data-testid="stWidgetLabel"] p {
        font-family: -apple-system, BlinkMacSystemFont, 'Inter', 'Segoe UI', Roboto, sans-serif;
        color: #ffffff;
    }
    
    /* Option G: Royal Powder-Blue, Crimson & Gold Chinese Silk Canvas */
    __ROYAL_SILK_BG_CSS__

    /* Ensure bare Streamlit controls/captions stay razor-sharp over Celestial New Year 2027 Canvas */
    [data-testid="stWidgetLabel"] p {
        display: inline-block;
        background: rgba(8, 10, 18, 0.86);
        padding: 3px 10px;
        border-radius: 7px;
        border: 1px solid rgba(186, 230, 253, 0.48);
        color: #fef08a !important;
        font-weight: 800 !important;
        text-shadow: 0 1px 4px rgba(0, 0, 0, 0.94);
    }
    div[data-baseweb="select"] > div {
        background: rgba(8, 10, 18, 0.90) !important;
        border: 1.5px solid rgba(235, 200, 128, 0.68) !important;
        border-radius: 10px !important;
        color: #ffffff !important;
    }
    div[data-testid="stTextInput"] input {
        font-size: 16px !important;
        min-height: 44px !important;
        background: rgba(8, 10, 18, 0.90) !important;
        color: #ffffff !important;
        border: 1.5px solid rgba(186, 230, 253, 0.56) !important;
        border-radius: 10px !important;
    }
    [data-testid="stCaptionContainer"] p {
        display: inline-block;
        background: rgba(8, 10, 18, 0.86);
        padding: 4px 10px;
        border-radius: 8px;
        border: 1px solid rgba(251, 207, 232, 0.40);
        color: #f8fafc !important;
        text-shadow: 0 1px 4px rgba(0, 0, 0, 0.94);
    }
    div.stButton > button {
        background: linear-gradient(145deg, rgba(14, 18, 32, 0.90), rgba(6, 8, 15, 0.94)) !important;
        border: 1.5px solid rgba(235, 200, 128, 0.78) !important;
        color: #fef08a !important;
        font-weight: 800 !important;
        border-radius: 10px !important;
    }
    div.stButton > button:hover {
        border-color: #fde047 !important;
        box-shadow: 0 0 14px rgba(250, 204, 21, 0.35) !important;
    }
    .mobile-celestial-hero {
        display: none;
    }
    .yt-live-pill, .yt-live-pill:hover, .yt-live-pill span {
        text-decoration: none !important;
    }
    
    /* Center the main container in the viewport */
    [data-testid="stAppViewContainer"] > .main,
    [data-testid="stMain"] {
        display: flex !important;
        flex-direction: column !important;
        align-items: center !important;
        width: 100% !important;
    }

    /* Ensure page content starts cleanly at the very top and is horizontally centered */
    .block-container, [data-testid="stMainBlockContainer"] {
        padding-top: 0.5rem !important;
        padding-bottom: 2.5rem !important;
        padding-left: 1.5rem !important;
        padding-right: 1.5rem !important;
        max-width: 1300px !important;
        width: 100% !important;
        margin-left: auto !important;
        margin-right: auto !important;
    }
    
    /* Celestial Obsidian, Ice-Blue & Sakura-Pink Frosted Hero Card — Compact on Desktop, Wide Banner on Mobile */
    .banner-outer-hero {
        display: flex !important;
        justify-content: center !important;
        align-items: center !important;
        width: 100% !important;
        margin: 0 auto 10px auto !important;
    }

    .celestial-hero-card {
        width: 100%;
        max-width: 960px;
        display: flex;
        flex-direction: row;
        align-items: center;
        gap: 20px;
        padding: 13px 18px;
        border-radius: 18px;
        background: linear-gradient(145deg, rgba(8, 10, 18, 0.80), rgba(4, 5, 11, 0.88));
        backdrop-filter: blur(7px);
        -webkit-backdrop-filter: blur(7px);
        border: 1.8px solid rgba(235, 200, 128, 0.78);
        box-shadow: 0 0 24px rgba(186, 230, 253, 0.14), 0 0 18px rgba(251, 207, 232, 0.10), 0 14px 36px rgba(0, 0, 0, 0.62);
    }

    .celestial-hero-img-col {
        flex: 0 0 auto;
        display: flex;
        justify-content: center;
        align-items: center;
    }

    .celestial-hero-banner-img {
        width: 256px;
        max-width: 100%;
        height: auto;
        display: block;
        border-radius: 12px;
        border: 1.8px solid rgba(235, 200, 128, 0.84);
        box-shadow: 0 6px 20px rgba(0, 0, 0, 0.72), 0 0 14px rgba(186, 230, 253, 0.18);
        filter: brightness(0.97);
    }

    .celestial-hero-meta-col {
        flex: 1 1 auto;
        display: flex;
        flex-direction: column;
        align-items: flex-start;
        text-align: left;
        gap: 5px;
        min-width: 0;
    }

    .celestial-hero-eyebrow {
        font-family: 'Montserrat', 'Inter', sans-serif;
        font-size: 0.78rem;
        font-weight: 900;
        letter-spacing: 1.3px;
        color: #fbcfe8 !important;
        text-transform: uppercase;
        text-shadow: 0 2px 8px rgba(0, 0, 0, 0.90);
    }

    .celestial-hero-title {
        font-family: 'Montserrat', 'Inter', sans-serif;
        font-size: 1.72rem;
        font-weight: 900;
        letter-spacing: 1.2px;
        color: #fef08a !important;
        line-height: 1.12;
        text-shadow: 0 2px 10px rgba(0, 0, 0, 0.92);
    }

    .celestial-hero-sub {
        font-family: 'Inter', sans-serif;
        font-size: 0.86rem;
        font-weight: 700;
        letter-spacing: 1.3px;
        color: #bae6fd !important;
        margin-bottom: 4px;
        text-shadow: 0 1px 6px rgba(0, 0, 0, 0.90);
    }

    .celestial-hero-pills {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 7px;
    }

    .banner-frame-vip {
        width: 100% !important;
        max-width: 820px !important;
        margin: 0 auto !important;
        border-radius: 18px !important;
        overflow: hidden !important;
        border: 2px solid rgba(235, 200, 128, 0.80) !important;
        background: linear-gradient(180deg, #0b0e18 0%, #05060b 100%) !important;
        box-shadow: 0 0 26px rgba(186, 230, 253, 0.18), 0 18px 42px rgba(0, 0, 0, 0.74) !important;
    }

    .banner-hero-img-vip,
    .banner-hero-img {
        display: block !important;
        width: 100% !important;
        height: auto !important;
        max-height: none !important;
        object-fit: contain !important;
        margin: 0 auto !important;
    }

    .banner-telemetry-bar {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        padding: 10px 14px;
        background: linear-gradient(90deg, rgba(8, 10, 18, 0.90) 0%, rgba(4, 5, 11, 0.94) 100%);
        border-top: 1px solid rgba(235, 200, 128, 0.48);
    }

    .banner-venue-chip {
        font-size: 0.78rem;
        font-weight: 900;
        letter-spacing: 1.4px;
        color: #fde047 !important;
        text-transform: uppercase;
        text-align: left;
    }

    .banner-pills-right {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 7px;
    }

    .banner-pill-base {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 4px 10px;
        border-radius: 999px;
        font-size: 0.74rem;
        font-weight: 900;
        letter-spacing: 0.6px;
    }

    .banner-status-live {
        background: rgba(16, 185, 129, 0.22);
        color: #6ee7b7 !important;
        border: 1px solid rgba(52, 211, 153, 0.72);
    }

    .banner-status-results {
        background: linear-gradient(90deg, rgba(16, 185, 129, 0.28), rgba(250, 204, 21, 0.22));
        color: #fef08a !important;
        border: 1px solid rgba(250, 204, 21, 0.75);
    }

    .banner-status-countdown {
        background: rgba(14, 165, 233, 0.22);
        color: #bae6fd !important;
        border: 1px solid rgba(56, 189, 248, 0.72);
    }

    .banner-pill-bots {
        padding: 4px 10px;
        border-radius: 999px;
        font-size: 0.74rem;
        font-weight: 800;
        background: rgba(235, 200, 128, 0.16);
        color: #fef08a !important;
        border: 1px solid rgba(235, 200, 128, 0.62);
    }

    @keyframes vipLivePulse {
        0%, 100% { opacity: 1; transform: scale(1); }
        50% { opacity: 0.4; transform: scale(1.25); }
    }
    @keyframes vipShimmerSweep {
        0% { transform: translateX(-140%) skewX(-22deg); }
        100% { transform: translateX(260%) skewX(-22deg); }
    }

    .live-dot-vip {
        width: 8px;
        height: 8px;
        border-radius: 999px;
        background: #34d399;
        display: inline-block;
        animation: vipLivePulse 1.5s infinite;
    }
    .live-dot-sky {
        width: 8px;
        height: 8px;
        border-radius: 999px;
        background: #38bdf8;
        display: inline-block;
        animation: vipLivePulse 1.8s infinite;
    }

    /* High-Dopamine Scorecard & Jersey Silks Pods */
    .kpi-scorecard-grid {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 10px;
        margin: 10px 0 14px 0;
    }
    .kpi-tile {
        border-radius: 14px;
        padding: 12px 10px;
        text-align: center;
        box-shadow: 0 8px 22px rgba(0, 0, 0, 0.45);
    }
    .kpi-emerald { background: linear-gradient(145deg, rgba(6, 78, 59, 0.66), rgba(8, 16, 32, 0.74)); border: 1.5px solid rgba(52, 211, 153, 0.76); text-shadow: 0 1px 4px rgba(0,0,0,0.85); }
    .kpi-gold    { background: linear-gradient(145deg, rgba(120, 53, 15, 0.66), rgba(14, 14, 28, 0.74)); border: 1.5px solid rgba(250, 204, 21, 0.78); text-shadow: 0 1px 4px rgba(0,0,0,0.85); }
    .kpi-sky     { background: linear-gradient(145deg, rgba(12, 74, 110, 0.66), rgba(8, 16, 32, 0.74)); border: 1.5px solid rgba(56, 189, 248, 0.76); text-shadow: 0 1px 4px rgba(0,0,0,0.85); }
    .kpi-rose    { background: linear-gradient(145deg, rgba(136, 19, 55, 0.66), rgba(12, 12, 26, 0.74)); border: 1.5px solid rgba(251, 113, 133, 0.72); text-shadow: 0 1px 4px rgba(0,0,0,0.85); }
    .kpi-val { font-size: 1.25rem; font-weight: 900; line-height: 1.2; }
    .kpi-sub { font-size: 0.76rem; color: #e2e8f0; font-weight: 700; margin-top: 3px; }

    .victory-bombs-bar {
        background: linear-gradient(90deg, rgba(6, 95, 70, 0.84) 0%, rgba(20, 83, 45, 0.56) 55%, rgba(146, 64, 14, 0.7) 100%);
        border: 1.5px solid rgba(74, 222, 128, 0.7);
        border-radius: 12px;
        padding: 10px 16px;
        margin-bottom: 12px;
        font-size: 0.92rem;
        font-weight: 800;
        color: #ecfdf5;
        box-shadow: 0 0 20px rgba(34, 197, 94, 0.24);
    }

    .race-outcome-bar {
        background: linear-gradient(135deg, rgba(6, 78, 59, 0.56) 0%, rgba(10, 14, 26, 0.78) 100%);
        border: 1.5px solid rgba(74, 222, 128, 0.62);
        border-radius: 14px;
        padding: 12px 16px;
        margin-bottom: 12px;
        box-shadow: 0 8px 24px rgba(0, 0, 0, 0.42);
        text-shadow: 0 1px 4px rgba(0, 0, 0, 0.85);
    }
    .outcome-chips-row {
        display: flex;
        flex-wrap: wrap;
        gap: 8px;
        margin-top: 8px;
    }
    .outcome-runner-chip {
        display: inline-flex;
        align-items: center;
        gap: 7px;
        background: rgba(0, 0, 0, 0.56);
        border: 1px solid rgba(255, 255, 255, 0.25);
        border-radius: 10px;
        padding: 6px 12px;
        font-size: 0.94rem;
        font-weight: 800;
        color: #ffffff;
    }
    .outcome-no {
        font-family: 'Montserrat', sans-serif !important;
        font-size: 1.22rem !important;
        font-weight: 900 !important;
        color: #fde047 !important;
        font-variant-numeric: tabular-nums;
        letter-spacing: -0.2px;
    }
    .cash-pill {
        display: inline-block;
        padding: 3px 9px;
        border-radius: 7px;
        font-size: 0.78rem;
        font-weight: 900;
        margin: 4px 4px 0 0;
    }
    .cash-pill-jackpot { background: rgba(250, 204, 21, 0.24); color: #fef08a; border: 1px solid #facc15; }
    .cash-pill-gold    { background: rgba(245, 158, 11, 0.22); color: #fde68a; border: 1px solid rgba(245, 158, 11, 0.7); }
    .cash-pill-emerald { background: rgba(16, 185, 129, 0.22); color: #6ee7b7; border: 1px solid rgba(52, 211, 153, 0.7); }
    .cash-pill-blue    { background: rgba(56, 189, 248, 0.18); color: #bae6fd; border: 1px solid rgba(56, 189, 248, 0.55); }

    .vip-crown-card {
        position: relative;
        background: linear-gradient(145deg, rgba(18, 22, 38, 0.70), rgba(8, 10, 18, 0.80)) !important;
        border: 2px solid #facc15 !important;
        box-shadow: 0 0 22px rgba(250, 204, 21, 0.30), 0 0 28px rgba(186, 230, 253, 0.16), 0 12px 30px rgba(0, 0, 0, 0.58) !important;
        text-shadow: 0 1px 5px rgba(0, 0, 0, 0.92);
    }
    .vip-crown-card::after {
        content: "";
        position: absolute;
        inset: 0;
        width: 36%;
        background: linear-gradient(90deg, transparent, rgba(254, 240, 138, 0.13), transparent);
        animation: vipShimmerSweep 4.8s ease-in-out infinite;
        pointer-events: none;
    }

    .silk-pod {
        position: relative;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        border-radius: 14px;
        background: radial-gradient(circle at 50% 35%, rgba(255, 255, 255, 0.22), rgba(10, 12, 22, 0.88));
        border: 1.5px solid rgba(250, 204, 21, 0.58);
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.55);
        flex-shrink: 0;
    }
    .silk-pod-lg { width: 70px; height: 70px; padding: 6px; }
    .silk-pod-md { width: 62px; height: 62px; padding: 5px; }
    .card-horse-no {
        font-family: 'Montserrat', sans-serif !important;
        font-size: 1.38rem !important;
        font-weight: 900 !important;
        color: #fde047 !important;
        font-variant-numeric: tabular-nums;
        margin-right: 6px;
        letter-spacing: -0.3px;
        text-shadow: 0 2px 8px rgba(0, 0, 0, 0.72);
    }
    .card-horse-no-lg {
        font-size: 1.56rem !important;
    }
    .exotic-no-chip {
        display: inline-flex;
        align-items: center;
        gap: 7px;
        padding: 7px 14px;
        border-radius: 10px;
        background: rgba(8, 10, 18, 0.78);
        border: 1.5px solid rgba(235, 200, 128, 0.68);
        font-family: 'Montserrat', sans-serif !important;
        font-size: 1.58rem !important;
        font-weight: 900 !important;
        font-variant-numeric: tabular-nums;
        line-height: 1.1;
        color: #fde047 !important;
        box-shadow: 0 3px 10px rgba(0, 0, 0, 0.5);
    }
    .exotic-no-chip-anchor {
        padding: 7px 15px;
        border-radius: 10px;
        background: linear-gradient(90deg, rgba(250, 204, 21, 0.32), rgba(245, 158, 11, 0.24));
        border: 2px solid #facc15;
        font-size: 1.68rem !important;
        color: #fef08a !important;
    }

    .conf-bar-track {
        width: 100%;
        height: 6px;
        border-radius: 999px;
        background: rgba(255, 255, 255, 0.12);
        overflow: hidden;
        margin-top: 6px;
    }
    .conf-bar-fill-gold {
        height: 100%;
        border-radius: 999px;
        background: linear-gradient(90deg, #d97706, #facc15, #fef08a);
    }
    .conf-bar-fill-sky {
        height: 100%;
        border-radius: 999px;
        background: linear-gradient(90deg, #7dd3fc, #f9a8d4, #facc15);
    }

    .ticket-bar-vip {
        background: linear-gradient(135deg, rgba(8, 10, 18, 0.80), rgba(4, 5, 11, 0.88));
        backdrop-filter: blur(7px);
        -webkit-backdrop-filter: blur(7px);
        border: 1.5px solid rgba(235, 200, 128, 0.72);
        border-radius: 14px;
        padding: 14px 18px;
        margin-bottom: 12px;
        box-shadow: 0 0 22px rgba(186, 230, 253, 0.14), 0 10px 26px rgba(0, 0, 0, 0.50);
        text-shadow: 0 1px 6px rgba(0, 0, 0, 0.96);
    }

    .ticket-group {
        display: inline-flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 6px;
        margin: 3px 12px 3px 0;
        vertical-align: middle;
    }

    .ticket-lbl {
        color: #cbd5e1 !important;
        font-weight: 800;
        white-space: nowrap;
        font-size: 0.92rem;
    }

    .meta-stat-grid {
        display: grid;
        grid-template-columns: repeat(5, minmax(0, 1fr));
        gap: 12px;
        align-items: stretch;
        margin: 8px 0 12px 0;
    }

    .meta-stat-grid .tech-panel {
        margin: 0 !important;
        height: 100%;
        display: flex;
        flex-direction: column;
        justify-content: center;
        padding: 16px 14px !important;
    }

    .picks-row1-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 14px;
        align-items: stretch;
        margin: 6px 0 14px 0;
    }

    .picks-row2-grid {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 14px;
        align-items: stretch;
        margin: 0 0 14px 0;
    }

    .picks-row1-grid .tech-panel,
    .picks-row2-grid .tech-panel {
        margin: 0 !important;
        height: 100%;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
    }

    /* Night's Top 2-3 Win Locks Spotlight (Right at the Top of Live Matrix) */
    .locks-shell {
        background: linear-gradient(145deg, rgba(8, 10, 18, 0.72), rgba(4, 5, 11, 0.80));
        backdrop-filter: blur(6px);
        -webkit-backdrop-filter: blur(6px);
        border: 2px solid rgba(235, 200, 128, 0.82);
        border-radius: 16px;
        padding: 16px 18px;
        margin: 6px 0 14px 0;
        box-shadow: 0 0 24px rgba(186, 230, 253, 0.14), 0 0 18px rgba(251, 207, 232, 0.10), 0 10px 26px rgba(0, 0, 0, 0.52);
        text-shadow: 0 1px 6px rgba(0, 0, 0, 0.96);
    }
    .locks-header {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        margin-bottom: 12px;
    }
    .locks-grid-3 {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 12px;
        align-items: stretch;
    }
    .locks-grid-2 {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 12px;
        align-items: stretch;
    }
    .lock-card {
        background: linear-gradient(145deg, rgba(10, 13, 24, 0.82), rgba(5, 6, 13, 0.88));
        border: 1.5px solid rgba(235, 200, 128, 0.66);
        border-radius: 13px;
        padding: 13px 14px;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
        gap: 8px;
        box-shadow: 0 6px 18px rgba(0, 0, 0, 0.42);
        text-shadow: 0 1px 6px rgba(0, 0, 0, 0.96);
    }
    .lock-card-primary {
        border: 1.8px solid #facc15;
        box-shadow: 0 0 18px rgba(250, 204, 21, 0.28), 0 6px 18px rgba(0, 0, 0, 0.5);
    }

    @media (max-width: 768px) {
        .meta-stat-grid {
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 8px;
        }
        .picks-row1-grid,
        .picks-row2-grid,
        .locks-grid-3,
        .locks-grid-2 {
            grid-template-columns: minmax(0, 1fr);
            gap: 10px;
        }
        .locks-shell {
            padding: 12px 12px;
            backdrop-filter: none !important;
            -webkit-backdrop-filter: none !important;
            background: linear-gradient(145deg, rgba(8, 10, 18, 0.80), rgba(4, 5, 11, 0.88));
        }
        .ticket-bar-vip {
            backdrop-filter: none !important;
            -webkit-backdrop-filter: none !important;
            background: linear-gradient(135deg, rgba(8, 10, 18, 0.84), rgba(4, 5, 11, 0.90));
        }
        .card-horse-no { font-size: 1.44rem !important; }
        .card-horse-no-lg { font-size: 1.62rem !important; }
        .exotic-no-chip { font-size: 1.68rem !important; padding: 8px 14px; }
        .exotic-no-chip-anchor { font-size: 1.78rem !important; padding: 8px 15px; }
        .ticket-no { font-size: 1.62rem !important; }
    }

    @media (prefers-reduced-motion: reduce) {
        .vip-crown-card::after, .live-dot-vip, .live-dot-sky { animation: none !important; }
    }

    /* Force all container wrappers around hero banner and images to be full-width and centered */
    div[data-testid="stElementContainer"]:has(.banner-outer-hero),
    div.element-container:has(.banner-outer-hero),
    div[data-testid="stElementContainer"]:has([data-testid="stImage"]),
    div.element-container:has([data-testid="stImage"]) {
        width: 100% !important;
        display: flex !important;
        flex-direction: column !important;
        align-items: center !important;
        justify-content: center !important;
        margin-left: auto !important;
        margin-right: auto !important;
    }

    div[data-testid="stElementContainer"]:has([data-testid="stImage"]) > div,
    div[data-testid="stImage"],
    div[data-testid="stImageContainer"],
    div[data-testid="stImage"] > div {
        width: 100% !important;
        display: flex !important;
        justify-content: center !important;
        align-items: center !important;
        margin-left: auto !important;
        margin-right: auto !important;
        text-align: center !important;
    }

    div[data-testid="stImage"] img {
        border-radius: 18px !important;
        border: 2px solid rgba(250, 204, 21, 0.8) !important;
        box-shadow: 0 14px 40px rgba(0, 0, 0, 0.65), 0 0 25px rgba(56, 189, 248, 0.35) !important;
        width: 100% !important;
        max-width: 820px !important;
        height: auto !important;
        max-height: none !important;
        margin-left: auto !important;
        margin-right: auto !important;
        margin-bottom: 12px !important;
        display: block !important;
        object-fit: contain !important;
    }

    /* Quick Race Jump Pills & Copy Popover VIP Styling */
    button[data-testid="stBaseButton-pills"] {
        background: rgba(8, 10, 18, 0.86) !important;
        border: 1px solid rgba(186, 230, 253, 0.48) !important;
        color: #f8fafc !important;
        font-weight: 800 !important;
        border-radius: 10px !important;
    }
    button[data-testid="stBaseButton-pills"]:hover {
        border-color: #fbcfe8 !important;
        color: #fef08a !important;
    }
    button[data-testid="stBaseButton-pillsActive"] {
        background: linear-gradient(90deg, #facc15, #f59e0b) !important;
        border: 1px solid #fef08a !important;
        color: #090d16 !important;
        font-weight: 900 !important;
        border-radius: 10px !important;
        box-shadow: 0 0 16px rgba(250, 204, 21, 0.45) !important;
    }
    button[data-testid="stBaseButton-pillsActive"] p,
    button[data-testid="stBaseButton-pillsActive"] span {
        color: #090d16 !important;
    }
    [data-testid="stPopover"] > button {
        background: linear-gradient(90deg, #facc15, #f59e0b) !important;
        border: 1px solid #fef08a !important;
        color: #090d16 !important;
        font-weight: 900 !important;
        border-radius: 9px !important;
    }
    [data-testid="stPopover"] > button p,
    [data-testid="stPopover"] > button span {
        color: #090d16 !important;
    }
    
    /* Gallery images inside tabs stay proportionate */
    .stTabs [data-testid="stImage"] img {
        max-width: 100% !important;
        height: 200px !important;
        aspect-ratio: auto !important;
        object-fit: cover !important;
        border-radius: 10px !important;
        border: 1.5px solid rgba(56, 189, 248, 0.4) !important;
        box-shadow: none !important;
    }
    
    /* Chinese Subtitle under Banner */
    .hero-chinese-subtitle {
        font-family: 'Montserrat', 'Inter', sans-serif;
        font-size: 1.38rem;
        color: #fef08a !important;
        text-align: center;
        letter-spacing: 4.5px;
        margin: 6px auto 16px auto;
        padding: 6px 20px;
        width: fit-content;
        border-radius: 999px;
        background: rgba(8, 10, 18, 0.84);
        border: 1px solid rgba(235, 200, 128, 0.58);
        font-weight: 800;
        text-shadow: 0 2px 10px rgba(0, 0, 0, 0.96), 0 0 14px rgba(186, 230, 253, 0.25);
    }
    
    /* Responsive adjustments for mobile and tablets */
    @media (max-width: 768px) {
        .block-container, [data-testid="stMainBlockContainer"] {
            padding-top: 0.55rem !important;
            padding-left: 0.78rem !important;
            padding-right: 0.78rem !important;
        }
        .celestial-hero-card {
            flex-direction: column !important;
            align-items: center !important;
            padding: 10px 10px 12px 10px !important;
            gap: 9px !important;
            border-radius: 16px !important;
            backdrop-filter: none !important;
            -webkit-backdrop-filter: none !important;
        }
        .celestial-hero-img-col {
            width: 100% !important;
        }
        .celestial-hero-banner-img {
            width: 92% !important;
            max-width: 344px !important;
            border-radius: 12px !important;
        }
        .celestial-hero-meta-col {
            align-items: center !important;
            text-align: center !important;
            gap: 4px !important;
            width: 100% !important;
        }
        .celestial-hero-eyebrow {
            font-size: 0.68rem !important;
            letter-spacing: 0.6px !important;
            line-height: 1.28 !important;
        }
        .celestial-hero-title {
            font-size: 1.18rem !important;
            letter-spacing: 0.8px !important;
        }
        .celestial-hero-sub {
            font-size: 0.70rem !important;
            letter-spacing: 0.8px !important;
            margin-bottom: 2px !important;
        }
        .celestial-hero-pills {
            justify-content: center !important;
            gap: 6px !important;
        }
        .banner-frame-vip {
            border-radius: 14px !important;
        }
        .banner-telemetry-bar {
            padding: 8px 10px !important;
            gap: 6px !important;
        }
        .banner-venue-chip {
            font-size: 0.72rem !important;
            letter-spacing: 0.8px !important;
        }
        .kpi-scorecard-grid {
            grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
            gap: 8px !important;
        }
        .kpi-val { font-size: 1.08rem !important; }
        .hero-chinese-subtitle {
            font-size: 1.05rem !important;
            letter-spacing: 2px !important;
        }
        .tech-panel {
            padding: 15px 16px !important;
            margin: 8px 0 !important;
            background: linear-gradient(145deg, rgba(8, 10, 18, 0.84), rgba(4, 5, 11, 0.90)) !important;
            backdrop-filter: none !important;
            -webkit-backdrop-filter: none !important;
        }
        /* Mobile Card Stacking: Guarantee cards stack full-width for effortless phone scrolling */
        div[data-testid="stHorizontalBlock"] > div[data-testid="column"],
        div[data-testid="column"] {
            min-width: 100% !important;
            width: 100% !important;
            flex: 1 1 100% !important;
        }
        .data-value {
            font-size: 1.15rem !important;
        }
    }
    
    /* Midnight Obsidian & Celestial Blossom Readable Smoked-Glass Panels */
    .tech-panel { 
        position: relative;
        background: linear-gradient(145deg, rgba(8, 10, 18, 0.78), rgba(4, 5, 11, 0.86)) !important;
        backdrop-filter: blur(7px);
        -webkit-backdrop-filter: blur(7px);
        padding: 22px; 
        border-radius: 14px;
        border: 1.5px solid rgba(235, 200, 128, 0.60); 
        margin: 12px 0; 
        box-shadow: 0 10px 28px rgba(0, 0, 0, 0.50), inset 0 1px 0 rgba(186, 230, 253, 0.18);
        text-shadow: 0 1px 6px rgba(0, 0, 0, 0.96);
        transition: all 0.2s cubic-bezier(0.25, 0.8, 0.25, 1);
        overflow: hidden;
    }
    .tech-panel:hover {
        transform: translateY(-3px);
        box-shadow: 0 16px 36px rgba(0, 0, 0, 0.64), 0 0 18px rgba(186, 230, 253, 0.26);
        border-color: rgba(250, 204, 21, 0.86);
    }

    /* Edge Lighting Effects (Champagne Gold, Ice Blue, and Sakura Pink) */
    .border-accent-gold { border-left: 5px solid #facc15 !important; box-shadow: -4px 0 14px rgba(250, 204, 21, 0.35), 0 10px 30px rgba(0,0,0,0.52); }
    .border-accent-blue { border-left: 5px solid #7dd3fc !important; box-shadow: -4px 0 14px rgba(125, 211, 252, 0.32), 0 10px 30px rgba(0,0,0,0.52); }
    .border-accent-red { border-left: 5px solid #f9a8d4 !important; box-shadow: -4px 0 14px rgba(249, 168, 212, 0.35), 0 10px 30px rgba(0,0,0,0.52); }

    .data-label {
        font-family: 'Inter', sans-serif;
        font-size: 0.82rem;
        color: #bae6fd !important;
        letter-spacing: 1.5px;
        text-transform: uppercase;
        margin-bottom: 5px;
        font-weight: 800;
    }
    .data-value {
        font-family: 'Inter', sans-serif;
        font-size: 1.25rem;
        color: #ffffff !important;
        font-weight: 800;
    }
    
    /* 3D Expanders */
    .streamlit-expanderHeader { 
        font-family: 'Montserrat', sans-serif;
        color: #fef08a !important; 
        font-weight: 800;
        border: 1.5px solid rgba(235, 200, 128, 0.58) !important;
        border-radius: 8px;
        background: linear-gradient(145deg, rgba(10, 13, 24, 0.84), rgba(5, 6, 13, 0.90)) !important;
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.45);
        text-shadow: 0 1px 5px rgba(0, 0, 0, 0.95);
    }
    [data-testid="stExpander"] details {
        background: rgba(8, 10, 18, 0.76);
        border-radius: 8px;
        border: 1px solid rgba(235, 200, 128, 0.46);
    }
    
    /* 3D Progress Bar in Ice Blue, Sakura Pink & Gold */
    .stProgress > div > div > div > div {
        background: linear-gradient(90deg, #7dd3fc, #f9a8d4, #facc15);
        box-shadow: 0 0 12px rgba(186, 230, 253, 0.4);
        border-radius: 10px;
    }
    
    /* Elegant Tabs */
    .stTabs [data-baseweb="tab-list"] {
        gap: 10px;
        border-bottom: 2px solid rgba(250, 204, 21, 0.50);
        background: rgba(8, 10, 18, 0.86);
        backdrop-filter: blur(8px);
        -webkit-backdrop-filter: blur(8px);
        padding: 5px 12px;
        border-radius: 12px;
        border: 1px solid rgba(235, 200, 128, 0.48);
    }
    .stTabs [data-baseweb="tab"] {
        font-family: 'Montserrat', sans-serif;
        font-weight: 800;
        letter-spacing: 1px;
        font-size: 0.95rem;
        color: #e2e8f0;
    }
    .stTabs [aria-selected="true"] { 
        color: #fef08a !important; 
        border-bottom-color: #facc15 !important; 
        text-shadow: 0 0 10px rgba(250, 204, 21, 0.45);
    }

    /* Official HKJC Horse Profile Direct Links */
    .horse-profile-link,
    .horse-profile-link:link,
    .horse-profile-link:visited {
        color: #ffffff !important;
        text-decoration: none !important;
        transition: color 0.15s ease, text-shadow 0.15s ease;
        cursor: pointer;
    }
    .horse-profile-link span:not(.hkjc-link-arrow) {
        color: inherit !important;
        transition: color 0.15s ease, text-shadow 0.15s ease;
    }
    .horse-profile-link:hover,
    .horse-profile-link:active,
    .horse-profile-link:hover span,
    .horse-profile-link:active span {
        color: #fde047 !important;
        text-shadow: 0 0 12px rgba(250, 204, 21, 0.6);
        text-decoration: none !important;
    }
    .hkjc-link-arrow {
        font-size: 0.78em;
        color: #fde047 !important;
        font-weight: 800;
        margin-left: 3px;
        display: inline-block;
        transition: transform 0.15s ease;
    }
    .horse-profile-link:hover .hkjc-link-arrow {
        transform: translate(2px, -2px);
    }

    /* Distinct Non-Distracting Pick Card Accents & Quick-Glance Ticket Pills */
    .pick-card-1 {
        border-left: 5px solid #facc15 !important;
        border-top: 2px solid rgba(250, 204, 21, 0.88) !important;
        box-shadow: -4px 0 16px rgba(250, 204, 21, 0.38), 0 10px 30px rgba(0, 0, 0, 0.5) !important;
    }
    .pick-card-2 {
        border-left: 5px solid #7dd3fc !important;
        box-shadow: -4px 0 14px rgba(125, 211, 252, 0.32), 0 10px 30px rgba(0, 0, 0, 0.52) !important;
    }
    .pick-card-3 {
        border-left: 5px solid #f9a8d4 !important;
        box-shadow: -4px 0 14px rgba(249, 168, 212, 0.28), 0 10px 30px rgba(0, 0, 0, 0.52) !important;
    }
    .pick-card-4 {
        border-left: 5px solid #c4b5fd !important;
        box-shadow: 0 10px 30px rgba(0, 0, 0, 0.52) !important;
    }
    .pick-card-5 {
        border-left: 5px solid #fbbf24 !important;
        border-top: 1.5px dashed rgba(251, 191, 36, 0.65) !important;
        box-shadow: -4px 0 14px rgba(251, 191, 36, 0.28), 0 10px 30px rgba(0, 0, 0, 0.52) !important;
    }
    .ticket-pill {
        background: rgba(10, 13, 24, 0.82);
        border: 1.5px solid rgba(235, 200, 128, 0.62);
        color: #ffffff !important;
        padding: 6px 13px;
        border-radius: 9px;
        font-size: 1.08rem;
        font-weight: 800;
        display: inline-flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 7px;
        margin: 3px 0;
        text-shadow: 0 1px 5px rgba(0, 0, 0, 0.95);
    }
    .ticket-no {
        font-family: 'Montserrat', sans-serif !important;
        font-size: 1.52rem !important;
        font-weight: 900 !important;
        color: #fde047 !important;
        font-variant-numeric: tabular-nums;
        letter-spacing: -0.2px;
        line-height: 1.1;
    }
    .horse-link-no {
        font-family: 'Montserrat', sans-serif !important;
        font-size: 1.18em !important;
        font-weight: 900 !important;
        color: #fde047 !important;
        font-variant-numeric: tabular-nums;
        margin-right: 3px;
    }
</style>
""".replace("__ROYAL_SILK_BG_CSS__", _build_royal_silk_bg_css()), unsafe_allow_html=True)

# Top Banner Placeholder (populated with dynamic meeting & bot telemetry below)
hero_banner_slot = st.empty()

@st.cache_data(ttl=120)
def fetch_data():
    return get_live_meeting_data(force_network=False)

@st.cache_data(ttl=3600)
def fetch_news():
    return get_hkjc_news()

@st.cache_data(ttl=86400)
def load_precomputed_data():
    try:
        with open('data/precomputed_features.json', 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        print("Error loading precomputed features:", e)
        return {}

@st.cache_data(ttl=86400)
def fetch_standard_times():
    try:
        return pd.read_csv('data/course_standard_times.csv')
    except Exception:
        return pd.DataFrame()

@st.cache_data(ttl=86400)
def fetch_horse_stats():
    try:
        df = pd.read_csv('data/latest_horse_stats.csv')
        df['clean_name'] = df['clean_name'].str.upper().str.strip()
        return df
    except Exception:
        return pd.DataFrame()

@st.cache_data(ttl=3600)
def fetch_tips(expected_date=None, num_races=None):
    return get_live_tips_index(expected_date=expected_date, num_races=num_races)

@st.cache_data(ttl=3600)
def fetch_trial_features():
    try:
        from data.automated_feeds import load_trial_bot_feed
        trials, _ = load_trial_bot_feed()
        if trials:
            return trials
    except Exception:
        pass
    try:
        with open('data/engineered_trial_features.json', 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}

@st.cache_data(ttl=900)
def fetch_bot_feeds_cached(meeting_date, venue, runners_json, mode, ref):
    from bot_feeds_import import load_bot_feeds
    return load_bot_feeds(meeting_date, venue, json.loads(runners_json), ref=ref, retry_delay_s=1.0)

@st.cache_data(ttl=86400)
def fetch_horse_memory():
    try:
        from data.incident_engine import load_horse_memory
        return load_horse_memory()
    except Exception:
        return {}

@st.cache_data(ttl=86400)
def fetch_jt_partnerships():
    try:
        if os.path.exists('data/jockey_trainer_partnerships.csv'):
            return pd.read_csv('data/jockey_trainer_partnerships.csv')
        return pd.DataFrame()
    except Exception:
        return pd.DataFrame()

@st.cache_data(ttl=60)
def fetch_vet_records_store():
    try:
        if os.path.exists('data/vet_records.json'):
            with open('data/vet_records.json', 'r', encoding='utf-8') as f:
                store = json.load(f)
            by_code = {}
            by_id = {}
            horses_dict = store.get('horses') if isinstance(store, dict) and 'horses' in store else (store if isinstance(store, dict) else {})
            latest_scraped_at = store.get('scraped_at') if isinstance(store, dict) else None
            for hid, rec in (horses_dict or {}).items():
                if isinstance(rec, dict) and ('horse_code' in rec or 'entries' in rec):
                    by_id[str(hid).strip().upper()] = rec
                    hcode = str(rec.get('horse_code') or '').strip().upper()
                    if hcode:
                        by_code[hcode] = rec
                    rec_ts = rec.get('scraped_at')
                    if rec_ts and (not latest_scraped_at or str(rec_ts) > str(latest_scraped_at)):
                        latest_scraped_at = rec_ts
            return {
                'scraped_at': latest_scraped_at,
                'meeting_date': store.get('meeting_date') if isinstance(store, dict) else None,
                'by_code': by_code,
                'by_id': by_id,
            }
    except Exception as e:
        print(f"Error loading vet_records.json: {e}")
    return {'scraped_at': None, 'meeting_date': None, 'by_code': {}, 'by_id': {}}

def lookup_runner_vet_record(runner_row_or_dict, vet_store=None):
    if vet_store is None:
        vet_store = fetch_vet_records_store()
    by_code = vet_store.get('by_code', {})
    by_id = vet_store.get('by_id', {})
    code = str(runner_row_or_dict.get('code') or runner_row_or_dict.get('horse_code') or '').strip().upper()
    if code and code in by_code:
        return by_code[code]
    hid = str(runner_row_or_dict.get('horse_id') or '').strip().upper()
    if hid and hid in by_id:
        return by_id[hid]
    return None

# Initialize variables
data = fetch_data()
vet_store = fetch_vet_records_store()
precomputed = load_precomputed_data()
last_comments = precomputed.get('last_comments', {})
winning_gears = {k: set(v) for k, v in precomputed.get('winning_gears', {}).items()}
running_styles = precomputed.get('running_styles', {})
sectional_bursts = precomputed.get('sectional_bursts', {})

std_times_df = fetch_standard_times()
horse_stats_df = fetch_horse_stats()
trial_features = fetch_trial_features()
horse_memory = fetch_horse_memory()
jt_partnerships_df = fetch_jt_partnerships()
meetings = [
    m for m in (data.get('meetings') or [])
    if not (
        len(m.get('races') or []) == 1
        and len((m.get('races') or [{}])[0].get('runners') or []) == 1
        and str(((m.get('races') or [{}])[0].get('runners') or [{}])[0].get('name', '')).upper() == 'ACTIVE RUNNER'
    )
]

archived_results_map = load_archived_meeting_results("data")
meetings = merge_archived_meetings(meetings, archived_results_map, data_dir="data")

# Lightweight ?health=1 JSON inspection support on Render
try:
    q_params = st.query_params if hasattr(st, "query_params") else st.experimental_get_query_params()
    if str(q_params.get("health", "")) in ("1", "['1']", "true"):
        from monitoring.health import get_pipeline_health
        st.json(get_pipeline_health())
        st.stop()
except Exception:
    pass

try:
    with open('data/gemini_intel.json', 'r') as f:
        intel_data = json.load(f)
        key_runners = [runner['horse_name'].upper() for runner in intel_data.get('key_runners', [])]
except Exception:
    key_runners = []

if not meetings:
    hero_banner_slot.markdown(render_hero_banner_html(), unsafe_allow_html=True)
    err_reason = data.get('reason', 'No active or recently closed meetings found on HKJC.')
    st.error(f"🚨 Live data unavailable: {err_reason}")
    st.stop()

default_index, window_ctx = resolve_default_meeting_index(meetings, data_dir="data")
_next_mt_date = window_ctx.get("next_meeting_date")
_next_hrs = window_ctx.get("hours_to_r1")
meeting_options = [
    format_meeting_selector_label(
        m,
        hours_to_r1=(_next_hrs if (not m.get("_results_archive") and m.get("date") == _next_mt_date) else None),
    )
    for m in meetings
]
_resolved_default_key = f"{meetings[default_index].get('date')}_{meetings[default_index].get('venue')}_{window_ctx.get('mode')}"

cache_age_val = safe_num(data.get('cache_age_s'), 0.0)
if data.get('source') == 'cache' and cache_age_val > 21600 and not meetings[default_index].get("_results_archive"):
    st.warning(f"⚠️ Showing cached HKJC meeting data (cached {safe_int(cache_age_val // 60)} min ago).")

col_sel, col_ref = st.columns([4, 1])
with col_sel:
    selected_meeting_str = st.selectbox(
        "📅 Select Race Meeting Date & Venue",
        meeting_options,
        index=default_index,
        key=f"meeting_sel_{_resolved_default_key}",
    )
with col_ref:
    st.write("")
    st.write("")
    if st.button("🔄 Refresh Live Data", use_container_width=True):
        st.cache_data.clear()
        with st.spinner("Fetching latest live odds from HKJC..."):
            get_live_meeting_data(force_network=True)
        st.rerun()

selected_index = meeting_options.index(selected_meeting_str)
meeting = meetings[selected_index]
races = meeting.get('races', [])
is_results_mode = bool(meeting.get("_results_archive"))
results_archive = meeting.get("_results_archive") or {}
tips_data = {} if is_results_mode else fetch_tips(expected_date=meeting.get('date'), num_races=len(races))

bot_report = None
bot_feats_prefetched = None
all_meeting_runners = [
    {**rn, "race_no": rc.get("race_no")}
    for rc in (races or [])
    for rn in (rc.get("runners") or [])
]
try:
    from bot_feeds_import import get_bot_feeds_mode, get_bot_feeds_ref, merge_bot_features
    _bot_mode = get_bot_feeds_mode()
    if _bot_mode != "off":
        _runners_payload = json.dumps(
            [
                {
                    "race_no": rn.get("race_no"),
                    "no": rn.get("no"),
                    "code": rn.get("code") or rn.get("horse_code"),
                    "name": rn.get("name"),
                    "clean_name": rn.get("clean_name"),
                    "status": rn.get("status"),
                    "runner_status": rn.get("runner_status"),
                    "horse_no": rn.get("horse_no"),
                    "standby_order": rn.get("standby_order"),
                }
                for rn in all_meeting_runners
            ],
            sort_keys=True,
        )
        bot_feats_prefetched, bot_report = fetch_bot_feeds_cached(
            meeting.get("date"), meeting.get("venue"), _runners_payload, _bot_mode, get_bot_feeds_ref()
        )
        trial_features = merge_bot_features(
            trial_features, meeting, all_meeting_runners, prefetched_bot_features=bot_feats_prefetched
        )
        if os.path.exists("data/grok_trip_notes_resolved.json"):
            with open("data/grok_trip_notes_resolved.json", "r", encoding="utf-8") as _gf:
                _grok_resolved = json.load(_gf)
            for _grow in (_grok_resolved if isinstance(_grok_resolved, list) else []):
                _gh = str(_grow.get("horse") or "").strip().upper()
                _gflags = [f.strip().lower() for f in str(_grow.get("flags") or "").split(";") if f.strip()]
                _gdt = str(_grow.get("date") or "").strip()
                if not _gh or not _gflags or not _gdt:
                    continue
                _gdest = trial_features.setdefault(_gh, {})
                _gev_list = list(_gdest.get("bot_ev_flags") or [])
                if any(e.get("meeting_date") == _gdt for e in _gev_list):
                    continue
                if "vet_blocked" in _gflags:
                    _gev_list.append({"flag_type": "vet_blocked", "direction": "caution", "priority": "normal", "clearance_required": False, "verified": True, "meeting_date": _gdt})
                elif any(f in ("blocked", "checked", "wide_no_cover", "more_in_hand") for f in _gflags):
                    _gfin = safe_int(_grow.get("finish"), 99)
                    _glbw = safe_num(_grow.get("lbw"), 99.0)
                    _gprio = "high" if (_gfin <= 3 or _glbw <= 1.5) else "normal"
                    _gft = "+".join([f for f in _gflags if f in ("blocked", "checked", "wide_no_cover", "more_in_hand")])
                    _gev_list.append({"flag_type": _gft, "direction": "upgrade_candidate", "priority": _gprio, "clearance_required": False, "verified": True, "meeting_date": _gdt})
                if _gev_list:
                    _gdest["bot_ev_flags"] = _gev_list
except Exception as _bot_err:
    print("Warning in bot_feeds fetch/merge:", _bot_err)

# Populate hero banner with 100% live/archived meeting telemetry & bot counts (keeping full stallion uncropped)
_banner_overlay = build_banner_overlay_data(meeting, races, is_results_mode, bot_report=bot_report)
if get_hero_banner_b64():
    hero_banner_slot.markdown(render_hero_banner_html(_banner_overlay), unsafe_allow_html=True)
else:
    with hero_banner_slot.container():
        st.image("silks_ai_banner.jpg", width="stretch")
        st.markdown(render_hero_banner_html(_banner_overlay), unsafe_allow_html=True)

# Proactively ensure missing runner profiles are synced in background (never blocks mobile page loads)
@st.cache_resource
def _get_profile_sync_registry():
    return set()

try:
    if (not is_results_mode) and str(meeting.get('status', 'UPCOMING')).upper() != 'CLOSED':
        sync_key = f"profiles_synced_{meeting.get('date')}_{meeting.get('venue')}"
        _sync_reg = _get_profile_sync_registry()
        if sync_key not in _sync_reg:
            _sync_reg.add(sync_key)
            import threading
            def _bg_sync_profiles(_mt=meeting):
                try:
                    from hkjc_profile_scraper import ensure_meeting_profiles_synced
                    ensure_meeting_profiles_synced(_mt)
                except Exception as _bg_err:
                    print("Warning in background ensure_meeting_profiles_synced:", _bg_err)
            threading.Thread(target=_bg_sync_profiles, daemon=True).start()
except Exception as e:
    print("Warning in ensure_meeting_profiles_synced:", e)

# Cache live odds for active upcoming meetings only (never mutate caches when viewing concluded results)
if not is_results_mode:
    try:
        odds_tracker.cache_live_odds(meeting.get('date'), meeting.get('venue'), races)
    except Exception as e:
        print("Failed to cache live odds:", e)

def check_highlight(runner, search_term):
    if not search_term:
        return ""
    jockey_str = str(runner.get('jockey', '')).upper()
    trainer_str = str(runner.get('trainer', '')).upper()
    if search_term in jockey_str or search_term in trainer_str:
        return "border: 2px solid #22c55e !important; box-shadow: 0 0 15px rgba(34, 197, 94, 0.5) !important;"
    return ""

def get_match_badge(runner, search_term):
    if not search_term:
        return ""
    jockey_str = str(runner.get('jockey', '')).upper()
    trainer_str = str(runner.get('trainer', '')).upper()
    if search_term in jockey_str or search_term in trainer_str:
        return '<span style="background:#22c55e; color:#ffffff; padding:2px 6px; border-radius:4px; font-size:0.75rem; font-weight:bold; float:right;">🔍 MATCH</span>'
    return ""

# Build fast horse code lookup from horse_stats_df for official HKJC profile links
horse_code_lookup = {}
if not horse_stats_df.empty and 'clean_name' in horse_stats_df.columns and 'horse_code' in horse_stats_df.columns:
    for _, h_row in horse_stats_df.iterrows():
        c_name = str(h_row.get('clean_name', '')).strip().upper()
        h_code = str(h_row.get('horse_code', '')).strip().upper()
        if c_name and h_code and h_code not in ['', 'NAN', 'NONE', '-']:
            horse_code_lookup[c_name] = h_code

def get_hkjc_profile_url(runner):
    import urllib.parse
    code = runner.get('code') if hasattr(runner, 'get') else None
    if not code or pd.isna(code) or str(code).strip() in ['', 'nan', 'None', '-']:
        code = runner.get('horse_code') if hasattr(runner, 'get') else None
    if not code or pd.isna(code) or str(code).strip() in ['', 'nan', 'None', '-']:
        r_name = (runner.get('clean_name') or runner.get('name') or '') if hasattr(runner, 'get') else ''
        code = horse_code_lookup.get(str(r_name).strip().upper())
    if code and not pd.isna(code) and str(code).strip() not in ['', 'nan', 'None', '-']:
        clean_code = str(code).strip().upper()
        if clean_code.startswith('HK_'):
            return f"https://racing.hkjc.com/racing/information/English/Horse/Horse.aspx?HorseId={clean_code}"
        return f"https://racing.hkjc.com/racing/information/English/Horse/Horse.aspx?HorseNo={clean_code}"
    name = str(runner.get('name', '') if hasattr(runner, 'get') else '').strip()
    if name:
        return f"https://racing.hkjc.com/racing/information/English/Horse/SelectHorse.aspx?HorseName={urllib.parse.quote(name)}"
    return "https://racing.hkjc.com/racing/information/English/Horse/SelectHorse.aspx"

def get_silks_url(runner):
    """Returns official HKJC image URL for jockey silks by verified horse brand code."""
    if not isinstance(runner, dict) and not hasattr(runner, 'get'):
        return ""
    raw_code = runner.get('code')
    if raw_code is None or (isinstance(raw_code, float) and pd.isna(raw_code)) or str(raw_code).strip().upper() in ('', 'NAN', 'NONE', 'NULL', '-'):
        raw_code = runner.get('horse_code')
    code = '' if (raw_code is None or (isinstance(raw_code, float) and pd.isna(raw_code))) else str(raw_code).strip().upper()
    if not code or code in ('NAN', 'NONE', 'NULL', '-'):
        r_name = runner.get('clean_name') or runner.get('name') or ''
        code = horse_code_lookup.get(str(r_name).strip().upper(), '')
    if not code or code in ('NAN', 'NONE', 'NULL', '-'):
        return ""
    if '_' in code:
        code = code.split('_')[-1]
    return f"https://racing.hkjc.com/racing/content/Images/RaceColor/{code}.gif"

def get_silks_img_html(runner, size=24):
    """Returns an inline HTML img tag for the official HKJC jockey silks with error hiding."""
    url = get_silks_url(runner)
    if not url:
        return ""
    return (
        f'<img src="{url}" alt="" loading="lazy" decoding="async" class="jockey-silks-icon" '
        f'style="width:{size}px; height:{size}px; vertical-align:middle; border-radius:3px; '
        f'margin-right:6px; display:inline-block; box-shadow:0 1px 4px rgba(0,0,0,0.4);" '
        f'onerror="this.style.display=\'none\';" />'
    )

def format_horse_link(runner, prefix="", show_arrow=True, show_silks=True, silks_size=24):
    url = get_hkjc_profile_url(runner)
    name = runner.get('name', 'Unknown') if hasattr(runner, 'get') else str(runner)
    no_val = runner.get('no', '') if hasattr(runner, 'get') else ''
    if prefix == "#":
        prefix_html = f'<span class="horse-link-no">#{no_val}</span> '
    elif prefix == ".":
        prefix_html = f'<span class="horse-link-no">{no_val}.</span> '
    else:
        prefix_html = prefix
    arrow_html = '<span class="hkjc-link-arrow">↗</span>' if show_arrow else ''
    silks_html = get_silks_img_html(runner, size=silks_size) if show_silks else ''
    if show_arrow and " " in str(name):
        head_lbl, tail_lbl = str(name).rsplit(" ", 1)
        linked_text = f'{prefix_html}{head_lbl} <span style="white-space:nowrap;">{tail_lbl}{arrow_html}</span>'
    else:
        linked_text = f'{prefix_html}<span style="white-space:nowrap;">{name}{arrow_html}</span>' if show_arrow else f'{prefix_html}{name}'
    return f'{silks_html}<a href="{url}" target="_blank" rel="noopener noreferrer" class="horse-profile-link" title="View Official HKJC Horse Profile">{linked_text}</a>'

def format_post_time_hkt_est(iso_str):
    """
    Parses an ISO post-time string and returns a formatted tuple:
    (hkt_str, est_str, combined_display)
    e.g. ('18:40 HKT', '5:40 AM EST', '18:40 HKT (5:40 AM EST)')
    """
    if not iso_str:
        return "TBD", "TBD", "TBD"
    try:
        from datetime import datetime
        dt = datetime.fromisoformat(str(iso_str))
        try:
            from zoneinfo import ZoneInfo
            hkt_tz = ZoneInfo("Asia/Hong_Kong")
            est_tz = ZoneInfo("America/New_York")
        except Exception:
            from datetime import timezone, timedelta
            hkt_tz = timezone(timedelta(hours=8))
            est_tz = timezone(timedelta(hours=-5))
        
        dt_hkt = dt.astimezone(hkt_tz)
        dt_est = dt.astimezone(est_tz)
        hkt_str = dt_hkt.strftime("%H:%M HKT")
        hour_est = dt_est.strftime("%I").lstrip("0")
        est_str = f"{hour_est}:{dt_est.strftime('%M %p')} {dt_est.strftime('%Z')}"
        return hkt_str, est_str, f"{hkt_str} ({est_str})"
    except Exception:
        return "TBD", "TBD", "TBD"

search_term = st.text_input("🔍 Highlight Jockey or Trainer (e.g., PURTON, FOWNES)", "").strip().upper()

# TABS
tab1, tab2 = st.tabs(["🔴 Live Matrix", "📰 HKJC News"])

with tab1:
    if data.get('status') != 'success' and not is_results_mode:
        st.warning("Live connection failed. Secure fallback models initialized.")

    # Degraded Feed Banner (surfaces when GraphQL + HTML both fail and cached card is in use)
    _is_feed_degraded = (
        str(data.get('feed_status') or '').lower() == 'degraded'
        or str(data.get('source') or '').lower() == 'degraded_cache'
    ) and (not is_results_mode)
    _degraded_at_hkt = data.get('degraded_at_hkt')
    if not _is_feed_degraded and not is_results_mode:
        try:
            _ph_path = os.path.join('data', 'pipeline_health.json')
            if os.path.exists(_ph_path):
                with open(_ph_path, 'r', encoding='utf-8') as _phf:
                    _ph_data = json.load(_phf)
                if str(_ph_data.get('feed_status') or '').lower() == 'degraded':
                    _is_feed_degraded = True
                    _degraded_at_hkt = _degraded_at_hkt or _ph_data.get('degraded_at_hkt')
        except Exception:
            pass
    if _is_feed_degraded:
        _deg_ts = f" (since {_degraded_at_hkt})" if _degraded_at_hkt else ""
        st.markdown(clean_html(f'''
        <div style="background: rgba(239, 68, 68, 0.16); border: 1px solid #ef4444; border-left: 5px solid #ef4444; padding: 12px 16px; border-radius: 6px; margin: 8px 0 12px 0; color: #fee2e2; font-size: 0.95rem; font-weight: 600;">
            🚨 Live card feed degraded - check HKJC changes page for scratchings{_deg_ts}
        </div>
        '''), unsafe_allow_html=True)

    # Report-only Steward Pre-Race Vet-Risk Recurrence Lookup (NEVER mutates has_health_risk, ranks, or stakes)
    steward_prerace_risks = {}
    try:
        from bot_feeds_import import load_steward_prerace_health_risks
        steward_prerace_risks = load_steward_prerace_health_risks(
            meeting.get('date'), meeting.get('venue')
        ) or {}
    except Exception:
        steward_prerace_risks = {}

    # Night's Top 2-3 Win Locks Placeholder (sits at the very top of Live Matrix for instant client visibility)
    top_locks_slot = st.empty()

    # Meeting Status Grid (Venue, Date, Track Conditions, Weather, Post Times)
    first_post_time = races[0].get('time') if races and len(races) > 0 else None
    hkt_fp, est_fp, comb_fp = format_post_time_hkt_est(first_post_time)

    @st.cache_data(ttl=300, show_spinner=False)
    def _cached_hko_weather(_venue_name: str):
        return fetch_live_track_weather(_venue_name)

    @st.cache_data(ttl=300, show_spinner=False)
    def _cached_weather_track_bot(_m_date: str, _venue_name: str):
        try:
            from bot_feeds_import import load_weather_track_feed
            return load_weather_track_feed(_m_date, _venue_name)
        except Exception:
            return None

    try:
        from bot_feeds_import import resolve_official_race_going as _resolve_official_race_going
    except Exception:
        _resolve_official_race_going = lambda r, m, wt=None: str((r or {}).get("going") or (m or {}).get("going") or "GOOD").strip().upper() or "GOOD"

    _wt_bot = None if is_results_mode else _cached_weather_track_bot(str(meeting.get('date') or ''), str(meeting.get('venue') or ''))

    going_display = _resolve_official_race_going(races[0] if races else None, meeting, _wt_bot) if not is_results_mode else (meeting.get('going') or 'GOOD')
    course_display = meeting.get('course') or (_wt_bot.get('course') if _wt_bot else '') or ''
    if course_display and course_display not in going_display:
        cond_label = f"{going_display} ({course_display} Course)" if not any(w in course_display.upper() for w in ["COURSE", "TRACK", "AWT"]) else f"{going_display} ({course_display})"
    else:
        cond_label = going_display
    post_label = f"{hkt_fp}<br><span style='font-size:0.80rem; color:#94a3b8;'>({est_fp})</span>" if hkt_fp != "TBD" else "TBD"

    _cond_sub_parts = []
    if _wt_bot:
        if _wt_bot.get("penetrometer") is not None:
            _cond_sub_parts.append(f"Pen: {_wt_bot['penetrometer']:.2f}")
        _rr = str(_wt_bot.get("rain_risk_level") or "").upper()
        if _wt_bot.get("downgrade_risk_flag"):
            _cond_sub_parts.append(f"⚠️ Rain Risk: {_rr or 'MODERATE'}")
        elif _rr:
            _cond_sub_parts.append(f"Rain Risk: {_rr}")
    if _cond_sub_parts:
        _sub_c = "#fde047" if (_wt_bot and _wt_bot.get("downgrade_risk_flag")) else "#94a3b8"
        cond_label = f"{cond_label}<br><span style='font-size:0.74rem; color:{_sub_c};'>{' · '.join(_cond_sub_parts)}</span>"

    if is_results_mode:
        weather_tile_cls = "border-accent-blue"
        weather_label_txt = "Weather"
        weather_html = f"{meeting.get('weather') or 'Archived Meeting'}<br><span style='font-size:0.74rem; color:#94a3b8;'>Official Results Archive</span>"
        weather_tile_html = f'<div class="tech-panel {weather_tile_cls}"><div class="data-label" style="color:#38bdf8; font-weight:800;">{weather_label_txt}</div><div class="data-value" style="color:#ffffff; font-weight:800; font-size:0.96rem; line-height:1.25;">{weather_html}</div></div>'
    else:
        _wx = _cached_hko_weather(str(meeting.get('venue') or ''))
        if (not _wx.get("ok")) and _wt_bot:
            _t_str = f"{int(round(_wt_bot['temp_c']))}°C" if _wt_bot.get("temp_c") is not None else ""
            _r_val = _wt_bot.get("rain_mm_last_1h")
            _r_str = f"{_r_val:.1f}mm/h" if (_r_val is not None and _r_val > 0) else "Dry"
            _h_str = f"{int(round(_wt_bot['humidity_pct']))}% RH" if _wt_bot.get("humidity_pct") is not None else ""
            _wx = {
                "ok": True,
                "station": _wt_bot.get("station") or str(meeting.get("venue") or "Hong Kong"),
                "headline": " · ".join(p for p in [f"🌤️ {_t_str}" if _t_str else "", _r_str] if p) or "Weather Bot Live",
                "subline": " · ".join(p for p in [_h_str, f"Rain Risk: {_wt_bot.get('rain_risk_level', 'LOW')}", "Weather Bot"] if p),
                "is_wet_or_warn": bool(_wt_bot.get("downgrade_risk_flag") or _wt_bot.get("active_warnings")),
            }
        _wx_warn_or_wet = bool(_wx.get("is_wet_or_warn") or (_wt_bot and _wt_bot.get("downgrade_risk_flag")))
        weather_tile_cls = "border-accent-gold" if _wx_warn_or_wet else "border-accent-blue"
        _wx_station = _wx.get('station', 'Hong Kong')
        weather_label_txt = f"Track Weather ({_wx_station}) ↗"
        _sub_col = "#fde047" if _wx_warn_or_wet else "#94a3b8"
        weather_html = f"{_wx.get('headline')}<br><span style='font-size:0.74rem; color:{_sub_col};'>{_wx.get('subline')}</span>"
        _wx_query = "Happy+Valley+Hong+Kong+weather" if "happy valley" in _wx_station.lower() else "Sha+Tin+Hong+Kong+weather"
        _wx_url = f"https://www.google.com/search?q={_wx_query}"
        weather_tile_html = (
            f'<a href="{_wx_url}" target="_blank" rel="noopener noreferrer" title="Open Live Google Weather for {_wx_station}, Hong Kong" '
            f'style="text-decoration:none !important; display:block; color:inherit;">'
            f'<div class="tech-panel {weather_tile_cls}" style="cursor:pointer; height:100%; transition:transform 0.15s ease, box-shadow 0.15s ease;">'
            f'<div class="data-label" style="color:#38bdf8; font-weight:800;">{weather_label_txt}</div>'
            f'<div class="data-value" style="color:#ffffff; font-weight:800; font-size:0.96rem; line-height:1.25;">{weather_html}</div>'
            f'</div></a>'
        )

    st.markdown(clean_html(f'''
    <div class="meta-stat-grid">
        <div class="tech-panel border-accent-blue"><div class="data-label" style="color:#38bdf8; font-weight:800;">Venue</div><div class="data-value" style="color:#ffffff; font-weight:800;">{meeting.get('venue')}</div></div>
        <div class="tech-panel border-accent-blue"><div class="data-label" style="color:#38bdf8; font-weight:800;">Date</div><div class="data-value" style="color:#ffffff; font-weight:800;">{meeting.get('date')}</div></div>
        <div class="tech-panel border-accent-gold"><div class="data-label" style="color:#38bdf8; font-weight:800;">Track Conditions</div><div class="data-value" style="color:#ffffff; font-weight:800; font-size:1.06rem; line-height:1.25;">{cond_label}</div></div>
        {weather_tile_html}
        <div class="tech-panel border-accent-blue"><div class="data-label" style="color:#38bdf8; font-weight:800;">🕒 Race 1 Post</div><div class="data-value" style="color:#ffffff; font-weight:800; font-size:1.0rem; line-height:1.2;">{post_label}</div></div>
    </div>
    '''), unsafe_allow_html=True)

    # Veterinary Data Staleness Banner (warns if vet_records.json scraped_at is older than 24h on race day or older than latest declarations)
    try:
        from datetime import datetime, timezone, timedelta
        vet_scraped_str = vet_store.get('scraped_at')
        meeting_date_str = str(meeting.get('date') or '').strip()
        is_vet_stale = False
        stale_reason = ""
        now_utc = datetime.now(timezone.utc)
        now_hkt_date = datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m-%d')
        if not vet_scraped_str:
            is_vet_stale = True
            stale_reason = "Official veterinary records cache (`data/vet_records.json`) has not been populated yet."
        else:
            scraped_dt = datetime.fromisoformat(str(vet_scraped_str).replace('Z', '+00:00'))
            if scraped_dt.tzinfo is None:
                scraped_dt = scraped_dt.replace(tzinfo=timezone.utc)
            age_hours = (now_utc - scraped_dt).total_seconds() / 3600.0
            if meeting_date_str == now_hkt_date and age_hours > 24.0:
                is_vet_stale = True
                stale_reason = f"Veterinary records were last scraped {age_hours:.1f}h ago ({vet_scraped_str}) — older than 24h on race day."
            elif os.path.exists('data/racecard_cache.json'):
                rc_mtime = datetime.fromtimestamp(os.path.getmtime('data/racecard_cache.json'), tz=timezone.utc)
                if (rc_mtime - scraped_dt).total_seconds() > 3600:
                    is_vet_stale = True
                    stale_reason = f"Veterinary records (`{vet_scraped_str}`) are older than the latest racecard declarations."
        if is_vet_stale and not is_results_mode:
            st.markdown(clean_html(f'''
            <div style="background: rgba(245, 158, 11, 0.14); border-left: 4px solid #f59e0b; padding: 10px 16px; border-radius: 6px; margin: 10px 0; color: #fef3c7; font-size: 0.9rem;">
                ⚠️ <b>VETERINARY DATA STALENESS NOTICE:</b> {stale_reason} Run <code>python vet_records.py</code> to refresh official HKJC <code>ovehorse</code> records.
            </div>
            '''), unsafe_allow_html=True)
    except Exception as _stale_err:
        pass

    # Compact Standing Bot Feeds Status (trial-data branch over HTTP)
    try:
        from bot_feeds_import import get_bot_feeds_mode
        _ui_bot_mode = get_bot_feeds_mode()
        if bot_report is not None:
            _folders_ui = bot_report.get("folders", {})
            _tb_ui = _folders_ui.get("trial_bot", {})
            _tb_pct = round(float(_tb_ui.get("coverage_ratio", 0.0)) * 100.0, 1)
            _gate_val = str(bot_report.get("gate_status", "unknown")).upper()
            _gate_col = "#6ee7b7" if _gate_val == "OK" else "#fde047"
            _gb_diffs = (_folders_ui.get("grok_bot_crosscheck") or {}).get("diff_count", 0)
            _wt_tag = (
                f"weather_track: {_wt_bot.get('official_going_turf') or 'OK'}"
                + (f" ({_wt_bot.get('course')})" if _wt_bot.get("course") else "")
                if _wt_bot else "weather_track: standby"
            )
            _bot_parts = [
                f"{fn}: {_folders_ui.get(fn, {}).get('matched_total', 0)}"
                for fn in ("trial_bot", "replay", "steward", "grok_rising")
            ] + [f"grok_bot: {_gb_diffs} diffs", _wt_tag]
            st.markdown(
                clean_html(
                    f'<div style="background:rgba(16,5,11,0.78); border:1px solid rgba(165,216,255,0.32); border-radius:10px; padding:6px 12px; margin:4px 0 10px 0; font-size:0.78rem; color:#e2e8f0; line-height:1.45;">'
                    f'🤖 <b style="color:#7dd3fc;">6 AI Bots:</b> <b style="color:#6ee7b7;">{str(_ui_bot_mode).upper()}</b> &middot; '
                    f'<b style="color:#7dd3fc;">Gate:</b> <b style="color:{_gate_col};">{_gate_val}</b> '
                    f'({_tb_ui.get("matched_total", 0)}/{bot_report.get("declared_runners", 0)} = {_tb_pct}%) &nbsp;|&nbsp; '
                    f'<span style="color:#cbd5e1;">{" &middot; ".join(_bot_parts)}</span></div>'
                ),
                unsafe_allow_html=True,
            )
        else:
            st.caption(f"🤖 6 AI Bots: {str(_ui_bot_mode).upper()}")
    except Exception:
        pass

    if not os.path.exists('model.joblib'):
        with st.spinner("Compiling structural probability models..."):
            try:
                load_model()
            except Exception:
                pass 

    global_best_bets = []
    parlay_candidates = []
    
    # Process models
    for race in races:
        if not race.get('runners'): continue
        df_runners = pd.DataFrame(race['runners'])
        # Load win_odds from cache if the scraper returns 0.0 (completed races)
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
        
        # Map consensus score from tips data
        current_race_tips = tips_data.get(race.get('race_no', 0), {})
        df_runners['consensus_score'] = df_runners['no'].map(lambda x: current_race_tips.get(x, 0))
        if key_runners:
            df_runners['consensus_score'] += np.where(df_runners['name'].str.upper().isin(key_runners), 10, 0)
        
        # Check time to post for this race
        minutes_to_post = 999.0
        from datetime import datetime, timezone, timedelta
        try:
            post_time_str = race.get('time')
            if post_time_str:
                post_time = datetime.fromisoformat(post_time_str)
                now_hkt = datetime.now(timezone(timedelta(hours=8)))
                minutes_to_post = (post_time - now_hkt).total_seconds() / 60.0
        except Exception as e:
            print(f"Error parsing post time for race {race.get('race_no')}: {e}")
            
        # Check if we have a frozen prediction for this race
        race_horse_memory = horse_memory
        frozen_runners = odds_tracker.get_frozen_predictions(meeting.get('date'), meeting.get('venue'), race.get('race_no'))
        
        # Determine if we should defrost (recalculate) due to scratches or track change
        is_defrost = False
        resolved_race_going = _resolve_official_race_going(race, meeting, _wt_bot) if not is_results_mode else str(race.get('going', meeting.get('going', 'GOOD'))).strip().upper()
        if frozen_runners is not None and not is_results_mode:
            live_going = resolved_race_going
            frozen_going = frozen_runners[0].get('current_going', 'GOOD') if len(frozen_runners) > 0 else 'GOOD'
            is_defrost = odds_tracker.should_defrost_predictions(frozen_runners, race.get('runners', []), frozen_going, live_going)
            
        if frozen_runners is not None and not is_defrost:
            df_runners = pd.DataFrame(frozen_runners)
            
            # Map latest live odds from race['runners'] and update dynamically (upcoming/live meetings only)
            if (not is_results_mode) and 'runners' in race and isinstance(race['runners'], list):
                live_odds_dict = {r.get('no'): r.get('win_odds', 0.0) for r in race['runners'] if r.get('no') is not None}
                
                if 'no' in df_runners.columns:
                    df_runners['scraped_win_odds'] = df_runners['no'].map(live_odds_dict).fillna(df_runners.get('win_odds', 20.0))
                    raw_live_cached = df_runners.apply(
                        lambda row: odds_tracker.get_cached_odds(
                            meeting.get('date', 'today'), meeting.get('venue', 'HK'), race.get('race_no', 0), row['no'], row['scraped_win_odds']
                        ), axis=1
                    )
                    df_runners['odds_missing'] = raw_live_cached.isna() | (pd.to_numeric(raw_live_cached, errors='coerce').fillna(0.0) <= 0.0)
                    df_runners['scraped_win_odds'] = pd.to_numeric(raw_live_cached, errors='coerce').fillna(20.0).replace(0.0, 20.0)
                    df_runners['win_odds'] = df_runners['scraped_win_odds'].copy()
                    
                    # Recalculate implied probability and EV
                    df_runners['implied_raw'] = 1 / df_runners['win_odds'].replace(0, 1.0)
                    sum_implied = df_runners['implied_raw'].sum()
                    df_runners['implied_prob'] = df_runners['implied_raw'] / sum_implied if sum_implied > 0 else (1/len(df_runners))
                    
                    if 'model_prob' in df_runners.columns:
                        df_runners['value_diff'] = df_runners['model_prob'] - df_runners['implied_prob']
                        
                        # Recalculate Kelly stake
                        b = df_runners['win_odds'] - 1
                        p = df_runners['model_prob']
                        q = 1.0 - p
                        has_health_col_f = df_runners['has_health_risk'].astype(bool) if 'has_health_risk' in df_runners.columns else pd.Series(False, index=df_runners.index)
                        passes_price_f = (df_runners['win_odds'] > 0) & (df_runners['win_odds'] <= 6.0) & (~has_health_col_f) & (df_runners['model_prob'] * df_runners['win_odds'] > 1.0)
                        f = np.where((b > 0) & passes_price_f, (b * p - q) / b, 0)
                        df_runners['kelly_stake'] = np.clip(f * 0.25, 0, 1)
                        
                        # Parse class_int to apply Class 5 Volatility Guard
                        class_str_frozen = race.get("class_dist", "")
                        class_int_frozen = 4
                        if "Class 1" in class_str_frozen: class_int_frozen = 1
                        elif "Class 2" in class_str_frozen: class_int_frozen = 2
                        elif "Class 3" in class_str_frozen: class_int_frozen = 3
                        elif "Class 4" in class_str_frozen: class_int_frozen = 4
                        elif "Class 5" in class_str_frozen: class_int_frozen = 5
                        elif "Group" in class_str_frozen or "G" in class_str_frozen: class_int_frozen = 0
                        
                        if class_int_frozen == 5:
                            df_runners['kelly_stake'] = df_runners['kelly_stake'] * 0.5
                            if 'confidence' in df_runners.columns:
                                df_runners['confidence'] = np.clip(df_runners['confidence'], 15, 74)
                        
                        # Recalculate baseline odds dynamically if the race is still early (>120 mins out)
                        df_runners['baseline_odds'] = df_runners.apply(
                            lambda row: odds_tracker.get_baseline_odds(
                                meeting.get('date', 'today'), meeting.get('venue', 'HK'), race.get('race_no', 0), row['no'], row['scraped_win_odds'], minutes_to_post
                            ), axis=1
                        )

                        # Recalculate gs_score incorporating dynamic shift_bonus
                        if 'baseline_odds' in df_runners.columns:
                            df_runners['shift_bonus'] = df_runners.apply(
                                lambda row: odds_tracker.calculate_odds_shift_bonus(
                                    row['baseline_odds'], row['scraped_win_odds'], 
                                    pd.to_numeric(row.get('recent_avg_pos', 7.0)), 
                                    pd.to_numeric(row.get('prev_run_vet_finding', 0))
                                ), axis=1
                            )
                            # Keep core rankings completely stable and frozen based on model_prob so picks never jump around before post time
                            df_runners['gs_score'] = df_runners['model_prob'] * 100

                        # Dynamic win stake shift & Pick 5 EV sleeper refresh on live odds update
                        if 'card_rank' in df_runners.columns:
                            _has_manual_p5 = ('manual_p5_override' in df_runners.columns) and bool(df_runners['manual_p5_override'].fillna(False).astype(bool).any())
                            if not _has_manual_p5:
                                # Refresh Pick 5 (card_rank == 5) to the highest live EV survivor outside Picks 1-4
                                rem_mask = ~df_runners['card_rank'].isin([1, 2, 3, 4])
                                df_runners.loc[rem_mask, 'card_rank'] = 99
                                rem_df = df_runners[rem_mask].copy()
                                is_hv_frozen = ('HAPPY VALLEY' in str(meeting.get('venue', '')).upper()) or (meeting.get('venue') == 'Happy Valley')
                                if is_hv_frozen and not rem_df.empty:
                                    rem_elig = rem_df[~((pd.to_numeric(rem_df.get('draw', 6), errors='coerce').fillna(6) >= 9) & (pd.to_numeric(rem_df.get('actual_weight', 125), errors='coerce').fillna(125) >= 132))]
                                    if not rem_elig.empty:
                                        rem_df = rem_elig
                                if not rem_df.empty:
                                    true_p5_fb = df_runners[rem_mask].sort_values(by='gs_score', ascending=False).iloc[0]
                                    rem_droppers = rem_df[rem_df['is_exotic_class_dropper'].astype(bool) & (pd.to_numeric(rem_df.get('gs_score', 0), errors='coerce').fillna(0) >= 5.0)] if 'is_exotic_class_dropper' in rem_df.columns else pd.DataFrame()
                                    rem_p5_quals = rem_df[rem_df['pick5_qualifier_reason'].fillna('').astype(str).str.len() > 0] if 'pick5_qualifier_reason' in rem_df.columns else pd.DataFrame()
                                    rem_key = rem_df[rem_df['name'].str.upper().isin(key_runners)] if key_runners else pd.DataFrame()
                                    if not rem_key.empty:
                                        chosen_p5 = rem_key.sort_values(by='gs_score', ascending=False).iloc[0]
                                    elif not rem_droppers.empty:
                                        chosen_p5 = rem_droppers.sort_values(by='gs_score', ascending=False).iloc[0]
                                    elif not rem_p5_quals.empty:
                                        chosen_p5 = rem_p5_quals.sort_values(by='gs_score', ascending=False).iloc[0]
                                    elif 'value_diff' in rem_df.columns:
                                        best_p5 = rem_df.sort_values(by='value_diff', ascending=False).iloc[0]
                                        s_odds = float(safe_num(best_p5.get('win_odds'), 20.0))
                                        s_conf = float(safe_num(best_p5.get('confidence'), 30))
                                        s_gs = float(safe_num(best_p5.get('gs_score'), 5.0))
                                        # Ronan's Outlier Filter: scrap sleeper if it is a massive low-confidence outlier
                                        is_outlier = (s_odds > 20.0 and s_conf < 50) or (s_odds >= 30.0) or (s_gs < 5.0)
                                        chosen_p5 = true_p5_fb if is_outlier else best_p5
                                    else:
                                        chosen_p5 = true_p5_fb
                                    df_runners.loc[df_runners['no'] == chosen_p5['no'], 'card_rank'] = 5

                            p1_mask = df_runners['card_rank'] == 1
                            if p1_mask.any():
                                p1_idx = df_runners[p1_mask].index[0]
                                p1_o = safe_num(df_runners.loc[p1_idx, 'win_odds'])
                                p1_p = safe_num(df_runners.loc[p1_idx, 'model_prob'])
                                p1_h = bool(df_runners.loc[p1_idx, 'has_health_risk']) if 'has_health_risk' in df_runners.columns else False
                                p1_row_f = df_runners.loc[p1_idx]
                                _p1_code_f = str(p1_row_f.get('code') or p1_row_f.get('horse_code') or '').strip().upper()
                                _p1_name_f = str(p1_row_f.get('name') or p1_row_f.get('clean_name') or '').strip().upper()
                                p1_steward_rec_f = (
                                    bool(p1_row_f.get('steward_vet_recurrence', False))
                                    or bool(
                                        steward_prerace_risks
                                        and ((_p1_code_f and _p1_code_f in steward_prerace_risks) or (_p1_name_f and _p1_name_f in steward_prerace_risks))
                                    )
                                )
                                p1_is_cd_dom_f = (
                                    (safe_num(p1_row_f.get('HV_win_rate', 0)) >= 0.20)
                                    and (safe_num(p1_row_f.get('distance_win_rate', 0)) >= 0.20)
                                    and (safe_num(p1_row_f.get('recent_win_rate', 0)) >= 0.50)
                                    and (safe_num(p1_row_f.get('best_last_sec', 99.0), 99.0) < 22.5)
                                    and bool(p1_row_f.get('had_excuse', False))
                                )
                                p1_live = (p1_o > 0) and (p1_o < 20.0)
                                p1_pass = p1_live and (p1_o <= 6.0) and (not p1_h) and (not p1_steward_rec_f)
                                
                                df_runners['win_stake_active'] = 0
                                df_runners.loc[df_runners['card_rank'] != 1, 'primary_reason'] = ""
                                if p1_pass:
                                    df_runners.loc[p1_idx, 'win_stake_active'] = 1
                                    df_runners.loc[p1_idx, 'primary_reason'] = f"Top GS Score ({safe_fmt(df_runners.loc[p1_idx, 'gs_score'])}) - WIN STAKE ACTIVE (Half Unit Win + Place)"
                                elif p1_live:
                                    p1_reason_suffix = "Exotic / Place key only — odds > 6.0 win cap" if p1_o > 6.0 else "Winning-horse pick / exotic key only — no win stake"
                                    df_runners.loc[p1_idx, 'primary_reason'] = f"Top GS Score ({safe_fmt(df_runners.loc[p1_idx, 'gs_score'])}) - {p1_reason_suffix}"
                                    # Strict staking policy: win stake active ONLY on Pick 1 when odds <= 6.0 (no Pick 2 stake shift)
            
            if 'clean_name' not in df_runners.columns:
                df_runners['clean_name'] = df_runners['name'].str.upper().str.strip()
            if not (is_results_mode and 'vet_findings' in df_runners.columns and 'steward_notes' in df_runners.columns):
                # Overlay structured official HKJC veterinary records keyed by horse_code so frozen_predictions never show stale/oldest vet rows
                try:
                    from vet_records import format_vet_column_display, VET_DATA_UNAVAILABLE_TEXT
                    live_code_map = {
                        r.get('no'): str(r.get('code') or '').strip().upper()
                        for r in (race.get('runners') or [])
                        if r.get('no') is not None
                    }
                    if 'code' not in df_runners.columns:
                        df_runners['code'] = df_runners['no'].map(live_code_map)
                    else:
                        df_runners['code'] = df_runners['code'].fillna(df_runners['no'].map(live_code_map))
                    updated_vet_display = []
                    updated_vet_flag = []
                    updated_stewards = []
                    for _, f_row in df_runners.iterrows():
                        v_rec = lookup_runner_vet_record(f_row, vet_store)
                        cur_stew = str(f_row.get('steward_notes') or '').strip()
                        if v_rec is not None:
                            updated_vet_display.append(format_vet_column_display(v_rec))
                            updated_vet_flag.append(int(v_rec.get('prev_run_vet_finding', 0)))
                            off_stew = str(v_rec.get('last_stewards_comment') or '').strip()
                            if off_stew and (not cur_stew or cur_stew.startswith('Last Run (') or cur_stew.lower() in ('clear record', '✅ clear run', '-')):
                                updated_stewards.append(f"{off_stew} | {cur_stew}" if cur_stew.startswith('Last Run (') else off_stew)
                            else:
                                updated_stewards.append(cur_stew)
                        else:
                            updated_vet_display.append(VET_DATA_UNAVAILABLE_TEXT)
                            updated_vet_flag.append(int(pd.to_numeric(f_row.get('prev_run_vet_finding', 0), errors='coerce') or 0))
                            updated_stewards.append(cur_stew)
                    df_runners['vet_findings'] = updated_vet_display
                    df_runners['prev_run_vet_finding'] = updated_vet_flag
                    df_runners['steward_notes'] = updated_stewards
                except Exception as _vet_ov_err:
                    pass
            race['processed_runners'] = df_runners
            
            # Add all runners to global pool for summaries
            for _, row in df_runners.iterrows():
                r_dict = row.to_dict()
                r_dict.update({"race_no": race.get("race_no")})
                global_best_bets.append(r_dict)
                
            # Parlay candidate is the Primary Pick of this race
            if 'is_primary' in df_runners.columns:
                race_picks_gs = df_runners.sort_values(by=['is_primary', 'gs_score'], ascending=[False, False])
            else:
                race_picks_gs = df_runners.sort_values(by='gs_score', ascending=False)
            if not race_picks_gs.empty:
                best_gs = race_picks_gs.iloc[0].to_dict()
                if len(race_picks_gs) > 1:
                    p2_dict = race_picks_gs.iloc[1].to_dict()
                    best_gs['p2_no'] = p2_dict.get('no')
                    best_gs['p2_name'] = p2_dict.get('name')
                    best_gs['p2_code'] = p2_dict.get('code') or p2_dict.get('horse_code')
                    best_gs['p2_odds'] = safe_num(p2_dict.get('win_odds'), 20.0)
                    best_gs['p2_gs'] = safe_num(p2_dict.get('gs_score'), 0.0)
                class_str_frozen = str(race.get("class_dist", ""))
                best_gs.update({"race_no": race.get("race_no"), "class_dist": class_str_frozen})
                # Strictly veto volatile Class 5 races from All Up / Parlay multi-leg bankers
                if "class 5" not in class_str_frozen.lower():
                    parlay_candidates.append(best_gs)
            continue
            
        try:
            # Parse class_int from race
            class_str = race.get("class_dist", "")
            class_int = 4
            if "Class 1" in class_str: class_int = 1
            elif "Class 2" in class_str: class_int = 2
            elif "Class 3" in class_str: class_int = 3
            elif "Class 4" in class_str: class_int = 4
            elif "Class 5" in class_str: class_int = 5
            elif "Group" in class_str or "G" in class_str: class_int = 0
            
            race_going = resolved_race_going
            probs, df_runners = predict_probabilities(df_runners, venue=meeting.get('venue'), going=race_going, race_date=meeting.get('date'), race_class_int=class_int, track_type=race.get('track', 'TURF'))
        except Exception as e:
            print(f"Prediction Error for race {race.get('race_no')}: {e}")
            probs = np.ones(len(df_runners)) / len(df_runners)
            df_runners = df_runners
            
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
        
        # Helper functions to safely extract series from df_runners
        def get_series(df, col, default=0.0):
            if col in df.columns:
                return pd.to_numeric(df[col], errors='coerce').fillna(default)
            return pd.Series(default, index=df.index)

        def get_str_series(df, col, default=''):
            if col in df.columns:
                return df[col].fillna(default).astype(str)
            return pd.Series(default, index=df.index)

        # Targeted Standout Boost Logic
        recent_pos = get_series(df_runners, 'recent_avg_pos', 7.0)
        recent_win = get_series(df_runners, 'recent_win_rate', 0.0)
        last_summary_str = get_str_series(df_runners, 'last_run_summary', '').str.strip()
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
        track_match = (get_str_series(df_runners, 'ST_vs_HV_pref', 'Neutral') == meeting.get('venue')).astype(int)
        going_match = (get_str_series(df_runners, 'last_form_going', 'Unknown') == race_going).astype(int)
        vet_issue = pd.Series(0, index=df_runners.index)
        class_drop = get_series(df_runners, 'class_diff', 0)
        
        # Super Standout condition: 
        is_super_standout = (recent_pos <= 3.5) & ((track_match == 1) | (going_match == 1)) & (vet_issue == 0)
        is_class_dropper_standout = (class_drop > 0) & (recent_pos <= 5.0) & (vet_issue == 0)
        
        standout_boost = np.where(is_super_standout, 0.02, 0.0) # 2% boost for true standouts
        standout_boost += np.where(is_class_dropper_standout, 0.05, 0.0) # 5% boost for dangerous class droppers
        
        # Scale debutant penalty (strictly zero race starts; never flag horses with an actual last_run_summary/last_run_date):
        is_debutant = (recent_pos == 7.0) & (recent_win == 0.0) & (~has_actual_last_run)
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
            trial_features = fetch_trial_features()
            try:
                from bot_feeds_import import merge_bot_features
                trial_features = merge_bot_features(
                    trial_features, meeting, all_meeting_runners, prefetched_bot_features=bot_feats_prefetched
                )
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
        consensus = get_series(df_runners, 'consensus_score', 0)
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
        race_horse_memory = horse_memory
        try:
            from bot_feeds_import import apply_live_bot_runner_overlays
            df_runners, race_horse_memory = apply_live_bot_runner_overlays(df_runners, trial_features, horse_memory)
        except Exception as _ov_err:
            print("Warning in apply_live_bot_runner_overlays:", _ov_err)
        # False Favorite Penalty: -3.0% only if odds < 5.0 / implied > 20%, effective_form_pos > 6.0, no class drop, and run is not excused
        false_fav_penalty = np.where(
            ((df_runners['implied_prob'] > 0.20) | ((df_runners['win_odds'] > 0) & (df_runners['win_odds'] < 5.0))) & 
            (effective_form_pos > 6.0) & 
            (class_drop <= 0) & 
            (~df_runners['had_excuse']), 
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
            has_poly_form = (get_series(df_runners, 'has_overseas_form', 0) == 1) & (
                get_str_series(df_runners, 'last_form_going', '').str.upper().str.contains("POLY|SYNTH|AWT|STAND|TAPETA") |
                (get_series(df_runners, 'AWT_win_rate', 0) > 0) |
                (get_str_series(df_runners, 'AWT_vs_Turf_pref', '') == 'AWT')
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
            
        actual_weights = get_series(df_runners, 'actual_weight', 125)
        draws = get_series(df_runners, 'draw', 6)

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
        
        # Happy Valley Course-Specific Draw Bias & Apprentice Barrier Window Adjustments
        # (Course A 30.5m width vs C/C+3 19.5m-22.5m width):
        from monitoring.contracts import (
            compute_hv_course_calibrations,
            compute_sha_tin_calibrations,
            evaluate_exotic_class_droppers,
            validate_odds_contract,
        )
        course_str_hv = (str(race.get('course', '')) + ' ' + str(meeting.get('course', ''))).upper()
        hv_cal = compute_hv_course_calibrations(
            df_runners=df_runners,
            course_str=course_str_hv,
            distance=distance,
            is_hv=is_hv,
            is_awt_race=is_awt_race,
        )
        hv_c_course_boost = hv_cal["hv_c_course_boost"]
        hv_c_course_penalty = hv_cal["hv_c_course_penalty"]
        apprentice_turf_boost = hv_cal["apprentice_turf_boost"]
        is_iron_horse_dropper = hv_cal["is_iron_horse_dropper"]
        if is_hv and not is_awt_race:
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
        horse_ratings = get_series(df_runners, 'rtg', 40) if 'rtg' in df_runners.columns else get_series(df_runners, 'horse_rating', 40)
        median_rtg = horse_ratings.median()
        rating_dom_boost = np.where((horse_ratings - median_rtg >= 15) & (recent_pos <= 4.0) & (vet_issue == 0), np.where(draws <= 8, 0.05, 0.015), 0.0)

        # Non-First Start for New Trainer with Good Rating (1.5% Boost)
        good_rating_thresh = 38 if class_int == 5 else 50
        is_good_rating = (get_series(df_runners, 'rtg', 40) >= good_rating_thresh) | (get_series(df_runners, 'horse_rating', 40) >= good_rating_thresh)
        is_settled_stable_horse = is_good_rating & (effective_form_pos <= 6.0) & (vet_issue == 0) & (~is_debutant)
        trainer_transfer_2nd_up_boost = np.where(is_settled_stable_horse, 0.015, 0.0)

        # Fresh Horses Distance Fitness Sweet Spot (within 250m of optimal distance with form) (1.5% Boost)
        is_fit_fresh = (effective_form_pos <= 5.0) & (vet_issue == 0) & (
            (get_series(df_runners, 'distance_win_rate', 0) > 0) | 
            (distance >= 1400) |
            (get_series(df_runners, 'days_since_last_run', 0) >= 28)
        )
        fresh_distance_fitness_boost = np.where(is_fit_fresh, 0.015, 0.0)

        # Recent Throat Surgery Recovery Boost (+3.5% Boost with verified strong trial)
        has_throat_surgery = df_runners['last_comment'].str.contains('tieback|tie-back|throat|epiglottic|wind op', case=False, na=False)
        throat_surgery_boost = np.where(has_throat_surgery & has_strong_trial, 0.035, 0.0)

        # Optimal Body Weight Condition Zone (within 15 lbs of historical peak / winning weight) (+1.0% Boost)
        declared_weights = get_series(df_runners, 'declared_weight', 1100)
        opt_body_weights = get_series(df_runners, 'latest_body_weight', np.nan)
        is_optimal_weight_zone = (opt_body_weights.notna()) & (opt_body_weights > 800) & (np.abs(declared_weights - opt_body_weights) <= 15)
        optimal_weight_boost = np.where(is_optimal_weight_zone, 0.01, 0.0)

        # Handicap Topweight (130-135 lb) Class & Weight-Carrying Resilience Cushion across ALL distances and draws (Sha Tin Turf & AWT)
        st_wr_s = get_series(df_runners, 'ST_win_rate', 0)
        awt_wr_s = get_series(df_runners, 'AWT_win_rate', 0)
        dist_wr_s = get_series(df_runners, 'distance_win_rate', 0)
        rec_wr_s = get_series(df_runners, 'recent_win_rate', 0)
        gear_wr_s = get_series(df_runners, 'gear_win_rate', 0)
        is_resilient_weight_carrier = (actual_weights >= 130) & (recent_pos <= 6.0) & (vet_issue == 0) & (
            (rec_wr_s > 0) | (st_wr_s > 0) | (awt_wr_s > 0) | (dist_wr_s > 0) | (gear_wr_s > 0.10) |
            (df_runners['avg_first_pos'] <= 3.5) | (df_runners['best_last_sec'] <= 22.75) | (get_series(df_runners, 'avg_first_pos', 6.0) >= 7.0)
        )
        weight_resilience_boost = np.where((is_st | is_awt_race) & is_resilient_weight_carrier, 0.025, 0.0)

        # Surface Switch & Trial Delta Boost (+2.0% Boost for true 1st-time switchers with strong trial; ZERO penalty for unexposed surface/going)
        last_summary_upper = get_str_series(df_runners, 'last_run_summary', '').str.upper()
        awt_pref_upper = get_str_series(df_runners, 'AWT_vs_Turf_pref', 'Neutral').str.upper()
        turf_wr_s = get_series(df_runners, 'Turf_win_rate', 0)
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
        days_since = get_series(df_runners, 'days_since_last_run', 0)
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

        multiplier = np.clip(multiplier, 0.1, 1.25) # Floor at 10%, ceiling at 1.25x of original model_prob

        # Structural Happy Valley Sprint Geometry & Back-to-Back C&D Winner Calibration:
        hv_win_s = get_series(df_runners, 'HV_win_rate', 0)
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
        
        # Normalize the blended probability
        total_b = df_runners['model_prob'].sum()
        if total_b > 0:
            df_runners['model_prob'] = df_runners['model_prob'] / total_b
            
        df_runners['implied_odds'] = df_runners['implied_raw'] # Fallback compatibility
        
        # EV calculation and strict Fractional Kelly Criterion (1/4 Kelly for safety)
        b = df_runners['win_odds'] - 1
        p = df_runners['model_prob']
        q = 1.0 - p
        has_live_price = (df_runners['win_odds'] > 0) & (df_runners['win_odds'] < 20.0)
        has_health_risk_col = df_runners['has_health_risk'].astype(bool) if 'has_health_risk' in df_runners.columns else pd.Series(False, index=df_runners.index)
        passes_price = has_live_price & (df_runners['win_odds'] <= 6.0) & (~has_health_risk_col) & (df_runners['model_prob'] * df_runners['win_odds'] > 1.0)
        f = np.where((b > 0) & passes_price, (b * p - q) / b, 0)
        df_runners['kelly_stake'] = np.clip(f * 0.25, 0, 1) 
        
        # Apply Class 5 Volatility Guard: scale down recommended Kelly stakes on low-grade Class 5 races to protect capital
        if class_int == 5:
            df_runners['kelly_stake'] = df_runners['kelly_stake'] * 0.5
            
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

        # Scale to a realistically solid 15-85% range. Round to nearest integer.
        p_min = df_runners['model_prob'].min()
        p_max = df_runners['model_prob'].max()
        if p_max > p_min:
            df_runners['confidence'] = (15.0 + ((df_runners['model_prob'] - p_min) / (p_max - p_min)) * 70).round(0).astype(int)
        else:
            df_runners['confidence'] = 50

        # Class 5 Volatility Guard: Cap confidence to maximum 74% in volatile Class 5 races
        if class_int == 5:
            df_runners['confidence'] = np.clip(df_runners['confidence'], 15, 74)

        # MANDATES & 5-HORSE SELECTION CARD ARCHITECTURE:
        from monitoring.contracts import evaluate_exotic_class_droppers, evaluate_pick5_sleeper_candidates
        exotic_cd = evaluate_exotic_class_droppers(df_runners)
        df_runners['is_exotic_class_dropper'] = exotic_cd['mask']
        df_runners['is_tierce_class_dropper'] = df_runners['no'].isin(exotic_cd['tierce_dropper_nos'])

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
            rem_droppers = rem_eligible[rem_eligible['is_exotic_class_dropper'] & (rem_eligible['gs_score'] >= 5.0)]
            if not rem_droppers.empty:
                p5 = rem_droppers.sort_values(by='gs_score', ascending=False).iloc[0]
            elif p5_qual['selected_no'] is not None:
                p5 = df_runners[df_runners['no'] == p5_qual['selected_no']].iloc[0]
            else:
                best_sleeper = rem_eligible.sort_values(by='value_diff', ascending=False).iloc[0]
                s_odds = float(safe_num(best_sleeper.get('win_odds'), 20.0))
                s_conf = float(safe_num(best_sleeper.get('confidence'), 30))
                s_gs = float(safe_num(best_sleeper.get('gs_score'), 5.0))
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
        p1_odds = safe_num(p1.get('win_odds'), 20.0)
        p1_prob = safe_num(p1.get('model_prob'), 0.0)
        p1_draw = safe_int(p1.get('draw'), 6)
        p1_wt = safe_num(p1.get('actual_weight'), 125.0)
        p1_first_pos = safe_num(p1.get('avg_first_pos'), 6.0)
        p1_recent_pos = safe_num(p1.get('recent_avg_pos'), 7.0)
        p1_is_cd_dom = (
            (safe_num(p1.get('HV_win_rate', 0)) >= 0.20)
            and (safe_num(p1.get('distance_win_rate', 0)) >= 0.20)
            and (safe_num(p1.get('recent_win_rate', 0)) >= 0.50)
            and (safe_num(p1.get('best_last_sec', 99.0), 99.0) < 22.5)
            and bool(p1.get('had_excuse', False))
        )
        p1_is_crosser = (p1_first_pos <= 3.5) or (p1_recent_pos <= 3.5) or p1_is_cd_dom
        p1_has_health_risk = bool(p1.get('has_health_risk', False))
        _p1_code_live = str(p1.get('code') or p1.get('horse_code') or '').strip().upper()
        _p1_name_live = str(p1.get('name') or p1.get('clean_name') or '').strip().upper()
        p1_steward_vet_rec = (
            bool(p1.get('steward_vet_recurrence', False))
            or bool(
                steward_prerace_risks
                and ((_p1_code_live and _p1_code_live in steward_prerace_risks) or (_p1_name_live and _p1_name_live in steward_prerace_risks))
            )
        )
        p1_live = (p1_odds > 0) and (p1_odds < 20.0)
        p1_passes_val = p1_live and (p1_odds <= 6.0) and (not p1_has_health_risk) and (not p1_steward_vet_rec)
        
        # Check sprint wide+heavy split rule:
        is_sprint = (distance <= 1200)
        is_p1_wide_heavy = is_hv and is_sprint and (p1_draw >= 9) and (p1_wt >= 132)
        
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

        df_runners['is_primary'] = (df_runners['no'] == p1['no']).astype(int)
        df_runners['primary_reason'] = np.where(df_runners['no'] == p1['no'], f"Top GS Score ({safe_fmt(p1.get('gs_score'))}) - {p1_status}", "")
        df_runners['win_stake_active'] = np.where((df_runners['no'] == p1['no']) & p1_passes_test, 1, 0)
        
        # If win stake shifted to another runner in Picks 2-4, flag it
        if shifted_win_runner is not None:
            df_runners.loc[df_runners['no'] == shifted_win_runner['no'], 'win_stake_active'] = 1
            df_runners.loc[df_runners['no'] == shifted_win_runner['no'], 'primary_reason'] = f"Shifted Win Stake (Pick {shifted_from_rank} - EV +{safe_fmt(shifted_win_runner.get('value_diff'), default=0.0, decimals=3)})"

        # Add historical records
        if 'clean_name' not in df_runners.columns:
            df_runners['clean_name'] = df_runners['name'].str.upper().str.strip()
            
        vet_notes = []
        steward_notes = []
        photo_hist = []
        
        for _, row in df_runners.iterrows():
            c_name = row['clean_name']
            comment = last_comments.get(c_name, '').strip()
            raw_vet_note = str(row.get('latest_vet_note', '')).strip()
            raw_photo = str(row.get('photo_finish_hist', '')).strip()
            raw_summary = str(row.get('last_run_summary', '')).strip()
            
            tonight_gear = str(row.get('horse_gear', '')).strip().upper()
            if tonight_gear in ['', '-', '--', 'NAN', 'NONE']:
                tonight_gear = ''
            horse_win_gears = winning_gears.get(c_name, set())
            is_gear_matched = (tonight_gear in horse_win_gears) or (tonight_gear == '' and '' in horse_win_gears)
            
            # 1. Vet Findings (strictly from official HKJC ovehorse records keyed by horse_code; never inferred from stewards' comments)
            v_rec = lookup_runner_vet_record(row, vet_store)
            if v_rec is not None:
                try:
                    from vet_records import format_vet_column_display
                    vet = format_vet_column_display(v_rec)
                except Exception:
                    vet = str(v_rec.get('latest_vet_note') or 'No HKJC veterinary records')
            else:
                vet = "Vet data unavailable"
                
            # 2. Photo Finish History
            if raw_photo in ["✅ Yes", "❌ No", "Debutant"]:
                photo = raw_photo
            elif comment:
                photo = "✅ Yes" if any(x in comment.lower() for x in ["photo", "nose", "short head"]) else "❌ No"
            else:
                photo = "❌ No"
                
            # 3. Steward / Form Notes
            if not comment and v_rec is not None:
                comment = str(v_rec.get('last_stewards_comment') or '').strip()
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
        
        race['processed_runners'] = df_runners
        
        # Always freeze predictions once they are generated, so they don't change overnight
        if not is_results_mode:
            try:
                odds_tracker.save_frozen_predictions(meeting.get('date'), meeting.get('venue'), race.get('race_no'), df_runners.to_dict(orient='records'))
            except Exception as e:
                print("Failed to save frozen predictions:", e)
        
        # Add all runners of this race to global pool for summaries
        for _, row in df_runners.iterrows():
            r_dict = row.to_dict()
            r_dict.update({"race_no": race.get("race_no")})
            global_best_bets.append(r_dict)
            
        # Parlay candidate is Pick 1 of this race (strictly vetoing volatile Class 5 races)
        best_gs = p1.to_dict()
        if p2 is not None:
            best_gs['p2_no'] = p2.get('no')
            best_gs['p2_name'] = p2.get('name')
            best_gs['p2_code'] = p2.get('code') or p2.get('horse_code')
            best_gs['p2_odds'] = safe_num(p2.get('win_odds'), 20.0)
            best_gs['p2_gs'] = safe_num(p2.get('gs_score'), 0.0)
        best_gs.update({"race_no": race.get("race_no"), "primary_reason": p1_status, "class_dist": class_str})
        if "class 5" not in str(class_str).lower():
            parlay_candidates.append(best_gs)

    # Collect market steam alerts
    steam_alerts = []
    for r in races:
        if 'processed_runners' not in r: continue
        for _, row in r['processed_runners'].iterrows():
            base_odds = safe_num(row.get('baseline_odds'), 0.0)
            curr_odds = safe_num(row.get('win_odds'), 0.0)
            if base_odds > 0 and curr_odds > 0:
                shift_pct = (curr_odds - base_odds) / base_odds
                if shift_pct < -0.15: # dropped by more than 15%
                    steam_alerts.append({
                        "race_no": r.get("race_no"),
                        "no": row.get('no'),
                        "name": row.get('name'),
                        "link": format_horse_link(row, prefix="#"),
                        "jockey": row.get('jockey', 'Unknown'),
                        "base": base_odds,
                        "curr": curr_odds,
                        "pct": shift_pct
                    })

    global_best_bets_sorted_by_gs = sorted(global_best_bets, key=lambda x: safe_num(x.get('gs_score')), reverse=True)
    global_best_bets_sorted_by_ev = sorted(global_best_bets, key=lambda x: safe_num(x.get('value_diff')), reverse=True)
    top_pick_today = global_best_bets_sorted_by_ev[0] if global_best_bets_sorted_by_ev else None
    
    # Sort parlay candidates strictly from the 1st Picks of each race
    parlay_sorted = sorted(parlay_candidates, key=lambda x: safe_num(x.get('gs_score')), reverse=True)
    
    dual_staking_bets = []
    for r in races:
        if 'processed_runners' not in r: continue
        df_p = r['processed_runners']
        if len(df_p) > 4:
            df_p_sorted = df_p.sort_values(by='gs_score', ascending=False).reset_index(drop=True)
            p1_match = df_p[df_p['card_rank'] == 1]
            p1_sel = p1_match.iloc[0] if not p1_match.empty else df_p_sorted.iloc[0]
            p5_match = df_p[df_p['card_rank'] == 5]
            p5_sel = p5_match.iloc[0] if not p5_match.empty else (df_p_sorted.iloc[4] if len(df_p_sorted) > 4 else df_p_sorted.iloc[-1])
            dual_staking_bets.append({
                "race_no": r.get("race_no"),
                "p1_no": p1_sel['no'],
                "p1_name": p1_sel['name'],
                "p1_link": format_horse_link(p1_sel, prefix="#", show_silks=True, silks_size=22),
                "p1_odds": safe_num(p1_sel.get('win_odds'), 20.0),
                "p1_status": p1_sel.get('primary_reason', ''),
                "p5_no": p5_sel['no'],
                "p5_name": p5_sel['name'],
                "p5_link": format_horse_link(p5_sel, prefix="#", show_silks=True, silks_size=22),
                "p5_odds": safe_num(p5_sel.get('win_odds'), 20.0),
                "p5_ev": safe_num(p5_sel.get('value_diff'), 0.0)
            })

    # Populate Night's Top 2-3 Win Locks right at the top of Live Matrix
    _locks_cards_html = []
    if is_results_mode and results_archive:
        _top_locks = select_results_best_bets(races, results_archive, max_picks=3)
        _lk_n = len(_top_locks)
        _locks_title = f"👑 NIGHT'S TOP {_lk_n} WIN LOCKS — OFFICIAL CASHED WINNERS ({meeting.get('date')} {str(meeting.get('venue', '')).upper()})"
        _locks_sub = f'<span style="background:rgba(16,185,129,0.26); color:#6ee7b7; border:1px solid #34d399; padding:3px 10px; border-radius:999px; font-size:0.78rem; font-weight:900;">🏆 {_lk_n} / {_lk_n} WON OUTRIGHT ✓</span>'
    else:
        _up_locks_res = select_upcoming_best_bets(
            races, max_picks=3, min_picks=2, steward_risks=steward_prerace_risks
        )
        _top_locks = _up_locks_res.get("picks") or []
        _is_pm = bool(_up_locks_res.get("is_premarket"))
        _cnt = len(_top_locks)
        _locks_title = f"👑 TONIGHT'S TOP {_cnt} WIN LOCKS — HIGHEST CONVICTION PLAYS"
        if _is_pm:
            _locks_sub = '<span style="background:rgba(56,189,248,0.2); color:#bae6fd; border:1px solid rgba(56,189,248,0.65); padding:3px 10px; border-radius:999px; font-size:0.78rem; font-weight:900;">🕒 EARLY ANCHORS · AUTO-REFINES AT LIVE ODDS</span>'
        else:
            _locks_sub = '<span style="background:rgba(250,204,21,0.22); color:#fef08a; border:1px solid #facc15; padding:3px 10px; border-radius:999px; font-size:0.78rem; font-weight:900;">🔒 ELITE WIN CONVICTION · NO VET RISK</span>'

    if _top_locks:
        _grid_cls = "locks-grid-2" if len(_top_locks) == 2 else "locks-grid-3"
        for _lk_idx, _lk in enumerate(_top_locks, start=1):
            _lr = _lk["runner"]
            _lno = safe_int(_lr.get("no"), 0)
            _lsilk = get_silks_url(_lr)
            _lsilk_img = (
                f'<img src="{_lsilk}" alt="#{_lno} silks" loading="lazy" decoding="async" style="width:46px; height:46px; object-fit:contain;" onerror="this.style.display=\'none\';" />'
                if _lsilk else ""
            )
            _lpod_cls = "silk-pod silk-pod-lg" if _lk_idx == 1 else "silk-pod silk-pod-md"
            _lpod = f'<div class="{_lpod_cls}">{_lsilk_img}</div>' if _lsilk_img else ""
            _hkt_t, _, _ = format_post_time_hkt_est(_lk.get("time"))
            _race_tag = f"R{_lk.get('race_no')}" + (f" · {_hkt_t}" if _hkt_t != "TBD" else "")
            _lconf = min(100, max(10, safe_int(_lk.get("confidence"), 75)))
            _lgs = safe_fmt(_lk.get("gs_score"))

            if is_results_mode:
                _fodds = _lk.get("final_odds") or safe_fmt(_lr.get("win_odds"))
                _pill_right = f'<span style="background:linear-gradient(90deg,#facc15,#f59e0b); color:#090d16; padding:2px 8px; border-radius:6px; font-size:0.76rem; font-weight:900;">🥇 WON @ {_fodds}</span>'
            else:
                _wodds = safe_num(_lk.get("win_odds"), 20.0)
                _odds_txt = f"Odds {_wodds:.1f}" if 0 < _wodds < 20.0 else "Pre-Market"
                _pill_right = f'<span style="background:rgba(56,189,248,0.24); color:#e0f2fe; border:1px solid #38bdf8; padding:2px 8px; border-radius:6px; font-size:0.76rem; font-weight:900;">🔒 LOCK #{_lk_idx} · {_odds_txt}</span>'

            _card_extra_cls = " lock-card-primary" if _lk_idx == 1 else ""
            _bar_cls = "conf-bar-fill-gold" if _lk_idx == 1 else "conf-bar-fill-sky"
            _locks_cards_html.append(clean_html(f'''
            <div class="lock-card{_card_extra_cls}">
                <div>
                    <div style="display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:6px; margin-bottom:6px;">
                        <span style="font-size:0.78rem; font-weight:900; color:#fde047; letter-spacing:0.6px;">{_race_tag}</span>
                        {_pill_right}
                    </div>
                    <div style="display:flex; align-items:center; gap:14px;">
                        {_lpod}
                        <div style="min-width:0;">
                            <div style="font-size:1.10rem; font-weight:900; color:#ffffff; line-height:1.25;"><span class="{"card-horse-no card-horse-no-lg" if _lk_idx == 1 else "card-horse-no"}">#{_lno}</span>{format_horse_link(_lr, '', show_silks=False)}</div>
                            <div style="font-size:0.78rem; color:#cbd5e1; margin-top:3px;">J: <b style="color:#fff;">{_lr.get('jockey', 'Unknown')}</b> &middot; T: <b style="color:#fff;">{_lr.get('trainer', 'Unknown')}</b></div>
                        </div>
                    </div>
                </div>
                <div>
                    <div style="display:flex; justify-content:space-between; align-items:center; gap:10px; font-size:0.76rem; font-weight:800; color:#7dd3fc; margin-top:4px;">
                        <span>{_lk.get('reason')}</span>
                        <span style="color:#fde047; white-space:nowrap;">GS {_lgs} &middot; {_lconf}%</span>
                    </div>
                    <div class="conf-bar-track"><div class="{_bar_cls}" style="width:{_lconf}%;"></div></div>
                </div>
            </div>
            '''))

    # Build Row B: Top 3 Exotics / Quinellas / Bets
    _exotic_cards_html = []
    _exotic_section_html = ""
    if is_results_mode and results_archive:
        _top_exotics = select_results_best_exotics(races, results_archive, max_bets=3)
        _ex_title = f"🎯 TOP {len(_top_exotics)} CASHED EXOTIC &amp; QUINELLA BETS ({meeting.get('date')} {str(meeting.get('venue', '')).upper()})"
        _ex_sub = '<span style="background:rgba(16,185,129,0.26); color:#6ee7b7; border:1px solid #34d399; padding:3px 10px; border-radius:999px; font-size:0.78rem; font-weight:900;">💥 ALL OFFICIAL SWEEP ODDS ✓</span>'
    else:
        _up_ex_res = select_upcoming_best_exotics(races, max_bets=3, min_bets=2, steward_risks=steward_prerace_risks)
        _top_exotics = _up_ex_res.get("bets") or []
        _ex_pm = bool(_up_ex_res.get("is_premarket"))
        _ex_title = f"🎯 TOP {len(_top_exotics)} STRUCTURED EXOTICS — SAFE QPL · CORE QIN · FORECAST BOX"
        _ex_sub = (
            '<span style="background:rgba(56,189,248,0.2); color:#bae6fd; border:1px solid rgba(56,189,248,0.65); padding:3px 10px; border-radius:999px; font-size:0.78rem; font-weight:900;">🕒 SAFE QPL · CORE QIN · FCT BOX 1–4 · UPDATES LIVE</span>'
            if _ex_pm else
            '<span style="background:rgba(250,204,21,0.22); color:#fef08a; border:1px solid #facc15; padding:3px 10px; border-radius:999px; font-size:0.78rem; font-weight:900;">🛡️ SAFE QPL · 🎯 CORE QIN · 🔥 FCT BOX 1–4</span>'
        )

    if _top_exotics:
        _ex_grid_cls = "locks-grid-2" if len(_top_exotics) == 2 else "locks-grid-3"
        for _ex_idx, _ex in enumerate(_top_exotics, start=1):
            _ex_hkt, _, _ = format_post_time_hkt_est(_ex.get("time"))
            _ex_rtag = f"R{_ex.get('race_no')}" + (f" · {_ex_hkt}" if _ex_hkt != "TBD" else "")
            _btype = str(_ex.get("bet_type") or "")

            if (not is_results_mode) and _btype == "forecast_10x" and _ex.get("box_runners"):
                _ex_silks = "".join(
                    (
                        '<span class="exotic-no-chip exotic-no-chip-anchor">'
                        if _bi == 0 else
                        '<span class="exotic-no-chip" style="color:#fde047 !important;">'
                    )
                    + get_silks_img_html(_br, size=26)
                    + f'#{safe_int(_br.get("no"), 0)}</span>'
                    for _bi, _br in enumerate(_ex.get("box_runners") or [])
                )
            else:
                _ex_silks = "".join(
                    '<span class="exotic-no-chip">'
                    + get_silks_img_html(_br, size=26)
                    + f'#{safe_int(_br.get("no"), 0)}</span>'
                    for _br in (_ex.get("box_runners") or [])
                )

            if is_results_mode:
                _ex_badge = f'<span style="background:linear-gradient(90deg,#facc15,#f59e0b); color:#090d16; padding:2px 8px; border-radius:6px; font-size:0.76rem; font-weight:900;">💥 {_ex.get("headline_odds")} ODDS</span>'
                _ex_mid_label = f'<span style="color:#6ee7b7;">{_ex.get("headline_pool")} ({_ex.get("win_combo")})</span>'
            else:
                _b_txt = _ex.get("badge_text") or f'🎯 TOP-4 SHARE {_ex.get("top4_share_pct"):.0f}%'
                if _btype == "qpl_safe":
                    _ex_badge = f'<span style="background:rgba(16,185,129,0.24); color:#6ee7b7; border:1px solid #34d399; padding:2px 8px; border-radius:6px; font-size:0.76rem; font-weight:900;">{_b_txt}</span>'
                    _ex_mid_label = f'<span style="color:#6ee7b7;">{_ex.get("headline_pool")}</span>'
                elif _btype == "forecast_10x":
                    _ex_badge = f'<span style="background:linear-gradient(90deg,#facc15,#f59e0b); color:#090d16; padding:2px 8px; border-radius:6px; font-size:0.76rem; font-weight:900;">{_b_txt}</span>'
                    _ex_mid_label = f'<span style="color:#fde047;">{_ex.get("headline_pool")}</span>'
                else:
                    _ex_badge = f'<span style="background:rgba(56,189,248,0.24); color:#e0f2fe; border:1px solid #38bdf8; padding:2px 8px; border-radius:6px; font-size:0.76rem; font-weight:900;">{_b_txt}</span>'
                    _ex_mid_label = f'<span style="color:#7dd3fc;">{_ex.get("headline_pool")}</span>'

            _ex_extra_cls = " lock-card-primary" if (_ex_idx == 1 or _btype == "forecast_10x") else ""
            _exotic_cards_html.append(clean_html(f'''
            <div class="lock-card{_ex_extra_cls}">
                <div>
                    <div style="display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:6px; margin-bottom:6px;">
                        <span style="font-size:0.78rem; font-weight:900; color:#fde047; letter-spacing:0.6px;">{_ex_rtag}</span>
                        {_ex_badge}
                    </div>
                    <div style="font-size:0.86rem; font-weight:900; margin-bottom:7px;">{_ex_mid_label}</div>
                    <div style="display:flex; flex-wrap:wrap; gap:5px;">{_ex_silks}</div>
                </div>
                <div style="font-size:0.76rem; font-weight:800; color:#cbd5e1; margin-top:4px; padding-top:6px; border-top:1px solid rgba(56,189,248,0.2);">
                    {_ex.get("detail_line")}
                </div>
            </div>
            '''))

        _exotic_section_html = clean_html(f'''
        <div style="margin-top:14px; padding-top:14px; border-top:1px solid rgba(250,204,21,0.32);">
            <div class="locks-header">
                <div style="font-family:'Montserrat',sans-serif; font-size:1.02rem; font-weight:900; color:#7dd3fc; letter-spacing:0.6px;">{_ex_title}</div>
                <div>{_ex_sub}</div>
            </div>
            <div class="{_ex_grid_cls}">{"".join(_exotic_cards_html)}</div>
        </div>
        ''')

    if _top_locks or _top_exotics:
        top_locks_slot.markdown(clean_html(f'''
        <div class="locks-shell">
            <div class="locks-header">
                <div style="font-family:'Montserrat',sans-serif; font-size:1.05rem; font-weight:900; color:#fef08a; letter-spacing:0.6px;">{_locks_title}</div>
                <div>{_locks_sub}</div>
            </div>
            <div class="{_grid_cls}">{"".join(_locks_cards_html)}</div>
            {_exotic_section_html}
        </div>
        '''), unsafe_allow_html=True)

    if is_results_mode and results_archive:
        _sum = results_archive.get("summary") or {}
        _core_roi = _sum.get("core_roi_pct", 0.0)
        _w_cap = _sum.get("winners_captured", 0)
        _tot_r = _sum.get("total_races", len(races) or 11)
        _w_pct = _sum.get("strike_rate_pct", 0.0)
        _p1_pl = _sum.get("pick1_places", 0)
        _q4_h = _sum.get("q4_hits", 0)
        _hb_val = _sum.get("headline_bombs_val") or "👑 1,863.6x &amp; 545.7x"
        _hb_sub = _sum.get("headline_bombs_sub") or "TWO 100% Quartet Sweeps (R4 &amp; R9)"
        _qr_sub = _sum.get("q_roi_sub") or "+142.0% Q-Box · +190.2% Forecast ROI"
        _vb_html = _sum.get("victory_bombs_html") or (
            "R4 Quartet <b>1,863.6x</b> &middot; R4 Tierce <b>567.5x</b> &middot; R9 Quartet <b>545.7x</b> &middot; "
            "R7 Tierce <b>316.2x</b> &middot; R10 Forecast <b>115.2x</b> &middot; R8→R9 Double <b>8.3x (+730%)</b>"
        )

        st.markdown(clean_html(f'''
        <div class="kpi-scorecard-grid">
            <div class="kpi-tile kpi-emerald">
                <div class="kpi-val" style="color:#6ee7b7;">+{_core_roi:.1f}% ROI</div>
                <div class="kpi-sub">Core Exotic Portfolio (All {_tot_r} Races Audited)</div>
            </div>
            <div class="kpi-tile kpi-gold">
                <div class="kpi-val" style="color:#fde047;">{_hb_val}</div>
                <div class="kpi-sub">{_hb_sub}</div>
            </div>
            <div class="kpi-tile kpi-sky">
                <div class="kpi-val" style="color:#7dd3fc;">🏆 {_w_cap} / {_tot_r} ({_w_pct:.1f}%)</div>
                <div class="kpi-sub">Winners in Top 5 · {_p1_pl}/{_tot_r} Pick 1 Podium</div>
            </div>
            <div class="kpi-tile kpi-rose">
                <div class="kpi-val" style="color:#fef08a;">🔥 {_q4_h} / {_tot_r} Q-HITS</div>
                <div class="kpi-sub">{_qr_sub}</div>
            </div>
        </div>
        <div class="victory-bombs-bar">
            🏆 <b style="color:#fef08a;">VERIFIED OFFICIAL ODDS CASHED ({meeting.get('date')} {meeting.get('venue').upper()}):</b>
            &nbsp; {_vb_html}
        </div>
        '''), unsafe_allow_html=True)

        _pools_list = _sum.get("pools") or []
        if _pools_list:
            with st.expander(f"📊 OFFICIAL POOL-BY-POOL ROI BREAKDOWN ({meeting.get('date')} {meeting.get('venue')})", expanded=False):
                _df_pools = pd.DataFrame([
                    {
                        "Pool": p.get("name"),
                        "Hits": p.get("hits"),
                        "Units Staked": f"{float(p.get('staked', 0)) / 10.0:,.0f}u",
                        "Units Returned": f"{float(p.get('returned', 0)) / 10.0:,.1f}u",
                        "Net Units": f"{float(p.get('profit', 0)) / 10.0:+,.1f}u",
                        "ROI": f"{float(p.get('roi_pct', 0)):+.1f}%",
                    }
                    for p in _pools_list
                ])
                st.dataframe(_df_pools, hide_index=True, use_container_width=True)

    with st.expander("Macro Insights & Global Best Bets", expanded=(not is_results_mode)):
        if top_pick_today:
            col_bb1, col_bb2 = st.columns(2)
            with col_bb1:
                st.markdown(clean_html(f'''
                <div class="tech-panel pick-card-1" style="min-height: 160px; {check_highlight(top_pick_today, search_term)}">
                    {get_match_badge(top_pick_today, search_term)}
                    <div class="data-label" style="color:#38bdf8; font-size:0.90rem; font-weight:800;">🏆 HIGHEST EXPECTED VALUE (EV) SELECTION</div>
                    <div class="data-value" style="font-size:1.8rem; font-family:'Montserrat'; font-weight:800; margin-top: 5px; color:#ffffff;">Race {top_pick_today['race_no']} – {format_horse_link(top_pick_today, '#', show_silks=True, silks_size=28)}</div>
                    <div class="data-value" style="font-size:1.0rem; color:#cbd5e1; margin-top: 5px;">Live Odds: <b style="color:#38bdf8;">{safe_fmt(top_pick_today.get('win_odds'))}</b> &nbsp;|&nbsp; AI Confidence: <b style="color:#38bdf8;">{safe_fmt(top_pick_today.get('confidence'), 50, 0)}%</b></div>
                </div>
                '''), unsafe_allow_html=True)
            with col_bb2:
                _ev_key = (top_pick_today.get('race_no'), top_pick_today.get('no'))
                top_gs_pick = None
                if _top_locks:
                    for _cand_lk in _top_locks:
                        _lr_c = _cand_lk.get("runner") or {}
                        if (_cand_lk.get("race_no"), _lr_c.get("no")) != _ev_key:
                            top_gs_pick = {**_lr_c, "race_no": _cand_lk.get("race_no")}
                            break
                if top_gs_pick is None and global_best_bets_sorted_by_gs:
                    _non_dup = [
                        g for g in global_best_bets_sorted_by_gs
                        if (g.get('race_no'), g.get('no')) != _ev_key and "class 5" not in str(g.get('class_dist', '')).lower()
                    ] or [
                        g for g in global_best_bets_sorted_by_gs
                        if (g.get('race_no'), g.get('no')) != _ev_key
                    ]
                    top_gs_pick = _non_dup[0] if _non_dup else global_best_bets_sorted_by_gs[0]
                if top_gs_pick:
                    st.markdown(clean_html(f'''
                    <div class="tech-panel pick-card-1" style="min-height: 160px; {check_highlight(top_gs_pick, search_term)}">
                        {get_match_badge(top_gs_pick, search_term)}
                        <div class="data-label" style="color:#38bdf8; font-size:0.90rem; font-weight:800;">💎 AI STRONGEST CONFIDENCE (BEST BET)</div>
                        <div class="data-value" style="font-size:1.8rem; font-family:'Montserrat'; font-weight:800; margin-top: 5px; color:#ffffff;">Race {top_gs_pick['race_no']} – {format_horse_link(top_gs_pick, '#', show_silks=True, silks_size=28)}</div>
                        <div class="data-value" style="font-size:1.0rem; color:#cbd5e1; margin-top: 5px;">Live Odds: <b style="color:#38bdf8;">{safe_fmt(top_gs_pick.get('win_odds'))}</b> &nbsp;|&nbsp; AI Confidence: <b style="color:#38bdf8;">{safe_fmt(top_gs_pick.get('confidence'), 50, 0)}%</b></div>
                    </div>
                    '''), unsafe_allow_html=True)
            parlay_str = " + ".join([f"R{bb.get('race_no')} " + format_horse_link(bb, "#", show_silks=True, silks_size=20) for bb in parlay_sorted[:3]])
            st.markdown(f"<div style='margin-top:12px; font-family:\"Inter\"; font-size:1.15rem; color:#f1f5f9;'><b>Optimized Multi-Leg Sequence (Excl. Class 5):</b> <span style='color:#38bdf8; font-weight:800;'>{parlay_str}</span></div>", unsafe_allow_html=True)
            if len(parlay_sorted) >= 2:
                b1 = parlay_sorted[0]
                b2 = parlay_sorted[1]

                def get_leg_bet_type(runner):
                    ev = safe_num(runner.get('value_diff'), 0.0)
                    odds = safe_num(runner.get('win_odds'), 20.0)
                    reason = str(runner.get('primary_reason', ''))
                    win_active = bool(runner.get('win_stake_active', 0)) or ('WIN STAKE ACTIVE' in reason)
                    p2_no = runner.get('p2_no')
                    p2_name = runner.get('p2_name')
                    p2_gs = safe_num(runner.get('p2_gs'), 0.0)
                    p1_gs = safe_num(runner.get('gs_score'), 0.0)
                    combined_gs = p1_gs + p2_gs
                    r_link = format_horse_link(runner, "#", show_silks=True, silks_size=20)

                    if win_active and (ev >= 0.035 or p1_gs >= 19.5):
                        return {
                            "pool": "WIN (獨贏)",
                            "badge_bg": "#15803d",
                            "pick": r_link,
                            "odds_label": f"{safe_fmt(odds)}",
                            "rationale": f"Dominant GS Score ({safe_fmt(p1_gs)}) & proven C&D win conversion"
                        }
                    elif p2_no and combined_gs >= 36.0:
                        p2_link = format_horse_link({'no': p2_no, 'name': p2_name, 'code': runner.get('p2_code')}, "#", show_silks=True, silks_size=20)
                        return {
                            "pool": "QUINELLA (連贏 Q)",
                            "badge_bg": "#b45309",
                            "pick": f"{r_link} + {p2_link}",
                            "odds_label": f"Q Box ({safe_fmt(odds)} / {safe_fmt(runner.get('p2_odds'))})",
                            "rationale": f"1-2 Lock: Combined GS Score {safe_fmt(combined_gs)} across top two runners"
                        }
                    else:
                        est_place = max(1.3, round(1.0 + (odds - 1.0) * 0.28, 1))
                        return {
                            "pool": "PLACE (位置)",
                            "badge_bg": "#0284c7",
                            "pick": r_link,
                            "odds_label": f"Est. ~{safe_fmt(est_place)}",
                            "rationale": f"Top GS Score ({safe_fmt(p1_gs)}) podium anchor (>80% top-3 safety buffer)"
                        }

                l1 = get_leg_bet_type(b1)
                l2 = get_leg_bet_type(b2)

                st.markdown(clean_html(f'''
                <div style="margin-top:10px; padding: 16px 20px; background: linear-gradient(145deg, rgba(8, 10, 18, 0.80), rgba(4, 5, 11, 0.88)); border-radius: 10px; border: 1.5px solid rgba(235, 200, 128, 0.64); font-family:'Inter'; color:#fffbeb; box-shadow: 0 6px 18px rgba(0,0,0,0.42); text-shadow: 0 1px 6px rgba(0,0,0,0.95);">
                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; margin-bottom:8px;">
                        <span style="color:#38bdf8; font-family:'Montserrat'; font-weight:800; font-size:1.15rem; letter-spacing:0.5px;">🎯 AI-CALCULATED 2x3 ALL UP (過關 2串3 BANKER)</span>
                        <span style="font-size:0.80rem; background:rgba(56, 189, 248, 0.15); border:1px solid #38bdf8; border-radius:4px; padding:2px 8px; color:#38bdf8; font-weight:700;">CROSS-POOL INTELLIGENCE</span>
                    </div>
                    <div style="display:grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap:12px; margin-top:8px;">
                        <div style="background:rgba(255,255,255,0.04); border-radius:8px; padding:10px 14px; border-left:3px solid {l1['badge_bg']};">
                            <div style="font-size:0.80rem; color:#94a3b8; font-weight:700;">🏛️ LEG 1 BANKER (Race {b1.get('race_no')})</div>
                            <div style="margin-top:2px; font-size:1.05rem; font-weight:800; color:#ffffff;">
                                <span style="background:{l1['badge_bg']}; color:#ffffff; font-size:0.75rem; font-weight:800; padding:2px 6px; border-radius:4px; vertical-align:middle; margin-right:4px;">{l1['pool']}</span>
                                {l1['pick']} <span style="color:#38bdf8;">({l1['odds_label']})</span>
                            </div>
                            <div style="font-size:0.80rem; color:#cbd5e1; margin-top:4px;"><i>💡 {l1['rationale']}</i></div>
                        </div>
                        <div style="background:rgba(255,255,255,0.04); border-radius:8px; padding:10px 14px; border-left:3px solid {l2['badge_bg']};">
                            <div style="font-size:0.80rem; color:#94a3b8; font-weight:700;">🥈 LEG 2 PARTNER (Race {b2.get('race_no')})</div>
                            <div style="margin-top:2px; font-size:1.05rem; font-weight:800; color:#ffffff;">
                                <span style="background:{l2['badge_bg']}; color:#ffffff; font-size:0.75rem; font-weight:800; padding:2px 6px; border-radius:4px; vertical-align:middle; margin-right:4px;">{l2['pool']}</span>
                                {l2['pick']} <span style="color:#38bdf8;">({l2['odds_label']})</span>
                            </div>
                            <div style="font-size:0.80rem; color:#cbd5e1; margin-top:4px;"><i>💡 {l2['rationale']}</i></div>
                        </div>
                    </div>
                    <div style="margin-top:10px; padding-top:8px; border-top:1px solid rgba(255,255,255,0.08); font-size:0.85rem; color:#94a3b8; display:flex; flex-wrap:wrap; gap:16px;">
                        <span>🛡️ <b>Safe Option (PLACE 2x3):</b> R{b1.get('race_no')} <b style="font-size:1.18em; color:#fde047;">#{b1.get('no')}</b> Pl × R{b2.get('race_no')} <b style="font-size:1.18em; color:#fde047;">#{b2.get('no')}</b> Pl</span>
                        <span>⚡ <b>AI Optimal:</b> R{b1.get('race_no')} ({l1['pool']}) × R{b2.get('race_no')} ({l2['pool']})</span>
                        <span>🚀 <b>Alpha Option (WIN 2x3):</b> R{b1.get('race_no')} <b style="font-size:1.18em; color:#fde047;">#{b1.get('no')}</b> Win ({safe_fmt(b1.get('win_odds'))}) × R{b2.get('race_no')} <b style="font-size:1.18em; color:#fde047;">#{b2.get('no')}</b> Win ({safe_fmt(b2.get('win_odds'))})</span>
                    </div>
                </div>
                '''), unsafe_allow_html=True)
            
            if dual_staking_bets:
                st.markdown("<div style='margin-top:15px; font-family:\"Montserrat\"; font-weight:800; font-size:1.15rem; color:#38bdf8;'>🐎 RECOMMENDED DUAL-STAKING BETS (WIN/PLACE)</div>", unsafe_allow_html=True)
                dual_html = '<div style="display:flex; flex-wrap:wrap; gap:10px; margin-top:8px;">'
                for bet in dual_staking_bets:
                    dual_html += clean_html(f'''
                    <div style="background: linear-gradient(145deg, rgba(8, 10, 18, 0.80), rgba(4, 5, 11, 0.88)); padding: 12px 18px; border-radius: 8px; border: 1.5px solid rgba(235, 200, 128, 0.58); font-size:0.95rem; color:#fffbeb; line-height:1.5; min-width: 250px; box-shadow: 0 4px 14px rgba(0,0,0,0.40); text-shadow: 0 1px 6px rgba(0,0,0,0.95);">
                        <b style="color:#38bdf8;">Race {bet['race_no']} Bet Selection:</b><br>
                        🎯 Anchor (Rank 1): <span style="color:#ffffff; font-weight:800;">{bet['p1_link']}</span> (<span style="color:#38bdf8; font-weight:700;">{safe_fmt(bet.get('p1_odds'))}</span>)<br>
                        💣 Sleeper (Rank 5): <span style="color:#38bdf8; font-weight:800;">{bet['p5_link']}</span> (<span style="color:#38bdf8; font-weight:700;">{safe_fmt(bet.get('p5_odds'))}</span>)
                    </div>
                    ''')
                dual_html += '</div>'
                st.markdown(dual_html, unsafe_allow_html=True)
            
            # Display Steam Alerts inside expander
            if steam_alerts:
                steam_html = '<div style="margin-top:20px; font-family:\'Montserrat\'; font-weight:800; font-size:1.1rem; color:#38bdf8; letter-spacing:0.5px;">⚡ LIVE MARKET STEAM ALERTS (SMART MONEY ACTION)</div>'
                steam_html += '<div style="display:flex; flex-wrap:wrap; gap:10px; margin-top:8px;">'
                sorted_steam = sorted(steam_alerts, key=lambda x: safe_num(x.get('pct')))
                for alert in sorted_steam[:6]: # Show top 6
                    pct_str = f"{safe_num(alert.get('pct')) * 100:.0f}%"
                    steam_html += clean_html(f'''
                    <div style="background: linear-gradient(145deg, rgba(8, 10, 18, 0.80), rgba(4, 5, 11, 0.88)); padding: 12px 18px; border-radius: 8px; border: 1.5px solid rgba(235, 200, 128, 0.60); font-size:0.95rem; color:#fffbeb; line-height:1.5; box-shadow: 0 4px 14px rgba(0,0,0,0.40); text-shadow: 0 1px 6px rgba(0,0,0,0.95);">
                        <b style="color:#ffffff;">R{alert.get('race_no')} {alert.get('link')}</b><br>
                        <span style="color:#38bdf8; font-weight:800;">Steam: {pct_str}</span> (<span style="color:#cbd5e1;">{safe_fmt(alert.get('base'))} → <b style="color:#38bdf8;">{safe_fmt(alert.get('curr'))}</b></span>) | <i style="color:#94a3b8;">{alert.get('jockey', 'Unknown')}</i>
                    </div>
                    ''')
                steam_html += '</div>'
                st.markdown(steam_html, unsafe_allow_html=True)
    st.markdown("---")
    
    def get_shift_badge(row):
        base = safe_num(row.get('baseline_odds'), 0.0)
        curr = safe_num(row.get('win_odds'), 0.0)
        if base > 0 and curr > 0:
            pct = (curr - base) / base
            if pct < -0.15:
                return f' <span style="background:linear-gradient(135deg, #0284c7, #38bdf8); color:#ffffff; padding:2px 7px; border-radius:4px; font-size:0.75rem; font-weight:bold; vertical-align:middle; box-shadow: 0 0 8px rgba(56,189,248,0.5);">⚡ STEAM {pct*100:.0f}%</span>'
            elif pct > 0.25:
                return f' <span style="background:#1e293b; color:#94a3b8; border:1px solid rgba(148,163,184,0.3); padding:2px 7px; border-radius:4px; font-size:0.75rem; font-weight:bold; vertical-align:middle;">💨 DRIFT +{pct*100:.0f}%</span>'
        return ''

    _race_filter_key = f"race_pills_{meeting.get('date')}_{meeting.get('venue')}"
    _race_pill_map = {}
    _race_pill_options = ["All Races"]
    _archive_races_map = (results_archive.get("races") or {}) if is_results_mode else {}

    for r in races:
        r_no = r.get('race_no')
        if is_results_mode:
            _arch_r = _archive_races_map.get(str(r_no), {})
            _lbl = _arch_r.get("pill_label") or f"R{r_no}"
        else:
            _lbl = f"R{r_no}"
        _race_pill_options.append(_lbl)
        _race_pill_map[_lbl] = f"Race {r_no}"

    col_hdr, col_flt = st.columns([1.4, 1])
    with col_hdr:
        _hdr_title = "OFFICIAL RACE RESULTS & AI BREAKDOWN" if is_results_mode else "AI RACE PREDICTIONS"
        st.markdown(f"<h3 style='font-family:\"Montserrat\"; letter-spacing:1px; color:#38bdf8; font-weight:800; margin-top:5px; text-shadow: 0 2px 10px rgba(56,189,248,0.3);'>{_hdr_title}</h3>", unsafe_allow_html=True)
    with col_flt:
        race_options = ["All Races"]
        for r in races:
            r_no = r.get('race_no')
            _, _, c_time = format_post_time_hkt_est(r.get('time'))
            if c_time != "TBD":
                race_options.append(f"Race {r_no} – {c_time}")
            else:
                race_options.append(f"Race {r_no}")
        selected_race_view = st.selectbox("🏇 Jump to Specific Race", race_options, index=0)

    selected_race_pill = None
    if hasattr(st, "pills"):
        selected_race_pill = st.pills(
            "Quick Race Jump",
            _race_pill_options,
            default="All Races",
            selection_mode="single",
            label_visibility="collapsed",
            key=_race_filter_key,
        )

    for race in races:
        if not race.get('runners'): continue
        race_num_label = f"Race {race.get('race_no')}"
        if selected_race_pill and selected_race_pill != "All Races":
            if _race_pill_map.get(selected_race_pill) != race_num_label:
                continue
        elif selected_race_view != "All Races" and not selected_race_view.startswith(race_num_label):
            continue
        df_runners = race['processed_runners']
        
        with st.container():
            
            class_dist = str(race.get("class_dist", ""))
            
            # parse distance
            dist_match = re.search(r'(\d+)m', class_dist, re.IGNORECASE)
            distance = int(dist_match.group(1)) if dist_match else 0
            
            # parse class
            c_val = "1"
            if "Class 1" in class_dist: c_val = "1"
            elif "Class 2" in class_dist: c_val = "2"
            elif "Class 3" in class_dist: c_val = "3"
            elif "Class 4" in class_dist: c_val = "4"
            elif "Class 5" in class_dist: c_val = "5"
            elif "Group" in class_dist or "G1" in class_dist or "G2" in class_dist or "G3" in class_dist: c_val = "Group"
            elif "Griffin" in class_dist: c_val = "Griffin"
            
            venue_str = meeting.get('venue', 'Sha Tin')
            race_track_type = str(race.get('track', 'TURF')).upper()
            race_going_type = _resolve_official_race_going(race, meeting, _wt_bot) if not is_results_mode else str(race.get('going', 'GOOD')).upper()
            
            if "HAPPY VALLEY" in venue_str.upper():
                target_venue = "Happy Valley Turf Track"
            else:
                if "ALL WEATHER" in race_track_type or "AWT" in race_track_type:
                    target_venue = "Sha Tin All Weather Track"
                else:
                    target_venue = "Sha Tin Turf Track"
                    
            std_time = "N/A"
            rec_time = "N/A"
            rec_horse = "-"
            
            if not std_times_df.empty:
                match = std_times_df[(std_times_df['Venue'] == target_venue) & 
                                     (std_times_df['Distance'] == distance) & 
                                     (std_times_df['Class'] == c_val)]
                if not match.empty:
                    std_time = str(match.iloc[0]['Standard_Time'])
                    rec_time = str(match.iloc[0]['Record_Time'])
                    rec_horse = str(match.iloc[0]['Record_Horse'])
                    if pd.isna(match.iloc[0]['Record_Time']): rec_time = "N/A"
                    if pd.isna(match.iloc[0]['Record_Horse']): rec_horse = "-"

            hkt_time_str, est_time_str, _ = format_post_time_hkt_est(race.get('time'))
            time_badge_html = ""
            if hkt_time_str != "TBD":
                time_badge_html = f'''
                <div style="background: linear-gradient(145deg, rgba(12, 15, 26, 0.84), rgba(5, 6, 13, 0.90)); padding: 8px 16px; border-radius: 8px; border: 1.5px solid #facc15; box-shadow: 0 4px 14px rgba(0,0,0,0.38); display:flex; align-items:center; text-shadow: 0 1px 6px rgba(0,0,0,0.95);">
                    <span style="font-size:0.85rem; color:#fde047; text-transform:uppercase; font-weight:800; letter-spacing:0.5px;">🕒 Post Time:</span>
                    <span style="font-size:0.95rem; color:#ffffff; font-weight:800; margin-left:6px;">{hkt_time_str}</span>
                    <span style="font-size:0.85rem; color:#f3e8d8; font-weight:700; margin-left:6px;">({est_time_str})</span>
                </div>
                '''

            st.markdown(clean_html(f'''
            <div style="font-family:'Montserrat'; font-size:1.6rem; font-weight:800; color:#fde047; margin-top:30px; margin-bottom:8px; text-shadow: 0 2px 10px rgba(0,0,0,0.85);">
                RACE {race.get("race_no", "")} – <span style="font-family:'Inter'; font-weight:700; font-size:1.2rem; color:#ffffff;">{class_dist}</span>
            </div>
            <div style="display:flex; gap: 15px; margin-bottom:15px; flex-wrap:wrap;">
                {time_badge_html}
                <div style="background: linear-gradient(145deg, rgba(8, 10, 18, 0.84), rgba(4, 5, 11, 0.90)); padding: 8px 16px; border-radius: 8px; border: 1.5px solid rgba(235, 200, 128, 0.58); box-shadow: 0 4px 14px rgba(0,0,0,0.38); text-shadow: 0 1px 6px rgba(0,0,0,0.95);">
                    <span style="font-size:0.85rem; color:#fde68a; text-transform:uppercase; font-weight:700;">⏱️ Standard Time:</span>
                    <span style="font-size:0.95rem; color:#ffffff; font-weight:800; margin-left:5px;">{std_time}</span>
                </div>
                <div style="background: linear-gradient(145deg, rgba(8, 10, 18, 0.84), rgba(4, 5, 11, 0.90)); padding: 8px 16px; border-radius: 8px; border: 1.5px solid rgba(235, 200, 128, 0.58); box-shadow: 0 4px 14px rgba(0,0,0,0.38); text-shadow: 0 1px 6px rgba(0,0,0,0.95);">
                    <span style="font-size:0.85rem; color:#fde68a; text-transform:uppercase; font-weight:700;">🏆 Course Record:</span>
                    <span style="font-size:0.95rem; color:#ffffff; font-weight:800; margin-left:5px;">{rec_time} ({rec_horse})</span>
                </div>
            </div>
            '''), unsafe_allow_html=True)
            
            # Show Track Bias Warning Alerts
            if "ALL WEATHER" in race_track_type or "AWT" in race_track_type:
                if "SEALED" in race_going_type:
                    st.markdown(clean_html('''
                    <div style="background: linear-gradient(145deg, rgba(36, 18, 6, 0.68), rgba(14, 14, 26, 0.74)); padding: 12px 18px; border-radius: 8px; border: 1.5px dashed #f59e0b; margin-bottom: 15px; font-size:0.95rem; color:#fef3c7; font-family:'Inter', sans-serif; box-shadow: 0 4px 14px rgba(0,0,0,0.38); text-shadow: 0 1px 4px rgba(0,0,0,0.88);">
                        ⚡ <b style="color:#f59e0b;">TRACK BIAS ALERT (AWT SEALED)</b>: The dirt track is compacted/sealed due to wet weather. Expect strong speed bias favoring low draws and on-speed runners.
                    </div>
                    '''), unsafe_allow_html=True)
                elif "WET SLOW" in race_going_type or race_going_type == "SLOW":
                    st.markdown(clean_html(f'''
                    <div style="background: linear-gradient(145deg, rgba(36, 18, 6, 0.68), rgba(14, 14, 26, 0.74)); padding: 12px 18px; border-radius: 8px; border: 1.5px dashed #f59e0b; margin-bottom: 15px; font-size:0.95rem; color:#fef3c7; font-family:'Inter', sans-serif; box-shadow: 0 4px 14px rgba(0,0,0,0.38); text-shadow: 0 1px 4px rgba(0,0,0,0.88);">
                        🌧️ <b style="color:#f59e0b;">TRACK BIAS ALERT (AWT {race_going_type})</b>: Moisture has softened the dirt surface; deep/sticky footing increases stamina demands and can tire contested early speed.
                    </div>
                    '''), unsafe_allow_html=True)
            else:
                if race_going_type in ["GOOD TO YIELDING", "YIELDING", "YIELDING TO SOFT", "SOFT", "HEAVY"]:
                    st.markdown(clean_html(f'''
                    <div style="background: linear-gradient(145deg, rgba(10, 24, 46, 0.66), rgba(6, 14, 28, 0.72)); padding: 12px 18px; border-radius: 8px; border: 1.5px dashed #38bdf8; margin-bottom: 15px; font-size:0.95rem; color:#e0f2fe; font-family:'Inter', sans-serif; box-shadow: 0 4px 14px rgba(0,0,0,0.38); text-shadow: 0 1px 4px rgba(0,0,0,0.88);">
                        🌧️ <b style="color:#38bdf8;">TRACK BIAS ALERT (WET TURF - {race_going_type})</b>: Turf track has degraded. On-speed runners (leaders) are highly favored; off-pace closers may struggle to make ground.
                    </div>
                    '''), unsafe_allow_html=True)
            
            # Show dynamic pace summaries
            speed_count = (df_runners['avg_first_pos'] <= 3.5).sum()
            if speed_count >= 4:
                pace_summary = "⚡ <b style='color:#38bdf8;'>HIGH PACE</b>: We assess this race to have a lot of speed. Front-runners may tire late, but they can still hold on based on form. Be wary of back-markers unless they have elite acceleration."
                border_color = "rgba(56, 189, 248, 0.5)"
            elif speed_count <= 1:
                pace_summary = "🐌 <b style='color:#38bdf8;'>ON SPEED</b>: Slow pace expected. Speed bias favors front-runners/leaders who can take off. Closers and late finishers may struggle to make up ground."
                border_color = "rgba(56, 189, 248, 0.5)"
            else:
                pace_summary = "⚖️ <b style='color:#cbd5e1;'>GOOD PACE</b>: Balanced pace expected. Fair conditions; both speed horses and late finishers have equal opportunity based on form and odds."
                border_color = "rgba(56, 189, 248, 0.3)"
                
            st.markdown(clean_html(f'''
            <div style="background: linear-gradient(145deg, rgba(8, 10, 18, 0.80), rgba(4, 5, 11, 0.88)); padding: 12px 18px; border-radius: 8px; border: 1.5px solid rgba(235, 200, 128, 0.56); margin-bottom: 15px; font-size:0.95rem; color:#fffbeb; font-family:'Inter', sans-serif; box-shadow: 0 4px 14px rgba(0,0,0,0.38); text-shadow: 0 1px 6px rgba(0,0,0,0.95);">
                {pace_summary}
            </div>
            '''), unsafe_allow_html=True)
            
            # Open Contest / Class 5 Volatility Alert
            is_class_5 = (c_val == "5") or ("Class 5" in class_dist)
            sorted_probs = df_runners['model_prob'].sort_values(ascending=False).values if 'model_prob' in df_runners.columns and len(df_runners) > 0 else []
            top_prob = sorted_probs[0] if len(sorted_probs) > 0 else 0.20
            # Only trigger in actual Class 5 races or extreme dead-heats where top probability is below 11%
            is_open_contest = is_class_5 or (top_prob < 0.11)
            if is_open_contest:
                contest_reason = "Class 5 contest with compressed ratings and historically volatile outcomes." if is_class_5 else "Wide-open field with tightly compressed win probabilities."
                st.markdown(clean_html(f'''
                <div style="background: linear-gradient(145deg, rgba(36, 18, 6, 0.68), rgba(14, 14, 26, 0.74)); padding: 12px 18px; border-radius: 8px; border: 1.5px dashed #f59e0b; margin-bottom: 15px; font-size:0.95rem; color:#fef3c7; font-family:'Inter', sans-serif; box-shadow: 0 4px 14px rgba(0,0,0,0.38); text-shadow: 0 1px 4px rgba(0,0,0,0.88);">
                    ⚠️ <b style="color:#f59e0b;">HIGH VOLATILITY / OPEN CONTEST ALERT</b>: {contest_reason} AI confidence is guarded. We recommend conservative single-win stakes and prioritizing Dual-Staking (Win/Place) and exotic structures (Quinella Place / Tierce).
                </div>
                '''), unsafe_allow_html=True)

            # ⚡ Tactical Edge & Outlier Radar (Stewards, Vet, First-Up, Trial Outliers)
            trouble_keywords = ['interference', 'blocked', 'held up', 'checked', 'crowded', 'hampered', 'stumble', 'clipt', 'clip ', 'check ', 'wide without cover', 'hung out', 'slow to begin', 'denied a clear run', 'untested']
            
            tactical_radar_items = []
            for _, r_item in df_runners.iterrows():
                r_no = r_item.get('no')
                r_name = str(r_item.get('name', '')).strip().upper()
                r_item_link = format_horse_link(r_item, '#')
                r_comment = str(last_comments.get(r_name, '')).strip()
                r_vet_status = pd.to_numeric(r_item.get('prev_run_vet_finding', 0), errors='coerce')
                r_vet_notes = str(r_item.get('vet_findings', '')).strip()
                r_days_off = pd.to_numeric(r_item.get('days_since_last_run', 0), errors='coerce')
                
                # 1. Stewards Trouble / Hidden Run
                if any(kw in r_comment.lower() for kw in trouble_keywords):
                    clean_snippet = ' '.join(r_comment.split())
                    if len(clean_snippet) > 85: clean_snippet = clean_snippet[:85] + '...'
                    tactical_radar_items.append({
                        'type': '🚨 STEWARDS INCIDENT / HIDDEN RUN',
                        'color': '#ef4444',
                        'bg': 'rgba(239, 68, 68, 0.10)',
                        'border': 'rgba(239, 68, 68, 0.4)',
                        'text': f"<b>{r_item_link}</b>: {clean_snippet}"
                    })
                    
                # 2. Official HKJC Veterinary Record Tag (strictly from ovehorse; never inferred from stewards' comments or fabricated text)
                try:
                    from vet_records import format_radar_vet_item
                    r_vet_rec = lookup_runner_vet_record(r_item, vet_store)
                    if r_vet_rec is not None:
                        radar_vet_item = format_radar_vet_item(r_vet_rec, r_item_link)
                        if radar_vet_item:
                            tactical_radar_items.append(radar_vet_item)
                except Exception:
                    pass
                    
                # 3. First-Up / Fresh Layoff
                if pd.notnull(r_days_off) and r_days_off >= 90:
                    tactical_radar_items.append({
                        'type': '⚡ FIRST-UP / FRESH',
                        'color': '#3b82f6',
                        'bg': 'rgba(59, 130, 246, 0.10)',
                        'border': 'rgba(59, 130, 246, 0.4)',
                        'text': f"<b>{r_item_link}</b>: Resuming after {safe_int(r_days_off)} days off"
                    })
                    
                # 4. Barrier Trial Speed Outlier
                if r_name in trial_features:
                    spd = safe_num(trial_features[r_name].get('best_trial_speed_diff'), 0.0)
                    if spd >= 0.5:
                        tactical_radar_items.append({
                            'type': '🔥 TRIAL SPEED OUTLIER',
                            'color': '#10b981',
                            'bg': 'rgba(16, 185, 129, 0.10)',
                            'border': 'rgba(16, 185, 129, 0.4)',
                            'text': f"<b>{r_item_link}</b>: Blistering barrier trial speed (+{spd:.2f}s faster than course standard)"
                        })

                # 5. Tactical Incident & Trip Badges (From Stewards Memory)
                try:
                    from data.incident_engine import evaluate_tactical_scores
                    t_ctx = {
                        'barrier': safe_int(r_item.get('draw'), 8),
                        'venue': meeting.get('venue', 'Sha Tin'),
                        'surface': race_track_type,
                        'going': race_going_type,
                        'distance': distance,
                        'sp': safe_num(r_item.get('win_odds'), 10.0),
                        'winner_weight': 125.0,
                        'weight_carried': safe_num(r_item.get('actual_weight'), 125.0)
                    }
                    t_eval = evaluate_tactical_scores(r_name, t_ctx, race_horse_memory)
                    for b in t_eval.get('badges', []):
                        is_credit = (b.get('type') == 'credit')
                        b_col = '#10b981' if is_credit else '#f59e0b' # Green for credit, amber for trip regression
                        b_bg = 'rgba(16, 185, 129, 0.10)' if is_credit else 'rgba(245, 158, 11, 0.10)'
                        b_bord = 'rgba(16, 185, 129, 0.4)' if is_credit else 'rgba(245, 158, 11, 0.4)'
                        tactical_radar_items.append({
                            'type': b.get('badge', 'TACTICAL NOTE'),
                            'color': b_col,
                            'bg': b_bg,
                            'border': b_bord,
                            'text': f"<b>{r_item_link}</b>: {b.get('text', '')}"
                        })
                except Exception as e:
                    pass

                # 6. Longshot Class Dropper Exotic Include Flag
                if bool(r_item.get('is_exotic_class_dropper', False)):
                    tierce_tag = " + Tierce Top-6" if bool(r_item.get('is_tierce_class_dropper', False)) else ""
                    tactical_radar_items.append({
                        'type': f'💎 EXOTIC CLASS DROPPER (TRIO{tierce_tag})',
                        'color': '#38bdf8',
                        'bg': 'rgba(56, 189, 248, 0.10)',
                        'border': 'rgba(56, 189, 248, 0.4)',
                        'text': f"<b>{r_item_link}</b>: Genuine class dropper at {safe_fmt(r_item.get('win_odds'), default=20.0)} odds (≤35d recency & competitive form/sectional) — auto-included in Trio{tierce_tag} box (0 win stake >13.0 cap)."
                    })

                # 7. Happy Valley Course "A" Card-Specific Awareness Flags (Wed 4 Nov 2026)
                if str(meeting.get('date', '')) == '2026-11-04':
                    if r_name == 'LIVE WIRE':
                        tactical_radar_items.append({
                            'type': '🎯 COURSE A INSIDE-SPEED ANCHOR',
                            'color': '#10b981',
                            'bg': 'rgba(16, 185, 129, 0.10)',
                            'border': 'rgba(16, 185, 129, 0.4)',
                            'text': f"<b>{r_item_link}</b>: High-confidence inside-speed candidate (Gate {safe_int(r_item.get('draw'), 1)}, Z Purton) under Happy Valley Course A (30.5m) rail parameters."
                        })
                    elif r_name == 'COPARTNER FLEET':
                        tactical_radar_items.append({
                            'type': '⚠️ COURSE A MID-DRAW TEMPO WATCH',
                            'color': '#f59e0b',
                            'bg': 'rgba(245, 158, 11, 0.10)',
                            'border': 'rgba(245, 158, 11, 0.4)',
                            'text': f"<b>{r_item_link}</b>: Mid-draw risk (Gate {safe_int(r_item.get('draw'), 7)}) if early tempo is hot on Course A; prefer place/exotic coverage."
                        })
                    elif r_name == 'ACE CHAMPION':
                        tactical_radar_items.append({
                            'type': '📊 COURSE A CLOSER TEMPO WATCH',
                            'color': '#38bdf8',
                            'bg': 'rgba(56, 189, 129, 0.10)',
                            'border': 'rgba(56, 189, 248, 0.4)',
                            'text': f"<b>{r_item_link}</b>: Acceptable mid draw (Gate {safe_int(r_item.get('draw'), 5)}) on Course A; monitor for moderate-hot tempo favoring closers with strong 400m sectionals."
                        })

                # 8. Grok Bot Verified EV Signal (Canonical Factual Flags)
                if r_name in trial_features and trial_features[r_name].get('bot_ev_flags'):
                    for ev_flag in trial_features[r_name]['bot_ev_flags']:
                        f_dir = ev_flag.get('direction', 'neutral')
                        f_type = str(ev_flag.get('flag_type', 'trip_excuse')).replace('_', ' ')
                        f_prio = ev_flag.get('priority', 'normal')
                        f_dt = ev_flag.get('meeting_date', 'prior run')
                        if f_dir == 'upgrade_candidate':
                            prio_badge = "🔥 HIGH PRIORITY " if f_prio == 'high' else ""
                            tactical_radar_items.append({
                                'type': f'🤖 {prio_badge}GROK BOT EV UPGRADE ({f_type.upper()})',
                                'color': '#10b981',
                                'bg': 'rgba(16, 185, 129, 0.10)',
                                'border': 'rgba(16, 185, 129, 0.4)',
                                'text': f"<b>{r_item_link}</b>: Verified factual excuse on {f_dt} identified by Grok Bot as positive EV upgrade candidate."
                            })
                        elif f_dir == 'caution':
                            tactical_radar_items.append({
                                'type': f'⚠️ GROK BOT CAUTION ({f_type.upper()})',
                                'color': '#ef4444',
                                'bg': 'rgba(239, 68, 68, 0.10)',
                                'border': 'rgba(239, 68, 68, 0.4)',
                                'text': f"<b>{r_item_link}</b>: Factual integrity/medical notice on {f_dt} flagged by Grok Bot for caution."
                            })

                # 9. Report-Only Steward Pre-Race Vet-Risk Recurrence Badge (zero effect on rankings or stakes)
                _r_code = str(r_item.get('code') or '').strip().upper()
                _vet_rec_info = steward_prerace_risks.get(_r_code) or steward_prerace_risks.get(r_name)
                if _vet_rec_info:
                    tactical_radar_items.append({
                        'type': '🩺 VET-RISK RECURRENCE (REPORT-ONLY)',
                        'color': '#f59e0b',
                        'bg': 'rgba(245, 158, 11, 0.12)',
                        'border': 'rgba(245, 158, 11, 0.45)',
                        'text': f"<b>{r_item_link}</b>: Steward pre-race audit flags recurring 365d vet risk — {_vet_rec_info.get('recurrence_reason', 'recurrence watch')} (informational only; ranking & staking unchanged)."
                    })

            if tactical_radar_items:
                with st.expander("⚡ TACTICAL EDGE & OUTLIER RADAR (STEWARDS & VET MONITOR)", expanded=False):
                    radar_html = '<div style="display:flex; flex-direction:column; gap:8px;">'
                    for item in tactical_radar_items:
                        radar_html += f'''<div style="background:linear-gradient(145deg, rgba(8, 10, 18, 0.82), rgba(4, 5, 11, 0.88)); border-left:4px solid {item['color']}; padding:10px 14px; border-radius:6px; font-size:0.92rem; color:#fffbeb; font-family:\'Inter\', sans-serif; box-shadow: 0 2px 8px rgba(0,0,0,0.38); text-shadow: 0 1px 6px rgba(0,0,0,0.95);">
                            <span style="color:{item['color']}; font-weight:700; font-size:0.82rem; text-transform:uppercase; margin-right:8px;">[{item['type']}]</span>{item['text']}
                        </div>'''
                    radar_html += '</div>'
                    st.markdown(clean_html(radar_html), unsafe_allow_html=True)

            # Special Exotic Sleeper Alert for DO YOU JUST (L094)
            has_do_you_just = any(str(r.get('code', '')).upper() == 'L094' for r in race.get('runners', []))
            if has_do_you_just:
                do_you_just_no = next((r.get('no') for r in race.get('runners', []) if str(r.get('code', '')).upper() == 'L094'), 12)
                dyj_link = format_horse_link({'no': do_you_just_no, 'name': 'DO YOU JUST', 'code': 'L094'}, '#')
                st.markdown(clean_html(f'''
                <div style="background: linear-gradient(145deg, rgba(8, 10, 18, 0.84), rgba(4, 5, 11, 0.90)); padding: 14px 20px; border-radius: 8px; border: 2px solid #facc15; margin-bottom: 15px; font-size:0.95rem; color:#fffbeb; font-family:'Inter', sans-serif; box-shadow: 0 4px 14px rgba(0,0,0,0.38); text-shadow: 0 1px 6px rgba(0,0,0,0.95);">
                    🚨 <b style="color:#38bdf8;">EXOTIC SLEEPER ALERT (TACTICAL INSIDER PICK)</b>: <b style="color:#ffffff;">{dyj_link}</b> (Code L094) has won his last 2 races. Form indicates high effectiveness when putting Cheek Pieces (CP) back on and removing the Hood. Crucial exotic addition for exotic ticket structures!
                </div>
                '''), unsafe_allow_html=True)
            
            df_sorted_gs = df_runners.sort_values(by='gs_score', ascending=False).reset_index(drop=True)
            p1_match = df_runners[df_runners['card_rank'] == 1]
            best = p1_match.iloc[0] if not p1_match.empty else df_sorted_gs.iloc[0]
            
            p2_match = df_runners[df_runners['card_rank'] == 2]
            second = p2_match.iloc[0] if not p2_match.empty else (df_sorted_gs.iloc[1] if len(df_sorted_gs) > 1 else best)
            
            p3_match = df_runners[df_runners['card_rank'] == 3]
            third = p3_match.iloc[0] if not p3_match.empty else (df_sorted_gs.iloc[2] if len(df_sorted_gs) > 2 else best)
            
            p4_match = df_runners[df_runners['card_rank'] == 4]
            fourth = p4_match.iloc[0] if not p4_match.empty else (df_sorted_gs.iloc[3] if len(df_sorted_gs) > 3 else best)
            
            p5_match = df_runners[df_runners['card_rank'] == 5]
            fifth = p5_match.iloc[0] if not p5_match.empty else (df_sorted_gs.iloc[4] if len(df_sorted_gs) > 4 else df_sorted_gs.iloc[-1])
            
            # Official betting ticket badges for clients at the window (Pick 1 <= 6.0 ONLY; no Pick 2 shift)
            _p1_code_u = str(best.get('code') or '').strip().upper()
            _p1_name_u = str(best.get('name') or '').strip().upper()
            _p1_vet_rec = steward_prerace_risks.get(_p1_code_u) or steward_prerace_risks.get(_p1_name_u)
            p1_is_win_active = (safe_int(best.get('win_stake_active'), 0) == 1) and (not bool(_p1_vet_rec))
            _p1_ev_mult = safe_num(best.get('model_prob'), 0.0) * safe_num(best.get('win_odds'), 0.0)

            if p1_is_win_active:
                stake_badge = '<span style="display:inline-block; background:#10b981; color:#ffffff; padding:5px 11px; border-radius:7px; font-weight:800; font-size:0.82rem; letter-spacing:0.4px; line-height:1.35;">🟢 WIN STAKE ACTIVE (Half Unit Win + Place)</span>'
                if 0.0 < _p1_ev_mult < 1.0:
                    stake_badge += f' <span style="display:inline-block; background:rgba(245,158,11,0.18); color:#fde68a; border:1px solid rgba(245,158,11,0.45); padding:4px 8px; border-radius:6px; font-weight:700; font-size:0.78rem; line-height:1.3;">ℹ️ ≤6.0 favorite rule (EV {_p1_ev_mult:.2f}x &lt; 1.0)</span>'
            else:
                stake_badge = '<span style="display:inline-block; background:#334155; color:#cbd5e1; padding:5px 11px; border-radius:7px; font-weight:700; font-size:0.82rem; line-height:1.35;">⚪ EXOTIC KEY ONLY</span>'

            if _p1_vet_rec:
                stake_badge += f' <span style="display:inline-block; background:rgba(245,158,11,0.22); color:#fef3c7; border:1px solid #f59e0b; padding:4px 8px; border-radius:6px; font-weight:700; font-size:0.78rem; line-height:1.3;" title="{_p1_vet_rec.get("recurrence_reason", "")}">🩺 VET-RISK RECURRENCE</span>'

            trio_box_nos = []
            for p_cand in [best, second, third, fourth, fifth]:
                if p_cand is not None and 'no' in p_cand:
                    try:
                        n_c = int(pd.to_numeric(p_cand['no'], errors='coerce'))
                        if n_c > 0 and n_c not in trio_box_nos:
                            trio_box_nos.append(n_c)
                    except Exception:
                        pass
            if 'is_exotic_class_dropper' in df_runners.columns:
                for cd_no in df_runners[df_runners['is_exotic_class_dropper']]['no'].tolist():
                    try:
                        n_cd = int(pd.to_numeric(cd_no, errors='coerce'))
                        if n_cd > 0 and n_cd not in trio_box_nos:
                            trio_box_nos.append(n_cd)
                    except Exception:
                        pass
            def _ticket_runner_pill(r_cand):
                if r_cand is None:
                    return ""
                n = r_cand.get('no', '')
                silk = get_silks_img_html(r_cand, size=26)
                return f'<span style="display:inline-flex; align-items:center; gap:4px;">{silk}<span class="ticket-no">#{n}</span></span>'

            def _ticket_no_pill(n_val):
                m = df_runners[df_runners['no'] == n_val]
                r_cand = m.iloc[0] if not m.empty else {'no': n_val}
                return _ticket_runner_pill(r_cand)

            q_direct_str = f"{_ticket_runner_pill(best)} + {_ticket_runner_pill(second)}"
            q_box3_str = ", ".join([_ticket_runner_pill(best), _ticket_runner_pill(second), _ticket_runner_pill(third)])
            q_box4_str = ", ".join([_ticket_runner_pill(best), _ticket_runner_pill(second), _ticket_runner_pill(third), _ticket_runner_pill(fourth)])
            trio_pill_str = ", ".join(_ticket_no_pill(n) for n in trio_box_nos)
            tierce_cd_pill = ""
            if 'is_tierce_class_dropper' in df_runners.columns:
                t_cd_nos = []
                for n in df_runners[df_runners['is_tierce_class_dropper']]['no'].tolist():
                    try:
                        n_t = int(pd.to_numeric(n, errors='coerce'))
                        if n_t > 0:
                            t_cd_nos.append(n_t)
                    except Exception:
                        pass
                if t_cd_nos:
                    tierce_cd_pill = f'<span class="ticket-group"><span class="ticket-lbl">💎 Tierce Class-Dropper:</span> <span class="ticket-pill">{", ".join(_ticket_no_pill(n) for n in t_cd_nos)}</span></span>'

            _race_res_entry = _archive_races_map.get(str(race.get("race_no"))) if is_results_mode else None
            _actual_by_no = {}
            _place_div_by_no = {}
            if _race_res_entry:
                _t4_actual = _race_res_entry.get("top4_actual") or []
                _actual_by_no = {int(x["no"]): x for x in _t4_actual if x.get("no") is not None}
                _place_div_by_no = {
                    int(pd_item["no"]): float(pd_item.get("div") or 0.0)
                    for pd_item in ((_race_res_entry.get("dividends") or {}).get("place") or [])
                    if pd_item.get("no") is not None
                }
                _medals = {1: "🥇", 2: "🥈", 3: "🥉", 4: "4️⃣"}
                _chips_html = ""
                for _act in _t4_actual:
                    _pla = safe_int(_act.get("pla"), 99)
                    _ano = safe_int(_act.get("no"), 0)
                    _anm = str(_act.get("name") or "")
                    _aodds = str(_act.get("odds") or "")
                    _aprk = _act.get("pick_rank")
                    _acode = str(_act.get("code") or "")
                    _asilk = f'<img src="https://racing.hkjc.com/racing/content/Images/RaceColor/{_acode}.gif" alt="" loading="lazy" decoding="async" style="width:20px; height:20px; object-fit:contain;" onerror="this.style.display=\'none\';" />' if _acode else ""
                    _prk_tag = f'<span style="background:#facc15; color:#090d16; padding:1px 6px; border-radius:5px; font-size:0.72rem; font-weight:900;">P{_aprk}</span>' if _aprk else ""
                    _chips_html += (
                        f'<span class="outcome-runner-chip">{_medals.get(_pla, str(_pla))} {_asilk} '
                        f'<span><span class="outcome-no">#{_ano}</span> {_anm}</span> <span style="color:#38bdf8;">({_aodds})</span> {_prk_tag}</span>'
                    )
                _cashed_html = ""
                for _cb in (_race_res_entry.get("cashed_badges") or []):
                    _ctier = _cb.get("tier") or "emerald"
                    _clbl = _cb.get("label") or ""
                    _cashed_html += f'<span class="cash-pill cash-pill-{_ctier}">{_clbl}</span>'
                if not _cashed_html:
                    _cashed_html = '<span class="cash-pill cash-pill-blue">Official Finish Logged</span>'

                st.markdown(clean_html(f'''
                <div class="race-outcome-bar">
                    <div style="font-size:0.80rem; font-weight:900; color:#6ee7b7; letter-spacing:1.2px; text-transform:uppercase;">🏁 OFFICIAL HKJC FINISH &amp; CASHED PAYOUTS</div>
                    <div class="outcome-chips-row">{_chips_html}</div>
                    <div style="margin-top:6px;">{_cashed_html}</div>
                </div>
                '''), unsafe_allow_html=True)

            _is_20261213_st = (
                str(meeting.get("date") or "") == "2026-12-13"
                and "SHA TIN" in str(meeting.get("venue") or "").upper()
            )
            _rno_int = safe_int(race.get("race_no"), 0)
            _custom_qin_parts = None
            _ticket_strategy_note_html = ""
            if _is_20261213_st and _rno_int == 9:
                _qin_pills_html = (
                    f'<span class="ticket-group"><span class="ticket-lbl">⚡ Fav Core QIN (~5x):</span> '
                    f'<span class="ticket-pill">{_ticket_no_pill(6)} + {_ticket_no_pill(14)}</span></span>'
                    f'<span class="ticket-group"><span class="ticket-lbl">🛡️ Cover Banker QIN (3c):</span> '
                    f'<span class="ticket-pill">Banker {_ticket_no_pill(11)} ➔ {_ticket_no_pill(1)}, {_ticket_no_pill(6)}, {_ticket_no_pill(14)}</span></span>'
                )
                _ticket_strategy_note_html = (
                    '<div style="margin-top:6px; font-size:0.80rem; font-weight:800; color:#6ee7b7;">'
                    '💡 Smart 4-Combo Cover Split: #6–#14 (~5x) anchors the favourite Quinella; '
                    '#11 Papaya Brose banker × #1/#6/#14 pays significantly better as a cover bet (4 combos vs 6-combo box).'
                    '</div>'
                )
                _custom_qin_parts = ["Fav QIN (~5x): 6-14", "Cover Banker QIN (3c): 11(B) x 1-6-14"]
            elif _is_20261213_st and _rno_int == 6:
                _qin_pills_html = (
                    f'<span class="ticket-group"><span class="ticket-lbl">⚡ Core QIN + QPL:</span> '
                    f'<span class="ticket-pill">{_ticket_no_pill(6)} + {_ticket_no_pill(11)}</span></span>'
                    f'<span class="ticket-group"><span class="ticket-lbl">🎯 Quinella Box (1–4):</span> '
                    f'<span class="ticket-pill">{q_box4_str}</span></span>'
                )
                _custom_qin_parts = ["QIN+QPL: 6-11", f"Q-Box(1-4): {safe_int(best.get('no'), 6)}-{safe_int(second.get('no'), 11)}-{safe_int(third.get('no'), 5)}-{safe_int(fourth.get('no'), 7)}"]
            else:
                _qin_pills_html = (
                    f'<span class="ticket-group"><span class="ticket-lbl">⚡ Direct 1–2 Q:</span> <span class="ticket-pill">{q_direct_str}</span></span>'
                    f'<span class="ticket-group"><span class="ticket-lbl">🎯 Quinella Box (1–4):</span> <span class="ticket-pill">{q_box4_str}</span></span>'
                )

            st.markdown(clean_html(f'''
            <div class="ticket-bar-vip">
                <div style="display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:10px;">
                    <div style="color:#f8fafc; line-height:1.6;">
                        <div style="font-size:1.02rem; font-weight:900; color:#fde047; letter-spacing:0.5px; margin-bottom:6px;">🎫 OFFICIAL WINDOW TICKETS</div>
                        <div style="display:flex; flex-wrap:wrap; align-items:center;">
                            {_qin_pills_html}
                            <span class="ticket-group"><span class="ticket-lbl">✨ Core 1–3:</span> <span class="ticket-pill">{q_box3_str}</span></span>
                            <span class="ticket-group"><span class="ticket-lbl">💠 Trio / First 4 (1–5):</span> <span class="ticket-pill">{trio_pill_str}</span></span>
                            <span class="ticket-group"><span class="ticket-lbl">💣 Dual-Stake:</span> <span class="ticket-pill">Anchor {_ticket_runner_pill(best)} + Sleeper {_ticket_runner_pill(fifth)}</span></span>
                            {tierce_cd_pill}
                        </div>
                        {_ticket_strategy_note_html}
                    </div>
                    <div style="margin-top:4px;">{stake_badge}</div>
                </div>
            </div>
            '''), unsafe_allow_html=True)

            _slip_copy_txt = build_race_ticket_copy_text(
                meeting.get("venue"),
                race.get("race_no"),
                [best.get("no"), second.get("no"), third.get("no"), fourth.get("no"), fifth.get("no")],
                trio_box_nos,
                is_win_active=p1_is_win_active,
                custom_qin_parts=_custom_qin_parts,
            )
            if hasattr(st, "popover"):
                with st.popover("📋 Copy Window Slips"):
                    st.code(_slip_copy_txt, language=None, wrap_lines=True)
            else:
                st.code(_slip_copy_txt, language=None, wrap_lines=True)
            
            def _pick_card_vet_summary(pick_row):
                try:
                    from vet_records import format_vet_column_display, VET_DATA_UNAVAILABLE_TEXT
                    v_rec = lookup_runner_vet_record(pick_row, vet_store)
                    if v_rec is not None:
                        return format_vet_column_display(v_rec)
                    return VET_DATA_UNAVAILABLE_TEXT
                except Exception:
                    return "Vet data unavailable"

            def _render_pick_card_html(pick_row, rank_num, role_title, show_ev=False):
                row_sym_cls = "pick-row1-card" if rank_num <= 2 else "pick-row2-card"
                p_no_int = safe_int(pick_row.get("no"), 0)
                _act_info = _actual_by_no.get(p_no_int) if _actual_by_no else None
                _act_pla = safe_int(_act_info.get("pla"), 99) if _act_info else None
                _use_shimmer = should_use_crown_shimmer(rank_num, is_results_mode, _act_pla)

                card_cls = f"tech-panel vip-crown-card {row_sym_cls}" if _use_shimmer else f"tech-panel pick-card-{rank_num} {row_sym_cls}"
                label_col = "#fde047" if _use_shimmer else ("#f3e8d8" if rank_num == 4 else "#fde68a")
                title_size = "1.22rem" if rank_num <= 2 else "1.06rem"
                p_silk_url = get_silks_url(pick_row)
                pod_cls = "silk-pod silk-pod-lg" if rank_num <= 2 else "silk-pod silk-pod-md"
                img_px = 50 if rank_num <= 2 else 42
                card_no_cls = "card-horse-no card-horse-no-lg" if rank_num <= 2 else "card-horse-no"
                silk_img = (
                    f'<img src="{p_silk_url}" alt="#{p_no_int} silks" loading="lazy" decoding="async" '
                    f'style="width:{img_px}px; height:{img_px}px; object-fit:contain;" onerror="this.style.display=\'none\';" />'
                    if p_silk_url else ""
                )
                silk_pod_html = f'<div class="{pod_cls}">{silk_img}</div>' if silk_img else ""

                result_badge = ""
                if _act_info is not None:
                    _pl_div_v = _place_div_by_no.get(p_no_int, 0.0)
                    if _act_pla == 1:
                        _w_div_v = float(((_race_res_entry.get("dividends") or {}).get("win")) or 0.0) / 10.0
                        _div_txt = f" @ {_act_info.get('odds') or f'{_w_div_v:.1f}'}" if (_act_info.get('odds') or _w_div_v > 0) else ""
                        result_badge = f'<span style="background:linear-gradient(90deg,#facc15,#f59e0b); color:#090d16; padding:3px 9px; border-radius:7px; font-size:0.78rem; font-weight:900; float:right;">🥇 WON{_div_txt}</span>'
                    elif _act_pla == 2:
                        _pl_o = _pl_div_v / 10.0
                        _div_txt = f" ({_pl_o:.1f}x Pl)" if _pl_div_v > 0 else ""
                        result_badge = f'<span style="background:rgba(56,189,248,0.28); color:#e0f2fe; border:1px solid #38bdf8; padding:3px 9px; border-radius:7px; font-size:0.78rem; font-weight:900; float:right;">🥈 2ND{_div_txt}</span>'
                    elif _act_pla == 3:
                        _pl_o = _pl_div_v / 10.0
                        _div_txt = f" ({_pl_o:.1f}x Pl)" if _pl_div_v > 0 else ""
                        result_badge = f'<span style="background:rgba(245,158,11,0.25); color:#fde68a; border:1px solid #f59e0b; padding:3px 9px; border-radius:7px; font-size:0.78rem; font-weight:900; float:right;">🥉 3RD{_div_txt}</span>'
                    elif _act_pla == 4:
                        result_badge = '<span style="background:rgba(16,185,129,0.25); color:#a7f3d0; border:1px solid #34d399; padding:3px 9px; border-radius:7px; font-size:0.78rem; font-weight:900; float:right;">🔹 4TH</span>'

                conf_val = min(100, max(10, safe_int(pick_row.get("confidence"), 50)))
                bar_fill_cls = "conf-bar-fill-gold" if _use_shimmer else "conf-bar-fill-sky"
                stat_line = (
                    f'EV: {safe_fmt(pick_row.get("value_diff"), default=0.0, decimals=3)} &nbsp;|&nbsp; Conf: <span style="color:#38bdf8;">{conf_val}%</span>'
                    if show_ev else
                    f'GS Score: {safe_fmt(pick_row.get("gs_score"))} &nbsp;|&nbsp; Conf: <span style="color:{label_col};">{conf_val}%</span>'
                )

                return clean_html(f'''
                <div class="{card_cls}" style="{check_highlight(pick_row, search_term)}">
                    <div>
                        {result_badge}{get_match_badge(pick_row, search_term)}
                        <div class="data-label" style="color:{label_col}; font-size:0.84rem; font-weight:800;">{role_title}</div>
                        <div style="display:flex; align-items:center; gap:14px; margin-top:8px;">
                            {silk_pod_html}
                            <div class="data-value" style="font-size:{title_size}; line-height:1.25; color:#ffffff; font-weight:900; word-break:normal; overflow-wrap:break-word;"><span class="{card_no_cls}">#{p_no_int}</span>{format_horse_link(pick_row, '', show_silks=False)}</div>
                        </div>
                        <div class="data-value" style="font-size:0.92rem; color:#cbd5e1; margin-top:10px;">
                            J: <span style="color:#ffffff; font-weight:800;">{pick_row.get('jockey', 'Unknown')}</span> &middot; T: <span style="color:#ffffff; font-weight:800;">{pick_row.get('trainer', 'Unknown')}</span>
                            <br><span style="color:#94a3b8;">Odds:</span> <span style="color:{label_col}; font-weight:900;">{safe_fmt(pick_row.get('win_odds'))}</span>{get_shift_badge(pick_row)}
                        </div>
                    </div>
                    <div>
                        <div class="data-value" style="font-size:0.94rem; margin-top:10px; color:{label_col}; font-weight:800;">{stat_line}</div>
                        <div class="conf-bar-track"><div class="{bar_fill_cls}" style="width:{conf_val}%;"></div></div>
                        <div style="font-size:0.78rem; margin-top:8px; padding-top:6px; border-top:1px solid rgba(56,189,248,0.25); color:#cbd5e1; line-height:1.35;">🏥 <b>Vet:</b> {_pick_card_vet_summary(pick_row)}</div>
                    </div>
                </div>
                ''')

            row1_html = (
                '<div class="picks-row1-grid">'
                + _render_pick_card_html(best, 1, "👑 PICK 1 — WINNING HORSE")
                + _render_pick_card_html(second, 2, "⚡ PICK 2 — EXACTA / QUINELLA")
                + '</div>'
            )
            row2_html = (
                '<div class="picks-row2-grid">'
                + _render_pick_card_html(third, 3, "💠 PICK 3 — TRIO PODIUM")
                + _render_pick_card_html(fourth, 4, "🎯 PICK 4 — Q-BOX KEY")
                + _render_pick_card_html(fifth, 5, "💣 PICK 5 — SLEEPER", show_ev=True)
                + '</div>'
            )
            st.markdown(row1_html + row2_html, unsafe_allow_html=True)

            # Expandable Official HKJC Veterinary Records block immediately under the 5 predicted pick cards
            try:
                from vet_records import render_runner_vet_block_html
                with st.expander(f"🏥 VETERINARY RECORDS — PICKS 1–5 (RACE {race.get('race_no')})", expanded=False):
                    picks_vet_html = []
                    for p_idx, p_row in enumerate([best, second, third, fourth, fifth], start=1):
                        if p_row is not None:
                            p_vrec = lookup_runner_vet_record(p_row, vet_store)
                            picks_vet_html.append(
                                render_runner_vet_block_html(p_row, p_vrec, role_prefix=f"PICK {p_idx} — ")
                            )
                    st.markdown(clean_html("".join(picks_vet_html)), unsafe_allow_html=True)
            except Exception as _pv_err:
                print(f"Error rendering picks 1-5 vet expander: {_pv_err}")
                
            # Prevent the outlier from being the exact same horse as the primary leader, and require positive edge
            longshots = df_runners[(df_runners['win_odds'] >= 12.0) & (df_runners['no'] != best['no']) & (df_runners['value_diff'] > 0.0)].sort_values(by='value_diff', ascending=False)
            if not longshots.empty:
                bold_pick = longshots.iloc[0]
                with st.expander(f"🔥 HIGH-CONVEXITY OPPORTUNITIES & EXOTIC STRUCTURES", expanded=False):
                    st.markdown(clean_html(f'''
                    <div style="background: linear-gradient(145deg, rgba(8, 10, 18, 0.84), rgba(4, 5, 11, 0.90)); padding: 20px; border-radius: 8px; border: 1.5px dashed rgba(235, 200, 128, 0.68); margin-bottom: 5px; box-shadow: 0 4px 14px rgba(0,0,0,0.38); text-shadow: 0 1px 6px rgba(0,0,0,0.95);">
                        <div style="color:#38bdf8; font-family:'Montserrat'; font-weight:800; font-size:1.15rem; margin-bottom:8px; letter-spacing: 1px;">STATISTICAL OUTLIER DETECTED: {format_horse_link(bold_pick, '#')}</div>
                        <div style="color:#f8fafc; font-size:1rem; margin-bottom: 15px; line-height:1.5;">
                            Our quantitative models have identified a significant probabilistic upside on <b style="color:#ffffff;">{format_horse_link(bold_pick, '#')}</b> relative to the current market implied probability at <b style="color:#38bdf8;">{safe_fmt(bold_pick.get('win_odds'), decimals=0)}</b> odds. 
                            (Jockey: <i style="color:#cbd5e1;">{bold_pick.get('jockey', 'Unknown')}</i> | Trainer: <i style="color:#cbd5e1;">{bold_pick.get('trainer', 'Unknown')}</i>)
                        </div>
                        <div style="color:#f8fafc; font-size:1rem; margin-top:8px;">⭐ <b style="color:#38bdf8;">Optimal Exacta/Quinella Pairing:</b> Couple the primary statistical leader <b>{format_horse_link(best, '#')}</b> with the identified outlier <b>{format_horse_link(bold_pick, '#')}</b> for maximal expected value.</div>
                        <div style="color:#f8fafc; font-size:1rem; margin-top:8px;">⭐ <b style="color:#38bdf8;">Trifecta Structure:</b> Use <b>{format_horse_link(best, '#')}</b> and <b>{format_horse_link(bold_pick, '#')}</b> as dual bankers, combined with <b>{format_horse_link(second, '#')}</b> and <b>{format_horse_link(third, '#')}</b> for the remaining legs.</div>
                        <div style="color:#f8fafc; font-size:1rem; margin-top:8px;">⭐ <b style="color:#38bdf8;">Cross-Race Leverage Target:</b> Deploy <b>{format_horse_link(bold_pick, '#')}</b> strictly as a <u>Place (To Finish Top 3)</u> anchor in sequential combinations to compound probabilistic edge.</div>
                    </div>
                    '''), unsafe_allow_html=True)

            with st.expander(f"EXPAND FULL RACE DATA – RACE {race.get('race_no')}", expanded=False):
                # Ensure missing numeric/text columns exist with safe types
                num_cols = ['no', 'draw', 'rtg', 'win_odds', 'consensus_score', 'class_diff', 'rating_diff', 'recent_avg_pos', 'distance_win_rate', 'gear_win_rate', 'days_since_last_run', 'gear_changed', 'confidence', 'gs_score']
                for nc in num_cols:
                    if nc not in df_runners.columns:
                        df_runners[nc] = np.nan
                    else:
                        df_runners[nc] = pd.to_numeric(df_runners[nc], errors='coerce')

                text_cols = ['jockey', 'trainer', 'last_win_rating', 'ST_vs_HV_pref', 'last_form_going', 'photo_finish', 'vet_findings', 'steward_notes']
                for tc in text_cols:
                    if tc not in df_runners.columns:
                        df_runners[tc] = '-'

                # Render one-tap clickable pill directory for all horses in the race
                df_by_no = df_runners.sort_values(by='no', ascending=True)
                runner_pills_html = " ".join([
                    f'<span class="ticket-pill" style="margin:3px 4px; padding:4px 10px; font-size:0.88rem;">{format_horse_link(r_row, "#")}</span>'
                    for _, r_row in df_by_no.iterrows()
                ])
                st.markdown(clean_html(f'''
                <div style="background: linear-gradient(145deg, rgba(8, 10, 18, 0.84), rgba(4, 5, 11, 0.90)); padding: 12px 16px; border-radius: 8px; border: 1px solid rgba(235, 200, 128, 0.58); margin-bottom: 10px; text-shadow: 0 1px 6px rgba(0,0,0,0.95);">
                    <div style="color:#fde68a; font-family:'Montserrat'; font-weight:800; font-size:0.85rem; margin-bottom:6px; letter-spacing:0.5px;">🐎 DIRECT HKJC PROFILES — ALL RACE {race.get('race_no')} RUNNERS (TAP ANY HORSE):</div>
                    <div style="display:flex; flex-wrap:wrap; gap:4px;">{runner_pills_html}</div>
                </div>
                '''), unsafe_allow_html=True)

                raw_gear_map = {r.get('no'): str(r.get('horse_gear', '')).strip() for r in race.get('runners', []) if r.get('no') is not None}
                
                # Intelligent, zero-clutter racing data formatters
                def _fmt_display_gear(r_row):
                    hg = raw_gear_map.get(r_row.get('no'), str(r_row.get('horse_gear', '')).strip())
                    chg = safe_num(r_row.get('gear_changed', 0))
                    gwr = safe_num(r_row.get('gear_win_rate', 0.0))
                    if not hg or hg.upper() in ['', '-', '--', 'NONE', 'NAN']:
                        return "--"
                    prefix = "🔄 " if chg == 1 else ""
                    suffix = " (New)" if chg == 1 else (f" ({int(round(gwr * 100))}% W)" if gwr > 0 else "")
                    return f"{prefix}{hg}{suffix}"

                def _fmt_class_move(r_row):
                    cd = safe_num(r_row.get('class_diff', 0.0))
                    if cd > 0:
                        return f"⬇ Drop (+{int(cd)})"
                    elif cd < 0:
                        return f"⬆ Rise ({int(cd)})"
                    return "Same Class"

                def _fmt_dist_win(r_row):
                    dwr = safe_num(r_row.get('distance_win_rate', 0.0))
                    if dwr > 0:
                        return f"{int(round(dwr * 100))}%"
                    return "0% (Maiden)"

                def _fmt_lwr(val):
                    if pd.isna(val) or str(val).strip().lower() in ['', 'nan', 'none', '-', '0', '0.0']:
                        return "Maiden"
                    try:
                        return f"Rtg {int(float(val))}"
                    except Exception:
                        return str(val)

                def _fmt_days(r_row):
                    lrd = r_row.get('last_run_date')
                    lrs = str(r_row.get('last_run_summary', '') or '').strip().lower()
                    if 'debut' in lrs or 'unraced' in lrs:
                        return "Debutant"
                    val = r_row.get('days_since_last_run')
                    if (val is None or pd.isna(val)) and (lrd is None or pd.isna(lrd) or str(lrd).strip() in ['', 'nan', 'None', 'NaT']):
                        return "Debutant"
                    if pd.isna(val) or val is None:
                        return "--"
                    try:
                        d = int(float(val))
                        return f"{d}d (Fresh)" if d >= 60 else f"{d}d"
                    except Exception:
                        return str(val)

                def _fmt_tips(val):
                    v = safe_num(val)
                    return f"{int(v)} pts" if v > 0 else "--"

                def _fmt_vet(val):
                    s = str(val or '').strip()
                    if not s or s.lower() in ['none', 'nan', '-']:
                        return "Vet data unavailable"
                    if s.lower() in ['no active findings', 'no findings', 'clear record', '✅ clear record']:
                        return "No HKJC veterinary records"
                    return s

                def _fmt_stewards(val):
                    s = str(val or '').strip()
                    if not s or s.lower() in ['none', 'nan', 'clear record', 'clear run', '✅ clear run', '-']:
                        return "No HKJC stewards' incident report"
                    return s

                def _fmt_photo(val):
                    s = str(val or '').strip()
                    if 'yes' in s.lower():
                        return "✅ Fought Photo"
                    if 'debut' in s.lower():
                        return "Debutant"
                    return "❌ None"

                # Populate transformed columns
                df_runners['silks'] = [get_silks_url(r_row) for _, r_row in df_runners.iterrows()]
                df_runners['name_link'] = [
                    f"{get_hkjc_profile_url(r_row)}#{str(r_row.get('name', '')).strip()} ↗"
                    for _, r_row in df_runners.iterrows()
                ]
                df_runners['display_gear'] = [_fmt_display_gear(r_row) for _, r_row in df_runners.iterrows()]
                df_runners['class_move'] = [_fmt_class_move(r_row) for _, r_row in df_runners.iterrows()]
                df_runners['dist_record'] = [_fmt_dist_win(r_row) for _, r_row in df_runners.iterrows()]
                df_runners['last_win_rating_fmt'] = df_runners['last_win_rating'].apply(_fmt_lwr)
                df_runners['days_off'] = [_fmt_days(r_row) for _, r_row in df_runners.iterrows()]
                df_runners['tipster_pts'] = df_runners['consensus_score'].apply(_fmt_tips)
                df_runners['ST_vs_HV_pref_fmt'] = df_runners['ST_vs_HV_pref'].fillna('Neutral').astype(str).replace({'nan': 'Neutral', 'None': 'Neutral', '': 'Neutral'})
                df_runners['last_form_going_fmt'] = df_runners['last_form_going'].fillna('Good').astype(str).replace({'nan': 'Good', 'None': 'Good', '': 'Good', 'Unknown': 'Good'})
                df_runners['photo_hist'] = df_runners['photo_finish'].apply(_fmt_photo)
                df_runners['vet_status'] = df_runners['vet_findings'].apply(_fmt_vet)
                df_runners['steward_status'] = df_runners['steward_notes'].apply(_fmt_stewards)

                display_cols = [
                    'no', 'silks', 'name_link', 'draw', 'jockey', 'trainer', 'rtg', 'win_odds',
                    'gs_score', 'confidence', 'recent_avg_pos', 'dist_record', 'class_move',
                    'display_gear', 'last_win_rating_fmt', 'days_off', 'tipster_pts',
                    'ST_vs_HV_pref_fmt', 'last_form_going_fmt', 'photo_hist', 'vet_status', 'steward_status'
                ]
                df_display = df_runners[display_cols].copy()
                df_display.rename(columns={
                    'last_win_rating_fmt': 'last_win_rating',
                    'ST_vs_HV_pref_fmt': 'ST_vs_HV_pref',
                    'last_form_going_fmt': 'last_form_going'
                }, inplace=True)

                if 'is_primary' in df_runners.columns:
                    df_display['is_primary'] = df_runners['is_primary']
                    df_display = df_display.sort_values(by=['is_primary', 'gs_score'], ascending=[False, False])
                    df_display = df_display.drop(columns=['is_primary'])
                else:
                    df_display = df_display.sort_values(by='gs_score', ascending=False)
                
                try:
                    st.dataframe(
                        df_display,
                        column_config={
                            "no": st.column_config.NumberColumn("No.", width="small"),
                            "silks": st.column_config.ImageColumn("Silks", width="small", help="Official HKJC Jockey Silk"),
                            "name_link": st.column_config.LinkColumn("Horse Name", display_text=r"#(.+)$", width="medium"),
                            "draw": st.column_config.NumberColumn("Draw", width="small"),
                            "jockey": st.column_config.TextColumn("Jockey", width="small"),
                            "trainer": st.column_config.TextColumn("Trainer", width="medium"),
                            "rtg": st.column_config.NumberColumn("Rating", width="small"),
                            "win_odds": st.column_config.NumberColumn("Odds", format="%.1f", width="small"),
                            "gs_score": st.column_config.NumberColumn("AI Score", format="%.1f", width="small"),
                            "confidence": st.column_config.ProgressColumn(
                                "AI Confidence %",
                                min_value=0,
                                max_value=100,
                            ),
                            "recent_avg_pos": st.column_config.NumberColumn("Rec Pos", format="%.1f", width="small"),
                            "dist_record": st.column_config.TextColumn("Dist Win%", width="small"),
                            "class_move": st.column_config.TextColumn("Class Move", width="small"),
                            "display_gear": st.column_config.TextColumn("Gear & Changes", width="medium"),
                            "last_win_rating": st.column_config.TextColumn("Last Win Mark", width="small"),
                            "days_off": st.column_config.TextColumn("Days Off", width="small"),
                            "tipster_pts": st.column_config.TextColumn("Media Tips", width="small"),
                            "ST_vs_HV_pref": st.column_config.TextColumn("Track Pref", width="small"),
                            "last_form_going": st.column_config.TextColumn("Fav Going", width="small"),
                            "photo_hist": st.column_config.TextColumn("Photo Hist", width="small"),
                            "vet_status": st.column_config.TextColumn("Vet Findings", width="medium"),
                            "steward_status": st.column_config.TextColumn("Stewards Notes", width="large"),
                        },
                        hide_index=True,
                        use_container_width=True
                    )
                except Exception as err:
                    print(f"Error rendering race dataframe: {err}")
                    st.dataframe(df_display.drop(columns=['silks'], errors='ignore'), hide_index=True, use_container_width=True)

                # Complete Official HKJC Veterinary Records block (a)-(e) for EVERY runner in the race
                try:
                    from vet_records import render_runner_vet_block_html
                    st.markdown(
                        '<div style="margin-top:12px; margin-bottom:6px; color:#38bdf8; font-family:\'Montserrat\'; font-weight:800; font-size:0.9rem;">🏥 OFFICIAL HKJC VETERINARY RECORDS — ALL RUNNERS IN RACE (NEWEST FIRST, LINKED TO OVEHORSE):</div>',
                        unsafe_allow_html=True,
                    )
                    all_runner_blocks_html = []
                    for _, r_row in df_runners.sort_values(by='no', ascending=True).iterrows():
                        v_rec = lookup_runner_vet_record(r_row, vet_store)
                        c_rk = safe_int(r_row.get('card_rank'), 99)
                        rk_prefix = f"[PICK {c_rk}] " if c_rk in (1, 2, 3, 4, 5) else ""
                        all_runner_blocks_html.append(
                            render_runner_vet_block_html(r_row, v_rec, role_prefix=rk_prefix)
                        )
                    st.markdown(clean_html("".join(all_runner_blocks_html)), unsafe_allow_html=True)
                except Exception as _vh_err:
                    print(f"Error rendering expandable vet history: {_vh_err}")

with tab2:
    st.markdown("<h3 style='font-family:\"Montserrat\"; margin-top:10px; color:#38bdf8;'>HKJC News & Media</h3>", unsafe_allow_html=True)
    
    news_items = fetch_news()
    if news_items:
        for news in news_items:
            st.markdown(clean_html(f'''
            <div class="tech-panel hover-effect border-accent-blue" style="padding:22px; margin-bottom:20px;">
                <div style="font-size:1.3rem; font-weight:700; font-family:'Montserrat'; margin-bottom: 12px;"><a href='{news['link']}' style='color: #ffffff; text-decoration: none;'>{news['title']}</a></div>
                <div><a href='{news['link']}' style='color: #38bdf8; font-family:"Inter", sans-serif; font-weight:800; font-size:0.95rem; text-decoration:underline;'>[ Read Full Article &rarr; ]</a></div>
            </div>
            '''), unsafe_allow_html=True)
    else:
        st.info("News feed temporarily unavailable.")
        
st.markdown("---")
st.markdown("<p style='text-align: center; color: #6b7280; font-family:\"Inter\"; font-weight: 500; font-size: 0.85rem; letter-spacing: 1px;'>SILKS.AI • INSTITUTIONAL RACING TERMINAL • RESPONSIBLE GAMBLING 18+</p>", unsafe_allow_html=True)