"""Slim, cache-friendly data layer for the Pingr analytics dashboard.

Why this exists: the old loader kept EVERY record of EVERY archive in memory
(plus a SHA-256 per line and a json_normalize of everything), which crashes
Streamlit once many days of logs are loaded.

Approach: each closed archive file is read once, streamed line by line, and
reduced to a small "summary":
  * alert_record / alert_outcome / dispatch / rare events -> kept as dicts
  * signal_quality_snapshot -> compact columnar DataFrame (float32, categories)
  * scanner_skip / scanner_gate_rejection -> counters only
  * volume_cache_snapshot (bulk of the bytes) -> dropped (count only)
Summaries are stored once per (key, size) and then combined per day or for
"all days". Days are Pakistan days (Asia/Karachi), assigned by the event
timestamp, not by the UTC folder name.
"""
from __future__ import annotations

import hashlib
import numbers
import json
import re
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

PKT = ZoneInfo("Asia/Karachi")
START_DAY = date(2026, 11, 27)
START_UTC = datetime(2026, 11, 27, 0, 0, tzinfo=PKT).astimezone(timezone.utc)

SNAPSHOT_EVENT = "signal_quality_snapshot"
COUNT_ONLY_EVENTS = {"scanner_skip", "scanner_gate_rejection"}
DROP_EVENTS = {"volume_cache_snapshot"}
MARKET_STAGE = "post_market_data_pre_gates"
INDICATOR_STAGE = "post_indicator_pre_rsi_gate"

STAMP_RE = re.compile(r"(\d{8}T\d{6}Z)")
MAX_ATTEMPTS = 3

# float64 on purpose: values this large lose meaning in float32
_KEEP_F64 = ("volume_24h_quote_usdt", "quote_volume", "price")


# ---------------------------------------------------------------- time utils
def parse_stamp(name: str):
    m = STAMP_RE.search(name or "")
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def parse_ts(value):
    if value is None or value == "":
        return None
    try:
        if isinstance(value, (int, float)):
            v = float(value)
            if v > 1e12:
                v /= 1000.0
            return datetime.fromtimestamp(v, tz=timezone.utc)
        s = str(value).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (ValueError, OSError, OverflowError):
        return None


def pkt_day(dt: datetime) -> str:
    return dt.astimezone(PKT).date().isoformat()


def _record_dt(rec: dict, fallback: datetime | None):
    for k in ("timestamp", "ts", "time", "created_at", "evaluated_at", "alert_time"):
        dt = parse_ts(rec.get(k))
        if dt:
            return dt
    return fallback


# ------------------------------------------------------------------ flatten
def _flatten(prefix: str, value, out: dict, depth: int = 0):
    if isinstance(value, dict):
        # shadow MACD sits one level deeper in snapshots (diagnostic.shadow_macd.5m.*)
        if depth >= (5 if "shadow_macd" in prefix else 3):
            return
        for k, v in value.items():
            if k in ("candle_ids", "candles"):
                continue
            _flatten(f"{prefix}.{k}" if prefix else k, v, out, depth + 1)
    elif isinstance(value, (list, tuple)):
        return  # lists are never needed for the pattern work
    else:
        out[prefix] = value


# ------------------------------------------------------------ file summary
def summarize_lines(lines, name: str = "", key: str = "", size: int = 0) -> dict:
    """Reduce one archive file (iterable of text lines) to a small summary."""
    stamp = parse_stamp(name or key)
    records: list[tuple[str, dict]] = []
    snap_rows: list[dict] = []
    counts: Counter = Counter()
    reasons: Counter = Counter()
    rejvals: Counter = Counter()   # (day, reason, field, value rounded to 2dp) for gate rejections
    limits: Counter = Counter()    # (reason, limit_field, value)
    gate_blocks: list[dict] = []   # one small row per btc_gate rejection (coin, detector, BTC move, buyer ratio)
    n = bad = 0
    first = last = None

    for raw in lines:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", "replace")
        raw = raw.strip()
        if not raw:
            continue
        n += 1
        try:
            rec = json.loads(raw)
        except ValueError:
            bad += 1
            continue
        if not isinstance(rec, dict):
            bad += 1
            continue
        etype = str(rec.get("event_type") or rec.get("type") or "unknown")
        dt = _record_dt(rec, stamp)
        if dt is None:
            dt = datetime.now(timezone.utc)
        if first is None or dt < first:
            first = dt
        if last is None or dt > last:
            last = dt
        day = pkt_day(dt)
        counts[(day, etype)] += 1

        if etype in DROP_EVENTS:
            continue
        diag = rec.get("diagnostic") if isinstance(rec.get("diagnostic"), dict) else {}
        if etype in COUNT_ONLY_EVENTS:
            stage = str(diag.get("stage") or rec.get("stage") or "")
            reason = str(diag.get("reason") or rec.get("reason") or rec.get("skip_reason") or "")
            reasons[(day, etype, stage, reason)] += 1
            if etype == "scanner_gate_rejection":
                det = diag.get("details") if isinstance(diag.get("details"), dict) else {}
                if stage == "btc_gate":
                    gate_blocks.append({"day": day, "ts": dt, "symbol": rec.get("symbol") or diag.get("symbol"),
                                        "detector": det.get("detector"), "btc_1h": det.get("btc_1h"),
                                        "taker_buy_ratio": det.get("taker_buy_ratio")})
                for fk, fv in det.items():
                    if isinstance(fv, bool) or not isinstance(fv, (int, float)):
                        continue
                    if fk.startswith(("minimum", "maximum")):
                        limits[(reason, fk, round(float(fv), 4))] += 1
                    else:
                        rejvals[(day, reason, fk, round(float(fv), 2))] += 1
            continue
        if etype == SNAPSHOT_EVENT:
            row: dict = {}
            _flatten("", rec, row)
            row.pop("event_type", None)   # rebuilt in build_scope
            row.pop("timestamp", None)    # rebuilt from _ts in build_scope
            row["_ts"] = dt
            row["_day"] = day
            snap_rows.append(row)
            continue
        records.append((day, rec))

    snaps = _snapshots_frame(snap_rows)
    return {
        "key": key, "name": name, "size": size, "stamp": stamp,
        "records": records, "snaps": snaps,
        "counts": counts, "reasons": reasons,
        "rejvals": rejvals, "limits": limits, "gate_blocks": gate_blocks,
        "lines": n, "bad": bad, "errors": [],
        "first": first, "last": last,
    }


def _snapshots_frame(rows: list[dict]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df = df.dropna(axis=1, how="all")
    for col in df.columns:
        if col in ("_ts", "_day"):
            continue
        s = df[col]
        if s.dtype == object:
            num = pd.to_numeric(s, errors="coerce")
            if num.notna().sum() >= s.notna().sum() and s.notna().any():
                df[col] = num
            else:
                try:
                    df[col] = s.astype("category")
                except TypeError:
                    df[col] = s.astype(str).astype("category")
        if pd.api.types.is_float_dtype(df[col]) and not col.endswith(_KEEP_F64):
            df[col] = df[col].astype("float32")
    df["_day"] = df["_day"].astype("category")
    return df


# ------------------------------------------------------------------- store
class SummaryStore:
    """Thread-safe store of per-file summaries keyed by (key, size)."""

    def __init__(self):
        self.data: dict = {}
        self.attempts: Counter = Counter()
        self.failures: dict = {}
        self.lock = threading.Lock()

    def has(self, item) -> bool:
        k = (item["key"], item["size"])
        with self.lock:
            return k in self.data or self.attempts[k] >= MAX_ATTEMPTS

    def put(self, item, summary):
        with self.lock:
            self.data[(item["key"], item["size"])] = summary

    def fail(self, item, err: str):
        k = (item["key"], item["size"])
        with self.lock:
            self.attempts[k] += 1
            self.failures[k] = err

    def summaries(self, items=None):
        with self.lock:
            if items is None:
                return list(self.data.values())
            return [self.data[(i["key"], i["size"])] for i in items
                    if (i["key"], i["size"]) in self.data]

    def failed_items(self, items):
        with self.lock:
            return [(i["key"], self.failures.get((i["key"], i["size"]), ""))
                    for i in items
                    if self.attempts[(i["key"], i["size"])] >= MAX_ATTEMPTS]


def load_pending(store: SummaryStore, items, fetch_lines, max_files: int = 4,
                 workers: int = 3, on_progress=None) -> int:
    """Load up to max_files not-yet-loaded items; return how many remain."""
    todo = [i for i in items if not store.has(i)]
    batch = todo[:max_files]

    def work(item):
        try:
            name = item["key"].rsplit("/", 1)[-1]
            summary = summarize_lines(fetch_lines(item["key"]), name, item["key"], item["size"])
            store.put(item, summary)
        except Exception as exc:  # network / parse trouble: retry later, cap attempts
            store.fail(item, str(exc)[:200])
        if on_progress:
            on_progress(item)

    if batch:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            list(ex.map(work, batch))
    return len([i for i in items if not store.has(i)])


# ------------------------------------------------------------------ scoping
def build_items(index_objects):
    """Keep gz archives whose stamp is after the Pakistan start of 27 Nov."""
    items = []
    for o in index_objects or []:
        key = o.get("key", "")
        if not key.lower().endswith(".gz"):
            continue
        st = parse_stamp(key)
        if st is None or st <= START_UTC:
            continue
        items.append({"key": key, "size": int(o.get("size") or 0),
                      "uploaded": o.get("uploaded"), "stamp": st})
    items.sort(key=lambda i: i["stamp"])
    return items


def available_days(items):
    """Pakistan days covered by the files' stamps (a file's content ends at its stamp)."""
    days = set()
    for i in items:
        d = (i["stamp"] - timedelta(seconds=1)).astimezone(PKT).date()
        if d >= START_DAY:
            days.add(d)
    return sorted(days)


def day_bounds(day: date):
    s = datetime(day.year, day.month, day.day, tzinfo=PKT).astimezone(timezone.utc)
    return s, s + timedelta(days=1)


def items_for_day(items, day: date):
    s, e = day_bounds(day)
    # a file stamped just after midnight still holds the last 2h of the previous day
    return [i for i in items if s < i["stamp"] <= e + timedelta(hours=2)]


def _digest(rec: dict) -> str:
    return hashlib.sha1(json.dumps(rec, sort_keys=True, default=str).encode()).hexdigest()


def build_scope(summaries, day: date | None = None) -> dict:
    """Combine summaries into one scope (a single Pakistan day, or all days)."""
    want = day.isoformat() if day else None
    seen: set = set()
    dupes = 0
    records: list[dict] = []
    frames = []
    event_counts: Counter = Counter()
    reason_counts: Counter = Counter()
    rejvals: Counter = Counter()
    limits: Counter = Counter()
    gate_blocks: list[dict] = []
    lines = bad = 0
    for s in summaries:
        lines += s["lines"]
        bad += s["bad"]
        for (d, et), c in s["counts"].items():
            if want is None or d == want:
                event_counts[(d, et)] += c
        for (d, et, stg, rsn), c in s["reasons"].items():
            if want is None or d == want:
                reason_counts[(d, et, stg, rsn)] += c
        for (d, rsn, fk, val), c in s.get("rejvals", {}).items():
            if want is None or d == want:
                rejvals[(rsn, fk, val)] += c
        for k, c in s.get("limits", {}).items():
            limits[k] += c
        for g_ in s.get("gate_blocks", []):
            if want is None or g_["day"] == want:
                gate_blocks.append(g_)
        for d, rec in s["records"]:
            if want is not None and d != want:
                continue
            h = _digest({k: v for k, v in rec.items() if k != "_source_file"})
            if h in seen:
                dupes += 1
                continue
            seen.add(h)
            records.append(rec)
        sn = s["snaps"]
        if sn is not None and len(sn):
            frames.append(sn if want is None else sn[sn["_day"].astype(str) == want])

    frames = [f for f in frames if len(f)]
    if frames:
        snap = pd.concat([f.astype({c: object for c in f.columns
                                    if str(f[c].dtype) == "category"}) for f in frames],
                         ignore_index=True)
        subset = [c for c in ("symbol", "_ts", "diagnostic.stage") if c in snap.columns]
        if subset:
            before = len(snap)
            snap = snap.drop_duplicates(subset=subset)
            dupes += before - len(snap)
        snap = snap.sort_values("_ts").reset_index(drop=True)
        snap["timestamp"] = snap["_ts"].dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        snap["event_type"] = SNAPSHOT_EVENT
    else:
        snap = pd.DataFrame()
    return {"records": records, "snapshots": snap, "event_counts": event_counts,
            "reason_counts": reason_counts, "rejvals": rejvals, "limits": limits, "gate_blocks": gate_blocks,
            "duplicates": dupes,
            "files": len(summaries), "lines": lines, "bad": bad}


# ---------------------------------------------------------- by-day helpers
def stage_col(df: pd.DataFrame) -> str | None:
    for c in ("diagnostic.stage", "stage"):
        if c in df.columns:
            return c
    return None


def quantile_row(s: pd.Series) -> dict:
    s = pd.to_numeric(s, errors="coerce").dropna()
    if s.empty:
        return {"n": 0, "median": None, "p10": None, "p90": None}
    return {"n": int(len(s)), "median": float(s.median()),
            "p10": float(s.quantile(0.1)), "p90": float(s.quantile(0.9))}


# ------------------------------------------------------------- day by day
WIN_PCT = 1.0
LOSS_PCT = -0.5


def _gate_regime(snap: pd.DataFrame) -> str:
    cols = [c for c in snap.columns if "configured_gates" in c]
    parts = []
    for c in cols[:6]:
        s = snap[c].dropna()
        if s.empty:
            continue
        m = s.mode().iloc[0]
        label = c.split("configured_gates.")[-1]
        parts.append(f"{label}={float(m):g}" if isinstance(m, numbers.Real) and not isinstance(m, bool) else f"{label}={m}")
    return ", ".join(parts)[:80] or "—"


def day_table(summaries) -> pd.DataFrame:
    """One row per Pakistan day, built only from compact summaries."""
    counts: Counter = Counter()
    reasons: Counter = Counter()
    files: Counter = Counter()
    finals: dict = {}
    snaps = []
    for s in summaries:
        for (d, et), c in s["counts"].items():
            counts[(d, et)] += c
        for (d, et, stg, rsn), c in s["reasons"].items():
            reasons[(d, et, rsn)] += c
        if s["last"] is not None:
            files[pkt_day(s["last"])] += 1
        for d, rec in s["records"]:
            if rec.get("event_type") == "alert_record":
                v = rec.get("final_percent")
                try:
                    v = float(v)
                except (TypeError, ValueError):
                    v = None
                finals.setdefault(d, []).append(v)
        sn = s["snaps"]
        if sn is not None and len(sn):
            snaps.append(sn)
    days = sorted(d for d in {d for d, _ in counts} if d >= START_DAY.isoformat())
    if not days:
        return pd.DataFrame()
    snap_all = (pd.concat([f.astype({c: object for c in f.columns if str(f[c].dtype) == "category"})
                           for f in snaps], ignore_index=True) if snaps else pd.DataFrame())
    rows = []
    for d in days:
        sc = counts[(d, "scanner_skip")]
        rj = counts[(d, "scanner_gate_rejection")]
        weak = sum(c for (dd, et, rsn), c in reasons.items()
                   if dd == d and rsn == "weak_5m_price_change")
        fin = [v for v in finals.get(d, [])]
        done = [v for v in fin if v is not None]
        wins = sum(v >= WIN_PCT for v in done)
        losses = sum(v <= LOSS_PCT for v in done)
        row = {"Day (PKT)": d, "Files": files[d], "Alerts": len(fin),
               "Wins": wins, "Losses": losses, "Neutral": len(done) - wins - losses,
               "Scan skips": sc, "Gate rejections": rj,
               "Weak 5m move share": (weak / (sc + rj)) if (sc + rj) else None}
        liq = spike = None
        n_snap = 0
        regime = "—"
        if not snap_all.empty:
            m = snap_all[snap_all["_day"].astype(str) == d]
            n_snap = len(m)
            st_c = stage_col(m)
            if st_c is not None:
                m = m[m[st_c].astype(str) == MARKET_STAGE]
            if len(m):
                if "diagnostic.volume_24h_quote_usdt" in m:
                    liq = pd.to_numeric(m["diagnostic.volume_24h_quote_usdt"], errors="coerce").median()
                if "diagnostic.volume_spike_5m" in m:
                    spike = pd.to_numeric(m["diagnostic.volume_spike_5m"], errors="coerce").median()
                regime = _gate_regime(m)
        row.update({"Snapshots": n_snap, "Median 24h liquidity (USDT)": liq,
                    "Median 5m volume spike": spike, "Gate regime": regime})
        rows.append(row)
    return pd.DataFrame(rows)


# ------------------------------------------------------------ tuning helpers
def gate_scorecard(rejvals, limits, reason_totals: dict) -> pd.DataFrame:
    """One row per gate reason: current limit, how often it blocked, how close the misses were."""
    total = sum(reason_totals.values()) or 1
    rows = []
    for reason, cnt in sorted(reason_totals.items(), key=lambda kv: -kv[1]):
        lim = [(k, v, c) for (r, k, v), c in limits.items() if r == reason]
        vals: dict = {}
        for (r, fk, v), c in rejvals.items():
            if r == reason:
                vals.setdefault(fk, []).append((v, c))
        row = {"Gate (reason)": reason, "Blocked": cnt, "Share of all": cnt / total,
               "Limit": None, "Measured field": "", "Typical blocked value": None,
               "Within 20% of limit": None}
        if lim:
            # use the most common limit
            lk, lv, _ = max(lim, key=lambda t: t[2])
            row["Limit"] = lv
            kind_min = lk.startswith("minimum")
            cands = {fk: sum(c for _, c in vs) for fk, vs in vals.items()}
            if cands:
                fk = max(cands, key=cands.get)
                row["Measured field"] = fk
                series = pd.Series({v: c for v, c in vals[fk]}).sort_index()
                cum = series.cumsum() / series.sum()
                row["Typical blocked value"] = float(series.index[(cum >= 0.5).values.argmax()])
                tot = float(series.sum())
                if lv:
                    if kind_min:
                        near = sum(c for v, c in vals[fk] if lv * 0.8 <= v < lv)
                    else:
                        near = sum(c for v, c in vals[fk] if lv < v <= lv * 1.2)
                    row["Within 20% of limit"] = near / tot if tot else None
        rows.append(row)
    return pd.DataFrame(rows)


def sweep(df: pd.DataFrame, col: str, direction: str = "min", universe: pd.Series | None = None,
          n_steps: int = 7) -> pd.DataFrame:
    """What if the gate on `col` were stricter? Uses finished alerts only (needs Result, final_percent)."""
    d = df.dropna(subset=[col]).copy()
    d = d[d["Result"].isin(["Win", "Loss", "Neutral"])]
    if len(d) < 3:
        return pd.DataFrame()
    vals = pd.to_numeric(d[col], errors="coerce").dropna()
    qs = [i / (n_steps + 1) for i in range(0, n_steps)] if direction == "min" else \
         [1 - i / (n_steps + 1) for i in range(0, n_steps)]
    thr = sorted({float(f"{vals.quantile(q):.4g}") for q in qs}, reverse=(direction == "max"))
    uni = pd.to_numeric(universe, errors="coerce").dropna() if universe is not None else None
    rows = []
    for t in thr:
        keep = d[pd.to_numeric(d[col], errors="coerce") >= t] if direction == "min" else d[pd.to_numeric(d[col], errors="coerce") <= t]
        w = int((keep["Result"] == "Win").sum()); l = int((keep["Result"] == "Loss").sum())
        row = {"Threshold": t, "Alerts kept": len(keep), "% kept": len(keep) / len(d),
               "Wins": w, "Losses": l,
               "Win rate": w / (w + l) if (w + l) else None,
               "Median move": float(keep["final_percent"].median()) if len(keep) else None}
        if uni is not None and len(uni):
            row["Market passing"] = float((uni >= t).mean() if direction == "min" else (uni <= t).mean())
        rows.append(row)
    return pd.DataFrame(rows)


def best_threshold(sw: pd.DataFrame, min_keep: float = 0.5, min_n: int = 10):
    """Row with the best win rate that still keeps enough alerts; None if nothing beats the baseline."""
    if sw.empty:
        return None
    base = sw.iloc[0]
    ok = sw[(sw["% kept"] >= min_keep) & (sw["Alerts kept"] >= min_n) & sw["Win rate"].notna()]
    if ok.empty or pd.isna(base["Win rate"]):
        return None
    best = ok.loc[ok["Win rate"].idxmax()]
    return best if best["Win rate"] > base["Win rate"] + 0.02 else None


def best_row(sw: pd.DataFrame, min_keep: float = 0.5, min_n: int = 8):
    """Highest win rate among rows keeping at least half the alerts (ties: keep more alerts)."""
    if sw.empty:
        return None
    ok = sw[(sw["% kept"] >= min_keep) & (sw["Alerts kept"] >= min_n) & sw["Win rate"].notna()]
    if ok.empty:
        return None
    ok = ok.sort_values(["Win rate", "Alerts kept"], ascending=[False, False])
    return ok.iloc[0]


# ------------------------------------------------------- feature separation
_EXCLUDE_PREFIX = ("final", "peak", "worst", "mfe", "mae", "pnl", "exit", "entry", "matched", "outcome",
                   "_", "timestamp", "alert_time", "hour_utc", "weekday")
_EXCLUDE_EXACT = {"Result", "Time (PKT)", "price", "ma7", "ma25", "ma99", "atr", "avg_trade_size",
                  "trade_count", "open_interest", "alert_id", "symbol", "detector", "Heat_src",
                  # duplicates of Score / RSI15 / Liquidity
                  "signal_score", "original_score", "original_rsi_15m", "original_volume_24h", "volume_24h"}


def feature_separation(df: pd.DataFrame, min_n: int = 5) -> pd.DataFrame:
    """How well each logged number separates winners from losers (AUC, 0.5 = no signal)."""
    if df.empty or "Result" not in df:
        return pd.DataFrame()
    w = df[df["Result"] == "Win"]
    l = df[df["Result"] == "Loss"]
    if len(w) < min_n or len(l) < min_n:
        return pd.DataFrame()
    rows = []
    for col in df.columns:
        if col in _EXCLUDE_EXACT or col.startswith(_EXCLUDE_PREFIX):
            continue
        x = pd.to_numeric(df[col], errors="coerce")
        if x.notna().sum() < 10 or x.nunique() < 3:
            continue
        xw = x.loc[w.index].dropna()
        xl = x.loc[l.index].dropna()
        if len(xw) < min_n or len(xl) < min_n:
            continue
        r = pd.concat([xw, xl]).rank(method="average")
        rw = r.iloc[:len(xw)].sum()
        auc = (rw - len(xw) * (len(xw) + 1) / 2) / (len(xw) * len(xl))
        rows.append({"Feature": col, "AUC": float(auc), "Edge": float(auc - 0.5),
                     "Direction": "Higher in winners" if auc >= 0.5 else "Lower in winners",
                     "Winners median": float(xw.median()), "Losers median": float(xl.median()),
                     "Winners n": len(xw), "Losers n": len(xl)})
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    return out.sort_values("Edge", key=lambda s: s.abs(), ascending=False).reset_index(drop=True)


def bin_labels(series: pd.Series, q: int = 3):
    """Low / Mid / High quantile bands (fewer if values repeat)."""
    x = pd.to_numeric(series, errors="coerce")
    codes = pd.qcut(x, q, labels=False, duplicates="drop")
    k = int(codes.max()) + 1 if codes.notna().any() else 0
    names = ["Low", "Mid", "High"] if k == 3 else ["Low", "High"] if k == 2 else ["All"]
    return codes.map(lambda c: names[int(c)] if pd.notna(c) else None)


# ------------------------------------------------------------ config lab
import math


def nice(x: float, direction: str, sig: int = 2) -> float:
    """Round a limit to a tidy number without ever making it stricter than the data supports."""
    if x == 0 or x is None or pd.isna(x):
        return x
    mag = 10 ** (math.floor(math.log10(abs(x))) - (sig - 1))
    return (math.floor(x / mag) if direction == "min" else math.ceil(x / mag)) * mag


def limit_eval(d: pd.DataFrame, col: str, direction: str, thr: float) -> dict:
    x = pd.to_numeric(d[col], errors="coerce")
    keep = d[(x >= thr) if direction == "min" else (x <= thr)]
    w_all = int((d["Result"] == "Win").sum()); l_all = int((d["Result"] == "Loss").sum())
    w = int((keep["Result"] == "Win").sum()); l = int((keep["Result"] == "Loss").sum())
    return {"threshold": thr, "kept": len(keep), "total": len(d),
            "winners_lost": w_all - w, "losers_removed": l_all - l,
            "wr_before": w_all / (w_all + l_all) if (w_all + l_all) else None,
            "wr_after": w / (w + l) if (w + l) else None,
            "wins": w, "losses": l}


def no_regret(df: pd.DataFrame, col: str, direction: str, lose: int = 0):
    """Strictest limit that still keeps all but `lose` winners."""
    if col not in df.columns:
        return None
    d = df.dropna(subset=[col]).copy()
    d = d[d["Result"].isin(["Win", "Loss", "Neutral"])]
    wv = sorted(pd.to_numeric(d.loc[d["Result"] == "Win", col], errors="coerce").dropna())
    if len(wv) < lose + 1:
        return None
    raw = wv[lose] if direction == "min" else wv[-1 - lose]
    return limit_eval(d, col, direction, nice(raw, direction))


def holdout(df: pd.DataFrame, col: str, direction: str, ts_col: str = "_ts", frac: float = 0.6, lose: int = 0):
    """Work the limit out on the earlier alerts, test it on the later ones."""
    if col not in df.columns or ts_col not in df.columns:
        return None
    d = df.dropna(subset=[col, ts_col]).copy()
    d = d[d["Result"].isin(["Win", "Loss", "Neutral"])].sort_values(ts_col)
    if len(d) < 20:
        return None
    cut = int(len(d) * frac)
    train, test = d.iloc[:cut], d.iloc[cut:]
    nr = no_regret(train, col, direction, lose)
    if nr is None or (test["Result"] == "Win").sum() < 3:
        return None
    ev = limit_eval(test, col, direction, nr["threshold"])
    ev["train_n"] = len(train); ev["test_n"] = len(test)
    return ev


def envelope(df: pd.DataFrame, col: str) -> dict | None:
    d = df[df["Result"].isin(["Win", "Loss"])]
    w = pd.to_numeric(d.loc[d["Result"] == "Win", col], errors="coerce").dropna()
    l = pd.to_numeric(d.loc[d["Result"] == "Loss", col], errors="coerce").dropna()
    if len(w) < 5 or len(l) < 3:
        return None
    lo, hi = float(w.quantile(0.05)), float(w.quantile(0.95))
    return {"w_min": float(w.min()), "w_p5": lo, "w_med": float(w.median()), "w_p95": hi, "w_max": float(w.max()),
            "l_med": float(l.median()), "losers_outside": float(((l < lo) | (l > hi)).mean()),
            "n_w": len(w), "n_l": len(l)}


def band_eval(d: pd.DataFrame, col: str, lo: float, hi: float) -> dict:
    x = pd.to_numeric(d[col], errors="coerce")
    keep = d[(x >= lo) & (x <= hi)]
    w_all = int((d["Result"] == "Win").sum()); l_all = int((d["Result"] == "Loss").sum())
    w = int((keep["Result"] == "Win").sum()); l = int((keep["Result"] == "Loss").sum())
    return {"lo": lo, "hi": hi, "kept": len(keep), "total": len(d),
            "winners_lost": w_all - w, "losers_removed": l_all - l,
            "wr_before": w_all / (w_all + l_all) if (w_all + l_all) else None,
            "wr_after": w / (w + l) if (w + l) else None}


def band_no_regret(df: pd.DataFrame, col: str, q: float = 0.0):
    """Band around the winners: q=0 keeps every winner; q=0.05 keeps their middle 90%."""
    if col not in df.columns:
        return None
    d = df.dropna(subset=[col]).copy()
    d = d[d["Result"].isin(["Win", "Loss", "Neutral"])]
    w = pd.to_numeric(d.loc[d["Result"] == "Win", col], errors="coerce").dropna()
    if len(w) < 8:
        return None
    lo, hi = math.floor(float(w.quantile(q))), math.ceil(float(w.quantile(1 - q)))
    return band_eval(d, col, lo, hi)


def band_holdout(df: pd.DataFrame, col: str, q: float = 0.0, ts_col: str = "_ts", frac: float = 0.6):
    if col not in df.columns or ts_col not in df.columns:
        return None
    d = df.dropna(subset=[col, ts_col]).copy()
    d = d[d["Result"].isin(["Win", "Loss", "Neutral"])].sort_values(ts_col)
    if len(d) < 20:
        return None
    cut = int(len(d) * frac)
    train, test = d.iloc[:cut], d.iloc[cut:]
    b = band_no_regret(train, col, q)
    if b is None or (test["Result"] == "Win").sum() < 3:
        return None
    return band_eval(test, col, b["lo"], b["hi"])


# ------------------------------------------------------------ feature lab
import re as _re

FEATURE_PREFIX = "F·"
_FEATURE_WORDS = _re.compile(
    r"taker|trade|candle|wick|body|range_position|position_in|price_change_15m|volume_spike_15m|confirmation|adaptive|"
    r"btc|funding|open_interest|oi_|atr|consecutive|(^|[._])ma\d|distance|room|support|resistance|trend|continuation|"
    r"participation|breakout|momentum|volatility", _re.I)
_FEATURE_SKIP = ("volume_24h", "heat_index", "diagnostic.rsi_5m", "diagnostic.rsi_15m", "price_change_5m_pct",
                 "volume_spike_5m", "quote_volume", "symbol", "stage")


def join_snapshot_features(alerts: pd.DataFrame, snap_df: pd.DataFrame, tol_s: int = 900) -> pd.DataFrame:
    """Attach snapshot-only scanner features (latest snapshot at or before each alert) as F· columns.

    Each snapshot stage is joined on its own. Joining both stages in one pass picks the newest row,
    usually the indicator-stage one, which has no market-stage columns, so those features came out blank."""
    if alerts.empty or snap_df.empty or "symbol" not in alerts or "_ts" not in alerts or "symbol" not in snap_df:
        return pd.DataFrame(index=alerts.index)
    cols = []
    for c in snap_df.columns:
        if c in ("symbol", "_ts", "_day") or any(s in c for s in _FEATURE_SKIP):
            continue
        if not _FEATURE_WORDS.search(c):
            continue
        if not pd.api.types.is_numeric_dtype(snap_df[c]) and not pd.api.types.is_bool_dtype(snap_df[c]):
            continue
        if snap_df[c].notna().sum() < 10:
            continue
        cols.append(c)
    if not cols:
        return pd.DataFrame(index=alerts.index)
    ns = lambda s: pd.to_datetime(s, utc=True, errors="coerce").astype("datetime64[ns, UTC]")
    al = alerts[["symbol", "_ts"]].copy()
    al["_ts"] = ns(al["_ts"]); al["_i"] = al.index
    al = al.dropna(subset=["_ts"]).sort_values("_ts")
    al["symbol"] = al["symbol"].astype(str)
    sc = stage_col(snap_df)
    groups = [snap_df[snap_df[sc].astype(str).eq(s)] for s in (MARKET_STAGE, INDICATOR_STAGE)] if sc else [snap_df]
    out = pd.DataFrame(index=alerts.index)
    for g in groups:
        gcols = [c for c in cols if c in g.columns and g[c].notna().any()]
        if g.empty or not gcols:
            continue
        sn = g[["symbol", "_ts"] + gcols].copy()
        sn["_ts"] = ns(sn["_ts"])
        sn = sn.dropna(subset=["_ts"]).sort_values("_ts")
        sn["symbol"] = sn["symbol"].astype(str)
        for c in gcols:
            sn[c] = pd.to_numeric(sn[c].astype(float) if sn[c].dtype == bool else sn[c], errors="coerce")
        m = pd.merge_asof(al, sn, on="_ts", by="symbol", tolerance=pd.Timedelta(seconds=tol_s), direction="backward").set_index("_i")
        for c in gcols:
            name = FEATURE_PREFIX + c.replace("diagnostic.", "")
            s = m[c].reindex(alerts.index)
            out[name] = out[name].combine_first(s) if name in out else s
    return out.dropna(axis=1, how="all")


def feature_lab(df: pd.DataFrame, feats: list[str], min_n: int = 5) -> pd.DataFrame:
    """One row per feature: coverage, edge, tidy no-regret limit and a check on later alerts."""
    rows = []
    done = df[df["Result"].isin(["Win", "Loss", "Neutral"])]
    sep = feature_separation(done, min_n=min_n)
    if sep.empty:
        return pd.DataFrame()
    sep = sep[sep["Feature"].isin(feats)]
    for _, r in sep.iterrows():
        col = r["Feature"]
        direction = "min" if r["AUC"] >= 0.5 else "max"
        nr = no_regret(done, col, direction)
        ho = holdout(done, col, direction)
        row = {"Feature": col.replace(FEATURE_PREFIX, ""), "_col": col, "Coverage": int(pd.to_numeric(done[col], errors="coerce").notna().sum()),
               "Edge": float(r["Edge"]), "Winners higher?": r["AUC"] >= 0.5,
               "Winners median": r["Winners median"], "Losers median": r["Losers median"]}
        if nr:
            row.update({"Limit": nr["threshold"], "Direction": direction, "Losers removed": nr["losers_removed"],
                        "Winners lost": nr["winners_lost"], "Kept": nr["kept"], "Total": nr["total"]})
        if ho:
            row["Later: losers removed"] = ho["losers_removed"]; row["Later: winners lost"] = ho["winners_lost"]
        rows.append(row)
    return pd.DataFrame(rows)


# ------------------------------------------------------------ unified proposals
def _later_wl(d: pd.DataFrame, col: str, direction: str, thr: float, ts_col: str = "_ts"):
    """Apply a fixed limit to the most recent 40% of alerts. Returns (losers_removed, winners_lost) or None."""
    if ts_col not in d.columns:
        return None
    dd = d.dropna(subset=[ts_col]).sort_values(ts_col)
    if len(dd) < 20:
        return None
    test = dd.iloc[int(len(dd) * 0.6):]
    if (test["Result"] == "Win").sum() < 3:
        return None
    ev = limit_eval(test, col, direction, thr)
    return ev["losers_removed"], ev["winners_lost"]


def _mk(done, setting, source, col, direction, thr, key, cur, action, kind, typ):
    d = done.dropna(subset=[col])
    if d.empty or pd.isna(thr):
        return None
    ev = limit_eval(d, col, direction, thr)
    net = ev["losers_removed"] - ev["winners_lost"]
    if net < 1 or ev["wr_after"] is None or ev["wr_before"] is None or ev["wr_after"] <= ev["wr_before"]:
        return None
    later = _later_wl(d, col, direction, thr)
    if later is not None and later[1] > later[0]:
        return None   # does not hold up on the later alerts
    wins = int((d["Result"] == "Win").sum())
    conf = "Good" if wins >= 30 else "Fair" if wins >= 15 else "Low"
    if ev["losers_removed"] < 3:
        conf = "Low"
    return {"Setting": setting, "Source": source, "Config key": key, "Now": cur, "Proposed": thr, "Direction": direction, "Kind": kind,
            "Type": typ, "Losers removed": ev["losers_removed"], "Winners lost": ev["winners_lost"], "Kept": ev["kept"], "Total": ev["total"],
            "Win rate before": ev["wr_before"], "Win rate after": ev["wr_after"],
            "Later alerts": ("not enough alerts" if later is None else f"{later[0]} losers removed, {later[1]} winners lost"),
            "Action": action, "Confidence": conf, "_net": net, "_col": col}


def build_proposals(done: pd.DataFrame, live_cfg: dict, lab: pd.DataFrame | None = None) -> pd.DataFrame:
    """One list of every limit worth trying, from every tab, each labelled Config now / Needs scanner change."""
    if done.empty or "Result" not in done:
        return pd.DataFrame()
    done = done[done["Result"].isin(["Win", "Loss", "Neutral"])].copy()
    wins = int((done["Result"] == "Win").sum())
    if wins < 8:
        return pd.DataFrame()
    allow = max(1, int(round(wins * 0.05)))
    out: list[dict] = []

    def pick(cands):
        cands = [c for c in cands if c]
        if not cands:
            return
        free = [c for c in cands if c["Winners lost"] == 0]
        if free:
            b = max(free, key=lambda c: (c["Losers removed"], -abs(c["Proposed"])))
            b = dict(b, Type="Free (keeps every winner)"); out.append(b)
        tr = [c for c in cands if 0 < c["Winners lost"] <= allow]
        if tr:
            b2 = max(tr, key=lambda c: (c["_net"], -c["Winners lost"]))
            if not free or b2["_net"] > max(free, key=lambda c: c["_net"])["_net"]:
                out.append(dict(b2, Type=f"Trade-off (loses {b2['Winners lost']} winner{'s' if b2['Winners lost'] != 1 else ''})"))

    def strict_loose(setting, source, col, direction, key, cur, action, kind):
        c = []
        for lose in (0, allow):
            nr = no_regret(done, col, direction, lose) if col in done.columns else None
            if nr:
                c.append(_mk(done, setting, source, col, direction, nr["threshold"], key, cur, action, kind, ""))
        pick(c)

    def grid(setting, source, col, direction, grid_vals, key, cur, action, kind):
        if col not in done.columns or done[col].notna().sum() < 10:
            return
        pick([_mk(done, setting, source, col, direction, g, key, cur, action, kind, "") for g in grid_vals])

    g = live_cfg.get
    strict_loose("24h liquidity floor", "Summary", "Liquidity", "min", "min_24h_quote_volume_usdt", g("min_24h_quote_volume_usdt"), "Config now", "volume")
    grid("24h liquidity floor", "Liquidity bands", "Liquidity", "min", [3e7, 4e7, 5e7, 7.5e7, 1e8], "min_24h_quote_volume_usdt", g("min_24h_quote_volume_usdt"), "Config now", "volume")
    strict_loose("5m price-move floor", "Summary", "original_price_change_5m", "min", "heat_price_min", g("heat_price_min"), "Config now", "percent")
    strict_loose("5m volume-spike floor", "Summary", "original_volume_5m", "min", "volume_spike_threshold", g("volume_spike_threshold"), "Config now", "multiple")
    strict_loose("Minimum signal score", "Summary", "Score", "min", "min_score_alert", g("min_score_alert"), "Config now", "number")
    strict_loose("15m RSI ceiling", "RSI", "RSI15", "max", "rsi_alert_max", g("rsi_alert_max"), "Config now", "number")
    grid("15m RSI floor", "RSI", "RSI15", "min", [30, 35, 40, 45, 50], "rsi_15m_min (new)", None, "Needs scanner change", "number")
    grid("5m RSI floor", "RSI", "RSI5", "min", [40, 45, 50, 55], "rsi_5m_min (new)", None, "Needs scanner change", "number")
    strict_loose("5m RSI ceiling", "RSI", "RSI5", "max", "rsi_5m_max (new)", None, "Needs scanner change", "number")
    strict_loose("Heat score floor", "Summary", "Heat", "min", "heat_min (new)", None, "Needs scanner change", "number")
    strict_loose("Heat score ceiling", "Summary", "Heat", "max", "heat_max (new)", None, "Needs scanner change", "number")
    if "Heat" in done.columns and done["Heat"].notna().sum() >= 20:
        hq = [float(round(done["Heat"].quantile(q), 1)) for q in (0.5, 0.6, 0.7, 0.8, 0.9)]
        grid("Heat score ceiling", "Heat bands", "Heat", "max", sorted(set(hq)), "heat_max (new)", None, "Needs scanner change", "number")

    # cooldown: drop alerts that repeat the same coin too soon
    if "symbol" in done.columns and "_ts" in done.columns:
        cd = done.dropna(subset=["_ts"]).sort_values(["symbol", "_ts"]).copy()
        cd["Gap"] = (cd.groupby("symbol")["_ts"].diff().dt.total_seconds() / 60).fillna(1e9)
        cur = g("per_symbol_cooldown_minutes")
        pick([_mk(cd, "Per-coin cooldown (minutes)", "Cooldown", "Gap", "min", v, "per_symbol_cooldown_minutes", cur, "Config now", "number", "") for v in (10, 15, 30, 60)])

    # snapshot / alert features from the Feature Lab (no config key yet)
    if lab is not None and not lab.empty and "Limit" in lab.columns:
        keep = lab[(lab["Edge"].abs() >= 0.1) & lab["Limit"].notna()]
        for _, r in keep.head(12).iterrows():
            m = _mk(done, r["Feature"], "Feature Lab", r["_col"], r["Direction"], r["Limit"], "— (new setting)", None, "Needs scanner change", "number", "")
            if m and m["Winners lost"] == 0 and m["Losers removed"] >= 3:
                out.append(dict(m, Type="Free (keeps every winner)"))
    df = pd.DataFrame(out)
    if df.empty:
        return df
    # closed: the setting is already at or past the proposed limit (the live config snapshot is updated on every change)
    def _applied(r):
        now = r["Now"]
        if now is None or pd.isna(now):
            return False
        return (now >= r["Proposed"]) if r["Direction"] == "min" else (now <= r["Proposed"])
    df = df[~df.apply(_applied, axis=1)]
    if df.empty:
        return df
    df["_free"] = (~df["Type"].str.startswith("Free")).astype(int)
    df = df.sort_values(["_net"], ascending=False).drop_duplicates(["Setting", "_free"]).copy()
    df["_a"] = (df["Action"] != "Config now").astype(int)
    df = df.sort_values(["_a", "_free", "_net"], ascending=[True, True, False]).drop(columns=["_a", "_free"]).reset_index(drop=True)
    return df


# ------------------------------------------------------------ session radar
SESSIONS = ("Asia", "Europe", "US")
SESSION_HOURS = {"Asia": "05:00-13:00", "Europe": "13:00-21:00", "US": "21:00-05:00"}


def session_radar(snap: pd.DataFrame, alerts: pd.DataFrame, by: str = "session") -> pd.DataFrame:
    """One row per coin per PKT trading session, from logs only.

    Sessions (PKT): Asia 05-13, Europe 13-21, US 21-05 (the US session belongs to the
    day it starts on). Move = first to latest logged price in the session; it needs two
    or more logged prices, otherwise it stays blank.
    """
    parts = []
    if snap is not None and not snap.empty and "symbol" in snap.columns and "_ts" in snap.columns:
        sn = pd.DataFrame({"symbol": snap["symbol"].astype(str), "_ts": pd.to_datetime(snap["_ts"], errors="coerce", utc=True)})
        pcol = next((c for c in ("diagnostic.price", "price") if c in snap.columns), None)
        sn["price"] = pd.to_numeric(snap[pcol], errors="coerce") if pcol else np.nan
        vc = next((c for c in ("diagnostic.volume_24h_quote_usdt", "quote_volume") if c in snap.columns), None)
        sn["vol"] = pd.to_numeric(snap[vc], errors="coerce") if vc else np.nan
        pc = next((c for c in ("diagnostic.price_change_5m_pct", "price_change_5m_pct", "price_change_5m") if c in snap.columns), None)
        sn["pc5"] = pd.to_numeric(snap[pc], errors="coerce") if pc else np.nan
        sn["seen"], sn["Result"] = 1, ""
        parts.append(sn)
    if alerts is not None and not alerts.empty and "symbol" in alerts.columns and "_ts" in alerts.columns:
        al = pd.DataFrame({"symbol": alerts["symbol"].astype(str), "_ts": pd.to_datetime(alerts["_ts"], errors="coerce", utc=True)})
        al["price"] = pd.to_numeric(alerts["price"], errors="coerce") if "price" in alerts.columns else np.nan
        vc = next((c for c in ("Liquidity", "volume_24h") if c in alerts.columns), None)
        al["vol"] = pd.to_numeric(alerts[vc], errors="coerce") if vc else np.nan
        al["seen"] = 0
        al["Result"] = alerts["Result"].astype(str) if "Result" in alerts.columns else "Open"
        al["is_alert"] = 1
        parts.append(al)
    if not parts:
        return pd.DataFrame()
    d = pd.concat(parts, ignore_index=True, sort=False)
    if "is_alert" not in d.columns:
        d["is_alert"] = 0
    d["is_alert"] = d["is_alert"].fillna(0)
    d = d.dropna(subset=["_ts"])
    d = d[d["symbol"].ne("") & d["symbol"].ne("nan")]
    if d.empty:
        return pd.DataFrame()
    t = d["_ts"].dt.tz_convert(PKT)
    sh = t - pd.Timedelta(hours=5)
    d["Session"] = pd.Series(sh.dt.hour // 8, index=d.index).map({0: "Asia", 1: "Europe", 2: "US"})
    d["Session day"] = sh.dt.date
    d["Day"] = t.dt.date
    if by == "day":
        d["Session"], d["Session day"] = "Whole day", d["Day"]
    d = d.sort_values("_ts")
    rows = []
    for (sd, ses, sym), g in d.groupby(["Session day", "Session", "symbol"], sort=False):
        p = g.dropna(subset=["price"])
        p = p[p["price"] > 0]
        mv = rng = np.nan
        basis = ""
        if len(p) >= 2 and p["price"].iloc[0] > 0:
            mv = (p["price"].iloc[-1] / p["price"].iloc[0] - 1) * 100
            rng = (p["price"].max() / p["price"].min() - 1) * 100
            basis = "price"
        elif "pc5" in g.columns:
            # no usable prices: chain the logged 5m changes, one per 5-minute bucket
            e = g.dropna(subset=["pc5"]).copy()
            if len(e) >= 2:
                e["_b"] = e["_ts"].dt.floor("5min")
                e = e.drop_duplicates("_b")
                if len(e) >= 2:
                    mv = float(((1 + e["pc5"] / 100).prod() - 1) * 100)
                    basis = "est."
        a = g[g["is_alert"] == 1]
        rows.append({"Session day": sd, "Session": ses, "Coin": sym, "Move %": mv, "Basis": basis, "Range %": rng,
                     "Price points": len(p), "Times seen": int(g["seen"].sum()), "Alerts": len(a),
                     "Wins": int((a["Result"] == "Win").sum()), "Losses": int((a["Result"] == "Loss").sum()),
                     "24h volume": g["vol"].max()})
    out = pd.DataFrame(rows)
    # days with at least one alert, per coin, across everything loaded
    dd = d[d["is_alert"] == 1].groupby("symbol")["Day"].nunique()
    out["Days with alerts"] = out["Coin"].map(dd).fillna(0).astype(int)
    return out



# ------------------------------------------------------- Build 4.4.2 field check
DEPLOYS_UTC = {"Build 4.4.1 config 1.5 deploy": datetime(2026, 11, 29, 12, 59, 3, tzinfo=timezone.utc),
               "Build 4.4.2 deploy": datetime(2026, 11, 29, 13, 24, 58, tzinfo=timezone.utc)}
FIELD_CHECK_SINCE = DEPLOYS_UTC["Build 4.4.2 deploy"]


def _since(df: pd.DataFrame, since: datetime) -> pd.DataFrame:
    if df is None or df.empty or "_ts" not in df.columns:
        return pd.DataFrame()
    t = pd.to_datetime(df["_ts"], errors="coerce", utc=True)
    return df[t >= pd.Timestamp(since)]


def _check_cols(df: pd.DataFrame, label: str, where: str, patterns) -> list[dict]:
    rows = []
    for name, pats in patterns:
        if df is None or df.empty:
            rows.append({"Where": where, "Field": name, "Rows since deploy": 0, "With the field": 0, "Status": "Waiting for rows"})
            continue
        cols = [c for c in df.columns if any(p(c) for p in pats)]
        n = len(df)
        have = int(df[cols].notna().any(axis=1).sum()) if cols else 0
        rows.append({"Where": where, "Field": name, "Rows since deploy": n, "With the field": have,
                     "Status": "Found" if have else "Missing"})
    return rows


def field_check(snap, alerts, generic, since: datetime = FIELD_CHECK_SINCE) -> pd.DataFrame:
    eq = lambda n: (lambda c: c == n)
    pre = lambda n: (lambda c: c == n or c.startswith(n + ".") or ".shadow_macd" in c and n == "shadow_macd")
    sn, al = _since(snap, since), _since(alerts, since)
    gn = _since(generic, since)
    if not gn.empty and "event_type" in gn.columns:
        liq = gn[gn["event_type"].astype(str).eq("liquidity_universe_refresh")]
    else:
        liq = pd.DataFrame()
    rows = []
    rows += _check_cols(sn, "snapshots", "Snapshots", [("price", [eq("price"), eq("diagnostic.price")]), ("shadow_macd", [pre("shadow_macd")])])
    rows += _check_cols(al, "alerts", "Alert records", [("rsi_5m", [eq("rsi_5m")]), ("price_change_5m / 15m", [eq("price_change_5m"), eq("price_change_15m")]),
                                                        ("volume_spike_5m / 15m", [eq("volume_spike_5m"), eq("volume_spike_15m")]),
                                                        ("volume_24h", [eq("volume_24h")]), ("shadow_macd", [pre("shadow_macd")])])
    rows += _check_cols(liq, "liquidity", "Liquidity refresh", [("excluded_near_floor", [lambda c: "excluded_near_floor" in c])])
    return pd.DataFrame(rows)


def log_gaps(summaries, min_minutes: float = 3.0) -> pd.DataFrame:
    """Gaps between the last record of one archive file and the first of the next."""
    items = sorted([s for s in summaries if s.get("first") and s.get("last")], key=lambda s: s["first"])
    rows = []
    for a, b in zip(items, items[1:]):
        gap = (b["first"] - a["last"]).total_seconds() / 60.0
        if gap >= min_minutes:
            near = [k for k, v in DEPLOYS_UTC.items() if a["last"] - timedelta(minutes=2) <= v <= b["first"] + timedelta(minutes=2)]
            rows.append({"From (PKT)": a["last"].astimezone(PKT).strftime("%a %d %b %H:%M:%S"),
                         "To (PKT)": b["first"].astimezone(PKT).strftime("%a %d %b %H:%M:%S"),
                         "Gap (min)": round(gap, 1), "Around a deploy": ", ".join(near) or "—"})
    return pd.DataFrame(rows)


# ------------------------------------------------------- gate and shadow helpers
def _shadow_rows(generic_rec: pd.DataFrame, source: str = "btc_gate") -> pd.DataFrame:
    """Shadow outcomes for one source. Build 4.4.4 rows carry shadow_blocked_by=btc_gate;
    Build 4.4.5 adds steady_climber. Rows without the field are Bitcoin-gate rows."""
    if generic_rec is None or generic_rec.empty or "event_type" not in generic_rec.columns:
        return pd.DataFrame()
    s = generic_rec[generic_rec["event_type"].eq("shadow_outcome")].copy()
    if s.empty:
        return s
    by = s["shadow_blocked_by"].fillna("btc_gate").astype(str) if "shadow_blocked_by" in s.columns else pd.Series("btc_gate", index=s.index)
    s = s[by.eq(source)]
    if s.empty:
        return s
    s["pnl_percent"] = pd.to_numeric(s.get("pnl_percent"), errors="coerce")
    s["timeframe"] = s.get("timeframe", pd.Series("", index=s.index)).astype(str)
    return s.dropna(subset=["pnl_percent"])


# ------------------------------------------------------- tests that are running (3 Dec 2026)
RSI_FLOOR_LIVE_UTC = pd.Timestamp("2026-12-02T13:16:00Z")   # Build 4.4.7 live
COMBO_CUTOFF_UTC = pd.Timestamp("2026-12-03T09:10:00Z")     # combo rule fixed in advance; only later alerts count
COMBO_BTC_MIN = -0.02                                         # Bitcoin 1h change must be above this
COMBO_BURST_MIN = 31.0                                        # move_share_pct must be at least this
COMBO_JUDGE_AT = 40                                           # alerts with a result before judging


def _win_loss_row(label: str, f: pd.Series) -> dict:
    f = pd.to_numeric(f, errors="coerce").dropna()
    w = int((f >= WIN_PCT).sum())
    l = int((f <= LOSS_PCT).sum())
    return {"Group": label, "Alerts with a result": len(f), "Wins": w, "Losses": l,
            "Win rate · decisive": (w / (w + l) * 100) if w + l else float("nan"),
            "Average move %": float(f.mean()) if len(f) else float("nan")}


def rsi_floor_kept_vs_before(alerts_x: pd.DataFrame) -> pd.DataFrame:
    """Real alerts before and after the fast-RSI floor went live (Build 4.4.7)."""
    if alerts_x is None or alerts_x.empty or "_ts" not in alerts_x.columns or "final_percent" not in alerts_x.columns:
        return pd.DataFrame()
    d = pd.DataFrame({"t": pd.to_datetime(alerts_x["_ts"], utc=True, errors="coerce"),
                      "f": pd.to_numeric(alerts_x["final_percent"], errors="coerce")}).dropna()
    if d.empty:
        return pd.DataFrame()
    return pd.DataFrame([_win_loss_row("Before the floor", d.loc[d["t"] < RSI_FLOOR_LIVE_UTC, "f"]),
                         _win_loss_row("Since the floor (kept alerts)", d.loc[d["t"] >= RSI_FLOOR_LIVE_UTC, "f"])])


def combo_forward_test(alerts_x: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Forward test of the rule 'Bitcoin 1h above -0.02% AND move_share_pct 31+'.
    Only alerts after COMBO_CUTOFF_UTC count. Returns (table, alerts with a result)."""
    need = {"_ts", "final_percent", "btc_1h", "move_share_pct"}
    if alerts_x is None or alerts_x.empty or not need.issubset(alerts_x.columns):
        return pd.DataFrame(), 0
    d = pd.DataFrame({"t": pd.to_datetime(alerts_x["_ts"], utc=True, errors="coerce"),
                      "f": pd.to_numeric(alerts_x["final_percent"], errors="coerce"),
                      "b": pd.to_numeric(alerts_x["btc_1h"], errors="coerce"),
                      "m": pd.to_numeric(alerts_x["move_share_pct"], errors="coerce")})
    d = d[d["t"] > COMBO_CUTOFF_UTC].dropna(subset=["f", "b", "m"])
    if d.empty:
        return pd.DataFrame(), 0
    ok = (d["b"] > COMBO_BTC_MIN) & (d["m"] >= COMBO_BURST_MIN)
    rows = [_win_loss_row("Passes the rule", d.loc[ok, "f"]), _win_loss_row("Does not pass", d.loc[~ok, "f"])]
    return pd.DataFrame(rows), int(len(d))


def short_by_pump(generic_rec: pd.DataFrame) -> pd.DataFrame:
    """Build 4.4.7 short test: win / loss of shorts by how big the pump was before the rollover,
    judged at 30 and 60 minutes. Outcomes are already reported from the short side."""
    s = _shadow_rows(generic_rec, "short_rollover")
    if s.empty or "pump_pct" not in s.columns:
        return pd.DataFrame()
    s = s.copy()
    s["pump_pct"] = pd.to_numeric(s["pump_pct"], errors="coerce")
    s = s.dropna(subset=["pump_pct"])
    if s.empty:
        return pd.DataFrame()
    s["Pump before rollover"] = pd.cut(s["pump_pct"], [0, 12, 20, 1000], labels=["8-12%", "12-20%", "20%+"], right=False)
    rows = []
    for tf in ("30m", "60m"):
        x = s[s["timeframe"].eq(tf)]
        for b, g in x.groupby("Pump before rollover", observed=True):
            w = int((g["pnl_percent"] >= WIN_PCT).sum())
            l = int((g["pnl_percent"] <= LOSS_PCT).sum())
            rows.append({"After": tf, "Pump before rollover": str(b), "Shorts": len(g), "Wins": w, "Losses": l,
                         "Win rate · decisive": (w / (w + l) * 100) if w + l else float("nan"),
                         "Average move %": float(g["pnl_percent"].mean()),
                         "Best point %": float(pd.to_numeric(g.get("mfe_percent"), errors="coerce").mean())})
    return pd.DataFrame(rows)


def shadow_by_horizon(generic_rec: pd.DataFrame, source: str = "btc_gate") -> pd.DataFrame:
    """Win / loss / neutral of blocked alerts at each horizon (same thresholds as real alerts)."""
    s = _shadow_rows(generic_rec, source)
    rows = []
    for tf in ("5m", "15m", "30m", "60m"):
        x = s[s["timeframe"].eq(tf)] if not s.empty else s
        if x is None or x.empty:
            continue
        w = int((x["pnl_percent"] >= WIN_PCT).sum())
        l = int((x["pnl_percent"] <= LOSS_PCT).sum())
        rows.append({"After": tf, "Blocked signals": len(x), "Wins": w, "Losses": l, "Neutral": len(x) - w - l,
                     "Win rate · decisive": (w / (w + l) * 100) if w + l else float("nan"),
                     "Average move %": float(x["pnl_percent"].mean())})
    return pd.DataFrame(rows)


def missed_movers(generic_rec: pd.DataFrame) -> pd.DataFrame:
    """Coins that rose hard (Build 4.4.5 missed_mover events) with why the scanner did or did not see them."""
    if generic_rec is None or generic_rec.empty or "event_type" not in generic_rec.columns:
        return pd.DataFrame()
    m = generic_rec[generic_rec["event_type"].eq("missed_mover")].copy()
    if m.empty:
        return m
    out = pd.DataFrame({
        "When (UTC)": m.get("timestamp", pd.Series("", index=m.index)).astype(str).str[:16].str.replace("T", " ", regex=False),
        "Coin": m["symbol"].astype(str).str.replace("USDT", "", regex=False),
        "Status": m.get("diagnostic.status", pd.Series("", index=m.index)).astype(str),
        "24h %": pd.to_numeric(m.get("diagnostic.change_24h_pct"), errors="coerce"),
        "1h %": pd.to_numeric(m.get("diagnostic.change_1h_pct"), errors="coerce"),
        "24h volume": pd.to_numeric(m.get("diagnostic.volume_24h"), errors="coerce"),
    })
    return out.sort_values("When (UTC)", ascending=False).reset_index(drop=True)


def shadow_by_signal(generic_rec: pd.DataFrame, source: str = "btc_gate") -> pd.DataFrame:
    """One row per blocked signal with its move at each horizon."""
    s = _shadow_rows(generic_rec, source)
    if s.empty:
        return pd.DataFrame()
    s = s.copy()
    key = s["alert_id"].astype(str) if "alert_id" in s.columns else (s["symbol"].astype(str) + "|" + s.get("detector", "").astype(str))
    s["_k"] = key
    out = []
    for k, g in s.groupby("_k"):
        r = {"Coin": str(g["symbol"].iloc[0]).replace("USDT", ""), "Detector": g.get("detector", pd.Series("")).iloc[0]}
        if "timestamp" in g.columns:
            r["Blocked at (UTC)"] = str(g["timestamp"].min())[:16].replace("T", " ")
        for c, lab in (("btc_1h", "BTC 1h %"), ("taker_buy_ratio", "Buyers")):
            if c in g.columns:
                r[lab] = pd.to_numeric(g[c], errors="coerce").iloc[0]
        for tf in ("5m", "15m", "30m", "60m"):
            v = g[g["timeframe"].eq(tf)]["pnl_percent"]
            r[tf] = float(v.iloc[0]) if len(v) else float("nan")
        out.append(r)
    df = pd.DataFrame(out)
    return df.sort_values("Blocked at (UTC)", ascending=False) if "Blocked at (UTC)" in df.columns else df


def gate_leaks(alerts: pd.DataFrame, min_btc: float = 0.0, exempt: float = 0.54) -> pd.DataFrame:
    """Momentum/Pullback alerts that were sent although BTC <= min and buyers <= exempt (should be none)."""
    if alerts is None or alerts.empty:
        return pd.DataFrame()
    b, t = "btc_gate.btc_1h", "btc_gate.taker_buy_ratio"
    if b not in alerts.columns or t not in alerts.columns:
        return pd.DataFrame()
    a = alerts[alerts["detector"].isin(["Momentum", "Pullback"])]
    m = (pd.to_numeric(a[b], errors="coerce") <= min_btc) & (pd.to_numeric(a[t], errors="coerce") <= exempt)
    return a[m]


def scan_gaps(snap: pd.DataFrame) -> pd.Series:
    """Seconds between two scans of the same coin (market-data snapshots)."""
    if snap is None or snap.empty or "symbol" not in snap.columns or "_ts" not in snap.columns:
        return pd.Series(dtype="float64")
    sc = stage_col(snap)
    s = snap[snap[sc].astype(str).eq(MARKET_STAGE)] if sc else snap
    g = s.sort_values("_ts").groupby("symbol")["_ts"].diff().dt.total_seconds().dropna()
    return g[(g > 0) & (g < 3600)]


def near_floor(generic_rec: pd.DataFrame) -> pd.DataFrame:
    """Coins just under the liquidity floor in the latest refresh."""
    if generic_rec is None or generic_rec.empty or "event_type" not in generic_rec.columns:
        return pd.DataFrame()
    c = "diagnostic.excluded_near_floor"
    x = generic_rec[generic_rec["event_type"].eq("liquidity_universe_refresh")]
    if x.empty or c not in x.columns:
        return pd.DataFrame()
    x = x[x[c].apply(lambda v: isinstance(v, list) and len(v) > 0)]
    if x.empty:
        return pd.DataFrame()
    last = x.sort_values("_ts").iloc[-1] if "_ts" in x.columns else x.iloc[-1]
    df = pd.DataFrame(last[c])
    if df.empty:
        return df
    df["Coin"] = df["symbol"].astype(str).str.replace("USDT", "", regex=False)
    df["24h volume (M)"] = (pd.to_numeric(df["quote_volume_24h"], errors="coerce") / 1e6).round(1)
    df["24h change %"] = pd.to_numeric(df.get("change_24h_pct"), errors="coerce").round(1)
    return df[["Coin", "24h volume (M)", "24h change %"]]
