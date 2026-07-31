"""Rapid Rescue linked-rider Streamlit interface for Sofiya and Nikita."""
from __future__ import annotations

import json
import math
import time
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import pydeck as pdk
import streamlit as st
import streamlit.components.v1 as components

from src.auth.auth_service import authenticate_user, get_linked_user
from src.common import load_config, osm_link, parse_utc, utc_now
from src.emergency.alert_service import create_manual_emergency, respond_i_am_safe
from src.emergency.workflow_worker import confirm_emergency
from src.runtime.database import init_db, query_all, query_one
from src.runtime.repositories import (
    create_ride, get_active_alert_for_user, get_active_global_ride,
    get_current_ride_for_user, mark_notification_read,
)
from src.storage.history_service import read_ride_history

BRAND_NAME = "Rapid Rescue"

st.set_page_config(page_title=BRAND_NAME, page_icon="🚑", layout="wide", initial_sidebar_state="collapsed")
init_db()
CONFIG = load_config()
DISPLAY_TZ = ZoneInfo(str(CONFIG.get("display_timezone", "Asia/Kolkata")))

st.markdown("""
<style>
:root {
  --rr-blue:#155EEF; --rr-blue-dark:#0F2B63; --rr-sky:#E9F4FF; --rr-sky-border:#B9DBFF;
  --rr-soft:#F4F7FB; --rr-green:#16A36A; --rr-red:#E84B4B; --rr-amber:#F59E0B; --rr-purple:#7C3AED;
}
.stApp { background: linear-gradient(180deg,#F8FAFD 0%,#F1F5FB 100%); }
.block-container { max-width: 1440px; padding-top: 1.2rem; padding-bottom: 2rem; }
[data-testid="stHeader"] { background: transparent; }
#MainMenu, [data-testid="stToolbar"], [data-testid="stStatusWidget"],
[data-testid="stHeaderActionElements"], [data-testid="stToolbarActions"], [data-testid="stAppDeployButton"], .stAppDeployButton { display:none !important; visibility:hidden !important; }
header [data-testid="stBaseButton-headerNoPadding"], button[kind="header"] { display:none !important; }

.rg-header { background:white; border:1px solid #E7ECF4; border-radius:20px; padding:16px 22px; box-shadow:0 8px 28px rgba(17,52,110,.07); display:flex; align-items:center; justify-content:space-between; margin-bottom:18px; }
.rg-brand { display:flex; align-items:center; gap:12px; }
.rg-title { font-size:24px; font-weight:800; color:#0E1F3D; line-height:1; }
.rg-subtitle { color:#6C7890; font-size:13px; margin-top:5px; }
.rg-connected { display:inline-flex; align-items:center; gap:7px; padding:8px 13px; border-radius:999px; background:#E9FBF3; color:#087A4D; font-weight:700; font-size:13px; }
.rg-dot { width:8px;height:8px;border-radius:50%;background:#10B981;box-shadow:0 0 0 4px rgba(16,185,129,.12); }
.rg-hero { background:linear-gradient(120deg,#1768FF 0%,#0D3C9C 100%); color:white; border-radius:26px; padding:28px 30px; box-shadow:0 16px 40px rgba(20,87,220,.24); margin:12px 0 20px; }
.rg-kicker { font-size:12px; letter-spacing:2px; font-weight:800; opacity:.86; }
.rg-hero-title { font-size:30px; font-weight:850; margin-top:8px; }
.rg-hero-copy { opacity:.90; margin-top:5px; }
.rg-card { background:white; border:1px solid #E7ECF4; border-radius:20px; padding:22px; box-shadow:0 8px 28px rgba(17,52,110,.06); min-height:124px; }
.rg-card-label { color:#748198; font-size:13px; margin-bottom:8px; }
.rg-card-value { color:#102449; font-weight:800; font-size:24px; }
.rg-card-sub { color:#7C879A; font-size:12px; margin-top:6px; }
.rg-success-banner { background:linear-gradient(110deg,#EAFBF4,#FFF); border:1px solid #C9F1DE; border-radius:18px; padding:18px; margin:12px 0 16px; }
.rg-info-banner { background:linear-gradient(110deg,#EEF6FF,#FFF); border:1px solid #D5E7FF; border-radius:18px; padding:18px; margin:12px 0 16px; }
.rg-status-step { background:white; border:1px solid #E7ECF4; border-radius:14px; padding:12px; text-align:center; min-height:76px; }
.rg-status-active { border-color:#7CA7FF; background:#EEF4FF; }
.rg-login-shell { max-width: 520px; margin: 3vh auto 0; }
.rg-login { background:white; border:1px solid #E7ECF4; border-radius:26px; padding:28px 28px 8px; box-shadow:0 24px 65px rgba(15,43,99,.10); }
.rg-login-title { font-size:36px; font-weight:850; color:#102449; text-align:center; margin-top:12px; }
.rg-login-copy { color:#738099; text-align:center; margin:8px 0 10px; }
.rg-logo-wrap { display:flex; justify-content:center; }
.stButton > button { border-radius:13px; font-weight:750; min-height:44px; background:#EAF2FF; color:#123B73; border:1px solid #BFD3F5; }
.stButton > button:hover { background:#DCEAFF; border-color:#8EB5F2; color:#0D356B; }
.stButton > button[kind="primary"] { background:linear-gradient(135deg,#1E6FE8,#1554B8); color:white; border-color:#1554B8; box-shadow:0 5px 16px rgba(21,84,184,.20); }
.stButton > button[kind="primary"]:hover { background:linear-gradient(135deg,#185FCB,#114A9F); color:white; }
.stButton > button:disabled { background:#F1F4F8 !important; color:#9AA5B4 !important; border-color:#D8DEE8 !important; box-shadow:none !important; }
a.rg-sky-link { display:inline-block; padding:10px 16px; border-radius:12px; background:#DDF0FF; color:#0E4B88 !important; text-decoration:none !important; font-weight:700; border:1px solid #B4D9FF; box-shadow:0 2px 8px rgba(80,161,255,.20); }
.rg-event-list { display:flex; flex-direction:column; gap:12px; }
.rg-event-card { background:#fff; border:1px solid #E7ECF4; border-radius:18px; padding:14px 16px; display:flex; align-items:flex-start; gap:12px; box-shadow:0 6px 22px rgba(17,52,110,.05); }
.rg-event-icon { width:42px; height:42px; border-radius:12px; display:flex; align-items:center; justify-content:center; font-size:22px; flex:0 0 auto; }
.rg-event-content { flex:1; }
.rg-event-top { display:flex; justify-content:space-between; align-items:flex-start; gap:10px; }
.rg-event-title { font-weight:800; color:#102449; font-size:16px; line-height:1.2; }
.rg-event-desc { color:#667085; font-size:13px; margin-top:4px; }
.rg-event-time { color:#8390A5; font-size:12px; margin-top:6px; }
.rg-badge { padding:5px 10px; border-radius:999px; font-size:11px; font-weight:800; white-space:nowrap; }
.rg-badge-critical { background:#FFE1E1; color:#D93025; }
.rg-badge-pending { background:#FFF2D6; color:#C27803; }
.rg-badge-alert { background:#EFE8FF; color:#6A3CE6; }
.rg-badge-success { background:#E7F7EC; color:#1B8E4B; }
.rg-badge-travel { background:#E5F0FF; color:#2667CC; }
.rg-badge-info { background:#EDF2F7; color:#4E5E78; }
.rg-alert-close-note { color:#667085; font-size:13px; text-align:center; margin-top:6px; }
</style>
""", unsafe_allow_html=True)


def brand_logo_html(size: int = 48) -> str:
    return f"""
    <svg width="{size}" height="{size}" viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg" style="display:block">
      <defs>
        <linearGradient id="rrGrad" x1="8" y1="8" x2="56" y2="56" gradientUnits="userSpaceOnUse">
          <stop stop-color="#31A8FF"/>
          <stop offset="1" stop-color="#155EEF"/>
        </linearGradient>
      </defs>
      <rect x="6" y="6" width="52" height="52" rx="16" fill="url(#rrGrad)"/>
      <path d="M32 17L43 21V30C43 38.5 38.1 44.7 32 47C25.9 44.7 21 38.5 21 30V21L32 17Z" fill="white" opacity="0.98"/>
      <path d="M24 31.5H28L30.8 27L33.4 35L36.2 30.5H40" stroke="#155EEF" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>
    """


def valid_coordinates(latitude: float, longitude: float) -> bool:
    return math.isfinite(latitude) and math.isfinite(longitude) and -90 <= latitude <= 90 and -180 <= longitude <= 180


def browser_location() -> dict[str, Any] | None:
    try:
        from streamlit_js_eval import get_geolocation
        result = get_geolocation(component_key="rapid_rescue_browser_geolocation")
        if result and isinstance(result, dict):
            coords = result.get("coords") or result
            lat, lon = float(coords.get("latitude")), float(coords.get("longitude"))
            accuracy = float(coords.get("accuracy") or 0.0)
            if valid_coordinates(lat, lon):
                return {"latitude": lat, "longitude": lon, "accuracy": accuracy, "source": "LIVE_BROWSER_GPS"}
    except Exception:
        return None
    return None


def format_utc(value: Any, include_date: bool = True) -> str:
    """Show stored UTC timestamps as simple local date/time for riders."""
    if value is None or value == "":
        return "—"
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    else:
        dt = parse_utc(str(value))
    if not dt:
        return str(value)
    local_dt = dt.astimezone(DISPLAY_TZ)
    return local_dt.strftime("%d %b %Y, %I:%M:%S %p") if include_date else local_dt.strftime("%I:%M:%S %p")


def friendly_status(status: str | None, rider_name: str = "Rider") -> str:
    mapping = {
        "RIDING": f"{rider_name} is riding",
        "WAITING_FOR_CONFIRMATION": "Safety check in progress",
        "EMERGENCY_CONFIRMED": "Emergency support is being arranged",
        "HOSPITAL_SELECTED": "Nearby hospital selected",
        "TRANSPORTING_TO_HOSPITAL": "On the way to the hospital",
        "EMERGENCY_RESOLVED": f"{rider_name} reached the hospital",
        "RIDE_COMPLETED": "Ride completed",
    }
    return mapping.get(status or "", "Ready to ride")


def _session_started_at() -> str:
    value = st.session_state.get("session_started_at")
    if not value:
        value = utc_now()
        st.session_state["session_started_at"] = value
    return str(value)


def get_session_focus_ride() -> dict[str, Any] | None:
    """Keep the current incident visible until logout, including after arrival."""
    active = get_active_global_ride()
    if active:
        st.session_state["session_focus_ride_id"] = active["ride_id"]
        return active

    focus_id = st.session_state.get("session_focus_ride_id")
    if focus_id:
        return query_one("SELECT * FROM active_rides WHERE ride_id=?", (focus_id,))

    # A linked incident may start while this browser tab is inactive. Recover
    # only a ride created during the current login session, never old history.
    candidate = query_one(
        """SELECT * FROM active_rides
           WHERE (rider_id=? OR linked_user_id=?) AND created_at>=?
           ORDER BY created_at DESC LIMIT 1""",
        (USER["user_id"], USER["user_id"], _session_started_at()),
    )
    if candidate:
        st.session_state["session_focus_ride_id"] = candidate["ride_id"]
    return candidate


def session_events(limit: int = 8) -> list[dict[str, Any]]:
    """Only show clear, non-duplicate events for the current login session."""
    focus = get_session_focus_ride()
    if not focus:
        return []
    raw = query_all(
        "SELECT * FROM workflow_events WHERE ride_id=? ORDER BY timestamp DESC LIMIT 50",
        (focus["ride_id"],),
    )
    result: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for event in raw:
        # The START_TRANSPORT transition is followed immediately by the real
        # ambulance status events, so hide that duplicate summary card.
        if str(event.get("new_state") or "") == "TRANSPORTING_TO_HOSPITAL" and str(event.get("trigger") or "") == "START_TRANSPORT":
            continue
        key = (str(event.get("new_state") or ""), str(event.get("trigger") or ""))
        if key in seen:
            continue
        seen.add(key)
        result.append(event)
        if len(result) >= int(limit):
            break
    return result


def session_notifications(unread_only: bool = False) -> list[dict[str, Any]]:
    """Hide historical alerts after re-login while preserving the active incident."""
    focus = get_session_focus_ride()
    read_filter = " AND is_read=0" if unread_only else ""
    if focus:
        return query_all(
            f"""SELECT * FROM user_notifications
                WHERE recipient_user_id=?{read_filter}
                  AND alert_id IN (SELECT alert_id FROM active_alerts WHERE ride_id=?)
                ORDER BY created_at DESC""",
            (USER["user_id"], focus["ride_id"]),
        )
    return query_all(
        f"""SELECT * FROM user_notifications
            WHERE recipient_user_id=?{read_filter} AND created_at>=?
            ORDER BY created_at DESC""",
        (USER["user_id"], _session_started_at()),
    )


def friendly_notification(note: dict[str, Any]) -> tuple[str, str]:
    status = note.get("status_code")
    title = note.get("title") or "Emergency update"
    message = note.get("message") or ""
    metadata = json.loads(note.get("metadata_json") or "{}") if isinstance(note, dict) else {}
    rider_name = metadata.get("rider_name") or "Your connected rider"
    mapping = {
        "EMERGENCY_CONFIRMED": (f"Emergency alert: {rider_name} needs help", f"{rider_name} did not respond in time. Help is being arranged now."),
        "HOSPITAL_LOOKUP_RETRYING": ("Finding nearby hospital", "A nearby hospital is being searched for your rider."),
        "HOSPITAL_IDENTIFIED": ("Nearby hospital selected", "A nearby hospital has been selected for the rider."),
        "AMBULANCE_NOTIFIED": ("Alert sent", "Hospital, ambulance and emergency contacts have been informed."),
        "AMBULANCE_EN_ROUTE": ("Ambulance on the way", "Help is on the way to the rider."),
        "AMBULANCE_ARRIVED": ("Ambulance arrived", "Help has reached the rider."),
        "PATIENT_ABOARD": ("Patient aboard", "The rider is now being taken to the hospital."),
        "TRANSPORTING_TO_HOSPITAL": ("Heading to hospital", "The rider is on the way to the selected hospital."),
        "REACHED_HOSPITAL": (title, "The rider has safely reached the hospital."),
    }
    return mapping.get(status, (title, message))


def event_view_model(event: dict[str, Any]) -> dict[str, str]:
    new_state = str(event.get("new_state") or "")
    trigger = str(event.get("trigger") or "")
    title = new_state.replace("_", " ").title()
    desc = "Ride activity updated."
    badge_class = "rg-badge-info"
    badge_label = "INFO"
    icon = "ℹ️"
    icon_bg = "#EEF2F7"
    icon_fg = "#4E5E78"

    if new_state == "WAITING_FOR_CONFIRMATION":
        title = "Safety Confirmation Pending"
        desc = "A possible impact was detected. Waiting for rider confirmation for 15 seconds."
        badge_class, badge_label, icon, icon_bg, icon_fg = "rg-badge-pending", "PENDING", "🔔", "#FFF4E0", "#C27803"
    elif new_state == "EMERGENCY_CONFIRMED":
        if trigger == "NO_RESPONSE_TIMEOUT":
            title = "No Response Received"
            desc = "The rider did not respond in time. Emergency support has been started."
            badge_class, badge_label, icon, icon_bg, icon_fg = "rg-badge-alert", "ALERT", "🛡️", "#F1EBFF", "#6A3CE6"
        else:
            title = "Emergency Confirmed"
            desc = "The rider asked for help."
            badge_class, badge_label, icon, icon_bg, icon_fg = "rg-badge-critical", "CRITICAL", "❗", "#FFE8E8", "#D93025"
    elif new_state == "HOSPITAL_SEARCHING":
        title = "Finding Nearby Hospital"
        desc = "Searching for the most suitable nearby hospital."
        badge_class, badge_label, icon, icon_bg, icon_fg = "rg-badge-pending", "PENDING", "🏥", "#F2F6FF", "#2667CC"
    elif new_state == "HOSPITAL_SELECTED":
        title = "Nearest Hospital Selected"
        desc = "A nearby hospital has been selected for emergency support."
        badge_class, badge_label, icon, icon_bg, icon_fg = "rg-badge-success", "SUCCESS", "🏥", "#EEF9F2", "#1B8E4B"
    elif new_state == "PARTNER_ALERTED":
        title = "Emergency Contacts Notified"
        desc = "The connected rider has been informed."
        badge_class, badge_label, icon, icon_bg, icon_fg = "rg-badge-success", "SUCCESS", "👤", "#EDF8F0", "#1B8E4B"
    elif new_state == "TRANSPORTING_TO_HOSPITAL":
        title = "Ambulance Notified"
        desc = "Transport support has been started."
        badge_class, badge_label, icon, icon_bg, icon_fg = "rg-badge-success", "SUCCESS", "🚑", "#EEF9F2", "#1B8E4B"
    elif new_state == "AMBULANCE_NOTIFIED":
        title = "Ambulance Notified"
        desc = "An ambulance has been informed about the emergency."
        badge_class, badge_label, icon, icon_bg, icon_fg = "rg-badge-success", "SUCCESS", "🚑", "#EEF9F2", "#1B8E4B"
    elif new_state == "AMBULANCE_EN_ROUTE":
        title = "Ambulance En Route"
        desc = "The ambulance is on the way to the rider."
        badge_class, badge_label, icon, icon_bg, icon_fg = "rg-badge-travel", "ON THE WAY", "🧭", "#EEF5FF", "#2667CC"
    elif new_state == "AMBULANCE_ARRIVED":
        title = "Ambulance Arrived"
        desc = "The ambulance has reached the rider."
        badge_class, badge_label, icon, icon_bg, icon_fg = "rg-badge-success", "SUCCESS", "🚑", "#EEF9F2", "#1B8E4B"
    elif new_state == "PATIENT_ABOARD":
        title = "Patient Aboard"
        desc = "The rider is now inside the ambulance."
        badge_class, badge_label, icon, icon_bg, icon_fg = "rg-badge-success", "SUCCESS", "🩺", "#EEF9F2", "#1B8E4B"
    elif new_state == "REACHED_HOSPITAL":
        title = "Reached Hospital"
        desc = "The rider has reached the hospital."
        badge_class, badge_label, icon, icon_bg, icon_fg = "rg-badge-success", "SUCCESS", "✅", "#EEF9F2", "#1B8E4B"
    elif new_state == "RIDING":
        title = "Ride Started" if trigger == "START_RIDE" else "Ride Resumed"
        desc = "The rider is travelling normally."
        badge_class, badge_label, icon, icon_bg, icon_fg = "rg-badge-info", "ACTIVE", "🛵", "#EEF2F7", "#4E5E78"
    elif new_state == "ALERT_CANCELLED":
        title = "Rider Confirmed Safety"
        desc = "The rider marked the alert as safe and continued the ride."
        badge_class, badge_label, icon, icon_bg, icon_fg = "rg-badge-success", "SAFE", "✅", "#EEF9F2", "#1B8E4B"
    elif new_state == "EMERGENCY_RESOLVED":
        title = "Emergency Resolved"
        desc = "Emergency support has been completed."
        badge_class, badge_label, icon, icon_bg, icon_fg = "rg-badge-success", "SUCCESS", "✅", "#EEF9F2", "#1B8E4B"

    return {
        "title": title,
        "description": desc,
        "badge_class": badge_class,
        "badge_label": badge_label,
        "icon": icon,
        "icon_bg": icon_bg,
        "icon_fg": icon_fg,
        "time": format_utc(event.get("timestamp")),
    }


def render_event_card(event: dict[str, Any]) -> None:
    view = event_view_model(event)
    st.markdown(
        f"""<div class="rg-event-card">
            <div class="rg-event-icon" style="background:{view['icon_bg']}; color:{view['icon_fg']}">{view['icon']}</div>
            <div class="rg-event-content">
              <div class="rg-event-top">
                <div>
                  <div class="rg-event-title">{view['title']}</div>
                  <div class="rg-event-desc">{view['description']}</div>
                  <div class="rg-event-time">{view['time']}</div>
                </div>
                <span class="rg-badge {view['badge_class']}">{view['badge_label']}</span>
              </div>
            </div>
          </div>""",
        unsafe_allow_html=True,
    )


def live_map(user_id: str, location: dict[str, Any] | None) -> None:
    focus_ride = get_session_focus_ride()
    points: list[dict[str, Any]] = []
    path: list[list[float]] = []
    if focus_ride:
        alert = query_one("SELECT * FROM active_alerts WHERE ride_id=? ORDER BY created_at DESC LIMIT 1", (focus_ride["ride_id"],))
        hospital = query_one("SELECT * FROM hospital_assignments WHERE ride_id=? ORDER BY assigned_at DESC LIMIT 1", (focus_ride["ride_id"],))
        tracking = query_one("SELECT * FROM active_tracking WHERE ride_id=?", (focus_ride["ride_id"],))
        predictions = query_all("SELECT longitude,latitude FROM predictions WHERE ride_id=? ORDER BY sequence_number DESC LIMIT 120", (focus_ride["ride_id"],))
        predictions.reverse()
        path = [[p["longitude"], p["latitude"]] for p in predictions]
        if alert and alert["alert_status"] not in {"ALERT_CANCELLED"}:
            points.append({"longitude": alert["accident_longitude"], "latitude": alert["accident_latitude"], "label": "Impact location", "color": [239,68,68], "radius": 30})
        if hospital:
            points.append({"longitude": hospital["longitude"], "latitude": hospital["latitude"], "label": hospital["hospital_name"], "color": [22,163,74], "radius": 32})
        current_lat = (tracking or {}).get("current_latitude", focus_ride["latest_latitude"])
        current_lon = (tracking or {}).get("current_longitude", focus_ride["latest_longitude"])
        points.append({"longitude": current_lon, "latitude": current_lat, "label": f"{focus_ride['rider_name']} live location", "color": [21,94,239], "radius": 24})
        if tracking and hospital:
            transport_points = query_all(
                "SELECT longitude,latitude FROM transport_points WHERE tracking_id=? ORDER BY sequence_number",
                (tracking["tracking_id"],),
            )
            path = [[p["longitude"], p["latitude"]] for p in transport_points]
            if not path:
                path = [[alert["accident_longitude"], alert["accident_latitude"]]]
            path.append([hospital["longitude"], hospital["latitude"]])
    elif location:
        points.append({"longitude": location["longitude"], "latitude": location["latitude"], "label": "Current location", "color": [21,94,239], "radius": 24})

    if not points:
        st.info("Allow location access or enter valid coordinates to display the map.")
        return
    layers = [pdk.Layer(
        "ScatterplotLayer", data=points, get_position="[longitude, latitude]", get_radius="radius",
        get_fill_color="color", pickable=True, radius_min_pixels=4, radius_max_pixels=14,
    )]
    if len(path) >= 2:
        layers.append(pdk.Layer("PathLayer", data=[{"path": path}], get_path="path", get_width=5, width_min_pixels=3, get_color=[26,115,232]))
    center = points[-1]
    st.pydeck_chart(
        pdk.Deck(
            layers=layers,
            initial_view_state=pdk.ViewState(latitude=center["latitude"], longitude=center["longitude"], zoom=14.2, pitch=0),
            tooltip={"text": "{label}"},
            map_style="https://basemaps.cartocdn.com/gl/positron-gl-style/style.json",
        ),
        use_container_width=True,
    )


def countdown_html(deadline_value: str) -> None:
    deadline = int(parse_utc(deadline_value).timestamp() * 1000)
    components.html(f"""
    <div style="font-family:Arial;text-align:center">
      <div id="rr-countdown" style="font-size:44px;font-weight:800;color:#E53935">00:15</div>
      <div class="rg-alert-close-note">Automatic emergency escalation</div>
    </div>
    <script>
      const deadline = {deadline};
      const el = document.getElementById('rr-countdown');
      function update() {{
        const seconds = Math.max(0, Math.ceil((deadline-Date.now())/1000));
        el.textContent = '00:' + String(seconds).padStart(2,'0');
        if(seconds>0) setTimeout(update,250);
      }}
      update();
    </script>
    """, height=92)


def login_page() -> None:
    left, center, right = st.columns([1.2, 1.6, 1.2])
    with center:
        st.markdown(
            f"""<div class="rg-login-shell"><div class="rg-login"><div class="rg-logo-wrap">{brand_logo_html(64)}</div>
            <div class="rg-login-title">{BRAND_NAME}</div>
            <div class="rg-login-copy">Fast emergency support for connected riders</div></div></div>""",
            unsafe_allow_html=True,
        )
        with st.form("login_form"):
            user_id = st.text_input("Rider ID", placeholder="Enter rider ID")
            password = st.text_input("Password", type="password", placeholder="Enter password")
            submitted = st.form_submit_button("Login", type="primary", use_container_width=True)
        if submitted:
            user = authenticate_user(user_id, password)
            if not user:
                st.error("Incorrect rider ID or password.")
            else:
                st.session_state["auth_user"] = user
                st.session_state["session_started_at"] = utc_now()
                st.session_state["session_focus_ride_id"] = None
                st.session_state.pop("pending_popup_alert_id", None)
                st.session_state.pop("shown_timeout_alert_id", None)
                st.session_state.pop("timeout_confirmation_message", None)
                st.session_state.pop("show_escalation_popup", None)
                st.session_state.pop("escalation_popup_acknowledged", None)
                st.rerun()


if "auth_user" not in st.session_state:
    login_page()
    st.stop()

USER = st.session_state["auth_user"]
PARTNER = get_linked_user(USER["user_id"])

header_left, header_right = st.columns([8, 2])
with header_left:
    st.markdown(
        f"""<div class="rg-header"><div class="rg-brand">{brand_logo_html(48)}<div><div class="rg-title">{BRAND_NAME}</div>
        <div class="rg-subtitle">Rapid emergency support with connected rider alerts</div></div></div>
        <div class="rg-connected"><span class="rg-dot"></span> Connected to {PARTNER['rider_name']}</div></div>""",
        unsafe_allow_html=True,
    )
with header_right:
    unread_count = len(session_notifications(unread_only=True))
    c1, c2 = st.columns(2)
    c1.metric("Alerts", unread_count)
    if c2.button("Logout", use_container_width=True):
        st.session_state.clear()
        st.rerun()


def sync_timeout_feedback() -> None:
    active_waiting = get_active_alert_for_user(USER["user_id"])
    tracked = st.session_state.get("pending_popup_alert_id")
    if active_waiting and active_waiting["alert_status"] == "WAITING_FOR_CONFIRMATION":
        st.session_state["pending_popup_alert_id"] = active_waiting["alert_id"]
        return
    if tracked:
        latest = query_one("SELECT * FROM active_alerts WHERE alert_id=?", (tracked,))
        if latest and latest.get("user_response") == "NO_RESPONSE_TIMEOUT":
            if st.session_state.get("shown_timeout_alert_id") != tracked:
                st.session_state["timeout_confirmation_message"] = "Alert sent to hospital, ambulance and emergency contacts."
                st.session_state["show_escalation_popup"] = True
                st.session_state["escalation_popup_acknowledged"] = False
                st.session_state["shown_timeout_alert_id"] = tracked
        st.session_state["pending_popup_alert_id"] = None


@st.dialog("Emergency Check", width="large")
def own_safety_dialog(alert: dict[str, Any]) -> None:
    ride = query_one("SELECT * FROM active_rides WHERE ride_id=?", (alert["ride_id"],))
    st.warning("We noticed something unusual during the ride.")
    st.markdown(f"### {ride['rider_name']}, are you safe?")
    st.caption("If there is no response within 15 seconds, emergency help will be contacted automatically.")
    countdown_html(alert["confirmation_deadline_utc"])
    left, right = st.columns(2)
    if left.button("✓ I AM SAFE", type="primary", use_container_width=True, key=f"safe-{alert['alert_id']}"):
        if respond_i_am_safe(alert["alert_id"]):
            st.success(f"{ride['rider_name']} is riding. Monitoring has continued.")
            time.sleep(.4)
            st.rerun()
        st.warning("The confirmation window has closed.")
    if right.button("☎ SEND HELP", use_container_width=True, key=f"help-{alert['alert_id']}"):
        confirm_emergency(alert["alert_id"], "USER_REQUESTED_HELP")
        st.session_state["timeout_confirmation_message"] = "Alert sent to hospital, ambulance and emergency contacts."
        st.session_state["show_escalation_popup"] = True
        st.session_state["escalation_popup_acknowledged"] = False
        st.rerun()


@st.dialog("Emergency Alert Sent", width="small")
def escalation_confirmation_dialog() -> None:
    st.success("Alert sent to hospital, ambulance and emergency contacts.")
    st.write("Emergency support has started and your connected rider has been informed.")
    if st.button("Continue", type="primary", use_container_width=True, key="escalation-continue"):
        st.session_state["escalation_popup_acknowledged"] = True
        st.session_state["show_escalation_popup"] = False
        st.rerun()


@st.dialog("Emergency Alert", width="large")
def partner_alert_dialog(note: dict[str, Any]) -> None:
    metadata = json.loads(note["metadata_json"] or "{}")
    hospital = query_one("SELECT * FROM hospital_assignments WHERE alert_id=?", (note["alert_id"],))
    title, message = friendly_notification(note)
    st.error(title)
    st.write(message)
    c1, c2, c3 = st.columns(3)
    c1.metric("Nearby hospital", (hospital or {}).get("hospital_name") or "Finding nearby hospital")
    distance = (hospital or {}).get("route_distance_km") or (hospital or {}).get("distance_km")
    c2.metric("Road distance", f"{distance:.2f} km" if isinstance(distance, (int, float)) else "Updating")
    duration = (hospital or {}).get("route_duration_minutes")
    c3.metric("Estimated drive", f"{duration:.0f} min" if isinstance(duration, (int, float)) else "Calculating")
    if metadata.get("accident_latitude") is not None:
        st.link_button(
            "Open Accident Location",
            osm_link(metadata["accident_latitude"], metadata["accident_longitude"]),
            use_container_width=True,
        )
    if hospital and hospital.get("source_url"):
        st.markdown(f'<a class="rg-sky-link" href="{hospital["source_url"]}" target="_blank">Open Hospital Location</a>', unsafe_allow_html=True)
    if st.button("Acknowledge alert", type="primary", use_container_width=True, key=f"ack-{note['notification_id']}"):
        mark_notification_read(note["notification_id"], USER["user_id"])
        st.rerun()


@st.fragment(run_every="1s")
def popup_watcher() -> None:
    sync_timeout_feedback()

    if st.session_state.get("show_escalation_popup") and not st.session_state.get("escalation_popup_acknowledged"):
        escalation_confirmation_dialog()
        return

    own_alert = get_active_alert_for_user(USER["user_id"])
    if own_alert and own_alert["alert_status"] == "WAITING_FOR_CONFIRMATION":
        deadline = parse_utc(own_alert.get("confirmation_deadline_utc"))
        if deadline and deadline <= datetime.now(timezone.utc):
            confirm_emergency(own_alert["alert_id"], "NO_RESPONSE_TIMEOUT")
            st.session_state["timeout_confirmation_message"] = "Alert sent to hospital, ambulance and emergency contacts."
            st.session_state["show_escalation_popup"] = True
            st.session_state["escalation_popup_acknowledged"] = False
            st.rerun()
            return
        own_safety_dialog(own_alert)
        return

    notes = session_notifications(unread_only=True)
    emergency_notes = [n for n in notes if n["notification_type"] == "EMERGENCY_ALERT"]
    if emergency_notes:
        partner_alert_dialog(emergency_notes[0])

popup_watcher()

live_tab, alerts_tab, family_tab, history_tab = st.tabs(["Live Ride", "Emergency Alerts", "Family Details", "Ride History"])

with live_tab:
    location = browser_location()
    if location:
        st.session_state["rapid_rescue_location"] = location
    location = st.session_state.get("rapid_rescue_location")
    own_ride = get_current_ride_for_user(USER["user_id"])
    global_active = get_active_global_ride()
    focus_ride = get_session_focus_ride()
    active = global_active and global_active["ride_status"] not in {"RIDE_COMPLETED", "EMERGENCY_RESOLVED"}

    display_ride = global_active or focus_ride
    current_name = (display_ride or {}).get("rider_name", USER["rider_name"])
    current_status = friendly_status((display_ride or {}).get("ride_status"), current_name)
    st.markdown(
        f"""<div class="rg-hero"><div class="rg-kicker">{BRAND_NAME.upper()}</div><div class="rg-hero-title">{current_status}</div>
        <div class="rg-hero-copy">Your ride is being monitored for your safety. If something goes wrong, help will be arranged automatically.</div></div>""",
        unsafe_allow_html=True,
    )

    if st.session_state.get("timeout_confirmation_message"):
        st.markdown(
            f'<div class="rg-success-banner"><b>Emergency support started</b><br>{st.session_state["timeout_confirmation_message"]}</div>',
            unsafe_allow_html=True,
        )

    if not location:
        st.info("Allow location access. If browser access is unavailable, enter the starting coordinates below.")
        with st.form("manual_location"):
            lat_text = st.text_input("Latitude", placeholder="Example: 28.6139000")
            lon_text = st.text_input("Longitude", placeholder="Example: 77.2090000")
            if st.form_submit_button("Use entered location", use_container_width=True):
                try:
                    lat, lon = float(lat_text), float(lon_text)
                except (TypeError, ValueError):
                    st.error("Enter numeric latitude and longitude.")
                else:
                    if valid_coordinates(lat, lon):
                        st.session_state["rapid_rescue_location"] = {
                            "latitude": lat, "longitude": lon,
                            "accuracy": None, "source": "MANUAL_LOCATION",
                        }
                        st.rerun()
                    st.error("Enter valid latitude and longitude.")
    else:
        source_label = "Browser GPS" if location["source"] == "LIVE_BROWSER_GPS" else "Entered location"
        accuracy_text = f" (accuracy {location['accuracy']:.0f} m)" if location.get("accuracy") else ""
        st.success(f"{source_label} ready: {location['latitude']:.6f}, {location['longitude']:.6f}{accuracy_text}")

    controls = st.columns([1, 1, 1, 3])
    start_clicked = controls[0].button(
        "START RIDE", type="primary", use_container_width=True,
        disabled=bool(active) or not bool(location), key="start-ride",
    )
    latest_own_ride = get_current_ride_for_user(USER["user_id"])
    own_active = bool(latest_own_ride and latest_own_ride["ride_status"] == "RIDING")
    stop_clicked = controls[1].button(
        "STOP RIDE", use_container_width=True, disabled=not own_active, key="stop-ride",
    )
    help_clicked = controls[2].button(
        "SEND HELP", use_container_width=True, disabled=not own_active, key="send-help",
    )

    if start_clicked:
        try:
            new_ride_id = create_ride({
                "rider_id": USER["user_id"],
                "latitude": location["latitude"],
                "longitude": location["longitude"],
                "gps_accuracy": location.get("accuracy"),
            })
            st.session_state["session_focus_ride_id"] = new_ride_id
            st.session_state.pop("timeout_confirmation_message", None)
            st.rerun()
        except ValueError as exc:
            st.warning(str(exc))
        except Exception:
            st.error("The ride could not be started. Please wait a moment and try again.")

    if stop_clicked:
        latest = get_current_ride_for_user(USER["user_id"])
        if latest and latest["ride_status"] == "RIDING":
            from src.runtime.repositories import issue_command
            issue_command("STOP_RIDE", latest["ride_id"])
            st.success("Ride stop requested.")
        else:
            st.info("There is no active ride to stop.")

    if help_clicked:
        latest = get_current_ride_for_user(USER["user_id"])
        if not latest or latest["ride_status"] != "RIDING":
            st.info("Start a ride before requesting emergency help.")
        else:
            try:
                create_manual_emergency(latest["ride_id"])
                st.session_state["session_focus_ride_id"] = latest["ride_id"]
                st.session_state["timeout_confirmation_message"] = "Alert sent to hospital, ambulance and emergency contacts."
                st.session_state["show_escalation_popup"] = True
                st.session_state["escalation_popup_acknowledged"] = False
                st.rerun()
            except ValueError:
                st.info("Emergency help is already being handled or the ride is no longer active.")
            except Exception:
                st.error("The emergency request could not be submitted. Please try again.")

    @st.fragment(run_every="1s")
    def live_dashboard() -> None:
        ride = get_session_focus_ride()
        workers = {row["worker_name"]: row for row in query_all("SELECT * FROM worker_status")}
        c1, c2, c3, c4 = st.columns(4)
        speed = float((ride or {}).get("latest_speed") or 0.0)
        c1.metric("Current speed", f"{speed:.1f} km/h")
        c2.metric("Ride updates", int((ride or {}).get("latest_sequence_number") or 0))
        c3.metric("Connected rider", PARTNER["rider_name"])
        c4.metric("Safety monitor", "Active" if (workers.get("spark") or {}).get("status") == "RUNNING" else "Starting")

        map_col, event_col = st.columns([2.2, 1])
        with map_col:
            st.markdown("### Live location")
            live_map(USER["user_id"], st.session_state.get("rapid_rescue_location"))
        with event_col:
            st.markdown("### Recent events")
            events = session_events(limit=8)
            if not events:
                st.caption("No events recorded yet.")
            else:
                for event in events:
                    render_event_card(event)

        if ride:
            alert = query_one("SELECT * FROM active_alerts WHERE ride_id=? ORDER BY created_at DESC LIMIT 1", (ride["ride_id"],))
            hospital = query_one("SELECT * FROM hospital_assignments WHERE ride_id=? ORDER BY assigned_at DESC LIMIT 1", (ride["ride_id"],))
            tracking = query_one("SELECT * FROM active_tracking WHERE ride_id=?", (ride["ride_id"],))
            if hospital:
                st.markdown("### Emergency response")
                h1, h2, h3 = st.columns(3)
                h1.metric("Hospital assigned", hospital["hospital_name"])
                road_distance = hospital.get("route_distance_km") or hospital.get("distance_km")
                h2.metric("Road distance", f"{road_distance:.2f} km")
                duration = hospital.get("route_duration_minutes")
                h3.metric("Estimated drive", f"{duration:.0f} min" if isinstance(duration, (int, float)) else "Calculating")
                if hospital.get("source_url"):
                    st.markdown(f'<a class="rg-sky-link" href="{hospital["source_url"]}" target="_blank">Open Hospital Location</a>', unsafe_allow_html=True)
            elif alert and alert.get("hospital_lookup_error"):
                st.info("A nearby hospital is being confirmed. Please wait a moment.")
            if tracking:
                st.progress(min(1.0, float(tracking["progress_percent"]) / 100.0))
                st.write(f"**{tracking['tracking_status'].replace('_', ' ').title()}** · {tracking['remaining_distance_km']:.2f} km remaining")
                steps = ["AMBULANCE_NOTIFIED", "AMBULANCE_EN_ROUTE", "AMBULANCE_ARRIVED", "PATIENT_ABOARD", "TRANSPORTING_TO_HOSPITAL", "REACHED_HOSPITAL"]
                cols = st.columns(len(steps))
                current_index = steps.index(tracking["tracking_status"]) if tracking["tracking_status"] in steps else 0
                for idx, step in enumerate(steps):
                    active_class = " rg-status-active" if idx <= current_index else ""
                    cols[idx].markdown(f'<div class="rg-status-step{active_class}"><b>{step.replace("_", " ").title()}</b></div>', unsafe_allow_html=True)
    live_dashboard()

with alerts_tab:
    @st.fragment(run_every="1s")
    def alerts_view() -> None:
        st.subheader(f"Alerts for {USER['rider_name']}")
        notes = session_notifications(unread_only=False)
        if not notes:
            st.info(f"No current alerts from {PARTNER['rider_name']}.")
            return
        for note in notes:
            icon = "🚨" if note["notification_type"] == "EMERGENCY_ALERT" else "📍"
            title, message = friendly_notification(note)
            with st.container(border=True):
                left, right = st.columns([8, 1])
                left.markdown(f"### {icon} {title}")
                left.write(message)
                left.caption(format_utc(note["created_at"]))
                right.markdown("**NEW**" if not note["is_read"] else "Read")
                if not note["is_read"] and st.button("Mark read", key=f"read-{note['notification_id']}"):
                    mark_notification_read(note["notification_id"], USER["user_id"])
                    st.rerun()
    alerts_view()

with family_tab:
    st.subheader("Family Details")
    st.caption("This person receives your in-app emergency updates.")
    left, right = st.columns(2)
    with left:
        st.markdown(
            f'''<div class="rg-card"><div class="rg-card-label">Family member</div>
            <div class="rg-card-value">{PARTNER['rider_name']}</div>
            <div class="rg-card-sub">Connected emergency contact</div></div>''',
            unsafe_allow_html=True,
        )
    with right:
        st.markdown(
            f'''<div class="rg-card"><div class="rg-card-label">Contact number</div>
            <div class="rg-card-value">{PARTNER.get('contact_number') or 'Not available'}</div>
            <div class="rg-card-sub">Saved for family reference</div></div>''',
            unsafe_allow_html=True,
        )


with history_tab:
    @st.fragment(run_every="1s")
    def history_view() -> None:
        st.subheader("Completed ride history")
        history = read_ride_history()
        if history:
            frame = pd.DataFrame(history)
            if "Rider_ID" in frame.columns:
                frame = frame[(frame["Rider_ID"] == USER["user_id"]) | (frame["Linked_Rider_ID"] == USER["user_id"])]
            for col in frame.columns:
                if any(token in col.lower() for token in ["time", "date", "_at", "timestamp"]):
                    frame[col] = frame[col].apply(format_utc)
            st.dataframe(frame, use_container_width=True, hide_index=True)
        else:
            st.info("No completed rides are stored yet.")
    history_view()
