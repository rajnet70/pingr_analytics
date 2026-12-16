import streamlit as st
import pandas as pd
import plotly.express as px
import json
import hashlib
import html
from io import BytesIO
from datetime import datetime
from zoneinfo import ZoneInfo
import os
import base64
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed
from streamlit_autorefresh import st_autorefresh
import importlib
import pingr_data as pdata
importlib.reload(pdata)   # Streamlit Cloud can keep an old copy of this module across deploys
STORE_VERSION = "2026-12-01-v7"   # bump when the summary format changes so old cached files are re-read

st.set_page_config(page_title="Pingr Analytics", page_icon="📊", layout="wide")

# Refresh on the two-hour archive cadence; manual refresh remains available in the sidebar.
st_autorefresh(interval=7200000, key="pingr_archive_auto_refresh")

st.markdown("""
<style>
/* Prevent mobile viewport/page-level horizontal overflow. */
html,body{width:100%!important;max-width:100vw!important;overflow-x:hidden!important;box-sizing:border-box!important}
.stApp,[data-testid="stAppViewContainer"],[data-testid="stMain"],[data-testid="stMainBlockContainer"],.block-container{width:100%!important;max-width:100vw!important;min-width:0!important;overflow-x:hidden!important;box-sizing:border-box!important}
.winner-ledger,.winner-card,.winner-fields,.winner-field{width:100%;max-width:100%;min-width:0;box-sizing:border-box}
.winner-card{overflow-wrap:anywhere}
@media(max-width:767px){.block-container{padding-left:10px!important;padding-right:10px!important}.winner-fields{grid-template-columns:repeat(2,minmax(0,1fr))}.winner-card{margin-left:0!important;margin-right:0!important}}
:root{--bg:#030b16;--panel:#071a2b;--panel2:#0a2238;--line:rgba(22,177,238,.48);--cyan:#4fb3d9;--blue:#168bd0;--ice:#a9d6e8;--green:#4cc38a;--red:#e5707a;--muted:#9bb6cb;--text:#e3edf5}
.stApp{background:radial-gradient(ellipse at 76% -8%,rgba(0,173,237,.10),transparent 36%),linear-gradient(145deg,#020813,#06182a 58%,#020b17);color:var(--text)}
.stApp:before{content:"";position:fixed;inset:0;pointer-events:none;opacity:.04;background:repeating-radial-gradient(circle at 0% 82%,transparent 0 26px,rgba(22,201,245,.55) 27px 28px,transparent 29px 43px);mask-image:linear-gradient(90deg,black,transparent 24%)}
.block-container{max-width:1800px;padding:1.25rem 1.5rem 2.5rem;position:relative}
[data-testid="stHeader"]{background:rgba(2,8,19,.82);backdrop-filter:blur(14px)}
[data-testid="stSidebar"]{background:linear-gradient(180deg,#041322,#020b17)!important;border-right:1px solid rgba(22,177,238,.25)}
[data-testid="stSidebar"]>div{min-width:0}
[data-testid="stSidebarCollapseButton"],[data-testid="stSidebar"] button[kind="header"]{display:flex!important;visibility:visible!important;opacity:1!important;pointer-events:auto!important;z-index:1001!important}
@media(min-width:768px) and (max-width:1366px){[data-testid="stSidebar"]{width: min(260px, 28vw)!important}}
@media(max-width:767px){[data-testid="stSidebar"]{width:min(82vw, 320px)!important}}
[data-testid="stSidebar"]>div{padding-top:1rem}
[data-testid="stSidebar"] [data-testid="stRadio"] label{padding:11px 13px;border-radius:11px;color:#d9eaf7;font-weight:700;margin:3px 0}
[data-testid="stSidebar"] [data-testid="stRadio"] label:hover{background:rgba(0,177,238,.13)}
[data-testid="stSidebar"] [data-testid="stRadio"] label:has(input:checked){background:linear-gradient(100deg,#087fb8,#07528a);box-shadow:0 0 10px rgba(0,183,245,.14);color:white}
[data-testid="stSidebar"] [data-testid="stRadio"] input{accent-color:#4fb3d9}
.sidebar-brand{display:flex;flex-direction:column;align-items:center;padding:8px 0 26px;border-bottom:1px solid rgba(22,177,238,.16);margin-bottom:20px}
.pingr-radar{width:62px;height:62px;border-radius:50%;background:repeating-radial-gradient(circle,transparent 0 3px,rgba(48,174,239,.72) 3.7px 4.5px,transparent 5px 8px);filter:drop-shadow(0 0 8px rgba(43,174,240,.25));position:relative}
.pingr-radar:after{content:"";position:absolute;width:8px;height:8px;border-radius:50%;background:#6fb8dc;left:50%;top:50%;transform:translate(-50%,-50%);box-shadow:0 0 10px #6fb8dc}
.pingr-wordmark{font-size:2.65rem;line-height:1.05;font-weight:400;letter-spacing:-.07em;color:#6fb8dc;text-shadow:none}
.sidebar-analytics{font-size:1.05rem;color:#dceefa;margin-top:6px}
.app-topline{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid rgba(22,177,238,.18);padding:4px 0 16px;margin-bottom:18px;color:#d8eaf8}
.app-topline>div:first-child{display:flex;flex-direction:column;gap:4px}
.top-eyebrow,.page-kicker{font-size:.66rem;letter-spacing:.19em;color:#7cc4e0;font-weight:900}
.topline-right{display:flex;gap:18px;align-items:center;color:#9db9cf;font-size:.78rem}
.live-pill{border:1px solid rgba(76,195,138,.35);border-radius:999px;padding:7px 12px;color:#a8e3c4}
.live-pill i,.status-live{display:inline-block;width:8px;height:8px;background:#4cc38a;border-radius:50%;margin-right:7px;box-shadow:0 0 10px #4cc38a}
.page-heading{font-size:2rem;font-weight:900;letter-spacing:-.055em;color:#e3edf5;margin-top:3px}
.page-subheading{color:#a9c4d9;font-size:.91rem;margin:0 0 17px}
.top-status{display:flex;align-items:center;gap:12px;color:#c4d8e9;font-size:.78rem;margin:5px 0 15px}
.top-status b{font-size:.65rem;letter-spacing:.1em;color:#9ebbd2}
.status-divider{height:30px;width:1px;background:rgba(22,177,238,.25);margin:0 5px}
.archive-meta{color:#8daac1}
.kpi-grid{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px;margin:10px 0 18px}
.kpi-card{position:relative;display:grid;grid-template-columns:42px 1fr;grid-template-rows:auto auto;align-items:center;column-gap:8px;padding:13px 14px;border:1px solid rgba(22,177,238,.55);border-radius:16px;background:linear-gradient(145deg,rgba(8,34,56,.98),rgba(3,15,29,.98));box-shadow:0 0 16px rgba(0,177,238,.08),inset 0 1px rgba(255,255,255,.04);min-height:92px}
.kpi-icon{grid-row:1/3;font-size:1.8rem;color:#4fb3d9;text-align:center}
.kpi-label{font-size:.78rem;color:#d6e7f4;font-weight:700}
.kpi-value{font-size:1.8rem;font-weight:900;color:#e3edf5;line-height:1.1}
.kpi-card.green .kpi-icon,.kpi-card.green .kpi-value{color:#4cc38a}
.kpi-card.red .kpi-icon,.kpi-card.red .kpi-value{color:#e5707a}
.panel-title{font-size:1.05rem;font-weight:900;color:#e3edf5;padding:12px 14px 8px;border:1px solid rgba(22,177,238,.42);border-bottom:0;border-radius:15px 15px 0 0;background:linear-gradient(100deg,rgba(8,35,57,.98),rgba(4,18,32,.96))}
.panel-sub{font-size:.8rem;color:#8eb1c9;font-weight:500}
[data-testid="stPlotlyChart"],[data-testid="stDataFrame"]{border:1px solid rgba(22,177,238,.42);border-radius:0 0 15px 15px;overflow:hidden;background:rgba(5,21,37,.86);padding:4px}
[data-testid="stDataFrame"]{border-radius:12px}
[data-testid="stMetric"]{background:linear-gradient(145deg,rgba(8,34,56,.96),rgba(3,15,29,.98));border:1px solid rgba(22,177,238,.32);border-radius:14px;padding:13px 15px;min-height:86px}
[data-testid="stMetricLabel"]{color:#9ebbd2;font-size:.68rem;letter-spacing:.06em;text-transform:uppercase;font-weight:800}
[data-testid="stMetricValue"]{color:#e3edf5;font-weight:900;font-size:1.55rem}
.mini-metric{display:flex;align-items:center;gap:8px;padding:10px 12px;border:1px solid rgba(22,177,238,.25);border-top:0;background:rgba(5,21,37,.84);font-size:.78rem}
.mini-metric:last-child{border-radius:0 0 12px 12px}
.mini-metric span{color:#c7ddec;flex:1}.mini-metric b{font-size:.78rem}.mini-metric i{color:#607b91;font-style:normal}
.positive{color:#4cc38a}.negative{color:#e5707a}
.insight-strip{display:flex;align-items:stretch;gap:0;border:1px solid rgba(22,177,238,.48);border-radius:15px;margin:18px 0;background:linear-gradient(100deg,rgba(7,29,49,.98),rgba(3,15,29,.98));overflow:hidden}
.insight-title{display:flex;align-items:center;padding:14px 18px;color:#7cc4e0;font-weight:900;letter-spacing:.08em;min-width:155px}
.insight-cell{display:flex;flex-direction:column;justify-content:center;padding:12px 18px;border-left:1px solid rgba(22,177,238,.28);flex:1;min-width:0}
.insight-cell small{font-size:.63rem;letter-spacing:.1em;color:#8daec5;font-weight:800}
.insight-cell b{font-size:1rem;color:#e3edf5;margin:3px 0}
.insight-cell span{font-size:.76rem;color:#4cc38a}
h1,h2,h3{letter-spacing:-.04em;color:var(--text)}
h2{font-size:1.2rem!important;margin:1rem 0 .7rem!important;font-weight:850!important}
h3{font-size:1rem!important;font-weight:800!important}
.stButton button,.stDownloadButton button{border-radius:10px;border:1px solid rgba(22,177,238,.52);min-height:40px;background:linear-gradient(110deg,#075d8e,#073a63);color:#e3edf5;font-weight:800}
[data-testid="stExpander"]{border:1px solid rgba(22,177,238,.24);border-radius:12px;background:rgba(7,22,38,.84)}
[data-testid="stAlert"]{border-radius:12px}
hr{border-color:rgba(22,177,238,.16)!important}
@media(max-width:1100px){.kpi-grid{grid-template-columns:repeat(3,minmax(0,1fr))}.insight-strip{flex-wrap:wrap}.insight-cell{min-width:30%}}
@media(max-width:750px){[data-testid="stSidebar"]{min-width:175px!important}.block-container{padding:.8rem .75rem 2rem}.kpi-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.kpi-value{font-size:1.45rem}.page-heading{font-size:1.55rem}.topline-right{gap:7px;font-size:.66rem}.insight-title{min-width:100%;padding:10px 14px}.insight-cell{min-width:45%;padding:10px}.mini-metric{flex-wrap:wrap}}
/* Overview spacing and tablet-friendly table/chart hierarchy */
.top-status{margin:2px 0 13px}
.kpi-grid{grid-template-columns:repeat(5,minmax(0,1fr));gap:10px;margin:10px 0 22px}
.kpi-card{min-height:88px;padding:12px 13px}
[data-testid="stDataFrame"]{width:100%;border-radius:0 0 14px 14px;margin-bottom:4px}
[data-testid="stDataFrame"] [data-testid="glideDataEditor"]{width:100%}
.mini-metric{min-height:48px;gap:7px;padding:11px 12px}
.mini-metric span{min-width:100px}
.panel-title{min-height:48px;display:flex;align-items:center;gap:8px}
@media(max-width:1050px){
 .kpi-grid{grid-template-columns:repeat(3,minmax(0,1fr))}
 .mini-metric{flex-wrap:wrap}
 .mini-metric span{min-width:100%;flex-basis:100%}
}
@media(max-width:750px){
 .kpi-grid{grid-template-columns:repeat(2,minmax(0,1fr))}
 .block-container{padding:.75rem .7rem 2rem}
}

/* Responsive, vertically stacked winner ledger: never render a wide table on mobile. */
.winner-ledger{display:grid;grid-template-columns:minmax(0,1fr);gap:11px;margin:8px 0 4px}
.winner-card{min-width:0;border:1px solid rgba(22,177,238,.38);border-radius:13px;background:linear-gradient(145deg,rgba(8,30,49,.98),rgba(3,14,27,.98));padding:12px 13px;box-shadow:0 4px 16px rgba(0,0,0,.14)}
.winner-card-head{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:6px 12px;padding-bottom:9px;margin-bottom:9px;border-bottom:1px solid rgba(22,177,238,.22)}
.winner-card-title{font-size:.98rem;font-weight:900;color:#e3edf5;overflow-wrap:anywhere}
.winner-card-pnl{font-size:1rem;font-weight:900;color:#4cc38a;white-space:nowrap}
.winner-section-label{font-size:.62rem;letter-spacing:.12em;font-weight:900;color:#7cc4e0;margin:9px 0 6px}
.winner-fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px}
.winner-field{min-width:0;border:1px solid rgba(22,177,238,.14);border-radius:8px;background:rgba(2,12,23,.55);padding:7px 8px}
.winner-field-label{display:block;color:#91abc0;font-size:.62rem;font-weight:800;letter-spacing:.04em;margin-bottom:3px}
.winner-field-value{display:block;color:#f0f6fc;font-size:.79rem;font-weight:700;overflow-wrap:anywhere;word-break:break-word}
.winner-field-value.missing{color:#9bb0c1;font-weight:500}
.winner-card-meta{color:#829db2;font-size:.66rem;margin-top:9px;overflow-wrap:anywhere}
@media(max-width:560px){.winner-card{padding:10px}.winner-fields{grid-template-columns:repeat(2,minmax(0,1fr))}.winner-card-title{font-size:.9rem}.winner-field-value{font-size:.75rem}}

</style>
""", unsafe_allow_html=True)


class ArchiveUpload(BytesIO):
    def __init__(self, name, content):
        super().__init__(content)
        self.name = name

# Read the live archive directly from Cloudflare R2 through the read-only Worker API.
# The Worker decompresses .gz objects and returns JSONL; Streamlit does not need
# R2 or GitHub credentials.
R2_WORKER_URL = "https://binance-discord-alert.alisraja.workers.dev"
R2_INDEX_URL = f"{R2_WORKER_URL}/dashboard/index"
R2_FILE_URL = f"{R2_WORKER_URL}/dashboard/file"

@st.cache_data(ttl=60, show_spinner=False)
def r2_archive_index():
    """List every compressed archive under pingr/logs/ (cheap JSON pages).

    No date filtering happens here: pingr_data.build_items keeps files stamped
    after 27 Nov 2026 00:00 Pakistan time, and days are assigned later by the
    event timestamp (not by the UTC folder name).
    """
    objects = []
    cursor = None
    seen_cursors = set()
    last_run = None
    while True:
        params = {"cursor": cursor} if cursor else {}
        response = requests.get(R2_INDEX_URL, params=params, timeout=(15, 60))
        response.raise_for_status()
        payload = response.json()
        if not payload.get("ok", False):
            raise RuntimeError(f"R2 index returned an error: {payload}")
        objects.extend(payload.get("objects", []))
        if last_run is None:
            last_run = payload.get("last_run")
        next_cursor = payload.get("cursor")
        if not next_cursor:
            break
        if next_cursor in seen_cursors:
            raise RuntimeError("R2 index pagination returned a repeated cursor; stopping to avoid an infinite loop.")
        seen_cursors.add(next_cursor)
        cursor = next_cursor

    archives = []
    for item in objects:
        key = item.get("key", "").lstrip("/")
        if not key.lower().endswith(".gz") or not key.startswith("pingr/logs/"):
            continue
        archives.append({
            "key": item["key"],
            "name": key.rsplit("/", 1)[-1],
            "size": item.get("size", 0),
            "uploaded": item.get("uploaded")
        })
    archives.sort(key=lambda item: (item.get("uploaded") or "", item["key"]))
    return archives, last_run

def load_archive():
    objects, last_run = r2_archive_index()
    latest = max((item.get("uploaded") or item["name"] for item in objects), default="Not available")
    return objects, {
        "files": len(objects),
        "loaded": 0,
        "errors": [],
        "updated": latest,
        "last_sync": last_run,
        "objects": objects
    }

@st.cache_resource
def get_store(version=STORE_VERSION):
    """One summary per closed archive file, kept for the life of the app process."""
    store = pdata.SummaryStore()
    store.scope_cache = {}
    return store

def fetch_lines(key):
    """Stream one decompressed archive from the Worker, line by line."""
    response = requests.get(R2_FILE_URL, params={"key": key}, timeout=(15, 180), stream=True)
    try:
        response.raise_for_status()
        for raw_line in response.iter_lines():
            yield raw_line
    finally:
        response.close()

today_label = datetime.now(ZoneInfo("Asia/Karachi")).strftime("%d %b %Y")
control_left, control_right = st.columns([1, 5])
with control_left:
    if st.button("↻  Refresh archive", use_container_width=True):
        st.cache_data.clear()
        _store = get_store(STORE_VERSION)
        _store.attempts.clear()       # give previously failed files another chance
        _store.failures.clear()
        _store.scope_cache.clear()
        st.rerun()
with control_right:
    st.markdown(
        f'<div style="padding:10px 14px;border:1px solid rgba(66,184,244,.18);border-radius:11px;background:rgba(8,24,40,.72);color:#a9c5da;font-size:.82rem">'
        f'<strong style="color:#8cc9e6">CLOUDFLARE R2</strong> &nbsp;·&nbsp; Archive folders from 27 Nov 2026'
        f' &nbsp;·&nbsp; Auto-refresh every 2 hours &nbsp;·&nbsp; Source: pingr/logs/ · Start: 27 Nov 2026</div>',
        unsafe_allow_html=True
    )
try:
    with st.spinner("Reading the R2 archive index…"):
        archive_objects, archive_status = load_archive()
except Exception as exc:
    st.error(f"Could not read the Cloudflare R2 archive index: {type(exc).__name__}: {exc}")
    st.info("Check that the archive Worker exposes /dashboard/index.")
    st.stop()


def parse_files(files):
    per_file, errors = {}, []
    all_records = []
    seen_global = set()
    duplicate_count = 0
    for f in files or []:
        rows, seen_file = [], set()
        raw_text = f.getvalue().decode("utf-8-sig", errors="replace")
        for line_no, line in enumerate(raw_text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
                if not isinstance(obj, dict):
                    raise ValueError("JSON line is not an object")
                fingerprint = hashlib.sha256(
                    json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode()
                ).hexdigest()
                if fingerprint in seen_file:
                    duplicate_count += 1
                    continue
                seen_file.add(fingerprint)
                item = dict(obj)
                item["_source_file"] = f.name
                item["_line"] = line_no
                rows.append(item)
                if fingerprint not in seen_global:
                    seen_global.add(fingerprint)
                    all_records.append(item)
                else:
                    duplicate_count += 1
            except Exception as exc:
                errors.append({"file": f.name, "line": line_no, "error": str(exc)})
        per_file[f.name] = rows
    return per_file, all_records, errors, duplicate_count


def make_df(rows):
    if not rows:
        return pd.DataFrame()
    return pd.json_normalize(rows, sep=".")


def ncol(df, name):
    if name not in df.columns:
        return pd.Series(index=df.index, dtype="float64")
    return pd.to_numeric(df[name], errors="coerce")


def pattern_compact_volume(value):
    value = float(value)
    if abs(value) >= 1_000_000_000:
        return f"{value / 1_000_000_000:.2f}B"
    if abs(value) >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if abs(value) >= 1_000:
        return f"{value / 1_000:.1f}K"
    return f"{value:.0f}"


def metric_row(items):
    cols = st.columns(len(items))
    for col, (label, value) in zip(cols, items):
        col.metric(label, value)


def prepare(rows):
    df = make_df(rows)
    if df.empty:
        return df, pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
    if "event_type" not in df:
        df["event_type"] = "unknown"
    alerts = df[df.event_type.eq("alert_record")].copy()
    outcomes = df[df.event_type.eq("alert_outcome")].copy()
    generic = df[~df.event_type.isin(["alert_record", "alert_outcome"])].copy()
    for c in ["final_percent", "peak_percent", "worst_percent", "signal_score", "rsi_14", "rsi_6", "atr_pct", "vol_ratio", "btc_1h", "btc_4h", "pullback", "run24", "dist_ma20", "mfe_percent", "mae_percent", "pnl_percent", "volume_spike_5m", "volume_spike_15m", "original_quote_volume_24h", "volume_24h_quote_usdt", "original_turnover_24h", "original_liquidity_usd", "diagnostic.volume_24h_quote_usdt"]:
        if c in alerts.columns:
            alerts[c] = pd.to_numeric(alerts[c], errors="coerce")
    if not alerts.empty:
        alerts["detector"] = alerts.get("detector", pd.Series("Unknown", index=alerts.index)).fillna("Unknown")
        alerts["symbol"] = alerts.get("symbol", pd.Series("Unknown", index=alerts.index)).fillna("Unknown")
    return df, alerts, outcomes, generic


def detector_summary(alerts):
    if alerts.empty or "final_percent" not in alerts:
        return pd.DataFrame()
    a = alerts.copy()
    a["final_percent"] = pd.to_numeric(a["final_percent"], errors="coerce")
    a = a.dropna(subset=["final_percent"])
    if a.empty:
        return pd.DataFrame()
    # Consistent descriptive outcome bands used by the upgraded dashboard:
    # win >= +1%, loss <= -0.5%, neutral between those thresholds.
    a["outcome_class"] = "neutral"
    a.loc[a["final_percent"] >= 1.0, "outcome_class"] = "win"
    a.loc[a["final_percent"] <= -0.5, "outcome_class"] = "loss"
    out = a.groupby("detector", dropna=False).agg(
        alerts=("final_percent", "size"),
        wins=("outcome_class", lambda x: int((x == "win").sum())),
        losses=("outcome_class", lambda x: int((x == "loss").sum())),
        neutral=("outcome_class", lambda x: int((x == "neutral").sum())),
        avg_return=("final_percent", "mean"),
        median_return=("final_percent", "median"),
        avg_peak=("peak_percent", "mean") if "peak_percent" in a.columns else ("final_percent", "mean"),
    ).reset_index()
    decisive = out.wins + out.losses
    out["win_rate"] = (out.wins / decisive.replace(0, pd.NA) * 100).fillna(0)
    return out


def latest_outcomes(outcomes):
    """Keep the latest timestamped evaluation per alert_id; never merge with alert_record."""
    if outcomes.empty or not {"alert_id", "result"}.issubset(outcomes.columns):
        return pd.DataFrame()
    out = outcomes.copy()
    if "timestamp" in out:
        out["_parsed_timestamp"] = pd.to_datetime(out["timestamp"], errors="coerce", utc=True)
        out = out.sort_values("_parsed_timestamp")
    out = out.dropna(subset=["alert_id"]).drop_duplicates(subset=["alert_id"], keep="last")
    return out.drop(columns=["_parsed_timestamp"], errors="ignore")



def enrich_alert_records_with_outcomes(alert_records, outcomes, tolerance_seconds=180):
    """
    Attach outcome data only when an alert_record can be uniquely linked.
    Build 4.4.1 creates alert_id as SYMBOL_<unix-seconds> immediately before
    Discord dispatch; build_alert_record captures alert_time after dispatch and
    additional market-data lookups. A 15-second tolerance can therefore miss
    the correct outcome. Allow up to 180 seconds, but still require exact symbol,
    one unique candidate ID, and one-to-one ID usage. Symbol-only joins are forbidden.
    """
    base = alert_records.copy().reset_index(drop=True)
    latest = latest_outcomes(outcomes)
    base["matched_alert_id"] = pd.NA
    base["outcome_match_status"] = "No unique alert_id/time match"
    if base.empty or latest.empty or not {"alert_id", "symbol"}.issubset(latest.columns):
        return base

    outcome_by_id = {}
    parsed_outcomes = latest.copy()
    parsed_outcomes["_id_symbol"] = parsed_outcomes["alert_id"].astype(str).str.rsplit("_", n=1).str[0]
    parsed_outcomes["_id_epoch"] = pd.to_numeric(
        parsed_outcomes["alert_id"].astype(str).str.extract(r"_(\d{10})$")[0],
        errors="coerce"
    )
    for _, outcome in parsed_outcomes.dropna(subset=["_id_epoch"]).iterrows():
        outcome_by_id[str(outcome["alert_id"])] = outcome

    candidates_by_row = {}
    for idx, alert in base.iterrows():
        direct_id = alert.get("alert_id")
        if pd.notna(direct_id) and str(direct_id) in outcome_by_id:
            candidates_by_row[idx] = [str(direct_id)]
            continue

        alert_symbol = str(alert.get("symbol", "")).strip()
        alert_time_value = alert.get("alert_time", alert.get("timestamp"))
        alert_time = pd.to_datetime(alert_time_value, errors="coerce", utc=True)
        if not alert_symbol or pd.isna(alert_time):
            candidates_by_row[idx] = []
            continue
        alert_epoch = alert_time.timestamp()
        matches = parsed_outcomes[
            parsed_outcomes["_id_symbol"].eq(alert_symbol)
            & parsed_outcomes["_id_epoch"].notna()
            & ((parsed_outcomes["_id_epoch"] - alert_epoch).abs() <= tolerance_seconds)
        ]["alert_id"].astype(str).drop_duplicates().tolist()
        candidates_by_row[idx] = matches

    id_usage = {}
    for ids in candidates_by_row.values():
        # Count every possible claim, including candidates from ambiguous rows.
        # This prevents another row from consuming an ID that is also ambiguous.
        for alert_id in set(ids):
            id_usage[alert_id] = id_usage.get(alert_id, 0) + 1

    outcome_fields = [
        col for col in latest.columns
        if col.startswith("original_") or col in {
            "pnl_percent", "mfe_percent", "mae_percent", "result", "timestamp",
            "entry_price", "exit_price", "timeframe"
        }
    ]
    for field in outcome_fields:
        if field not in base.columns:
            base[field] = pd.NA

    for idx, ids in candidates_by_row.items():
        if len(ids) != 1:
            base.at[idx, "outcome_match_status"] = (
                "Ambiguous: multiple candidate IDs" if len(ids) > 1 else "Unmatched: no verified ID"
            )
            continue
        alert_id = ids[0]
        if id_usage.get(alert_id, 0) != 1:
            base.at[idx, "outcome_match_status"] = "Ambiguous: ID maps to multiple alert records"
            continue
        outcome = outcome_by_id.get(alert_id)
        if outcome is None:
            continue
        base.at[idx, "matched_alert_id"] = alert_id
        base.at[idx, "outcome_match_status"] = "Matched by alert_id"
        for field in outcome_fields:
            base.at[idx, field] = outcome.get(field, pd.NA)

    return base


def compact_volume(value):
    if pd.isna(value):
        return "—"
    value = float(value)
    if abs(value) >= 1_000_000_000:
        return f"{value / 1_000_000_000:.2f}B"
    if abs(value) >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if abs(value) >= 1_000:
        return f"{value / 1_000:.1f}K"
    return f"{value:.0f}"


def outcome_counts(frame):
    if frame.empty or "result" not in frame:
        return {"alerts": 0, "wins": 0, "losses": 0, "neutral": 0, "decisive_rate": float("nan")}
    result = frame["result"].astype(str).str.lower()
    wins, losses, neutral = int(result.eq("win").sum()), int(result.eq("loss").sum()), int(result.eq("neutral").sum())
    decisive = wins + losses
    return {"alerts": len(frame), "wins": wins, "losses": losses, "neutral": neutral,
            "decisive_rate": wins / decisive * 100 if decisive else float("nan")}


def render_outcome_intelligence(outcomes):
    """Analyses alert_outcome stream independently from detector alert_record rows."""
    st.markdown('<div class="pingr-eyebrow">05 / Signal intelligence</div>', unsafe_allow_html=True)
    st.header("Signal intelligence")
    latest = latest_outcomes(outcomes)
    if latest.empty:
        st.info("No usable alert_outcome records with alert IDs were found in these logs.")
        return

    for col in ["original_volume_5m", "original_price_change_5m", "original_rsi_15m",
                "original_score", "pnl_percent", "mfe_percent", "mae_percent"]:
        if col in latest:
            latest[col] = pd.to_numeric(latest[col], errors="coerce")

    c = outcome_counts(latest)
    metric_row([
        ("Unique evaluated alerts", f"{c['alerts']:,}"),
        ("Wins", f"{c['wins']:,}"),
        ("Losses", f"{c['losses']:,}"),
        ("Neutral", f"{c['neutral']:,}"),
        ("Decisive win rate", f"{c['decisive_rate']:.1f}%" if pd.notna(c["decisive_rate"]) else "—"),
    ])
    st.caption("Latest timestamped outcome per alert_id. Decisive win rate excludes neutral outcomes. This is a different stream from tracked detector records.")

    st.subheader("5-minute volume spike")
    if "original_volume_5m" in latest:
        bins = [
            ("<1.5×", lambda x: x < 1.5), ("1.5–3×", lambda x: 1.5 <= x < 3),
            ("3–5×", lambda x: 3 <= x < 5), ("5–10×", lambda x: 5 <= x < 10),
            (">10×", lambda x: x >= 10),
        ]
        rows = []
        for label, test in bins:
            group = latest[latest.original_volume_5m.notna() & latest.original_volume_5m.map(test)]
            stats = outcome_counts(group)
            rows.append({"Volume ratio": label, "Alerts": stats["alerts"], "Wins": stats["wins"],
                         "Losses": stats["losses"], "Neutral": stats["neutral"],
                         "Win rate · decisive": stats["decisive_rate"]})
        volume_table = pd.DataFrame(rows)
        st.dataframe(volume_table.style.format({"Win rate · decisive": "{:.1f}%"}), use_container_width=True, hide_index=True)
        high = latest[latest.original_volume_5m >= 5]
        low = latest[latest.original_volume_5m.notna() & (latest.original_volume_5m < 5)]
        hs, ls = outcome_counts(high), outcome_counts(low)
        st.info(
            f"Exploratory split: ≥5× has {hs['wins']} wins / {hs['losses']} losses / {hs['neutral']} neutral "
            f"({hs['decisive_rate']:.1f}% decisive win rate); below 5× has {ls['wins']} / {ls['losses']} / "
            f"{ls['neutral']} ({ls['decisive_rate']:.1f}%). Observational sample only—not a live filter recommendation."
        )
    else:
        st.info("The uploaded alert_outcome records do not contain original_volume_5m.")

    left, right = st.columns(2)
    with left:
        st.subheader("RSI 15m by outcome")
        if "original_rsi_15m" in latest:
            bands = [("<30", lambda x:x<30),("30–40",lambda x:30<=x<40),("40–50",lambda x:40<=x<50),
                     ("50–60",lambda x:50<=x<60),("60–70",lambda x:60<=x<70),("≥70",lambda x:x>=70)]
            rs=[]
            for label, fn in bands:
                g=latest[latest.original_rsi_15m.notna() & latest.original_rsi_15m.map(fn)]
                z=outcome_counts(g)
                rs.append({"RSI band":label,"Alerts":z["alerts"],"Wins":z["wins"],"Losses":z["losses"],
                           "Neutral":z["neutral"],"Decisive win %":z["decisive_rate"]})
            st.dataframe(pd.DataFrame(rs).style.format({"Decisive win %":"{:.1f}"}),use_container_width=True,hide_index=True)
        else:
            st.caption("RSI 15m is not present in this outcome stream.")
    with right:
        st.subheader("MACD by timeframe")
        macd_rows=[]
        for field,label in [("original_macd_5m","5m"),("original_macd_15m","15m"),("original_macd_1h","1h")]:
            if field not in latest: continue
            known=latest[latest[field].map(lambda x:isinstance(x,bool))]
            for bullish,group_label in [(True,"Bullish"),(False,"Not bullish")]:
                g=known[known[field].eq(bullish)]
                z=outcome_counts(g)
                macd_rows.append({"TF":label,"State":group_label,"Alerts":z["alerts"],"W/L/N":f"{z['wins']}/{z['losses']}/{z['neutral']}",
                                  "Decisive win %":z["decisive_rate"]})
        if macd_rows:
            st.dataframe(pd.DataFrame(macd_rows).style.format({"Decisive win %":"{:.1f}"}),use_container_width=True,hide_index=True)
        else:
            st.caption("MACD fields are not present in this outcome stream.")

    st.subheader("Score calibration")
    if "original_score" in latest:
        score_bands=[("≤8",lambda x:x<=8),("9–10",lambda x:9<=x<=10),("11–12",lambda x:11<=x<=12),
                     ("13–16",lambda x:13<=x<=16),("17+",lambda x:x>=17)]
        score_rows=[]
        for label,fn in score_bands:
            g=latest[latest.original_score.notna() & latest.original_score.map(fn)]
            z=outcome_counts(g)
            score_rows.append({"Score":label,"Alerts":z["alerts"],"Wins":z["wins"],"Losses":z["losses"],
                               "Neutral":z["neutral"],"Decisive win %":z["decisive_rate"]})
        st.dataframe(pd.DataFrame(score_rows).style.format({"Decisive win %":"{:.1f}"}),use_container_width=True,hide_index=True)
        st.caption("Score bands are descriptive. Small samples and overlapping signal conditions prevent causal conclusions.")

    st.subheader("Price movement and outcome")
    required={"original_price_change_5m","original_rsi_15m","original_volume_5m"}
    available=[x for x in ["original_price_change_5m","original_volume_5m","original_rsi_15m","pnl_percent","mfe_percent","mae_percent"] if x in latest]
    if available:
        summary=[]
        for result in ["win","loss","neutral"]:
            g=latest[latest.result.astype(str).str.lower().eq(result)]
            row={"Outcome":result.title(),"Alerts":len(g)}
            for field in available:
                row[field.replace("original_","").replace("_"," ")] = pd.to_numeric(g[field],errors="coerce").median()
            summary.append(row)
        st.dataframe(pd.DataFrame(summary).round(3),use_container_width=True,hide_index=True)
    st.caption("All comparisons use the latest logged evaluation per alert ID. They describe this sample and do not establish future predictive performance.")


def synopsis_observations(alerts, generic):
    notes = []
    perf = detector_summary(alerts)
    if not perf.empty:
        eligible = perf[perf.alerts >= 2]
        if not eligible.empty:
            best = eligible.sort_values("avg_return", ascending=False).iloc[0]
            worst = eligible.sort_values("avg_return").iloc[0]
            if best.detector == worst.detector:
                notes.append(("info", f"{best.detector} is the only detector with at least two closed alerts in this log."))
            else:
                notes.append(("good", f"{best.detector} had the strongest average return ({best.avg_return:+.2f}%)."))
                notes.append(("warn", f"{worst.detector} had the weakest average return ({worst.avg_return:+.2f}%)."))
    if not alerts.empty and {"peak_percent", "final_percent"}.issubset(alerts.columns):
        peak = pd.to_numeric(alerts.peak_percent, errors="coerce")
        final = pd.to_numeric(alerts.final_percent, errors="coerce")
        giveback = (peak >= 1) & (final < 0)
        count = int(giveback.sum())
        if count:
            notes.append(("warn", f"{count} alert(s) reached at least +1% peak but closed negative — review profit giveback."))
    mom = alerts[alerts.detector.eq("Momentum")].copy() if not alerts.empty else pd.DataFrame()
    if len(mom) >= 5 and "signal_score" in mom and "final_percent" in mom:
        scores = pd.to_numeric(mom.signal_score, errors="coerce")
        returns = pd.to_numeric(mom.final_percent, errors="coerce")
        valid = pd.DataFrame({"score": scores, "return": returns}).dropna()
        if len(valid) >= 5 and valid.score.nunique() > 1 and valid["return"].nunique() > 1:
            corr = valid.score.corr(valid["return"])
            if corr <= -0.35:
                notes.append(("warn", "Higher Momentum scores are not translating into better returns in this sample; monitor across more logs."))
            elif corr >= 0.35:
                notes.append(("good", "Momentum score and return move positively together in this sample; validate with more logs."))
            else:
                notes.append(("info", "No clear Momentum score/return relationship in this sample."))
    if generic.empty:
        notes.append(("info", "No generic scanner snapshots were present."))
    else:
        sent = generic.get("alert_sent", pd.Series(False, index=generic.index)).fillna(False).astype(bool).sum()
        notes.append(("info", f"Scanner recorded {len(generic)} snapshots, with {int(sent)} marked alert_sent."))
    return notes



if not archive_objects:
    st.warning("No compressed JSONL log files were found in the R2 archive.")
    st.stop()

# ---- Scope: one Pakistan day, or every day accumulated -------------------------
store = get_store(STORE_VERSION)
items_all = pdata.build_items(archive_objects)
if not items_all:
    st.warning("No archive files from 27 Nov 2026 (Pakistan time) onwards were found yet.")
    st.stop()
days_available = pdata.available_days(items_all)
ALL_DAYS = "All days · accumulated"
scope_options = [d.isoformat() for d in reversed(days_available)] + [ALL_DAYS]
# Tuning is most useful on the full history, so opening it switches the view to
# "All days" (once per visit; you can still pick a single day afterwards).
_nav_now = st.session_state.get("pingr_nav_v2")
if _nav_now in ("Tuning", "Config Lab") and st.session_state.get("_prev_nav") not in ("Tuning", "Config Lab"):
    st.session_state["pingr_scope"] = ALL_DAYS
st.session_state["_prev_nav"] = _nav_now
scope_col, scope_info_col = st.columns([2, 5])
with scope_col:
    scope_choice = st.selectbox(
        "View", scope_options, key="pingr_scope",
        format_func=lambda v: v if v == ALL_DAYS else datetime.fromisoformat(v).strftime("%a %d %b %Y") + " (PKT day)",
        help="Pick one Pakistan-time day, or accumulate every day from 27 Nov.")
scope_day = None if scope_choice == ALL_DAYS else datetime.fromisoformat(scope_choice).date()
scope_items = items_all if scope_day is None else pdata.items_for_day(items_all, scope_day)

# Load a few not-yet-cached files per run (newest first) so the page shows data
# immediately and fills in; each closed file is parsed once and kept as a tiny summary.
load_order = sorted(scope_items, key=lambda i: i["stamp"], reverse=True)
files_remaining = pdata.load_pending(store, load_order, fetch_lines, max_files=8, workers=4)
failed_files = store.failed_items(scope_items)
errors = [{"file": k.rsplit("/", 1)[-1], "line": 0, "error": e} for k, e in failed_files]
loaded_count = len(store.summaries(scope_items))
archive_status["loaded"] = loaded_count
archive_status["errors"] = errors
with scope_info_col:
    if files_remaining:
        st.progress(loaded_count / max(1, len(scope_items)),
                    text=f"Loading archives… {loaded_count}/{len(scope_items)} files cached. The page fills in as files arrive.")
    else:
        st.caption(f"{loaded_count} of {len(scope_items)} archive files loaded for this view.")
if errors:
    with st.expander(f"{len(errors)} archive file(s) could not be read (retried 3 times)"):
        st.write(errors[:200])

scope_summaries = store.summaries(scope_items)
if not scope_summaries:
    st.info("First files are still loading…")
    if files_remaining:
        st.rerun()
    st.stop()

_cache_key = (scope_choice, tuple(sorted((s["key"], s["size"]) for s in scope_summaries)))
if _cache_key not in store.scope_cache:
    if len(store.scope_cache) >= 3:
        store.scope_cache.pop(next(iter(store.scope_cache)))
    store.scope_cache[_cache_key] = pdata.build_scope(scope_summaries, scope_day)
scope = store.scope_cache[_cache_key]
duplicate_count = scope["duplicates"]
snap_df = scope["snapshots"]

rec_df, alerts, outcomes, generic_rec = prepare(scope["records"])
for _frame in (rec_df, alerts, outcomes, generic_rec):
    if not _frame.empty:
        # alert_record rows carry alert_time (not timestamp); use whichever exists.
        _t = (pd.to_datetime(_frame["timestamp"], errors="coerce", utc=True)
              if "timestamp" in _frame.columns else pd.Series(pd.NaT, index=_frame.index, dtype="datetime64[ns, UTC]"))
        for _alt in ("alert_time", "evaluated_at", "time", "ts"):
            if _alt in _frame.columns:
                _t = _t.fillna(pd.to_datetime(_frame[_alt], errors="coerce", utc=True))
        _frame["_ts"] = _t
_parts = [f for f in (rec_df, snap_df) if f is not None and not f.empty]
combined = pd.concat(_parts, ignore_index=True, sort=False) if _parts else pd.DataFrame()
_gparts = [f for f in (generic_rec, snap_df) if f is not None and not f.empty]
generic = pd.concat(_gparts, ignore_index=True, sort=False) if _gparts else pd.DataFrame()
if combined.empty and not scope["event_counts"]:
    st.error("No valid JSON objects found in the loaded archive files.")
    st.stop()
if "_ts" not in combined.columns:
    combined["_ts"] = pd.NaT
valid = alerts.dropna(subset=["final_percent"]).copy() if not alerts.empty and "final_percent" in alerts else pd.DataFrame()

# Newest loaded archive file (by the timestamp in its name) drives the "latest" panels.
latest_summary = max(scope_summaries, key=lambda s: s["stamp"] or datetime.min.replace(tzinfo=ZoneInfo("UTC")))
latest_name = latest_summary["name"]
latest_time = pd.Timestamp(latest_summary["last"]) if latest_summary["last"] else pd.NaT
latest_time_pak = latest_time.tz_convert("Asia/Karachi").strftime("%d %b %Y · %I:%M:%S %p PKT") if pd.notna(latest_time) else "Timestamp unavailable"

today_hero_label = datetime.now(ZoneInfo("Asia/Karachi")).strftime("%a · %d %b %Y")
st.sidebar.markdown(
    '<div class="sidebar-brand"><div class="pingr-radar"></div><div class="pingr-wordmark">pingr</div><div class="sidebar-analytics">Analytics</div></div>',
    unsafe_allow_html=True
)
page_options = ["Overview", "Patterns", "Config Lab", "Tuning", "Insights", "Gate & Shadow", "Missed Movers", "Findings", "Scanner", "Alerts", "Paper Trades", "Logs"]
active_page = st.sidebar.radio("NAVIGATION", page_options, label_visibility="collapsed", key="pingr_nav_v2")
scope_label = "All days · accumulated" if scope_day is None else scope_day.strftime("%a %d %b %Y")
st.markdown(
    f'<div class="app-topline"><div><span class="top-eyebrow">PINGR / ANALYTICS</span><b>{scope_label}</b></div>'
    f'<div class="topline-right"><span class="live-pill"><i></i> R2 CONNECTED</span>'
    f'<span class="top-cycle">{loaded_count}/{len(scope_items)} files</span></div></div>',
    unsafe_allow_html=True
)

# ------------------------------------------------------------------ helpers
def fmt_value(x, kind):
    if x is None or pd.isna(x):
        return "—"
    x = float(x)
    if kind == "volume":
        if abs(x) >= 1e9: return f"{x/1e9:.2f}B"
        if abs(x) >= 1e6: return f"{x/1e6:.1f}M"
        if abs(x) >= 1e3: return f"{x/1e3:.1f}K"
        return f"{x:.0f}"
    if kind == "multiple": return f"{x:.2f}×"
    if kind == "percent": return f"{x:+.2f}%"
    return f"{x:.1f}"

def style_fig(fig, height=300):
    fig.update_layout(height=height, margin=dict(l=8, r=8, t=30, b=8),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      font=dict(color="#b9cddc", size=13), legend_title_text="",
                      legend=dict(orientation="h", y=1.12, x=0))
    fig.update_xaxes(gridcolor="rgba(22,177,238,.12)")
    fig.update_yaxes(gridcolor="rgba(22,177,238,.12)")
    return fig

def kpis_html(cards):
    html_cards = "".join(
        f'<div class="kpi-card {tone}"><div class="kpi-icon">{icon}</div><div class="kpi-label">{label}</div><div class="kpi-value">{value}</div></div>'
        for icon, label, value, tone in cards)
    st.markdown(f'<div class="kpi-grid">{html_cards}</div>', unsafe_allow_html=True)

def page_head(kicker, title, sub):
    st.markdown(f'<div class="page-kicker">{kicker}</div><div class="page-heading">{title}</div><div class="page-subheading">{sub}</div>', unsafe_allow_html=True)

def to_pkt(series):
    return pd.to_datetime(series, errors="coerce", utc=True).dt.tz_convert("Asia/Karachi")

# ------------------------------------------------------------- prepared data
def _utc_ns(series):
    """Same datetime precision on both sides (pandas refuses to merge s/us/ns mismatches)."""
    return pd.to_datetime(series, utc=True, errors="coerce").astype("datetime64[ns, UTC]")

alerts_x = alerts.copy() if not alerts.empty else pd.DataFrame()
if not alerts_x.empty and not outcomes.empty:
    # Alert records don't carry liquidity; their outcome records do (original_*).
    # Strict link: same coin + alert_id time within 180 s, one-to-one only.
    try:
        alerts_x = enrich_alert_records_with_outcomes(alerts_x, outcomes)
    except Exception as _exc:
        st.caption(f"Could not link alerts to outcomes: {_exc}")
if not alerts_x.empty:
    alerts_x["final_percent"] = pd.to_numeric(alerts_x.get("final_percent"), errors="coerce")
    alerts_x["Result"] = "Open"
    _f = alerts_x["final_percent"]
    alerts_x.loc[_f.notna(), "Result"] = "Neutral"
    alerts_x.loc[_f >= pdata.WIN_PCT, "Result"] = "Win"
    alerts_x.loc[_f <= pdata.LOSS_PCT, "Result"] = "Loss"
    alerts_x["Time (PKT)"] = to_pkt(alerts_x["_ts"]) if "_ts" in alerts_x else pd.NaT
if not alerts_x.empty:
    alerts_x["Score"] = pd.to_numeric(alerts_x["signal_score"], errors="coerce") if "signal_score" in alerts_x else float("nan")
    if "original_score" in alerts_x:
        alerts_x["Score"] = alerts_x["Score"].fillna(pd.to_numeric(alerts_x["original_score"], errors="coerce"))
    _liq_cols = [c for c in ["original_volume_24h", "volume_24h", "original_quote_volume_24h", "diagnostic.volume_24h_quote_usdt", "volume_24h_quote_usdt",
                             "original_turnover_24h", "original_liquidity_usd"] if c in alerts_x.columns]
    alerts_x["Liquidity"] = float("nan")
    for _c in _liq_cols:
        alerts_x["Liquidity"] = alerts_x["Liquidity"].combine_first(pd.to_numeric(alerts_x[_c], errors="coerce"))
    # Fill gaps from the nearest market snapshot (same coin, within 3 minutes).
    _lc = "diagnostic.volume_24h_quote_usdt"
    if alerts_x["Liquidity"].isna().any() and not snap_df.empty and _lc in snap_df.columns and "symbol" in alerts_x:
        _ms = snap_df[snap_df[pdata.stage_col(snap_df)].astype(str).eq(pdata.MARKET_STAGE)] if pdata.stage_col(snap_df) else snap_df
        _ms = _ms[["symbol", "_ts", _lc]].dropna().sort_values("_ts")
        _al = alerts_x[["symbol", "_ts"]].copy()
        _al["_ts"] = _utc_ns(_al["_ts"])
        _al["_i"] = _al.index
        _al = _al.dropna(subset=["_ts"]).sort_values("_ts")
        if not _ms.empty and not _al.empty:
            _ms["_ts"] = _utc_ns(_ms["_ts"])
            _m = pd.merge_asof(_al, _ms, on="_ts", by="symbol", tolerance=pd.Timedelta(seconds=900), direction="backward")
            _fill = _m.set_index("_i")[_lc]
            alerts_x["Liquidity"] = alerts_x["Liquidity"].fillna(_fill.reindex(alerts_x.index))
if not alerts_x.empty:
    alerts_x["Heat"] = float("nan")
    alerts_x["RSI5"] = float("nan")
    alerts_x["RSI15"] = pd.to_numeric(alerts_x["original_rsi_15m"], errors="coerce") if "original_rsi_15m" in alerts_x else float("nan")
    _sc = pdata.stage_col(snap_df) if not snap_df.empty else None
    if _sc:
        _want = {"diagnostic.heat_index": "Heat", "diagnostic.rsi_5m": "RSI5", "diagnostic.rsi_15m": "RSI15_snap"}
        _have = [c for c in _want if c in snap_df.columns]
        if _have:
            _ind = snap_df[snap_df[_sc].astype(str).eq(pdata.INDICATOR_STAGE)][["symbol", "_ts"] + _have].sort_values("_ts")
            _al = alerts_x[["symbol", "_ts"]].copy()
            _al["_ts"] = _utc_ns(_al["_ts"])
            _al["_i"] = _al.index
            _al = _al.dropna(subset=["_ts"]).sort_values("_ts")
            if not _ind.empty and not _al.empty:
                _ind["_ts"] = _utc_ns(_ind["_ts"])
                _m = pd.merge_asof(_al, _ind, on="_ts", by="symbol", tolerance=pd.Timedelta(seconds=900), direction="backward").set_index("_i")
                for _src, _dst in _want.items():
                    if _src in _m.columns:
                        alerts_x[_dst] = _m[_src].reindex(alerts_x.index)
                if "RSI15_snap" in alerts_x.columns:
                    alerts_x["RSI15"] = alerts_x["RSI15"].fillna(pd.to_numeric(alerts_x["RSI15_snap"], errors="coerce"))
if not alerts_x.empty and not snap_df.empty:
    try:
        _ff = pdata.join_snapshot_features(alerts_x, snap_df)
        for _c in _ff.columns:
            alerts_x[_c] = _ff[_c]
    except Exception as _exc:
        st.caption(f"Feature join skipped: {_exc}")
feature_cols = [c for c in alerts_x.columns if c.startswith(pdata.FEATURE_PREFIX)] if not alerts_x.empty else []


def render_radar(alerts_df, snaps):
    """Coins on the radar: busiest coins per PKT trading session or whole day, logs only."""
    st.markdown("### Coins on the radar")
    mode = st.radio("Group by", ["By session", "Whole day"], horizontal=True, key="radar_mode")
    rd = pdata.session_radar(snaps, alerts_df, "day" if mode == "Whole day" else "session")
    if rd.empty:
        st.info("No coin activity in this view yet.")
        return
    days = sorted(rd["Session day"].unique(), reverse=True)
    c1, c2, c3 = st.columns(3)
    with c1:
        day = st.selectbox("Day (Pakistan time)", days, format_func=lambda x: x.strftime("%a %d %b"), key="radar_day")
    with c2:
        sort_by = st.selectbox("Sort by", ["Biggest move", "Most alerts", "Most seen", "24h volume"], key="radar_sort")
    with c3:
        only_missed = st.checkbox("Only coins with no alert", key="radar_missed")
    r = rd[rd["Session day"] == day].copy()
    if only_missed:
        r = r[r["Alerts"] == 0]
    sessions = ["Whole day"] if mode == "Whole day" else list(pdata.SESSIONS)
    if r["Move %"].notna().sum() == 0:
        st.caption("No price or 5m-change history was logged for this day, so moves are blank. Alerts, results and volume are still shown.")
    keyf = {"Biggest move": lambda x: x["Move %"].abs().fillna(-1), "Most alerts": lambda x: x["Alerts"],
            "Most seen": lambda x: x["Times seen"], "24h volume": lambda x: x["24h volume"].fillna(-1)}[sort_by]
    for ses in sessions:
        g = r[r["Session"] == ses]
        full = rd[(rd["Session day"] == day) & (rd["Session"] == ses)]
        n_quiet = int((~(g["Move %"].notna() | (g["Alerts"] > 0))).sum())
        g = g[g["Move %"].notna() | (g["Alerts"] > 0)]
        hrs = "" if ses == "Whole day" else f" · {pdata.SESSION_HOURS[ses]} PKT"
        w, l = int(full["Wins"].sum()), int(full["Losses"].sum())
        wr = f"{w / (w + l) * 100:.0f}%" if w + l else "—"
        st.markdown(f"**{ses}{hrs}** — {int(full['Move %'].notna().sum())} coins with a move · {int(full['Alerts'].sum())} alerts · win rate {wr}")
        if g.empty:
            st.caption("Nothing in this session.")
            continue
        g = g.assign(_k=keyf(g)).sort_values("_k", ascending=False).head(15)
        show = pd.DataFrame({
            "Coin": g["Coin"], "Move %": g["Move %"].round(2), "Basis": g["Basis"], "Range %": g["Range %"].round(2),
            "Times seen": g["Times seen"], "Alerts": g["Alerts"],
            "Wins / Losses": g["Wins"].astype(str) + " / " + g["Losses"].astype(str),
            "24h volume (M$)": (g["24h volume"] / 1e6).round(1), "Days with alerts": g["Days with alerts"]})
        st.dataframe(show, use_container_width=True, hide_index=True)
        if n_quiet:
            st.caption(f"{n_quiet} other coins had no measurable move and no alert, so they are hidden. 'est.' = chained from logged 5m changes, a rough guide.")


def render_shadow_macd(done, snaps):
    """Log-only MACD recorded while MACD is switched off in the scanner (Build 4.4.2 onward)."""
    st.markdown("#### Shadow MACD (log-only test data)")
    st.caption("MACD is off in the scanner, so this is what MACD would have said at the time. It does not affect any alert.")
    s_cols = [c for c in (snaps.columns if snaps is not None and not snaps.empty else []) if "shadow_macd" in c and c.endswith(".bullish")]
    n_snap = int(snaps[s_cols].notna().any(axis=1).sum()) if s_cols else 0
    flds = {"5m": "shadow_macd.5m.bullish", "15m": "shadow_macd.15m.bullish", "1h": "shadow_macd.1h.bullish"}
    have = {k: v for k, v in flds.items() if done is not None and not done.empty and v in done.columns}
    n_alert = int(done[list(have.values())].notna().any(axis=1).sum()) if have else 0
    c1, c2 = st.columns(2)
    c1.metric("Snapshots with shadow MACD", f"{n_snap:,}")
    c2.metric("Finished alerts with shadow MACD", f"{n_alert:,}")
    if not have or n_alert == 0:
        st.info("No finished alerts carry shadow MACD yet. It appears on alerts fired after the 4.4.2 deploy, once their results are in.")
        return
    d = done.copy()
    rows = []
    for tf, col in have.items():
        flag = d[col].map(lambda v: bool(v) if pd.notna(v) else None)
        for lab_, val in (("bullish", True), ("not bullish", False)):
            g = d[flag == val]
            if len(g):
                w_ = int((g["Result"] == "Win").sum()); l_ = int((g["Result"] == "Loss").sum())
                rows.append({"MACD": tf, "State": lab_, "Alerts": len(g), "Wins": w_, "Losses": l_,
                             "Win rate": f"{w_ / (w_ + l_) * 100:.0f}%" if (w_ + l_) else "—"})
    if rows:
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    if n_alert < 30:
        st.caption(f"Only {n_alert} finished alerts so far, so treat these win rates as a first look, not a result.")


def render_feature_lab(done_f, key):
    """Every scanner feature we log, ranked, with a tidy limit and a check on later alerts."""
    try:
        _cfg = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "live_config.json")))
    except Exception:
        _cfg = {}
    if done_f.empty:
        st.info("No finished alerts yet.")
        return
    # score parts and alert-record diagnostics are already columns on the alerts; snapshot features carry the F· prefix
    own = [c for c in done_f.columns if c.startswith(("score_diagnostics.", "signal_quality_diagnostics.", "volume_diagnostics.", "indicator_diagnostics."))]
    feats = [c for c in feature_cols + own if c in done_f.columns]
    lab = pdata.feature_lab(done_f, feats) if feats else pd.DataFrame()
    if lab.empty:
        st.info("Not enough finished alerts with these features yet (need at least 5 winners and 5 losers with recorded values). They fill in as new logs arrive.")
        st.caption(f"Features found on alerts so far: {len(feats)}")
        return
    st.caption(f"{len(lab)} features measured on {len(done_f)} finished alerts. Limit = the strictest tidy value that keeps every winner. 'Later' columns test that limit on the most recent 40% of alerts after working it out on the earlier 60%.")
    pick = lab.assign(Strength=lab["Edge"].abs()).sort_values("Strength", ascending=False)
    top = pick.head(15).iloc[::-1]
    fig = px.bar(top, x="Edge", y="Feature", orientation="h", color="Winners higher?",
                 color_discrete_map={True: "#4cc38a", False: "#e5707a"})
    st.plotly_chart(style_fig(fig, 420), use_container_width=True)
    show = pick.drop(columns=["_col", "Strength", "Winners higher?"]).copy()
    if "Direction" in show:
        show["Limit"] = show.apply(lambda r: ("≥ " if r.get("Direction") == "min" else "≤ ") + f"{r['Limit']:.4g}" if pd.notna(r.get("Limit")) else "—", axis=1)
        show = show.drop(columns=["Direction"])
    show["Edge"] = show["Edge"].map(lambda v: f"{v:+.2f}")
    for c in ("Winners median", "Losers median"):
        show[c] = show[c].map(lambda v: f"{v:.4g}")
    st.dataframe(show, use_container_width=True, hide_index=True)

    # buyer pressure against the live bullish / bearish settings
    bp = [c for c in feats if "taker_buy_ratio" in c and pd.to_numeric(done_f[c], errors="coerce").notna().sum() >= 10]
    if bp:
        st.markdown("#### Buyer pressure vs the live settings")
        bull = _cfg.get("taker_buy_ratio_bullish", 0.56); bear = _cfg.get("taker_buy_ratio_bearish", 0.44)
        st.caption(f"Live: bullish at {bull}, bearish at {bear}. Win rate among decisive alerts by buyer share of volume.")
        col = st.selectbox("Buyer-pressure measure", bp, key=f"{key}_bp")
        x = pd.to_numeric(done_f[col], errors="coerce")
        band = pd.cut(x, [-1, bear, bull, 2], labels=[f"Below {bear} (sellers)", f"{bear}–{bull} (neutral)", f"Above {bull} (buyers)"])
        g = done_f.assign(Band=band).dropna(subset=["Band"]).groupby("Band", observed=True).agg(
            Alerts=("Result", "size"), Wins=("Result", lambda r: int((r == "Win").sum())),
            Losses=("Result", lambda r: int((r == "Loss").sum())), Median_move=("final_percent", "median")).reset_index()
        g["Win rate"] = (g["Wins"] / (g["Wins"] + g["Losses"]).replace(0, pd.NA) * 100).map(lambda v: f"{v:.0f}%" if pd.notna(v) else "—")
        g["Median move"] = g.pop("Median_move").map(lambda v: f"{v:+.2f}%" if pd.notna(v) else "—")
        st.dataframe(g, use_container_width=True, hide_index=True)

    # one feature in detail: win rate by thirds
    st.markdown("#### One feature in detail")
    fsel = st.selectbox("Feature", pick["_col"].tolist(), format_func=lambda c: c.replace(pdata.FEATURE_PREFIX, ""), key=f"{key}_one")
    d = done_f[done_f["Result"].isin(["Win", "Loss"])].copy()
    d["Band"] = pdata.bin_labels(d[fsel])
    d = d.dropna(subset=["Band"])
    if len(d) >= 6:
        t = d.groupby("Band").agg(Alerts=("Result", "size"), Wins=("Result", lambda r: int((r == "Win").sum())),
                                  From=(fsel, "min"), To=(fsel, "max")).reset_index()
        t["Win rate %"] = (t["Wins"] / t["Alerts"] * 100).round(0)
        t["Range"] = t.apply(lambda r: f"{r['From']:.4g} to {r['To']:.4g}", axis=1)
        t = t.set_index("Band").reindex([b for b in ["Low", "Mid", "High", "All"] if b in set(t["Band"])]).reset_index()
        fig = px.bar(t, x="Band", y="Win rate %", text="Alerts")
        fig.update_traces(marker_color="#4fb3d9")
        st.plotly_chart(style_fig(fig, 240), use_container_width=True)
        st.dataframe(t[["Band", "Range", "Alerts", "Wins", "Win rate %"]], use_container_width=True, hide_index=True)
    else:
        st.info("Not enough decisive alerts with this feature yet.")
n_alerts = len(alerts_x)
wins = int((alerts_x["Result"] == "Win").sum()) if n_alerts else 0
losses = int((alerts_x["Result"] == "Loss").sum()) if n_alerts else 0
neutral = int((alerts_x["Result"] == "Neutral").sum()) if n_alerts else 0
decisive_rate = wins / (wins + losses) * 100 if wins + losses else float("nan")
median_move = alerts_x["final_percent"].median() if n_alerts else float("nan")

_stage_c = pdata.stage_col(snap_df) if not snap_df.empty else None
market_snap = snap_df[snap_df[_stage_c].astype(str).eq(pdata.MARKET_STAGE)] if _stage_c else pd.DataFrame()
indicator_snap = snap_df[snap_df[_stage_c].astype(str).eq(pdata.INDICATOR_STAGE)] if _stage_c else pd.DataFrame()
eval_df = latest_outcomes(outcomes)
if not eval_df.empty:
    eval_df = eval_df.copy()
    eval_df["result"] = eval_df["result"].astype(str).str.lower()
    eval_df = eval_df[eval_df["result"].isin(["win", "loss", "neutral"])]

def all_days_table():
    summ = store.summaries(items_all)
    n = len(summ)
    cache = store.scope_cache.get("day_table_cache")
    if cache is None or cache[0] != n:
        cache = (n, pdata.day_table(summ))
        store.scope_cache["day_table_cache"] = cache
    return cache[1]

# =========================================================================
if active_page == "Overview":
    page_head("01 / OVERVIEW", "How is Pingr doing?", f"{scope_label} · alerts, results and what the scanner saw.")
    kpis_html([
        ("◉", "Alerts", f"{n_alerts:,}", "cyan"),
        ("↗", "Winners (≥ +1%)", f"{wins:,}", "green"),
        ("↘", "Losers (≤ −0.5%)", f"{losses:,}", "red"),
        ("◎", "Win rate (decisive)", f"{decisive_rate:.0f}%" if pd.notna(decisive_rate) else "—", "green"),
        ("≈", "Median final move", f"{median_move:+.2f}%" if pd.notna(median_move) else "—", "cyan"),
    ])
    if n_alerts:
        verdict = (f"{wins} winners and {losses} losers out of {n_alerts} alerts"
                   + (f" ({neutral} in between)" if neutral else "") + ".")
        if wins + losses < 20:
            verdict += " Small sample, so treat the win rate as indicative only."
        st.info(verdict)
    else:
        st.info("No alerts recorded in this view yet.")

    # render_radar(alerts_x, snap_df)  # parked: needs real price history in the logs (Build 4.4.2 onward)

    if n_alerts:
        if scope_day is None:
            dt = all_days_table()
            if not dt.empty:
                long = dt.melt(id_vars="Day (PKT)", value_vars=["Wins", "Losses", "Neutral"], var_name="Result", value_name="Count")
                fig = px.bar(long, x="Day (PKT)", y="Count", color="Result", barmode="stack",
                             color_discrete_map={"Wins": "#4cc38a", "Losses": "#e5707a", "Neutral": "#5d7a90"})
                st.markdown("### Alerts per day")
                st.plotly_chart(style_fig(fig), use_container_width=True)
        else:
            tmp = alerts_x.dropna(subset=["Time (PKT)"]).copy()
            if not tmp.empty:
                tmp["Hour"] = tmp["Time (PKT)"].dt.hour
                hourly = tmp.groupby(["Hour", "Result"]).size().reset_index(name="Alerts")
                fig = px.bar(hourly, x="Hour", y="Alerts", color="Result", barmode="stack",
                             color_discrete_map={"Win": "#4cc38a", "Loss": "#e5707a", "Neutral": "#5d7a90", "Open": "#4fb3d9"})
                st.markdown("### Alerts by hour (Pakistan time)")
                st.plotly_chart(style_fig(fig), use_container_width=True)

        fin = alerts_x.dropna(subset=["final_percent"]).sort_values("_ts")
        if len(fin) >= 3:
            c1, c2 = st.columns(2)
            with c1:
                st.markdown("### Cumulative result")
                cum = fin.assign(Cumulative=fin["final_percent"].cumsum().round(2), Alert=range(1, len(fin) + 1))
                fig = px.line(cum, x="Alert", y="Cumulative")
                fig.update_traces(line_color="#4cc38a")
                st.plotly_chart(style_fig(fig, 260), use_container_width=True)
                st.caption("Running total of each alert's final move (%), in time order. A rising line = the scanner is paying.")
            with c2:
                st.markdown("### How alerts ended")
                fig = px.histogram(fin, x="final_percent", nbins=30)
                fig.update_traces(marker_color="#4fb3d9")
                fig.add_vline(x=pdata.WIN_PCT, line_color="#4cc38a")
                fig.add_vline(x=pdata.LOSS_PCT, line_color="#e5707a")
                st.plotly_chart(style_fig(fig, 260), use_container_width=True)
                st.caption("Green line = win (+1%), red line = loss (−0.5%).")

        st.markdown("### Best and worst coins")
        by_sym = alerts_x.groupby("symbol").agg(Alerts=("symbol", "size"),
            Wins=("Result", lambda r: int((r == "Win").sum())),
            Losses=("Result", lambda r: int((r == "Loss").sum())),
            Median_move=("final_percent", "median"),
            Avg_score=("Score", "mean"), Liq=("Liquidity", "median"),
            Type=(("detector" if "detector" in alerts_x.columns else "symbol"),
                  lambda s: ", ".join(sorted(set(s.dropna().astype(str)))) if "detector" in alerts_x.columns else "—")).reset_index()
        by_sym["Median move"] = by_sym.pop("Median_move").map(lambda v: f"{v:+.2f}%" if pd.notna(v) else "—")
        by_sym["Score"] = by_sym.pop("Avg_score").map(lambda v: f"{v:.1f}" if pd.notna(v) else "not scored")
        by_sym["Liquidity"] = by_sym.pop("Liq").map(lambda v: fmt_value(v, "volume"))
        by_sym = by_sym[["symbol", "Type", "Alerts", "Wins", "Losses", "Median move", "Score", "Liquidity"]]
        st.caption("Score is only worked out for Momentum alerts. Setup alerts (Bounce, Pullback, Early Move, Breakout) are not scored.")
        left, right = st.columns(2)
        with left:
            st.caption("Most alerts")
            st.dataframe(by_sym.sort_values("Alerts", ascending=False).head(8).rename(columns={"symbol": "Coin"}), use_container_width=True, hide_index=True)
        with right:
            st.caption("Most wins")
            st.dataframe(by_sym.sort_values(["Wins", "Alerts"], ascending=False).head(8).rename(columns={"symbol": "Coin"}), use_container_width=True, hide_index=True)

    st.markdown("### What the scanner saw")
    ev_totals = {}
    for (_d, _et), _c in scope["event_counts"].items():
        ev_totals[_et] = ev_totals.get(_et, 0) + _c
    kpis_html([
        ("⌕", "Scan skips", f"{ev_totals.get('scanner_skip', 0):,}", "cyan"),
        ("⛔", "Gate rejections", f"{ev_totals.get('scanner_gate_rejection', 0):,}", "red"),
        ("▤", "Market snapshots", f"{len(market_snap):,}", "cyan"),
        ("◈", "Distinct coins", f"{int(market_snap['symbol'].nunique()) if (not market_snap.empty and 'symbol' in market_snap) else 0:,}", "cyan"),
        ("⏱", "Latest data", latest_time_pak.split(" · ")[1] if " · " in latest_time_pak else "—", "green"),
    ])

# =========================================================================
elif active_page == "Patterns":
    page_head("02 / PATTERNS", "What separates winners?", "Day by day first, then how alerts differ from the normal market.")
    st.markdown("### Day by day (Pakistan time)")
    dt = all_days_table()
    if dt.empty:
        st.info("The day-by-day table appears once files are loaded.")
    else:
        shown = dt.copy()
        shown["Median 24h liquidity (USDT)"] = shown["Median 24h liquidity (USDT)"].map(lambda v: fmt_value(v, "volume"))
        shown["Median 5m volume spike"] = shown["Median 5m volume spike"].map(lambda v: fmt_value(v, "multiple"))
        shown["Weak 5m move share"] = shown["Weak 5m move share"].map(lambda v: f"{v*100:.0f}%" if pd.notna(v) else "—")
        shown = shown.drop(columns=["Gate regime", "Files"])
        st.dataframe(shown, use_container_width=True, hide_index=True)
        st.caption(f"Built from {len(store.summaries(items_all))} of {len(items_all)} files. The gate regime changed on 26 Nov 12:05 UTC (0.5% move / 50M → 0.25% / 25M), so days before and after are not like-for-like.")
        if len(dt) > 1:
            c1, c2 = st.columns(2)
            with c1:
                fig = px.bar(dt, x="Day (PKT)", y=["Wins", "Losses"], barmode="group",
                             color_discrete_map={"Wins": "#4cc38a", "Losses": "#e5707a"})
                st.plotly_chart(style_fig(fig, 260), use_container_width=True)
            with c2:
                d2 = dt.copy(); d2["Weak 5m move %"] = d2["Weak 5m move share"] * 100
                fig = px.line(d2, x="Day (PKT)", y="Weak 5m move %", markers=True)
                fig.update_traces(line_color="#4fb3d9")
                st.plotly_chart(style_fig(fig, 260), use_container_width=True)
                st.caption("Share of rejected pairs that failed only the 5m price-move gate.")

    st.markdown(f"### Alerts vs the normal market · {scope_label}")
    st.caption("Baseline = every liquid coin the scanner looked at (before the move and volume gates). Alerts should sit well above it on volume and move; if not, the gates aren't selective.")
    specs = [
        ("24h liquidity", "volume", market_snap, "diagnostic.volume_24h_quote_usdt", ["original_quote_volume_24h", "original_volume_24h", "original_turnover_24h", "original_liquidity_usd"]),
        ("5m volume ratio", "multiple", market_snap, "diagnostic.volume_spike_5m", ["original_volume_5m"]),
        ("5m price change", "percent", market_snap, "diagnostic.price_change_5m_pct", ["original_price_change_5m"]),
        ("15m RSI", "number", indicator_snap, "diagnostic.rsi_15m", ["original_rsi_15m"]),
        ("Signal score", "number", pd.DataFrame(), "", ["original_score"]),
    ]
    rows, chart_rows = [], []
    for label, kind, base_df, base_col, ecols in specs:
        base = pd.to_numeric(base_df[base_col], errors="coerce").median() if (not base_df.empty and base_col in base_df) else None
        ecol = next((c for c in ecols if c in eval_df.columns), None) if not eval_df.empty else None
        vals = {}
        if ecol:
            e = pd.to_numeric(eval_df[ecol], errors="coerce")
            vals["All alerts"] = e.median()
            vals["Winners"] = e[eval_df["result"] == "win"].median()
            vals["Losers"] = e[eval_df["result"] == "loss"].median()
            nw = int(e[eval_df["result"] == "win"].notna().sum()); nl = int(e[eval_df["result"] == "loss"].notna().sum())
        else:
            nw = nl = 0
        rows.append({"Metric": label, "Market baseline": fmt_value(base, kind),
                     "All alerts": fmt_value(vals.get("All alerts"), kind),
                     "Winners": fmt_value(vals.get("Winners"), kind), "Losers": fmt_value(vals.get("Losers"), kind),
                     "Winners / losers n": f"{nw} / {nl}" + ("  ⚠ low" if min(nw, nl) < 20 else "")})
        if base and vals.get("All alerts") is not None and pd.notna(vals.get("All alerts")) and kind in ("multiple", "volume") and base != 0:
            chart_rows.append({"Metric": label, "Alerts ÷ market": vals["All alerts"] / base})
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    if chart_rows:
        fig = px.bar(pd.DataFrame(chart_rows), x="Alerts ÷ market", y="Metric", orientation="h")
        fig.update_traces(marker_color="#4fb3d9")
        st.plotly_chart(style_fig(fig, 200), use_container_width=True)
        st.caption("How many times higher the typical alert is than the typical coin (1× = no different).")
    if not market_snap.empty:
        st.caption(f"Baseline: {len(market_snap):,} snapshots · {int(market_snap['symbol'].nunique()) if 'symbol' in market_snap else 0} coins · gates {pdata._gate_regime(market_snap)}")

    st.markdown("### Results by signal score and liquidity")
    st.caption("Win = final move ≥ +1%, loss ≤ −0.5%. Counts, not percentages, so you can see how many alerts sit in each band.")
    band_src = alerts_x[alerts_x["Result"].isin(["Win", "Loss", "Neutral"])] if n_alerts else pd.DataFrame()
    cmap = {"Win": "#4cc38a", "Loss": "#e5707a", "Neutral": "#5d7a90"}
    cs, cl = st.columns(2)
    with cs:
        sc = band_src.dropna(subset=["Score"]) if not band_src.empty else pd.DataFrame()
        if sc.empty:
            st.info("No scores recorded for the finished alerts yet.")
        else:
            order = ["≤8", "9–10", "11–12", "13–16", "17+"]
            sc = sc.assign(Band=pd.cut(sc["Score"], [-1, 8, 10, 12, 16, 999], labels=order).astype(str))
            g = sc.groupby(["Band", "Result"]).size().reset_index(name="Alerts")
            fig = px.bar(g, x="Band", y="Alerts", color="Result", barmode="stack", category_orders={"Band": order}, color_discrete_map=cmap)
            st.markdown("**By signal score**")
            st.plotly_chart(style_fig(fig, 280), use_container_width=True)
    with cl:
        lq = band_src.dropna(subset=["Liquidity"]) if not band_src.empty else pd.DataFrame()
        if lq.empty:
            st.info("No liquidity values available for the finished alerts yet.")
        else:
            order = ["<50M", "50–100M", "100–250M", "250M–1B", "1B+"]
            lq = lq.assign(Band=pd.cut(lq["Liquidity"], [0, 5e7, 1e8, 2.5e8, 1e9, 1e15], labels=order).astype(str))
            g = lq.groupby(["Band", "Result"]).size().reset_index(name="Alerts")
            fig = px.bar(g, x="Band", y="Alerts", color="Result", barmode="stack", category_orders={"Band": order}, color_discrete_map=cmap)
            st.markdown("**By 24h liquidity (USDT)**")
            st.plotly_chart(style_fig(fig, 280), use_container_width=True)
    if not band_src.empty:
        def _band_table(col, bins, labels):
            t = band_src.dropna(subset=[col]).copy()
            t["Band"] = pd.cut(t[col], bins, labels=labels).astype(str)
            out = t.groupby("Band").agg(Alerts=("Result", "size"), Wins=("Result", lambda r: int((r == "Win").sum())),
                                        Losses=("Result", lambda r: int((r == "Loss").sum())),
                                        Median_move=("final_percent", "median")).reindex(labels).dropna(how="all").reset_index()
            out["Win rate"] = (out["Wins"] / (out["Wins"] + out["Losses"]).replace(0, pd.NA) * 100).map(lambda v: f"{v:.0f}%" if pd.notna(v) else "—")
            out["Median move"] = out.pop("Median_move").map(lambda v: f"{v:+.2f}%" if pd.notna(v) else "—")
            return out
        with st.expander("Band tables (win rate and median move)"):
            st.caption("Score")
            st.dataframe(_band_table("Score", [-1, 8, 10, 12, 16, 999], ["≤8", "9–10", "11–12", "13–16", "17+"]), use_container_width=True, hide_index=True)
            st.caption("24h liquidity")
            st.dataframe(_band_table("Liquidity", [0, 5e7, 1e8, 2.5e8, 1e9, 1e15], ["<50M", "50–100M", "100–250M", "250M–1B", "1B+"]), use_container_width=True, hide_index=True)

# =========================================================================
elif active_page == "Config Lab":
    page_head("03 / CONFIG LAB", "Which settings does the evidence support changing?",
              f"{scope_label} · one row per scanner setting. Nothing here changes the scanner or its config.")
    import os
    try:
        live_cfg = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "live_config.json")))
    except Exception:
        live_cfg = {}
    done_c = alerts_x[alerts_x["Result"].isin(["Win", "Loss", "Neutral"])].copy() if n_alerts else pd.DataFrame()
    n_w_c = int((done_c["Result"] == "Win").sum()) if not done_c.empty else 0
    n_l_c = int((done_c["Result"] == "Loss").sum()) if not done_c.empty else 0
    st.caption(f"Based on {len(done_c)} finished alerts ({n_w_c} wins, {n_l_c} losses). Current values come from the live config snapshot: {live_cfg.get('_source', 'not found')}")
    if n_w_c < 10:
        st.warning("Fewer than 10 winners so far. The statuses below are placeholders until more alerts accumulate.")

    specs = [
        ("min_24h_quote_volume_usdt", "24h liquidity floor", "Liquidity", "min", "volume"),
        ("heat_price_min", "5m price-move floor", "original_price_change_5m", "min", "percent"),
        ("volume_spike_threshold", "5m volume-spike floor", "original_volume_5m", "min", "multiple"),
        ("min_score_alert", "Minimum signal score", "Score", "min", "number"),
        ("rsi_alert_max", "RSI ceiling (alert max / hard ceiling)", "RSI15", "max", "number"),
        ("(no setting)", "Heat score", "Heat", "min", "number"),
        ("(no setting)", "5m RSI ceiling", "RSI5", "max", "number"),
    ]
    summary, proposal = [], []
    for key, label, col, direction, kind in specs:
        cur = live_cfg.get(key)
        cur_txt = (fmt_value(cur, kind) if isinstance(cur, (int, float)) else "—")
        if kind == "percent" and isinstance(cur, (int, float)):
            cur_txt = f"{cur:g}%"
        row = {"Setting": f"{label} ({key})" if key != "(no setting)" else label, "Current": cur_txt}
        if done_c.empty or col not in done_c.columns or done_c[col].notna().sum() < 10:
            row.update({"Free limit": "—", "Win rate": "—", "Alerts kept": "—", "Holds on later alerts?": "—", "Status": "No data yet"})
            summary.append(row); continue
        nr = pdata.no_regret(done_c, col, direction)
        ho = pdata.holdout(done_c, col, direction)
        if nr is None:
            row.update({"Free limit": "—", "Win rate": "—", "Alerts kept": "—", "Holds on later alerts?": "—", "Status": "Too few winners"})
            summary.append(row); continue
        sign = "≥ " if direction == "min" else "≤ "
        row["Free limit"] = sign + fmt_value(nr["threshold"], kind)
        row["Win rate"] = (f"{nr['wr_before']*100:.0f}% → {nr['wr_after']*100:.0f}%" if nr["wr_after"] is not None and nr["wr_before"] is not None else "—")
        row["Alerts kept"] = f"{nr['kept']} of {nr['total']}"
        if ho is None:
            row["Holds on later alerts?"] = "Not enough alerts to test"
        else:
            row["Holds on later alerts?"] = (f"Yes: {ho['losers_removed']} losers removed, 0 winners lost" if ho["winners_lost"] == 0 and ho["losers_removed"] > 0
                                             else "No change" if ho["winners_lost"] == 0 else f"No: lost {ho['winners_lost']} winner(s)")
        conf = "Good" if n_w_c >= 30 else "Fair" if n_w_c >= 15 else "Low"
        if n_w_c < 10:
            status = "Too few winners"
        elif nr["losers_removed"] == 0:
            status = "No free filter"
        elif ho is not None and ho["winners_lost"] > 0:
            status = "Doesn't hold up"
        elif ho is not None and ho["losers_removed"] == 0:
            status = "Unproven (no effect on later alerts)"
        elif ho is None:
            status = f"Candidate, untested ({conf})"
        else:
            status = f"Candidate ({conf})"
        row["Status"] = status
        summary.append(row)
        if status.startswith("Candidate") and key != "(no setting)" and isinstance(cur, (int, float)):
            proposal.append((key, cur, nr["threshold"], nr))
    for rcol, rlab in (("RSI15", "15m RSI"), ("RSI5", "5m RSI")):
        for q, qlab in ((0.0, "keeps every winner"), (0.05, "middle 90% of winners")):
            bn = pdata.band_no_regret(done_c, rcol, q) if (not done_c.empty and rcol in done_c.columns) else None
            row = {"Setting": f"{rlab} entry band, {qlab}", "Current": "no floor; ceiling " + (f"{live_cfg.get('rsi_alert_max'):g}" if live_cfg.get("rsi_alert_max") is not None else "—")}
            if bn is None:
                row.update({"Free limit": "—", "Win rate": "—", "Alerts kept": "—", "Holds on later alerts?": "—", "Status": "Too few winners / no data"})
            else:
                bh = pdata.band_holdout(done_c, rcol, q)
                row["Free limit"] = f"{bn['lo']:g} – {bn['hi']:g}"
                row["Win rate"] = f"{bn['wr_before']*100:.0f}% → {bn['wr_after']*100:.0f}%" if bn["wr_after"] is not None and bn["wr_before"] is not None else "—"
                row["Alerts kept"] = f"{bn['kept']} of {bn['total']}"
                if bh is None:
                    row["Holds on later alerts?"] = "Not enough alerts to test"
                else:
                    row["Holds on later alerts?"] = (f"Yes: {bh['losers_removed']} losers removed, {bh['winners_lost']} winners lost" if bh["losers_removed"] > bh["winners_lost"]
                                                     else f"No: removed {bh['losers_removed']} losers, lost {bh['winners_lost']} winners")
                helps = bn["losers_removed"] > bn["winners_lost"]
                row["Status"] = ("Candidate: ceiling via config, floor needs a scanner change" if helps and (bh is None or bh["losers_removed"] > bh["winners_lost"])
                                 else "No clear help")
            summary.append(row)
    st.markdown("### Summary")
    st.dataframe(pd.DataFrame(summary), use_container_width=True, hide_index=True)
    st.caption("Free limit = the strictest limit that would have kept every winner so far and still removed some losers. It is worked out on the earlier 60% of alerts and tested on the later 40% ('Holds on later alerts?'). It only knows about alerts that already passed today's gates.")

    st.markdown("### Proposed changes (not applied)")
    own_c = [c for c in done_c.columns if c.startswith(("score_diagnostics.", "signal_quality_diagnostics.", "volume_diagnostics.", "indicator_diagnostics."))] if not done_c.empty else []
    feats_c = [c for c in feature_cols + own_c if c in done_c.columns]
    try:
        lab_c = pdata.feature_lab(done_c, feats_c) if feats_c else pd.DataFrame()
        props = pdata.build_proposals(done_c, live_cfg, lab_c)
    except Exception as _exc:
        props = pd.DataFrame()
        st.caption(f"Could not build proposals: {_exc}")
    if props.empty:
        st.info("Nothing qualifies yet. A proposal needs a limit that removes more losers than winners and does not fail on the later alerts. That is a valid answer on a small sample.")
    else:
        def _fmt_prop(r):
            return fmt_value(r["Proposed"], r["Kind"]) if r["Kind"] in ("volume", "multiple", "percent") else f"{r['Proposed']:.4g}"
        def _fmt_now(r):
            return fmt_value(r["Now"], r["Kind"]) if pd.notna(r["Now"]) and r["Kind"] in ("volume", "multiple", "percent") else (f"{r['Now']:g}" if pd.notna(r["Now"]) else "none")
        view = pd.DataFrame({
            "Action": props["Action"],
            "Setting": props["Setting"],
            "Now": props.apply(_fmt_now, axis=1),
            "Proposed": props.apply(lambda r: ("≥ " if r["Direction"] == "min" else "≤ ") + _fmt_prop(r), axis=1),
            "Type": props["Type"],
            "Losers removed": props["Losers removed"],
            "Winners lost": props["Winners lost"],
            "Win rate": props.apply(lambda r: f"{r['Win rate before']*100:.0f}% → {r['Win rate after']*100:.0f}%", axis=1),
            "Kept": props.apply(lambda r: f"{r['Kept']} of {r['Total']}", axis=1),
            "Later alerts": props["Later alerts"],
            "Confidence": props["Confidence"],
            "From": props["Source"],
            "Config key": props["Config key"],
        })
        st.dataframe(view, use_container_width=True, hide_index=True)
        st.caption("Config now = the setting already exists, so it can be changed in config.json without code. Needs scanner change = no setting yet (or no gate), so it needs a small scanner change first. Free = keeps every winner so far. Trade-off = loses a winner or two but removes more losers. Later alerts = the same limit applied only to the most recent 40% of alerts.")
        now_df = props[(props["Action"] == "Config now") & props["Type"].str.startswith("Free")]
        if not now_df.empty:
            best = now_df.sort_values("_net", ascending=False).drop_duplicates("Config key")
            diff = {r["Config key"]: {"now": (float(r["Now"]) if pd.notna(r["Now"]) else None), "proposed": float(f"{r['Proposed']:.6g}")} for _, r in best.iterrows()}
            st.markdown("**Free config changes, ready to copy**")
            st.code(json.dumps(diff, indent=2), language="json")
        st.caption("Change one setting at a time, log it in changes.json, and let Insights → Changes measure it. Nothing is applied from this page.")

    tabs = st.tabs(["RSI", "Winner ranges", "Liquidity bands", "MACD", "Cooldown", "Win/loss rule", "Detectors", "Coins", "Can't measure yet", "Feature Lab"])
    with tabs[0]:
        done_r = done_c
        st.caption("Live RSI settings: " + ", ".join(f"{k}={live_cfg.get(k)}" for k in ["rsi_alert_max", "rsi_hard_ceiling", "rsi_scoring_high_threshold", "rsi_volume_bypass_threshold", "volume_exhaustion_rsi_threshold"]) +
                   ". Config can set a ceiling (rsi_alert_max). An RSI floor or band would need a scanner change.")
        if done_r.empty or ("RSI15" not in done_r.columns and "RSI5" not in done_r.columns):
            st.info("No RSI values on finished alerts yet.")
        else:
            rsi_edges = [0, 30, 40, 50, 60, 70, 80, 101]
            rsi_labels = ["<30", "30–40", "40–50", "50–60", "60–70", "70–80", "80+"]
            for rcol, rlab in (("RSI15", "15m RSI"), ("RSI5", "5m RSI")):
                if rcol not in done_r.columns or done_r[rcol].notna().sum() < 5:
                    st.info(f"No {rlab} values yet.")
                    continue
                st.markdown(f"### {rlab}: results by band")
                rb = done_r.dropna(subset=[rcol]).copy()
                rb["Band"] = pd.cut(pd.to_numeric(rb[rcol], errors="coerce"), rsi_edges, labels=rsi_labels, right=False).astype(str)
                tb = rb.groupby("Band").agg(Alerts=("Result", "size"), Wins=("Result", lambda r: int((r == "Win").sum())),
                                            Losses=("Result", lambda r: int((r == "Loss").sum())), Median_move=("final_percent", "median")).reindex(rsi_labels).dropna(how="all").reset_index()
                tb["Win rate"] = (tb["Wins"] / (tb["Wins"] + tb["Losses"]).replace(0, pd.NA) * 100).map(lambda v: f"{v:.0f}%" if pd.notna(v) else "—")
                tb["Median move"] = tb.pop("Median_move").map(lambda v: f"{v:+.2f}%" if pd.notna(v) else "—")
                cA, cB = st.columns(2)
                with cA:
                    fig = px.bar(tb, x="Band", y=["Wins", "Losses"], barmode="group", color_discrete_map={"Wins": "#4cc38a", "Losses": "#e5707a"})
                    st.plotly_chart(style_fig(fig, 260), use_container_width=True)
                with cB:
                    st.dataframe(tb, use_container_width=True, hide_index=True)
                sc_df = rb.assign(RSI=pd.to_numeric(rb[rcol], errors="coerce"))
                fig = px.scatter(sc_df, x="RSI", y="final_percent", color="Result",
                                 color_discrete_map={"Win": "#4cc38a", "Loss": "#e5707a", "Neutral": "#5d7a90"})
                fig.update_layout(xaxis_title=f"{rlab} at alert", yaxis_title="Final move %")
                st.plotly_chart(style_fig(fig, 280), use_container_width=True)
            st.markdown("### Where alerts fire compared with the whole market (15m RSI)")
            mk = pd.to_numeric(indicator_snap["diagnostic.rsi_15m"], errors="coerce").dropna() if (not indicator_snap.empty and "diagnostic.rsi_15m" in indicator_snap.columns) else pd.Series(dtype=float)
            al_r = pd.to_numeric(done_r["RSI15"], errors="coerce").dropna() if "RSI15" in done_r.columns else pd.Series(dtype=float)
            if len(mk) and len(al_r):
                cmp_ = pd.concat([pd.DataFrame({"RSI": mk.sample(min(len(mk), 5000), random_state=1), "Group": "Every coin scanned"}),
                                  pd.DataFrame({"RSI": al_r, "Group": "Alerts"})])
                fig = px.histogram(cmp_, x="RSI", color="Group", barmode="overlay", histnorm="percent", nbins=40, opacity=0.6,
                                   color_discrete_map={"Every coin scanned": "#5d7a90", "Alerts": "#4fb3d9"})
                st.plotly_chart(style_fig(fig, 280), use_container_width=True)
                st.caption("Share of each group at every RSI level. If alerts cluster in a narrower zone than the market, that zone is where the scanner already finds its signals.")
            st.markdown("### RSI × volume")
            if "RSI15" in done_r.columns and "original_volume_5m" in done_r.columns:
                gg = done_r[done_r["Result"].isin(["Win", "Loss"])].copy()
                gg["RSI band"] = pdata.bin_labels(gg["RSI15"]); gg["Volume band"] = pdata.bin_labels(pd.to_numeric(gg["original_volume_5m"], errors="coerce"))
                gg = gg.dropna(subset=["RSI band", "Volume band"])
                if len(gg) >= 6:
                    cells = gg.groupby(["RSI band", "Volume band"]).agg(n=("Result", "size"), w=("Result", lambda r: int((r == "Win").sum()))).reset_index()
                    cells["cell"] = cells.apply(lambda r: f"{r['w']/r['n']*100:.0f}% ({int(r['n'])})", axis=1)
                    pv = cells.pivot(index="RSI band", columns="Volume band", values="cell").fillna("—")
                    pv = pv[[c for c in ["Low", "Mid", "High", "All"] if c in pv.columns]].reindex([r for r in ["Low", "Mid", "High", "All"] if r in pv.index])
                    pv.index.name = "15m RSI ↓ / 5m volume →"
                    st.dataframe(pv.reset_index(), use_container_width=True, hide_index=True)
                    st.caption("Win rate (wins ÷ wins+losses) and alert count in each cell. Low / Mid / High are thirds of this sample.")
            st.caption("MACD joins this view once the logging-only MACD has collected data.")

    with tabs[1]:
        rows = []
        for key, label, col, direction, kind in specs:
            e = pdata.envelope(done_c, col) if (not done_c.empty and col in done_c.columns) else None
            if e:
                f_ = lambda v, k=kind: fmt_value(v, k)
                rows.append({"Signal": label, "Winners lowest": f_(e["w_min"]), "Winners 5%–95%": f"{f_(e['w_p5'])} – {f_(e['w_p95'])}",
                             "Winners highest": f_(e["w_max"]), "Winners median": f_(e["w_med"]), "Losers median": f_(e["l_med"]),
                             "Losers outside winners' range": f"{e['losers_outside']*100:.0f}%", "n (W/L)": f"{e['n_w']}/{e['n_l']}"})
        if rows:
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
            st.caption("Where winners actually sit for each signal. A high 'losers outside winners' range' share means that signal can filter losers cheaply.")
        else:
            st.info("Not enough winners and losers yet.")
    with tabs[2]:
        if done_c.empty or "Liquidity" not in done_c or done_c["Liquidity"].notna().sum() < 5:
            st.info("No liquidity values yet.")
        else:
            edges = [0, 3e7, 4e7, 6e7, 1e8, 2.5e8, 1e9, 1e15]
            labels = ["<30M", "30–40M", "40–60M", "60–100M", "100–250M", "250M–1B", "1B+"]
            lb = done_c.dropna(subset=["Liquidity"]).copy()
            lb["Band"] = pd.cut(lb["Liquidity"], edges, labels=labels).astype(str)
            t = lb.groupby("Band").agg(Alerts=("Result", "size"), Wins=("Result", lambda r: int((r == "Win").sum())),
                                       Losses=("Result", lambda r: int((r == "Loss").sum())), Median_move=("final_percent", "median")).reindex(labels).dropna(how="all").reset_index()
            t["Win rate"] = (t["Wins"] / (t["Wins"] + t["Losses"]).replace(0, pd.NA) * 100).map(lambda v: f"{v:.0f}%" if pd.notna(v) else "—")
            t["Median move"] = t.pop("Median_move").map(lambda v: f"{v:+.2f}%" if pd.notna(v) else "—")
            st.dataframe(t, use_container_width=True, hide_index=True)
            fig = px.bar(t, x="Band", y=["Wins", "Losses"], barmode="group", color_discrete_map={"Wins": "#4cc38a", "Losses": "#e5707a"})
            st.plotly_chart(style_fig(fig, 260), use_container_width=True)
    with tabs[3]:
        mrows = []
        for fld, lab_ in [("original_macd_5m", "5m"), ("original_macd_15m", "15m"), ("original_macd_1h", "1h")]:
            if not done_c.empty and fld in done_c.columns:
                for flag in (True, False):
                    g = done_c[done_c[fld].map(lambda v: isinstance(v, bool) and v == flag)]
                    if len(g):
                        w_ = int((g["Result"] == "Win").sum()); l_ = int((g["Result"] == "Loss").sum())
                        mrows.append({"MACD": lab_, "State": "bullish" if flag else "not bullish", "Alerts": len(g), "Wins": w_, "Losses": l_,
                                      "Win rate": f"{w_/(w_+l_)*100:.0f}%" if (w_ + l_) else "—"})
        st.caption(f"Settings: enable_macd={live_cfg.get('enable_macd')}, macd_mode={live_cfg.get('macd_mode')}, require_macd_15m={live_cfg.get('require_macd_15m')}")
        if mrows:
            st.dataframe(pd.DataFrame(mrows), use_container_width=True, hide_index=True)
        else:
            st.info("No MACD state on finished alerts yet.")
        render_shadow_macd(done_c, snap_df)
    with tabs[4]:
        if done_c.empty or "symbol" not in done_c or "_ts" not in done_c:
            st.info("No alert history yet.")
        else:
            cd = done_c.dropna(subset=["_ts"]).sort_values(["symbol", "_ts"]).copy()
            cd["Gap"] = cd.groupby("symbol")["_ts"].diff().dt.total_seconds() / 60
            cd["Since the coin's previous alert"] = pd.cut(cd["Gap"], [0, 15, 60, 240, 1e9], labels=["< 15 min", "15–60 min", "1–4 h", "> 4 h"]).astype(object)
            cd["Since the coin's previous alert"] = cd["Since the coin's previous alert"].fillna("First alert for this coin")
            ct = cd.groupby("Since the coin's previous alert").agg(Alerts=("Result", "size"), Wins=("Result", lambda r: int((r == "Win").sum())),
                                                                    Losses=("Result", lambda r: int((r == "Loss").sum())), Median_move=("final_percent", "median")).reset_index()
            ct["Win rate"] = (ct["Wins"] / (ct["Wins"] + ct["Losses"]).replace(0, pd.NA) * 100).map(lambda v: f"{v:.0f}%" if pd.notna(v) else "—")
            ct["Median move"] = ct.pop("Median_move").map(lambda v: f"{v:+.2f}%" if pd.notna(v) else "—")
            st.caption(f"Setting: per_symbol_cooldown_minutes={live_cfg.get('per_symbol_cooldown_minutes')}. If quick repeats do much worse, a longer cooldown helps.")
            st.dataframe(ct, use_container_width=True, hide_index=True)
    with tabs[5]:
        fin_c = done_c.dropna(subset=["final_percent"]) if not done_c.empty else pd.DataFrame()
        if fin_c.empty:
            st.info("No finished alerts yet.")
        else:
            st.caption(f"Today: win ≥ +{live_cfg.get('win_threshold', 1)}%, loss ≤ −{live_cfg.get('loss_threshold', 0.5)}%. This shows how the win rate moves if the rule changes. It changes how results are labelled, not what the scanner does.")
            rows = []
            for wt in (0.5, 0.75, 1.0, 1.5, 2.0):
                w_ = int((fin_c["final_percent"] >= wt).sum()); l_ = int((fin_c["final_percent"] <= -0.5).sum())
                rows.append({"Win means ≥": f"+{wt:g}%", "Wins": w_, "Losses (≤ −0.5%)": l_, "Share of all alerts that win": f"{w_/len(fin_c)*100:.0f}%"})
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
            if "worst_percent" in fin_c.columns:
                wk = pd.to_numeric(fin_c["worst_percent"], errors="coerce")
                stop = float(live_cfg.get("momentum_stop_drop_percent", 2.5))
                hit = fin_c[wk <= -stop]
                st.write(f"**Momentum stop (momentum_stop_drop_percent = {stop:g}%)**: {len(hit)} of {len(fin_c)} alerts dipped that far; "
                         + (f"their median final move was {hit['final_percent'].median():+.2f}% and {int((hit['final_percent'] >= pdata.WIN_PCT).sum())} still ended as wins." if len(hit) else "none did."))
    with tabs[6]:
        if done_c.empty or "detector" not in done_c:
            st.info("No detector information yet.")
        else:
            dt_ = done_c.groupby("detector").agg(Alerts=("Result", "size"), Wins=("Result", lambda r: int((r == "Win").sum())),
                                                 Losses=("Result", lambda r: int((r == "Loss").sum())), Median_move=("final_percent", "median")).reset_index()
            dt_["Win rate"] = (dt_["Wins"] / (dt_["Wins"] + dt_["Losses"]).replace(0, pd.NA) * 100).map(lambda v: f"{v:.0f}%" if pd.notna(v) else "—")
            dt_["Median move"] = dt_.pop("Median_move").map(lambda v: f"{v:+.2f}%" if pd.notna(v) else "—")
            st.dataframe(dt_.rename(columns={"detector": "Detector"}), use_container_width=True, hide_index=True)
            flags = {k: live_cfg.get(k) for k in live_cfg if k.startswith("enable_")}
            st.caption("Switches in the live config: " + ", ".join(f"{k}={v}" for k, v in flags.items()))
    with tabs[7]:
        if done_c.empty or "symbol" not in done_c:
            st.info("No coin history yet.")
        else:
            ch_ = done_c.groupby("symbol").agg(Alerts=("Result", "size"), Wins=("Result", lambda r: int((r == "Win").sum())),
                                               Losses=("Result", lambda r: int((r == "Loss").sum())), Median_move=("final_percent", "median")).reset_index()
            ch_ = ch_[ch_["Alerts"] >= 3]
            ch_["Win rate"] = (ch_["Wins"] / (ch_["Wins"] + ch_["Losses"]).replace(0, pd.NA) * 100).map(lambda v: f"{v:.0f}%" if pd.notna(v) else "—")
            ch_["Median move"] = ch_.pop("Median_move").map(lambda v: f"{v:+.2f}%" if pd.notna(v) else "—")
            st.caption(f"Coins with at least 3 alerts, worst first. The live list has {live_cfg.get('_favorite_pairs_count', '?')} favourite pairs.")
            st.dataframe(ch_.sort_values(["Wins", "Losses"], ascending=[True, False]).head(25).rename(columns={"symbol": "Coin"}), use_container_width=True, hide_index=True)
    with tabs[9]:
        render_feature_lab(done_c, "pingr_cfg_fl")
    with tabs[8]:
        st.markdown(
            "- **Coins removed by the liquidity prefilter** (`enable_liquidity_prefilter`): never scanned, never logged. We can't see what a lower or higher floor would have caught.\n"
            "- **Price at rejection time:** snapshots log moves but not the price, so we can't tell if rejected coins later ran.\n"
            "- **Disabled detectors** (`enable_breakout`, `enable_trend_alerts`, `enable_expansion`): no alerts, so no evidence.\n"
            "- **Scan interval** (`interval_seconds`) and **pending-signal wait** (`pending_signal_max_age_seconds`): not directly measurable yet.\n"
            "- **`log_rejections` is false in the config**, yet rejections are logged, so check which switch the scanner actually reads.\n\n"
            "Each of these needs a small scanner logging change, which is the step after config tuning.")

# =========================================================================
elif active_page == "Tuning":
    page_head("03 / TUNING", "What would a different setting have done?",
              f"{scope_label} · evidence for the scanner's limits. Nothing here changes the scanner.")

    # ---- 1. Gate scorecard -------------------------------------------------
    st.markdown("### 1 · Gate scorecard: how hard is each gate blocking?")
    reason_tot = {}
    for (_d, _et, _stg, _rsn), _c in scope["reason_counts"].items():
        if _et == "scanner_gate_rejection":
            reason_tot[_rsn] = reason_tot.get(_rsn, 0) + _c
    if not reason_tot:
        st.info("No gate rejections in this view yet.")
    else:
        sc_df = pdata.gate_scorecard(scope["rejvals"], scope["limits"], reason_tot)
        show = sc_df.copy()
        show["Share of all"] = show["Share of all"].map(lambda v: f"{v*100:.0f}%")
        show["Limit"] = show["Limit"].map(lambda v: f"{v:g}" if pd.notna(v) else "—")
        show["Typical blocked value"] = show["Typical blocked value"].map(lambda v: f"{v:g}" if pd.notna(v) else "—")
        show["Within 20% of limit"] = show["Within 20% of limit"].map(lambda v: f"{v*100:.0f}%" if pd.notna(v) else "—")
        st.dataframe(show, use_container_width=True, hide_index=True)
        st.caption("\"Within 20% of limit\" = blocked coins that just missed. A high share means a small loosening would let many more coins through; a low share means the gate is blocking clearly weak coins.")
        top5 = sc_df.head(6)
        fig = px.bar(top5.iloc[::-1], x="Blocked", y="Gate (reason)", orientation="h")
        fig.update_traces(marker_color="#e5707a")
        st.plotly_chart(style_fig(fig, 260), use_container_width=True)

    # ---- 2. Sweeps ----------------------------------------------------------
    st.markdown("### 2 · If the limit were different, what would have happened?")
    done = alerts_x[alerts_x["Result"].isin(["Win", "Loss", "Neutral"])] if n_alerts else pd.DataFrame()
    st.caption(f"Based on {len(done)} finished alerts ({wins} wins, {losses} losses). Each row shows the alerts that would still have fired at that limit. The first row is today's result with no extra limit.")
    if len(done) < 10:
        st.warning("Fewer than 10 finished alerts in this view, so the tables below are only a sketch. Switch to 'All days · accumulated' for a bigger sample.")

    def _num(df, col):
        return pd.to_numeric(df[col], errors="coerce") if (not df.empty and col in df.columns) else None
    ind_snap = indicator_snap
    params = [
        ("Signal score (minimum)", "Score", "min", None, "number"),
        ("5m volume ratio (minimum)", "original_volume_5m", "min", _num(market_snap, "diagnostic.volume_spike_5m"), "multiple"),
        ("5m price move % (minimum)", "original_price_change_5m", "min", _num(market_snap, "diagnostic.price_change_5m_pct"), "percent"),
        ("24h liquidity (minimum)", "Liquidity", "min", _num(market_snap, "diagnostic.volume_24h_quote_usdt"), "volume"),
        ("Heat score (minimum)", "Heat", "min", _num(ind_snap, "diagnostic.heat_index"), "number"),
        ("15m RSI (maximum)", "RSI15", "max", _num(ind_snap, "diagnostic.rsi_15m"), "number"),
        ("5m RSI (maximum)", "RSI5", "max", _num(ind_snap, "diagnostic.rsi_5m"), "number"),
    ]
    suggestions = []
    verdict_rows = []
    tabs = st.tabs([p_[0].split(" (")[0] for p_ in params])
    for tab, (title, col, direction, uni, kind) in zip(tabs, params):
        with tab:
            if done.empty or col not in done.columns or done[col].notna().sum() < 3:
                st.info(f"No usable '{title.split(' (')[0]}' values on finished alerts yet.")
                verdict_rows.append({"Parameter": title, "Best limit": "—", "Win rate": "—", "Alerts kept": "—", "Verdict": "No data yet"})
                continue
            sw = pdata.sweep(done, col, direction, uni)
            if sw.empty:
                st.info("Not enough data for this parameter yet.")
                continue
            view = sw.copy()
            view["Threshold"] = view["Threshold"].map(lambda v: fmt_value(v, kind))
            view["% kept"] = view["% kept"].map(lambda v: f"{v*100:.0f}%")
            view["Win rate"] = view["Win rate"].map(lambda v: f"{v*100:.0f}%" if pd.notna(v) else "—")
            view["Median move"] = view["Median move"].map(lambda v: f"{v:+.2f}%" if pd.notna(v) else "—")
            if "Market passing" in view:
                view["Market passing"] = view["Market passing"].map(lambda v: f"{v*100:.0f}%" if pd.notna(v) else "—")
            st.dataframe(view.rename(columns={"Threshold": ("At least" if direction == "min" else "At most")}), use_container_width=True, hide_index=True)
            if "Market passing" in sw:
                st.caption("Market passing = share of all liquid coin-scans that meet this limit. Alerts should be a small, selective slice of that.")
            plot = sw.assign(**{"Win rate %": sw["Win rate"] * 100, "Alerts kept %": sw["% kept"] * 100, "Limit": sw["Threshold"]})
            fig = px.line(plot, x="Limit", y=["Win rate %", "Alerts kept %"], markers=True)
            st.plotly_chart(style_fig(fig, 240), use_container_width=True)
            b = pdata.best_row(sw)
            base_row = sw.iloc[0]
            if b is None:
                verdict_rows.append({"Parameter": title, "Best limit": "—", "Win rate": "—", "Alerts kept": "—", "Verdict": "Not enough alerts"})
            else:
                gain = (b["Win rate"] - base_row["Win rate"]) * 100
                if gain < 2:
                    verdict = "No clear gain"
                elif b["Alerts kept"] < 20:
                    verdict = f"Promising (+{gain:.0f} pts), small sample"
                else:
                    verdict = f"Likely helps (+{gain:.0f} pts)"
                verdict_rows.append({"Parameter": title, "Best limit": ("≥ " if direction == "min" else "≤ ") + fmt_value(b["Threshold"], kind),
                                     "Win rate": f"{base_row['Win rate']*100:.0f}% → {b['Win rate']*100:.0f}%",
                                     "Alerts kept": f"{int(b['Alerts kept'])} of {int(base_row['Alerts kept'])}", "Verdict": verdict})
                if gain >= 2:
                    suggestions.append((title, direction, kind, b, base_row))

    # MACD confirmation
    macd_rows = []
    for fld, lab in [("original_macd_5m", "5m"), ("original_macd_15m", "15m"), ("original_macd_1h", "1h")]:
        if not done.empty and fld in done.columns:
            for flag in (True, False):
                g = done[done[fld].map(lambda v: isinstance(v, (bool,)) and v == flag)]
                if len(g):
                    w_ = int((g["Result"] == "Win").sum()); l_ = int((g["Result"] == "Loss").sum())
                    macd_rows.append({"MACD": lab, "State": "bullish" if flag else "not bullish", "Alerts": len(g), "Wins": w_, "Losses": l_,
                                      "Win rate": f"{w_/(w_+l_)*100:.0f}%" if (w_ + l_) else "—"})
    if macd_rows:
        st.markdown("**MACD at alert time**")
        st.dataframe(pd.DataFrame(macd_rows), use_container_width=True, hide_index=True)
        st.caption("MACD is not an enforced gate right now (enable_macd is off), so alerts with a 'not bullish' MACD are real data on whether turning it on would help.")

    # ---- 3. Suggestions -----------------------------------------------------
    st.markdown("### 3 · What the evidence suggests")
    if verdict_rows:
        st.dataframe(pd.DataFrame(verdict_rows), use_container_width=True, hide_index=True)
        st.caption("Best limit = the strictest-looking setting with the highest win rate that still keeps at least half of the alerts.")
    if suggestions:
        for title, direction, kind, b, base in suggestions:
            word = "at least" if direction == "min" else "at most"
            st.success(
                f"**{title.split(' (')[0]}**: requiring {word} {fmt_value(b['Threshold'], kind)} would have kept "
                f"{int(b['Alerts kept'])} of {int(base['Alerts kept'])} alerts and lifted the win rate from "
                f"{base['Win rate']*100:.0f}% to {b['Win rate']*100:.0f}% ({int(b['Wins'])} wins, {int(b['Losses'])} losses left).")
        st.caption("Indicative only: these come from a small sample, every row is picked after the fact, and each limit was tested on its own. Collect more days and re-check before changing anything. Ali approves every change; this page never touches the scanner.")
    else:
        st.info("No single limit clearly improves the win rate yet while keeping at least half of the alerts. That is a useful answer too: it means no one threshold is a stand-out lever on this sample.")

# =========================================================================
elif active_page == "Insights":
    page_head("04 / INSIGHTS", "What drives results?", f"{scope_label} · which logged signals separate winners from losers, and when the scanner works.")
    done_i = alerts_x[alerts_x["Result"].isin(["Win", "Loss", "Neutral"])].copy() if n_alerts else pd.DataFrame()
    if len(done_i) < 20:
        st.warning(f"Only {len(done_i)} finished alerts in this view. Treat everything here as a sketch, and use 'All days · accumulated' for a bigger sample.")
    t_feat, t_ctx, t_exit, t_chg, t_lab = st.tabs(["Signal drivers", "Market context", "Exits", "Changes", "Feature Lab"])
    with t_lab:
        render_feature_lab(done_i, "pingr_ins_fl")

    with t_feat:
        sep = pdata.feature_separation(done_i)
        if sep.empty:
            st.info("Not enough winners and losers yet (need at least 5 of each with recorded values).")
        else:
            st.markdown("### Which logged number best separates winners from losers?")
            top = sep.head(15).iloc[::-1]
            fig = px.bar(top, x="Edge", y="Feature", orientation="h", color="Direction",
                         color_discrete_map={"Higher in winners": "#4cc38a", "Lower in winners": "#e5707a"})
            st.plotly_chart(style_fig(fig, 420), use_container_width=True)
            st.caption("Edge 0 = no signal; ±0.5 = perfect separation. Green: winners tend to have higher values. Red: lower values. With few alerts and many features, some will look good by chance, so only trust edges that stay big as the sample grows.")
            shown = sep.drop(columns=["AUC"]).copy()
            shown["Edge"] = shown["Edge"].map(lambda v: f"{v:+.2f}")
            for c in ("Winners median", "Losers median"):
                shown[c] = shown[c].map(lambda v: f"{v:.4g}")
            with st.expander("Full table"):
                st.dataframe(shown, use_container_width=True, hide_index=True)

            st.markdown("### Two signals together")
            names = sep["Feature"].tolist()
            g1, g2 = st.columns(2)
            with g1:
                fx = st.selectbox("Across", names, index=0, key="pingr_grid_x")
            with g2:
                fy = st.selectbox("Down", names, index=min(1, len(names) - 1), key="pingr_grid_y")
            dd = done_i[done_i["Result"].isin(["Win", "Loss"])].copy()
            dd["_bx"] = pdata.bin_labels(dd[fx]); dd["_by"] = pdata.bin_labels(dd[fy])
            dd = dd.dropna(subset=["_bx", "_by"])
            if len(dd) >= 6 and fx != fy:
                grid = dd.groupby(["_by", "_bx"]).agg(n=("Result", "size"), w=("Result", lambda r: int((r == "Win").sum()))).reset_index()
                grid["cell"] = grid.apply(lambda r: f"{r['w']/r['n']*100:.0f}% ({int(r['n'])})", axis=1)
                piv = grid.pivot(index="_by", columns="_bx", values="cell").fillna("—")
                order = [c for c in ["Low", "Mid", "High", "All"] if c in piv.columns]
                piv = piv[order].reindex([r for r in ["Low", "Mid", "High", "All"] if r in piv.index])
                piv.index.name = f"{fy} ↓ / {fx} →"
                st.dataframe(piv.reset_index(), use_container_width=True, hide_index=True)
                st.caption("Each cell = win rate among decisive alerts (wins ÷ wins+losses), with the number of alerts in brackets. Bands are Low / Mid / High thirds of each signal.")
            else:
                st.info("Pick two different signals with enough alerts to compare.")

    with t_ctx:
        if done_i.empty:
            st.info("No finished alerts yet.")
        else:
            st.markdown("### By hour of the day (Pakistan time)")
            h = done_i.dropna(subset=["Time (PKT)"]).copy()
            if not h.empty:
                h["Hour"] = h["Time (PKT)"].dt.hour
                hh = h.groupby(["Hour", "Result"]).size().reset_index(name="Alerts")
                fig = px.bar(hh, x="Hour", y="Alerts", color="Result", barmode="stack",
                             color_discrete_map={"Win": "#4cc38a", "Loss": "#e5707a", "Neutral": "#5d7a90"})
                st.plotly_chart(style_fig(fig, 280), use_container_width=True)
                tab = h.groupby("Hour").agg(Alerts=("Result", "size"), Wins=("Result", lambda r: int((r == "Win").sum())),
                                            Losses=("Result", lambda r: int((r == "Loss").sum())),
                                            Median_move=("final_percent", "median")).reset_index()
                tab["Win rate"] = (tab["Wins"] / (tab["Wins"] + tab["Losses"]).replace(0, pd.NA) * 100).map(lambda v: f"{v:.0f}%" if pd.notna(v) else "—")
                tab["Median move"] = tab.pop("Median_move").map(lambda v: f"{v:+.2f}%" if pd.notna(v) else "—")
                with st.expander("Hour table"):
                    st.dataframe(tab, use_container_width=True, hide_index=True)
            btc_cols = [c for c in done_i.columns if c.lower().startswith("btc") and pd.to_numeric(done_i[c], errors="coerce").notna().sum() >= 10]
            st.markdown("### By Bitcoin trend at alert time")
            if not btc_cols:
                st.info("No Bitcoin context fields found on the alert records yet.")
            else:
                bc = st.selectbox("Bitcoin measure", btc_cols, key="pingr_btc_col")
                b = done_i.copy()
                b["Band"] = pdata.bin_labels(b[bc])
                b = b.dropna(subset=["Band"])
                bt = b.groupby("Band").agg(Alerts=("Result", "size"), Wins=("Result", lambda r: int((r == "Win").sum())),
                                           Losses=("Result", lambda r: int((r == "Loss").sum())),
                                           Median_move=("final_percent", "median")).reindex([x for x in ["Low", "Mid", "High", "All"] if x in b["Band"].unique()]).reset_index()
                bt["Win rate %"] = (bt["Wins"] / (bt["Wins"] + bt["Losses"]).replace(0, pd.NA) * 100).astype(float).round(0)
                fig = px.bar(bt, x="Band", y="Win rate %", text="Alerts")
                fig.update_traces(marker_color="#4fb3d9", texttemplate="n=%{text}")
                st.plotly_chart(style_fig(fig, 260), use_container_width=True)
                st.caption(f"Win rate when {bc} was Low / Mid / High (thirds of this sample). If one band is clearly worse, that's a market-regime filter to consider.")

    with t_exit:
        fin = done_i.dropna(subset=["final_percent"]) if not done_i.empty else pd.DataFrame()
        if fin.empty or "peak_percent" not in fin.columns:
            st.info("No peak/final data on finished alerts yet.")
        else:
            pk = pd.to_numeric(fin["peak_percent"], errors="coerce"); fp_ = fin["final_percent"]
            wk = pd.to_numeric(fin["worst_percent"], errors="coerce") if "worst_percent" in fin else pd.Series(dtype=float)
            gave_back = ((pk >= pdata.WIN_PCT) & (fp_ < pdata.WIN_PCT)).sum()
            recovered = ((wk <= pdata.LOSS_PCT) & (fp_ > pdata.LOSS_PCT)).sum() if not wk.empty else 0
            kpis_html([
                ("▲", "Median peak", f"{pk.median():+.2f}%", "green"),
                ("▼", "Median worst dip", f"{wk.median():+.2f}%" if not wk.empty else "—", "red"),
                ("≈", "Median final", f"{fp_.median():+.2f}%", "cyan"),
                ("↩", "Hit +1% then gave it back", f"{int(gave_back)} of {len(fin)}", "red"),
                ("↗", "Dipped below −0.5% then recovered", f"{int(recovered)} of {len(fin)}", "green"),
            ])
            fig = px.scatter(fin.assign(Peak=pk), x="Peak", y="final_percent", color="Result",
                             color_discrete_map={"Win": "#4cc38a", "Loss": "#e5707a", "Neutral": "#5d7a90"})
            fig.update_layout(xaxis_title="Peak move %", yaxis_title="Final move %")
            st.plotly_chart(style_fig(fig, 320), use_container_width=True)
            st.caption("Points far below the diagonal peaked high but finished low: money left on the table. A big 'gave it back' count points at exit/target timing rather than entry quality.")
        if not outcomes.empty and {"timeframe", "result"}.issubset(outcomes.columns):
            st.markdown("### Win rate by evaluation window")
            o = outcomes.copy(); o["result"] = o["result"].astype(str).str.lower()
            o = o[o["result"].isin(["win", "loss", "neutral"])]
            if not o.empty:
                ot = o.groupby(["timeframe", "result"]).size().reset_index(name="Evaluations")
                fig = px.bar(ot, x="timeframe", y="Evaluations", color="result", barmode="stack",
                             color_discrete_map={"win": "#4cc38a", "loss": "#e5707a", "neutral": "#5d7a90"})
                st.plotly_chart(style_fig(fig, 260), use_container_width=True)
                st.caption("Each alert is checked at 5, 15 and 30 minutes. If wins fade at longer windows, the move is short-lived.")

    with t_chg:
        import os
        chg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "changes.json")
        try:
            changes = json.load(open(chg_path))
        except Exception:
            changes = []
        if not changes:
            st.info("No change log yet. Add entries to changes.json in the repo (date in UTC plus a short title).")
        else:
            rows = []
            tsd = alerts_x.dropna(subset=["final_percent", "_ts"]) if n_alerts else pd.DataFrame()
            for ch in changes:
                when = pd.to_datetime(ch.get("date"), utc=True, errors="coerce")
                if pd.isna(when) or tsd.empty:
                    continue
                bef = tsd[tsd["_ts"] < when]; aft = tsd[tsd["_ts"] >= when]
                if bef.empty or aft.empty:
                    rows.append({"When (PKT)": when.tz_convert("Asia/Karachi").strftime("%d %b %H:%M"), "Change": ch.get("title", ""),
                                 "Before": "no alerts in range" if bef.empty else f"{len(bef)} alerts", "After": "no alerts in range" if aft.empty else f"{len(aft)} alerts"})
                    continue
                def summ(f):
                    w_ = int((f["final_percent"] >= pdata.WIN_PCT).sum()); l_ = int((f["final_percent"] <= pdata.LOSS_PCT).sum())
                    days = max((f["_ts"].max() - f["_ts"].min()).total_seconds() / 86400, 1 / 24)
                    return f"{len(f)} alerts · {len(f)/days:.1f}/day · win rate {w_/(w_+l_)*100:.0f}% · median {f['final_percent'].median():+.2f}%" if (w_ + l_) else f"{len(f)} alerts"
                rows.append({"When (PKT)": when.tz_convert("Asia/Karachi").strftime("%d %b %H:%M"), "Change": ch.get("title", ""),
                             "Before": summ(bef), "After": summ(aft)})
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
            st.caption("Compares alerts before and after each logged change, within the data in this view. Changes made before 27 Nov have no 'before' data here. Add each new scanner change to changes.json so we can prove whether it helped.")

    st.markdown("### 6 · RSI floor (Build 4.4.7): is it blocking losers?")
    st.caption("Since 2 Dec 6:16 PM PKT, Momentum and Pullback setups with fast RSI under 54.5 are blocked. Blocked setups are followed like real ones.")
    rf_h = pdata.shadow_by_horizon(generic_rec, "rsi6_floor")
    if rf_h.empty:
        st.info("No RSI-floor blocked results in this view yet. They arrive 5, 15, 30 and 60 minutes after each block.")
    else:
        rfs = rf_h.copy()
        rfs["Win rate · decisive"] = rfs["Win rate · decisive"].map(lambda v: f"{v:.0f}%" if pd.notna(v) else "—")
        rfs["Average move %"] = rfs["Average move %"].map(lambda v: f"{v:+.2f}")
        st.dataframe(rfs, use_container_width=True, hide_index=True)
        st.caption("The floor works if blocked setups mostly lose or go flat.")
    rf_k = pdata.rsi_floor_kept_vs_before(alerts_x)
    if not rf_k.empty:
        rk = rf_k.copy()
        rk["Win rate · decisive"] = rk["Win rate · decisive"].map(lambda v: f"{v:.0f}%" if pd.notna(v) else "—")
        rk["Average move %"] = rk["Average move %"].map(lambda v: f"{v:+.2f}" if pd.notna(v) else "—")
        st.dataframe(rk, use_container_width=True, hide_index=True)
        _n_after = int(rf_k.iloc[1]["Alerts with a result"])
        st.caption(f"Keep the floor if kept alerts win above about 33%, undo below about 25%, after about 30 alerts. Alerts since the floor so far: {_n_after}.")
        if _n_after < 30:
            st.warning(f"Only {_n_after} alerts since the floor. Too early to judge.")

    st.markdown("### 7 · Combo rule forward test")
    st.caption(f"Rule fixed in advance on 3 Dec 2:10 PM PKT: Bitcoin 1h change above {pdata.COMBO_BTC_MIN}% AND move_share_pct of {pdata.COMBO_BURST_MIN:.0f} or more. "
               "Only alerts after that moment count. Nothing about what fires has changed. Backtest (not proof): 47 alerts, 42% won, against 24% for all.")
    cf, cf_n = pdata.combo_forward_test(alerts_x)
    if cf.empty:
        st.info("No alerts with a result since the rule was fixed yet. They will appear here as alerts finish.")
    else:
        cfs = cf.copy()
        cfs["Win rate · decisive"] = cfs["Win rate · decisive"].map(lambda v: f"{v:.0f}%" if pd.notna(v) else "—")
        cfs["Average move %"] = cfs["Average move %"].map(lambda v: f"{v:+.2f}" if pd.notna(v) else "—")
        st.dataframe(cfs, use_container_width=True, hide_index=True)
        if cf_n < pdata.COMBO_JUDGE_AT:
            st.warning(f"{cf_n} of {pdata.COMBO_JUDGE_AT} alerts needed before judging. Too early.")
        else:
            st.caption("Real if the passing group stays near 40% or better and the rest stay near 20%. If both look the same, drop the rule.")

# =========================================================================
# =========================================================================
elif active_page == "Gate & Shadow":
    page_head("05 / GATE & SHADOW", "Is the Bitcoin gate blocking winners or losers?",
              f"{scope_label} · blocked alerts are followed like real ones (shadow tracking, Build 4.4.4). Nothing here changes the scanner.")
    gb = pd.DataFrame(scope.get("gate_blocks", []))
    n_blocks = int(sum(c for (_d, _et, _stg, _rsn), c in scope["reason_counts"].items() if _stg == "btc_gate"))
    sh_h = pdata.shadow_by_horizon(generic_rec)
    sh_s = pdata.shadow_by_signal(generic_rec)
    leaks = pdata.gate_leaks(alerts)
    has_gate_field = (not alerts.empty) and ("btc_gate.result" in alerts.columns)
    n_passed = int(alerts["btc_gate.result"].notna().sum()) if has_gate_field else 0
    st.markdown(kpis_html([
        ("⛔", "Alerts blocked by the gate", f"{n_blocks:,}", "red"),
        ("◎", "Blocked signals followed", f"{len(sh_s):,}", "cyan"),
        ("✓", "Alerts that passed the gate", f"{n_passed:,}", "green"),
        ("⚠", "Gate leaks (should be 0)", f"{len(leaks):,}", "red" if len(leaks) else "green"),
    ]), unsafe_allow_html=True)

    st.markdown("### 1 · What happened to the blocked alerts")
    if sh_h.empty:
        st.info("No shadow results in this view yet. They start with Build 4.4.4 and arrive 5, 15, 30 and 60 minutes after each block.")
    else:
        show = sh_h.copy()
        show["Win rate · decisive"] = show["Win rate · decisive"].map(lambda v: f"{v:.0f}%" if pd.notna(v) else "—")
        show["Average move %"] = show["Average move %"].map(lambda v: f"{v:+.2f}")
        st.dataframe(show, use_container_width=True, hide_index=True)
        st.caption("Win = at least +1.0%, loss = at most -0.5%, the same as real alerts. If blocked alerts mostly lose at 30 and 60 minutes, the gate is doing its job. If they mostly win, it is costing us trades.")
        if len(sh_s) < 30:
            st.warning(f"Only {len(sh_s)} blocked signals so far. Treat this as a sketch, not a verdict.")
    if not sh_s.empty:
        with st.expander("Every blocked signal (move after block, %)"):
            fmt = {c: "{:+.2f}" for c in ("5m", "15m", "30m", "60m") if c in sh_s.columns}
            st.dataframe(sh_s.style.format(fmt, na_rep="—"), use_container_width=True, hide_index=True)

    st.markdown("### 2 · Blocked vs passed")
    cmp_rows = []
    if not sh_h.empty:
        r60 = sh_h[sh_h["After"].eq("60m")]
        if len(r60):
            r = r60.iloc[0]
            cmp_rows.append({"Group": "Blocked (shadow, at 60 min)", "Signals": int(r["Blocked signals"]), "Wins": int(r["Wins"]), "Losses": int(r["Losses"]),
                             "Win rate · decisive": r["Win rate · decisive"], "Average move %": r["Average move %"]})
    if has_gate_field and "Result" in alerts_x.columns and "btc_gate.result" in alerts_x.columns:
        px_ = alerts_x[alerts_x["btc_gate.result"].notna() & alerts_x["Result"].isin(["Win", "Loss", "Neutral"])]
        if len(px_):
            w_ = int((px_["Result"] == "Win").sum()); l_ = int((px_["Result"] == "Loss").sum())
            cmp_rows.append({"Group": "Passed (real alerts, final result)", "Signals": len(px_), "Wins": w_, "Losses": l_,
                             "Win rate · decisive": (w_ / (w_ + l_) * 100) if w_ + l_ else float("nan"),
                             "Average move %": float(pd.to_numeric(px_["final_percent"], errors="coerce").mean())})
    if cmp_rows:
        cdf = pd.DataFrame(cmp_rows)
        cdf["Win rate · decisive"] = cdf["Win rate · decisive"].map(lambda v: f"{v:.0f}%" if pd.notna(v) else "—")
        cdf["Average move %"] = cdf["Average move %"].map(lambda v: f"{v:+.2f}")
        st.dataframe(cdf, use_container_width=True, hide_index=True)
        st.caption("The gate works if the blocked group does clearly worse than the passed group. The two groups use different exits (fixed 60 minutes vs the scanner's own exit), so treat the comparison as a guide.")
    else:
        st.info("Waiting for finished alerts that carry the gate record and for shadow results.")

    st.markdown("### 3 · Which coins and when")
    if gb.empty:
        st.info("Coin-level gate blocks appear for files read after this update. Counts so far are in the first row above.")
    else:
        gb = gb.copy()
        gb["Coin"] = gb["symbol"].astype(str).str.replace("USDT", "", regex=False)
        c1, c2 = st.columns(2)
        with c1:
            top = gb.groupby("Coin").size().sort_values(ascending=False).head(12).reset_index(name="Blocks")
            fig = px.bar(top, x="Coin", y="Blocks")
            fig.update_traces(marker_color="#e0675a")
            st.plotly_chart(style_fig(fig, 260), use_container_width=True)
        with c2:
            gb["Hour (PKT)"] = pd.to_datetime(gb["ts"], utc=True).dt.tz_convert("Asia/Karachi").dt.hour
            hr = gb.groupby("Hour (PKT)").size().reset_index(name="Blocks")
            fig = px.bar(hr, x="Hour (PKT)", y="Blocks")
            fig.update_traces(marker_color="#4fb3d9")
            st.plotly_chart(style_fig(fig, 260), use_container_width=True)
        det_c = gb.groupby(gb["detector"].fillna("Unknown")).size().reset_index(name="Blocks").rename(columns={"detector": "Detector"})
        st.dataframe(det_c, use_container_width=True, hide_index=True)

    st.markdown("### 4 · Alert pace")
    if not alerts_x.empty and "alert_time" in alerts_x.columns:
        ap = alerts_x.copy()
        ap["Day (PKT)"] = pd.to_datetime(ap["alert_time"], errors="coerce", utc=True).dt.tz_convert("Asia/Karachi").dt.strftime("%d %b")
        pace = ap.dropna(subset=["Day (PKT)"]).groupby(["Day (PKT)", "detector"]).size().reset_index(name="Alerts")
        fig = px.bar(pace, x="Day (PKT)", y="Alerts", color="detector")
        st.plotly_chart(style_fig(fig, 260), use_container_width=True)
        st.caption("Before the gate and the 25M floor change, alerts ran at 40 to 60 a day. Watch how far this drops and whether win rate rises with it. Insights → Changes shows win rate before and after each logged change.")

    st.markdown("### 5 · Scan speed")
    gaps = pdata.scan_gaps(snap_df)
    if gaps.empty:
        st.info("Needs snapshot data in this view.")
    else:
        g1, g2, g3 = st.columns(3)
        g1.metric("Median time between scans of one coin", f"{gaps.median()/60:.1f} min")
        g2.metric("Slowest 10%", f"{gaps.quantile(0.9)/60:.1f} min")
        g3.metric("Scans measured", f"{len(gaps):,}")
        st.caption("Each coin is checked about once per scan cycle. A 5-minute move can start and finish between two checks.")

    st.markdown("### 6 · Coins just under the liquidity floor")
    nf = pdata.near_floor(generic_rec)
    if nf.empty:
        st.info("No near-floor list in this view yet.")
    else:
        st.dataframe(nf, use_container_width=True, hide_index=True)
        st.caption("Latest refresh. These coins missed the 24h volume floor by a small margin; they are candidates if we ever lower it.")

    st.markdown("### 7 · Are the new fields arriving?")
    chk = [
        ("btc_gate record on sent alerts (4.4.3)", int(alerts["btc_gate.result"].notna().sum()) if has_gate_field else 0),
        ("Gate block events (4.4.3)", n_blocks),
        ("Gate blocks with coin names (this update)", len(gb)),
        ("Shadow results (4.4.4)", int(len(_shadow_n)) if (_shadow_n := pdata._shadow_rows(generic_rec)) is not None else 0),
    ]
    st.dataframe(pd.DataFrame(chk, columns=["Field", "Rows in this view"]), use_container_width=True, hide_index=True)
    if len(leaks):
        st.error("These alerts passed although Bitcoin was down and buyers were weak. This should not happen:")
        st.dataframe(leaks[[c for c in ["symbol", "detector", "alert_time", "btc_gate.btc_1h", "btc_gate.taker_buy_ratio"] if c in leaks.columns]], use_container_width=True, hide_index=True)

elif active_page == "Missed Movers":
    page_head("06 / MISSED MOVERS", "Which coins ran while we were not alerted?",
              f"{scope_label} · from Build 4.4.5. Logs only; nothing here changes the scanner.")
    mm = pdata.missed_movers(generic_rec)
    sc_h = pdata.shadow_by_horizon(generic_rec, "steady_climber")
    sc_s = pdata.shadow_by_signal(generic_rec, "steady_climber")
    n_scanned = int(mm["Status"].eq("scanned").sum()) if not mm.empty else 0
    n_floor = int(mm["Status"].eq("below_floor").sum()) if not mm.empty else 0
    n_other = (len(mm) - n_scanned - n_floor) if not mm.empty else 0
    st.markdown(kpis_html([
        ("▲", "Movers logged", f"{len(mm):,}", "cyan"),
        ("◎", "Scanned by us", f"{n_scanned:,}", "green"),
        ("▽", "Below the volume floor", f"{n_floor:,}", "red"),
        ("?", "Not in list or capped", f"{n_other:,}", "red" if n_other else "green"),
    ]), unsafe_allow_html=True)
    st.markdown("### 1 · Coins that rose 10%+ in 24h or 5%+ in 1h")
    if mm.empty:
        st.info("Nothing here yet. Missed-mover logging starts with Build 4.4.5.")
    else:
        view = mm.copy()
        view["24h volume"] = view["24h volume"].map(lambda v: fmt_value(v, "volume"))
        st.dataframe(view.style.format({"24h %": "{:+.1f}", "1h %": "{:+.1f}"}, na_rep="—"), use_container_width=True, hide_index=True)
        st.caption("Status: scanned = we were looking at it (check Gate & Shadow or Scanner for why no alert). below_floor = under the 25M volume floor. not_selected_cap = above the floor but outside the 75-coin cap. not_in_list = not in the coin list while auto list is off.")
    st.markdown("### 2 · Early-candle misses (projected spike, shadow, no alerts sent)")
    st.caption("The 5-minute gates read a candle that is still forming, so a scan early in a candle sees only part of its move and volume. These are coins that would pass the same price and volume gates once the forming candle is scaled by elapsed time, but failed them as measured. Followed 5, 15, 30 and 60 minutes later like real alerts. If they win clearly more than real alerts, the timing is costing us good alerts.")
    pj_h = pdata.shadow_by_horizon(generic_rec, "projected_spike")
    pj_s = pdata.shadow_by_signal(generic_rec, "projected_spike")
    if pj_h.empty:
        st.info("No projected-spike results yet. They start with Build 4.4.5 and arrive 5 to 60 minutes after each signal.")
    else:
        show = pj_h.copy()
        show["Win rate · decisive"] = show["Win rate · decisive"].map(lambda v: f"{v:.0f}%" if pd.notna(v) else "—")
        show["Average move %"] = show["Average move %"].map(lambda v: f"{v:+.2f}")
        st.dataframe(show, use_container_width=True, hide_index=True)
        if len(pj_s) < 50:
            st.warning(f"Only {len(pj_s)} signals so far. Treat this as a sketch, not a verdict.")
        with st.expander("Every projected-spike signal"):
            st.dataframe(pj_s, use_container_width=True, hide_index=True)
    st.markdown("### 3 · Steady climbers (shadow, no alerts sent)")
    st.caption("Flagged when 24h volume grew 20%+ in the last hour while price rose 2%+ in the hour and 5%+ over 24h. Followed 5, 15, 30 and 60 minutes later like real alerts.")
    if sc_h.empty:
        st.info("No steady-climber results yet. They need one hour of ticker history after the deploy, then 5 to 60 minutes of follow-up.")
    else:
        show = sc_h.copy()
        show["Win rate · decisive"] = show["Win rate · decisive"].map(lambda v: f"{v:.0f}%" if pd.notna(v) else "—")
        show["Average move %"] = show["Average move %"].map(lambda v: f"{v:+.2f}")
        st.dataframe(show, use_container_width=True, hide_index=True)
        if len(sc_s) < 30:
            st.warning(f"Only {len(sc_s)} signals so far. Treat this as a sketch, not a verdict.")
        with st.expander("Every steady-climber signal"):
            st.dataframe(sc_s, use_container_width=True, hide_index=True)
    st.markdown("### 4 · Short test: pumped, then rolled over (shadow, no alerts sent)")
    st.caption("A coin that rose 8%+ and has now fallen 2-6% from its peak. Followed 5, 15, 30 and 60 minutes later as a SHORT, so a win means the price fell. Started with Build 4.4.7. The 1 Dec check on logged prices found about half of such shorts made 1%+ within an hour, with 8-20% pumps working best and 20%+ pumps squeezing shorts.")
    sr_h = pdata.shadow_by_horizon(generic_rec, "short_rollover")
    sr_s = pdata.shadow_by_signal(generic_rec, "short_rollover")
    if sr_h.empty:
        st.info("No short-test results yet. They start with Build 4.4.7 and arrive 5 to 60 minutes after each signal.")
    else:
        show = sr_h.copy()
        show["Win rate · decisive"] = show["Win rate · decisive"].map(lambda v: f"{v:.0f}%" if pd.notna(v) else "—")
        show["Average move %"] = show["Average move %"].map(lambda v: f"{v:+.2f}")
        st.dataframe(show, use_container_width=True, hide_index=True)
        sr_p = pdata.short_by_pump(generic_rec)
        if not sr_p.empty:
            st.markdown("**By size of the pump before the rollover**")
            sp = sr_p.copy()
            sp["Win rate · decisive"] = sp["Win rate · decisive"].map(lambda v: f"{v:.0f}%" if pd.notna(v) else "—")
            sp["Average move %"] = sp["Average move %"].map(lambda v: f"{v:+.2f}")
            sp["Best point %"] = sp["Best point %"].map(lambda v: f"{v:+.2f}" if pd.notna(v) else "—")
            st.dataframe(sp, use_container_width=True, hide_index=True)
        if len(sr_s) < 40:
            st.warning(f"Only {len(sr_s)} short signals so far. Treat this as a sketch, not a verdict.")
        with st.expander("Every short-test signal"):
            st.dataframe(sr_s, use_container_width=True, hide_index=True)

elif active_page == "Findings":
    import os
    page_head("11 / FINDINGS", "What have we learned?",
              "Every finding from the evidence loop, newest first. Read from findings.json in the repo; nothing here changes the scanner.")
    try:
        _fp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "findings.json")
        findings = json.load(open(_fp, encoding="utf-8"))
    except Exception:
        findings = []
    if not findings:
        st.info("No findings recorded yet. Add entries to findings.json in the repo.")
    else:
        findings = sorted(findings, key=lambda f: str(f.get("date", "")), reverse=True)
        n_open = sum(1 for f in findings if f.get("status") in ("Open", "Watching"))
        n_dec = sum(1 for f in findings if f.get("status") == "Decided")
        n_done = sum(1 for f in findings if f.get("status") == "Done")
        st.markdown(kpis_html([
            ("\u25a4", "Findings", f"{len(findings):,}", "cyan"),
            ("\u25ce", "Still watching", f"{n_open:,}", "red" if n_open else "green"),
            ("\u2713", "Decided", f"{n_dec:,}", "green"),
            ("\u25b2", "Done", f"{n_done:,}", "cyan"),
        ]), unsafe_allow_html=True)
        all_tags = sorted({t for f in findings for t in f.get("tags", [])})
        c1, c2 = st.columns(2)
        pick_status = c1.multiselect("Status", ["Watching", "Open", "Decided", "Done"], default=[], key="find_status")
        pick_tags = c2.multiselect("Topic", all_tags, default=[], key="find_tags")
        shown = [f for f in findings
                 if (not pick_status or f.get("status") in pick_status)
                 and (not pick_tags or any(t in pick_tags for t in f.get("tags", [])))]
        icons = {"Watching": "\U0001f440", "Open": "\u2753", "Decided": "\u2705", "Done": "\U0001f4cc"}
        if not shown:
            st.info("Nothing matches those filters.")
        for i, f in enumerate(shown):
            when = pd.to_datetime(f.get("date"), utc=True, errors="coerce")
            when_s = when.tz_convert("Asia/Karachi").strftime("%d %b %Y \u00b7 %I:%M %p PKT") if pd.notna(when) else ""
            head = f"{icons.get(f.get('status'), '')} {f.get('title', '')}"
            with st.expander(head, expanded=(i < 2 and not pick_status and not pick_tags)):
                st.caption(f"{when_s} \u00b7 {f.get('status', '')} \u00b7 " + ", ".join(f.get("tags", [])))
                if f.get("summary"):
                    st.markdown(f"**{f['summary']}**")
                for pt in f.get("points", []):
                    st.markdown(f"- {pt}")
                if f.get("next"):
                    st.markdown(f"**Next:** {f['next']}")

elif active_page == "Scanner":
    page_head("05 / SCANNER", "Why were coins rejected?", f"{scope_label} · what the scanner skipped or blocked.")
    with st.expander("Build 4.4.2 field check and log gaps", expanded=False):
        st.caption("Checks that the extra fields added at the 4.4.2 deploy (about 18:25 PKT on 29 Nov) are arriving in the loaded logs, and lists gaps in the logs.")
        try:
            fc = pdata.field_check(snap_df, alerts_x, generic_rec)
            st.dataframe(fc, use_container_width=True, hide_index=True)
            st.caption("Waiting for rows = no rows of that kind since the deploy yet. Missing = rows exist but none carry the field.")
        except Exception as _e:
            st.warning(f"Field check could not run: {_e}")
        try:
            gp = pdata.log_gaps(scope_summaries)
            if gp.empty:
                st.success("No gaps of 3 minutes or more between archive files in this view.")
            else:
                st.markdown("**Gaps of 3 minutes or more**")
                st.dataframe(gp, use_container_width=True, hide_index=True)
        except Exception as _e:
            st.warning(f"Gap check could not run: {_e}")
    rc = scope["reason_counts"]
    if not rc:
        st.info("No skip or rejection events in this view yet.")
    else:
        rdf = pd.DataFrame([(d, et, stg or "—", rsn or "—", c) for (d, et, stg, rsn), c in rc.items()],
                           columns=["Day", "Event", "Stage", "Reason", "Count"])
        total = int(rdf["Count"].sum())
        kpis_html([
            ("⛔", "Rejections + skips", f"{total:,}", "red"),
            ("▤", "Distinct reasons", f"{rdf['Reason'].nunique():,}", "cyan"),
            ("◉", "Alerts fired", f"{n_alerts:,}", "green"),
        ])
        gate_order = ["price_gate", "volume_gate", "macd_gate", "rsi_hard_ceiling", "rsi_alert_max", "room_to_run", "candle_timing"]
        gate_names = {"price_gate": "5m price move", "volume_gate": "5m volume", "macd_gate": "MACD",
                      "rsi_hard_ceiling": "RSI hard ceiling", "rsi_alert_max": "RSI alert max",
                      "room_to_run": "Room to resistance", "candle_timing": "5m candle timing"}
        rej = rdf[rdf["Event"] == "scanner_gate_rejection"].groupby("Stage")["Count"].sum()
        known = {g: int(rej.get(g, 0)) for g in gate_order}
        other = int(rej.sum() - sum(known.values()))
        remaining = int(rej.sum()) + n_alerts
        funnel_rows = [{"Step": "Reached the gates", "Coins": remaining}]
        for g in gate_order:
            if known[g]:
                remaining -= known[g]
                funnel_rows.append({"Step": f"Passed {gate_names[g]}", "Coins": remaining})
        if other:
            remaining -= other
            funnel_rows.append({"Step": "Passed other gates", "Coins": remaining})
        funnel_rows.append({"Step": "Alerted", "Coins": n_alerts})
        if wins:
            funnel_rows.append({"Step": "Won (≥ +1%)", "Coins": wins})
        st.markdown("### Scanner funnel")
        fig = px.funnel(pd.DataFrame(funnel_rows), x="Coins", y="Step")
        fig.update_traces(marker_color="#4fb3d9")
        st.plotly_chart(style_fig(fig, 340), use_container_width=True)
        st.caption("Approximate: starts from every logged gate rejection plus the alerts, then removes each gate in the scanner's order. Alerts can be lower than the last 'Passed' step because of cooldowns and duplicate suppression.")
        gate_tbl = pd.DataFrame([{"Gate": gate_names[g], "Blocked": known[g]} for g in gate_order if known[g]])
        if not gate_tbl.empty:
            gate_tbl["Share of blocked"] = (gate_tbl["Blocked"] / max(1, int(rej.sum())) * 100).round(1).astype(str) + "%"
            st.dataframe(gate_tbl, use_container_width=True, hide_index=True)

        top = rdf.groupby("Reason")["Count"].sum().sort_values(ascending=False)
        top_df = top.head(10).reset_index()
        top_df["Share"] = (top_df["Count"] / total * 100).round(1)
        fig = px.bar(top_df.iloc[::-1], x="Count", y="Reason", orientation="h", text="Share")
        fig.update_traces(marker_color="#e5707a", texttemplate="%{text}%")
        st.markdown("### Top reasons")
        st.plotly_chart(style_fig(fig, 360), use_container_width=True)
        if scope_day is None and rdf["Day"].nunique() > 1:
            keep = list(top.head(6).index)
            per_day = rdf[rdf["Reason"].isin(keep)].groupby(["Day", "Reason"])["Count"].sum().reset_index()
            fig = px.bar(per_day, x="Day", y="Count", color="Reason", barmode="stack")
            st.markdown("### Reasons day by day")
            st.plotly_chart(style_fig(fig, 320), use_container_width=True)
        with st.expander("Full table (event · stage · reason)"):
            full = rdf.groupby(["Event", "Stage", "Reason"])["Count"].sum().reset_index().sort_values("Count", ascending=False)
            st.dataframe(full, use_container_width=True, hide_index=True)
    st.caption("Skip and rejection events are counted while each file is read; their individual rows are not kept, which keeps the dashboard fast.")

# =========================================================================
elif active_page == "Alerts":
    page_head("06 / ALERTS", "Every alert", f"{scope_label} · newest first.")
    if not n_alerts:
        st.info("No alerts in this view yet.")
    else:
        f1, f2 = st.columns(2)
        det_opts = ["All detectors"] + sorted(alerts_x["detector"].dropna().astype(str).unique().tolist()) if "detector" in alerts_x else ["All detectors"]
        with f1:
            det = st.selectbox("Detector", det_opts, key="pingr_alert_detector")
        with f2:
            res = st.selectbox("Result", ["All results", "Win", "Loss", "Neutral", "Open"], key="pingr_alert_result")
        view = alerts_x
        if det != "All detectors" and "detector" in view:
            view = view[view["detector"].astype(str) == det]
        if res != "All results":
            view = view[view["Result"] == res]
        view = view.sort_values("Time (PKT)", ascending=False, na_position="last")
        cols = [c for c in ["Time (PKT)", "symbol", "detector", "Score", "Liquidity", "final_percent", "peak_percent", "worst_percent", "Result", "exit_reason"] if c in view.columns]
        show = view[cols].rename(columns={"symbol": "Coin", "detector": "Detector", "final_percent": "Final %", "peak_percent": "Peak %", "worst_percent": "Worst %", "exit_reason": "Exit"})
        if "Liquidity" in show:
            show["Liquidity"] = show["Liquidity"].map(lambda v: fmt_value(v, "volume"))
        if "Time (PKT)" in show:
            show["Time (PKT)"] = show["Time (PKT)"].dt.strftime("%d %b %H:%M")
        st.caption(f"{len(show):,} alerts")
        st.dataframe(show.head(300), use_container_width=True, hide_index=True)
        if len(show) > 300:
            st.caption("Showing the newest 300.")

# =========================================================================
elif active_page == "Paper Trades":
    page_head("07 / PAPER TRADES", "Practice trades (no real money)",
              f"{scope_label} · the scanner pretends to buy fallers and Pullbacks. $1 of your money at 5x = a $5 position. Newest first.")
    _pt = generic_rec[generic_rec["event_type"].astype(str).str.startswith("paper_trade_")].copy() if (generic_rec is not None and not generic_rec.empty and "event_type" in generic_rec.columns) else pd.DataFrame()
    def _pc(frame, name):
        return frame[name] if name in frame.columns else pd.Series([None] * len(frame), index=frame.index)
    if _pt.empty:
        st.info("No paper trades in this view yet. They appear after the scanner saves its next log file to R2 (about every 2 hours).")
    else:
        _op = _pt[_pt["event_type"].eq("paper_trade_open")].copy()
        _cl = _pt[_pt["event_type"].eq("paper_trade_close")].copy()
        _cl["pnl_pct"] = pd.to_numeric(_pc(_cl, "diagnostic.pnl_pct"), errors="coerce")
        _cl["pnl_usd"] = pd.to_numeric(_pc(_cl, "diagnostic.pnl_usd"), errors="coerce")
        _closed_ids = set(_pc(_cl, "diagnostic.id").dropna().astype(str))
        _open_now = _op[~_pc(_op, "diagnostic.id").astype(str).isin(_closed_ids)]
        _n = int(_cl["pnl_pct"].notna().sum())
        _w = int((_cl["pnl_pct"] > 0).sum())
        _tot = float(_cl["pnl_usd"].sum()) if _n else 0.0
        _avg = float(_cl["pnl_pct"].mean()) if _n else float("nan")
        kpis_html([
            ("●", "Trades finished", f"{_n}", "cyan"),
            ("✓", "Winners", (f"{_w} of {_n} ({_w / _n * 100:.0f}%)" if _n else "—"), "green" if _n and _w / _n >= 0.4 else "red"),
            ("$", "Total (on $5 positions)", f"{_tot:+.3f} $", "green" if _tot >= 0 else "red"),
            ("%", "Average per trade", (f"{_avg:+.2f}%" if _n else "—"), "green" if (_n and _avg >= 0) else "red"),
        ])
        st.markdown("### Still open when the last file was saved")
        if _open_now.empty:
            st.caption("None.")
        else:
            _o = pd.DataFrame({
                "Bought (PKT)": to_pkt(_pc(_open_now, "diagnostic.opened_at")).dt.strftime("%d %b %H:%M"),
                "Coin": _pc(_open_now, "symbol"),
                "Type": _pc(_open_now, "diagnostic.kind"),
                "Bought at": pd.to_numeric(_pc(_open_now, "diagnostic.entry"), errors="coerce"),
            }).sort_values("Bought (PKT)", ascending=False)
            st.dataframe(_o, use_container_width=True, hide_index=True)
        st.markdown("### Finished trades")
        if _cl.empty:
            st.caption("No finished trades yet.")
        else:
            _why = {"stop": "Stop hit", "check_not_up": "15 min check, not up", "trail": "Took profit (trailing)", "max_hold": "3 hour limit"}
            _c = pd.DataFrame({
                "Sold (PKT)": to_pkt(_pc(_cl, "diagnostic.closed_at")),
                "Coin": _pc(_cl, "symbol"),
                "Type": _pc(_cl, "diagnostic.kind"),
                "Result %": _cl["pnl_pct"],
                "Result $": _cl["pnl_usd"],
                "Best point %": pd.to_numeric(_pc(_cl, "diagnostic.peak_pct"), errors="coerce"),
                "Minutes held": pd.to_numeric(_pc(_cl, "diagnostic.minutes_held"), errors="coerce"),
                "Why sold": _pc(_cl, "diagnostic.exit_reason").map(lambda v: _why.get(v, v)),
            }).sort_values("Sold (PKT)", ascending=False)
            _c["Sold (PKT)"] = _c["Sold (PKT)"].dt.strftime("%d %b %H:%M")
            st.dataframe(_c.style.format({"Result %": "{:+.2f}", "Result $": "{:+.3f}", "Best point %": "{:+.2f}", "Minutes held": "{:.0f}"}, na_rep="—"),
                         use_container_width=True, hide_index=True)
            st.markdown("### By type and by reason")
            _g = _c.groupby("Type").agg(Trades=("Result %", "size"), Average=("Result %", "mean"), Winners=("Result %", lambda r: int((r > 0).sum())), Total=("Result $", "sum")).reset_index()
            st.dataframe(_g.style.format({"Average": "{:+.2f}", "Total": "{:+.3f}"}), use_container_width=True, hide_index=True)
            _r = _c.groupby("Why sold").agg(Trades=("Result %", "size"), Average=("Result %", "mean")).reset_index()
            st.dataframe(_r.style.format({"Average": "{:+.2f}"}), use_container_width=True, hide_index=True)
        st.caption("Prices are the real Binance ask when bought and bid when sold, with 0.05% fee each way. The scanner saves logs to R2 about every 2 hours, so the newest trades can be missing. Small sample: do not judge on a few trades.")

else:
    page_head("07 / LOGS", "Data health", "Is the archive fresh, and what was loaded.")
    if pd.notna(latest_time):
        age_h = (pd.Timestamp.now(tz="UTC") - latest_time).total_seconds() / 3600
        (st.error if age_h > 12 else st.success)(f"Newest event is {age_h:.1f} hours old ({latest_time_pak}).")
    ls = latest_summary
    kpis_html([
        ("▤", "Files loaded", f"{loaded_count}/{len(scope_items)}", "cyan"),
        ("≣", "Lines in latest file", f"{ls['lines']:,}", "cyan"),
        ("◈", "Duplicates removed", f"{duplicate_count:,}", "cyan"),
        ("⚠", "Unreadable lines", f"{scope['bad']:,}", "red" if scope["bad"] else "green"),
        ("✖", "Failed files", f"{len(errors):,}", "red" if errors else "green"),
    ])
    st.markdown("### Logging health")
    gap_txt = "—"; gap_n = 0
    if not snap_df.empty and "_ts" in snap_df.columns:
        _h = _utc_ns(snap_df["_ts"]).dt.tz_convert("Asia/Karachi").dt.floor("h")
        _cnt = _h.value_counts()
        _rng = pd.date_range(_h.min(), _h.max(), freq="h")
        _missing = [x for x in _rng if x not in _cnt.index]
        gap_n = len(_missing)
        gap_txt = ", ".join(x.strftime("%d %b %H:00") for x in _missing[:8]) + (" …" if gap_n > 8 else "")
    match_rate = (alerts_x["matched_alert_id"].notna().mean() * 100) if (n_alerts and "matched_alert_id" in alerts_x) else float("nan")
    kpis_html([
        ("⏱", "Hours with no snapshots", f"{gap_n}", "red" if gap_n else "green"),
        ("🔗", "Alerts linked to outcomes", f"{match_rate:.0f}%" if pd.notna(match_rate) else "—", "green" if (pd.notna(match_rate) and match_rate >= 90) else "red"),
        ("◉", "Alerts in view", f"{n_alerts:,}", "cyan"),
    ])
    if gap_n:
        st.warning(f"No snapshots logged in these Pakistan-time hours: {gap_txt}. The scanner may have been down, redeploying, or the file hasn't arrived.")
    st.markdown("### Loaded files")
    frows = [{"File": s["name"], "Size (KB)": round(s["size"] / 1024, 1), "Lines": s["lines"],
              "Snapshots kept": len(s["snaps"]),
              "From (PKT)": s["first"].astimezone(pdata.PKT).strftime("%d %b %H:%M") if s["first"] else "—",
              "To (PKT)": s["last"].astimezone(pdata.PKT).strftime("%d %b %H:%M") if s["last"] else "—"}
             for s in sorted(scope_summaries, key=lambda s: s["stamp"] or datetime.min.replace(tzinfo=ZoneInfo("UTC")), reverse=True)]
    st.dataframe(pd.DataFrame(frows), use_container_width=True, hide_index=True)
    if errors:
        st.warning("Files that could not be read after 3 tries:")
        st.dataframe(pd.DataFrame(errors), use_container_width=True, hide_index=True)
    lr = (archive_status.get("last_sync") or {})
    if lr:
        st.caption(f"GitHub sync worker: {lr.get('status', '?')} · last run {lr.get('completedAt', '?')}")
    with st.expander("Exports"):
        st.download_button("Alerts, outcomes and rare events (CSV)", pd.DataFrame(scope["records"]).to_csv(index=False).encode("utf-8"), "pingr_records.csv", "text/csv")

st.divider()
st.caption("PINGR ANALYTICS · Read-only analytics · R2 archive and Pingr engine are not modified by this dashboard.")

if files_remaining:
    import time
    time.sleep(0.3)
    st.rerun()
