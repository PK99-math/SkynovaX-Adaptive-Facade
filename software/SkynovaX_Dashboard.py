import json
import math
import time
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components


# ---------------------------------------------------------------------
# SKYNOVAX | Environmental Intelligence Dashboard
# Upgraded: adjustable backend refresh, sensor monitoring, alert history,
# daily analytics, and data-reliability checks.
# V2.3: two data modes.
#   LIVE   - reads the CSV the logger is writing right now (needs the ESP32).
#   REPLAY - plays back the recorded CSV as if it were live, so the dashboard
#            works online (e.g. Streamlit Community Cloud) with no hardware.
# ---------------------------------------------------------------------

st.set_page_config(
    page_title="SKYNOVAX | Environmental Intelligence",
    page_icon="🌐",
    layout="wide",
    initial_sidebar_state="collapsed",
)

FILE = Path(__file__).with_name("SkynovaX_Baseline.csv")

st.markdown(
    """
    <style>
    html, body, [data-testid="stAppViewContainer"] {
        background: #080b14 !important;
        color: #edf2fa !important;
    }
    header, footer, [data-testid="stHeader"],
    [data-testid="stToolbar"], [data-testid="stDecoration"] {
        display: none !important;
    }
    .block-container {
        max-width: 100% !important;
        padding: 7px 12px 0 12px !important;
    }
    iframe { border: 0 !important; }
    [data-testid="stSelectbox"] label {
        color: #a8b6c9 !important;
        font-size: 11px !important;
    }
    [data-testid="stSelectbox"] div[data-baseweb="select"] > div {
        background: #101a29 !important;
        border: 1px solid #304158 !important;
        color: #edf2fa !important;
        min-height: 38px !important;
    }
    [data-testid="stSelectbox"] svg { fill: #a8b6c9 !important; }
    [data-testid="stMarkdownContainer"] p {
        color: #91a0b5;
        font-size: 11px;
    }
    /* Keep the replay controls readable on the dark background,
       whatever Streamlit theme the viewer's browser uses. */
    [data-testid="stWidgetLabel"] p {
        color: #a8b6c9 !important;
        font-size: 11px !important;
    }
    [data-testid="stRadio"] label p,
    [data-testid="stCheckbox"] label p {
        color: #d5deeb !important;
        font-size: 12px !important;
    }
    .stButton > button {
        background: #101a29 !important;
        color: #d5deeb !important;
        border: 1px solid #304158 !important;
        font-size: 11px !important;
        min-height: 36px !important;
    }
    .stButton > button:hover {
        background: #1a3966 !important;
        border-color: #31568b !important;
    }
    [data-testid="stSlider"] [role="slider"] {
        background: #3988ff !important;
        box-shadow: none !important;
    }
    [data-testid="stSliderThumbValue"],
    [data-testid="stSliderTickBarMin"],
    [data-testid="stSliderTickBarMax"] {
        color: #a8b6c9 !important;
    }
    .replay-bar {
        background: #0d1421;
        border: 1px solid #202e42;
        border-radius: 12px;
        padding: 10px 14px;
        margin: 2px 0 6px 0;
        color: #d5deeb;
        font-size: 12px;
        line-height: 1.7;
        font-family: Inter, Arial, sans-serif;
    }
    .replay-bar b { color: #9fc9ff; }
    .replay-bar .ok { color: #42dba2; }
    .replay-bar .warn { color: #ffcc72; }
    .replay-note { color: #8191a6; font-size: 10.5px; margin-top: 2px; }
    </style>
    """,
    unsafe_allow_html=True,
)


def _normalise_timestamp(series):
    parsed = pd.to_datetime(series, errors="coerce")
    try:
        if parsed.dt.tz is not None:
            parsed = parsed.dt.tz_localize(None)
    except (AttributeError, TypeError):
        pass
    return parsed


REQUIRED_COLUMNS = [
    "Timestamp",
    "External Temperature",
    "External Humidity",
    "Internal Temperature",
    "Internal Humidity",
]
NUMERIC_COLUMNS = REQUIRED_COLUMNS[1:]

# Magnus constants - the same ones the dashboard's JavaScript uses.
MAGNUS_A = 17.62
MAGNUS_B = 243.12


def dew_point(temp_c, rh):
    """Magnus dew point (°C). Works on numbers or pandas columns."""
    gamma = np.log(rh / 100.0) + MAGNUS_A * temp_c / (MAGNUS_B + temp_c)
    return MAGNUS_B * gamma / (MAGNUS_A - gamma)


@st.cache_data(show_spinner=False)
def read_raw_csv(file_mtime):
    """Read and clean the CSV.

    `file_mtime` is only there so the cache refreshes whenever the logger
    adds new rows to the file.
    """
    raw = pd.read_csv(FILE)
    missing = [column for column in REQUIRED_COLUMNS if column not in raw.columns]
    if missing:
        raise ValueError(
            "Your CSV is missing these required columns: " + ", ".join(missing)
        )

    raw = raw[REQUIRED_COLUMNS].copy()
    raw["Timestamp"] = _normalise_timestamp(raw["Timestamp"])

    for column in NUMERIC_COLUMNS:
        raw[column] = pd.to_numeric(raw[column], errors="coerce")

    raw = (
        raw.dropna(subset=["Timestamp"])
        .sort_values("Timestamp", kind="stable")
        .reset_index(drop=True)
    )
    if raw.empty:
        raise ValueError("The CSV does not contain any readable timestamps.")
    return raw


def get_raw_data():
    if not FILE.exists():
        raise FileNotFoundError(
            "SkynovaX_Baseline.csv was not found beside this dashboard file."
        )
    return read_raw_csv(FILE.stat().st_mtime)


def load_sensor_data(raw, refresh_seconds, now, mode):
    """Validate sensor values and calculate health.

    `raw` is the cleaned CSV (in replay mode: only the rows up to the replay
    position). `now` is the wall clock in live mode, or the replay clock in
    replay mode, so freshness is judged against the right time.
    """
    numeric_columns = NUMERIC_COLUMNS

    latest_raw = raw.iloc[-1]
    latest_timestamp = latest_raw["Timestamp"]
    age_seconds = max(0.0, (now - latest_timestamp).total_seconds())

    # DHT22 operating ranges used as basic plausibility checks.
    ext_temp_valid = (
        pd.notna(latest_raw["External Temperature"])
        and -40 <= float(latest_raw["External Temperature"]) <= 80
    )
    ext_hum_valid = (
        pd.notna(latest_raw["External Humidity"])
        and 0 <= float(latest_raw["External Humidity"]) <= 100
    )
    int_temp_valid = (
        pd.notna(latest_raw["Internal Temperature"])
        and -40 <= float(latest_raw["Internal Temperature"]) <= 80
    )
    int_hum_valid = (
        pd.notna(latest_raw["Internal Humidity"])
        and 0 <= float(latest_raw["Internal Humidity"]) <= 100
    )

    stale_after = max(12.0, refresh_seconds * 3.0 + 3.0)
    data_is_stale = age_seconds > stale_after

    def sensor_state(temp_valid, humidity_valid):
        if data_is_stale:
            return "OFFLINE"
        if not temp_valid or not humidity_valid:
            return "INVALID"
        return "ONLINE"

    external_state = sensor_state(ext_temp_valid, ext_hum_valid)
    internal_state = sensor_state(int_temp_valid, int_hum_valid)

    # Keep complete, plausible rows for charts and numerical analysis.
    valid_mask = (
        raw["External Temperature"].between(-40, 80)
        & raw["Internal Temperature"].between(-40, 80)
        & raw["External Humidity"].between(0, 100)
        & raw["Internal Humidity"].between(0, 100)
        & raw[numeric_columns].notna().all(axis=1)
    )
    valid = raw.loc[valid_mask].copy().reset_index(drop=True)

    if valid.empty:
        raise ValueError(
            "No complete, valid sensor rows are available yet. "
            "Check the ESP32, DHT22 wiring, and CSV logger."
        )

    # Reliability indicators.
    raw_count = len(raw)
    valid_count = int(valid_mask.sum())
    invalid_count = raw_count - valid_count
    completeness = (valid_count / raw_count * 100.0) if raw_count else 0.0
    duplicate_count = int(raw["Timestamp"].duplicated().sum())

    timestamp_diffs = raw["Timestamp"].diff().dt.total_seconds().dropna()
    expected_gap = max(10.0, refresh_seconds * 3.0 + 3.0)
    gap_count = int((timestamp_diffs > expected_gap).sum())

    monitor = {
        "external_state": external_state,
        "internal_state": internal_state,
        "data_stale": data_is_stale,
        "age_seconds": round(age_seconds, 1),
        "stale_after": round(stale_after, 1),
        "latest_raw_time": latest_timestamp.strftime("%Y-%m-%d %H:%M:%S"),
        "raw_count": raw_count,
        "valid_count": valid_count,
        "invalid_count": invalid_count,
        "completeness": round(completeness, 1),
        "duplicate_count": duplicate_count,
        "gap_count": gap_count,
        "expected_gap": round(expected_gap, 1),
        "refresh_seconds": refresh_seconds,
        "mode": mode,
        "now_time": pd.Timestamp(now).strftime("%Y-%m-%d %H:%M:%S"),
    }

    return valid, monitor


def dashboard(df, monitor):
    latest = df.iloc[-1]

    records = []
    for _, row in df.iterrows():
        records.append(
            {
                "time": row["Timestamp"].strftime("%Y-%m-%d %H:%M:%S"),
                "et": round(float(row["External Temperature"]), 2),
                "eh": round(float(row["External Humidity"]), 2),
                "it": round(float(row["Internal Temperature"]), 2),
                "ih": round(float(row["Internal Humidity"]), 2),
            }
        )

    data_json = json.dumps(records, separators=(",", ":")).replace("</", "<\\/")
    monitor_json = json.dumps(monitor, separators=(",", ":")).replace("</", "<\\/")

    ext_t = float(latest["External Temperature"])
    ext_h = float(latest["External Humidity"])
    int_t = float(latest["Internal Temperature"])
    int_h = float(latest["Internal Humidity"])

    html = r"""
<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
*{box-sizing:border-box}
body{margin:0;background:#080b14;color:#edf2fa;font-family:Inter,Arial,sans-serif}
.dashboard{display:grid;grid-template-columns:225px minmax(0,1fr);min-height:100vh;background:#080b14}
.sidebar{background:#101725;border-right:1px solid #253146;padding:24px 17px;display:flex;flex-direction:column}
.brand{display:flex;gap:11px;align-items:center;padding-bottom:23px;border-bottom:1px solid #29364a}
.brand-icon{width:39px;height:39px;border-radius:10px;background:linear-gradient(140deg,#9bd5ff,#3988ff);display:grid;place-items:center;color:#092449;font-size:23px;font-weight:800}
.brand-name{font-size:17px;font-weight:700}
.brand-sub{font-size:10px;color:#8e9db2;margin-top:4px}
.nav-title{font-size:10px;color:#62738d;letter-spacing:2px;margin:27px 8px 12px}
.nav-item{padding:12px;border-radius:10px;margin-bottom:5px;color:#9aa9bd;font-size:12px;cursor:pointer;transition:.2s;display:flex;gap:12px}
.nav-item:hover{background:#19283d;color:white}
.nav-item.active{background:#1a3966;color:white;border:1px solid #31568b}
.sidebar-bottom{margin-top:auto;color:#8191a6;font-size:10px;border-top:1px solid #29364a;padding-top:17px}
.main{min-width:0;padding:23px 25px}
.header{display:flex;justify-content:space-between;align-items:center;margin-bottom:24px;gap:12px}
.heading{font-size:23px;font-weight:600}
.subtitle{font-size:11px;color:#8e9cb0;margin-top:5px}
.live{color:#39dba0;background:#102b29;border:1px solid #1d594a;border-radius:20px;padding:8px 12px;font-size:9px;font-weight:700;letter-spacing:1px;white-space:nowrap}
.live.warning{color:#ffcc72;background:#332817;border-color:#715322}
.section{color:#8f9eb3;font-size:10px;letter-spacing:1.7px;font-weight:700;margin:21px 0 11px}
.metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}
.metric,.panel{background:#0d1421;border:1px solid #202e42;border-radius:16px;padding:16px;min-width:0}
.metric{min-height:135px}
.metric-label{font-size:11px;color:#9aa9bd}
.metric-value{font-size:29px;font-weight:650;margin-top:20px;overflow-wrap:anywhere}
.unit{font-size:14px;color:#9caec3}
.metric-note{font-size:10px;color:#8292a8;margin-top:9px}
.middle{display:grid;grid-template-columns:minmax(0,2fr) minmax(240px,1fr);gap:13px}
.bottom{display:grid;grid-template-columns:1fr 1fr 1fr;gap:13px}
.panel-heading{font-size:14px;font-weight:600;margin-bottom:13px}
.chart-main{height:270px}
.chart-small{height:200px}
canvas{width:100%;height:100%;display:block}
.alert{display:flex;gap:10px;padding:12px;background:#101a29;border:1px solid #25364c;border-radius:11px;margin-bottom:9px}
.alert-icon{width:30px;height:30px;border-radius:50%;display:grid;place-items:center;flex-shrink:0}
.blue{background:#173e70;color:#83bdff}
.green{background:#124737;color:#62e4b0}
.amber{background:#493719;color:#ffcc72}
.red{background:#4a2028;color:#ff8794}
.alert-name{font-size:11px;font-weight:600}
.alert-desc{font-size:10px;color:#91a0b5;margin-top:5px;line-height:1.5}
.alert-time{font-size:9px;color:#70829b;margin-top:4px}
.device{display:flex;justify-content:space-between;gap:8px;padding:13px 0;border-bottom:1px solid #253247}
.device-name{font-size:11px}
.device-desc{font-size:9px;color:#8c9bb0;margin-top:4px}
.device-state{font-size:10px;font-weight:600;text-align:right}
.online{color:#42dba2}.offline{color:#ff8794}.invalid{color:#ffcc72}
.page{display:none}.page.active{display:block}
.footer{text-align:center;padding:22px 0;color:#5c6f87;font-size:9px;letter-spacing:2px;margin-top:15px}
button{background:#1a3966;color:#edf2fa;border:1px solid #31568b;padding:10px 15px;border-radius:8px;cursor:pointer;font-size:11px;margin:3px}
button:hover{background:#24518c}
input,select{background:#101a29;color:#edf2fa;border:1px solid #304158;padding:10px;border-radius:8px;font-size:12px;width:100%;margin:7px 0 15px}
label{font-size:11px;color:#a8b6c9}
.settings-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:14px}
.setting-card{background:#101a29;border:1px solid #26364b;border-radius:12px;padding:17px}
table{width:100%;border-collapse:collapse;font-size:11px}
th,td{text-align:left;padding:11px;border-bottom:1px solid #253247;white-space:nowrap}
th{color:#91a4bd}td{color:#d5deeb}
.table-wrap{overflow-x:auto}
.stat-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}
.stat{background:#101a29;padding:16px;border-radius:12px;border:1px solid #253247;min-width:0}
.stat-title{font-size:10px;color:#92a4ba;line-height:1.5}
.stat-value{font-size:23px;margin-top:10px;overflow-wrap:anywhere}
.notice{font-size:10px;color:#8fa1b8;line-height:1.6}
.good-text{color:#42dba2}.warn-text{color:#ffcc72}.bad-text{color:#ff8794}
.history-item{display:grid;grid-template-columns:90px minmax(0,1fr) auto;gap:10px;align-items:start;padding:12px 4px;border-bottom:1px solid #253247}
.history-status{font-size:9px;font-weight:700;letter-spacing:.7px}
.history-title{font-size:11px;font-weight:600}
.history-desc{font-size:10px;color:#91a0b5;margin-top:4px}
.history-time{font-size:9px;color:#70829b;text-align:right}
.pill{display:inline-block;padding:4px 7px;border-radius:12px;font-size:9px;background:#17283d;color:#9fc9ff}
@media(max-width:1000px){.dashboard{grid-template-columns:180px minmax(0,1fr)}.metrics{grid-template-columns:repeat(2,1fr)}.bottom{grid-template-columns:repeat(2,1fr)}}
@media(max-width:700px){.dashboard{grid-template-columns:1fr}.sidebar{display:none}.middle,.bottom,.settings-grid{grid-template-columns:1fr}.main{padding:15px}.metrics{grid-template-columns:repeat(2,1fr)}.header .live{display:none}.stat-grid{grid-template-columns:repeat(2,1fr)}.history-item{grid-template-columns:75px minmax(0,1fr)}.history-time{grid-column:2;text-align:left}}
</style>
</head>
<body>
<div class="dashboard">
<aside class="sidebar">
 <div class="brand"><div class="brand-icon">⌁</div><div><div class="brand-name">SkynovaX</div><div class="brand-sub">Environmental Intelligence</div></div></div>
 <div class="nav-title">WORKSPACE</div>
 <div class="nav-item active" data-page="overview">▦ &nbsp; Overview</div>
 <div class="nav-item" data-page="sensors">⌁ &nbsp; Sensors</div>
 <div class="nav-item" data-page="alerts">⚠ &nbsp; Alerts</div>
 <div class="nav-item" data-page="analytics">⌗ &nbsp; Analytics</div>
 <div class="nav-item" data-page="reports">▤ &nbsp; Reports</div>
 <div class="nav-title">CONFIGURATION</div>
 <div class="nav-item" data-page="settings">⚙ &nbsp; System Settings</div>
 <div class="sidebar-bottom">◉ &nbsp; Environmental monitoring<br><br>SKYNOVAX SYSTEM · V2.2</div>
</aside>

<main class="main">
<div class="header">
 <div><div class="heading" id="pageTitle">Overview</div><div class="subtitle">Environmental Intelligence · Adaptive Building Skin</div></div>
 <div class="live" id="liveBadge">● LIVE MONITORING</div>
</div>

<section class="page active" id="overview">
 <div class="metrics">
  <div class="metric"><div class="metric-label">External Temperature</div><div class="metric-value"><span class="temperature-value" data-celsius="__ET__"></span><span class="unit temperature-unit">°C</span></div><div class="metric-note">Outside conditions</div></div>
  <div class="metric"><div class="metric-label">External Humidity</div><div class="metric-value">__EH__<span class="unit"> %</span></div><div class="metric-note">Outside moisture</div></div>
  <div class="metric"><div class="metric-label">Internal Temperature</div><div class="metric-value"><span class="temperature-value" data-celsius="__IT__"></span><span class="unit temperature-unit">°C</span></div><div class="metric-note">Inside conditions</div></div>
  <div class="metric"><div class="metric-label">Internal Humidity</div><div class="metric-value">__IH__<span class="unit"> %</span></div><div class="metric-note">Inside moisture</div></div>
 </div>
 <div class="section">SYSTEM PERFORMANCE</div>
 <div class="middle">
  <div class="panel"><div class="panel-heading">Temperature Performance</div><div class="chart-main"><canvas id="temperature"></canvas></div></div>
  <div class="panel"><div class="panel-heading">Recent Observations</div><div id="overviewAlerts"></div></div>
 </div>
 <div class="section">ENVIRONMENTAL ANALYTICS</div>
 <div class="bottom">
  <div class="panel"><div class="panel-heading">Temperature History</div><div class="chart-small"><canvas id="tempSmall"></canvas></div></div>
  <div class="panel"><div class="panel-heading">Humidity History</div><div class="chart-small"><canvas id="humidity"></canvas></div></div>
  <div class="panel"><div class="panel-heading">Device Status</div><div id="deviceStatus"></div></div>
 </div>
</section>

<section class="page" id="sensors">
 <div class="section">CONNECTED SENSOR NETWORK</div>
 <div class="metrics">
  <div class="metric"><div class="metric-label">External Temperature</div><div class="metric-value"><span class="temperature-value" data-celsius="__ET__"></span><span class="unit temperature-unit">°C</span></div><div class="metric-note">DHT22 · GPIO 4</div></div>
  <div class="metric"><div class="metric-label">External Humidity</div><div class="metric-value">__EH__ %</div><div class="metric-note">DHT22 · GPIO 4</div></div>
  <div class="metric"><div class="metric-label">Internal Temperature</div><div class="metric-value"><span class="temperature-value" data-celsius="__IT__"></span><span class="unit temperature-unit">°C</span></div><div class="metric-note">DHT22 · GPIO 5</div></div>
  <div class="metric"><div class="metric-label">Internal Humidity</div><div class="metric-value">__IH__ %</div><div class="metric-note">DHT22 · GPIO 5</div></div>
 </div>
 <div class="section">LIVE SENSOR HEALTH</div><div class="panel" id="sensorHealth"></div>
 <div class="section">SENSOR HISTORY · LAST 30 VALID READINGS</div>
 <div class="panel table-wrap"><table><thead><tr><th>Timestamp</th><th>External °</th><th>External RH</th><th>Internal °</th><th>Internal RH</th></tr></thead><tbody id="sensorTable"></tbody></table></div>
 <p class="notice">DHT22 sensors measure temperature and relative humidity only. Sensor health is inferred from valid readings and timestamp freshness; it is not a direct electrical continuity test.</p>
</section>

<section class="page" id="alerts">
 <div class="section">ENVIRONMENTAL ALERT CENTRE</div>
 <div class="panel"><div class="panel-heading">Current conditions</div><div id="allAlerts"></div></div>
 <div class="section">ALERT HISTORY</div>
 <div class="panel"><div class="panel-heading">Recorded alert events</div><div id="alertHistory"></div><p class="notice">Alert history is stored in this browser. Clearing browser site data may erase it.</p><button onclick="downloadAlertHistory()">↓ &nbsp; Export Alert History</button><button onclick="clearAlertHistory()">Clear History</button></div>
 <div class="section">ALERT CONFIGURATION</div>
 <div class="panel"><p class="notice">Change temperature and humidity limits in System Settings. Temperature limits are configured in Celsius, regardless of the display unit. Alerts are generated when a condition begins and recorded again when it clears.</p></div>
</section>

<section class="page" id="analytics">
 <div class="section">ENVIRONMENTAL ANALYSIS</div>
 <div class="stat-grid">
  <div class="stat"><div class="stat-title">AVERAGE EXTERNAL TEMPERATURE</div><div class="stat-value" id="avgET">--</div></div>
  <div class="stat"><div class="stat-title">AVERAGE INTERNAL TEMPERATURE</div><div class="stat-value" id="avgIT">--</div></div>
  <div class="stat"><div class="stat-title">AVERAGE TEMPERATURE DIFFERENCE</div><div class="stat-value" id="avgDiff">--</div></div>
  <div class="stat"><div class="stat-title">AVERAGE EXTERNAL HUMIDITY</div><div class="stat-value" id="avgEH">--</div></div>
  <div class="stat"><div class="stat-title">AVERAGE INTERNAL HUMIDITY</div><div class="stat-value" id="avgIH">--</div></div>
  <div class="stat"><div class="stat-title">VALID RECORDS</div><div class="stat-value" id="recordCount">--</div></div>
 </div>
 <div class="section">MINIMUM / MAXIMUM READINGS</div>
 <div class="panel table-wrap"><table><thead><tr><th>Measurement</th><th>Minimum</th><th>Maximum</th><th>Average</th></tr></thead><tbody id="extremaTable"></tbody></table></div>
 <div class="section">DAILY ENVIRONMENTAL SUMMARY · LAST 14 DAYS</div>
 <div class="panel table-wrap"><table><thead><tr><th>Date</th><th>Inside Temp Avg</th><th>Inside Temp Min</th><th>Inside Temp Max</th><th>Inside RH Avg</th><th>Outside Temp Avg</th></tr></thead><tbody id="dailyTable"></tbody></table></div>
 <div class="section">TREND VISUALISATION</div>
 <div class="bottom">
  <div class="panel"><div class="panel-heading">Temperature Trend</div><div class="chart-small"><canvas id="analyticsTemp"></canvas></div></div>
  <div class="panel"><div class="panel-heading">Humidity Trend</div><div class="chart-small"><canvas id="analyticsHumidity"></canvas></div></div>
  <div class="panel"><div class="panel-heading">Thermal Comparison</div><div class="chart-small"><canvas id="analyticsDiff"></canvas></div></div>
 </div>
</section>

<section class="page" id="reports">
 <div class="section">DATA AND REPORT MANAGEMENT</div>
 <div class="panel"><div class="panel-heading">Export Sensor Data</div><p class="notice">Download all complete, valid sensor measurements as a CSV file for spreadsheets, research and project documentation.</p><button onclick="downloadCSV()">↓ &nbsp; Download Complete CSV</button><button onclick="downloadSummary()">↓ &nbsp; Download Summary</button></div>
 <div class="section">RECORDING INFORMATION</div>
 <div class="stat-grid">
  <div class="stat"><div class="stat-title">VALID READINGS LOADED</div><div class="stat-value" id="reportCount">--</div></div>
  <div class="stat"><div class="stat-title">FIRST VALID RECORD</div><div class="stat-value" id="firstRecord">--</div></div>
  <div class="stat"><div class="stat-title">LATEST VALID RECORD</div><div class="stat-value" id="lastRecord">--</div></div>
 </div>
 <div class="section">DATA RELIABILITY CHECKS</div>
 <div class="stat-grid">
  <div class="stat"><div class="stat-title">DATA COMPLETENESS</div><div class="stat-value" id="qualityPercent">--</div></div>
  <div class="stat"><div class="stat-title">INVALID ROWS</div><div class="stat-value" id="invalidRows">--</div></div>
  <div class="stat"><div class="stat-title">DUPLICATE TIMESTAMPS</div><div class="stat-value" id="duplicateRows">--</div></div>
  <div class="stat"><div class="stat-title">LARGE DATA GAPS</div><div class="stat-value" id="gapRows">--</div></div>
  <div class="stat"><div class="stat-title">LATEST DATA AGE</div><div class="stat-value" id="dataAge">--</div></div>
  <div class="stat"><div class="stat-title">MONITORING HEALTH</div><div class="stat-value" id="monitorHealth">--</div></div>
 </div>
 <p class="notice" id="reliabilityNote"></p>
</section>

<section class="page" id="settings">
 <div class="section">SYSTEM CONFIGURATION</div>
 <div class="settings-grid">
  <div class="setting-card"><div class="panel-heading">Temperature Limits</div><label>Maximum indoor temperature (°C)</label><input id="maxTemp" type="number" step="0.5"><label>Minimum indoor temperature (°C)</label><input id="minTemp" type="number" step="0.5"></div>
  <div class="setting-card"><div class="panel-heading">Humidity Limits</div><label>Maximum indoor humidity (%)</label><input id="maxHum" type="number" min="0" max="100"><label>Minimum indoor humidity (%)</label><input id="minHum" type="number" min="0" max="100"></div>
  <div class="setting-card"><div class="panel-heading">Display Preferences</div><label>Chart history</label><select id="chartRange"><option value="30">Last 30 readings</option><option value="60">Last 60 readings</option><option value="120">Last 120 readings</option><option value="500">Last 500 readings</option></select><label>Temperature display</label><select id="tempUnit"><option value="C">Celsius (°C)</option><option value="F">Fahrenheit (°F)</option></select></div>
  <div class="setting-card"><div class="panel-heading">System Information</div><p class="notice">Data mode: __MODE_LABEL__<br>Backend refresh: every __REFRESH__ seconds<br>Sensor type: DHT22<br>Data source: SkynovaX_Baseline.csv<br>Dashboard: Streamlit + custom HTML<br>Alert history: Browser storage<br>Monitoring: Timestamp + reading validation</p></div>
 </div>
 <div style="margin-top:15px"><button onclick="saveSettings()">Save Settings</button><button onclick="resetSettings()">Restore Defaults</button><span id="saveMessage" class="notice"></span></div>
</section>

<div class="footer">SKYNOVAX · ADAPTIVE BUILDING SKIN · ENVIRONMENTAL INTELLIGENCE</div>
</main>
</div>

<script>
const readings = __DATA__;
const monitor = __MONITOR__;
const latest = readings[readings.length-1];

const defaults = {maxTemp:30,minTemp:16,maxHum:70,minHum:30,chartRange:120,tempUnit:"C"};
let settings = {...defaults};
try {
 const saved = localStorage.getItem("skynovax_settings");
 if(saved) settings = {...defaults,...JSON.parse(saved)};
} catch(e) {}

function loadSettings(){
 Object.keys(settings).forEach(k=>{
  const el=document.getElementById(k);
  if(el) el.value=settings[k];
 });
}

function saveSettings(){
 const next={
  maxTemp:Number(document.getElementById("maxTemp").value),
  minTemp:Number(document.getElementById("minTemp").value),
  maxHum:Number(document.getElementById("maxHum").value),
  minHum:Number(document.getElementById("minHum").value),
  chartRange:Number(document.getElementById("chartRange").value),
  tempUnit:document.getElementById("tempUnit").value
 };
 const numbers=[next.maxTemp,next.minTemp,next.maxHum,next.minHum];
 if(numbers.some(v=>!Number.isFinite(v)) || next.minTemp>=next.maxTemp ||
    next.minHum>=next.maxHum || next.minHum<0 || next.maxHum>100){
  document.getElementById("saveMessage").textContent=" Please check your limits.";
  return;
 }
 settings=next;
 try {localStorage.setItem("skynovax_settings",JSON.stringify(settings));}
 catch(e){document.getElementById("saveMessage").textContent=" Browser storage unavailable.";return;}
 document.getElementById("saveMessage").textContent=" Settings saved.";
 renderAll();
}

function resetSettings(){
 settings={...defaults};
 try {localStorage.removeItem("skynovax_settings");} catch(e) {}
 loadSettings();
 document.getElementById("saveMessage").textContent=" Defaults restored.";
 renderAll();
}

function temperature(v){return settings.tempUnit==="F" ? v*9/5+32 : v;}
function unit(){return settings.tempUnit==="F" ? "°F" : "°C";}
function fmt(v){return temperature(v).toFixed(1);}
function avg(key){return readings.reduce((s,r)=>s+r[key],0)/readings.length;}
function minVal(key){return Math.min(...readings.map(r=>r[key]));}
function maxVal(key){return Math.max(...readings.map(r=>r[key]));}
function dew(t,h){
 if(h<=0 || h>100) return null;
 const a=17.62,b=243.12;
 const g=Math.log(h/100)+a*t/(b+t);
 return b*g/(a-g);
}
function renderTemperatures(){
 document.querySelectorAll(".temperature-value").forEach(el=>{el.textContent=fmt(Number(el.dataset.celsius));});
 document.querySelectorAll(".temperature-unit").forEach(el=>{el.textContent=unit();});
}

function currentConditions(){
 const r=latest, a=[];
 if(r.it>settings.maxTemp)a.push({key:"high_temp",kind:"amber",icon:"!",title:"High indoor temperature",desc:"Indoor temperature has exceeded your configured limit."});
 if(r.it<settings.minTemp)a.push({key:"low_temp",kind:"amber",icon:"!",title:"Low indoor temperature",desc:"Indoor temperature is below your configured limit."});
 if(r.ih>settings.maxHum)a.push({key:"high_humidity",kind:"amber",icon:"!",title:"High indoor humidity",desc:"Indoor humidity has exceeded your configured limit."});
 if(r.ih<settings.minHum)a.push({key:"low_humidity",kind:"amber",icon:"!",title:"Low indoor humidity",desc:"Indoor humidity is below your configured limit."});
 if(Math.abs(r.it-r.et)>2)a.push({key:"temperature_difference",kind:"blue",icon:"↕",title:"Temperature difference",desc:"Indoor and outdoor readings differ by more than 2 °C."});
 if(monitor.external_state!=="ONLINE")a.push({key:"external_sensor",kind:"red",icon:"!",title:"External sensor "+monitor.external_state.toLowerCase(),desc:"The latest external sensor sample is invalid or the data has become stale."});
 if(monitor.internal_state!=="ONLINE")a.push({key:"internal_sensor",kind:"red",icon:"!",title:"Internal sensor "+monitor.internal_state.toLowerCase(),desc:"The latest internal sensor sample is invalid or the data has become stale."});
 if(monitor.data_stale)a.push({key:"stale_data",kind:"red",icon:"!",title:"Sensor data is not updating",desc:"The newest CSV timestamp is older than the permitted monitoring window."});
 if(monitor.completeness<95)a.push({key:"data_quality",kind:"amber",icon:"!",title:"Data quality needs attention",desc:"Some CSV rows contain missing or implausible readings."});
 return a;
}

// Replay keeps its own alert history, stamped with the recorded data time,
// so it never mixes with real live-hardware alerts.
const isReplay = monitor.mode==="REPLAY";
const historyKey = isReplay ? "skynovax_alert_history_replay" : "skynovax_alert_history";
function readHistory(){
 try {
  const saved=JSON.parse(localStorage.getItem(historyKey)||'{"active":{},"events":[]}');
  return {active:saved.active||{},events:saved.events||[]};
 } catch(e){return {active:{},events:[]};}
}
function updateAlertHistory(conditions){
 const history=readHistory();
 const now=isReplay ? monitor.now_time+" (replay)" : new Date().toLocaleString();
 const current={};
 conditions.forEach(c=>{current[c.key]=c;});
 Object.keys(current).forEach(key=>{
  if(!history.active[key]){
   history.events.push({status:"TRIGGERED",key,title:current[key].title,description:current[key].desc,time:now});
  }
  history.active[key]={title:current[key].title,description:current[key].desc};
 });
 Object.keys(history.active).forEach(key=>{
  if(!current[key]){
   const old=history.active[key];
   history.events.push({status:"CLEARED",key,title:old.title,description:"Condition returned within the configured range.",time:now});
   delete history.active[key];
  }
 });
 history.events=history.events.slice(-250);
 try {localStorage.setItem(historyKey,JSON.stringify(history));} catch(e) {}
 return history;
}
let alertHistory=updateAlertHistory(currentConditions());

function alertsHTML(conditions){
 if(!conditions.length)return '<div class="alert"><div class="alert-icon green">✓</div><div><div class="alert-name">No active alerts</div><div class="alert-desc">Current readings are within your selected limits and sensor checks are passing.</div></div></div>';
 return conditions.map(x=>`<div class="alert"><div class="alert-icon ${x.kind}">${x.icon}</div><div><div class="alert-name">${x.title}</div><div class="alert-desc">${x.desc}</div><div class="alert-time">${latest.time}</div></div></div>`).join("");
}
function renderAlertHistory(){
 const target=document.getElementById("alertHistory");
 const events=alertHistory.events.slice().reverse().slice(0,30);
 if(!events.length){target.innerHTML='<p class="notice">No alert events have been recorded yet.</p>';return;}
 target.innerHTML=events.map(e=>`
  <div class="history-item">
   <div class="history-status ${e.status==="TRIGGERED"?"bad-text":"good-text"}">${e.status}</div>
   <div><div class="history-title">${e.title}</div><div class="history-desc">${e.description}</div></div>
   <div class="history-time">${e.time}</div>
  </div>`).join("");
}
function downloadAlertHistory(){
 const rows=[["Event","Alert","Description","Time"],...alertHistory.events.map(e=>[e.status,e.title,e.description,e.time])];
 const csv=rows.map(row=>row.map(csvCell).join(",")).join("\r\n");
 downloadFile("\uFEFF"+csv,"SkynovaX_Alert_History.csv","text/csv;charset=utf-8");
}
function clearAlertHistory(){
 if(!confirm("Clear the saved alert history on this browser?"))return;
 alertHistory={active:{},events:[]};
 try{localStorage.setItem(historyKey,JSON.stringify(alertHistory));}catch(e){}
 renderAlertHistory();
}

function stateClass(state){return state==="ONLINE"?"online":state==="OFFLINE"?"offline":"invalid";}
function statusHTML(){
 const dp=dew(latest.et,latest.eh);
 const gap=dp===null?null:latest.it-dp;
 const dewOn=gap!==null&&gap<=0;
 const dewText=dp===null?"N/A":fmt(dp)+" "+unit();
 const age=monitor.age_seconds<60?monitor.age_seconds.toFixed(0)+" sec":(monitor.age_seconds/60).toFixed(1)+" min";
 return `
 <div class="device"><div><div class="device-name">External DHT22</div><div class="device-desc">GPIO 4 · Temperature / Humidity</div></div><div class="device-state ${stateClass(monitor.external_state)}">${monitor.external_state}</div></div>
 <div class="device"><div><div class="device-name">Internal DHT22</div><div class="device-desc">GPIO 5 · Temperature / Humidity</div></div><div class="device-state ${stateClass(monitor.internal_state)}">${monitor.internal_state}</div></div>
 <div class="device"><div><div class="device-name">Latest data age</div><div class="device-desc">Last timestamp: ${monitor.latest_raw_time}</div></div><div class="device-state ${monitor.data_stale?"offline":"online"}">${age}</div></div>
 <div class="device"><div><div class="device-name">Valid records</div><div class="device-desc">Of ${monitor.raw_count} CSV rows</div></div><div class="device-state">${monitor.valid_count}</div></div>
 <div class="device"><div><div class="device-name">Dew point (outside air)</div><div class="device-desc">Magnus formula</div></div><div class="device-state">${dewText}</div></div>
 <div class="device"><div><div class="device-name">Surface minus dew point</div><div class="device-desc">Internal sensor = cooled surface</div></div><div class="device-state">${gap===null?"N/A":(gap>0?"+":"")+gap.toFixed(1)+" °C"}</div></div>
 <div class="device"><div><div class="device-name">Dew collection mode</div><div class="device-desc">ON when surface ≤ dew point</div></div><div class="device-state ${dewOn?"online":"invalid"}">${dewOn?"ACTIVE":"STANDBY"}</div></div>`;
}
function renderSensorHealth(){
 const age=monitor.age_seconds<60?monitor.age_seconds.toFixed(0)+" seconds":(monitor.age_seconds/60).toFixed(1)+" minutes";
 document.getElementById("sensorHealth").innerHTML=`
 <div class="device"><div><div class="device-name">External DHT22 · GPIO 4</div><div class="device-desc">Latest reading validation</div></div><div class="device-state ${stateClass(monitor.external_state)}">${monitor.external_state}</div></div>
 <div class="device"><div><div class="device-name">Internal DHT22 · GPIO 5</div><div class="device-desc">Latest reading validation</div></div><div class="device-state ${stateClass(monitor.internal_state)}">${monitor.internal_state}</div></div>
 <div class="device"><div><div class="device-name">CSV data freshness</div><div class="device-desc">Allowed age: ${monitor.stale_after.toFixed(0)} seconds</div></div><div class="device-state ${monitor.data_stale?"offline":"online"}">${age}</div></div>
 <p class="notice">ONLINE means the latest row contains plausible readings and is recent. OFFLINE means data is stale. INVALID means the latest sample is missing or outside the basic sensor range.</p>`;
}
function renderTable(){
 const rows=readings.slice(-30).reverse();
 document.getElementById("sensorTable").innerHTML=rows.map(r=>`<tr><td>${r.time}</td><td>${fmt(r.et)} ${unit()}</td><td>${r.eh.toFixed(1)}%</td><td>${fmt(r.it)} ${unit()}</td><td>${r.ih.toFixed(1)}%</td></tr>`).join("");
}

function drawChart(id,key1,key2,fill=true){
 const canvas=document.getElementById(id);if(!canvas)return;
 const w=canvas.clientWidth,h=canvas.clientHeight;if(w<10||h<10)return;
 const ctx=canvas.getContext("2d");
 const rows=readings.slice(-settings.chartRange);if(!rows.length)return;
 const ratio=window.devicePixelRatio||1;canvas.width=w*ratio;canvas.height=h*ratio;ctx.setTransform(ratio,0,0,ratio,0,0);
 const left=42,right=10,top=14,bottom=27,cw=w-left-right,ch=h-top-bottom;
 const vals=rows.flatMap(r=>[r[key1],r[key2]]);
 let min=Math.min(...vals),max=Math.max(...vals);const pad=Math.max((max-min)*.2,2);min-=pad;max+=pad;
 const y=v=>top+(1-(v-min)/(max-min))*ch;const x=i=>left+(i/(rows.length-1||1))*cw;
 ctx.font="10px Arial";ctx.fillStyle="#8292a8";ctx.strokeStyle="#263247";ctx.setLineDash([3,4]);
 for(let i=0;i<5;i++){
  const yy=top+i*ch/4;ctx.beginPath();ctx.moveTo(left,yy);ctx.lineTo(w-right,yy);ctx.stroke();
  const val=max-i*(max-min)/4;const isTemp=key1==="et"||key1==="it";ctx.fillText(isTemp?temperature(val).toFixed(0):val.toFixed(0),3,yy+3);
 }
 ctx.setLineDash([]);
 function line(key,color,area){
  ctx.beginPath();rows.forEach((r,i)=>{if(i===0)ctx.moveTo(x(i),y(r[key]));else ctx.lineTo(x(i),y(r[key]));});
  if(area){ctx.lineTo(x(rows.length-1),top+ch);ctx.lineTo(x(0),top+ch);ctx.closePath();ctx.fillStyle="rgba(57,136,255,.12)";ctx.fill();}
  ctx.beginPath();rows.forEach((r,i)=>{if(i===0)ctx.moveTo(x(i),y(r[key]));else ctx.lineTo(x(i),y(r[key]));});
  ctx.strokeStyle=color;ctx.lineWidth=2.2;ctx.stroke();
 }
 line(key1,"#3988ff",fill);line(key2,"#8c68ff",false);
 ctx.fillStyle="#8292a8";ctx.textAlign="center";
 [0,.25,.5,.75,1].forEach(p=>{const i=Math.round(p*(rows.length-1));ctx.fillText(rows[i].time.slice(11,16),x(i),h-7);});
}

function dailyGroups(){
 const groups={};
 readings.forEach(r=>{
  const day=r.time.slice(0,10);if(!groups[day])groups[day]=[];
  groups[day].push(r);
 });
 return Object.keys(groups).sort().slice(-14).reverse().map(day=>({day,rows:groups[day]}));
}
function renderAnalytics(){
 document.getElementById("avgET").textContent=fmt(avg("et"))+" "+unit();
 document.getElementById("avgIT").textContent=fmt(avg("it"))+" "+unit();
 document.getElementById("avgDiff").textContent=(temperature(avg("it")-avg("et"))-temperature(0)).toFixed(1)+" "+unit();
 document.getElementById("avgEH").textContent=avg("eh").toFixed(1)+"%";
 document.getElementById("avgIH").textContent=avg("ih").toFixed(1)+"%";
 document.getElementById("recordCount").textContent=readings.length.toLocaleString();
 document.getElementById("reportCount").textContent=readings.length.toLocaleString();
 document.getElementById("firstRecord").textContent=readings[0].time.slice(0,10);
 document.getElementById("lastRecord").textContent=latest.time.slice(0,10);

 const specs=[["External temperature","et"],["Internal temperature","it"],["External humidity","eh"],["Internal humidity","ih"]];
 document.getElementById("extremaTable").innerHTML=specs.map(([name,key])=>{
  const isTemp=key==="et"||key==="it";const suffix=isTemp?" "+unit():"%";
  return `<tr><td>${name}</td><td>${isTemp?fmt(minVal(key)):minVal(key).toFixed(1)}${suffix}</td><td>${isTemp?fmt(maxVal(key)):maxVal(key).toFixed(1)}${suffix}</td><td>${isTemp?fmt(avg(key)):avg(key).toFixed(1)}${suffix}</td></tr>`;
 }).join("");

 document.getElementById("dailyTable").innerHTML=dailyGroups().map(g=>{
  const mean=k=>g.rows.reduce((s,r)=>s+r[k],0)/g.rows.length;
  const mn=k=>Math.min(...g.rows.map(r=>r[k]));
  const mx=k=>Math.max(...g.rows.map(r=>r[k]));
  return `<tr><td>${g.day}</td><td>${fmt(mean("it"))} ${unit()}</td><td>${fmt(mn("it"))} ${unit()}</td><td>${fmt(mx("it"))} ${unit()}</td><td>${mean("ih").toFixed(1)}%</td><td>${fmt(mean("et"))} ${unit()}</td></tr>`;
 }).join("");

 document.getElementById("qualityPercent").textContent=monitor.completeness.toFixed(1)+"%";
 document.getElementById("invalidRows").textContent=monitor.invalid_count;
 document.getElementById("duplicateRows").textContent=monitor.duplicate_count;
 document.getElementById("gapRows").textContent=monitor.gap_count;
 document.getElementById("dataAge").textContent=monitor.age_seconds<60?monitor.age_seconds.toFixed(0)+" sec":(monitor.age_seconds/60).toFixed(1)+" min";
 const healthy=monitor.external_state==="ONLINE"&&monitor.internal_state==="ONLINE"&&!monitor.data_stale&&monitor.completeness>=95&&monitor.duplicate_count===0;
 const health=document.getElementById("monitorHealth");
 health.textContent=healthy?"HEALTHY":"CHECK";
 health.className="stat-value "+(healthy?"good-text":"warn-text");
 document.getElementById("reliabilityNote").textContent=
  `Checks use ${monitor.raw_count} raw rows and ${monitor.valid_count} complete valid rows. A large gap is a timestamp interval greater than ${monitor.expected_gap.toFixed(0)} seconds. Data completeness is the share of rows with plausible values for all four measurements.`;
}

function renderAll(){
 const conditions=currentConditions();
 alertHistory=updateAlertHistory(conditions);
 renderTemperatures();
 document.getElementById("overviewAlerts").innerHTML=alertsHTML(conditions);
 document.getElementById("allAlerts").innerHTML=alertsHTML(conditions);
 document.getElementById("deviceStatus").innerHTML=statusHTML();
 const sensorsOk=monitor.external_state==="ONLINE"&&monitor.internal_state==="ONLINE"&&!monitor.data_stale;
 document.getElementById("liveBadge").textContent=
  !sensorsOk?"● CHECK SENSOR STATUS":(isReplay?"● REPLAY · RECORDED ESP32 DATA":"● LIVE MONITORING");
 document.getElementById("liveBadge").classList.toggle("warning",monitor.external_state!=="ONLINE"||monitor.internal_state!=="ONLINE"||monitor.data_stale);
 renderSensorHealth();renderAlertHistory();renderTable();renderAnalytics();
 drawChart("temperature","et","it");drawChart("tempSmall","et","it");drawChart("humidity","eh","ih");
 drawChart("analyticsTemp","et","it");drawChart("analyticsHumidity","eh","ih");drawChart("analyticsDiff","et","it");
}

document.querySelectorAll(".nav-item[data-page]").forEach(item=>{
 item.addEventListener("click",()=>{
  document.querySelectorAll(".nav-item").forEach(x=>x.classList.remove("active"));
  document.querySelectorAll(".page").forEach(x=>x.classList.remove("active"));
  item.classList.add("active");const page=item.dataset.page;
  document.getElementById(page).classList.add("active");
  document.getElementById("pageTitle").textContent=page==="settings"?"System Settings":page.charAt(0).toUpperCase()+page.slice(1);
  renderAll();
 });
});

function downloadFile(content,name,type){
 const blob=new Blob([content],{type});const url=URL.createObjectURL(blob);
 const a=document.createElement("a");a.href=url;a.download=name;document.body.appendChild(a);a.click();a.remove();
 setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function csvCell(value){const text=String(value);return '"'+text.replace(/"/g,'""')+'"';}
function downloadCSV(){
 const headers=["Timestamp","External Temperature (°C)","External Humidity (%)","Internal Temperature (°C)","Internal Humidity (%)"];
 const rows=readings.map(r=>[r.time,r.et,r.eh,r.it,r.ih]);
 const csv=[headers,...rows].map(row=>row.map(csvCell).join(",")).join("\r\n");
 downloadFile("\uFEFF"+csv,"SkynovaX_Data.csv","text/csv;charset=utf-8");
}
function downloadSummary(){
 const summary=[
  ["SkynovaX Environmental Summary"],["Temperature display unit",unit()],["Valid readings",readings.length],
  ["Average external temperature",fmt(avg("et"))+" "+unit()],["Minimum external temperature",fmt(minVal("et"))+" "+unit()],["Maximum external temperature",fmt(maxVal("et"))+" "+unit()],
  ["Average internal temperature",fmt(avg("it"))+" "+unit()],["Minimum internal temperature",fmt(minVal("it"))+" "+unit()],["Maximum internal temperature",fmt(maxVal("it"))+" "+unit()],
  ["Average external humidity",avg("eh").toFixed(2)+"%"],["Average internal humidity",avg("ih").toFixed(2)+"%"],
  ["Data completeness",monitor.completeness+"%"],["Invalid rows",monitor.invalid_count],["Duplicate timestamps",monitor.duplicate_count],["Large data gaps",monitor.gap_count],
  ["External sensor state",monitor.external_state],["Internal sensor state",monitor.internal_state],["First valid record",readings[0].time],["Latest valid record",latest.time]
 ];
 const csv=summary.map(row=>row.map(csvCell).join(",")).join("\r\n");
 downloadFile("\uFEFF"+csv,"SkynovaX_Summary.csv","text/csv;charset=utf-8");
}

loadSettings();
renderAll();
window.addEventListener("resize",()=>renderAll());
</script>
</body>
</html>
"""

    replacements = {
        "__DATA__": data_json,
        "__MONITOR__": monitor_json,
        "__ET__": f"{ext_t:.2f}",
        "__EH__": f"{ext_h:.2f}",
        "__IT__": f"{int_t:.2f}",
        "__IH__": f"{int_h:.2f}",
        "__REFRESH__": str(monitor["refresh_seconds"]),
        "__MODE_LABEL__": (
            "Recorded telemetry replay"
            if monitor["mode"] == "REPLAY"
            else "Live hardware"
        ),
    }
    for key, value in replacements.items():
        html = html.replace(key, str(value))

    # st.iframe replaces st.components.v1.html in newer Streamlit versions.
    # The HTML here is built only from our own template and CSV numbers.
    if hasattr(st, "iframe"):
        st.iframe(html, height=1450)
    else:
        components.html(html, height=1450, scrolling=True)


# ---------------------------------------------------------------------
# DATA MODE + REPLAY ENGINE
# ---------------------------------------------------------------------

REPLAY_SPEEDS = [1, 5, 10, 30, 60]
SESSION_BREAK_SECONDS = 300    # a pause longer than this starts a new test session
SKIP_GAP_AFTER_SECONDS = 30    # in replay, jump over pauses instead of waiting


def seconds_from_start(raw):
    return (raw["Timestamp"] - raw["Timestamp"].iloc[0]).dt.total_seconds().to_numpy()


@st.cache_data(show_spinner=False)
def replay_bookmarks(file_mtime):
    """Find the interesting moments in the recording, straight from the data."""
    raw = read_raw_csv(file_mtime)
    secs = seconds_from_start(raw)
    times = raw["Timestamp"]

    complete = raw[NUMERIC_COLUMNS].notna().all(axis=1) & (raw["External Humidity"] > 0)
    gap = raw["Internal Temperature"] - dew_point(
        raw["External Temperature"], raw["External Humidity"]
    )
    gap = gap.where(complete)
    diff = (raw["Internal Temperature"] - raw["External Temperature"]).abs()

    # (label, replay seconds, pause there?)
    bookmarks = [("Start of recording", 0.0, False)]

    session_starts = [0] + list(np.where(np.diff(secs) > SESSION_BREAK_SECONDS)[0] + 1)
    big_breaks = [i for i in session_starts[1:] if secs[i] - secs[i - 1] > 3600]
    for i in big_breaks:
        bookmarks.append((f"Next day · {times[i]:%d %b %H:%M}", float(secs[i]), False))

    default_start = 0.0
    if gap.notna().any():
        closest = int(gap.idxmin())
        bookmarks.append(
            (f"Closest to dew point ({gap[closest]:+.1f} °C) · {times[closest]:%H:%M}",
             float(secs[closest]), True)
        )
        # Open the app at the start of the session that holds the best moment.
        default_start = float(secs[max(s for s in session_starts if s <= closest)])

    hits = np.where(diff > 2)[0]
    if len(hits):
        first = int(hits[0])
        bookmarks.append((f">2 °C alert · {times[first]:%H:%M}", float(secs[first]), True))

    return bookmarks, default_start


def _jump_to(seconds, pause=False):
    st.session_state.rp_clock = float(seconds)
    st.session_state.rp_wall = time.time()
    if pause:                       # freeze on the event so visitors can read it
        st.session_state.rp_play = False


def _scrub_moved(secs):
    _jump_to(secs[st.session_state.rp_scrub])


def replay_controls(raw, refresh_seconds, file_mtime):
    """Draw the replay controls and return the row index to show."""
    ss = st.session_state
    secs = seconds_from_start(raw)
    n = len(secs)
    bookmarks, default_start = replay_bookmarks(file_mtime)

    if ss.get("rp_rows") != n:          # first visit, or the CSV changed
        ss.rp_rows = n
        ss.rp_clock = default_start
        ss.rp_wall = time.time()
    ss.setdefault("rp_play", True)
    ss.setdefault("rp_speed", 10)

    c_play, c_speed, c_marks = st.columns([0.8, 2.6, 6.6], vertical_alignment="bottom")
    with c_play:
        st.toggle("Play", key="rp_play")
    with c_speed:
        st.radio(
            "REPLAY SPEED (× real time)",
            REPLAY_SPEEDS,
            key="rp_speed",
            horizontal=True,
            format_func=lambda v: f"{v}×",
        )
    with c_marks:
        mark_cols = st.columns(len(bookmarks))
        for col, (label, seconds, pause) in zip(mark_cols, bookmarks):
            col.button(
                label,
                key=f"rp_mark_{label}",
                on_click=_jump_to,
                args=(seconds, pause),
                width="stretch",
            )

    # Move the replay clock forward by the real time that has passed.
    wall_now = time.time()
    elapsed = min(max(wall_now - ss.get("rp_wall", wall_now), 0.0), refresh_seconds * 3.0)
    ss.rp_wall = wall_now
    if ss.rp_play:
        ss.rp_clock += elapsed * ss.rp_speed

    pos = max(int(np.searchsorted(secs, ss.rp_clock, side="right")) - 1, 0)
    if ss.rp_clock > secs[-1] + SKIP_GAP_AFTER_SECONDS:
        ss.rp_clock, pos = 0.0, 0                      # loop back to the start
    elif pos < n - 1 and ss.rp_clock - secs[pos] > SKIP_GAP_AFTER_SECONDS:
        pos += 1                                       # skip the pause between sessions
        ss.rp_clock = float(secs[pos])

    ss.rp_scrub = pos
    st.slider(
        "Replay position (drag to scrub through the recording)",
        0,
        n - 1,
        key="rp_scrub",
        on_change=_scrub_moved,
        args=(secs,),
        label_visibility="collapsed",
    )
    return pos


def replay_status(row, pos, n):
    gap = float(row["Internal Temperature"] - dew_point(
        row["External Temperature"], row["External Humidity"]))
    diff = float(row["Internal Temperature"] - row["External Temperature"])
    dew_state = "ACTIVE" if gap <= 0 else "STANDBY"
    dew_class = "ok" if gap <= 0 else "warn"
    diff_class = "warn" if abs(diff) > 2 else "ok"
    st.markdown(
        f"<div class='replay-bar'>"
        f"<b>Replaying recorded data</b> · {row['Timestamp']:%d %b %Y, %H:%M:%S} · "
        f"reading {pos + 1:,} of {n:,}"
        f" &nbsp;|&nbsp; Surface − dew point: <span class='{dew_class}'>{gap:+.1f} °C "
        f"→ {dew_state}</span>"
        f" &nbsp;|&nbsp; Inside − outside: <span class='{diff_class}'>{diff:+.1f} °C</span>"
        f"<div class='replay-note'>Real ESP32 + DHT22 readings from the SkynovaX test runs "
        f"on 11–12 Nov 2026, played back as if live. Sensor badges are judged against "
        f"the replay clock. Dew mode stays STANDBY in this recording; the switch to ACTIVE "
        f"was filmed in the demo video but not saved to this file.</div></div>",
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------
# PAGE CONTROLS
# ---------------------------------------------------------------------

# Start in REPLAY when the newest saved reading is old (no logger running,
# e.g. on Streamlit Community Cloud). Start in LIVE when fresh data is coming in.
MODE_OPTIONS = ["Live hardware", "Recorded telemetry replay"]
default_mode_index = 1
try:
    _latest = get_raw_data()["Timestamp"].iloc[-1]
    if (pd.Timestamp.now() - _latest).total_seconds() < 600:
        default_mode_index = 0
except Exception:
    pass

# The refresh selector is a Streamlit control because the interval must reach
# Python's CSV-reading loop. This makes the selected value control real backend
# polling, rather than only changing a label or a browser-side timer.
mode_col, control_col, info_col = st.columns([2.2, 1.2, 4.6], vertical_alignment="center")
with mode_col:
    mode_label = st.radio(
        "DATA SOURCE",
        MODE_OPTIONS,
        index=default_mode_index,
        horizontal=True,
        key="skynovax_mode",
    )
with control_col:
    refresh_seconds = st.radio(
        "SCREEN REFRESH (seconds)",
        options=[2, 3, 5, 10],
        index=1,
        horizontal=True,
        key="skynovax_refresh_interval",
    )
replay_mode = mode_label == MODE_OPTIONS[1]
with info_col:
    if replay_mode:
        info = (
            "Playing back the saved test data. The screen updates every "
            f"<b style='color:#9fc9ff'>{refresh_seconds} seconds</b>; "
            "use the speed and jump buttons to move through it."
        )
    else:
        info = (
            f"Backend polling is set to every <b style='color:#9fc9ff'>{refresh_seconds} "
            "seconds</b>. This controls how often the CSV is read for new sensor data. "
            "Needs the ESP32 and SkynovaX_Logger.py running."
        )
    st.markdown(
        f"<div style='padding-top:18px;color:#8191a6;font-size:11px;'>{info}</div>",
        unsafe_allow_html=True,
    )


@st.fragment(run_every=refresh_seconds)
def live_dashboard():
    try:
        raw = get_raw_data()
        if replay_mode:
            file_mtime = FILE.stat().st_mtime
            pos = replay_controls(raw, refresh_seconds, file_mtime)
            view = raw.iloc[: pos + 1]
            replay_status(raw.iloc[pos], pos, len(raw))
            df, monitor = load_sensor_data(
                view, refresh_seconds, view["Timestamp"].iloc[-1], "REPLAY"
            )
        else:
            df, monitor = load_sensor_data(
                raw, refresh_seconds, pd.Timestamp.now(), "LIVE"
            )
        dashboard(df, monitor)
    except FileNotFoundError as error:
        st.error(str(error))
        st.info(
            "Place SkynovaX_Baseline.csv in the same folder as this dashboard file."
        )
    except ValueError as error:
        st.warning(str(error))
    except Exception as error:
        st.error(f"Dashboard error: {error}")


live_dashboard()
