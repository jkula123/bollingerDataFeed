#!/usr/bin/env python3
"""Outcome scorecard for existing signals (John approved 2026-12-10).

One shared point-in-time episode ledger (signal_episodes.jsonl, region
field per row — US/CN in one file so the report is one pass; the
benchmark differs by region and is stored per row). Signals: trap,
opportunity, screaming_buy, cluster_buying, capitulation, pullback
(US-only trial), est_rev_up, est_rev_down.

Capture:
- Flag-type signals (trap/opportunity/screaming/est-rev) are captured
  at dump/enrichment generation points via capture_rows(). Repeated
  presence does not create overlapping pseudo-independent rows: a
  28-calendar-day cooldown per (signal, region, ticker) — partial
  lists (watchlist vs universe vs tops) make absence unreliable, so
  cooldown, not absence, is the re-entry rule. Idempotent reruns.
- Capitulation/cluster/pullback keep their existing episode ledgers
  as the authoritative record; sync_legacy_ledgers() imports them
  idempotently (exact signal+ticker+date dedupe, no cooldown — their
  own episode semantics already dedupe). No history is reconstructed
  from current fundamentals.

Scoring: 5/20/60 trading-day forward excess return vs benchmark
(SPY US, 510300.SS CSI 300 ETF CN —
Yahoo 000300.SS index history returns 1 bar), entry close to horizon close.
Hit = excess > 0 for positive signals, excess < 0 for trap /
est_rev_down. Incomplete horizons stay pending. Report marks
n < 15 or < 5 distinct signal dates as not conclusive (clustered
dates are not independent observations; cf. TA calibration §16).
"""
import argparse
import json
import os
import statistics
import sys
import tempfile
from datetime import date, timedelta

from state_io import file_lock

BASE = os.path.dirname(os.path.abspath(__file__))
LEDGER = os.path.join(BASE, "signal_episodes.jsonl")
HORIZONS = (5, 20, 60)
COOLDOWN_DAYS = 28
BENCHMARKS = {"us": "SPY", "cn": "510300.SS"}  # CSI 300 ETF proxy:
# Yahoo 000300.SS index history is broken (1 bar, verified 2026-12-10)
NEGATIVE_SIGNALS = {"trap", "est_rev_down"}
SIGNALS = ("trap", "opportunity", "screaming_buy", "cluster_buying",
           "capitulation", "pullback", "est_rev_up", "est_rev_down")


def _num(v):
    return v if isinstance(v, (int, float)) and v == v else None


def make_episode(signal, ticker, region, signal_date, entry_close,
                 source, context=None):
    return {
        "episode_id": f"{signal}|{region}|{ticker}|{signal_date}",
        "signal": signal, "ticker": ticker, "region": region,
        "signal_date": str(signal_date)[:10],
        "entry_close": _num(entry_close),
        "benchmark": BENCHMARKS[region],
        "source": source,
        "context": context or {},
        "horizons": {str(h): {"status": "pending"} for h in HORIZONS},
    }


def load_episodes(path=LEDGER):
    rows = []
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                if line.strip():
                    rows.append(json.loads(line))
    return rows


def _write_episodes(rows, path):
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".tmp-",
                               suffix=".jsonl")
    try:
        with os.fdopen(fd, "w") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def record_episodes(candidates, path=LEDGER, cooldown=True):
    """Append new episodes under lock. Exact-id dedupe always;
    cooldown dedupe (flag signals) skips a candidate within
    COOLDOWN_DAYS of an existing episode for the same
    signal/region/ticker. Returns count added."""
    added = 0
    with file_lock(path):
        rows = load_episodes(path)
        seen = {r["episode_id"] for r in rows}
        by_key = {}
        for r in rows:
            by_key.setdefault((r["signal"], r["region"], r["ticker"]),
                              []).append(r["signal_date"])
        for cand in candidates:
            if cand["episode_id"] in seen:
                continue
            if cooldown:
                try:
                    d0 = date.fromisoformat(cand["signal_date"])
                except ValueError:
                    continue
                clash = False
                for ds in by_key.get((cand["signal"], cand["region"],
                                      cand["ticker"]), []):
                    try:
                        if abs((d0 - date.fromisoformat(ds)).days) \
                                < COOLDOWN_DAYS:
                            clash = True
                            break
                    except ValueError:
                        continue
                if clash:
                    continue
            rows.append(cand)
            seen.add(cand["episode_id"])
            by_key.setdefault((cand["signal"], cand["region"],
                               cand["ticker"]),
                              []).append(cand["signal_date"])
            added += 1
        if added:
            _write_episodes(rows, path)
    return added


def _row_context(r):
    ctx = {}
    for k in ("score", "score_na", "value_verdict", "est_rev_pct",
              "est_rev_up", "est_rev_down", "est_rev_state",
              "trap_count", "opp_count", "rsi"):
        if r.get(k) is not None:
            ctx[k] = r[k]
    return ctx


def candidates_from_rows(rows, region, signal_date, source):
    """Flag-signal episodes present in enriched dashboard rows."""
    out = []
    for r in rows or []:
        tk = r.get("ticker")
        if not tk:
            continue
        entry = _num(r.get("close")) or _num(r.get("latest")) \
            or _num(r.get("price"))
        if entry is None:
            continue
        ctx = _row_context(r)
        if r.get("trap_flag"):
            out.append(make_episode("trap", tk, region, signal_date,
                                    entry, source, ctx))
        if r.get("opp_flag"):
            out.append(make_episode("opportunity", tk, region,
                                    signal_date, entry, source, ctx))
        if r.get("undervalued") and r.get("oversold"):
            out.append(make_episode("screaming_buy", tk, region,
                                    signal_date, entry, source, ctx))
        if r.get("est_rev_state") == "up":
            out.append(make_episode("est_rev_up", tk, region,
                                    signal_date, entry, source, ctx))
        elif r.get("est_rev_state") == "down":
            out.append(make_episode("est_rev_down", tk, region,
                                    signal_date, entry, source, ctx))
    return out


def capture_rows(rows, region, signal_date, source, path=LEDGER):
    """Generation-point hook for dumps. Never breaks the dump."""
    if not signal_date:
        return 0
    try:
        return record_episodes(
            candidates_from_rows(rows, region, signal_date, source),
            path=path, cooldown=True)
    except Exception as e:
        print(f"signal_scorecard capture failed ({source}): {e}",
              file=sys.stderr)
        return 0


def _legacy_candidates(base=BASE):
    out = []
    # Capitulation: print_date is the weekly bar's Monday; the print
    # close is that week's close, so the market date is the Friday.
    for region, fn in (("us", "capitulation_ledger.jsonl"),
                       ("cn", "capitulation_ledger_cn.jsonl")):
        p = os.path.join(base, fn)
        if not os.path.exists(p):
            continue
        for line in open(p):
            if not line.strip():
                continue
            r = json.loads(line)
            try:
                d = date.fromisoformat(r["print_date"]) \
                    + timedelta(days=4)
            except (KeyError, ValueError):
                continue
            ctx = {k: r[k] for k in ("print_week", "vol_ratio", "rsi",
                                     "confirmation")
                   if r.get(k) is not None}
            ctx["print_week"] = r.get("print_date")
            out.append(make_episode(
                "capitulation", r["ticker"], region, d.isoformat(),
                r.get("print_close"), fn, ctx))
    for region, fn in (("us", "cluster_ledger.jsonl"),
                       ("cn", "cluster_ledger_cn.jsonl")):
        p = os.path.join(base, fn)
        if not os.path.exists(p):
            continue
        for line in open(p):
            if not line.strip():
                continue
            r = json.loads(line)
            ctx = {k: r[k] for k in ("buyers", "total_value",
                                     "first_buy", "last_buy")
                   if r.get(k) is not None}
            out.append(make_episode(
                "cluster_buying", r["ticker"], region,
                r.get("completion_date"), r.get("entry_close"), fn, ctx))
    p = os.path.join(base, "pullback_ledger.jsonl")
    if os.path.exists(p):
        for line in open(p):
            if not line.strip():
                continue
            r = json.loads(line)
            ctx = {k: r[k] for k in ("ignition_week", "run_age_wks",
                                     "dist_ema10_pct", "dd_pct", "rsi")
                   if r.get(k) is not None}
            out.append(make_episode(
                "pullback", r["ticker"], "us", r.get("entry_date"),
                r.get("entry_close"), "pullback_ledger.jsonl", ctx))
    return [c for c in out if c["signal_date"] and c["entry_close"]]


def sync_legacy_ledgers(path=LEDGER, base=BASE):
    """Idempotent import of capitulation/cluster/pullback ledgers."""
    try:
        return record_episodes(_legacy_candidates(base), path=path,
                               cooldown=False)
    except Exception as e:
        print(f"signal_scorecard legacy sync failed: {e}",
              file=sys.stderr)
        return 0


# ---------------------------------------------------------------- scoring
def _idx_on_or_before(dates, target):
    idx = None
    for i, d in enumerate(dates):
        if d <= target:
            idx = i
        else:
            break
    return idx


def score_episode(ep, series):
    """series: {ticker: [(date_iso, close), ...] sorted}. Mutates
    ep['horizons']; returns True if anything changed. No lookahead:
    a horizon scores only when that many trading bars exist after
    the entry bar."""
    changed = False
    bars = series.get(ep["ticker"]) or []
    bench = series.get(ep["benchmark"]) or []
    if not bars or not bench or not ep.get("entry_close"):
        return False
    dates = [d for d, _ in bars]
    idx = _idx_on_or_before(dates, ep["signal_date"])
    if idx is None:
        return False
    bench_dates = [d for d, _ in bench]
    b0i = _idx_on_or_before(bench_dates, dates[idx])
    if b0i is None:
        return False
    b0 = bench[b0i][1]
    for h in HORIZONS:
        slot = ep["horizons"].setdefault(str(h), {"status": "pending"})
        if slot.get("status") == "scored":
            continue
        if idx + h >= len(bars):
            continue
        hdate, hclose = bars[idx + h]
        b1i = _idx_on_or_before(bench_dates, hdate)
        if b1i is None or not b0 or not bench[b1i][1]:
            continue
        stock_ret = (hclose / ep["entry_close"] - 1) * 100
        bench_ret = (bench[b1i][1] / b0 - 1) * 100
        excess = stock_ret - bench_ret
        hit = excess < 0 if ep["signal"] in NEGATIVE_SIGNALS \
            else excess > 0
        slot.update({"status": "scored", "horizon_date": hdate,
                     "stock_ret_pct": round(stock_ret, 2),
                     "bench_ret_pct": round(bench_ret, 2),
                     "excess_pct": round(excess, 2),
                     "hit": bool(hit)})
        changed = True
    return changed


def fetch_series(tickers):
    """Daily closes via history_cache (2y). {ticker: [(date, close)]}"""
    from history_cache import cached_download
    tickers = sorted(set(tickers))
    out = {}
    for i in range(0, len(tickers), 100):
        chunk = tickers[i:i + 100]
        data = cached_download(chunk, period="2y", interval="1d")
        if data is None or getattr(data, "empty", True):
            continue
        for tk in chunk:
            try:
                if len(chunk) == 1:
                    closes = data["Close"]
                else:
                    closes = data["Close"][tk]
            except Exception:
                continue
            bars = []
            for ts, v in closes.items():
                fv = _num(float(v)) if v == v else None
                if fv:
                    bars.append((ts.date().isoformat(), fv))
            if bars:
                out[tk] = bars
    return out


def score_all(path=LEDGER, series=None):
    with file_lock(path):
        rows = load_episodes(path)
        if series is None:
            need = [r["ticker"] for r in rows] + \
                   [r["benchmark"] for r in rows]
            series = fetch_series(need)
        changed = False
        for ep in rows:
            if score_episode(ep, series):
                changed = True
        if changed:
            _write_episodes(rows, path)
    return rows


def summarize(rows):
    """Per signal x region x horizon stats."""
    out = []
    for signal in SIGNALS:
        for region in ("us", "cn"):
            eps = [r for r in rows if r["signal"] == signal
                   and r["region"] == region]
            if not eps:
                continue
            for h in HORIZONS:
                scored = [r for r in eps
                          if r["horizons"].get(str(h), {})
                          .get("status") == "scored"]
                excess = [r["horizons"][str(h)]["excess_pct"]
                          for r in scored]
                dates = {r["signal_date"] for r in scored}
                out.append({
                    "signal": signal, "region": region, "horizon": h,
                    "episodes": len(eps), "n_matured": len(scored),
                    "distinct_dates": len(dates),
                    "hit_rate": (round(sum(
                        1 for r in scored
                        if r["horizons"][str(h)]["hit"])
                        / len(scored) * 100, 1) if scored else None),
                    "mean_excess_pct": (round(statistics.mean(excess), 2)
                                        if excess else None),
                    "median_excess_pct": (
                        round(statistics.median(excess), 2)
                        if excess else None),
                    "conclusive": len(scored) >= 15 and len(dates) >= 5,
                })
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--json", action="store_true",
                   help="machine-readable summary")
    p.add_argument("--no-download", action="store_true",
                   help="report from stored horizons only")
    args = p.parse_args(argv)
    added = sync_legacy_ledgers()
    rows = load_episodes() if args.no_download else score_all()
    summary = summarize(rows)
    if args.json:
        print(json.dumps({"legacy_synced": added,
                          "episodes": len(rows), "summary": summary},
                         indent=1))
        return 0
    print(f"Signal scorecard: {len(rows)} episodes "
          f"({added} legacy synced this run)")
    print(f"{'signal':<16}{'reg':<4}{'hor':>4}{'eps':>5}{'n':>4}"
          f"{'dates':>6}{'hit%':>7}{'meanEx':>8}{'medEx':>8}  verdict")
    for s in summary:
        verdict = "conclusive" if s["conclusive"] \
            else "not conclusive (small n / few dates)"
        fmt = lambda v: "-" if v is None else f"{v:.1f}"
        print(f"{s['signal']:<16}{s['region']:<4}{s['horizon']:>4}"
              f"{s['episodes']:>5}{s['n_matured']:>4}"
              f"{s['distinct_dates']:>6}{fmt(s['hit_rate']):>7}"
              f"{fmt(s['mean_excess_pct']):>8}"
              f"{fmt(s['median_excess_pct']):>8}  {verdict}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
