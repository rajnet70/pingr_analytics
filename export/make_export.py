"""Download the Pingr R2 archive through the read-only Worker and write plain data files.

Output (all gzip CSV/JSON, one folder):
  alerts.csv.gz      every alert_record, flattened
  outcomes.csv.gz    every alert_outcome, flattened
  events.csv.gz      other kept events (liquidity refresh, momentum, pending signals, ...)
  snapshots.csv.gz   signal_quality_snapshot rows (both stages)
  counts.json        event counts, skip/rejection reasons, per-file time ranges, meta
Uses the same reader as the dashboard (pingr_data), so numbers match.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

sys.path.insert(0, os.environ.get("PINGR_DATA_DIR", str(Path(__file__).resolve().parent.parent)))
import pingr_data as pdata  # noqa: E402

WORKER = os.environ.get("WORKER_URL", "https://binance-discord-alert.alisraja.workers.dev").rstrip("/")


def get(url, **kw):
    last = None
    for attempt in range(4):
        try:
            r = requests.get(url, timeout=(15, 180), **kw)
            r.raise_for_status()
            return r
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"GET {url} failed: {last}")


def list_index():
    objs, cursor, seen = [], None, set()
    while True:
        r = get(f"{WORKER}/dashboard/index", params={"cursor": cursor} if cursor else {})
        p = r.json()
        if not p.get("ok", False):
            raise RuntimeError(f"index error: {p}")
        objs.extend(p.get("objects", []))
        cursor = p.get("cursor")
        if not cursor:
            return objs, p.get("last_run")
        if cursor in seen:
            raise RuntimeError("repeated cursor")
        seen.add(cursor)


def read_file(item):
    r = get(f"{WORKER}/dashboard/file", params={"key": item["key"]})
    lines = r.content.splitlines()
    return pdata.summarize_lines(lines, name=item["key"].rsplit("/", 1)[-1], key=item["key"], size=item["size"])


def flat_rows(records):
    rows = []
    for day, rec in records:
        row = {}
        pdata._flatten("", rec, row)
        # lists are skipped by the dashboard reader; keep them here as JSON text
        for pre, d in (("", rec), ("diagnostic.", rec.get("diagnostic") if isinstance(rec.get("diagnostic"), dict) else {})):
            for k, v in d.items():
                if isinstance(v, (list, tuple)) and k not in ("candle_ids", "candles"):
                    row[pre + k] = json.dumps(v)[:4000]
        t = None
        for k in ("timestamp", "alert_time", "evaluated_at", "time", "ts"):
            if rec.get(k):
                t = pd.to_datetime(rec[k], errors="coerce", utc=True)
                if pd.notna(t):
                    break
        row["_ts"] = t
        row["_day"] = day
        rows.append(row)
    return pd.DataFrame(rows)


def write_csv(df, path):
    if df is None or df.empty:
        df = pd.DataFrame()
    for c in df.columns:
        if str(df[c].dtype) == "category":
            df[c] = df[c].astype(object)
    df.to_csv(path, index=False, compression="gzip")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    objects, last_run = list_index()
    items = pdata.build_items(objects)
    print(f"index: {len(objects)} objects, {len(items)} archives after the start date", flush=True)
    with ThreadPoolExecutor(max_workers=4) as ex:
        summaries = list(ex.map(read_file, items))
    scope = pdata.build_scope(summaries, None)

    recs = scope["records"]
    by_type = {}
    for r in recs:
        by_type.setdefault(str(r.get("event_type") or r.get("type") or "unknown"), []).append(r)
    day_of = lambda r: pdata.pkt_day(pd.to_datetime(r.get("timestamp") or r.get("alert_time") or r.get("evaluated_at"), errors="coerce", utc=True).to_pydatetime()) if pd.notna(pd.to_datetime(r.get("timestamp") or r.get("alert_time") or r.get("evaluated_at"), errors="coerce", utc=True)) else ""
    pair = lambda lst: [(day_of(r), r) for r in lst]
    write_csv(flat_rows(pair(by_type.get("alert_record", []))), out / "alerts.csv.gz")
    write_csv(flat_rows(pair(by_type.get("alert_outcome", []))), out / "outcomes.csv.gz")
    other = [r for t, lst in by_type.items() if t not in ("alert_record", "alert_outcome") for r in lst]
    write_csv(flat_rows(pair(other)), out / "events.csv.gz")
    write_csv(scope["snapshots"], out / "snapshots.csv.gz")

    meta = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "worker_last_run": last_run,
        "archives": len(items),
        "lines": scope["lines"], "bad_lines": scope["bad"], "duplicates": scope["duplicates"],
        "alerts": len(by_type.get("alert_record", [])), "outcomes": len(by_type.get("alert_outcome", [])),
        "snapshots": int(len(scope["snapshots"])),
        "event_counts": [[d, t, c] for (d, t), c in sorted(scope["event_counts"].items())],
        "reason_counts": [[d, e, s, r, c] for (d, e, s, r), c in sorted(scope["reason_counts"].items())],
        "files": [{"key": s["key"], "size": s["size"], "lines": s["lines"],
                   "first": s["first"].isoformat() if s["first"] else None,
                   "last": s["last"].isoformat() if s["last"] else None} for s in summaries],
    }
    (out / "counts.json").write_text(json.dumps(meta, indent=1))
    print("done:", {k: meta[k] for k in ("archives", "alerts", "outcomes", "snapshots")}, flush=True)


if __name__ == "__main__":
    main()
