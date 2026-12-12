#!/usr/bin/env python3
"""Sector relative strength (John, 2026-12-10).

Annotation + ledger label only; never a vote or gate. Mirrors the
existing 3-month RS read: stock return minus benchmark return over
63 trading bars, and whether the stock/benchmark RS line is above
its 50-trading-day (10-week) average.

US sectors (Yahoo/GICS names) map to SPDR sector ETFs. CN is an
explicit documented gap for now: Yahoo history for CSI sector
indices (000933.SS etc.) returns zero/one bar, like 000300.SS, and
the available A-share sector ETFs are narrow subsectors (semis,
banks, pharma) rather than honest broad-sector benchmarks for the
existing English sector field. CN records therefore carry null
sector_rs_pct/sector_rs_rising/sector_benchmark rather than a
fabricated mapping.
"""
import json
import os
import tempfile

BASE = os.path.dirname(os.path.abspath(__file__))

US_SECTOR_BENCHMARKS = {
    "Technology": "XLK",
    "Information Technology": "XLK",
    "Financial Services": "XLF",
    "Financials": "XLF",
    "Healthcare": "XLV",
    "Health Care": "XLV",
    "Consumer Cyclical": "XLY",
    "Consumer Discretionary": "XLY",
    "Consumer Defensive": "XLP",
    "Consumer Staples": "XLP",
    "Energy": "XLE",
    "Industrials": "XLI",
    "Basic Materials": "XLB",
    "Materials": "XLB",
    "Utilities": "XLU",
    "Real Estate": "XLRE",
    "Communication Services": "XLC",
}

FIELDS = ("sector_rs_pct", "sector_rs_rising", "sector_benchmark")


def benchmark_for_sector(sector, region="us"):
    if region != "us" or not sector:
        return None
    return US_SECTOR_BENCHMARKS.get(str(sector).strip())


def _series_map(series):
    """Accept pandas Series/DataFrame or [(date, close)] -> dict."""
    if series is None:
        return {}
    if hasattr(series, "columns"):  # DataFrame
        if "Close" not in series:
            return {}
        series = series["Close"]
    out = {}
    if hasattr(series, "items"):
        items = series.items()
    else:
        items = series
    for key, value in items:
        try:
            close = float(value)
        except (TypeError, ValueError):
            continue
        if close != close or close <= 0:
            continue
        day = key.date().isoformat() if hasattr(key, "date") else str(key)[:10]
        out[day] = close
    return out


def compute_sector_rs(stock_series, bench_series, as_of=None):
    """Return (sector_rs_pct, sector_rs_rising) or (None, None).

    Exact common trading dates only, truncated at as_of when given
    (no lookahead / no stale-bar substitution). Needs 64 common bars:
    entry is 63 trading bars before the last bar.
    """
    stock = _series_map(stock_series)
    bench = _series_map(bench_series)
    dates = sorted(set(stock) & set(bench))
    if as_of:
        dates = [d for d in dates if d <= str(as_of)[:10]]
    if len(dates) < 64:
        return None, None
    dates = dates[-max(64, 50):]
    stock_ret = stock[dates[-1]] / stock[dates[-64]] - 1.0
    bench_ret = bench[dates[-1]] / bench[dates[-64]] - 1.0
    ratios = [stock[d] / bench[d] for d in dates[-50:]]
    rising = ratios[-1] > sum(ratios) / len(ratios)
    return round((stock_ret - bench_ret) * 100.0, 1), bool(rising)


def attach_sector_rs(record, row, stock_series=None, bench_series=None,
                     region="us"):
    """Stamp the exact frontend contract fields on a TA record."""
    row = row or {}
    benchmark = benchmark_for_sector(row.get("sector"), region=region)
    record["sector_benchmark"] = benchmark
    if benchmark is None or stock_series is None or bench_series is None:
        record["sector_rs_pct"] = None
        record["sector_rs_rising"] = None
        return record
    pct, rising = compute_sector_rs(
        stock_series, bench_series, as_of=record.get("as_of"))
    record["sector_rs_pct"] = pct
    record["sector_rs_rising"] = rising
    return record


def state_of(pct, rising):
    """Leader/laggard split label, mirroring rs_state thresholds."""
    if pct is None or rising is None:
        return None
    if pct > 0 and rising:
        return "leader"
    if pct <= -10 and not rising:
        return "laggard"
    return "neutral"


def _atomic_write(path, text):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _load_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def _dashboard_rows(base):
    """Preferred dashboard row per ticker, watchlist first."""
    sources = [
        "dashboard_data_watchlist.json", "dashboard_data.json",
        "dashboard_data_tops.json", "dashboard_data_monthly.json",
        "dashboard_data_monthly_tops.json", "dashboard_data_squeeze.json",
        "dashboard_data_capitulation.json", "dashboard_data_pullback.json",
        "dashboard_data_cluster.json",
        "dashboard_data_cn_watchlist.json", "dashboard_data_cn.json",
        "dashboard_data_cn_tops.json", "dashboard_data_cn_monthly.json",
        "dashboard_data_cn_monthly_tops.json",
        "dashboard_data_cn_squeeze.json",
        "dashboard_data_cn_capitulation.json",
        "dashboard_data_cn_cluster.json",
    ]
    rows = {}
    for name in sources:
        data = _load_json(os.path.join(base, name), {}) or {}
        for value in data.values():
            if isinstance(value, list):
                for row in value:
                    if isinstance(row, dict) and row.get("ticker"):
                        rows.setdefault(row["ticker"], row)
    return rows


def backfill_records(records, rows, series_by_ticker, region="us"):
    filled = null = 0
    for rec in records:
        tk = rec.get("ticker")
        row = rows.get(tk) or {}
        benchmark = benchmark_for_sector(row.get("sector"), region=region)
        attach_sector_rs(rec, row, series_by_ticker.get(tk),
                         series_by_ticker.get(benchmark), region=region)
        filled += rec.get("sector_rs_pct") is not None
        null += rec.get("sector_rs_pct") is None
    return {"records": len(records), "filled": filled, "null": null}


def backfill_all(base=BASE, series_by_ticker=None):
    """Backfill ledgers + current latest/feed/card records.

    Sector comes from current dashboard rows (the only stored sector
    source); price history is truncated at each record/row as_of.
    CN rows remain explicit nulls (documented benchmark gap).
    """
    rows = _dashboard_rows(base)
    if series_by_ticker is None:
        from signal_scorecard import fetch_series
        tickers = set(rows) | set(US_SECTOR_BENCHMARKS.values())
        # Ledger tickers may have left current dashboard dumps.
        for name in ("ta_calls.jsonl", "ta_calls_cn.jsonl"):
            path = os.path.join(base, name)
            if os.path.exists(path):
                for line in open(path):
                    if line.strip():
                        tickers.add(json.loads(line).get("ticker"))
        series_by_ticker = fetch_series(
            [t for t in tickers if t])
    out = {}
    for name, region in (("ta_calls.jsonl", "us"),
                         ("ta_calls_cn.jsonl", "cn")):
        path = os.path.join(base, name)
        if not os.path.exists(path):
            out[name] = {"records": 0, "filled": 0, "null": 0}
            continue
        ledger = [json.loads(l) for l in open(path) if l.strip()]
        out[name] = backfill_records(ledger, rows, series_by_ticker,
                                     region=region)
        _atomic_write(path, "".join(
            json.dumps(r, ensure_ascii=False,
                       separators=(",", ":")) + "\n" for r in ledger))
    for name, kind, region in (
            ("ta_latest.json", "latest", "us"),
            ("ta_latest_cn.json", "latest", "cn"),
            ("ta_feed.json", "feed", "us"),
            ("ta_feed_cn.json", "feed", "cn"),
            ("dashboard_data_ta_cards.json", "cards", "us"),
            ("dashboard_data_cn_ta_cards.json", "cards", "cn")):
        path = os.path.join(base, name)
        data = _load_json(path)
        if data is None:
            out[name] = {"records": 0, "filled": 0, "null": 0}
            continue
        if kind == "feed":
            records = []
            for edition in data.get("editions") or []:
                for rec in edition.get("stocks") or []:
                    if not rec.get("as_of"):
                        rec["as_of"] = edition.get("as_of")
                    records.append(rec)
        else:
            records = list((data.get("stocks") or {}).values())
        out[name] = backfill_records(records, rows, series_by_ticker,
                                     region=region)
        _atomic_write(path, json.dumps(data, ensure_ascii=False,
                                       separators=(",", ":")))
    return out


if __name__ == "__main__":
    print(json.dumps(backfill_all(), indent=1, sort_keys=True))
