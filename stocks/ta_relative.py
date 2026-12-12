#!/usr/bin/env python3
"""Benchmark-relative TA call scoring (John approved 2026-12-10).

Reports/calibration only: no vote, gate, trader-flag or chat-headline
change. Absolute accuracy remains primary.

For each matured TA call, excess return is the stock's existing
5-trading-day move minus the benchmark return over the exact same
entry/exit bar dates used by absolute scoring. Benchmarks: SPY
primary and QQQ secondary (US), 510300.SS CSI 300 ETF (CN; Yahoo
000300.SS index history is broken, as in signal_scorecard.py).

Relative hit: Up if excess > 0, Down if excess < 0, Sideways if
|excess| <= the call's stored ATR-scaled score_band_pct (the same
band absolute scoring uses; legacy fallback 1%). The primary
benchmark's own calls are stored but excluded from summaries
(SPY vs SPY is identically zero and would contaminate the read).

Regime at call time is derived point-in-time from the edition's
regime pair (SPY/QQQ US, 000001.SS/399001.SZ CN) using the same
EMA50 price/slope rule as ta_watchlist.market_regime_state, sliced
to the entry bar — no lookahead. Both Up -> Up, both Down -> Down,
otherwise Mixed; incomplete pair -> None.
"""
import json
import os
import statistics
import sys
import tempfile

from state_io import file_lock

BASE = os.path.dirname(os.path.abspath(__file__))
PRIMARY = {"us": "SPY", "cn": "510300.SS"}
SECONDARY = {"us": "QQQ", "cn": None}
REGIME_PAIR = {"us": ("SPY", "QQQ"),
               "cn": ("000001.SS", "399001.SZ")}
MIN_CONCLUSIVE_N = 15
MIN_CONCLUSIVE_DATES = 5


def _num(v):
    return v if isinstance(v, (int, float)) and v == v else None


def relative_hit(call, excess, band):
    if excess is None:
        return None
    if call == "Up":
        return excess > 0
    if call == "Down":
        return excess < 0
    if call == "Sideways":
        b = band if _num(band) and band > 0 else 1.0
        return abs(excess) <= b
    return None


def _idx_on_or_before(dates, target):
    idx = None
    for i, d in enumerate(dates):
        if d <= target:
            idx = i
        else:
            break
    return idx


def _window(series, as_of, horizon=5):
    """(entry_date, exit_date, return_pct) matching absolute
    scoring: entry bar on/just before as_of, exit horizon trading
    bars later. None until matured / data missing."""
    if not series:
        return None
    dates = [d for d, _ in series]
    idx = _idx_on_or_before(dates, as_of)
    if idx is None or idx + horizon >= len(series):
        return None
    entry_date, p0 = series[idx]
    exit_date, p1 = series[idx + horizon]
    if not p0:
        return None
    return entry_date, exit_date, (p1 / p0 - 1.0) * 100.0


def _exact_return(series, entry_date, exit_date):
    """Benchmark return between exact bar dates; None if either
    bar is missing (no stale-bar substitution)."""
    if not series:
        return None
    closes = dict(series)
    p0, p1 = closes.get(entry_date), closes.get(exit_date)
    if not p0 or p1 is None:
        return None
    return (p1 / p0 - 1.0) * 100.0


def _ema_last(values, span=50):
    alpha = 2.0 / (span + 1)
    ema = values[0]
    for v in values[1:]:
        ema = alpha * v + (1 - alpha) * ema
    return ema


def regime_state_at(series, entry_date):
    """market_regime_state rule sliced to entry_date inclusive."""
    closes = [c for d, c in (series or []) if d <= entry_date]
    if len(closes) < 60:
        return None
    cur = _ema_last(closes)
    prev = _ema_last(closes[:-5])
    price = closes[-1]
    legs = (1 if price > cur else -1) + \
        (1 if cur > prev else (-1 if cur < prev else 0))
    if legs >= 2:
        return "Up"
    if legs <= -2:
        return "Down"
    return "Mixed"


def _pair_regime(series_by_ticker, pair, entry_date):
    states = [regime_state_at(series_by_ticker.get(tk), entry_date)
              for tk in pair]
    if any(s is None for s in states):
        return None
    if all(s == "Up" for s in states):
        return "Up"
    if all(s == "Down" for s in states):
        return "Down"
    return "Mixed"


def score_relative_calls(rows, series_by_ticker, region):
    """Fill rel_* fields on matured rows. series_by_ticker:
    {ticker: [(date_iso, close), ...]}. Mutates rows; returns True
    if anything changed. Benchmark failure -> explicit nulls (and
    no rel_scored flag, so a later run retries)."""
    primary = PRIMARY[region]
    secondary = SECONDARY[region]
    changed = False
    for row in rows:
        if not row.get("scored"):
            continue
        if row.get("rel_excess_pct") is not None:
            continue
        win = _window(series_by_ticker.get(row["ticker"]),
                      row["as_of"])
        fields = {"rel_benchmark": primary,
                  "rel_entry_date": None, "rel_exit_date": None,
                  "rel_bench_ret_pct": None, "rel_excess_pct": None,
                  "rel_correct": None, "rel_regime": None}
        if secondary:
            fields.update({"rel2_benchmark": secondary,
                           "rel2_bench_ret_pct": None,
                           "rel2_excess_pct": None,
                           "rel2_correct": None})
        if win is not None:
            entry_date, exit_date, stock_ret = win
            # Prefer the stored absolute move so relative and
            # absolute scoring share the identical stock leg.
            stock_ret = _num(row.get("move_5d_pct"))
            if stock_ret is None:
                stock_ret = win[2]
            fields["rel_entry_date"] = entry_date
            fields["rel_exit_date"] = exit_date
            fields["rel_regime"] = _pair_regime(
                series_by_ticker, REGIME_PAIR[region], entry_date)
            bench_ret = _exact_return(
                series_by_ticker.get(primary), entry_date, exit_date)
            if bench_ret is not None:
                excess = stock_ret - bench_ret
                fields["rel_bench_ret_pct"] = round(bench_ret, 2)
                fields["rel_excess_pct"] = round(excess, 2)
                fields["rel_correct"] = bool(relative_hit(
                    row["call"], excess, row.get("score_band_pct")))
            if secondary:
                bench2 = _exact_return(
                    series_by_ticker.get(secondary),
                    entry_date, exit_date)
                if bench2 is not None:
                    excess2 = stock_ret - bench2
                    fields["rel2_bench_ret_pct"] = round(bench2, 2)
                    fields["rel2_excess_pct"] = round(excess2, 2)
                    fields["rel2_correct"] = bool(relative_hit(
                        row["call"], excess2,
                        row.get("score_band_pct")))
        for k, v in fields.items():
            if k not in row or row[k] != v:
                row[k] = v
                changed = True
    return changed


def _stats(rows, excess_key, correct_key):
    excess = [r[excess_key] for r in rows]
    dates = {r.get("date") or r.get("as_of") for r in rows}
    hits = sum(1 for r in rows if r.get(correct_key))
    return {
        "n": len(rows), "distinct_dates": len(dates), "hits": hits,
        "hit_pct": round(hits / len(rows) * 100.0, 1) if rows else None,
        "mean_excess_pct": (round(statistics.mean(excess), 2)
                            if excess else None),
        "median_excess_pct": (round(statistics.median(excess), 2)
                              if excess else None),
        "conclusive": len(rows) >= MIN_CONCLUSIVE_N
        and len(dates) >= MIN_CONCLUSIVE_DATES,
    }


def _summarize(rows, excess_key, correct_key, bench_key):
    eligible = [r for r in rows if r.get("scored")
                and r.get(excess_key) is not None
                and r.get("ticker") != r.get(bench_key)]
    if not eligible:
        return None
    out = {"benchmark": eligible[0].get(bench_key),
           "overall": _stats(eligible, excess_key, correct_key),
           "by_call": {}, "by_regime": {}}
    for call in ("Up", "Down", "Sideways"):
        sub = [r for r in eligible if r.get("call") == call]
        if sub:
            out["by_call"][call] = _stats(sub, excess_key, correct_key)
    for regime in ("Up", "Down", "Mixed"):
        sub = [r for r in eligible if r.get("rel_regime") == regime]
        if sub:
            out["by_regime"][regime] = _stats(
                sub, excess_key, correct_key)
    return out


def relative_summary(rows):
    """Primary + secondary benchmark-relative summaries, or None."""
    primary = _summarize(rows, "rel_excess_pct", "rel_correct",
                         "rel_benchmark")
    if primary is None:
        return None
    secondary = _summarize(rows, "rel2_excess_pct", "rel2_correct",
                           "rel2_benchmark")
    if secondary:
        primary["secondary"] = secondary
    return primary


def _fmt_cell(label, s):
    verdict = "" if s["conclusive"] else " (not conclusive)"
    return (f"{label} {s['hits']}/{s['n']} = {s['hit_pct']}% "
            f"over {s['distinct_dates']} date(s), "
            f"mean excess {s['mean_excess_pct']:+.2f}%, "
            f"median {s['median_excess_pct']:+.2f}%{verdict}")


def format_relative_lines(summary):
    """Report lines (reports only; never the chat headline)."""
    if not summary:
        return []
    lines = [f"Benchmark-relative vs {summary['benchmark']} "
             f"(reports only): "
             + _fmt_cell("overall", summary["overall"])]
    if summary["by_call"]:
        lines.append("By call: " + " · ".join(
            _fmt_cell(call, s)
            for call, s in summary["by_call"].items()))
    if summary["by_regime"]:
        lines.append("By regime at call: " + " · ".join(
            _fmt_cell(regime, s)
            for regime, s in summary["by_regime"].items()))
    sec = summary.get("secondary")
    if sec:
        lines.append(f"Benchmark-relative vs {sec['benchmark']} "
                     f"(secondary): "
                     + _fmt_cell("overall", sec["overall"]))
        if sec["by_call"]:
            lines.append("By call: " + " · ".join(
                _fmt_cell(call, s)
                for call, s in sec["by_call"].items()))
    return lines


# ---------------------------------------------------------------- backfill
def _load_rows(path):
    rows = []
    if os.path.exists(path):
        with open(path) as f:
            rows = [json.loads(l) for l in f if l.strip()]
    return rows


def _write_rows(rows, path):
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".tmp-",
                               suffix=".jsonl")
    try:
        with os.fdopen(fd, "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def backfill(region, path=None, series=None):
    """Compute rel_* for existing matured rows from price history.
    Legitimate recomputation from market prices; idempotent."""
    path = path or os.path.join(
        BASE, "ta_calls.jsonl" if region == "us"
        else "ta_calls_cn.jsonl")
    with file_lock(path):
        rows = _load_rows(path)
        if series is None:
            from signal_scorecard import fetch_series
            need = {r["ticker"] for r in rows}
            need.add(PRIMARY[region])
            if SECONDARY[region]:
                need.add(SECONDARY[region])
            need.update(REGIME_PAIR[region])
            series = fetch_series(sorted(need))
        changed = score_relative_calls(rows, series, region)
        if changed:
            _write_rows(rows, path)
    return rows


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    regions = argv or ["us", "cn"]
    for region in regions:
        rows = backfill(region)
        matured = [r for r in rows if r.get("scored")]
        abs_hits = sum(1 for r in matured if r.get("correct"))
        print(f"{region}: absolute {abs_hits}/{len(matured)} = "
              f"{abs_hits / len(matured) * 100:.1f}%"
              if matured else f"{region}: no matured calls")
        for line in format_relative_lines(relative_summary(rows)):
            print(f"  {line}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
