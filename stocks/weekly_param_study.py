#!/usr/bin/env python3
"""Weekly-parameter study (John, 2026-12-11): are longer weekly
indicator parameters more accurate for the weekly bias (weight x3)?

Study only — production parameters/config/spec untouched. Reuses the
production bias logic verbatim: indicator series come from
ta_watchlist's own ema/rsi_wilder/macd/pct_b/kdj/atr_wilder, price
action legs from its pivot_points/_structure_class/_candle_pattern/
_chart_pattern/_gap, and every week is scored by the production
timeframe_bias(ind, tf="weekly"). Variants only swap which series
feed the ema20/ema50/rsi/macd_hist/pct_b slots of the ind dict.

Variants:
  a current   EMA20/50, RSI14, MACD 12/26/9, Bollinger 20
  b ema       EMA30/60 only (slope read off EMA60, 5 bars)
  c macd      MACD 20/40/15 only
  d bb        Bollinger 30 only (%B threshold unchanged)
  e rsi       RSI21 only (60/50/40 thresholds unchanged)
  f combined  EMA30/60 + MACD 20/40/15 + Bollinger 30 + RSI21
KDJ9, ATR14, volume-20, structure/candle/chart/gap legs identical
across variants (candle hammer/star context uses EMA20 in all
variants, as production does, to isolate the tested parameters).
Weekly SMA200 and the volume-confirmation leg are daily-only in
production and never score here.

Universe: US watchlist (39 + SPY/QQQ) + every 4th name from the
518-name universe.json not already included (~160 names total;
full 530 would mostly add correlated observations, not independent
evidence — pooled weeks share market dates). 10y weekly bars via
history_cache.cached_download, chunked. Completed weeks only in
effect: scored weeks end 4 bars before the frame end (forward
4-week return must exist), so an in-progress final bar never
enters a scored week. Indicators at week t use bars <= t only.
First scored week is bar index 130 for every variant (identical
weeks across variants; EMA60/MACD40 warmup). Names with < 160
weekly bars are excluded and counted.

Scoring: bias at week close vs forward 1-week and 4-week close
returns, absolute and excess vs SPY over the same dates. Regime
split: SPY close above/below its own weekly EMA50 at week t.

Caveats (also in the .md): today's watchlist/universe applied to
history = survivorship/constituent bias; pooled name-weeks share
market dates, so n overstates independent evidence; production
weekly frame is 5y, study frame is 10y (EMA seeding differs
trivially; all variants share the frame). Chart-pattern range
break uses the 20-bar swing levels (pre-2026-12-11 production
behavior; shelf S/R per week is not reconstructed historically).
"""
import json
import os
import sys

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import ta_watchlist as tw
from history_cache import cached_download

WARMUP = 130          # first scored bar index, all variants
MIN_BARS = 160
VARIANTS = ["a_current", "b_ema30_60", "c_macd20_40_15",
            "d_bb30", "e_rsi21", "f_combined"]


def load_universe():
    wl = json.load(open(os.path.join(BASE, "watchlist_tab.json")))
    watch = list(wl["tickers"]) + list(wl.get("ta_only", []))
    uni = json.load(open(os.path.join(BASE, "universe.json")))["tickers"]
    sample = [t for i, t in enumerate(uni)
              if i % 4 == 0 and t not in watch]
    return watch, sample


def fetch_frames(tickers):
    frames = {}
    for i in range(0, len(tickers), 40):
        chunk = tickers[i:i + 40]
        data = cached_download(chunk, period="10y", interval="1wk")
        if data is None or len(data) == 0:
            continue
        for sym in chunk:
            try:
                if isinstance(data.columns, pd.MultiIndex):
                    df = data.xs(sym, axis=1, level=1)
                else:
                    df = data
            except KeyError:
                continue
            df = tw.clean(df.copy())
            if df is not None and len(df):
                frames[sym] = df
        print(f"fetched {min(i + 40, len(tickers))}/{len(tickers)}",
              flush=True)
    return frames


def series_bundle(df):
    """All variant indicator series + variant-invariant PA legs."""
    close = df["Close"]
    b = {}
    b["close"] = close
    b["ema20"], b["ema50"] = tw.ema(close, 20), tw.ema(close, 50)
    b["ema30"], b["ema60"] = tw.ema(close, 30), tw.ema(close, 60)
    b["rsi14"] = tw.rsi_wilder(close, 14)
    b["rsi21"] = tw.rsi_wilder(close, 21)
    b["hist_std"] = tw.macd(close, 12, 26, 9)[2]
    b["hist_long"] = tw.macd(close, 20, 40, 15)[2]
    b["pctb20"] = tw.pct_b(close, 20)
    b["pctb30"] = tw.pct_b(close, 30)
    k, d, j = tw.kdj(df, int(tw.CONFIG.get("kdj_period", 9)))
    b["kdj_k"], b["kdj_d"], b["kdj_j"] = k, d, j
    b["atr"] = tw.atr_wilder(df)
    vol = df["Volume"]
    b["vol_ratio"] = vol / vol.shift(1).rolling(20).mean()
    # 20-bar swing levels excluding last bar (production snapshot rule)
    b["sup20"] = df["Low"].shift(1).rolling(20).min()
    b["res20"] = df["High"].shift(1).rolling(20).max()
    b["ph"], b["pl"] = tw.pivot_points(df)
    return b


def slope_at(s, t):
    if t < 5:
        return None
    a, bb = s.iloc[t], s.iloc[t - 5]
    if pd.isna(a) or pd.isna(bb):
        return None
    return "up" if a > bb else ("down" if a < bb else "flat")


def pa_legs(df, b, t):
    """Variant-invariant price-action legs at week t, production
    helpers on data known at t (pivots confirmed by t: index <= t-5)."""
    ph = [p for p in b["ph"] if p[0] <= t - 5]
    pl = [p for p in b["pl"] if p[0] <= t - 5]
    structure = tw._structure_class(ph, pl)
    tail = df.iloc[max(0, t - 29):t + 1]
    kind, cdir = tw._candle_pattern(
        df.iloc[max(0, t - 10):t + 1],
        float(b["ema20"].iloc[t]) if not pd.isna(b["ema20"].iloc[t])
        else None)
    candle = None
    if kind:
        vr = b["vol_ratio"].iloc[t]
        scored = bool(not pd.isna(vr)
                      and vr >= tw.CONFIG.get("pa_candle_vol_min", 1.2))
        candle = {"kind": kind, "dir": cdir, "scored": scored}
    atr_v = b["atr"].iloc[t]
    atr_v = None if pd.isna(atr_v) else float(atr_v)
    vr = b["vol_ratio"].iloc[t]
    vr = None if pd.isna(vr) else float(vr)
    sup = b["sup20"].iloc[t]
    res = b["res20"].iloc[t]
    chart = tw._chart_pattern(
        tail, ph, pl, atr_v,
        None if pd.isna(sup) else float(sup),
        None if pd.isna(res) else float(res), vr)
    gap = tw._gap(df.iloc[t - 1:t + 1], atr_v, vr)
    return structure, candle, chart, gap


def ind_for(b, t, variant, pa):
    structure, candle, chart, gap = pa
    if variant in ("b_ema30_60", "f_combined"):
        e_fast, e_slow = b["ema30"], b["ema60"]
    else:
        e_fast, e_slow = b["ema20"], b["ema50"]
    hist = (b["hist_long"] if variant in ("c_macd20_40_15", "f_combined")
            else b["hist_std"])
    rsi = b["rsi21"] if variant in ("e_rsi21", "f_combined") else b["rsi14"]
    pctb = b["pctb30"] if variant in ("d_bb30", "f_combined") else b["pctb20"]

    def v(s, i=t):
        x = s.iloc[i]
        return None if pd.isna(x) else float(x)

    return {
        "close": float(b["close"].iloc[t]),
        "ema20": v(e_fast), "ema50": v(e_slow),
        "ema50_slope": slope_at(e_slow, t),
        "rsi": v(rsi),
        "macd_hist": v(hist), "macd_hist_prev": v(hist, t - 1),
        "kdj_k": (round(v(b["kdj_k"]), 1) if v(b["kdj_k"]) is not None
                  else None),
        "kdj_d": (round(v(b["kdj_d"]), 1) if v(b["kdj_d"]) is not None
                  else None),
        "kdj_j": (round(v(b["kdj_j"]), 1) if v(b["kdj_j"]) is not None
                  else None),
        "pct_b": v(pctb),
        "structure": structure,
        "candle_pattern": candle,
        "chart_pattern": chart,
        "gap": gap,
    }


def validate(frames):
    """Study ind/bias for variant a must equal production
    tf_indicators + timeframe_bias on the same truncated frame."""
    checks = 0
    for sym in ("NVDA", "VZ", "CELH", "SPY"):
        df = frames.get(sym)
        if df is None or len(df) < 300:
            continue
        b = series_bundle(df)
        for t in (200, 350, len(df) - 10):
            if t >= len(df):
                continue
            prod = tw.tf_indicators(df.iloc[:t + 1], True, tf="weekly")
            pbias, pscore, _ = tw.timeframe_bias(prod, tf="weekly")
            ind = ind_for(b, t, "a_current", pa_legs(df, b, t))
            sbias, sscore, _ = tw.timeframe_bias(ind, tf="weekly")
            assert (pbias, pscore) == (sbias, sscore), (
                sym, t, pbias, pscore, sbias, sscore)
            checks += 1
    print(f"validation: {checks} production-parity checks passed")
    return checks


def main():
    watch, sample = load_universe()
    tickers = watch + sample
    print(f"watchlist {len(watch)} + sample {len(sample)} "
          f"= {len(tickers)} names")
    frames = fetch_frames(tickers)
    print(f"frames: {len(frames)}")
    validate(frames)

    spy = frames["SPY"]
    spy_close = spy["Close"]
    spy_ema50 = tw.ema(spy_close, 50)
    spy_by_date = {d: (float(spy_close.iloc[i]),
                       float(spy_ema50.iloc[i]))
                   for i, d in enumerate(spy.index)}

    rows = []          # per name-week-variant
    excluded = []
    for sym, df in frames.items():
        if len(df) < MIN_BARS:
            excluded.append((sym, len(df)))
            continue
        b = series_bundle(df)
        close = b["close"]
        dates = df.index
        prev_bias = {v: None for v in VARIANTS}
        for t in range(WARMUP, len(df) - 4):
            pa = pa_legs(df, b, t)
            d0, d1, d4 = dates[t], dates[t + 1], dates[t + 4]
            fwd1 = float(close.iloc[t + 1] / close.iloc[t] - 1) * 100
            fwd4 = float(close.iloc[t + 4] / close.iloc[t] - 1) * 100
            s0 = spy_by_date.get(d0)
            s1 = spy_by_date.get(d1)
            s4 = spy_by_date.get(d4)
            exc1 = exc4 = None
            regime = None
            if s0 and s1:
                exc1 = fwd1 - (s1[0] / s0[0] - 1) * 100
            if s0 and s4:
                exc4 = fwd4 - (s4[0] / s0[0] - 1) * 100
            if s0:
                regime = "up" if s0[0] > s0[1] else "down"
            for variant in VARIANTS:
                bias, score, _ = tw.timeframe_bias(
                    ind_for(b, t, variant, pa), tf="weekly")
                flip = (prev_bias[variant] is not None
                        and bias != prev_bias[variant])
                prev_bias[variant] = bias
                rows.append({
                    "ticker": sym, "date": d0, "variant": variant,
                    "bias": bias, "score": score, "flip": flip,
                    "fwd1": fwd1, "fwd4": fwd4,
                    "exc1": exc1, "exc4": exc4, "regime": regime,
                    "watch": sym in watch,
                })
    r = pd.DataFrame(rows)
    r.to_pickle(os.path.join(BASE, "weekly_param_study_rows.pkl"))
    print(f"rows {len(r)}  excluded {excluded}")
    print(f"names scored {r['ticker'].nunique()}  "
          f"dates {r['date'].nunique()}  "
          f"{r['date'].min()} .. {r['date'].max()}")
    summarize(r, excluded, len(watch), len(sample))


def stats(g):
    out = {}
    out["n"] = len(g)
    out["dates"] = g["date"].nunique()
    for bias in ("Bullish", "Bearish", "Neutral"):
        out[bias.lower() + "_share"] = (
            (g["bias"] == bias).mean() * 100 if len(g) else np.nan)
    bull = g[g["bias"] == "Bullish"]
    bear = g[g["bias"] == "Bearish"]
    for h in ("1", "4"):
        f, e = f"fwd{h}", f"exc{h}"
        out[f"bull_hit{h}"] = (bull[f] > 0).mean() * 100
        out[f"bear_hit{h}"] = (bear[f] < 0).mean() * 100
        out[f"bull_xhit{h}"] = (bull[e] > 0).mean() * 100
        out[f"bear_xhit{h}"] = (bear[e] < 0).mean() * 100
        hits = (bull[f] > 0).sum() + (bear[f] < 0).sum()
        out[f"dir_acc{h}"] = hits / max(len(bull) + len(bear), 1) * 100
        xhits = (bull[e] > 0).sum() + (bear[e] < 0).sum()
        out[f"dir_xacc{h}"] = xhits / max(len(bull) + len(bear), 1) * 100
        for bias, gg in (("bull", bull), ("bear", bear),
                         ("neut", g[g["bias"] == "Neutral"])):
            out[f"{bias}_exc{h}_mean"] = gg[e].mean()
            out[f"{bias}_exc{h}_med"] = gg[e].median()
    # flips per name-year
    yrs = g.groupby("ticker")["date"].count() / 52.0
    flips = g.groupby("ticker")["flip"].sum()
    out["flips_per_name_year"] = float((flips / yrs).mean())
    out["bull_n"], out["bear_n"] = len(bull), len(bear)
    return out


def table(r, title):
    lines = [f"### {title}", "",
             "| Variant | n | Bull% | Bear% | Neut% | "
             "Bull hit 1w/4w | Bear hit 1w/4w | Dir acc 1w/4w | "
             "Dir xacc 1w/4w | Flips/name-yr |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for variant in VARIANTS:
        s = stats(r[r["variant"] == variant])
        lines.append(
            f"| {variant} | {s['n']} | {s['bullish_share']:.1f} | "
            f"{s['bearish_share']:.1f} | {s['neutral_share']:.1f} | "
            f"{s['bull_hit1']:.1f}/{s['bull_hit4']:.1f} | "
            f"{s['bear_hit1']:.1f}/{s['bear_hit4']:.1f} | "
            f"{s['dir_acc1']:.1f}/{s['dir_acc4']:.1f} | "
            f"{s['dir_xacc1']:.1f}/{s['dir_xacc4']:.1f} | "
            f"{s['flips_per_name_year']:.1f} |")
    lines.append("")
    lines.append("| Variant | Bull exc 1w mean/med | Bear exc 1w "
                 "mean/med | Neut exc 1w mean/med | Bull exc 4w "
                 "mean/med | Bear exc 4w mean/med |")
    lines.append("|---|---|---|---|---|---|")
    for variant in VARIANTS:
        s = stats(r[r["variant"] == variant])
        lines.append(
            f"| {variant} | {s['bull_exc1_mean']:+.2f}/"
            f"{s['bull_exc1_med']:+.2f} | {s['bear_exc1_mean']:+.2f}/"
            f"{s['bear_exc1_med']:+.2f} | {s['neut_exc1_mean']:+.2f}/"
            f"{s['neut_exc1_med']:+.2f} | {s['bull_exc4_mean']:+.2f}/"
            f"{s['bull_exc4_med']:+.2f} | {s['bear_exc4_mean']:+.2f}/"
            f"{s['bear_exc4_med']:+.2f} |")
    lines.append("")
    return lines


def summarize(r, excluded, n_watch, n_sample):
    lines = []
    lines += table(r, "All names pooled")
    lines += table(r[r["watch"]], "Watchlist only (39 + SPY/QQQ)")
    for regime in ("up", "down"):
        lines += table(r[r["regime"] == regime],
                       f"Regime: SPY {'above' if regime == 'up' else 'below'}"
                       " weekly EMA50")
    out = "\n".join(lines)
    print(out)
    with open(os.path.join(BASE, "weekly_param_study_tables.md"),
              "w") as f:
        f.write(out + "\n")
    print("excluded:", excluded)


if __name__ == "__main__":
    main()
