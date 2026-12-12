#!/usr/bin/env python3
"""CHoCH reversal-accuracy study (John, 2026-12-11): when a
change-of-character break fires on the watchlist, how often does
price actually reverse in the break direction?

Study only — no production changes. Event detection reuses the
production BOS/CHoCH logic (ta_watchlist._bos, spec §10) generalized
from "most recent event" to "every event": fractal 5/5 pivots
(pivot_points), a pivot at bar p confirms at p+5, the break bar must
be strictly later (i > p+5), each level breaks at most once (first
close through it), kind from structure in place before the break bar
(pivots with p+5 < i): BOS with prior structure, CHoCH against it,
plain "break" when prior structure is mixed/undeterminable.
Volume-confirmed = break-bar volume vs prior 20 bars >= 1.2x
(pa_candle_vol_min), same gate as production. Parity check: for every
ticker/timeframe, production _bos on the full frame must equal the
most recent enumerated event when it is inside the production
lookback (daily 60 / weekly 52 bars), else None.

Universe: US watchlist 39 + SPY/QQQ; CN watchlist 13 reported
separately (never pooled). Daily 5y, weekly 10y via
history_cache.cached_download, auto_adjust=False (same as
production; Close is split-adjusted, not dividend-adjusted).
In-progress final weekly bar dropped (week not ended by the last
daily bar). Events require break bar index >= 25 (production frame
minimum) — in practice structure classification needs more.

Dedupe: production rule is one event per level, but several nearby
pivot levels often break on the same bar or within a few bars while
prior structure has not yet updated, producing clustered near-duplicate
events with overlapping forward windows. Primary sample therefore
collapses same ticker/tf/kind/dir events: same-bar events keep the
most extreme level broken (highest for up, lowest for down), then a
cooldown keeps only the first event per 10 daily bars / 4 weekly bars
per ticker/tf/kind/dir. Raw (same-bar-collapsed, no cooldown) counts
and headline rates are reported alongside as sensitivity.

Accuracy:
 1. Directional (headline): forward return in break direction > 0
    at 5/20 trading days (daily) or 1/4 weeks (weekly), absolute and
    excess vs SPY (US) / 510300.SS (CN), entry = break-bar close.
 2. Structural confirmation: first bar after the event where swing
    structure (pivots confirmed by that bar) prints in the break
    direction, racing a close back through the broken level
    (reclaim = invalidation); horizon 60 daily / 26 weekly bars,
    else unresolved/censored. (Racing an opposite CHoCH would be
    tautological: an opposite CHoCH requires structure to have
    already flipped into the break direction, so confirmation
    would win by construction.) BOS confirmation is n/a —
    structure is already aligned at the break.
 3. Failure: close back through the broken level within 5 daily /
    2 weekly bars.
BOS events run through identical scoring as control. Base rate =
all eligible bars' forward-direction hit rate.
Regime: benchmark close vs its weekly EMA50 (weekly events: event
bar; daily events: last completed week before the event).

Caveats: today's watchlist applied to history (survivorship /
constituent bias — names that died or were removed are absent);
events cluster on shared market dates, so n overstates independent
evidence; overlapping forward windows remain even after cooldown.
"""
import json
import os
import sys
from collections import defaultdict

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import ta_watchlist as tw
from history_cache import cached_download

HORIZONS = {"daily": (5, 20), "weekly": (1, 4)}
COOLDOWN = {"daily": 10, "weekly": 4}
FAIL_BARS = {"daily": 5, "weekly": 2}
CONFIRM_HORIZON = {"daily": 60, "weekly": 26}
MIN_BAR = 25


def fetch(tickers, period, interval):
    frames = {}
    for i in range(0, len(tickers), 40):
        chunk = tickers[i:i + 40]
        data = cached_download(chunk, period=period, interval=interval)
        if data is None or len(data) == 0:
            continue
        for sym in chunk:
            try:
                df = (data.xs(sym, axis=1, level=1)
                      if isinstance(data.columns, pd.MultiIndex) else data)
            except KeyError:
                continue
            df = tw.clean(df.copy())
            if df is not None and len(df):
                df = df.loc[:, ~df.columns.duplicated()]
                # tz-naive dates for alignment
                df.index = pd.DatetimeIndex(df.index).tz_localize(None)
                frames[sym] = df
    return frames


def enumerate_events(df, tf):
    """All BOS/CHoCH/break events, production _bos logic per level."""
    ph, pl = tw.pivot_points(df)
    n = len(df)
    close = df["Close"].to_numpy(dtype=float)
    vol = (df["Volume"].to_numpy(dtype=float)
           if "Volume" in df else None)
    raw = []
    for pivots, direction in ((ph, "up"), (pl, "down")):
        for p, level in pivots:
            for i in range(p + 6, n):
                if (close[i] > level if direction == "up"
                        else close[i] < level):
                    raw.append((i, direction, float(level)))
                    break
    events = []
    for i, direction, level in raw:
        if i < MIN_BAR:
            continue
        prior = tw._structure_class(
            [(p, v) for p, v in ph if p + 5 < i],
            [(p, v) for p, v in pl if p + 5 < i])
        if prior == "HH/HL":
            kind = "bos" if direction == "up" else "choch"
        elif prior == "LH/LL":
            kind = "bos" if direction == "down" else "choch"
        else:
            kind = "break"
        vol_conf = False
        if vol is not None and i >= 20:
            avg = vol[i - 20:i].mean()
            vol_conf = bool(avg and avg > 0 and vol[i] / avg
                            >= tw.CONFIG.get("pa_candle_vol_min", 1.2))
        events.append({
            "bar": i, "date": df.index[i], "dir": direction,
            "kind": kind, "level": level, "close": float(close[i]),
            "volume_confirmed": vol_conf, "tf": tf,
            "dist_pct": abs(close[i] - level) / level * 100.0,
        })
    events.sort(key=lambda e: (e["bar"], e["dir"], e["kind"]))
    return events, ph, pl


def parity_check(df, tf, events):
    """Production _bos(full frame) == most recent enumerated event
    inside lookback, else None. Returns True/False."""
    prod = tw._bos(df, *tw.pivot_points(df), tf)
    lookback = int(tw.CONFIG.get(
        "pa_bos_lookback_weekly" if tf == "weekly"
        else "pa_bos_lookback_daily", 52 if tf == "weekly" else 60))
    n = len(df)
    recent = [e for e in events if n - 1 - e["bar"] < lookback]
    if not recent:
        return prod is None
    last = max(recent, key=lambda e: e["bar"])
    if prod is None:
        return False
    return (prod["dir"] == last["dir"] and prod["kind"] == last["kind"]
            and prod["bars_ago"] == n - 1 - last["bar"]
            and abs(prod["level"] - round(last["level"], 2)) < 0.011)


def dedupe(events, tf, cooldown=True):
    """Same-bar collapse (most extreme level), then optional cooldown
    per kind/dir. Events are one ticker's list."""
    by_key = {}
    for e in events:
        k = (e["bar"], e["kind"], e["dir"])
        cur = by_key.get(k)
        if cur is None:
            by_key[k] = e
        elif e["dir"] == "up" and e["level"] > cur["level"]:
            by_key[k] = e
        elif e["dir"] == "down" and e["level"] < cur["level"]:
            by_key[k] = e
    evs = sorted(by_key.values(), key=lambda e: e["bar"])
    if not cooldown:
        return evs
    out, last_bar = [], {}
    for e in evs:
        k = (e["kind"], e["dir"])
        if k in last_bar and e["bar"] - last_bar[k] <= COOLDOWN[tf]:
            continue
        last_bar[k] = e["bar"]
        out.append(e)
    return out


def structure_series(n, ph, pl):
    """Structure class known at each bar (pivots confirmed p+5<=t)."""
    out = [None] * n
    hi, lo = [], []
    ph_sorted = sorted(ph)
    pl_sorted = sorted(pl)
    a = b = 0
    for t in range(n):
        while a < len(ph_sorted) and ph_sorted[a][0] + 5 <= t:
            hi.append(ph_sorted[a]); a += 1
        while b < len(pl_sorted) and pl_sorted[b][0] + 5 <= t:
            lo.append(pl_sorted[b]); b += 1
        out[t] = tw._structure_class(hi, lo)
    return out


def score_events(events, df, bench_close, regime_by_date, tf):
    """Attach forward returns / confirmation / failure to events
    (one ticker). bench_close: Series indexed by date.
    regime_by_date: function(date, bar_date_is_week) -> bool|None."""
    close = df["Close"].to_numpy(dtype=float)
    dates = df.index
    n = len(df)
    ph, pl = tw.pivot_points(df)
    struct = structure_series(n, ph, pl)
    # opposite CHoCH bars by dir, from the full (pre-dedupe) set is
    # passed in via event['_opp_choch_bars'] by caller.
    bench = bench_close.reindex(dates, method="ffill")
    bench_v = bench.to_numpy(dtype=float)
    h1, h2 = HORIZONS[tf]
    for e in events:
        i, sgn = e["bar"], (1 if e["dir"] == "up" else -1)
        for h, tag in ((h1, "h1"), (h2, "h2")):
            if i + h < n:
                ret = close[i + h] / close[i] - 1.0
                e[f"ret_{tag}"] = sgn * ret * 100.0
                if not np.isnan(bench_v[i]) and not np.isnan(bench_v[i + h]) \
                        and bench_v[i] > 0:
                    bret = bench_v[i + h] / bench_v[i] - 1.0
                    e[f"exc_{tag}"] = sgn * (ret - bret) * 100.0
                else:
                    e[f"exc_{tag}"] = None
            else:
                e[f"ret_{tag}"] = None
                e[f"exc_{tag}"] = None
        # failure: close back through level within FAIL_BARS
        fb = FAIL_BARS[tf]
        window = close[i + 1:i + 1 + fb]
        if len(window) == fb:
            e["failed"] = bool((window < e["level"]).any()
                               if e["dir"] == "up"
                               else (window > e["level"]).any())
        else:
            e["failed"] = None
        # structural confirmation race vs reclaim of the level.
        # Opposite-CHoCH race would be tautological (see docstring).
        want = "HH/HL" if e["dir"] == "up" else "LH/LL"
        horizon = CONFIRM_HORIZON[tf]
        conf_bar = reclaim_bar = None
        for t in range(i + 1, min(n, i + 1 + horizon)):
            if conf_bar is None and struct[t] == want:
                conf_bar = t
            if reclaim_bar is None and (
                    close[t] < e["level"] if e["dir"] == "up"
                    else close[t] > e["level"]):
                reclaim_bar = t
            if conf_bar is not None and reclaim_bar is not None:
                break
        e["ever_flip"] = (conf_bar is not None
                          if e["kind"] == "choch" else None)
        if e["kind"] != "choch":
            e["confirm"] = None  # n/a: structure already aligned
            e["confirm_bars"] = None
        elif conf_bar is not None and (reclaim_bar is None
                                       or conf_bar < reclaim_bar):
            e["confirm"] = True
            e["confirm_bars"] = conf_bar - i
        elif reclaim_bar is not None and (conf_bar is None
                                          or reclaim_bar < conf_bar):
            e["confirm"] = False
            e["confirm_bars"] = None
        elif i + horizon >= n:
            e["confirm"] = None  # censored
            e["confirm_bars"] = None
        else:
            e["confirm"] = False  # horizon passed, never confirmed
            e["confirm_bars"] = None
        e["regime_up"] = regime_by_date(e["date"])
        # move to date (for recent table)
        e["ret_to_date"] = sgn * (close[-1] / close[i] - 1.0) * 100.0
        e["bars_to_date"] = n - 1 - i
    return events


def pct(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return None, 0
    return sum(1 for v in vals if v > 0) / len(vals) * 100.0, len(vals)


def summarize(events):
    """Headline stats dict for a set of scored events."""
    s = {"n": len(events),
         "dates": len({e["date"] for e in events})}
    for tag in ("h1", "h2"):
        s[f"hit_{tag}"], s[f"n_{tag}"] = pct([e[f"ret_{tag}"]
                                              for e in events])
        s[f"xhit_{tag}"], _ = pct([e[f"exc_{tag}"] for e in events])
        rets = [e[f"ret_{tag}"] for e in events
                if e[f"ret_{tag}"] is not None]
        s[f"med_{tag}"] = float(np.median(rets)) if rets else None
        s[f"mean_{tag}"] = float(np.mean(rets)) if rets else None
    conf = [e for e in events if e["confirm"] is not None]
    s["confirm_pct"] = (sum(1 for e in conf if e["confirm"])
                        / len(conf) * 100.0) if conf else None
    s["confirm_n"] = len(conf)
    cb = [e["confirm_bars"] for e in conf if e["confirm"]]
    s["confirm_med_bars"] = float(np.median(cb)) if cb else None
    flips = [e["ever_flip"] for e in events
             if e.get("ever_flip") is not None]
    s["ever_flip_pct"] = (sum(flips) / len(flips) * 100.0
                          if flips else None)
    fail = [e["failed"] for e in events if e["failed"] is not None]
    s["fail_pct"] = (sum(fail) / len(fail) * 100.0) if fail else None
    s["fail_n"] = len(fail)
    return s


def fmt(v, nd=1):
    return "—" if v is None else f"{v:.{nd}f}"


def table_row(label, s, tf):
    h1, h2 = HORIZONS[tf]
    u = "d" if tf == "daily" else "w"
    return (f"| {label} | {s['n']} | {s['dates']} | "
            f"{fmt(s['hit_h1'])}% ({s['n_h1']}) | "
            f"{fmt(s['hit_h2'])}% ({s['n_h2']}) | "
            f"{fmt(s['xhit_h1'])}% | {fmt(s['xhit_h2'])}% | "
            f"{fmt(s['med_h1'], 2)}% | {fmt(s['med_h2'], 2)}% | "
            f"{fmt(s['confirm_pct'])}% ({s['confirm_n']}) | "
            f"{fmt(s['confirm_med_bars'], 0)} | "
            f"{fmt(s['fail_pct'])}% ({s['fail_n']}) |")


TABLE_HEAD = ("| Sample | n | dates | hit h1 | hit h2 | xhit h1 | "
              "xhit h2 | med h1 | med h2 | confirmed | med bars | "
              "failed |\n|---|---:|---:|---:|---:|---:|---:|---:|"
              "---:|---:|---:|---:|")


def base_rate(frames, bench_close, tf):
    """Forward up/down hit rate over all eligible bars."""
    h1, h2 = HORIZONS[tf]
    out = {}
    for h, tag in ((h1, "h1"), (h2, "h2")):
        ups, downs, xups, xdowns = [], [], [], []
        for sym, df in frames.items():
            close = df["Close"].to_numpy(dtype=float)
            bench = bench_close.reindex(df.index, method="ffill") \
                .to_numpy(dtype=float)
            for i in range(MIN_BAR, len(df) - h):
                if close[i] <= 0:
                    continue
                ret = close[i + h] / close[i] - 1.0
                ups.append(ret > 0)
                downs.append(ret < 0)
                if not np.isnan(bench[i]) and not np.isnan(bench[i + h]) \
                        and bench[i] > 0:
                    exc = ret - (bench[i + h] / bench[i] - 1.0)
                    xups.append(exc > 0)
                    xdowns.append(exc < 0)
        out[tag] = {
            "up": np.mean(ups) * 100 if ups else None,
            "down": np.mean(downs) * 100 if downs else None,
            "xup": np.mean(xups) * 100 if xups else None,
            "xdown": np.mean(xdowns) * 100 if xdowns else None,
            "n": len(ups),
        }
    return out


def run_region(name, tickers, bench_sym):
    daily = fetch(list(dict.fromkeys(tickers + [bench_sym])),
                  "5y", "1d")
    weekly = fetch(list(dict.fromkeys(tickers + [bench_sym])),
                   "10y", "1wk")
    # drop in-progress final weekly bar per ticker
    for sym, wdf in list(weekly.items()):
        ddf = daily.get(sym)
        if ddf is not None and len(wdf) and len(ddf):
            if wdf.index[-1] + pd.Timedelta(days=4) > ddf.index[-1]:
                weekly[sym] = wdf.iloc[:-1]
    bench_d = daily[bench_sym]["Close"]
    bench_w = weekly[bench_sym]["Close"]
    # regime: benchmark weekly close vs weekly EMA50
    ema50 = tw.ema(bench_w, 50)
    regime_w = (bench_w > ema50)
    # daily regime: last completed week (week bar date + 6d known)
    reg_dates = regime_w.index + pd.Timedelta(days=6)
    reg_vals = regime_w.to_numpy()

    def regime_daily(date):
        idx = np.searchsorted(reg_dates.values,
                              np.datetime64(date), side="right") - 1
        return bool(reg_vals[idx]) if idx >= 0 else None

    def regime_weekly(date):
        v = regime_w.reindex([date])
        return bool(v.iloc[0]) if len(v) and not pd.isna(v.iloc[0]) \
            else regime_daily(date)

    result = {"name": name, "bench": bench_sym, "tf": {}}
    for tf, frames, bench_close, regime_fn in (
            ("daily", daily, bench_d, regime_daily),
            ("weekly", weekly, bench_w, regime_weekly)):
        all_events, raw_events = [], []
        parity_ok = parity_tot = 0
        missing = []
        for sym in tickers:
            df = frames.get(sym)
            if df is None or len(df) < 60:
                missing.append(sym)
                continue
            evs, ph, pl = enumerate_events(df, tf)
            parity_tot += 1
            parity_ok += bool(parity_check(df, tf, evs))
            opp = {"up": [e["bar"] for e in evs
                          if e["kind"] == "choch" and e["dir"] == "down"],
                   "down": [e["bar"] for e in evs
                            if e["kind"] == "choch" and e["dir"] == "up"]}
            for e in evs:
                e["ticker"] = sym
                e["_opp_choch_bars"] = opp[e["dir"]]
            for sample, store in ((dedupe(evs, tf, True), all_events),
                                  (dedupe(evs, tf, False), raw_events)):
                scored = score_events([dict(e) for e in sample], df,
                                      bench_close, regime_fn, tf)
                store.extend(scored)
        result["tf"][tf] = {
            "events": all_events, "raw": raw_events,
            "parity": (parity_ok, parity_tot), "missing": missing,
            "frames": {s: frames[s] for s in tickers if s in frames},
            "bench_close": bench_close,
            "date_range": (min(df.index[0] for df in frames.values()),
                           max(df.index[-1] for df in frames.values())),
        }
    return result


def splits(events, tf):
    """Rows for the split table: choch bull/bear, vol, regime; bos."""
    rows = []
    choch = [e for e in events if e["kind"] == "choch"]
    bos = [e for e in events if e["kind"] == "bos"]
    rows.append(("CHoCH all", choch))
    rows.append(("CHoCH bullish (up)", [e for e in choch
                                        if e["dir"] == "up"]))
    rows.append(("CHoCH bearish (down)", [e for e in choch
                                          if e["dir"] == "down"]))
    rows.append(("CHoCH vol-confirmed", [e for e in choch
                                         if e["volume_confirmed"]]))
    rows.append(("CHoCH light volume", [e for e in choch
                                        if not e["volume_confirmed"]]))
    rows.append(("CHoCH regime up", [e for e in choch
                                     if e["regime_up"] is True]))
    rows.append(("CHoCH regime down", [e for e in choch
                                       if e["regime_up"] is False]))
    rows.append(("BOS all (control)", bos))
    rows.append(("BOS up", [e for e in bos if e["dir"] == "up"]))
    rows.append(("BOS down", [e for e in bos if e["dir"] == "down"]))
    return rows


def main():
    wl = json.load(open(os.path.join(BASE, "watchlist_tab.json")))
    us = list(wl["tickers"]) + list(wl.get("ta_only", []))
    cn = json.load(open(os.path.join(BASE, "watchlist_cn.json")))["tickers"]
    regions = [run_region("US", us, "SPY"),
               run_region("CN", cn, "510300.SS")]

    lines = []
    lines.append("# CHoCH reversal-accuracy study\n")
    lines.append(
        "John, 2026-12-11. Study only — no production change. "
        "Question: when a change-of-character (CHoCH) break fires on "
        "the watchlist, how often does price actually reverse in the "
        "break direction?\n")
    lines.append(
        "Method: production BOS/CHoCH detection (`ta_watchlist._bos`, "
        "spec §10) generalized to every historical event — fractal "
        "5/5 pivots, pivot confirms at p+5, break bar i > p+5 (no "
        "lookahead), each level breaks once (first close through), "
        "kind from prior structure. Primary sample collapses same-bar "
        "multi-level breaks and applies a cooldown (10 daily / 4 "
        "weekly bars per ticker/tf/kind/dir) because nearby pivot "
        "levels break in clusters with overlapping forward windows; "
        "raw counts reported as sensitivity. Entry = break-bar "
        "close. Horizons: daily 5/20 trading days, weekly 1/4 "
        "weeks. xhit = excess vs benchmark in break direction. "
        "Confirmed = swing structure prints in break direction "
        "before price closes back through the broken level "
        "(horizon 60 daily / 26 weekly bars; racing an opposite "
        "CHoCH would be tautological, since that requires "
        "structure to have flipped already; BOS confirmation is "
        "n/a). Failed = close back through the level within 5 "
        "daily / 2 weekly bars. Regime = benchmark vs weekly EMA50. "
        "Daily 5y, weekly 10y, in-progress final weekly bar dropped, "
        "unadjusted closes (split-adjusted, as production).\n")

    for reg in regions:
        lines.append(f"\n## {reg['name']} (benchmark {reg['bench']})\n")
        for tf in ("daily", "weekly"):
            d = reg["tf"][tf]
            evs, raw = d["events"], d["raw"]
            h1, h2 = HORIZONS[tf]
            u = "d" if tf == "daily" else "w"
            lines.append(
                f"\n### {tf.capitalize()} — horizons {h1}{u}/{h2}{u}, "
                f"data {d['date_range'][0].date()} → "
                f"{d['date_range'][1].date()}, parity "
                f"{d['parity'][0]}/{d['parity'][1]} tickers vs "
                f"production `_bos`"
                + (f", excluded (short/no data): "
                   f"{', '.join(d['missing'])}" if d["missing"] else "")
                + "\n")
            lines.append(TABLE_HEAD)
            for label, sample in splits(evs, tf):
                lines.append(table_row(label, summarize(sample), tf))
            # raw sensitivity
            raw_choch = [e for e in raw if e["kind"] == "choch"]
            lines.append(table_row("CHoCH all, no cooldown (raw)",
                                   summarize(raw_choch), tf))
            br = base_rate(d["frames"], d["bench_close"], tf)
            ever_flip = summarize(
                [e for e in evs if e["kind"] == "choch"]
            )["ever_flip_pct"]
            lines.append(
                f"\nBase rate (all eligible bars, n={br['h1']['n']}): "
                f"up hit {fmt(br['h1']['up'])}% / {fmt(br['h2']['up'])}"
                f"%, down hit {fmt(br['h1']['down'])}% / "
                f"{fmt(br['h2']['down'])}%, excess-up "
                f"{fmt(br['h1']['xup'])}% / {fmt(br['h2']['xup'])}%, "
                f"excess-down {fmt(br['h1']['xdown'])}% / "
                f"{fmt(br['h2']['xdown'])}% (h1/h2). Structure "
                f"ever flips into break direction within horizon "
                f"in {fmt(ever_flip)}% of CHoCH "
                f"events (confirmation column additionally requires "
                f"the flip before any reclaim).\n")

    # recent events, last 30 calendar days from latest US daily bar
    us_reg = regions[0]
    latest = us_reg["tf"]["daily"]["date_range"][1]
    cutoff = latest - pd.Timedelta(days=30)
    lines.append(f"\n## Recent CHoCH events (US, last 30 days to "
                 f"{latest.date()})\n")
    lines.append("| Date | Ticker | TF | Dir | Level | Close | Vol | "
                 "Move in dir to date | Bars since |")
    lines.append("|---|---|---|---|---:|---:|---|---:|---:|")
    recent = []
    for tf in ("daily", "weekly"):
        for e in us_reg["tf"][tf]["raw"]:
            if e["kind"] == "choch" and e["date"] >= cutoff:
                recent.append(e)
    recent.sort(key=lambda e: (e["date"], e["ticker"]))
    for e in recent:
        lines.append(
            f"| {e['date'].date()} | {e['ticker']} | {e['tf']} | "
            f"{e['dir']} | {e['level']:.2f} | {e['close']:.2f} | "
            f"{'confirmed' if e['volume_confirmed'] else 'light'} | "
            f"{e['ret_to_date']:+.2f}% | {e['bars_to_date']} |")
    if not recent:
        lines.append("| — | none | | | | | | | |")
    lines.append(
        "\nWeekly event date = week-start (Monday) bar date; the "
        "break is known at that week's close. Recent tables use "
        "same-bar-collapsed events without cooldown, so a second "
        "leg of the same move can appear. Moves to date are "
        "immature where bars since < horizon.\n")

    cn_reg = regions[1]
    cn_latest = cn_reg["tf"]["daily"]["date_range"][1]
    cn_cutoff = cn_latest - pd.Timedelta(days=30)
    lines.append(f"\n## Recent CHoCH events (CN, last 30 days to "
                 f"{cn_latest.date()})\n")
    lines.append("| Date | Ticker | TF | Dir | Level | Close | Vol | "
                 "Move in dir to date | Bars since |")
    lines.append("|---|---|---|---|---:|---:|---|---:|---:|")
    recent_cn = []
    for tf in ("daily", "weekly"):
        for e in cn_reg["tf"][tf]["raw"]:
            if e["kind"] == "choch" and e["date"] >= cn_cutoff:
                recent_cn.append(e)
    recent_cn.sort(key=lambda e: (e["date"], e["ticker"]))
    for e in recent_cn:
        lines.append(
            f"| {e['date'].date()} | {e['ticker']} | {e['tf']} | "
            f"{e['dir']} | {e['level']:.2f} | {e['close']:.2f} | "
            f"{'confirmed' if e['volume_confirmed'] else 'light'} | "
            f"{e['ret_to_date']:+.2f}% | {e['bars_to_date']} |")
    if not recent_cn:
        lines.append("| — | none | | | | | | | |")

    def S(reg, tf, kind, direction=None):
        evs = [e for e in reg["tf"][tf]["events"]
               if e["kind"] == kind
               and (direction is None or e["dir"] == direction)]
        return summarize(evs)

    us, cnr = regions[0], regions[1]
    lines.append("\n## Reading\n")
    lines.append(
        f"- US daily CHoCH is a coin flip directionally: "
        f"{fmt(S(us,'daily','choch')['hit_h1'])}% hit at 5d, "
        f"{fmt(S(us,'daily','choch')['hit_h2'])}% at 20d "
        f"(n={S(us,'daily','choch')['n']}), excess hit below 50% "
        f"both horizons. Bullish daily CHoCH fades by 20d "
        f"({fmt(S(us,'daily','choch','up')['hit_h2'])}%); bearish "
        f"holds up slightly better "
        f"({fmt(S(us,'daily','choch','down')['hit_h2'])}% at 20d, "
        f"excess {fmt(S(us,'daily','choch','down')['xhit_h2'])}%).")
    lines.append(
        f"- US weekly CHoCH is worse than a coin flip overall "
        f"({fmt(S(us,'weekly','choch')['hit_h1'])}% 1w / "
        f"{fmt(S(us,'weekly','choch')['hit_h2'])}% 4w), driven by "
        f"bearish weekly CHoCH "
        f"({fmt(S(us,'weekly','choch','down')['hit_h1'])}% / "
        f"{fmt(S(us,'weekly','choch','down')['hit_h2'])}%) — "
        f"weekly structure breaks down tend to arrive late and "
        f"mean-revert, same pattern as the Bearish weekly bias in "
        f"the weekly-parameter study. Bullish weekly CHoCH is the "
        f"one respectable cell "
        f"({fmt(S(us,'weekly','choch','up')['hit_h1'])}% / "
        f"{fmt(S(us,'weekly','choch','up')['hit_h2'])}%), though "
        f"still below the up base rate and excess hit is "
        f"{fmt(S(us,'weekly','choch','up')['xhit_h2'])}% at 4w.")
    lines.append(
        f"- Volume confirmation does not rescue it (US daily "
        f"vol-confirmed vs light: see table; weekly vol-confirmed "
        f"is worse). Regime-down daily CHoCH looks better "
        f"absolutely but not in excess — that is market beta "
        f"after washouts, not stock-level reversal skill.")
    lines.append(
        f"- Structure rarely confirms cleanly: only "
        f"{fmt(S(us,'daily','choch')['confirm_pct'])}% of US daily "
        f"and {fmt(S(us,'weekly','choch')['confirm_pct'])}% of "
        f"weekly CHoCH flip structure before price reclaims the "
        f"level; {fmt(S(us,'daily','choch')['fail_pct'])}% of "
        f"daily CHoCH close back through the level within 5 bars. "
        f"The break usually does not hold — CHoCH is first "
        f"evidence, not a reversal, exactly as labelled.")
    lines.append(
        f"- BOS control is not strong either (US daily BOS up "
        f"{fmt(S(us,'daily','bos','up')['hit_h2'])}% at 20d is "
        f"the best cell; BOS down "
        f"{fmt(S(us,'daily','bos','down')['hit_h2'])}% — downside "
        f"breaks mean-revert hard). CN mirrors the US daily "
        f"coin-flip; CN weekly 4w looks strong "
        f"({fmt(S(cnr,'weekly','choch')['hit_h2'])}%, "
        f"n={S(cnr,'weekly','choch')['n']}) but n is small, "
        f"dates cluster, and CN weekly closes carry stale-print "
        f"noise — treat as unproven.")
    lines.append(
        "- Verdict: keep CHoCH annotation-only. It marks where "
        "structure first cracked; as a standalone reversal "
        "signal it has no directional edge in this sample. Any "
        "future promotion needs it combined with confirmation "
        "(structure flip holding, volume, location) and judged "
        "on ledger labels, not the raw event.")
    lines.append(
        "\n## Limits\n\n"
        "- Today's watchlist applied to history: survivorship / "
        "constituent bias (removed or dead names absent; recent "
        "listings contribute short histories).\n"
        "- Events cluster on shared market dates (one market turn "
        "fires many names at once); distinct-date counts are shown "
        "and effective independent n is far below event n.\n"
        "- Forward windows overlap across events and tickers even "
        "after cooldown.\n"
        "- Entry at break-bar close assumes acting on the signal "
        "the bar it prints; no costs/slippage.\n"
        "- Unadjusted closes: dividend yield not in returns "
        "(production convention).\n"
        "- CN weekly Yahoo closes contain ~6-8% zero-change "
        "weeks (suspensions / stale prints), which compresses "
        "CN weekly medians toward zero.\n")

    out = os.path.join(BASE, "choch_study.md")
    with open(out, "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"wrote {out}")
    for reg in regions:
        for tf in ("daily", "weekly"):
            evs = reg["tf"][tf]["events"]
            choch = [e for e in evs if e["kind"] == "choch"]
            s = summarize(choch)
            print(reg["name"], tf, "choch n", s["n"],
                  "hit", fmt(s["hit_h1"]), fmt(s["hit_h2"]),
                  "xhit", fmt(s["xhit_h1"]), fmt(s["xhit_h2"]),
                  "confirm", fmt(s["confirm_pct"]),
                  "fail", fmt(s["fail_pct"]))


if __name__ == "__main__":
    main()
