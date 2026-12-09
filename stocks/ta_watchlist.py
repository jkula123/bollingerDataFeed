#!/usr/bin/env python3
"""Daily technical-analysis briefing for John's dashboard Watchlist.

For every ticker in watchlist_tab.json this pulls daily (2y), weekly (5y)
and short-timeframe bars (60d of 1h bars resampled to 4h — except China
A-shares (.SS/.SZ), which resample to 2h because the A-share day is two
2-hour sessions; John, 2026-11-30), computes a standard indicator set
per timeframe, derives a per-timeframe bias from one transparent rule
set (see timeframe_bias), and combines them into an overall call
(weekly x3, daily x2, short TF x1): Up / Down / Sideways. The short
timeframe's internal dict key stays "4h" whatever its bar size; its
display label is data-driven via each record's `tf_short` field
("2H" for CN tickers, "4H" otherwise).

Outputs:
  - ta_latest.json          full per-ticker detail
  - ta_reports/YYYY-MM-DD.md compact human-readable report
  - ta_calls.jsonl          prediction ledger; each run also scores calls
                            made 5 trading days ago against each call's
                            own ATR-scaled band (max(1.0%, 0.5 x daily
                            ATR% at call time): Up correct if the 5-day
                            move > band, Down if < -band, Sideways if
                            within +/-band) and reports rolling accuracy
                            over the last 20 matured calls.

Day-over-day diff: each edition is compared with the previous stored
edition and carries per-stock `changes` plus a top-level
`major_changes` list — only major events (call / bias changes,
alignment, warning kinds, turnaround / area / squeeze membership,
sell-zone and exit-trigger proximity). See compute_major_changes.

Turnaround confirmation: a turnaround-watch name also carries
`confirmed` / `days` / `confirm_note` — confirmed when it was on the
watch in the previous edition, shows progression (more signs, a
better daily bias, or a better call) and has not closed below the
previous edition's support. See _turnaround_confirmation.

Calls are a bias read from trend/momentum alignment, never a guarantee.
ANT has no Yahoo data yet; it is reported as "no data" and skipped.

Single-ticker mode (any ticker, on demand):
    python3 ta_watchlist.py --ticker MSFT
writes ta_lookup_<TICKER>.json (see analyze_lookup) and touches nothing
else — no ta_latest.json / ta_feed.json / ledger writes.

China edition (John, 2026-12-03; spec §28):
    python3 ta_watchlist.py --cn
runs the identical analysis over watchlist_cn.json with the regime
pair 000001.SS / 399001.SZ (RS vs 000001.SS) into its own state:
ta_latest_cn.json, ta_feed_cn.json, ta_calls_cn.jsonl,
ta_trades_cn.jsonl, ta_reports_cn/. The US files are never touched.
"""
import json
import math
import os
import subprocess
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import yfinance as yf

from state_io import DatedCacheFile, load_json, save_json_atomic
import info_cache

BASE = os.path.dirname(os.path.abspath(__file__))
WATCHLIST = os.path.join(BASE, "watchlist_tab.json")
FUND_FILE = os.path.join(BASE, "dashboard_data_watchlist.json")
LATEST_JSON = os.path.join(BASE, "ta_latest.json")
FEED_JSON = os.path.join(BASE, "ta_feed.json")
CONFIG_JSON = os.path.join(BASE, "ta_config.json")

# China TA edition (John, 2026-12-03; spec §28): a fully separate
# edition over watchlist_cn.json with its own state files. CN_MODE
# is set by the `--cn` CLI flag; main() rebinds the path globals
# below to the CN_* variants before any of them is read, so the US
# path never sees a CN value (and vice versa).
CN_MODE = False
CN_WATCHLIST = os.path.join(BASE, "watchlist_cn.json")
CN_FUND_FILE = os.path.join(BASE, "dashboard_data_cn_watchlist.json")
# Display names for CN records that have no fund row (John,
# 2026-12-04: the CN TA shows the stock name under the code). The
# two indices are never in the watchlist fund file; 688825's fund
# row is PENDING until its 21st closed week (Dec 18 close) — the
# fund row wins whenever one exists.
CN_STOCK_NAMES = {
    "000001.SS": ("SSE Composite Index", "上证综指"),
    "399001.SZ": ("Shenzhen Component Index", "深证成指"),
    "688825.SS": ("ChangXin Memory Technologies", "长鑫科技"),
}
CN_LATEST_JSON = os.path.join(BASE, "ta_latest_cn.json")
CN_FEED_JSON = os.path.join(BASE, "ta_feed_cn.json")
CN_LEDGER = os.path.join(BASE, "ta_calls_cn.jsonl")
CN_TRADES_LEDGER = os.path.join(BASE, "ta_trades_cn.jsonl")
CN_WALL_LEDGER = os.path.join(BASE, "wall_ledger_cn.json")
CN_REPORT_DIR = os.path.join(BASE, "ta_reports_cn")
CN_REGIME = ("000001.SS", "399001.SZ")  # 上证综指 + 深证成指: the SPY/QQQ pair
CN_RS_BENCH = "000001.SS"               # RS benchmark for CN names
REGIME_TICKERS = ("SPY", "QQQ")
RS_BENCH = "SPY"

DEFAULT_CONFIG = {
    "weights": {"weekly": 3, "daily": 2, "4h": 1},
    "rsi_strong": 60, "rsi_mild": 50, "rsi_weak": 40,
    "pct_b_threshold": 0.5, "bias_cutoff": 2.0, "call_cutoff": 2.0,
    "vol_confirm_threshold": 1.5, "vol_confirm_points": 0.5,
    # KDJ scored on weekly + daily only (John, 2026-11-28); the short
    # timeframe (4H; 2H for CN A-shares) ignores KDJ.
    "kdj_period": 9, "kdj_points": 0.5, "j_high": 100, "j_low": 0,
    # Price action (John, 2026-11-28): swing structure scores on all
    # three timeframes; candlesticks, chart patterns, gaps and fair
    # value gaps are weekly + daily only (4H skipped for those).
    # A candlestick pattern only scores when its own timeframe's
    # volume ratio >= pa_candle_vol_min; below that it is display-only.
    "pa_structure_points": 1.0, "pa_candle_points": 0.5,
    "pa_chart_points": 0.5, "pa_gap_points": 0.5,
    "pa_candle_vol_min": 1.2,
    "pa_double_tol_pct": 2.0, "pa_double_min_bars": 5,
    "pa_break_atr_mult": 0.25, "pa_gap_atr_mult": 0.5,
    "pa_fvg_min_width_atr": 0.5, "pa_fvg_displacement_atr": 1.0,
    "pa_fvg_lookback": 60, "sr_near_atr_mult": 0.5,
    # Exit-trigger danger band (ATR-scaled 2026-11-29, replacing the
    # hardcoded 2%): danger when price sits within
    # trigger_danger_atr_mult x daily ATR above the exit trigger —
    # the sr_near yardstick.
    "trigger_danger_atr_mult": 0.5,
    # Trigger-danger hysteresis (John, 2026-12-05): once danger is
    # on, it stays on until price clears the wider off-band —
    # a dead band between the on/off thresholds stops the state
    # (and the SELL-flag path and sell-row tint that read it)
    # flickering when price hovers at the on-band edge.
    "trigger_danger_off_mult": 0.75,
    "pa_fvg_near_atr_mult": 0.5,
    # Warning layers (John, 2026-11-28): RSI divergence at the swing
    # pivots (weekly + daily), a top warning for extended Up/Sideways
    # names, and a weekly-MACD regime warning. Annotation only — none
    # of them touches a bias score or the call.
    "pa_div_rsi_min": 2.0, "pa_div_recent_bars": 10,
    # Spent gate (ATR-scaled 2026-11-29, replacing the fixed 15%):
    # a divergence retires once price has moved pa_div_spent_atr_mult
    # x the divergence timeframe's own ATR% away from the pivot,
    # floored at pa_div_spent_floor_pct so calm charts keep a sane
    # minimum distance, and capped at pa_div_spent_cap_pct so a
    # very volatile chart's gate cannot widen past the distance at
    # which the warned-about move has plainly already happened.
    "pa_div_spent_atr_mult": 3.0, "pa_div_spent_floor_pct": 5.0,
    "pa_div_spent_cap_pct": 25.0,
    "pa_top_extension_atr": 2.5,
    # Options wall proximity (John, 2026-11-28): a wall gets a
    # "% away" suffix when price is within opt_wall_near_pct of it,
    # bold amber when within sr_near_atr_mult x daily ATR.
    "opt_wall_near_pct": 3.0,
    # Display cap for the level-touch count (John, 2026-11-28): the
    # "level touched N×" segment shows N only up to this count; above
    # it the count is dropped (a strike price crosses that often sits
    # inside the normal trading range, so the count stops measuring
    # tests of a barrier) and only the closed-through wording remains.
    "wall_touch_display_cap": 5,
    # Wall-break volume note (2026-11-29): a forward-ledger wall
    # break recorded on a daily vol_ratio at or above this earns an
    # "(on N.N× vol)" suffix on its closed-through segment.
    "wall_break_vol_min": 1.5,
    # Earnings proximity (John, 2026-11-28): annotation only — a
    # stock whose next earnings date falls within this many calendar
    # days after the edition's as_of gets an earnings flag/chip.
    "earnings_window_days": 7,
    # Relative strength vs SPY (John, 2026-11-28): daily timeframe
    # only. RS = the stock's 20-trading-day return minus SPY's, in
    # percent; |RS| >= rs_threshold_pct moves the daily bias by
    # rs_points in the RS direction. |RS| >= rs_chip_pct also earns
    # a display chip.
    "rs_threshold_pct": 8, "rs_points": 0.5, "rs_chip_pct": 15,
    # 200-day trend anchor (John, 2026-11-28): daily timeframe only —
    # price above/below the daily SMA200 moves the daily bias by
    # sma200_points; no SMA200 (short history) scores 0.
    "sma200_points": 0.5,
    # ATR-scaled call scoring (John, 2026-11-28): each ledger row
    # carries its own band = max(score_band_floor_pct,
    # score_band_atr_mult x the stock's daily ATR% at call time);
    # maturation judges the 5-trading-day move against that band.
    "score_band_floor_pct": 1.0, "score_band_atr_mult": 0.5,
    # Trader flag (John, 2026-12-01; spec §22): setup-gated, never a
    # standing verdict. BUY needs call Up or a confirmed turnaround,
    # a buy area, fundamentals not net negative on their own balance,
    # not in the sell zone, and reward >= trader_min_rr x risk to the
    # sell-zone low; the Up-call path is regime-gated, the confirmed-
    # turnaround path is exempt with a "vs regime" note. The LT
    # variant fires when the value case is there (fv_pct <=
    # trader_lt_fv_pct or undervalued). SELL fires on a sell area, or
    # trigger danger plus a downside warning. Paper trades expire
    # after trader_expire_days trading days.
    "trader_min_rr": 2.0, "trader_min_rr_sell": 1.0,
    "trader_expire_days": 15,
    "trader_lt_fv_pct": -25.0,
    # Global macro layer (John, 2026-11-30; build Thu 2026-12-03):
    # daily closes (~1y) for the rates / dollar / VIX / credit /
    # oil / copper / EM series. Annotation only — states never
    # touch a call. See build_macro.
    "macro": {
        "tickers": {"y10": "^TNX", "y3m": "^IRX", "dxy": "DX-Y.NYB",
                    "vix": "^VIX", "oil": "CL=F", "copper": "HG=F",
                    "hyg": "HYG", "lqd": "LQD", "eem": "EEM",
                    "fxi": "FXI"},
        "vix_calm": 20, "vix_elevated": 30,
        "curve_lookback_bars": 20, "fwd_pe_rates": 25,
        "oil_tickers": ["CEG", "NEXT", "VG"],
        "dollar_ticker": "GRAB"},
    # Alignment counter (John, 2026-11-30; build Thu 2026-12-03):
    # per-family ▲/▼ counts across all timeframes. RSI recovery
    # mirrors turnaround sign 3 (rose 2 bars after <35); the
    # rollover mirror uses >65 (100 - 35); the 50-cross is the
    # mid-line in either direction. Annotation only.
    "counter": {"rsi_recover_below": 35, "rsi_rollover_above": 65,
                "rsi_mid": 50, "major_change_min": 2},
    # Monthly primary trend (John, 2026-12-02; spec §23):
    # annotation only — completed monthly closes, EMA fast/slow +
    # MACD histogram sign. Never a vote.
    "monthly": {"monthly_ema_fast": 20, "monthly_ema_slow": 50},
    # Fibonacci 61.8% (John, 2026-12-02; spec §24): ONE ratio only,
    # mechanical anchors, display on near/confluent only.
    # Annotation only — never a score, vote, bias, warning, tag,
    # turnaround sign or trader-flag input.
    "fib": {"fib_ratio": 0.618, "fib_near_atr_mult": 0.5,
            "fib_confluence_pct": 1.0, "fib_weekly_weeks": 52,
            "fib_daily_days": 126},
    # Chaikin Money Flow (John, 2026-12-02; spec §25): period-20
    # cumulative money flow on daily + weekly bars. Annotation
    # only — NOT a turnaround sign in v1.
    "cmf": {"cmf_period": 20, "cmf_deadband": 0.05},
}


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        with open(CONFIG_JSON) as f:
            saved = json.load(f)
        for k, v in saved.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    except Exception:
        pass
    return cfg


CONFIG = load_config()
WEIGHTS = CONFIG["weights"]
LEDGER = os.path.join(BASE, "ta_calls.jsonl")
TRADES_LEDGER = os.path.join(BASE, "ta_trades.jsonl")
REPORT_DIR = os.path.join(BASE, "ta_reports")

BIAS_VALUE = {"Bullish": 1, "Bearish": -1, "Neutral": 0}


# ---------------------------------------------------------------- indicators
def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def rsi_wilder(close, n=14):
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1.0 / n, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / n, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    out = 100.0 - 100.0 / (1.0 + rs)
    return out.fillna(100.0)  # no losses at all -> RSI 100


def macd(close, fast=12, slow=26, signal=9):
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False).mean()
    return line, sig, line - sig


def atr_wilder(df, n=14):
    prev_close = df["Close"].shift(1)
    tr = pd.concat(
        [
            df["High"] - df["Low"],
            (df["High"] - prev_close).abs(),
            (df["Low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1.0 / n, adjust=False).mean()


def kdj(df, n=9):
    """KDJ (standard Chinese-market formulation).

    RSV = (Close - LLV_n) / (HHV_n - LLV_n) * 100 over the last n bars;
    K = (2/3)*K_prev + (1/3)*RSV; D = (2/3)*D_prev + (1/3)*K;
    J = 3K - 2D. K and D are seeded at 50 and hold at the seed until the
    first full RSV window exists. Returns (K, D, J) series.
    """
    low_n = df["Low"].rolling(n).min()
    high_n = df["High"].rolling(n).max()
    rng = (high_n - low_n).replace(0.0, np.nan)
    rsv = (df["Close"] - low_n) / rng * 100.0
    k_vals, d_vals, j_vals = [], [], []
    k = d = 50.0
    for v in rsv:
        if v is not None and not pd.isna(v):
            k = (2.0 / 3.0) * k + (1.0 / 3.0) * float(v)
            d = (2.0 / 3.0) * d + (1.0 / 3.0) * k
        k_vals.append(k)
        d_vals.append(d)
        j_vals.append(3.0 * k - 2.0 * d)
    idx = df.index
    return (pd.Series(k_vals, index=idx), pd.Series(d_vals, index=idx),
            pd.Series(j_vals, index=idx))


def pct_b(close, n=20, k=2.0):
    mid = close.rolling(n).mean()
    sd = close.rolling(n).std(ddof=0)
    upper, lower = mid + k * sd, mid - k * sd
    width = (upper - lower).replace(0.0, np.nan)
    return (close - lower) / width


def last(series):
    """Last non-NaN value of a series, or None."""
    if series is None or len(series) == 0:
        return None
    v = series.iloc[-1]
    return None if (v is None or (isinstance(v, float) and math.isnan(v))) else float(v)


# ------------------------------------------------------------- price action
def pivot_points(df, left=5, right=5):
    """Fractal swing pivots WITH bar positions (same extremum rule as
    swing_points). Returns (highs, lows): chronological lists of
    (bar_index, price)."""
    highs = df["High"].to_numpy(dtype=float)
    lows = df["Low"].to_numpy(dtype=float)
    ph, pl = [], []
    for i in range(left, len(df) - right):
        seg_h = highs[i - left:i + right + 1]
        seg_l = lows[i - left:i + right + 1]
        if highs[i] >= seg_h.max() and (seg_h == highs[i]).sum() == 1:
            ph.append((i, float(highs[i])))
        if lows[i] <= seg_l.min() and (seg_l == lows[i]).sum() == 1:
            pl.append((i, float(lows[i])))
    return ph, pl


def _structure_class(highs, lows):
    """Swing structure from the last two pivot highs and lows:
    HH/HL bullish, LH/LL bearish, anything else mixed."""
    if len(highs) < 2 or len(lows) < 2:
        return None
    h = [p for _, p in highs[-2:]]
    l = [p for _, p in lows[-2:]]
    if h[1] > h[0] and l[1] > l[0]:
        return "HH/HL"
    if h[1] < h[0] and l[1] < l[0]:
        return "LH/LL"
    return "mixed"


STRUCT_DIR = {"HH/HL": 1, "LH/LL": -1, "mixed": 0}

CANDLE_LABEL = {"bullish_engulfing": "Bullish engulfing",
                "bearish_engulfing": "Bearish engulfing",
                "hammer": "Hammer", "shooting_star": "Shooting star"}
CHART_LABEL = {"double_bottom": "Double bottom",
               "double_top": "Double top",
               "range_break_up": "Range breakout up",
               "range_break_down": "Range breakdown down"}
CHART_DIR = {"double_bottom": 1, "range_break_up": 1,
             "double_top": -1, "range_break_down": -1}


def _candle_pattern(df, e20_last):
    """Latest completed bar's candlestick pattern. Returns (kind, dir)
    or (None, 0). Hammer needs a preceding down-move (close below
    EMA20 or a negative 5-bar return); shooting star mirrors."""
    if len(df) < 6:
        return None, 0
    o = df["Open"].to_numpy(dtype=float)
    h = df["High"].to_numpy(dtype=float)
    l = df["Low"].to_numpy(dtype=float)
    c = df["Close"].to_numpy(dtype=float)
    o1, h1, l1, c1 = o[-1], h[-1], l[-1], c[-1]
    o0, c0 = o[-2], c[-2]
    body = abs(c1 - o1)
    rng = h1 - l1
    if rng <= 0:
        return None, 0
    upper = h1 - max(o1, c1)
    lower = min(o1, c1) - l1
    ret5 = (c1 / c[-6] - 1.0) if c[-6] else 0.0
    if c0 < o0 and c1 > o1 and o1 <= c0 and c1 >= o0:
        return "bullish_engulfing", 1
    if c0 > o0 and c1 < o1 and o1 >= c0 and c1 <= o0:
        return "bearish_engulfing", -1
    # "Small" opposite wick: at most a quarter of the bar's range and
    # no bigger than the body (seed allowance when the body is ~zero).
    small_up = upper <= 0.25 * rng and (body == 0 or upper <= body)
    small_dn = lower <= 0.25 * rng and (body == 0 or lower <= body)
    down_move = (e20_last is not None and c1 < e20_last) or ret5 < 0
    up_move = (e20_last is not None and c1 > e20_last) or ret5 > 0
    if lower >= 2 * body and lower > 0 and small_up and down_move:
        return "hammer", 1
    if upper >= 2 * body and upper > 0 and small_dn and up_move:
        return "shooting_star", -1
    return None, 0


def _chart_pattern(df, ph, pl, atr_v, support, resistance,
                   vol_ratio=None):
    """Double bottom/top from pivots (two swing lows/highs within
    pa_double_tol_pct, >= pa_double_min_bars apart, with an intervening
    counter-pivot as neckline) and the 20-bar range break. A fresh
    break = latest close beyond the neckline / range bound by more
    than pa_break_atr_mult x ATR. A completed double pattern without
    the break is display-only. Returns {kind, fresh_break, scored}
    or None. Volume gate (2026-11-29, mirroring the candlestick
    rule): a fresh break only scores when the break bar's own
    timeframe volume ratio >= pa_candle_vol_min; below that the
    break is display-only ("light vol") — scored carries that."""
    if atr_v is None or len(df) < 25:
        return None
    vol_ok = bool(vol_ratio is not None
                  and vol_ratio >= CONFIG.get("pa_candle_vol_min", 1.2))
    close = float(df["Close"].iloc[-1])
    tol = CONFIG.get("pa_double_tol_pct", 2.0) / 100.0
    min_bars = int(CONFIG.get("pa_double_min_bars", 5))
    brk = CONFIG.get("pa_break_atr_mult", 0.25) * atr_v
    double = None
    # The pattern is formed by two ADJACENT pivot lows (the most recent
    # pair); scan pairs from the newest backwards, take the first hit.
    best = None
    for j in range(len(pl) - 1, 0, -1):
        (ij, pj), (ii, pi) = pl[j], pl[j - 1]
        if ij - ii < min_bars or abs(pi - pj) > tol * min(pi, pj):
            continue
        neck = [p for (ix, p) in ph if ii < ix < ij]
        if neck:
            best = ("double_bottom", max(neck))
            break
    if best:
        kind, neckline = best
        fb = bool(close > neckline + brk)
        double = {"kind": kind, "fresh_break": fb,
                  "scored": bool(fb and vol_ok)}
    else:
        best = None
        for j in range(len(ph) - 1, 0, -1):
            (ij, pj), (ii, pi) = ph[j], ph[j - 1]
            if ij - ii < min_bars or abs(pi - pj) > tol * min(pi, pj):
                continue
            neck = [p for (ix, p) in pl if ii < ix < ij]
            if neck:
                best = ("double_top", min(neck))
                break
        if best:
            kind, neckline = best
            fb = bool(close < neckline - brk)
            double = {"kind": kind, "fresh_break": fb,
                      "scored": bool(fb and vol_ok)}
    rng_break = None
    if resistance is not None and close > resistance + brk:
        rng_break = {"kind": "range_break_up", "fresh_break": True,
                     "scored": vol_ok}
    elif support is not None and close < support - brk:
        rng_break = {"kind": "range_break_down", "fresh_break": True,
                     "scored": vol_ok}
    if double and double["fresh_break"]:
        return double
    if rng_break:
        return rng_break
    return double


def _gap(df, atr_v, vol_ratio=None):
    """Latest bar's gap: the bar opens beyond the prior bar's range by
    >= pa_gap_atr_mult x ATR (any bar whose low clears the prior high
    qualifies through its open). Held = the bar never traded back into
    the prior range; filled = it re-entered intraday (scores 0).
    Returns {dir, held, scored} or None. Volume gate (2026-11-29,
    mirroring the candlestick rule): a held gap only scores when the
    gap bar's own timeframe volume ratio >= pa_candle_vol_min; below
    that it is display-only ("light vol") — scored carries that."""
    if atr_v is None or len(df) < 2:
        return None
    vol_ok = bool(vol_ratio is not None
                  and vol_ratio >= CONFIG.get("pa_candle_vol_min", 1.2))
    o = float(df["Open"].iloc[-1])
    h = float(df["High"].iloc[-1])
    l = float(df["Low"].iloc[-1])
    ph_ = float(df["High"].iloc[-2])
    pl_ = float(df["Low"].iloc[-2])
    need = CONFIG.get("pa_gap_atr_mult", 0.5) * atr_v
    if o > ph_ and (o - ph_) >= need:
        held = bool(l > ph_)
        return {"dir": "up", "held": held,
                "scored": bool(held and vol_ok)}
    if o < pl_ and (pl_ - o) >= need:
        held = bool(h < pl_)
        return {"dir": "down", "held": held,
                "scored": bool(held and vol_ok)}
    return None


def _fvg(df, atr_v, lookback=None):
    """Fair value gaps (ICT): a 3-bar imbalance where bar[i-2].high <
    bar[i].low (bullish) leaves an untraded zone. A later bar trading
    through the far edge fills it; entering the zone without crossing
    the far edge is partial mitigation. Display-only. Keeps the
    NEAREST unfilled/partial bullish zone at-or-below price and the
    NEAREST unfilled/partial bearish zone at-or-above price, looking
    back `lookback` bars (default pa_fvg_lookback; the weekly scan
    passes pa_fvg_lookback_weekly — 156 — since 2026-12-05, after a
    virgin Sep-2025 GOOG zone at $215 sat just outside the 60-bar
    window). Also keeps below_virgin / above_virgin: the nearest
    NEVER-TOUCHED (0% filled) zone on each side when it is not
    already the stored nearest — the deep-retest target a nearer
    partially-filled zone would otherwise hide. Significance bars
    (John, 2026-11-28 — ignore small/insignificant gaps): the zone
    must be at least pa_fvg_min_width_atr x ATR wide, AND the middle
    (displacement) bar that created it must itself have a true range
    of at least pa_fvg_displacement_atr x ATR — an FVG is born from
    an impulsive move, not a slow drift. Returns {below, above,
    below_virgin, above_virgin} of {low, high, partial, filled_pct,
    bars_ago} or None."""
    empty = {"below": None, "above": None,
             "below_virgin": None, "above_virgin": None}
    if atr_v is None or len(df) < 3:
        return empty
    h = df["High"].to_numpy(dtype=float)
    l = df["Low"].to_numpy(dtype=float)
    c = df["Close"].to_numpy(dtype=float)
    n = len(df)
    price = float(df["Close"].iloc[-1])
    min_w = CONFIG.get("pa_fvg_min_width_atr", 0.5) * atr_v
    min_disp = CONFIG.get("pa_fvg_displacement_atr", 1.0) * atr_v
    start = max(2, n - int(lookback or CONFIG.get("pa_fvg_lookback", 60)))

    def candidates(bullish):
        out = []
        for i in range(start, n):
            if bullish:
                lo, hi = h[i - 2], l[i]
            else:
                lo, hi = h[i], l[i - 2]
            if hi - lo < min_w:
                continue
            # Displacement bar = the middle bar (i-1); its true range
            # uses the same Wilder TR definition as atr_wilder.
            m = i - 1
            tr_m = max(h[m] - l[m], abs(h[m] - c[m - 1]),
                       abs(l[m] - c[m - 1]))
            if tr_m < min_disp:
                continue
            filled = False
            deepest = None
            for j in range(i + 1, n):
                if bullish:
                    if l[j] <= lo:
                        filled = True
                        break
                    if l[j] < hi:
                        deepest = l[j] if deepest is None else min(deepest, l[j])
                else:
                    if h[j] >= hi:
                        filled = True
                        break
                    if h[j] > lo:
                        deepest = h[j] if deepest is None else max(deepest, h[j])
            if filled:
                continue
            if deepest is None:
                pct = 0
            elif bullish:
                pct = int(round((hi - deepest) / (hi - lo) * 100))
            else:
                pct = int(round((deepest - lo) / (hi - lo) * 100))
            out.append({"low": round(float(lo), 2),
                        "high": round(float(hi), 2),
                        "partial": bool(deepest is not None),
                        "filled_pct": pct,
                        "bars_ago": int(n - 1 - i)})
        return out

    bel = [z for z in candidates(True) if z["low"] < price]
    abv = [z for z in candidates(False) if z["high"] > price]
    below = max(bel, key=lambda z: z["high"]) if bel else None
    above = min(abv, key=lambda z: z["low"]) if abv else None

    def _virgin(zones, nearest, pick):
        virg = [z for z in zones if z["filled_pct"] == 0]
        if not virg:
            return None
        z = pick(virg)
        if nearest and z["low"] == nearest["low"] \
                and z["high"] == nearest["high"]:
            return None
        return z

    return {"below": below, "above": above,
            "below_virgin": _virgin(bel, below,
                                    lambda zs: max(zs, key=lambda z: z["high"])),
            "above_virgin": _virgin(abv, above,
                                    lambda zs: min(zs, key=lambda z: z["low"]))}


def _divergence(df, rsi_s, ph, pl):
    """RSI divergence at the fractal swing pivots (weekly + daily
    only). Bearish: the latest swing high is at or above the prior
    swing high while RSI at the latest pivot is at least
    pa_div_rsi_min points LOWER than RSI at the prior pivot.
    Bullish mirrors at the swing lows (equal-or-lower low, RSI at
    least pa_div_rsi_min points HIGHER). The latest pivot must sit
    within the last pa_div_recent_bars bars. Returns (kind,
    pivot_price): kind is "bearish", "bullish" or None and
    pivot_price is the divergent pivot's price (the latest swing
    high for bearish, the latest swing low for bullish) — the
    warning layer uses it to retire a signal once price has moved
    past the spent gate away from the pivot (the move already
    happened; John, 2026-11-28). When both fire, the side whose
    latest pivot is more recent wins."""
    n = len(df)
    if n < 10:
        return None, None
    min_gap = float(CONFIG.get("pa_div_rsi_min", 2.0))
    recent = int(CONFIG.get("pa_div_recent_bars", 10))

    def rsi_at(i):
        try:
            v = rsi_s.iloc[i]
        except Exception:
            return None
        return None if (v is None or pd.isna(v)) else float(v)

    bear = bull = None
    bear_px = bull_px = None
    if len(ph) >= 2:
        (i0, p0), (i1, p1) = ph[-2], ph[-1]
        r0, r1 = rsi_at(i0), rsi_at(i1)
        if (i1 >= n - recent and p1 >= p0
                and r0 is not None and r1 is not None
                and r0 - r1 >= min_gap):
            bear = i1
            bear_px = float(p1)
    if len(pl) >= 2:
        (i0, p0), (i1, p1) = pl[-2], pl[-1]
        r0, r1 = rsi_at(i0), rsi_at(i1)
        if (i1 >= n - recent and p1 <= p0
                and r0 is not None and r1 is not None
                and r1 - r0 >= min_gap):
            bull = i1
            bull_px = float(p1)
    if bear is not None and bull is not None:
        return ("bearish", bear_px) if bear >= bull else ("bullish", bull_px)
    if bear is not None:
        return "bearish", bear_px
    if bull is not None:
        return "bullish", bull_px
    return None, None


def _div_spent_frac(ind):
    """The divergence spent gate as a price fraction, for ONE
    timeframe's indicator dict (2026-11-29, ATR-scaled — replacing
    the fixed pa_div_spent_pct 15%): pa_div_spent_atr_mult x that
    timeframe's own ATR%, floored at pa_div_spent_floor_pct so a
    calm chart doesn't get a degenerate gate, and capped at
    pa_div_spent_cap_pct so a very volatile chart's gate stays
    bounded (2026-11-29). A divergence is live while price remains
    within this fraction of its pivot."""
    ap = (ind or {}).get("atr_pct")
    floor = CONFIG.get("pa_div_spent_floor_pct", 5.0)
    cap = CONFIG.get("pa_div_spent_cap_pct", 25.0)
    pct = max(floor, CONFIG.get("pa_div_spent_atr_mult", 3.0) * ap) \
        if ap else floor
    return min(pct, cap) / 100.0


def _div_live(ind, kind, price):
    """Is a divergence on ONE timeframe's indicator dict still live
    (unspent)? Bullish: price still within the spent gate ABOVE the
    divergent pivot low; bearish mirrors below the pivot high. Once
    price has moved past the gate, the warned-about move already
    happened and the signal retires (John, 2026-11-28; ATR-scaled
    gate 2026-11-29: _div_spent_frac). Shared by the divergence
    warning, the turnaround watch and the alignment counter so all
    three retire a divergence at the same price."""
    if ind.get("divergence") != kind:
        return False
    pp = ind.get("div_pivot_price")
    if pp is None or price is None:
        return True
    _spent = _div_spent_frac(ind)
    if kind == "bearish":
        return price >= pp * (1.0 - _spent)
    return price <= pp * (1.0 + _spent)


def tf_indicators(df, with_sma200, tf=None):
    """Indicator snapshot for one timeframe's OHLCV frame."""
    close = df["Close"]
    out = {"bars": int(len(df))}
    e20, e50 = ema(close, 20), ema(close, 50)
    out["ema20"] = last(e20)
    out["ema50"] = last(e50)
    out["ema50_slope"] = None
    if len(e50.dropna()) > 5:
        a, b = e50.iloc[-1], e50.iloc[-6]
        if not (pd.isna(a) or pd.isna(b)):
            out["ema50_slope"] = "up" if a > b else ("down" if a < b else "flat")
    out["sma200"] = last(close.rolling(200).mean()) if with_sma200 else None
    rsi_s = rsi_wilder(close)
    out["rsi"] = last(rsi_s)
    out["rsi_prev"] = (
        float(rsi_s.iloc[-2]) if len(rsi_s) > 1 and not pd.isna(rsi_s.iloc[-2]) else None
    )
    # Last 3 RSI values, oldest first (turnaround sign 3 needs the path).
    out["rsi_tail"] = [
        (float(v) if not pd.isna(v) else None) for v in rsi_s.iloc[-3:]
    ]
    m_line, m_sig, m_hist = macd(close)
    out["macd_hist"] = last(m_hist)
    out["macd_hist_prev"] = (
        float(m_hist.iloc[-2]) if len(m_hist) > 1 and not pd.isna(m_hist.iloc[-2]) else None
    )
    out["macd_above_signal"] = None
    if len(m_line) and not pd.isna(m_line.iloc[-1]) and not pd.isna(m_sig.iloc[-1]):
        out["macd_above_signal"] = bool(m_line.iloc[-1] > m_sig.iloc[-1])
    pb_s = pct_b(close)
    out["pct_b"] = last(pb_s)
    out["pct_b_prev"] = (
        float(pb_s.iloc[-2]) if len(pb_s) > 1 and not pd.isna(pb_s.iloc[-2]) else None
    )
    k_s, d_s, j_s = kdj(df, int(CONFIG.get("kdj_period", 9)))
    # Fresh K-crosses-above-D on the latest bar or the one before it
    # (turnaround sign 1). K/D hold at the 50 seed until the first full
    # RSV window, so early "crosses" off the seed are not real signals:
    # require the cross bar to be past the seed window.
    cross_up = False
    cross_down = False
    n_k = len(k_s)
    seed_end = int(CONFIG.get("kdj_period", 9))
    for i in (n_k - 1, n_k - 2):
        if i >= max(1, seed_end):
            a_k, a_d = float(k_s.iloc[i]), float(d_s.iloc[i])
            b_k, b_d = float(k_s.iloc[i - 1]), float(d_s.iloc[i - 1])
            if a_k > a_d and b_k <= b_d:
                cross_up = True
            if a_k < a_d and b_k >= b_d:
                cross_down = True
            if cross_up and cross_down:
                break
    out["kdj_cross_up_recent"] = cross_up
    # Fresh K-crosses-below-D, same window/seed rule as the up
    # cross (alignment counter family 1, down side; the
    # turnaround watch only ever needed the up cross).
    out["kdj_cross_down_recent"] = cross_down
    kv, dv, jv = last(k_s), last(d_s), last(j_s)
    out["kdj_k"] = round(kv, 1) if kv is not None else None
    out["kdj_d"] = round(dv, 1) if dv is not None else None
    out["kdj_j"] = round(jv, 1) if jv is not None else None
    out["k_above_d"] = (
        bool(kv > dv) if (kv is not None and dv is not None) else None)
    atr_s = atr_wilder(df)
    out["atr"] = last(atr_s)
    out["atr_pct"] = (
        out["atr"] / float(close.iloc[-1]) * 100.0 if out["atr"] else None
    )
    # Rank of the latest ATR% within the past year of bars (mirrors the
    # bw_pct_rank_1y computation in main): 100 = most volatile in a year.
    atr_pct_s = (atr_s / close * 100.0).dropna().tail(252)
    out["atr_pct_rank_1y"] = (
        float((atr_pct_s.iloc[:-1] <= atr_pct_s.iloc[-1]).mean() * 100.0)
        if len(atr_pct_s) >= 60 else None
    )
    if "Volume" in df and len(df) >= 21:
        vol = df["Volume"]
        avg20 = vol.iloc[-21:-1].mean()
        out["vol_ratio"] = float(vol.iloc[-1] / avg20) if avg20 and avg20 > 0 else None
    else:
        out["vol_ratio"] = None
    # Nearest swing support/resistance: 20-bar low/high excluding the last bar.
    if len(df) >= 21:
        window = df.iloc[-21:-1]
        out["support"] = float(window["Low"].min())
        out["resistance"] = float(window["High"].max())
    else:
        out["support"] = out["resistance"] = None
    out["close"] = float(close.iloc[-1])
    out["open"] = float(df["Open"].iloc[-1]) if "Open" in df else None
    # Last bar's direction: +1 up / -1 down / 0 flat vs the previous close.
    if len(close) > 1 and not pd.isna(close.iloc[-2]):
        a, b = float(close.iloc[-1]), float(close.iloc[-2])
        out["close_dir"] = 1 if a > b else (-1 if a < b else 0)
    else:
        out["close_dir"] = None
    # ---- price action (John, 2026-11-28). Swing structure is computed
    # on every timeframe; candlesticks, chart patterns, gaps and fair
    # value gaps are weekly + daily only (4H fields stay null).
    ph, pl = pivot_points(df)
    out["structure"] = _structure_class(ph, pl)
    out["structure_flip"] = False
    if out["structure"] in ("HH/HL", "LH/LL"):
        # Previous classification: drop the single most recent pivot
        # (of either kind) and reclassify.
        allp = [(i, "h") for i, _ in ph] + [(i, "l") for i, _ in pl]
        if allp:
            _, lk = max(allp)
            prev = _structure_class(ph[:-1] if lk == "h" else ph,
                                    pl[:-1] if lk == "l" else pl)
            out["structure_flip"] = bool(
                prev is not None and prev != out["structure"])
    out["candle_pattern"] = None
    out["chart_pattern"] = None
    out["gap"] = None
    out["fvg"] = {"below": None, "above": None,
                  "below_virgin": None, "above_virgin": None}
    out["divergence"] = None
    out["div_pivot_price"] = None
    if tf in ("weekly", "daily"):
        kind, cdir = _candle_pattern(df, out.get("ema20"))
        if kind:
            vr = out.get("vol_ratio")
            # Candle x volume: the pattern scores only when its own
            # timeframe's volume ratio clears pa_candle_vol_min;
            # below that it is display-only ("light vol").
            scored = bool(vr is not None
                          and vr >= CONFIG.get("pa_candle_vol_min", 1.2))
            out["candle_pattern"] = {
                "kind": kind, "dir": cdir,
                "vol_ratio": (round(vr, 2) if vr is not None else None),
                "scored": scored}
        out["chart_pattern"] = _chart_pattern(
            df, ph, pl, out.get("atr"), out.get("support"),
            out.get("resistance"), out.get("vol_ratio"))
        out["gap"] = _gap(df, out.get("atr"), out.get("vol_ratio"))
        out["fvg"] = _fvg(df, out.get("atr"),
                          lookback=(CONFIG.get("pa_fvg_lookback_weekly", 156)
                                    if tf == "weekly" else None))
        out["divergence"], out["div_pivot_price"] = _divergence(
            df, rsi_s, ph, pl)
    return out


# ------------------------------------------------------------------- biasing
def timeframe_bias(ind, tf=None):
    """Transparent per-timeframe bias from trend + momentum + band position.

    Score components (points; cutoffs live in ta_config.json):
      trend:    price vs EMA50 +/-1 | EMA20 vs EMA50 +/-1 | EMA50 slope +/-1
      momentum: RSI >=rsi_strong +1, >=rsi_mild +0.5, >=rsi_weak -0.5, else -1
                MACD histogram sign +/-1, histogram rising/falling +/-0.5
                KDJ scored on weekly + daily only (John, 2026-11-28):
                K>D +kdj_points, K<D -kdj_points; J >= j_high -0.5
                (overbought), J <= j_low +0.5 (oversold). The 4H score
                never includes KDJ and its notes never cite it.
      band:     %B >= pct_b_threshold +0.5, below it -0.5
      volume:   DAILY timeframe ONLY — when the daily bar's volume ratio
                (last volume / 20-day average) is >= vol_confirm_threshold,
                the bar's own direction is confirmed: +vol_confirm_points
                for an up close, -vol_confirm_points for a down close.
                Weekly and 4H scores never get this component.
      anchor:   DAILY timeframe ONLY — price above the daily SMA200
                +sma200_points, below it -sma200_points; no SMA200
                (insufficient history) scores 0.
      rel str:  DAILY timeframe ONLY — RS (the stock's 20-trading-day
                return minus SPY's, stashed on the indicator dict as
                rs20): >= +rs_threshold_pct +rs_points,
                <= -rs_threshold_pct -rs_points.
      price action: swing structure HH/HL +pa_structure_points, LH/LL
                -pa_structure_points (all timeframes, from fractal
                pivots). Weekly + daily only: a candlestick pattern
                +/-pa_candle_points ONLY when that timeframe's volume
                ratio >= pa_candle_vol_min (else display-only, noted as
                light volume); a fresh chart-pattern break
                +/-pa_chart_points and a held gap +/-pa_gap_points
                under the SAME volume gate (2026-11-29 — below
                pa_candle_vol_min both are display-only, noted as
                light volume; filled gaps score 0). Fair value gaps
                never score.
    Bias: score >= +bias_cutoff Bullish, <= -bias_cutoff Bearish, else Neutral.
    Returns (bias, score, notes) where notes name the decisive signals.
    """
    score = 0.0
    notes = []
    price, e20, e50 = ind["close"], ind.get("ema20"), ind.get("ema50")
    if e50 is not None:
        if price > e50:
            score += 1; notes.append("above EMA50")
        else:
            score -= 1; notes.append("below EMA50")
    if e20 is not None and e50 is not None:
        if e20 > e50:
            score += 1; notes.append("EMA20>EMA50")
        else:
            score -= 1; notes.append("EMA20<EMA50")
    slope = ind.get("ema50_slope")
    if slope == "up":
        score += 1; notes.append("EMA50 rising")
    elif slope == "down":
        score -= 1; notes.append("EMA50 falling")
    rsi = ind.get("rsi")
    if rsi is not None:
        if rsi >= CONFIG["rsi_strong"]:
            score += 1; notes.append(f"RSI {rsi:.0f} strong")
        elif rsi >= CONFIG["rsi_mild"]:
            score += 0.5; notes.append(f"RSI {rsi:.0f}")
        elif rsi >= CONFIG["rsi_weak"]:
            score -= 0.5; notes.append(f"RSI {rsi:.0f}")
        else:
            score -= 1; notes.append(f"RSI {rsi:.0f} weak")
    hist, hist_prev = ind.get("macd_hist"), ind.get("macd_hist_prev")
    if hist is not None:
        score += 1 if hist > 0 else -1
        if hist_prev is not None:
            if hist > hist_prev:
                score += 0.5; notes.append("MACD hist rising")
            elif hist < hist_prev:
                score -= 0.5; notes.append("MACD hist falling")
    # KDJ scored on weekly + daily only (John, 2026-11-28): on 4H the
    # K/D/J values are still computed and stored, but contribute nothing
    # to the score and are never cited in the notes.
    kk, dd, jj = ind.get("kdj_k"), ind.get("kdj_d"), ind.get("kdj_j")
    if tf in ("weekly", "daily") and kk is not None and dd is not None:
        kpts = CONFIG.get("kdj_points", 0.5)
        if kk > dd:
            score += kpts; notes.append("KDJ K>D")
        elif kk < dd:
            score -= kpts; notes.append("KDJ K<D")
        if jj is not None:
            if jj >= CONFIG.get("j_high", 100):
                score -= 0.5; notes.append(f"KDJ J>{CONFIG.get('j_high', 100):.0f} overbought")
            elif jj <= CONFIG.get("j_low", 0):
                score += 0.5; notes.append(f"KDJ J<{CONFIG.get('j_low', 0):.0f} oversold")
    pb = ind.get("pct_b")
    if pb is not None:
        score += 0.5 if pb >= CONFIG["pct_b_threshold"] else -0.5
    if tf == "daily":
        # 200-day trend anchor (daily only): the primary-trend filter.
        s200 = ind.get("sma200")
        if s200 is not None:
            pts = CONFIG.get("sma200_points", 0.5)
            if price > s200:
                score += pts; notes.append("above 200-day SMA")
            elif price < s200:
                score -= pts; notes.append("below 200-day SMA")
        # Relative strength vs SPY (daily only): the stock's
        # 20-trading-day return minus SPY's, computed in
        # analyze_ticker and stashed on the indicator dict.
        rs = ind.get("rs20")
        if rs is not None:
            thr = CONFIG.get("rs_threshold_pct", 8)
            pts = CONFIG.get("rs_points", 0.5)
            if rs >= thr:
                score += pts; notes.append(f"RS {rs:+.0f}% vs SPY")
            elif rs <= -thr:
                score -= pts; notes.append(f"RS {rs:+.0f}% vs SPY")
        # Volume confirmation (daily only): a high-volume daily bar
        # confirms its own direction.
        vr = ind.get("vol_ratio")
        direction = ind.get("close_dir")
        if (vr is not None and direction
                and vr >= CONFIG.get("vol_confirm_threshold", 1.5)):
            pts = CONFIG.get("vol_confirm_points", 0.5)
            if direction > 0:
                score += pts
                notes.append(f"vol {vr:.1f}× confirms up-move")
            else:
                score -= pts
                notes.append(f"vol {vr:.1f}× confirms down-move")
    # Price action (John, 2026-11-28): swing structure on every
    # timeframe; candlesticks / chart patterns / gaps weekly + daily.
    sdir = STRUCT_DIR.get(ind.get("structure") or "", 0)
    if sdir:
        score += sdir * CONFIG.get("pa_structure_points", 1.0)
        notes.append(f"structure {ind['structure']}")
    if tf in ("weekly", "daily"):
        cp = ind.get("candle_pattern")
        if cp:
            label = cp["kind"].replace("_", " ")
            if cp.get("scored"):
                score += cp["dir"] * CONFIG.get("pa_candle_points", 0.5)
                notes.append(label)
            else:
                notes.append(f"{label} on light volume — not scored")
        ch = ind.get("chart_pattern")
        if ch and ch.get("fresh_break"):
            label = ch["kind"].replace("_", " ") + " break"
            if ch.get("scored", True):
                score += (CHART_DIR.get(ch["kind"], 0)
                          * CONFIG.get("pa_chart_points", 0.5))
                notes.append(label)
            else:
                notes.append(f"{label} on light volume — not scored")
        gp = ind.get("gap")
        if gp and gp.get("held"):
            if gp.get("scored", True):
                score += ((1 if gp["dir"] == "up" else -1)
                          * CONFIG.get("pa_gap_points", 0.5))
                notes.append(f"gap {gp['dir']} held")
            else:
                notes.append(f"gap {gp['dir']} held on light volume "
                             "— not scored")
    cut = CONFIG["bias_cutoff"]
    bias = "Bullish" if score >= cut else ("Bearish" if score <= -cut else "Neutral")
    return bias, score, notes


def overall_call(biases):
    """Weighted vote (weights from ta_config.json). >=call_cutoff Up.

    Missing-timeframe renormalization (2026-11-29): when a timeframe
    is absent (e.g. no weekly history for a recent listing), the
    cutoff scales by available weight / total weight, so a name with
    only daily + 4H (weights 2+1 of 6) faces an effective cutoff of
    call_cutoff x 0.5 instead of needing both remaining timeframes
    at full weight to leave Sideways. Per-timeframe bias labels are
    unaffected; the returned vote is the raw weighted sum."""
    total = sum(WEIGHTS[tf] * BIAS_VALUE[b] for tf, b in biases.items())
    avail = sum(WEIGHTS[tf] for tf in biases)
    tot_w = sum(WEIGHTS.values())
    cut = CONFIG["call_cutoff"] * (avail / tot_w) if tot_w else CONFIG["call_cutoff"]
    if total >= cut:
        return "Up", total
    if total <= -cut:
        return "Down", total
    return "Sideways", total


def build_hl(r):
    """Out-of-the-ordinary highlights for one stock (drives popup/report
    coloring and chat markers). All thresholds mirror ta_config.json."""
    tfs = r["timeframes"]

    def per(fn):
        return {tf: fn(tfs.get(tf) or {}) for tf in ("weekly", "daily", "4h")}

    def rsi_ex(ind):
        v = ind.get("rsi")
        if v is None:
            return None
        return "os" if v < 30 else ("ob" if v > 70 else None)

    def j_ex(ind):
        v = ind.get("kdj_j")
        if v is None:
            return None
        if v >= CONFIG.get("j_high", 100):
            return "ob"
        if v <= CONFIG.get("j_low", 0):
            return "os"
        return None

    def band(ind):
        v = ind.get("pct_b")
        if v is None:
            return None
        return "up" if v > 1 else ("down" if v < 0 else None)

    def flip(ind):
        h, hp = ind.get("macd_hist"), ind.get("macd_hist_prev")
        return bool(h is not None and hp is not None and (h > 0) != (hp > 0))

    def fvg_near_tf(ind):
        fv = ind.get("fvg") or {}
        atr_v, price_v = ind.get("atr"), r.get("price")
        if atr_v is None or price_v is None:
            return False
        lim = CONFIG.get("pa_fvg_near_atr_mult", 0.5) * atr_v
        for z in (fv.get("below"), fv.get("above")):
            if not z:
                continue
            if z["low"] <= price_v <= z["high"]:
                return True
            if min(abs(price_v - z["low"]), abs(price_v - z["high"])) <= lim:
                return True
        return False

    biases = r["biases"]
    aligned = None
    if biases.get("weekly") == biases.get("daily") == biases.get("4h"):
        if biases.get("weekly") == "Bullish":
            aligned = "up"
        elif biases.get("weekly") == "Bearish":
            aligned = "down"
    d = tfs.get("daily") or {}
    vr = d.get("vol_ratio")
    if vr is not None and vr >= 2.0:
        vol_tier = 2
    elif vr is not None and vr >= CONFIG.get("vol_confirm_threshold", 1.5):
        vol_tier = 1
    else:
        vol_tier = 0
    price, trig = r.get("price"), r.get("sell_trigger")
    prox = ((price - trig) / trig * 100.0) if (price and trig) else None
    # Danger band (ATR-scaled 2026-11-29, replacing the hardcoded
    # 2%): price within trigger_danger_atr_mult x daily ATR above
    # the exit trigger — the sr_near yardstick, so the band scales
    # with the stock's own volatility. Already below the trigger
    # counts (the distance is negative). Without a daily ATR, only
    # an actual breach counts.
    _datr = d.get("atr")
    if price and trig and _datr:
        trigger_danger = bool(
            (price - trig)
            <= CONFIG.get("trigger_danger_atr_mult", 0.5) * _datr)
    elif price and trig:
        trigger_danger = bool(price <= trig)
    else:
        trigger_danger = False
    zone = r.get("sell_zone") or {}
    rank = d.get("atr_pct_rank_1y")
    fa = r.get("fundamentals") or {}
    j_ext = per(j_ex)
    j_ext["4h"] = None  # KDJ ignored on the short TF (John, 2026-11-28): no J highlight
    return {
        "rsi_extreme": per(rsi_ex),
        "j_extreme": j_ext,
        "aligned": aligned,
        "vol_tier": vol_tier,
        "band_break": per(band),
        "trigger_proximity_pct": round(prox, 1) if prox is not None else None,
        "trigger_danger": trigger_danger,
        "in_sell_zone": bool(price is not None and zone.get("low") is not None
                             and price >= zone["low"]),
        "atr_extreme": bool(rank is not None and rank >= 90),
        "macd_flip": per(flip),
        "fund_conflict": bool(fa.get("sharp_conflict")),
        # Price action (candle/chart/gap/fvg are null on 4H by build).
        "structure_flip": per(lambda ind: bool(ind.get("structure_flip"))),
        "candle_pattern": per(lambda ind: ind.get("candle_pattern")),
        "chart_pattern": per(lambda ind: ind.get("chart_pattern")),
        "gap": per(lambda ind: ind.get("gap")),
        "divergence": per(lambda ind: ind.get("divergence")),
        "fvg": per(lambda ind: ind.get("fvg")),
        "fvg_near": per(fvg_near_tf),
        # Market context (John, 2026-11-28): RS vs SPY (the chip
        # threshold is applied by the renderers) and the earnings
        # proximity flag — both annotation/display only here.
        "rs20": r.get("rs20"),
        "earnings": ({"date": r["earnings_next"],
                      "in_days": r.get("earnings_in_days")}
                     if r.get("earnings_next") else None),
    }


def build_rationale(tfs, biases, price, short_lbl="4H"):
    """Short generated rationale naming the decisive signals."""
    bits = []
    w = tfs.get("weekly")
    if w:
        state = "uptrend intact" if biases["weekly"] == "Bullish" else (
            "downtrend" if biases["weekly"] == "Bearish" else "no weekly trend")
        bits.append(f"weekly {state}")
    d = tfs.get("daily")
    if d and d.get("rsi") is not None:
        r = d["rsi"]
        zone = "oversold" if r < 30 else ("weak" if r < 45 else ("firm" if r > 55 else "mid-range"))
        bits.append(f"daily RSI {r:.0f} {zone}")
        if d.get("macd_hist") is not None and d.get("macd_hist_prev") is not None:
            if d["macd_hist"] > 0 and d["macd_hist"] > d["macd_hist_prev"]:
                bits.append("daily MACD turning up")
            elif d["macd_hist"] < 0 and d["macd_hist"] < d["macd_hist_prev"]:
                bits.append("daily MACD deteriorating")
    h = tfs.get("4h")
    if h and h.get("macd_hist") is not None and h.get("macd_hist_prev") is not None:
        if h["macd_hist"] > h["macd_hist_prev"] and h["macd_hist"] > 0:
            bits.append(f"{short_lbl} MACD positive and rising")
        elif h["macd_hist"] < h["macd_hist_prev"] and h["macd_hist"] < 0:
            bits.append(f"{short_lbl} MACD negative and falling")
    if d and d.get("pct_b") is not None:
        if d["pct_b"] > 1:
            bits.append("daily above upper Bollinger band (extended)")
        elif d["pct_b"] < 0:
            bits.append("daily below lower Bollinger band (stretched)")
    if d and d.get("support") and d.get("resistance"):
        if price <= d["support"] * 1.02:
            bits.append("sitting on daily support")
        elif price >= d["resistance"] * 0.98:
            bits.append("pressing daily resistance")
    return ", ".join(bits)


# -------------------------------------------------------------------- fetch
def clean(df):
    if df is None or len(df) == 0:
        return None
    df = df.dropna(subset=["Close"])
    return df if len(df) else None


def bollinger_bandwidth(close, n=20, k=2.0):
    mid = close.rolling(n).mean()
    sd = close.rolling(n).std(ddof=0)
    return (2 * k * sd) / mid


def swing_points(df, left=5, right=5):
    """Fractal swing highs/lows on a frame (unique extremum over the
    left+right+1 window). Returns (swing_highs, swing_lows), sorted."""
    highs = df["High"].to_numpy(dtype=float)
    lows = df["Low"].to_numpy(dtype=float)
    sh, sl = [], []
    for i in range(left, len(df) - right):
        seg_h = highs[i - left:i + right + 1]
        seg_l = lows[i - left:i + right + 1]
        if highs[i] >= seg_h.max() and (seg_h == highs[i]).sum() == 1:
            sh.append(float(highs[i]))
        if lows[i] <= seg_l.min() and (seg_l == lows[i]).sum() == 1:
            sl.append(float(lows[i]))
    return sorted(set(sh)), sorted(set(sl))


def sell_levels(weekly_df, ind_weekly, daily_df, ind_daily, price):
    """Key sell area (WEEKLY-based) + protective exit trigger (daily).

    sell_zone: the overhead sell-into area, from the nearest WEEKLY
    swing resistance R up to R + 0.5x weekly ATR(14). R candidates are
    the fractal swing highs on weekly bars plus the 20-week resistance
    (the weekly frame's 20-bar high excluding the last bar). If price
    is already above that resistance, R is the next weekly swing high
    above price; if no swing high sits above price anywhere in the
    weekly history, R = price + 1x weekly ATR and the zone is flagged
    as an extension zone. (Switched from daily to weekly resistance
    2026-11-28 at John's request — the nearest daily ceilings sat too
    close to price after the selloff to be useful sell areas.)
    sell_trigger: UNCHANGED — the nearest daily swing support below
    price; a daily close below it invalidates the setup.
    Returns (sell_zone dict | None, sell_trigger float | None).
    """
    if price is None:
        return None, None
    # --- sell zone from WEEKLY resistance
    zone = None
    watr = (ind_weekly or {}).get("atr")
    if weekly_df is not None and watr:
        swing_highs, _ = swing_points(weekly_df)
        res20w = ind_weekly.get("resistance")
        above = [h for h in swing_highs if h > price]
        if res20w is not None and res20w > price:
            above.append(float(res20w))
        extension = False
        if above:
            r = min(above)
        else:
            r = price + watr
            extension = True
        zone = {"low": round(r, 2), "high": round(r + 0.5 * watr, 2),
                "extension": extension}
    # --- sell trigger from DAILY support (unchanged)
    trigger = None
    datr = (ind_daily or {}).get("atr")
    if daily_df is not None and datr:
        _, swing_lows = swing_points(daily_df)
        sup20 = ind_daily.get("support")
        below = [l for l in swing_lows if l < price]
        if sup20 is not None and sup20 < price:
            below.append(float(sup20))
        trigger = round(max(below), 2) if below else round(price - datr, 2)
    return zone, trigger


OPTIONS_CACHE = os.path.join(BASE, "options_cache.json")
_OPTIONS_CACHE_FILE = None


def _options_cache_file():
    global _OPTIONS_CACHE_FILE
    if _OPTIONS_CACHE_FILE is None:
        _OPTIONS_CACHE_FILE = DatedCacheFile(OPTIONS_CACHE)
    return _OPTIONS_CACHE_FILE


def _max_pain(calls, puts):
    """The strike (from the chain's own strikes) minimizing the total
    intrinsic payout to option holders at expiry:
    sum over strikes of callOI*max(0, S-K) + putOI*max(0, K-S)."""
    strikes = sorted(set(calls["strike"].tolist())
                     | set(puts["strike"].tolist()))
    if not strikes:
        return None
    idx = {k: i for i, k in enumerate(strikes)}
    K = np.array(strikes, dtype=float)
    coi = np.zeros(len(K))
    poi = np.zeros(len(K))
    for k, v in calls.groupby("strike")["openInterest"].sum().items():
        coi[idx[float(k)]] = 0.0 if pd.isna(v) else float(v)
    for k, v in puts.groupby("strike")["openInterest"].sum().items():
        poi[idx[float(k)]] = 0.0 if pd.isna(v) else float(v)
    S = K[:, None]
    payout = ((coi[None, :] * np.maximum(0.0, S - K[None, :])).sum(axis=1)
              + (poi[None, :] * np.maximum(0.0, K[None, :] - S)).sum(axis=1))
    return float(K[int(np.argmin(payout))])


def _pull_options(tk):
    """Raw option-chain pull: open interest by strike aggregated over
    every expiry within the next opt_window_days days (30 — John,
    2026-12-05, replacing the nearest-two-expiries window: with
    Mon/Wed/Fri weeklies two expiries could span 2-4 days, so big
    positioning just outside the window popped in at full size when
    the window rolled onto it — the META $680 case), plus max pain
    for the nearest expiry. When no expiry falls inside the window
    (illiquid names with sparse monthlies), the single nearest
    expiry is used so the walls do not vanish. Returns {"calls":
    [[strike, oi], ...], "puts": [...], "max_pain", "expiries",
    "total_oi", "window_days", "detail"} or None when there is no
    usable chain. "detail" keeps the per-expiry split the aggregate
    throws away — {"calls": {strike: {expiry: oi}}, "puts": {...}}
    — so each wall can name its dominant expiry (its shelf life)
    and the opposite side's OI at the same strike."""
    try:
        t = yf.Ticker(tk)
        all_exps = list(t.options or [])
    except Exception:
        return None
    if not all_exps:
        return None
    window = CONFIG.get("opt_window_days", 30)
    today = date.today()
    exps = []
    for e in all_exps:
        try:
            d = (date.fromisoformat(str(e)[:10]) - today).days
        except Exception:
            continue
        if 0 <= d <= window:
            exps.append(e)
    if not exps:
        exps = all_exps[:1]
    call_oi, put_oi = {}, {}
    detail = {"calls": {}, "puts": {}}
    total = 0.0
    max_pain = None
    used = []
    for j, exp in enumerate(exps):
        try:
            ch = t.option_chain(exp)
        except Exception:
            continue
        calls = getattr(ch, "calls", None)
        puts = getattr(ch, "puts", None)
        if calls is None or puts is None or len(calls) == 0 or len(puts) == 0:
            continue
        used.append(exp)
        for dfc, acc, dkey in ((calls, call_oi, "calls"),
                               (puts, put_oi, "puts")):
            for k, v in dfc.groupby("strike")["openInterest"].sum().items():
                oi = 0.0 if pd.isna(v) else float(v)
                acc[float(k)] = acc.get(float(k), 0.0) + oi
                detail[dkey].setdefault(float(k), {})[exp] = oi
                total += oi
        if j == 0:
            try:
                max_pain = _max_pain(calls, puts)
            except Exception:
                max_pain = None
    if not used or total <= 0:
        return None
    return {"calls": sorted(call_oi.items()), "puts": sorted(put_oi.items()),
            "max_pain": max_pain, "expiries": used,
            "total_oi": int(round(total)), "window_days": window,
            "detail": detail}


def fetch_options_levels(tk, price, support, resistance, zone_low,
                         datr=None):
    """Options positioning levels (John, 2026-11-28): put wall = the
    strike below price with the highest put open interest, call wall
    = the strike above price with the highest call open interest
    (both aggregated over every expiry within the next
    opt_window_days days, 30 by default — John, 2026-12-05); max
    pain from the nearest expiry only. Each wall also carries
    top_expiry / top_expiry_share (the expiry holding the largest
    share of the strike's OI — the wall's shelf life) and opp_oi
    (the opposite side's OI at the same strike, for the break
    line's imbalance read). Chains are cached per ticker per day in
    options_cache.json so the --ticker path stays fast. Each wall
    also carries oi_share (its OI as a share of the whole chain's
    total OI) and oi_extreme (share >= 5%) — the renderers highlight
    a wall strike on oi_extreme, not on confluence (John,
    2026-11-28). Each wall also carries dist_pct (|strike - price|
    as % of price, rounded to the nearest whole percent — the
    rounded value drives both the display and the near test),
    near (dist_pct <= opt_wall_near_pct) and
    very_near (|strike - price| <= sr_near_atr_mult x daily ATR —
    the S/R proximity yardstick) for the "% away" suffix (John,
    2026-11-28). Display / annotation only — never scored. None
    when the ticker has no usable chain (e.g. ANT)."""
    if price is None:
        return None
    # Load-once per process (audit item 3): the whole 2.6MB cache was
    # re-read/re-written per ticker. DatedCacheFile reloads only on
    # mtime change, prunes >14d keys on save, writes atomically.
    cache = _options_cache_file().load()
    key = f"{tk}|{date.today().isoformat()}"
    data = cache.get(key)
    stale = isinstance(data, dict) and \
        data.get("window_days") != CONFIG.get("opt_window_days", 30)
    fresh = key not in cache or stale
    if fresh:
        data = _pull_options(tk)
    # Bad-pull guard (John, 2026-12-09): Yahoo occasionally returns a
    # chain with open interest missing at the normal strikes (NVDA
    # 2026-12-08: total OI 82,623 vs 5.64M the prior edition, so the
    # max-OI walls landed on $17 / $2,280 tail strikes). If today's
    # total chain OI collapses below 25% of the median of the last 5 prior
    # cached pull (same window), retry once on a fresh pull; if it
    # is still collapsed, show no walls that day rather than
    # garbage. The collapsed pull stays cached, so later same-day
    # calls return None without re-hammering Yahoo, and the next
    # day's guard compares against the small total and passes.
    def _collapsed(d):
        if not isinstance(d, dict) or not d.get("total_oi"):
            return False
        priors = []
        for k, v in cache.items():
            if not k.startswith(f"{tk}|") or k == key:
                continue
            if not isinstance(v, dict) or not v.get("total_oi"):
                continue
            if v.get("window_days") != d.get("window_days"):
                continue
            priors.append((k, v["total_oi"]))
        if not priors:
            return False
        # Median of the last 5 prior pulls, not just the latest: a
        # collapsed pull cached yesterday (NVDA 2026-12-08) must not
        # become the baseline that lets today's collapse pass.
        totals = sorted(t for _, t in sorted(priors)[-5:])
        median = totals[len(totals) // 2]
        return bool(d["total_oi"] < 0.25 * median)
    if _collapsed(data):
        if fresh:
            retry = _pull_options(tk)
            if retry and not _collapsed(retry):
                data = retry
        if _collapsed(data):
            if fresh:
                cache[key] = data
                try:
                    _options_cache_file().save()
                except Exception:
                    pass
            return None
    if fresh:
        cache[key] = data
        try:
            _options_cache_file().save()
        except Exception:
            pass
    if not data:
        return None
    put_oi = {float(k): float(v) for k, v in data.get("puts") or []}
    call_oi = {float(k): float(v) for k, v in data.get("calls") or []}
    # Per-expiry detail (keys arrive as strings after a cache
    # round-trip): each wall names its dominant expiry and the
    # opposite side's OI at the same strike (John, 2026-12-05).
    det = {"calls": {}, "puts": {}}
    for _side in ("calls", "puts"):
        for _k, _per in ((data.get("detail") or {}).get(_side)
                         or {}).items():
            try:
                det[_side][float(_k)] = {
                    str(e): float(o) for e, o in (_per or {}).items()}
            except Exception:
                continue
    below = [(k, v) for k, v in put_oi.items() if k < price and v > 0]
    above = [(k, v) for k, v in call_oi.items() if k > price and v > 0]
    put_wall = max(below, key=lambda kv: kv[1]) if below else None
    call_wall = max(above, key=lambda kv: kv[1]) if above else None
    if put_wall is None and call_wall is None \
            and data.get("max_pain") is None:
        return None
    total_oi = int(data.get("total_oi") or 0)

    def _wall(w, side=None):
        if w is None:
            return None
        oi = int(round(w[1]))
        share = round(oi / total_oi, 3) if total_oi else 0.0
        dist = (int(math.floor(abs(w[0] - price) / price * 100.0 + 0.5))
                if price else None)
        near = bool(dist is not None
                    and dist <= CONFIG.get("opt_wall_near_pct", 3.0))
        very_near = bool(datr is not None
                         and abs(w[0] - price)
                         <= CONFIG.get("sr_near_atr_mult", 0.5) * datr)
        out = {"strike": w[0], "oi": oi, "oi_share": share,
               "oi_extreme": bool(share >= 0.05),
               "dist_pct": dist, "near": near, "very_near": very_near}
        if side:
            per = det[side].get(float(w[0])) or {}
            if per:
                top_exp, top_oi = max(per.items(),
                                      key=lambda kv: kv[1])
                out["top_expiry"] = top_exp
                out["top_expiry_share"] = (
                    round(top_oi / w[1], 3) if w[1] else 0.0)
            opp = det["puts" if side == "calls" else "calls"].get(
                float(w[0])) or {}
            out["opp_oi"] = int(round(sum(opp.values())))
        return out

    out = {
        "put_wall": _wall(put_wall, "puts"),
        "call_wall": _wall(call_wall, "calls"),
        "max_pain": data.get("max_pain"),
        "expiries": data.get("expiries") or [],
        "total_oi": total_oi,
        "thin": bool(total_oi < 5000),
        "confluence": [],
    }
    conf = []

    def near(a, b):
        return a is not None and b and abs(a - b) / b <= 0.01

    if call_wall is not None:
        if near(call_wall[0], resistance):
            conf.append("call wall ≈ resistance")
        if near(call_wall[0], zone_low):
            conf.append("call wall ≈ sell zone")
    if put_wall is not None and near(put_wall[0], support):
        conf.append("put wall ≈ support")
    out["confluence"] = conf
    return out


# ------------------------------------------- wall touch counting (John,
# 2026-11-28): how often price has visited a wall's strike, and — going
# forward — how often the wall itself has been touched since flagged.
# Display / annotation only; never scored, never feeds a warning.
WALL_LEDGER = os.path.join(BASE, "wall_ledger.json")
WALL_LEVEL_BARS = 63  # ~3 months of daily bars


def wall_ratio_segment(w, side):
    """The live wall's other-side segment (John, 2026-12-05):
    ' (9.6× · calls (9,188))' — the opposite side's OI at the
    strike and the multiple between the two sides, ALWAYS shown
    when both figures exist. Returns (text, high): high marks a
    massive imbalance — either side outweighing the other by
    wall_imbalance_min (4x) or more — which the renderers
    highlight yellow; the multiple itself is always visible.
    ' (no calls)' when the other side is zero (maximally
    one-sided, high)."""
    oi, opp = (w or {}).get("oi"), (w or {}).get("opp_oi")
    if oi is None or opp is None or float(oi) <= 0:
        return "", False
    opp_name = "calls" if side == "put" else "puts"
    bar = CONFIG.get("wall_imbalance_min", 4.0)
    if float(opp) <= 0:
        return f" (no {opp_name})", True
    r = float(oi) / float(opp)
    high = r >= bar or (1.0 / r) >= bar
    return f" ({r:.1f}× · {opp_name} ({float(opp):,.0f}))", high


def _exp_label(iso):
    """'2026-12-18' -> 'Dec 18', for the wall lines' dominant-
    expiry suffix (John, 2026-12-05). None when unparseable."""
    try:
        d = date.fromisoformat(str(iso)[:10])
        return f"{d.strftime('%b')} {d.day}"
    except Exception:
        return None


def wall_level_touches(daily, strike, side):
    """Level touches for one wall strike over the last WALL_LEVEL_BARS
    daily bars EXCLUDING the latest bar (so 'touched' means before
    today): a call wall (strike above price) is touched on a day whose
    high reached the strike, a put wall on a day whose low reached it.
    level_broke = at least one daily CLOSE beyond the strike in the
    window (level_broke_days counts them, for renderer wording);
    virgin = the level was never touched in the window."""
    out = {"level_touches": None, "level_broke": None,
           "level_broke_days": 0, "virgin": None}
    if daily is None or len(daily) < 2 or strike is None:
        return out
    win = daily.iloc[:-1].tail(WALL_LEVEL_BARS)
    if side == "call":
        touches = int((win["High"] >= strike).sum())
        broke_days = int((win["Close"] > strike).sum())
    else:
        touches = int((win["Low"] <= strike).sum())
        broke_days = int((win["Close"] < strike).sum())
    out.update({"level_touches": touches,
                "level_broke": bool(broke_days > 0),
                "level_broke_days": broke_days,
                "virgin": bool(touches == 0)})
    return out


def _wall_key(tk, side, strike):
    return f"{tk}|{side}|{float(strike)!r}"


def load_wall_ledger(path=None):
    data = load_json(path or WALL_LEDGER, {})
    return data if isinstance(data, dict) else {}


def save_wall_ledger(ledger, path=None):
    try:
        save_json_atomic(path or WALL_LEDGER, ledger, indent=1)
    except Exception:
        pass


def _ledger_attach(wall, ledger, tk, side):
    """Set wall_touches / wall_since on one wall dict from its OPEN
    ledger record (0 / None when there is none), plus broke_vol_ratio
    from the record whatever its status — a strike that broke, later
    becomes the wall again and still carries the volume its recorded
    break happened on (2026-11-29). Read-only."""
    if not wall or wall.get("strike") is None:
        return
    rec = ledger.get(_wall_key(tk, side, wall["strike"]))
    if rec and rec.get("broke_vol_ratio") is not None:
        wall["broke_vol_ratio"] = rec["broke_vol_ratio"]
    if rec and rec.get("status") == "open":
        wall["wall_touches"] = len(rec.get("touches") or [])
        wall["wall_since"] = rec.get("first_flagged")
    else:
        wall["wall_touches"] = 0
        wall["wall_since"] = None


def attach_wall_ledger_readonly(options, tk, path=None):
    """Single-ticker mode: read wall_touches / wall_since from the
    ledger without updating it."""
    if not options:
        return
    ledger = load_wall_ledger(path)
    _ledger_attach(options.get("put_wall"), ledger, tk, "put")
    _ledger_attach(options.get("call_wall"), ledger, tk, "call")
    options["wall_breaks"] = recent_wall_breaks(
        ledger, tk, options, date.today().isoformat())
    options["wall_expiries"] = recent_wall_expiries(
        ledger, tk, options, date.today().isoformat())


def wall_touch_segments(w):
    """The touch callouts for one wall, shared verbatim by the report
    and the chat card: [{"text", "virgin"}]. 'virgin level' when the
    strike was never touched in the 3-month window; else 'level
    touched N×' with the closed-through wording attached (once vs
    more than once) — but the count segment is capped at
    wall_touch_display_cap touches (John, 2026-11-28): above the cap
    the count is dropped entirely and only 'closed through before'
    remains when the level has closed through (nothing when it
    hasn't); plus 'wall touched M× since <date>' from the forward
    ledger when the wall itself has been touched. When the forward
    ledger recorded this strike's break on a daily vol_ratio at or
    above wall_break_vol_min, the closed-through segment also gains
    an '(on N.N× vol)' suffix (2026-11-29) — a break on heavy volume
    is a different event from a drift through on a quiet day."""
    segs = []
    if not w:
        return segs
    _bv = w.get("broke_vol_ratio")
    _vol_suf = (f" (on {_bv:.1f}× vol)"
                if _bv is not None
                and _bv >= CONFIG.get("wall_break_vol_min", 1.5)
                else "")
    if w.get("virgin"):
        segs.append({"text": "virgin level", "virgin": True})
    elif w.get("level_touches"):
        cap = CONFIG.get("wall_touch_display_cap", 5)
        if w["level_touches"] <= cap:
            t = f"level touched {w['level_touches']}×"
            if w.get("level_broke") \
                    and (w.get("level_broke_days") or 0) <= 1:
                t += " (closed through once)" + _vol_suf
            segs.append({"text": t, "virgin": False})
            if w.get("level_broke") \
                    and (w.get("level_broke_days") or 0) > 1:
                segs.append({"text": "closed through before" + _vol_suf,
                             "virgin": False})
        elif w.get("level_broke"):
            segs.append({"text": "closed through before" + _vol_suf,
                         "virgin": False})
    if (w.get("wall_touches") or 0) >= 1 and w.get("wall_since"):
        segs.append({"text": f"wall touched {w['wall_touches']}× "
                             f"since {w['wall_since']}",
                     "virgin": False})
    return segs


# Recent wall breaks (John, 2026-12-05): "I need to know if it
# broke through recently and how many open interest was on it" —
# displayed directly below the put/call walls on every surface.
WALL_BREAK_RECENT_DAYS = 14
WALL_EXPIRY_RECENT_DAYS = 7


def recent_wall_breaks(ledger, tk, options, ref_date):
    """The newest recorded break per side for one ticker whose
    broke_date is within WALL_BREAK_RECENT_DAYS calendar days of
    ref_date, excluding a strike that is the current same-side
    wall again (that wall's own line already carries the
    closed-through wording, so repeating it below would
    duplicate). Each entry: {side, strike, broke_date, broke_oi,
    broke_vol_ratio}; broke_oi is the open interest the wall
    carried in the last edition that flagged it (None only for
    records seeded before OI was stored and never backfilled).
    Newest first. Display only."""
    try:
        ref = date.fromisoformat(str(ref_date)[:10])
    except Exception:
        return []
    best = {}
    for rec in ledger.values():
        if not isinstance(rec, dict) or rec.get("ticker") != tk \
                or rec.get("status") != "broken":
            continue
        bd = rec.get("broke_date")
        if not bd:
            continue
        try:
            age = (ref - date.fromisoformat(str(bd)[:10])).days
        except Exception:
            continue
        if age < 0 or age > WALL_BREAK_RECENT_DAYS:
            continue
        side = rec.get("side")
        if side not in ("put", "call") or rec.get("strike") is None:
            continue
        cur = (options or {}).get(
            "put_wall" if side == "put" else "call_wall") or {}
        if cur.get("strike") is not None \
                and float(cur["strike"]) == float(rec["strike"]):
            continue
        if side in best and best[side]["broke_date"] >= bd:
            continue
        best[side] = {"side": side, "strike": float(rec["strike"]),
                      "broke_date": bd,
                      "broke_oi": rec.get("broke_oi", rec.get("oi")),
                      "broke_opp_oi": rec.get("broke_opp_oi",
                                               rec.get("opp_oi")),
                      "broke_vol_ratio": rec.get("broke_vol_ratio")}
    return sorted(best.values(), key=lambda b: b["broke_date"],
                  reverse=True)


def wall_break_text(br):
    """One recent-break line, shared verbatim by the report and
    the chat card: 'Put wall $100.00 (8,214) broke through
    Fri Dec 4' — the wall's OI in parentheses after the strike,
    mirroring the wall line's format (John, 2026-12-05) — plus
    '· on N.N× vol' when the recorded break happened at/above
    wall_break_vol_min, the same bar the closed-through segments
    use."""
    side = "Put" if br.get("side") == "put" else "Call"
    t = f"{side} wall ${float(br['strike']):,.2f}"
    if br.get("broke_oi") is not None:
        t += f" ({float(br['broke_oi']):,.0f})"
    t += " broke through"
    bd = br.get("broke_date")
    if bd:
        try:
            d = date.fromisoformat(str(bd)[:10])
            t += f" {d.strftime('%a %b')} {d.day}"
        except Exception:
            pass
    bv = br.get("broke_vol_ratio")
    if bv is not None \
            and float(bv) >= CONFIG.get("wall_break_vol_min", 1.5):
        t += f" · on {float(bv):.1f}× vol"
    # Massive imbalance at the strike (John, 2026-12-05): shown
    # ONLY when one side outweighs the other by wall_imbalance_min
    # (4x) or more, with the ratio and the other side's exact OI.
    bo, bp = br.get("broke_oi"), br.get("broke_opp_oi")
    if bo is not None and bp is not None and float(bo) > 0:
        opp_name = "calls" if br.get("side") == "put" else "puts"
        bar = CONFIG.get("wall_imbalance_min", 4.0)
        if float(bp) <= 0:
            t += f" · one-sided (no {opp_name})"
        elif float(bo) / float(bp) >= bar:
            t += (f" · one-sided ({float(bo) / float(bp):.1f}× · "
                  f"{opp_name} ({float(bp):,.0f}))")
        elif float(bp) / float(bo) >= bar:
            t += (f" · outweighed ({float(bp) / float(bo):.1f}× · "
                  f"{opp_name} ({float(bp):,.0f}))")
    return t


def _wall_tested(rec, w):
    """Whether price traded at or near the strike while the wall
    stood: a touch recorded on the ledger record, a very-near
    flag, or the wall's current distance within
    wall_expiry_tested_pct (1%)."""
    if rec.get("touches"):
        return True
    if w.get("very_near"):
        return True
    dp = w.get("dist_pct")
    return dp is not None and abs(float(dp)) <= CONFIG.get(
        "wall_expiry_tested_pct", 1.0)


def _wall_expired(rec, w, run_date):
    """True when an open record's wall died by expiry rather than
    rolling (John, 2026-12-05): its dominant expiry has passed
    (top_expiry on/before the edition date), that expiry held at
    least half the strike's OI (so the pile left with it), the
    wall carried a massive imbalance — its own OI at least
    wall_imbalance_min x the other side's, or no other side at
    all — and the strike was actually tested while the wall
    stood (rec['was_tested'], latched at refresh). An untested
    far-away wall expiring is not information, and a wall spread
    across expiries has no single death date; both stay 'rolled'.
    Values read from the previous edition's wall dict first (the
    freshest), the record as fallback."""
    te = w.get("top_expiry") or rec.get("top_expiry")
    if not te or str(te)[:10] > str(run_date)[:10]:
        return False
    share = w.get("top_expiry_share")
    if share is None:
        share = rec.get("top_expiry_share")
    if share is None or float(share) < 0.5:
        return False
    if not rec.get("was_tested"):
        return False
    oi = w.get("oi") if w.get("oi") is not None else rec.get("oi")
    opp = w.get("opp_oi") if w.get("opp_oi") is not None \
        else rec.get("opp_oi")
    if oi is None or opp is None or float(oi) <= 0:
        return False
    if float(opp) <= 0:
        return True
    return float(oi) / float(opp) >= CONFIG.get(
        "wall_imbalance_min", 4.0)


def recent_wall_expiries(ledger, tk, options, ref_date):
    """The newest expired-unbroken record per side for one ticker
    whose expired_date is within WALL_EXPIRY_RECENT_DAYS calendar
    days of ref_date, excluding a strike that is the current
    same-side wall again (it re-formed — the wall line itself
    tells that story). Entries: {side, strike, expired_date,
    expired_oi, expired_opp_oi}. Newest first. Display only."""
    try:
        ref = date.fromisoformat(str(ref_date)[:10])
    except Exception:
        return []
    best = {}
    for rec in ledger.values():
        if not isinstance(rec, dict) or rec.get("ticker") != tk \
                or rec.get("status") != "expired":
            continue
        ed = rec.get("expired_date")
        if not ed:
            continue
        try:
            age = (ref - date.fromisoformat(str(ed)[:10])).days
        except Exception:
            continue
        if age < 0 or age > WALL_EXPIRY_RECENT_DAYS:
            continue
        side = rec.get("side")
        if side not in ("put", "call") or rec.get("strike") is None:
            continue
        cur = (options or {}).get(
            "put_wall" if side == "put" else "call_wall") or {}
        if cur.get("strike") is not None \
                and float(cur["strike"]) == float(rec["strike"]):
            continue
        if side in best and best[side]["expired_date"] >= ed:
            continue
        best[side] = {"side": side, "strike": float(rec["strike"]),
                      "expired_date": ed,
                      "expired_oi": rec.get("expired_oi",
                                            rec.get("oi")),
                      "expired_opp_oi": rec.get("expired_opp_oi",
                                                rec.get("opp_oi"))}
    return sorted(best.values(), key=lambda b: b["expired_date"],
                  reverse=True)


def wall_expiry_text(e):
    """One recent-expiry line, shared verbatim by the report and
    the chat card: 'Put wall $120.00 (87,801) expired unbroken
    Fri Dec 18 · (9.6× · calls (9,188))' — the wall's OI in
    parentheses after the strike and the other-side segment in
    the wall line's own format (John, 2026-12-05)."""
    side = "Put" if e.get("side") == "put" else "Call"
    t = f"{side} wall ${float(e['strike']):,.2f}"
    if e.get("expired_oi") is not None:
        t += f" ({float(e['expired_oi']):,.0f})"
    t += " expired unbroken"
    ed = e.get("expired_date")
    if ed:
        try:
            d = date.fromisoformat(str(ed)[:10])
            t += f" {d.strftime('%a %b')} {d.day}"
        except Exception:
            pass
    oi, opp = e.get("expired_oi"), e.get("expired_opp_oi")
    if oi is not None and opp is not None and float(oi) > 0:
        opp_name = "calls" if e.get("side") == "put" else "puts"
        if float(opp) <= 0:
            t += f" · (no {opp_name})"
        else:
            t += (f" · ({float(oi) / float(opp):.1f}× · "
                  f"{opp_name} ({float(opp):,.0f}))")
    return t


def update_wall_ledger(results, daily_frames, prev_edition, run_date,
                       path=None):
    """Forward wall-touch ledger (batch mode only; called in main()
    before the new edition is written). For every wall in the
    PREVIOUS stored edition whose ledger record is still open, the new
    run's latest completed daily bar is checked: a close beyond the
    strike marks the record broken (broke_date set, no touch
    appended); otherwise a bar whose range reached the strike appends
    the bar's date to touches (deduped). Each newly recorded break
    also stores that bar's daily vol_ratio as broke_vol_ratio, and
    each newly recorded touch stores it in the touch_vol map
    (2026-11-29) — a break on 2x volume is a different event from a
    drift through on 0.5x. A strike that is no longer the wall in
    the new edition (and not broken) is marked rolled. Records are
    then seeded for the new edition's walls when absent, and every
    new-edition wall gains wall_touches / wall_since from its open
    record. Returns the ledger dict."""
    path = path or WALL_LEDGER
    ledger = load_wall_ledger(path)

    prev_walls = {}
    if prev_edition:
        for es in prev_edition.get("stocks") or []:
            opts = es.get("options") or {}
            for side, wkey in (("put", "put_wall"), ("call", "call_wall")):
                w = opts.get(wkey)
                if w and w.get("strike") is not None:
                    prev_walls.setdefault(es.get("ticker"), {})[side] = w
    for tk, sides in prev_walls.items():
        df = daily_frames.get(tk)
        if df is None or len(df) == 0:
            continue
        bar = df.iloc[-1]
        bar_date = df.index[-1].date().isoformat()
        hi, lo, cl = (float(bar["High"]), float(bar["Low"]),
                      float(bar["Close"]))
        # The checked bar's daily vol_ratio — the same value the
        # engine computed for this run's daily timeframe.
        _vr = (((results.get(tk) or {}).get("timeframes") or {})
               .get("daily") or {}).get("vol_ratio")
        _vr = round(float(_vr), 2) if _vr is not None else None
        new_opts = (results.get(tk) or {}).get("options") or {}
        for side, w in sides.items():
            strike = float(w["strike"])
            rec = ledger.get(_wall_key(tk, side, strike))
            if rec is None or rec.get("status") != "open":
                continue
            if side == "call":
                beyond, touched = cl > strike, hi >= strike
            else:
                beyond, touched = cl < strike, lo <= strike
            if beyond:
                rec["broke_date"] = bar_date
                rec["status"] = "broken"
                if _vr is not None:
                    rec["broke_vol_ratio"] = _vr
                # The OI the wall carried in the edition that last
                # flagged it — "how much open interest was on it"
                # (John, 2026-12-05). w is the previous edition's
                # wall dict, which carries oi / oi_share.
                if w.get("oi") is not None:
                    rec["broke_oi"] = w["oi"]
                if w.get("oi_share") is not None:
                    rec["broke_oi_share"] = w["oi_share"]
                # The opposite side's OI at the same strike — the
                # break line's imbalance read (John, 2026-12-05).
                if w.get("opp_oi") is not None:
                    rec["broke_opp_oi"] = w["opp_oi"]
                elif rec.get("opp_oi") is not None:
                    rec["broke_opp_oi"] = rec["opp_oi"]
            elif touched and bar_date not in (rec.get("touches") or []):
                rec.setdefault("touches", []).append(bar_date)
                if _vr is not None:
                    rec.setdefault("touch_vol", {})[bar_date] = _vr
            if rec.get("status") == "open":
                nw = new_opts.get("put_wall" if side == "put"
                                  else "call_wall") or {}
                if nw.get("strike") is None \
                        or float(nw["strike"]) != strike:
                    # Gone from the wall slot: an expiry death
                    # (dominant expiry passed with the pile, big
                    # imbalance, strike tested) is recorded as
                    # expired; anything else is a plain roll.
                    if _wall_expired(rec, w, run_date):
                        rec["status"] = "expired"
                        rec["expired_date"] = (
                            w.get("top_expiry")
                            or rec.get("top_expiry"))
                        if w.get("oi") is not None:
                            rec["expired_oi"] = w["oi"]
                        if w.get("opp_oi") is not None:
                            rec["expired_opp_oi"] = w["opp_oi"]
                        elif rec.get("opp_oi") is not None:
                            rec["expired_opp_oi"] = rec["opp_oi"]
                    else:
                        rec["status"] = "rolled"
                else:
                    rec["last_flagged"] = run_date
    for tk, r in results.items():
        if r.get("status") != "ok":
            continue
        opts = r.get("options") or {}
        for side, wkey in (("put", "put_wall"), ("call", "call_wall")):
            w = opts.get(wkey)
            if not w or w.get("strike") is None:
                continue
            key = _wall_key(tk, side, w["strike"])
            rec = ledger.get(key)
            if rec is None:
                rec = {"ticker": tk, "side": side,
                       "strike": float(w["strike"]),
                       "first_flagged": run_date,
                       "last_flagged": run_date,
                       "touches": [], "broke_date": None,
                       "status": "open",
                       "oi": w.get("oi"),
                       "oi_share": w.get("oi_share"),
                       "opp_oi": w.get("opp_oi"),
                       "top_expiry": w.get("top_expiry"),
                       "top_expiry_share": w.get("top_expiry_share"),
                       "was_tested": _wall_tested(
                           {"touches": []}, w)}
                ledger[key] = rec
            elif rec.get("status") == "open":
                rec["last_flagged"] = run_date
                if w.get("oi") is not None:
                    rec["oi"] = w["oi"]
                if w.get("oi_share") is not None:
                    rec["oi_share"] = w["oi_share"]
                if w.get("opp_oi") is not None:
                    rec["opp_oi"] = w["opp_oi"]
                if w.get("top_expiry") is not None:
                    rec["top_expiry"] = w["top_expiry"]
                if w.get("top_expiry_share") is not None:
                    rec["top_expiry_share"] = w["top_expiry_share"]
                if _wall_tested(rec, w):
                    rec["was_tested"] = True
            _ledger_attach(w, ledger, tk, side)
    # Recent-break lines ride on the options dict (the edition
    # stocks share the same dicts, so the feed picks them up too).
    for tk, r in results.items():
        opts = r.get("options") if isinstance(r, dict) else None
        if opts:
            opts["wall_breaks"] = recent_wall_breaks(
                ledger, tk, opts, run_date)
            opts["wall_expiries"] = recent_wall_expiries(
                ledger, tk, opts, run_date)
    save_wall_ledger(ledger, path)
    return ledger


def is_cn_ticker(tk):
    """China A-share tickers (Shanghai .SS / Shenzhen .SZ)."""
    return str(tk).strip().upper().endswith((".SS", ".SZ"))


def short_tf_label(tk):
    """Display label for the short timeframe: "2H" for China A-shares
    (2-hour bars — one A-share session), "4H" for everything else."""
    return "2H" if is_cn_ticker(tk) else "4H"


def fetch_frames(ticker):
    t = yf.Ticker(ticker)
    daily = clean(t.history(period="2y", interval="1d", auto_adjust=False))
    weekly = clean(t.history(period="5y", interval="1wk", auto_adjust=False))
    short = {}
    try:
        info = info_cache.fetch_info(ticker) or {}
        spf = info.get("shortPercentOfFloat")
        short = {
            "short_pct": float(spf) * 100.0 if spf is not None else None,
            "days_to_cover": float(info["shortRatio"]) if info.get("shortRatio") is not None else None,
        }
    except Exception:
        short = {"short_pct": None, "days_to_cover": None}
    h4 = None
    try:
        hourly = t.history(period="60d", interval="1h", auto_adjust=False)
        hourly = clean(hourly)
        if hourly is not None and len(hourly) >= 30:
            agg = {"Open": "first", "High": "max", "Low": "min",
                   "Close": "last", "Volume": "sum"}
            origin = hourly.index[0].normalize() + pd.Timedelta(hours=9, minutes=30)
            # Short timeframe: 4h bars — except China A-shares (.SS/.SZ),
            # which use 2h bars (the A-share day is two 2-hour sessions,
            # so a 2H bar is exactly one session; John, 2026-11-30). The
            # frame is stored under the "4h" key everywhere downstream;
            # only the bar size and the record's tf_short label differ.
            rule = "2h" if is_cn_ticker(ticker) else "4h"
            h4 = hourly.resample(rule, origin=origin).agg(agg).dropna(subset=["Close"])
            if len(h4) < 15:
                h4 = None
    except Exception:
        h4 = None
    return daily, weekly, h4, short


# ------------------------------------------------------------- fundamentals
def money(v):
    if v is None:
        return "n/a"
    sign = "-" if v < 0 else ""
    a = abs(v)
    if a >= 1e9:
        return f"{sign}${a / 1e9:,.2f}B"
    if a >= 1e6:
        return f"{sign}${a / 1e6:,.0f}M"
    return f"{sign}${a:,.0f}"


def load_ta_only():
    """TA-only members (watchlist_tab.json's "ta_only" key): index ETFs
    that join the TA universe but are NOT dashboard Watchlist rows — no
    fundamentals card, no buy-score row, no news judging (John,
    2026-11-29). Their per-stock records carry "index": true so
    renderers can group them apart from the stocks."""
    try:
        with open(WATCHLIST) as f:
            data = json.load(f)
        return [str(t).strip().upper() for t in data.get("ta_only", [])
                if str(t).strip()]
    except Exception:
        return []


def load_fundamentals():
    """Watchlist dashboard rows by ticker (already-pulled fundamentals)."""
    try:
        with open(FUND_FILE) as f:
            d = json.load(f)
        return {r["ticker"]: r for r in d.get("stocks", [])}
    except Exception:
        return {}


def fund_assessment(row, call):
    """Blend the dashboard fundamentals against the TA call.

    Fundamentals NEVER change the call. They produce a confirm / conflict
    / mixed note and flag sharp conflicts (e.g. an Up call on a stock
    carrying the TRAP flag).
    """
    if not row:
        return None
    pos, neg = [], []
    if row.get("undervalued"):
        pos.append("💎 undervalued")
    if row.get("opp_flag"):
        pos.append("🎯 opportunity flag")
    # Insider leg: US rows carry insider_net_dollars_3m ($); CN rows
    # carry cn_insider_net (¥, trailing 90d) at the same ¥5M / ¥25M
    # bars (cn_scan.CN_INSIDER_BUY_BAR / CN_INSIDER_SELL_BAR).
    ins = row.get("insider_net_dollars_3m")
    ins_lbl = "insiders"
    if ins is None:
        ins = row.get("cn_insider_net")
        ins_lbl = "executives"
    if ins is not None and ins > 5e6:
        pos.append(f"{ins_lbl} net bought {money(ins)} (3mo)")
    # Institutional leg: US rows carry f13_net_dollars ($100M bar);
    # CN rows carry cn_inst_net_value (¥, top-10 holders QoQ) against
    # 0.1% of the stock's own market cap (cn_scan._cn_inst_bar).
    f13 = row.get("f13_net_dollars")
    f13_lbl = "13F net buying"
    f13_bar = 100e6
    if f13 is None:
        f13 = row.get("cn_inst_net_value")
        f13_lbl = "top-10 holders net buying"
        _mc = row.get("market_cap")
        f13_bar = (0.001 * _mc) if isinstance(_mc, (int, float)) \
            and _mc > 0 else None
    if f13 is not None and f13_bar is not None and f13 > f13_bar:
        pos.append(f"{f13_lbl} {money(f13)}")
    fv = row.get("fv_pct")
    if fv is not None and fv <= -20:
        pos.append(f"price {abs(fv):.0f}% below fair value")
    if row.get("pe_highlight") == "green":
        pos.append("P/E cheap vs own history/sector")
    if row.get("buyback"):
        pos.append("✂️ buyback shrinking share count")
    if row.get("trap_flag"):
        neg.append("🪤 TRAP flag")
    if row.get("high_debt"):
        neg.append("⚠️ high debt")
    if ins is not None and ins < -25e6:
        neg.append(f"{ins_lbl} net sold {money(-ins)} (3mo)")
    if f13 is not None and f13_bar is not None and f13 < -f13_bar:
        neg.append(f"{f13_lbl.replace('buying', 'selling')} "
                   f"{money(-f13)}")
    if row.get("burning_cash"):
        neg.append("💸 burning cash")
    if row.get("diluting"):
        neg.append("💧 diluting shareholders")
    if fv is not None and fv >= 30:
        neg.append(f"price {fv:.0f}% above fair value")
    if row.get("pe_highlight") == "red":
        neg.append("P/E expensive vs own history/sector")
    net = len(pos) - len(neg)
    if call == "Up":
        lean = "confirm" if net >= 1 else ("conflict" if net <= -1 else "mixed")
    elif call == "Down":
        lean = "confirm" if net <= -1 else ("conflict" if net >= 1 else "mixed")
    else:
        lean = "lean positive" if net >= 2 else ("lean negative" if net <= -2 else "mixed")
    sharp, reason = False, None
    if call == "Up" and (row.get("trap_flag") or row.get("burning_cash")):
        sharp = True
        reason = "🪤 TRAP flag" if row.get("trap_flag") else "💸 burning cash"
    elif call == "Down" and row.get("opp_flag") and (
            row.get("undervalued") or (ins is not None and ins > 5e6)):
        sharp = True
        reason = "🎯 opportunity flag with fundamental buying support"
    items = pos[:3] + neg[:3]
    note = f"{lean} — " + ("; ".join(items) if items else "no strong fundamental signals")
    if sharp:
        note += f" (sharp conflict: {reason})"
    return {"lean": lean, "note": note, "positives": pos, "negatives": neg,
            "sharp_conflict": sharp, "conflict_reason": reason}


# --------------------------------------------------------------- highlights
def build_highlights(results):
    """The highlighted sections: warnings (four kinds) and squeeze-ups.

    Every warning entry carries a `kind`: "downside", "top",
    "regime" or "divergence". The combined list is ordered downside
    first (risk-sorted), then top, regime, divergence (ticker order
    within each of those groups).

    Downside warnings: overall call Down, ranked by a risk score —
      +2 weekly timeframe bearish
      +3 all three timeframes bearish (weekly+daily+4H aligned down)
      +2 price below the nearest daily swing support (support broken)
      +1 daily EMA50 slope down (EMA50 rolling over)
      +1 weekly RSI crossing down through 50
    Squeeze-up opportunities: overall call Up AND at least one of —
      (a) high short interest: short % of float >= 10% and days-to-cover
          >= 3 (John's existing SQUEEZE definition)
      (b) Bollinger bandwidth in its lowest quartile of the past year
          with daily MACD histogram or RSI turning up
      (c) price above the nearest daily swing resistance on a daily
          volume ratio >= 1.5x (volume-backed breakout)
    """
    warnings, squeeze = [], []
    for tk, r in results.items():
        if r.get("status") != "ok":
            continue
        b = r["biases"]
        tfs = r["timeframes"]
        d = tfs.get("daily") or {}
        w = tfs.get("weekly") or {}
        price = r["price"]
        if r["call"] == "Down":
            risk, why = 0, []
            if b.get("weekly") == "Bearish":
                risk += 2; why.append("weekly bearish")
            if all(b.get(tf) == "Bearish" for tf in ("weekly", "daily", "4h")):
                # The +3 risk stands, but the phrase is NOT added to
                # the displayed why: the biases line already states
                # the timeframe alignment (display cleanup, John
                # 2026-12-03). Scoring is unchanged.
                risk += 3
            sup = r.get("support")
            if sup is not None and price < sup:
                risk += 2; why.append(f"broke below swing support ${sup:,.2f}")
            if d.get("ema50_slope") == "down":
                risk += 1; why.append("daily EMA50 rolling over")
            wr, wrp = w.get("rsi"), w.get("rsi_prev")
            if wr is not None and wrp is not None and wrp >= 50 > wr:
                risk += 1; why.append(f"weekly RSI fell through 50 ({wr:.0f})")
            # Fundamental tie-breakers: bad fundamentals rank a Down
            # call higher in the warnings (they never create a warning).
            fa = r.get("fundamentals") or {}
            negs = fa.get("negatives", [])
            boost = 0
            if any("TRAP" in n for n in negs):
                boost += 2; why.append("🪤 TRAP flag")
            if any("high debt" in n for n in negs):
                boost += 1; why.append("⚠️ high debt")
            sold = [n for n in negs if n.startswith("insiders net sold")]
            if sold:
                boost += 1; why.append(sold[0])
            if any("burning cash" in n for n in negs):
                boost += 1; why.append("💸 burning cash")
            risk += boost
            # One invalidation level (2026-11-29): the warning's
            # confirm level IS the stock's exit trigger (sell_trigger
            # from sell_levels), not the raw swing support — the two
            # used to print side by side and disagree. The support
            # still drives the firing condition / risk score above;
            # only the level the warning points at changed.
            # Display cleanup (John, 2026-12-03): the confirm_note
            # sentence ("A close below $X (the exit trigger) confirms
            # further downside") is no longer carried — the levels
            # grid already shows the exit level, so every surface
            # dropped it. confirm_level stays as data.
            trig = r.get("sell_trigger")
            warnings.append({
                "ticker": tk, "kind": "downside",
                "risk_score": risk, "fund_boost": boost,
                "vote": r["vote"],
                "why": "; ".join(why) if why else "broad downtrend alignment",
                "confirm_level": trig,
            })
        if r["call"] == "Up":
            conds = []
            sp, dtc = r.get("short_pct"), r.get("days_to_cover")
            if sp is not None and dtc is not None and sp >= 10 and dtc >= 3:
                conds.append(f"high short interest ({sp:.1f}% of float, "
                             f"{dtc:.1f}d to cover)")
            turning_up = (
                (d.get("macd_hist") is not None and d.get("macd_hist_prev") is not None
                 and d["macd_hist"] > d["macd_hist_prev"])
                or (d.get("rsi") is not None and d.get("rsi_prev") is not None
                    and d["rsi"] > d["rsi_prev"])
            )
            if r.get("bw_pct_rank_1y") is not None and r["bw_pct_rank_1y"] <= 25 and turning_up:
                conds.append("Bollinger bandwidth squeeze (lowest quartile "
                             "of the past year) with momentum turning up")
            res = r.get("resistance")
            if (res is not None and price > res
                    and d.get("vol_ratio") is not None and d["vol_ratio"] >= 1.5):
                conds.append(f"volume-backed breakout above ${res:,.2f} "
                             f"(vol {d['vol_ratio']:.1f}x)")
            if conds:
                # Fundamental tie-breakers rank squeeze-ups (never
                # create one): opportunity/undervalued/insider/13F.
                fa = r.get("fundamentals") or {}
                poss = fa.get("positives", [])
                frank = 0
                if any("opportunity" in p for p in poss):
                    frank += 2
                if any("undervalued" in p for p in poss):
                    frank += 1
                if any(p.startswith("insiders net bought") for p in poss):
                    frank += 1
                if any(p.startswith("13F net buying") for p in poss):
                    frank += 1
                # Call-wall proximity note (2026-11-29, annotation
                # only — membership conditions above unchanged): a
                # squeeze name pressing a near call wall is the
                # mechanical setup, shorts covering into dealer
                # hedging flow through the wall.
                _cw = (r.get("options") or {}).get("call_wall") or {}
                wall_note = None
                if _cw.get("strike") is not None \
                        and _cw.get("dist_pct") is not None \
                        and (_cw.get("very_near") or _cw.get("near")):
                    wall_note = (
                        f" · call wall ${_cw['strike']:,.2f} within "
                        f"reach ({_cw['dist_pct']:.0f}% away)")
                squeeze.append({
                    "ticker": tk, "conditions": conds, "fund_rank": frank,
                    "fund_note": "; ".join(poss[:3]) if poss else None,
                    "trigger_level": res,
                    "trigger_note": (
                        f"Trigger: a push through ${res:,.2f} resistance"
                        if res is not None else "No clear swing resistance"),
                    "wall_note": wall_note,
                })
    warnings.sort(key=lambda x: (-x["risk_score"], x["vote"]))

    # ---- top / regime / divergence warnings (John, 2026-11-28).
    # Annotation only: none of these touches a bias score or the
    # call. All three are aimed at Up / Sideways names (divergence
    # fires regardless of call — it is a momentum non-confirmation).
    top_w, regime_w, div_w = [], [], []
    for tk in sorted(results):
        r = results[tk]
        if r.get("status") != "ok":
            continue
        tfs = r["timeframes"]
        w = tfs.get("weekly") or {}
        d = tfs.get("daily") or {}
        price = r["price"]
        # Bearish RSI divergence on the weekly or daily -> warning,
        # but only while the signal is unspent: price still within
        # the spent gate BELOW the divergent pivot high. Once price
        # has fallen further, the warned-about move already happened
        # and the warning retires (John, 2026-11-28 — the NVDA weekly
        # divergence formed at the October peak and was still firing
        # ~38% below it). The gate is ATR-scaled per timeframe
        # (2026-11-29): _div_spent_frac(ind) — 3x that timeframe's
        # ATR%, floored at 5%. (Gate lives in the module-level
        # _div_live, shared with the turnaround watch and the
        # alignment counter.)
        div_tfs = [lbl for ind, lbl in ((w, "W"), (d, "D"))
                   if _div_live(ind, "bearish", price)]
        if div_tfs:
            div_w.append({
                "ticker": tk, "kind": "divergence",
                "why": ("Bearish RSI divergence (" + "+".join(div_tfs)
                        + ") — price made a higher high but RSI "
                          "didn't confirm")})
        if r["call"] not in ("Up", "Sideways"):
            continue
        # Top warning: at least 2 of extension / overbought
        # cluster / volume climax.
        triggers = []
        ema50, atr_d = d.get("ema50"), d.get("atr")
        if price is not None and ema50 is not None and atr_d:
            ext = (price - ema50) / atr_d
            if ext >= CONFIG.get("pa_top_extension_atr", 2.5):
                triggers.append(
                    f"extended {ext:.1f}× ATR above daily EMA50")
        ob_rsi = [lbl for ind, lbl in ((w, "W"), (d, "D"))
                  if ind.get("rsi") is not None and ind["rsi"] >= 70]
        ob_j = [lbl for ind, lbl in ((w, "W"), (d, "D"))
                if ind.get("kdj_j") is not None
                and ind["kdj_j"] >= CONFIG.get("j_high", 100)]
        if ob_rsi and ob_j:
            bits = []
            for ind, lbl in ((w, "W"), (d, "D")):
                if lbl in ob_rsi:
                    bits.append(f"RSI {ind['rsi']:.0f} {lbl}")
                if lbl in ob_j:
                    bits.append(f"J {ind['kdj_j']:.0f} {lbl}")
            triggers.append("overbought cluster (" + ", ".join(bits) + ")")
        vr = d.get("vol_ratio")
        if (vr is not None and vr >= 2.0
                and d.get("open") is not None
                and d.get("close") is not None
                and d["close"] < d["open"]):
            triggers.append(
                f"volume climax {vr:.1f}× on a down close (rejection day)")
        if len(triggers) >= 2:
            top_w.append({"ticker": tk, "kind": "top",
                          "triggers": triggers,
                          "why": "; ".join(triggers)})
        # Regime warning: the weekly MACD histogram just flipped
        # positive -> negative against an Up / Sideways call.
        wh, whp = w.get("macd_hist"), w.get("macd_hist_prev")
        if wh is not None and whp is not None and whp > 0 >= wh:
            regime_w.append({
                "ticker": tk, "kind": "regime",
                "why": ("Weekly MACD just flipped down — regime "
                        "change against the call.")})
    warnings = warnings + top_w + regime_w + div_w
    squeeze.sort(key=lambda x: -x["fund_rank"])
    return warnings, squeeze


def build_turnarounds(results, funds):
    """Turnaround watch: beaten-down names whose fast signals start
    turning before the slow ones. Annotation layer only — it never
    changes the Up/Down/Sideways call.

    Eligible: weekly bias Bearish or Neutral AND overall call not Up.
    Needs >= 2 of these bottoming signs:
      1. KDJ washed out and turning: J < 0 on weekly or daily, AND a
         fresh K-crosses-above-D on the daily or short TF within the
         last 2 completed bars of that timeframe.
      2. MACD flip up: histogram sign changed negative -> positive on
         the daily or short TF on the latest bar.
      3. RSI recovering: RSI (daily or weekly) rose over each of the
         last 2 bars after having been < 35 within the last 3 bars.
      4. %B re-entry: previous bar %B < 0 and latest bar %B >= 0 on
         the daily or short TF.
      5. Lower-timeframe lead: short-TF bias Bullish while daily bias
         Bearish.
      6. Bullish RSI divergence on the weekly or daily (price made
         an equal-or-lower low, RSI made a higher low).
    Fundamentals grading (annotation only, from the dashboard row):
      quality     = opportunity flag OR undervalued OR fv_pct <= -25%
      bounce_risk = TRAP flag OR high debt
    Sets r["turnaround"] on qualifiers (None on every other ok stock)
    and returns the top-level list, most signs first.
    """
    out = []
    for tk, r in results.items():
        if r.get("status") != "ok":
            continue
        r["turnaround"] = None
        b = r["biases"]
        if b.get("weekly") not in ("Bearish", "Neutral") or r["call"] == "Up":
            continue
        tfs = r["timeframes"]
        w = tfs.get("weekly") or {}
        d = tfs.get("daily") or {}
        h = tfs.get("4h") or {}
        slbl = r.get("tf_short") or short_tf_label(r.get("ticker", ""))
        signs = []
        # 1. KDJ washed out (J < 0 on W or D) + fresh K cross up (D or short TF)
        j_washed = any(ind.get("kdj_j") is not None and ind["kdj_j"] < 0
                       for ind in (w, d))
        crossed = [lbl for ind, lbl in ((d, "D"), (h, slbl))
                   if ind.get("kdj_cross_up_recent")]
        if j_washed and crossed:
            signs.append("KDJ washed out, K crossed up (" + "+".join(crossed) + ")")
        # 2. MACD histogram flipped up on the latest bar (D or short TF)
        flipped = []
        for ind, lbl in ((d, "D"), (h, slbl)):
            cur, prev = ind.get("macd_hist"), ind.get("macd_hist_prev")
            if cur is not None and prev is not None and prev <= 0 < cur:
                flipped.append(lbl)
        if flipped:
            signs.append("MACD flipped up (" + "+".join(flipped) + ")")
        # 3. RSI recovering off <35 (daily or weekly)
        for ind in (d, w):
            tail = [v for v in (ind.get("rsi_tail") or []) if v is not None]
            if (len(tail) == 3 and tail[0] < tail[1] < tail[2]
                    and min(tail) < 35):
                signs.append("RSI recovering from <35")
                break
        # 4. %B re-entry from below the lower band (D or short TF)
        reentered = []
        for ind, lbl in ((d, "D"), (h, slbl)):
            cur, prev = ind.get("pct_b"), ind.get("pct_b_prev")
            if cur is not None and prev is not None and prev < 0 <= cur:
                reentered.append(lbl)
        if reentered:
            signs.append("%B back inside band (" + "+".join(reentered) + ")")
        # 5. Lower-timeframe lead
        if b.get("4h") == "Bullish" and b.get("daily") == "Bearish":
            signs.append(f"{slbl} bullish, daily still bearish")
        # 6. Bullish RSI divergence (W or D) — only while unspent:
        # price still within the spent gate ABOVE the divergent
        # pivot low (same ATR-scaled gate as the bearish warning,
        # per timeframe: _div_spent_frac).
        _price = r.get("price")
        divs = []
        for ind, lbl in ((w, "W"), (d, "D")):
            if _div_live(ind, "bullish", _price):
                divs.append(lbl)
        if divs:
            signs.append("Bullish RSI divergence (" + "+".join(divs) + ")")
        if len(signs) < 2:
            continue
        row = funds.get(tk) or {}
        fv = row.get("fv_pct")
        quality = bool(row.get("opp_flag") or row.get("undervalued")
                       or (fv is not None and fv <= -25))
        bounce_risk = bool(row.get("trap_flag") or row.get("high_debt"))
        obj = {"signs": signs, "quality": quality, "bounce_risk": bounce_risk}
        r["turnaround"] = obj
        out.append({"ticker": tk, **obj})
    out.sort(key=lambda x: (-len(x["signs"]), not x["quality"], x["ticker"]))
    return out


def _at_fvg_below(r, hl):
    """Price at an unfilled bullish FVG-below zone (weekly or daily):
    inside the zone or within pa_fvg_near_atr_mult x ATR of an edge —
    the fvg_near yardstick, restricted to the below zone. Zones kept
    in hl.fvg are unfilled/partial by construction."""
    price = r.get("price")
    if price is None:
        return False
    tfs = r["timeframes"]
    for tf in ("weekly", "daily"):
        z = ((hl.get("fvg") or {}).get(tf) or {}).get("below")
        atr_v = (tfs.get(tf) or {}).get("atr")
        if not z or atr_v is None:
            continue
        lim = CONFIG.get("pa_fvg_near_atr_mult", 0.5) * atr_v
        if z["low"] <= price <= z["high"]:
            return True
        if min(abs(price - z["low"]), abs(price - z["high"])) <= lim:
            return True
    return False


def build_areas(results, funds, squeeze_up):
    """Buy/sell AREA tags (John, 2026-11-28). Annotation layer only —
    never changes the call. Sets r["area"] on every ok stock and
    returns the top-level (buy_areas, sell_areas) lists.

    BUY AREA — either path, and never with the 🪤 TRAP flag:
      Path A (location + turn): (near daily swing support OR price at
        an unfilled bullish FVG-below zone) AND (turnaround present OR
        KDJ J oversold on weekly/daily OR RSI oversold on weekly/daily)
      Path B (quality turnaround): turnaround with quality and not
        bounce_risk.
    SELL AREA — never for a squeeze_up stock:
      inside the weekly sell zone, OR ((at daily swing resistance OR
      within 3% below the sell-zone low) AND (weekly/daily KDJ J >= 90
      OR weekly/daily RSI >= 70 OR a daily MACD flip down — the flip
      leg suppressed when weekly/daily KDJ/RSI is oversold, John
      2026-12-09: a flip at the lows is washout, not topping)).
    A stock may carry both tags.
    """
    squeeze_set = {s["ticker"] for s in squeeze_up}
    buy_areas, sell_areas = [], []
    for tk, r in results.items():
        if r.get("status") != "ok":
            continue
        hl = r.get("hl") or {}
        tfs = r["timeframes"]
        price = r.get("price")
        row = funds.get(tk) or {}
        ta = r.get("turnaround")
        buy_reasons, sell_reasons = [], []
        # ---------------- BUY ----------------
        if not row.get("trap_flag"):
            turn_bits = []
            if ta:
                turn_bits.append("turnaround signs")
            for tf, lbl in (("weekly", "W"), ("daily", "D")):
                ind = tfs.get(tf) or {}
                if (hl.get("j_extreme") or {}).get(tf) == "os":
                    j = ind.get("kdj_j")
                    turn_bits.append(f"KDJ oversold (J {j:.0f} {lbl})"
                                     if j is not None else f"KDJ oversold ({lbl})")
                if (hl.get("rsi_extreme") or {}).get(tf) == "os":
                    rv = ind.get("rsi")
                    turn_bits.append(f"RSI oversold ({rv:.0f} {lbl})"
                                     if rv is not None else f"RSI oversold ({lbl})")
            loc_bits = []
            if (r.get("sr_near") or {}).get("support"):
                loc_bits.append("near support")
            if _at_fvg_below(r, hl):
                loc_bits.append("at unfilled bullish FVG")
            if loc_bits and turn_bits:
                buy_reasons.append(" + ".join(loc_bits + turn_bits[:2]))
            if ta and ta.get("quality") and not ta.get("bounce_risk"):
                buy_reasons.append("quality turnaround")
        # ---------------- SELL ----------------
        # Display cleanup (John, 2026-12-03): sell_reasons carries
        # ONLY the momentum reasons (the mom_bits). The location
        # clauses ("inside weekly sell zone", "at resistance",
        # "just below weekly sell zone") restated the levels grid's
        # Sell area cell and are gone; a location-only tag (inside
        # the zone, no momentum reason) sets area.sell via sell_hit
        # but leaves sell_reasons empty, and every surface omits
        # the annotation line for it — the grid cell carries it.
        sell_hit = False
        if tk not in squeeze_set:
            if hl.get("in_sell_zone"):
                sell_hit = True
            zone = r.get("sell_zone") or {}
            zlow = zone.get("low")
            near_res = bool((r.get("sr_near") or {}).get("resistance"))
            near_zone = bool(zlow is not None and price is not None
                             and price < zlow and (zlow - price) / zlow <= 0.03)
            if near_res or near_zone:
                mom_bits = []
                for tf, lbl in (("weekly", "W"), ("daily", "D")):
                    ind = tfs.get(tf) or {}
                    j = ind.get("kdj_j")
                    if j is not None and j >= 90:
                        mom_bits.append(f"KDJ stretched (J {j:.0f} {lbl})")
                    rv = ind.get("rsi")
                    if rv is not None and rv >= 70:
                        mom_bits.append(f"RSI overbought ({rv:.0f} {lbl})")
                d = tfs.get("daily") or {}
                # MACD-flip leg suppressed when oversold (John,
                # 2026-12-09): a flip after a drop into support with
                # KDJ/RSI washed out (NVDA: J ~0 W/D, near support,
                # 1.1% below the zone low) is lagging confirmation,
                # not topping — it created a buy+sell contradiction.
                # Stretched KDJ/RSI sell legs are unaffected.
                oversold = any(
                    (hl.get(k) or {}).get(tf) == "os"
                    for k in ("j_extreme", "rsi_extreme")
                    for tf in ("weekly", "daily"))
                if (not oversold
                        and (hl.get("macd_flip") or {}).get("daily")
                        and d.get("macd_hist") is not None
                        and d["macd_hist"] < 0):
                    mom_bits.append("daily MACD flipped down")
                if mom_bits:
                    sell_hit = True
                    reason = mom_bits[0]
                    if len(mom_bits) > 1:
                        reason += f" + {mom_bits[1]}"
                    sell_reasons.append(reason)
        area = {"buy": bool(buy_reasons), "sell": sell_hit,
                "buy_reasons": buy_reasons, "sell_reasons": sell_reasons}
        r["area"] = area
        if area["buy"]:
            buy_areas.append({"ticker": tk, "reasons": buy_reasons})
        if area["sell"] and sell_reasons:
            # Location-only sells stay out of the top-level list so
            # the report's areas section never prints an empty
            # SELL line; area.sell still drives the 🔴 header
            # marker and the trader flag.
            sell_areas.append({"ticker": tk, "reasons": sell_reasons})
    return buy_areas, sell_areas


# ------------------------------------------------------------ trader flag
def build_trader_flags(results, funds, warnings, macro=None):
    """Trader flag (John, 2026-12-01; spec §22). Setup-gated,
    annotation-only: the normal state is absent. Sets
    r["trader_flag"] ("buy" / "sell" / None), r["trader_note"] and
    r["trader_lt"] on every ok stock and returns the top-level
    trader_flags list (one entry per flagged stock). Evaluated after
    every other layer from fields already on the record; it changes
    no call, bias, score, warning or tag. Index records (SPY/QQQ)
    never carry it. SELL wins when both sides qualify.
    The note carries a VIX context bit ("VIX 23.3 elevated") when
    the edition's macro dict provides it (John, 2026-12-08) —
    context at the setup, never a gate: a VIX spike marks washouts,
    so it must not veto the flag.

    BUY (swing) — ALL must hold:
      1. call Up, OR a confirmed turnaround;
      2. a buy area;
      3. fundamentals not net negative on their OWN balance
         (positives − negatives >= 0), and no Up-side sharp
         conflict (TRAP / burning cash under an Up call) — a
         Down-side sharp conflict is a value signal, never a veto;
      4. not in the sell zone;
      5. reward (sell-zone low − price) >= trader_min_rr x risk
         (price − sell trigger);
      6. regime SPLIT: the Up-call path needs regime_conflict
         false; the confirmed-turnaround path is exempt and the
         note carries a "vs regime" marker instead.
    Long-term variant: a BUY whose source fundamentals row also
    shows fv_pct <= trader_lt_fv_pct or the undervalued flag is
    the LT variant (displayed "BUY · LT"); the target is a
    waypoint, not an exit.
    SELL (a holder's exit day) — ANY one:
      1. a sell area;
      2. trigger danger AND a downside warning this edition.
    PLUS a geometry gate (John, 2026-12-04): the short's
    reward/risk — (price − support) / (sell-zone high − price) —
    must be >= trader_min_rr_sell (1.0). A name already sitting on
    support, or whose invalidation zone is far above, is a bad
    short by construction and gets no flag; when the RR cannot be
    computed (no sell zone or no support) there is no defined
    stop, so no flag either. BUY's gate stays trader_min_rr (2.0).
    Earnings are a caveat, not a blocker: the flag carries the
    record's earn_suffix when present."""
    out = []
    downside_set = {w.get("ticker") for w in (warnings or [])
                    if w.get("kind") == "downside"}
    # VIX context bit (John, 2026-12-08): fear level at the setup,
    # annotation only — never a gate on the flag.
    _m = macro or {}
    _vix_level = _m.get("vix_level")
    _vix_band = _m.get("vix_band")
    vix_bit = None
    if _vix_level is not None:
        vix_bit = f"VIX {_vix_level:.1f}"
        if _vix_band:
            vix_bit += f" {_vix_band}"
    min_rr = CONFIG.get("trader_min_rr", 2.0)
    min_rr_sell = CONFIG.get("trader_min_rr_sell", 1.0)
    lt_fv = CONFIG.get("trader_lt_fv_pct", -25.0)
    for tk, r in results.items():
        r["trader_flag"] = None
        r["trader_note"] = None
        r["trader_lt"] = False
        r["trader_rr"] = None
        if r.get("status") != "ok" or r.get("index"):
            continue
        price = r.get("price")
        if price is None:
            continue
        fa = r.get("fundamentals") or {}
        row = funds.get(tk) or {}
        hl = r.get("hl") or {}
        area = r.get("area") or {}
        ta = r.get("turnaround") or {}
        zone = r.get("sell_zone") or {}
        trigger = r.get("sell_trigger")
        support = r.get("support")
        earn = r.get("earn_suffix") or ""
        # ---- BUY ----
        buy_rr = None
        buy_path = None
        if r.get("call") == "Up":
            buy_path = "up"
        elif ta.get("confirmed"):
            buy_path = "turnaround"
        if buy_path and area.get("buy"):
            net = len(fa.get("positives") or []) \
                - len(fa.get("negatives") or [])
            up_sharp = bool(fa.get("sharp_conflict")) \
                and r.get("call") == "Up"
            if net >= 0 and not up_sharp \
                    and not hl.get("in_sell_zone"):
                zlow = zone.get("low")
                if (trigger is not None and zlow is not None
                        and price > trigger and zlow > price):
                    risk = price - trigger
                    reward = zlow - price
                    if risk > 0 and reward > 0:
                        buy_rr = reward / risk
        buy = bool(buy_path and area.get("buy") and buy_rr is not None
                   and buy_rr >= min_rr
                   and not (buy_path == "up"
                            and r.get("regime_conflict")))
        # ---- SELL ----
        sell_raw = bool(area.get("sell")
                        or (hl.get("trigger_danger")
                            and tk in downside_set))
        # Geometry gate (John, 2026-12-04): compute the short's RR
        # first; the flag fires only when it clears
        # trader_min_rr_sell. No computable RR = no defined stop =
        # no flag.
        ztrig = zone.get("high")
        sell_rr = None
        if (ztrig is not None and support is not None
                and ztrig > price > support):
            sell_rr = (price - support) / (ztrig - price)
        sell = bool(sell_raw and sell_rr is not None
                    and sell_rr >= min_rr_sell)
        # SELL wins ties.
        if sell:
            bits = [f"entry {money(price)}"]
            if ztrig is not None:
                bits.append(f"exit above {money(ztrig)}")
            if support is not None:
                bits.append(f"target {money(support)}")
            if sell_rr is not None:
                bits.append(f"RR {sell_rr:.1f}×")
            if vix_bit:
                bits.append(vix_bit)
            note = "SELL — " + " · ".join(bits) + earn
            r["trader_flag"] = "sell"
            r["trader_note"] = note
            r["trader_rr"] = (round(sell_rr, 2)
                              if sell_rr is not None else None)
            out.append({"ticker": tk, "side": "sell", "lt": False,
                        "entry": price, "trigger": ztrig,
                        "target": support,
                        "rr": (round(sell_rr, 2)
                               if sell_rr is not None else None),
                        "vix_level": _vix_level,
                        "vix_band": _vix_band,
                        "note": note})
        elif buy:
            fv = row.get("fv_pct")
            lt = bool(row.get("undervalued")
                      or (fv is not None and fv <= lt_fv))
            r["trader_lt"] = lt
            lbl = "BUY · LT" if lt else "BUY"
            bits = [f"entry {money(price)}",
                    f"exit trigger: close below {money(trigger)}",
                    f"target {money(zone['low'])}",
                    f"RR {buy_rr:.1f}×"]
            if vix_bit:
                bits.append(vix_bit)
            note = f"{lbl} — " + " · ".join(bits)
            if lt:
                note += " · LT: target is a waypoint, not an exit"
            if buy_path == "turnaround" and r.get("regime_conflict"):
                note += " · vs regime"
            note += earn
            r["trader_flag"] = "buy"
            r["trader_note"] = note
            r["trader_rr"] = round(buy_rr, 2)
            out.append({"ticker": tk, "side": "buy", "lt": lt,
                        "entry": price, "trigger": trigger,
                        "target": zone.get("low"),
                        "rr": round(buy_rr, 2),
                        "vix_level": _vix_level,
                        "vix_band": _vix_band,
                        "note": note})
    out.sort(key=lambda e: e["ticker"])
    return out


def load_trades():
    """Paper-trade ledger rows (spec §22), oldest first."""
    rows = []
    try:
        with open(TRADES_LEDGER) as f:
            for line in f:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
    except Exception:
        pass
    return rows


def update_trades_ledger(results, prev_edition, run_date, daily_frames):
    """Paper-trade ledger (spec §22). A flag that was not set in the
    previous edition opens a paper trade; open trades are checked on
    each later edition's daily closes only — BUY stops on the first
    close <= trigger (−1R), hits target on the first close >= target
    (+rr R), else expires after trader_expire_days trading days,
    scored at the market R. SELL mirrors. Batch runs only; never
    raises — a ledger failure must not break the TA run. Returns
    (opened, closed) counts."""
    try:
        prev_flags = {}
        if prev_edition:
            for s in prev_edition.get("stocks") or []:
                if s.get("trader_flag"):
                    prev_flags[s.get("ticker")] = s["trader_flag"]
        rows = load_trades()
        expire_days = int(CONFIG.get("trader_expire_days", 15))
        opened = closed = 0
        # New flags open trades (deduped by date+ticker+side so a
        # same-day re-run never opens a second trade).
        seen = {(r.get("date"), r.get("ticker"), r.get("side"))
                for r in rows}
        for tk, r in results.items():
            if r.get("status") != "ok" or r.get("index"):
                continue
            side = r.get("trader_flag")
            if not side:
                continue
            if prev_flags.get(tk) == side:
                continue
            if (run_date, tk, side) in seen:
                continue
            zone = r.get("sell_zone") or {}
            if side == "buy":
                trig, tgt = r.get("sell_trigger"), zone.get("low")
                rr = r.get("trader_rr")
            else:
                trig, tgt = zone.get("high"), r.get("support")
                rr = r.get("trader_rr")
            rows.append({"date": run_date, "ticker": tk, "side": side,
                         "entry": r.get("price"), "trigger": trig,
                         "target": tgt, "rr": rr, "status": "open",
                         "close_date": None, "close_reason": None,
                         "close_price": None, "r_multiple": None})
            seen.add((run_date, tk, side))
            opened += 1
        # Check open trades against daily closes after the trade date.
        for tr in rows:
            if tr.get("status") != "open":
                continue
            tk = tr.get("ticker")
            df = daily_frames.get(tk)
            if df is None or len(df) == 0:
                continue
            tdate = tr.get("date")
            try:
                closes = [(idx.date().isoformat(), float(row["Close"]))
                          for idx, row in df.iterrows()
                          if idx.date().isoformat() > tdate]
            except Exception:
                continue
            if not closes:
                continue
            entry, trig, tgt = (tr.get("entry"), tr.get("trigger"),
                                tr.get("target"))
            side = tr.get("side")
            risk = None
            if entry is not None and trig is not None:
                risk = abs(entry - trig) if side == "buy" \
                    else abs(trig - entry)
            outcome = None
            for cdate, cclose in closes:
                if side == "buy":
                    if trig is not None and cclose <= trig:
                        outcome = ("stopped", cdate, cclose, -1.0)
                        break
                    if tgt is not None and cclose >= tgt:
                        outcome = ("target", cdate, cclose, tr.get("rr"))
                        break
                else:
                    if trig is not None and cclose >= trig:
                        outcome = ("stopped", cdate, cclose, -1.0)
                        break
                    if tgt is not None and cclose <= tgt:
                        outcome = ("target", cdate, cclose, tr.get("rr"))
                        break
            if outcome is None and len(closes) >= expire_days:
                cdate, cclose = closes[-1]
                r_mult = None
                if risk and risk > 0 and entry is not None:
                    r_mult = ((cclose - entry) if side == "buy"
                              else (entry - cclose)) / risk
                outcome = ("expired", cdate, cclose,
                           (round(r_mult, 2)
                            if r_mult is not None else None))
            if outcome is not None:
                reason, cdate, cclose, r_mult = outcome
                tr["status"] = "closed"
                tr["close_reason"] = reason
                tr["close_date"] = cdate
                tr["close_price"] = round(cclose, 2)
                tr["r_multiple"] = (round(r_mult, 2)
                                    if r_mult is not None else None)
                closed += 1
        if opened or closed:
            with open(TRADES_LEDGER, "w") as f:
                for row in rows:
                    f.write(json.dumps(row) + "\n")
        return opened, closed
    except Exception:
        return 0, 0


# ------------------------------------------------------- alignment counter
_ALIGN_FAMILIES = (
    ("momentum_turn", "Momentum turn"),
    ("rsi_state", "RSI state"),
    ("price_action", "Price action"),
    ("band", "Band behavior"),
    ("tf_align", "Timeframe alignment"),
    ("divergence", "Divergence"),
)


def align_tooltip_text(r):
    """Tooltip text for the ▲n · ▼m chip: the counted families and
    their timeframes, plus breadth. The popup rebuilds this same
    wording from align_detail (see ta_spec §27); the chat card
    calls this helper."""
    det = r.get("align_detail") or {}
    if not det:
        return None
    labels = dict(_ALIGN_FAMILIES)
    parts = []
    for side, sym in (("up", "▲"), ("down", "▼")):
        fams = [(fam, det[fam][side]) for fam in det
                if det[fam].get(side)]
        if not fams:
            continue
        segs = [f"{labels.get(fam, fam)} ({', '.join(tfs)})"
                for fam, tfs in fams]
        parts.append(f"{sym} {len(fams)}: " + "; ".join(segs))
    if not parts:
        return None
    txt = " · ".join(parts)
    bu, bd = r.get("align_breadth_up"), r.get("align_breadth_down")
    broad = []
    if bu:
        broad.append(f"{bu} up famil{'y' if bu == 1 else 'ies'} on 2+ timeframes")
    if bd:
        broad.append(f"{bd} down famil{'y' if bd == 1 else 'ies'} on 2+ timeframes")
    if broad:
        txt += " · Broad: " + "; ".join(broad)
    return txt


def build_alignment(results):
    """Alignment counter (John, 2026-11-30; multi-timeframe,
    2026-12-01): per stock, align_up (▲) and align_down (▼)
    counted at FAMILY level — each family contributes at most 1
    per side, from fields the engine already computes. Every
    family is evaluated on EVERY timeframe where it exists (KDJ
    weekly+daily only, never the short timeframe; candlesticks
    and chart patterns weekly+daily only; MACD flips, RSI, %B
    and structure on all three), so timeframes never inflate the
    count — but breadth is recorded: per counted family, which
    side and on which timeframes it fired (align_detail), and per
    side a breadth figure = how many of that side's counted
    families fired on 2 or more timeframes (align_breadth_up /
    align_breadth_down). Fundamentals and options/short-interest
    positioning stay out. Annotation only — never changes a
    call, a bias or a warning, and the turnaround watch is
    untouched."""
    cfg = CONFIG.get("counter") or {}
    rsi_lo = cfg.get("rsi_recover_below", 35)
    rsi_hi = cfg.get("rsi_rollover_above", 65)
    rsi_mid = cfg.get("rsi_mid", 50)
    for tk, r in results.items():
        if r.get("status") != "ok":
            continue
        tfs = r.get("timeframes") or {}
        price = r.get("price")
        slbl = r.get("tf_short") or short_tf_label(tk)
        # {family: {"up": [tf labels], "down": [tf labels]}}
        det = {}

        def _hit(fam, side, lbl):
            det.setdefault(fam, {}).setdefault(side, [])
            if lbl not in det[fam][side]:
                det[fam][side].append(lbl)

        _all = [("weekly", "W"), ("daily", "D"), ("4h", slbl)]
        _wd = [("weekly", "W"), ("daily", "D")]
        # 1. Momentum turn: MACD histogram flip (all three TFs)
        # or a fresh KDJ cross (weekly + daily only).
        for tfk, lbl in _all:
            ind = tfs.get(tfk) or {}
            cur, prev = ind.get("macd_hist"), ind.get("macd_hist_prev")
            if cur is not None and prev is not None:
                if prev <= 0 < cur:
                    _hit("momentum_turn", "up", lbl)
                elif prev >= 0 > cur:
                    _hit("momentum_turn", "down", lbl)
        for tfk, lbl in _wd:
            ind = tfs.get(tfk) or {}
            if ind.get("kdj_cross_up_recent"):
                _hit("momentum_turn", "up", lbl)
            if ind.get("kdj_cross_down_recent"):
                _hit("momentum_turn", "down", lbl)
        # 2. RSI state: recovering (rose over each of the last 2
        # bars after <35 — the turnaround sign-3 shape — or
        # crossed up through 50) / rolling over (mirror: fell
        # over each of the last 2 bars after >65, or crossed down
        # through 50). All three TFs.
        for tfk, lbl in _all:
            ind = tfs.get(tfk) or {}
            tail = [v for v in (ind.get("rsi_tail") or []) if v is not None]
            rsi, rsi_prev = ind.get("rsi"), ind.get("rsi_prev")
            if (len(tail) == 3 and tail[0] < tail[1] < tail[2]
                    and min(tail) < rsi_lo):
                _hit("rsi_state", "up", lbl)
            elif (rsi is not None and rsi_prev is not None
                    and rsi_prev < rsi_mid <= rsi):
                _hit("rsi_state", "up", lbl)
            if (len(tail) == 3 and tail[0] > tail[1] > tail[2]
                    and max(tail) > rsi_hi):
                _hit("rsi_state", "down", lbl)
            elif (rsi is not None and rsi_prev is not None
                    and rsi_prev > rsi_mid >= rsi):
                _hit("rsi_state", "down", lbl)
        # 3. Price action: a SCORED event only (volume-gated, per
        # the existing pa rules — light-volume patterns never
        # count). Weekly + daily only.
        for tfk, lbl in _wd:
            ind = tfs.get(tfk) or {}
            cp = ind.get("candle_pattern") or {}
            if cp.get("scored"):
                if (cp.get("dir") or 0) > 0:
                    _hit("price_action", "up", lbl)
                elif (cp.get("dir") or 0) < 0:
                    _hit("price_action", "down", lbl)
            ch = ind.get("chart_pattern") or {}
            if ch.get("scored"):
                if ch.get("kind") in ("double_bottom", "range_break_up"):
                    _hit("price_action", "up", lbl)
                elif ch.get("kind") in ("double_top", "range_break_down"):
                    _hit("price_action", "down", lbl)
        # 4. Band behavior: %B re-entry from below (mirror of
        # turnaround sign 4) / fall back from above the upper
        # band. All three TFs.
        for tfk, lbl in _all:
            ind = tfs.get(tfk) or {}
            cur, prev = ind.get("pct_b"), ind.get("pct_b_prev")
            if cur is not None and prev is not None:
                if prev < 0 <= cur:
                    _hit("band", "up", lbl)
                elif prev > 1 >= cur:
                    _hit("band", "down", lbl)
        # 5. Timeframe alignment: all three biases agree.
        b = r.get("biases") or {}
        if (b.get("weekly") == "Bullish" and b.get("daily") == "Bullish"
                and b.get("4h") == "Bullish"):
            for _tfk, lbl in _all:
                _hit("tf_align", "up", lbl)
        elif (b.get("weekly") == "Bearish" and b.get("daily") == "Bearish"
                and b.get("4h") == "Bearish"):
            for _tfk, lbl in _all:
                _hit("tf_align", "down", lbl)
        # 6. Divergence: spent-gated only (the same _div_live gate
        # as the warnings and the turnaround watch). Weekly +
        # daily only.
        for tfk, lbl in _wd:
            ind = tfs.get(tfk) or {}
            if _div_live(ind, "bullish", price):
                _hit("divergence", "up", lbl)
            if _div_live(ind, "bearish", price):
                _hit("divergence", "down", lbl)
        r["align_up"] = sum(1 for fam in det if det[fam].get("up"))
        r["align_down"] = sum(1 for fam in det if det[fam].get("down"))
        r["align_detail"] = det
        r["align_breadth_up"] = sum(
            1 for fam in det if len(det[fam].get("up") or []) >= 2)
        r["align_breadth_down"] = sum(
            1 for fam in det if len(det[fam].get("down") or []) >= 2)


# ------------------------------------------------------------------ ledger
def load_ledger():
    rows = []
    if os.path.exists(LEDGER):
        with open(LEDGER) as f:
            for line in f:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
    return rows


def score_matured_calls(rows, daily_frames):
    """Score calls whose 5-trading-day outcome is now observable.

    Uses each ticker's freshly fetched daily bars: find the bar on/just
    before the call's as_of date, step 5 trading days forward, compare.
    Mutates rows in place; returns True if anything changed.
    """
    changed = False
    for row in rows:
        if row.get("scored") or row["ticker"] not in daily_frames:
            continue
        df = daily_frames[row["ticker"]]
        if df is None:
            continue
        dates = [d.date().isoformat() for d in df.index]
        if row["as_of"] not in dates:
            prior = [d for d in dates if d <= row["as_of"]]
            if not prior:
                continue
            idx = dates.index(prior[-1])
        else:
            idx = dates.index(row["as_of"])
        if idx + 5 >= len(df):
            continue  # not matured yet
        p0 = float(df["Close"].iloc[idx])
        p1 = float(df["Close"].iloc[idx + 5])
        move = (p1 / p0 - 1.0) * 100.0 if p0 else 0.0
        call = row["call"]
        # ATR-scaled band (John, 2026-11-28): each row is judged
        # against its own band, stored at call time; rows predating
        # the field fall back to the old flat 1%.
        band = row.get("score_band_pct")
        if not (isinstance(band, (int, float)) and band > 0):
            band = 1.0
        correct = (
            (call == "Up" and move > band)
            or (call == "Down" and move < -band)
            or (call == "Sideways" and abs(move) <= band)
        )
        row["scored"] = True
        row["move_5d_pct"] = round(move, 2)
        row["correct"] = bool(correct)
        changed = True
    return changed


def accuracy_summary(rows):
    matured = [r for r in rows if r.get("scored")]
    if not matured:
        return None
    recent = matured[-20:]
    hits = sum(1 for r in recent if r["correct"])
    return {"matured": len(recent), "correct": hits,
            "pct": round(hits / len(recent) * 100.0, 1)}


# ------------------------------------------------------- day-over-day diff
# Major-changes layer (John, 2026-11-28): each new edition is compared
# against the previous stored edition and only MAJOR events are kept —
# the kind that could change sentiment or the read: call changes,
# timeframe-bias changes, alignment gained/lost, warning kinds added
# or cleared, turnaround-watch membership, buy/sell area tags,
# squeeze-up membership, and entering/leaving the weekly sell zone or
# the exit-trigger danger band. Price / RSI / level drift, chip churn,
# wall-OI drift and fundamentals-note edits are NOT changes. The diff
# is read-only annotation: it never touches a call or a bias.
_DIFF_TFS = (("weekly", "Weekly"), ("daily", "Daily"), ("4h", "4H"))
_DIFF_WARN_ORDER = ("downside", "divergence", "top", "regime")
_DIFF_WARN_LABEL = {"downside": "Downside", "divergence": "Divergence",
                    "top": "Top", "regime": "Regime"}


def _stock_diff_state(stock, warn_kinds, in_squeeze):
    """The diff-relevant state of one stock. Works on both the feed
    edition stock shape and the ta_latest / lookup stock shape — both
    carry call / biases / hl / turnaround / area under the same keys."""
    hl = stock.get("hl") or {}
    area = stock.get("area") or {}
    return {
        "call": stock.get("call"),
        "tf_short": stock.get("tf_short"),
        "biases": stock.get("biases") or {},
        "aligned": hl.get("aligned"),
        "warn_kinds": set(warn_kinds),
        "turnaround": bool(stock.get("turnaround")),
        "buy": bool(area.get("buy")),
        "sell": bool(area.get("sell")),
        "squeeze": bool(in_squeeze),
        "in_sell_zone": bool(hl.get("in_sell_zone")),
        "trigger_danger": bool(hl.get("trigger_danger")),
        "trader_flag": stock.get("trader_flag"),
        "trader_lt": bool(stock.get("trader_lt")),
        "align_up": stock.get("align_up"),
        "align_down": stock.get("align_down"),
    }


def _edition_diff_states(edition):
    """{ticker: diff state} for a whole feed-shaped edition dict."""
    warn = {}
    for w in edition.get("warnings") or []:
        warn.setdefault(w.get("ticker"), set()).add(w.get("kind") or "downside")
    sq = {e.get("ticker") for e in edition.get("squeeze_up") or []}
    out = {}
    for s in edition.get("stocks") or []:
        tk = s.get("ticker")
        if tk:
            out[tk] = _stock_diff_state(s, warn.get(tk, ()), tk in sq)
    return out


def _diff_states(prev, new):
    """Major-change strings between two _stock_diff_state dicts, in a
    fixed order: call, biases, alignment, warnings, turnaround, area
    tags, squeeze, sell-zone / trigger proximity."""
    ch = []
    if prev["call"] != new["call"]:
        ch.append(f"Call {prev['call']} → {new['call']}")
    for tf, lbl in _DIFF_TFS:
        if tf == "4h":
            lbl = new.get("tf_short") or lbl
        o, n = prev["biases"].get(tf), new["biases"].get(tf)
        if o is not None and n is not None and o != n:
            ch.append(f"{lbl} bias {o} → {n}")
    if prev["aligned"] is None and new["aligned"] is not None:
        ch.append("Now aligned on all 3 timeframes")
    elif prev["aligned"] is not None and new["aligned"] is None:
        ch.append("No longer aligned")
    # Alignment counter (2026-12-03): an event when either counter
    # moves by >= major_change_min between editions. Editions
    # before the counter (align_* None on either side) skip.
    _mc_min = (CONFIG.get("counter") or {}).get("major_change_min", 2)
    for _side, _sym in (("align_up", "▲"), ("align_down", "▼")):
        _o, _n = prev.get(_side), new.get(_side)
        if (_o is not None and _n is not None
                and abs(_n - _o) >= _mc_min):
            ch.append(f"{_sym} alignments {_o}→{_n}")
    for kind in _DIFF_WARN_ORDER:
        if kind in new["warn_kinds"] and kind not in prev["warn_kinds"]:
            ch.append(f"New ⚠️ {kind} warning")
        elif kind in prev["warn_kinds"] and kind not in new["warn_kinds"]:
            ch.append(f"{_DIFF_WARN_LABEL[kind]} warning cleared")
    if new["turnaround"] and not prev["turnaround"]:
        ch.append("Entered turnaround watch")
    elif prev["turnaround"] and not new["turnaround"]:
        ch.append("Left turnaround watch")
    if new["buy"] and not prev["buy"]:
        ch.append("Now in a 🟢 buy area")
    elif prev["buy"] and not new["buy"]:
        ch.append("Buy area tag cleared")
    if new["sell"] and not prev["sell"]:
        ch.append("Now in a 🔴 sell area")
    elif prev["sell"] and not new["sell"]:
        ch.append("Sell area tag cleared")
    if new["squeeze"] and not prev["squeeze"]:
        ch.append("Entered 🚀 squeeze-up list")
    elif prev["squeeze"] and not new["squeeze"]:
        ch.append("Left 🚀 squeeze-up list")
    if new["in_sell_zone"] and not prev["in_sell_zone"]:
        ch.append("Entered the weekly sell zone")
    elif prev["in_sell_zone"] and not new["in_sell_zone"]:
        ch.append("Left the weekly sell zone")
    if new["trigger_danger"] and not prev["trigger_danger"]:
        ch.append("Now within 0.5x ATR of the exit trigger")
    elif prev["trigger_danger"] and not new["trigger_danger"]:
        ch.append("No longer near the exit trigger")
    # Trader flag (John, 2026-12-01; spec §22): set / cleared.
    _tf_lbl = {"buy": "BUY · LT" if new.get("trader_lt") else "BUY",
               "sell": "SELL"}
    if new["trader_flag"] and new["trader_flag"] != prev.get("trader_flag"):
        ch.append(f"Trader flag set: "
                  f"{_tf_lbl.get(new['trader_flag'], new['trader_flag'])}")
    elif prev["trader_flag"] and not new["trader_flag"]:
        ch.append("Trader flag cleared")
    return ch


def compute_major_changes(prev_edition, new_edition):
    """Diff two feed-shaped editions. Returns (per_stock, major):
    per_stock {ticker: [change strings]} for stocks with >= 1 change,
    major [{ticker, changes}] ordered call-changes first (a call
    change is always the first string when present), then
    alphabetical. Stocks missing from either edition, or without a
    call on either side (no-data), are skipped. No previous edition
    -> ({}, [])."""
    if not prev_edition:
        return {}, []
    prev_states = _edition_diff_states(prev_edition)
    new_states = _edition_diff_states(new_edition)
    per_stock = {}
    for tk, ns in new_states.items():
        ps = prev_states.get(tk)
        if ps is None or ps["call"] is None or ns["call"] is None:
            continue
        ch = _diff_states(ps, ns)
        if ch:
            per_stock[tk] = ch
    call_first = sorted(t for t, ch in per_stock.items()
                        if ch[0].startswith("Call "))
    rest = sorted(t for t in per_stock if t not in set(call_first))
    major = [{"ticker": tk, "changes": per_stock[tk]}
             for tk in call_first + rest]
    return per_stock, major


# --------------------------------------------- turnaround confirmation
# Confirmation layer (John, 2026-11-29): a turnaround-watch name is
# CONFIRMED when it was already on the watch in the previous edition
# AND shows progression since then — more bottoming signs, a better
# daily bias label, or a better overall call — AND has not made a new
# low (the new edition's latest close is not below the previous
# edition's recorded support). `days` counts consecutive editions on
# the watch including the new one, capped by the stored history (the
# feed keeps 3 editions, so at most new + 2 back). Read-only
# annotation, like the major-changes layer: qualification, calls,
# biases and warnings are never touched.
_BIAS_RANK = {"Bearish": 0, "Neutral": 1, "Bullish": 2}
_CALL_RANK = {"Down": 0, "Sideways": 1, "Up": 2}


def _turnaround_confirmation(new_s, prev_s, prevprev_on_watch):
    """(confirmed, days, confirm_note) for one turnaround-watch
    stock. new_s / prev_s are feed-shaped stock dicts (price, call,
    biases, support, turnaround); both shapes the engine uses carry
    those keys. prev_s None, or the stock not on the watch in the
    previous edition, means day 1 and never confirmed."""
    if not prev_s or not prev_s.get("turnaround"):
        return False, 1, None
    days = 3 if prevprev_on_watch else 2
    markers = []
    ns = len((new_s.get("turnaround") or {}).get("signs") or [])
    ps = len((prev_s.get("turnaround") or {}).get("signs") or [])
    if ns > ps:
        markers.append(f"signs {ps}→{ns}")
    nb = (new_s.get("biases") or {}).get("daily")
    pb = (prev_s.get("biases") or {}).get("daily")
    if nb in _BIAS_RANK and pb in _BIAS_RANK \
            and _BIAS_RANK[nb] > _BIAS_RANK[pb]:
        markers.append(f"daily bias {pb}→{nb}")
    nc, pc = new_s.get("call"), prev_s.get("call")
    if nc in _CALL_RANK and pc in _CALL_RANK \
            and _CALL_RANK[nc] > _CALL_RANK[pc]:
        markers.append(f"call {pc}→{nc}")
    price, sup = new_s.get("price"), prev_s.get("support")
    new_low = price is not None and sup is not None and price < sup
    confirmed = bool(markers) and not new_low
    return confirmed, days, (", ".join(markers) if confirmed else None)


def apply_trigger_hysteresis(records, prev_edition):
    """Trigger-danger hysteresis (John, 2026-12-05): the raw
    danger state turns on inside trigger_danger_atr_mult x daily
    ATR above the exit trigger; once on (previous edition), it
    stays on until price clears trigger_danger_off_mult x ATR.
    The dead band stops the state — and everything that reads it
    (the sell-row danger tint, the trader-flag SELL path, the
    major-changes entry/exit events) — flickering when price
    hovers at the band edge. hl.trigger_danger carries the
    effective state; hl.trigger_danger_raw keeps the raw one.
    Entry is immediate: a first breach never waits a day."""
    prev_on = {}
    if prev_edition:
        for s in prev_edition.get("stocks") or []:
            if isinstance(s, dict) and s.get("ticker"):
                prev_on[s["ticker"]] = bool(
                    (s.get("hl") or {}).get("trigger_danger"))
    off_mult = CONFIG.get("trigger_danger_off_mult", 0.75)
    for r in records:
        hl = r.get("hl")
        if not isinstance(hl, dict):
            continue
        raw = bool(hl.get("trigger_danger"))
        hl["trigger_danger_raw"] = raw
        eff = raw
        if not raw and prev_on.get(r.get("ticker")):
            price, trig = r.get("price"), r.get("sell_trigger")
            atr = ((r.get("timeframes") or {}).get("daily")
                   or {}).get("atr")
            if price and trig and atr:
                eff = bool((price - trig) <= off_mult * atr)
        hl["trigger_danger"] = eff


def attach_squeeze_coils(records, cn=False):
    """Squeeze-coil annotation (John, 2026-12-05): when a TA name
    is a member of the weekly squeeze scan, attach its coil range
    and weeks-in-squeeze from the scan's dashboard dump so the
    popup / chat card / report can show the one line — the coil
    low is usually the same level as TA support. Annotation
    only; membership is the scan's, refreshed on its Saturday
    cadence, so the line can lag a membership change by one TA
    run. Missing file or row: the record simply carries none."""
    path = os.path.join(
        BASE, "dashboard_data_cn_squeeze.json" if cn
        else "dashboard_data_squeeze.json")
    try:
        with open(path) as f:
            rows = (json.load(f) or {}).get("stocks") or []
    except Exception:
        rows = []
    coils = {}
    for row in rows:
        sq = row.get("squeeze") if isinstance(row, dict) else None
        if row.get("status") == "squeeze" and isinstance(sq, dict) \
                and sq.get("coil_low") is not None \
                and sq.get("coil_high") is not None:
            coils[row["ticker"]] = {
                "coil_low": sq["coil_low"],
                "coil_high": sq["coil_high"],
                "weeks": sq.get("weeks")}
    for r in records:
        c = coils.get(r.get("ticker"))
        if c:
            r["squeeze_coil"] = c


def apply_turnaround_confirmations(new_stocks, top_turnarounds,
                                   prev_edition, prevprev_edition):
    """Stamp confirmed / days / confirm_note onto the new edition's
    turnaround entries — both the per-stock dicts in new_stocks
    (feed-shaped) and the top-level turnarounds list (matched by
    ticker). Stocks not on the watch are untouched."""
    prev_map = {}
    if prev_edition:
        prev_map = {s.get("ticker"): s
                    for s in prev_edition.get("stocks") or []}
    prevprev_watch = set()
    if prevprev_edition:
        prevprev_watch = {s.get("ticker")
                          for s in prevprev_edition.get("stocks") or []
                          if s.get("turnaround")}
    by_ticker = {}
    for s in new_stocks:
        ta = s.get("turnaround")
        if not ta:
            continue
        got = _turnaround_confirmation(
            s, prev_map.get(s.get("ticker")),
            s.get("ticker") in prevprev_watch)
        ta["confirmed"], ta["days"], ta["confirm_note"] = got
        by_ticker[s.get("ticker")] = got
    for entry in top_turnarounds or []:
        got = by_ticker.get(entry.get("ticker"))
        if got:
            entry["confirmed"], entry["days"], entry["confirm_note"] = got


def _lookup_turnaround_confirmation(tk, r):
    """Confirmation fields for a single-ticker (lookup) run, from
    the stored feed editions. When the newest stored edition is the
    same market state as this run (same as_of), its stored fields
    are reused when present; otherwise the fresh state is judged
    against it as the previous edition. Tickers absent from the
    stored editions (not on the watchlist) get day 1, never
    confirmed. Never raises — a lookup must not break over this."""
    try:
        ta = r.get("turnaround")
        if not ta or not os.path.exists(FEED_JSON):
            return
        with open(FEED_JSON) as f:
            editions = (json.load(f) or {}).get("editions") or []
        if editions and editions[0].get("as_of") == r.get("as_of"):
            stored = {s.get("ticker"): s
                      for s in editions[0].get("stocks") or []}
            sta = (stored.get(tk) or {}).get("turnaround") or {}
            if "confirmed" in sta:
                ta["confirmed"] = sta.get("confirmed")
                ta["days"] = sta.get("days")
                ta["confirm_note"] = sta.get("confirm_note")
                return
            editions = editions[1:]
        prev = editions[0] if editions else None
        prevprev = editions[1] if len(editions) > 1 else None
        prev_map = {}
        if prev:
            prev_map = {s.get("ticker"): s for s in prev.get("stocks") or []}
        prevprev_watch = set()
        if prevprev:
            prevprev_watch = {s.get("ticker")
                              for s in prevprev.get("stocks") or []
                              if s.get("turnaround")}
        new_s = {"ticker": tk, "price": r.get("price"),
                 "call": r.get("call"), "biases": r.get("biases"),
                 "turnaround": ta}
        got = _turnaround_confirmation(new_s, prev_map.get(tk),
                                       tk in prevprev_watch)
        ta["confirmed"], ta["days"], ta["confirm_note"] = got
    except Exception:
        pass


def _lookup_changes(tk, r):
    """Day-over-day major changes for a single-ticker (lookup) run,
    against the newest stored feed edition. When that edition's as_of
    matches this run's as_of, its stored per-stock changes describe
    exactly this state and are reused; otherwise the fresh state is
    diffed against the stored edition directly. Tickers absent from
    the stored edition (not on the watchlist) get []. Never raises —
    a lookup must not break over the diff layer."""
    try:
        if not os.path.exists(FEED_JSON):
            return []
        with open(FEED_JSON) as f:
            editions = (json.load(f) or {}).get("editions") or []
        if not editions:
            return []
        latest = editions[0]
        stored = {s.get("ticker"): s for s in latest.get("stocks") or []}
        if tk not in stored:
            return []
        if latest.get("as_of") == r.get("as_of"):
            return list(stored[tk].get("changes") or [])
        prev_states = _edition_diff_states(latest)
        ps = prev_states.get(tk)
        if ps is None or ps["call"] is None or r.get("call") is None:
            return []
        kinds = {(w.get("kind") or "downside") for w in r.get("warnings") or []}
        ns = _stock_diff_state(r, kinds, bool(r.get("squeeze")))
        return _diff_states(ps, ns)
    except Exception:
        return []


# --------------------------------------------------------------------- main
def fmt(v, nd=2):
    return "n/a" if v is None else f"{v:,.{nd}f}"


def mark(line, marked):
    """Markdown has no color: out-of-the-ordinary lines get a leading ◆
    and full bold."""
    if not marked:
        return line
    body = line[2:] if line.startswith("- ") else line
    return f"- ◆ **{body}**"


def kdj_seg(ind, label):
    """One timeframe's KDJ segment for the report: 'W 45/38 (J 59)'."""
    if not ind or ind.get("kdj_k") is None:
        return f"{label} n/a"
    return f"{label} {ind['kdj_k']:.0f}/{ind['kdj_d']:.0f} (J {ind['kdj_j']:.0f})"


TF_SHORT = {"weekly": "W", "daily": "D", "4h": "4H"}


def sr_near(price, support, resistance, atr_daily):
    """S/R proximity flags (display-only, John 2026-11-28): a level is
    'near' when price is within sr_near_atr_mult x daily ATR of it —
    the same proximity yardstick as fvg_near. The displayed S/R are
    the daily swing levels, so the daily ATR is the right scale."""
    out = {"support": False, "resistance": False}
    if price is None or atr_daily is None:
        return out
    lim = CONFIG.get("sr_near_atr_mult", 0.5) * atr_daily
    if support is not None:
        out["support"] = bool(abs(price - support) <= lim)
    if resistance is not None:
        out["resistance"] = bool(abs(price - resistance) <= lim)
    return out


# ------------------------------------------------- market context (2026-11-28)
_BENCH_CACHE = {}
EARNINGS_CACHE = os.path.join(BASE, "earnings_cache.json")
_EARNINGS_CACHE_FILE = None


def _earnings_cache_file():
    global _EARNINGS_CACHE_FILE
    if _EARNINGS_CACHE_FILE is None:
        _EARNINGS_CACHE_FILE = DatedCacheFile(EARNINGS_CACHE)
    return _EARNINGS_CACHE_FILE


def bench_daily(tk):
    """Daily bars for a benchmark index ETF (SPY/QQQ), fetched once
    per process and cached. Used for the edition's market regime and
    the per-stock relative-strength leg."""
    if tk not in _BENCH_CACHE:
        try:
            df = clean(yf.Ticker(tk).history(period="2y", interval="1d",
                                             auto_adjust=False))
        except Exception:
            df = None
        _BENCH_CACHE[tk] = df
    return _BENCH_CACHE[tk]


def ret20_pct(df):
    """20-trading-day return in percent (needs >= 21 bars)."""
    if df is None or len(df) < 21:
        return None
    c = df["Close"]
    p0, p1 = float(c.iloc[-21]), float(c.iloc[-1])
    return (p1 / p0 - 1.0) * 100.0 if p0 else None


def market_regime_state(df):
    """Index trend state from daily bars (John, 2026-11-28): the
    timeframe_bias trend legs that use EMA50 — price vs EMA50 (+1/-1)
    and EMA50 slope (+1 up / -1 down / 0 flat). Both legs positive =
    Up, both negative = Down, anything else Mixed. Annotation only."""
    if df is None or len(df) < 60:
        return None
    close = df["Close"]
    e50 = ema(close, 50)
    price, cur = float(close.iloc[-1]), float(e50.iloc[-1])
    prev = float(e50.iloc[-6])
    legs = (1 if price > cur else -1) + (1 if cur > prev else
                                         (-1 if cur < prev else 0))
    if legs >= 2:
        return "Up"
    if legs <= -2:
        return "Down"
    return "Mixed"


def market_regime():
    out = {}
    for tk in REGIME_TICKERS:
        st = market_regime_state(bench_daily(tk))
        if st:
            out[tk] = st
    return out


def regime_conflict_flag(call, regime):
    """Regime conflict (2026-11-29, annotation only): True when the
    call runs against a UNANIMOUS market regime — an Up call with
    both regime members Down, or a Down call with both Up. A Mixed
    (or missing) regime never flags. The regime pair is SPY/QQQ for
    the US edition and 000001.SS/399001.SZ for the CN edition
    (REGIME_TICKERS). Never touches a score."""
    if not regime:
        return False
    a, b = (regime.get(tk) for tk in REGIME_TICKERS)
    if call == "Up":
        return a == "Down" and b == "Down"
    if call == "Down":
        return a == "Up" and b == "Up"
    return False


# ---------------- monthly trend / Fib 61.8% / Chaikin Money Flow --------
# (John, 2026-12-02; spec §§23–25). All three are annotation-only:
# none of them enters a bias, vote, warning, tag, turnaround sign,
# trader-flag gate or the learning loop. They only add fields to the
# per-stock record, the feed projection, the report / chat card /
# popup surfaces, and (monthly + CMF) the calls-ledger snapshot.
_MONTHLY_CACHE = {}


def fetch_monthly(tk):
    """Monthly bars (~10y) for one ticker, fetched once per process
    and cached. Same pull pattern as bench_daily."""
    if tk not in _MONTHLY_CACHE:
        try:
            df = clean(yf.Ticker(tk).history(period="10y", interval="1mo",
                                             auto_adjust=False))
        except Exception:
            df = None
        _MONTHLY_CACHE[tk] = df
    return _MONTHLY_CACHE[tk]


def monthly_trend_from_closes(closes, cutoff):
    """Monthly primary trend (§23) from a monthly Close series as of
    a cutoff date: only months completed before the cutoff's month
    count — the current partial month is dropped, so the label
    changes at most once a month and never wobbles intra-month.
    Returns (trend, macd_up) or (None, None) with fewer than 50
    completed months. The live path passes today (US Eastern); the
    ledger backfill passes each row's own date (no lookahead)."""
    if closes is None:
        return None, None
    s = closes.dropna()
    if len(s) == 0:
        return None, None
    # Keep bars whose calendar month is strictly before the cutoff's
    # month — tz-proof (index year/month attributes, no tz compare).
    keep = (s.index.year * 12 + s.index.month) < \
        (cutoff.year * 12 + cutoff.month)
    s = s[keep]
    if len(s) < 50:
        return None, None
    cfg = CONFIG.get("monthly") or {}
    fast = int(cfg.get("monthly_ema_fast", 20))
    slow = int(cfg.get("monthly_ema_slow", 50))
    e_fast = ema(s, fast)
    e_slow = ema(s, slow)
    _line, _sig, hist = macd(s)
    last_close = float(s.iloc[-1])
    last_fast = float(e_fast.iloc[-1])
    last_slow = float(e_slow.iloc[-1])
    if last_close > last_slow and last_fast > last_slow:
        trend = "up"
    elif last_close < last_slow and last_fast < last_slow:
        trend = "down"
    else:
        trend = "mixed"
    return trend, bool(float(hist.iloc[-1]) > 0)


def cmf_value(df, period=None):
    """Chaikin Money Flow (§25) over the last `period` bars of a
    frame: sum(MFM x volume) / sum(volume), MFM =
    ((C-L) - (H-C)) / (H-L), 0 when H == L. None with fewer than
    `period` bars or zero total volume."""
    if df is None:
        return None
    n = int(period if period is not None else
            (CONFIG.get("cmf") or {}).get("cmf_period", 20))
    if len(df) < n:
        return None
    sub = df.tail(n)
    h = sub["High"].to_numpy(dtype=float)
    l = sub["Low"].to_numpy(dtype=float)
    c = sub["Close"].to_numpy(dtype=float)
    v = sub["Volume"].to_numpy(dtype=float)
    rng = h - l
    mfm = np.where(rng == 0, 0.0,
                   ((c - l) - (h - c)) / np.where(rng == 0, 1.0, rng))
    tot = float(v.sum())
    if tot == 0:
        return None
    return float((mfm * v).sum() / tot)


def fib_level(df, lookback, ratio=None):
    """One 61.8% retracement level (§24) from a frame's most recent
    major swing: the highest high and lowest low in the lookback,
    whichever extreme is more recent sets the leg's direction. The
    leg runs from the opposite extreme BEFORE that extreme. Returns
    {level, kind, swing_high, swing_low} or None for a degenerate
    swing (high == low, both extremes on the same bar) or too few
    bars (< 10 in the window)."""
    if df is None:
        return None
    r = ratio if ratio is not None else \
        (CONFIG.get("fib") or {}).get("fib_ratio", 0.618)
    w = df.tail(int(lookback))
    if len(w) < 10:
        return None
    highs = w["High"].to_numpy(dtype=float)
    lows = w["Low"].to_numpy(dtype=float)
    hi = float(highs.max())
    lo = float(lows.min())
    if hi <= lo:
        return None
    # Most recent occurrence of each extreme decides recency.
    hi_idx = int(np.where(highs == hi)[0][-1])
    lo_idx = int(np.where(lows == lo)[0][-1])
    if hi_idx == lo_idx:
        return None
    if hi_idx > lo_idx:
        # Advance: lowest low before that high -> pullback support.
        low_before = float(lows[:hi_idx + 1].min())
        level = hi - r * (hi - low_before)
        return {"level": round(level, 4), "kind": "support",
                "swing_high": hi, "swing_low": low_before}
    # Decline: highest high before that low -> bounce resistance.
    high_before = float(highs[:lo_idx + 1].max())
    level = lo + r * (high_before - lo)
    return {"level": round(level, 4), "kind": "resistance",
            "swing_high": high_before, "swing_low": lo}


def build_fib_levels(r, weekly, daily):
    """§24 fib assembly for one record: weekly + daily levels, each
    flagged near (within fib_near_atr_mult x daily ATR of price —
    the system's standing proximity yardstick) and confluent
    (within fib_confluence_pct of support, resistance, an FVG edge,
    a wall strike or a sell-zone edge — the 1% options-confluence
    convention). Each level also carries `confluent_with`, the first
    matching target, so renderers know which level the tag rides
    on. Returns (fib, fib_near, fib_confluent)."""
    cfg = CONFIG.get("fib") or {}
    w_weeks = int(cfg.get("fib_weekly_weeks", 52))
    d_days = int(cfg.get("fib_daily_days", 126))
    near_mult = float(cfg.get("fib_near_atr_mult", 0.5))
    conf_pct = float(cfg.get("fib_confluence_pct", 1.0))
    price = r.get("price")
    tfs = r.get("timeframes") or {}
    atr_daily = (tfs.get("daily") or {}).get("atr")
    # Confluence targets: (value, display name), in the order a tag
    # prefers when a level sits within 1% of more than one.
    targets = []
    if r.get("support") is not None:
        targets.append((float(r["support"]), "support"))
    if r.get("resistance") is not None:
        targets.append((float(r["resistance"]), "resistance"))
    zone = r.get("sell_zone") or {}
    if zone.get("low") is not None:
        targets.append((float(zone["low"]), "sell zone"))
    if zone.get("high") is not None:
        targets.append((float(zone["high"]), "sell zone"))
    for tfk in ("weekly", "daily"):
        fv = (tfs.get(tfk) or {}).get("fvg") or {}
        for side in ("below", "above"):
            z = fv.get(side) or {}
            for edge in ("low", "high"):
                if z.get(edge) is not None:
                    targets.append((float(z[edge]), "FVG"))
    opts = r.get("options") or {}
    for wkey, wname in (("put_wall", "put wall"),
                        ("call_wall", "call wall")):
        w = opts.get(wkey) or {}
        if w.get("strike") is not None:
            targets.append((float(w["strike"]), wname))
    fib = {}
    for tfk, frame, lookback in (("weekly", weekly, w_weeks),
                                 ("daily", daily, d_days)):
        e = fib_level(frame, lookback)
        if e is None:
            fib[tfk] = None
            continue
        lvl = e["level"]
        e["near"] = bool(
            price is not None and atr_daily is not None
            and abs(lvl - price) <= near_mult * float(atr_daily))
        e["confluent"] = False
        e["confluent_with"] = None
        for tv, tname in targets:
            if tv and abs(lvl - tv) / tv * 100.0 <= conf_pct:
                e["confluent"] = True
                e["confluent_with"] = tname
                break
        fib[tfk] = e
    fib_near = any((fib.get(t) or {}).get("near") for t in ("weekly", "daily"))
    fib_confluent = any((fib.get(t) or {}).get("confluent")
                        for t in ("weekly", "daily"))
    return fib, fib_near, fib_confluent


def fib_display_bits(r):
    """§24 display strings for a record's fib levels, shared by the
    report (and mirrored in wording by the chat card / popup): a
    confluent level yields 'Fib 61.8% (W) ≈ support'; a
    near-but-not-confluent level yields 'Fib 61.8% (D) $X —
    support, N% away'. Nothing for levels neither near nor
    confluent."""
    fib = r.get("fib") or {}
    price = r.get("price")
    bits = []
    for tf, lbl in (("weekly", "W"), ("daily", "D")):
        e = fib.get(tf)
        if not e or e.get("level") is None:
            continue
        if e.get("confluent"):
            bits.append(f"Fib 61.8% ({lbl}) ≈ "
                        f"{e.get('confluent_with') or 'level'}")
        elif e.get("near") and price:
            dist = abs(e["level"] - price) / price * 100.0
            bits.append(f"Fib 61.8% ({lbl}) ${e['level']:,.2f} — "
                        f"{e['kind']}, {dist:.1f}% away")
    return bits


# ------------------------------------------- global macro layer (2026-11-30)
_MACRO_CACHE = {}


def macro_daily(tk):
    """Daily closes (~1y) for one macro series, fetched once per
    process and cached. Same pull pattern as bench_daily."""
    if tk not in _MACRO_CACHE:
        try:
            df = clean(yf.Ticker(tk).history(period="1y", interval="1d",
                                             auto_adjust=False))
        except Exception:
            df = None
        _MACRO_CACHE[tk] = df
    return _MACRO_CACHE[tk]


def _macro_series_state(series):
    """Up/Down/Mixed for a daily Close series, via the market-regime
    helper's EMA50 legs (market_regime_state on a one-column
    frame). None when the series is missing or too short."""
    if series is None:
        return None
    s = series.dropna()
    if len(s) < 60:
        return None
    return market_regime_state(pd.DataFrame({"Close": s}))


def _yield_state(st):
    """Map a price-style Up/Down/Mixed state onto yield wording."""
    if not st:
        return None
    return {"Up": "Rising", "Down": "Falling", "Mixed": "Mixed"}.get(st)


def macro_line(m):
    """One-line macro digest for the report header, the popup and
    the cron message. Segments are omitted when their series is
    missing; empty string when nothing fetched."""
    if not m:
        return ""
    parts = []
    if m.get("y10"):
        v = m.get("y10_value")
        parts.append("10Y " + m["y10"]
                     + (f" {v:.2f}%" if v is not None else ""))
    if m.get("y3m"):
        v = m.get("y3m_value")
        parts.append("3M " + m["y3m"]
                     + (f" {v:.2f}%" if v is not None else ""))
    if m.get("curve_bp") is not None:
        seg = f"curve {m['curve_bp']:+.0f}bp"
        if m.get("curve"):
            seg += f", {m['curve']}"
            if m.get("curve_change_bp") is not None:
                seg += f" {m['curve_change_bp']:+.0f}bp/20d"
        parts.append(seg)
    if m.get("dollar"):
        parts.append(f"DXY {m['dollar']}")
    if m.get("vix") or m.get("vix_level") is not None:
        seg = "VIX"
        if m.get("vix"):
            seg += f" {m['vix']}"
        if m.get("vix_level") is not None:
            seg += f" {m['vix_level']:.1f}"
        if m.get("vix_band"):
            seg += f" {m['vix_band']}"
        parts.append(seg)
    if m.get("credit"):
        parts.append(f"credit {m['credit']}")
    if m.get("oil"):
        parts.append(f"WTI {m['oil']}")
    if m.get("copper"):
        parts.append(f"copper {m['copper']}")
    if m.get("eem"):
        parts.append(f"EEM {m['eem']}")
    if m.get("fxi"):
        parts.append(f"FXI {m['fxi']}")
    return ("Macro: " + " · ".join(parts)) if parts else ""


def build_macro():
    """Global macro layer (John, 2026-11-30): annotation-only
    edition-level states for rates, curve, dollar, VIX, credit,
    oil, copper and EM, all from free Yahoo daily closes (~1y).
    States reuse the market-regime helper's logic (close vs EMA50
    + EMA50 slope). Returns the `macro` dict with a preformatted
    `line`; when every series fails the dict still returns with
    an empty line and surfaces render nothing. Never touches a
    call, a bias or a warning."""
    cfg = CONFIG.get("macro") or {}
    tks = cfg.get("tickers") or {}
    frames = {key: (macro_daily(tk) if tk else None)
              for key, tk in tks.items()}

    def close_of(key):
        df = frames.get(key)
        if df is None or "Close" not in df or len(df) == 0:
            return None
        return df["Close"].dropna()

    y10_s, y3m_s = close_of("y10"), close_of("y3m")
    y10 = _yield_state(_macro_series_state(y10_s))
    y3m = _yield_state(_macro_series_state(y3m_s))
    y10_v = float(y10_s.iloc[-1]) if y10_s is not None and len(y10_s) else None
    y3m_v = float(y3m_s.iloc[-1]) if y3m_s is not None and len(y3m_s) else None
    # Curve: 10Y-3M spread in bp, plus steepening/flattening vs
    # curve_lookback_bars trading days ago.
    curve_bp = curve_chg = curve_dir = None
    if y10_s is not None and y3m_s is not None:
        spread = (y10_s - y3m_s).dropna() * 100.0
        lb = int(cfg.get("curve_lookback_bars", 20))
        if len(spread) >= 1:
            curve_bp = round(float(spread.iloc[-1]), 1)
        if len(spread) > lb:
            curve_chg = round(float(spread.iloc[-1]
                                    - spread.iloc[-1 - lb]), 1)
            curve_dir = ("steepening" if curve_chg > 0 else
                         "flattening" if curve_chg < 0 else "unchanged")
    dollar = _macro_series_state(close_of("dxy"))
    vix_s = close_of("vix")
    vix_state = _macro_series_state(vix_s)
    vix_level = float(vix_s.iloc[-1]) if vix_s is not None and len(vix_s) else None
    vix_band = None
    if vix_level is not None:
        vix_band = ("calm" if vix_level < cfg.get("vix_calm", 20) else
                    "elevated" if vix_level < cfg.get("vix_elevated", 30)
                    else "stressed")
    # Credit: HYG/LQD ratio vs its own EMA50 + slope -> Firm / Soft / Mixed.
    credit = None
    hyg_s, lqd_s = close_of("hyg"), close_of("lqd")
    if hyg_s is not None and lqd_s is not None:
        ratio = (hyg_s / lqd_s).dropna()
        _cs = _macro_series_state(ratio)
        if _cs:
            credit = {"Up": "Firm", "Down": "Soft",
                      "Mixed": "Mixed"}.get(_cs)
    macro = {
        "y10": y10,
        "y10_value": (round(y10_v, 2) if y10_v is not None else None),
        "y3m": y3m,
        "y3m_value": (round(y3m_v, 2) if y3m_v is not None else None),
        "curve_bp": curve_bp, "curve_change_bp": curve_chg,
        "curve": curve_dir,
        "dollar": dollar,
        "vix": vix_state,
        "vix_level": (round(vix_level, 1)
                      if vix_level is not None else None),
        "vix_band": vix_band,
        "credit": credit,
        "oil": _macro_series_state(close_of("oil")),
        "copper": _macro_series_state(close_of("copper")),
        "eem": _macro_series_state(close_of("eem")),
        "fxi": _macro_series_state(close_of("fxi")),
    }
    macro["line"] = macro_line(macro)
    return macro


# ---------------- China macro variant (John, 2026-12-04; §26/§28)
# The CN TA edition does NOT reuse the US macro object: US HYG/LQD
# credit and the US curve are poor proxies for A-share conditions.
# The CN variant keeps the global legs (DXY, VIX, WTI, copper, EEM,
# FXI), drops US yields/curve/credit, and adds the domestic drivers:
# the China 10Y government yield (Eastmoney treasury-yield series)
# and USD/CNY (Yahoo CNY=X). The CN rates note keys off the China
# 10Y. Annotation only, exactly like the US layer.
_CN10Y_CACHE = {}


def cn10y_series():
    """China 10Y government-bond yield (%), daily, ascending —
    Eastmoney RPTA_WEB_TREASURYYIELD, field EMM00166466 (10Y).
    ~300 most recent rows; None on any failure (the macro segment
    is then omitted, same degradation as the US series)."""
    if "s" not in _CN10Y_CACHE:
        s = None
        try:
            import requests
            r = requests.get(
                "https://datacenter-web.eastmoney.com/api/data/v1/get",
                params={"reportName": "RPTA_WEB_TREASURYYIELD",
                        "columns": "ALL", "pageNumber": 1,
                        "pageSize": 300, "sortColumns": "SOLAR_DATE",
                        "sortTypes": -1, "source": "WEB",
                        "client": "WEB"},
                headers={"User-Agent": "Mozilla/5.0",
                         "Referer": "https://data.eastmoney.com/"},
                timeout=20)
            rows = ((r.json().get("result") or {}).get("data")) or []
            pts = []
            for row in rows:
                v = row.get("EMM00166466")
                d = (row.get("SOLAR_DATE") or "")[:10]
                if v is not None and d:
                    pts.append((d, float(v)))
            if len(pts) >= 60:
                pts.sort()
                s = pd.Series([v for _, v in pts],
                              index=pd.to_datetime([d for d, _ in pts]))
        except Exception:
            s = None
        _CN10Y_CACHE["s"] = s
    return _CN10Y_CACHE["s"]


def macro_line_cn(m):
    """CN variant of macro_line: China 10Y + USD/CNY lead, then the
    shared global legs. No US yields, no curve, no credit."""
    if not m:
        return ""
    parts = []
    if m.get("cn10y"):
        v = m.get("cn10y_value")
        parts.append("CN 10Y " + m["cn10y"]
                     + (f" {v:.2f}%" if v is not None else ""))
    if m.get("usdcny"):
        v = m.get("usdcny_value")
        parts.append("USD/CNY " + m["usdcny"]
                     + (f" {v:.2f}" if v is not None else ""))
    if m.get("dollar"):
        parts.append(f"DXY {m['dollar']}")
    if m.get("vix") or m.get("vix_level") is not None:
        seg = "VIX"
        if m.get("vix"):
            seg += f" {m['vix']}"
        if m.get("vix_level") is not None:
            seg += f" {m['vix_level']:.1f}"
        if m.get("vix_band"):
            seg += f" {m['vix_band']}"
        parts.append(seg)
    if m.get("oil"):
        parts.append(f"WTI {m['oil']}")
    if m.get("copper"):
        parts.append(f"copper {m['copper']}")
    if m.get("eem"):
        parts.append(f"EEM {m['eem']}")
    if m.get("fxi"):
        parts.append(f"FXI {m['fxi']}")
    return ("Macro: " + " · ".join(parts)) if parts else ""


def build_macro_cn():
    """China macro layer (John, 2026-12-04): the CN edition's own
    macro object — see the variant note above. Same state logic
    (close vs EMA50 + slope) and the same degradation rules as
    build_macro; carries variant='cn' so macro_notes_for keys the
    rates note off the China 10Y."""
    cfg = CONFIG.get("macro") or {}
    tks = cfg.get("tickers") or {}

    def close_of(key):
        df = macro_daily(tks.get(key)) if tks.get(key) else None
        if df is None or "Close" not in df or len(df) == 0:
            return None
        return df["Close"].dropna()

    cn10_s = cn10y_series()
    cn10 = _yield_state(_macro_series_state(cn10_s))
    cn10_v = (float(cn10_s.iloc[-1])
              if cn10_s is not None and len(cn10_s) else None)
    cny_df = macro_daily("CNY=X")
    cny_s = (cny_df["Close"].dropna()
             if cny_df is not None and "Close" in cny_df else None)
    usdcny = _macro_series_state(cny_s)
    cny_v = float(cny_s.iloc[-1]) if cny_s is not None and len(cny_s) else None
    vix_s = close_of("vix")
    vix_state = _macro_series_state(vix_s)
    vix_level = float(vix_s.iloc[-1]) if vix_s is not None and len(vix_s) else None
    vix_band = None
    if vix_level is not None:
        vix_band = ("calm" if vix_level < cfg.get("vix_calm", 20) else
                    "elevated" if vix_level < cfg.get("vix_elevated", 30)
                    else "stressed")
    macro = {
        "variant": "cn",
        "cn10y": cn10,
        "cn10y_value": (round(cn10_v, 2) if cn10_v is not None else None),
        "usdcny": usdcny,
        "usdcny_value": (round(cny_v, 2) if cny_v is not None else None),
        "dollar": _macro_series_state(close_of("dxy")),
        "vix": vix_state,
        "vix_level": (round(vix_level, 1)
                      if vix_level is not None else None),
        "vix_band": vix_band,
        "oil": _macro_series_state(close_of("oil")),
        "copper": _macro_series_state(close_of("copper")),
        "eem": _macro_series_state(close_of("eem")),
        "fxi": _macro_series_state(close_of("fxi")),
    }
    macro["line"] = macro_line_cn(macro)
    return macro


def macro_notes_for(tk, macro, fund_row):
    """Per-stock macro notes (John, 2026-11-30): only the
    sensitivities that intersect an active macro state. Rates: a
    fundamentals row with forward P/E >= fwd_pe_rates gets a
    headwind note when the 10Y is Rising, a tailwind note when
    Falling. Oil: the energy names get a note naming the WTI
    direction when oil is Up or Down. Dollar: GRAB gets a
    headwind/tailwind note when the dollar is Up/Down. VIX,
    credit, curve and EEM/FXI stay edition-level context only —
    no per-stock notes. Returns [] when nothing intersects."""
    if not macro:
        return []
    cfg = CONFIG.get("macro") or {}
    notes = []
    fwd = (fund_row or {}).get("forward_pe")
    if (isinstance(fwd, (int, float)) and fwd is not None
            and fwd >= cfg.get("fwd_pe_rates", 25)):
        if macro.get("variant") == "cn":
            # CN edition: the rates sensitivity is to Chinese
            # rates, not the US 10Y (John, 2026-12-04).
            cn10 = macro.get("cn10y")
            if cn10 == "Rising":
                notes.append("Rates headwind (China 10Y rising)")
            elif cn10 == "Falling":
                notes.append("Rates tailwind (China 10Y falling)")
        else:
            y10 = macro.get("y10")
            if y10 == "Rising":
                notes.append("Rates headwind (10Y rising)")
            elif y10 == "Falling":
                notes.append("Rates tailwind (10Y falling)")
    if tk in (cfg.get("oil_tickers") or []):
        if macro.get("oil") == "Up":
            notes.append("Oil rising (WTI up)")
        elif macro.get("oil") == "Down":
            notes.append("Oil falling (WTI down)")
    if tk == (cfg.get("dollar_ticker") or "GRAB"):
        if macro.get("dollar") == "Up":
            notes.append("Dollar headwind (DXY up)")
        elif macro.get("dollar") == "Down":
            notes.append("Dollar tailwind (DXY down)")
    return notes


def earnings_tag_suffix(earnings_next, earnings_in_days):
    """' · 📅 earnings <Mon D> (in Nd)' when the stock is
    earnings-flagged, else None (2026-11-29, annotation only).
    analyze_ticker only sets earnings_next when the date falls
    within earnings_window_days of as_of, so presence == flagged.
    The suffix rides on the action-tag objects (buy/sell area,
    squeeze, turnaround) so every surface appends the same string:
    a tag landing days before earnings carries its caveat."""
    if not earnings_next:
        return None
    try:
        _d = date.fromisoformat(earnings_next)
        lbl = f"{_d.strftime('%a %b ')}{_d.day}"
    except Exception:
        lbl = earnings_next
    if earnings_in_days is not None:
        return f" · 📅 earnings {lbl} (in {earnings_in_days}d)"
    return f" · 📅 earnings {lbl}"


def fetch_next_earnings(tk, as_of):
    """Next earnings date (ISO) on/after as_of, or None. Uses
    get_earnings_dates — the codebase's earnings source (see
    bollinger_scan.py). The pulled date list is cached per ticker
    per day in earnings_cache.json, mirroring options_cache.json.
    Annotation only — never scored."""
    cache = _earnings_cache_file().load()
    key = f"{tk}|{date.today().isoformat()}"
    if key in cache:
        dates = cache[key]
    else:
        dates = []
        try:
            ed = yf.Ticker(tk).get_earnings_dates(limit=12)
            if ed is not None and len(ed):
                dates = sorted({d.date().isoformat() for d in ed.index})
        except Exception:
            dates = []
        cache[key] = dates
        try:
            _earnings_cache_file().save()
        except Exception:
            pass
    for d in dates or []:
        if d >= as_of:
            return d
    return None


def analyze_ticker(tk):
    """Full TA for one ticker — the per-ticker body of main()'s loop,
    factored out so the on-demand single-ticker mode (--ticker) runs
    the exact same code. Returns (result_dict, daily_frame_or_None).
    Pure analysis: writes nothing and touches no state files."""
    try:
        daily, weekly, h4, short = fetch_frames(tk)
    except Exception as exc:
        return {"ticker": tk, "status": "error", "error": str(exc)[:200]}, None
    if daily is None and weekly is None:
        # Annotation-only fields (§§23–25) are null on the stub.
        return {"ticker": tk, "status": "no_data",
                "monthly_trend": None, "monthly_macd_up": None,
                "fib": None, "fib_near": None, "fib_confluent": None,
                "cmf_daily": None, "cmf_weekly": None,
                "cmf_state": None, "cmf_accumulating": None,
                "rs_3m_pct": None, "rs_dir": None, "rs_state": None}, None
    tfs, biases, scores = {}, {}, {}
    if weekly is not None and len(weekly) >= 30:
        tfs["weekly"] = tf_indicators(weekly, with_sma200=True, tf="weekly")
    if daily is not None and len(daily) >= 30:
        tfs["daily"] = tf_indicators(daily, with_sma200=True, tf="daily")
    if h4 is not None and len(h4) >= 30:
        tfs["4h"] = tf_indicators(h4, with_sma200=False, tf="4h")
    # Relative strength vs the edition's benchmark (daily only):
    # SPY for the US edition, 000001.SS for the CN edition
    # (RS_BENCH). Stashed on the daily indicator dict so
    # timeframe_bias scores it with the other legs.
    rs20 = None
    if "daily" in tfs:
        bench_ret = ret20_pct(bench_daily(RS_BENCH))
        own_ret = ret20_pct(daily)
        if bench_ret is not None and own_ret is not None:
            rs20 = round(own_ret - bench_ret, 1)
            tfs["daily"]["rs20"] = rs20
    for tf, ind in tfs.items():
        b, s, notes = timeframe_bias(ind, tf)
        biases[tf] = b
        scores[tf] = s
        ind["bias"] = b
        ind["bias_score"] = s
        ind["notes"] = notes
    price = None
    if daily is not None:
        price = float(daily["Close"].iloc[-1])
        as_of = daily.index[-1].date().isoformat()
    elif weekly is not None:
        price = float(weekly["Close"].iloc[-1])
        as_of = weekly.index[-1].date().isoformat()
    if not biases:
        # Bars exist but too few for any timeframe (e.g. ANT, listed
        # 2026-11-19 with only a handful of bars): treat as no data.
        # Annotation-only fields (§§23–25) are null on the stub.
        return {"ticker": tk, "status": "no_data",
                "price": price, "as_of": as_of,
                "monthly_trend": None, "monthly_macd_up": None,
                "fib": None, "fib_near": None, "fib_confluent": None,
                "cmf_daily": None, "cmf_weekly": None,
                "cmf_state": None, "cmf_accumulating": None,
                "rs_3m_pct": None, "rs_dir": None, "rs_state": None}, daily
    call, vote = overall_call(biases) if biases else ("Sideways", 0)
    # Earnings proximity (annotation only): flag when the next
    # earnings date falls within earnings_window_days calendar days
    # after this stock's as_of.
    earnings_next, earnings_in_days = None, None
    _ed = fetch_next_earnings(tk, as_of)
    if _ed:
        try:
            _days = (date.fromisoformat(_ed)
                     - date.fromisoformat(as_of)).days
        except Exception:
            _days = None
        if _days is not None and 0 <= _days <= int(
                CONFIG.get("earnings_window_days", 7)):
            earnings_next, earnings_in_days = _ed, _days
    d = tfs.get("daily", {})
    bw_rank = None
    if daily is not None and len(daily) >= 60:
        bw = bollinger_bandwidth(daily["Close"]).dropna().tail(252)
        if len(bw) >= 60:
            bw_rank = float((bw.iloc[:-1] <= bw.iloc[-1]).mean() * 100.0)
    zone, trigger = sell_levels(weekly, tfs.get("weekly", {}), daily, d, price)
    result = {
        "ticker": tk,
        "status": "ok",
        "tf_short": short_tf_label(tk),
        "price": price,
        "as_of": as_of,
        "call": call,
        "vote": vote,
        "biases": biases,
        "support": d.get("support"),
        "resistance": d.get("resistance"),
        "sr_near": sr_near(price, d.get("support"), d.get("resistance"),
                           d.get("atr")),
        "sell_zone": zone,
        "sell_trigger": trigger,
        "rsi_daily": (tfs.get("daily") or {}).get("rsi"),
        "rsi_weekly": (tfs.get("weekly") or {}).get("rsi"),
        "short_pct": short.get("short_pct"),
        "days_to_cover": short.get("days_to_cover"),
        "rs20": rs20,
        "earnings_next": earnings_next,
        "earnings_in_days": earnings_in_days,
        "earn_suffix": earnings_tag_suffix(earnings_next,
                                           earnings_in_days),
        "bw_pct_rank_1y": bw_rank,
        "rationale": build_rationale(tfs, biases, price,
                                     short_tf_label(tk)) if price else "",
        "timeframes": tfs,
    }
    result["options"] = fetch_options_levels(
        tk, price, result["support"], result["resistance"],
        (zone or {}).get("low"), d.get("atr"))
    if result["options"]:
        # Wall level-touch counts from the daily bars (display only).
        for _side, _wkey in (("put", "put_wall"), ("call", "call_wall")):
            _w = result["options"].get(_wkey)
            if _w and _w.get("strike") is not None:
                _w.update(wall_level_touches(daily, _w["strike"], _side))
    # §§23–25 annotation-only layers (John, 2026-12-02): monthly
    # primary trend, Fib 61.8% levels, Chaikin Money Flow. None of
    # them touches a bias, vote, warning, tag or the call — they
    # only add fields to the record.
    _mdf = fetch_monthly(tk)
    _mt, _mm = monthly_trend_from_closes(
        _mdf["Close"] if _mdf is not None else None,
        datetime.now(ZoneInfo("America/New_York")).date())
    result["monthly_trend"] = _mt
    result["monthly_macd_up"] = _mm
    _cmf_d = cmf_value(daily)
    _cmf_w = cmf_value(weekly)
    _db = (CONFIG.get("cmf") or {}).get("cmf_deadband", 0.05)
    if _cmf_d is None:
        _cmf_state = None
    elif _cmf_d > _db:
        _cmf_state = "acc"
    elif _cmf_d < -_db:
        _cmf_state = "dist"
    else:
        _cmf_state = "neutral"
    _ret20 = ret20_pct(daily)
    result["cmf_daily"] = _cmf_d
    result["cmf_weekly"] = _cmf_w
    result["cmf_state"] = _cmf_state
    result["cmf_accumulating"] = bool(
        _cmf_d is not None and _cmf_d > 0
        and _ret20 is not None and _ret20 <= 0)
    result["fib"], result["fib_near"], result["fib_confluent"] = \
        build_fib_levels(result, weekly, daily)
    # RS 3-month read (John, 2026-12-08): excess return vs the
    # edition benchmark over 63 trading days + RS-line direction
    # (ratio vs its 50-day mean). Annotation + ledger label only;
    # the 20-day RS leg in the daily bias is unchanged.
    result["rs_3m_pct"] = None
    result["rs_dir"] = None
    result["rs_state"] = None
    try:
        _bench = bench_daily(RS_BENCH)
        if daily is not None and _bench is not None:
            _own = daily["Close"].astype(float)
            _b = _bench["Close"].astype(float).reindex(_own.index).ffill()
            _pair = _own.notna() & _b.notna()
            _own, _b = _own[_pair], _b[_pair]
            if len(_own) >= 64:
                _excess = ((_own.iloc[-1] / _own.iloc[-64] - 1)
                           - (_b.iloc[-1] / _b.iloc[-64] - 1)) * 100
                _ratio = _own / _b
                _rising = bool(_ratio.iloc[-1]
                               > _ratio.rolling(50).mean().iloc[-1])
                result["rs_3m_pct"] = round(float(_excess), 1)
                result["rs_dir"] = "rising" if _rising else "falling"
                result["rs_state"] = (
                    "leader" if _excess > 0 and _rising else
                    "laggard" if _excess <= -10 and not _rising else
                    "neutral")
    except Exception:
        pass
    return result, daily


def main():
    # China edition (spec §28): rebind every path / universe /
    # benchmark global to the CN variants before anything reads
    # them. The rest of main() is mode-agnostic — same engine, same
    # builders, same output shapes.
    global WATCHLIST, FUND_FILE, LATEST_JSON, FEED_JSON, LEDGER, \
        TRADES_LEDGER, REPORT_DIR, WALL_LEDGER, REGIME_TICKERS, RS_BENCH
    if CN_MODE:
        WATCHLIST = CN_WATCHLIST
        FUND_FILE = CN_FUND_FILE
        LATEST_JSON = CN_LATEST_JSON
        FEED_JSON = CN_FEED_JSON
        LEDGER = CN_LEDGER
        TRADES_LEDGER = CN_TRADES_LEDGER
        REPORT_DIR = CN_REPORT_DIR
        WALL_LEDGER = CN_WALL_LEDGER
        REGIME_TICKERS = CN_REGIME
        RS_BENCH = CN_RS_BENCH
    with open(WATCHLIST) as f:
        _wl = json.load(f)
    tickers = list(_wl["tickers"])
    # TA-only members (indices) join the TA universe after the tab
    # stocks; they are not dashboard rows, so load_fundamentals() has
    # no row for them and their fundamentals stay None.
    if CN_MODE:
        # CN regime pair (000001.SS + 399001.SZ) plays the SPY/QQQ role.
        ta_only = [t for t in CN_REGIME if t not in tickers]
    else:
        ta_only = [t for t in load_ta_only() if t not in tickers]
    tickers += ta_only
    ta_only_set = set(ta_only)
    run_date = date.today().isoformat()

    results = {}
    daily_frames = {}
    for tk in tickers:
        r, daily_df = analyze_ticker(tk)
        if tk in ta_only_set:
            r["index"] = True
        results[tk] = r
        if daily_df is not None:
            daily_frames[tk] = daily_df

    funds = load_fundamentals()
    for tk, r in results.items():
        if r.get("status") != "ok":
            continue
        fa = fund_assessment(funds.get(tk), r["call"])
        r["fundamentals"] = fa
        if fa and fa["sharp_conflict"]:
            r["rationale"] += (f" ⚠ FUNDAMENTALS CONFLICT: {fa['conflict_reason']}"
                               " against the TA call")
    for tk, r in results.items():
        if r.get("status") == "ok":
            r["hl"] = build_hl(r)
    # Alignment counter (John, 2026-11-30; annotation only).
    build_alignment(results)
    warnings, squeeze_up = build_highlights(results)
    turnarounds = build_turnarounds(results, funds)
    buy_areas, sell_areas = build_areas(results, funds, squeeze_up)

    # Earnings caveat on action tags (2026-11-29, annotation only):
    # stamp the stock's earn_suffix onto its tag objects — the
    # per-stock turnaround/area dicts AND their top-level list
    # copies, plus squeeze entries — so the report, popup and chat
    # card all append the identical suffix to the tag lines.
    _ta_by_tk = {e["ticker"]: e for e in turnarounds}
    for tk, r in results.items():
        if r.get("status") != "ok":
            continue
        suf = r.get("earn_suffix")
        if not suf:
            continue
        if r.get("turnaround"):
            r["turnaround"]["earn_suffix"] = suf
            if tk in _ta_by_tk:
                _ta_by_tk[tk]["earn_suffix"] = suf
        _ar = r.get("area") or {}
        if _ar.get("buy") or _ar.get("sell"):
            _ar["earn_suffix"] = suf
    for e in buy_areas + sell_areas:
        suf = (results.get(e["ticker"]) or {}).get("earn_suffix")
        if suf:
            e["earn_suffix"] = suf
    for sq in squeeze_up:
        suf = (results.get(sq["ticker"]) or {}).get("earn_suffix")
        if suf:
            sq["earn_suffix"] = suf

    # ---- ledger: score matured calls, then append today's
    rows = load_ledger()
    changed = score_matured_calls(rows, daily_frames)
    acc = accuracy_summary(rows)
    existing = {(r["date"], r["ticker"]): i for i, r in enumerate(rows)}
    for tk in tickers:
        r = results[tk]
        if r.get("status") == "ok":
            tfs = r["timeframes"]
            fa = r.get("fundamentals") or {}
            sign = lambda v: (1 if v > 0 else -1) if v is not None else 0
            snapshot = {
                "biases": r["biases"],
                "bias_scores": {tf: ind.get("bias_score") for tf, ind in tfs.items()},
                "rsi": {tf: ind.get("rsi") for tf, ind in tfs.items()},
                "macd_hist_sign": {tf: sign(ind.get("macd_hist")) for tf, ind in tfs.items()},
                "pct_b": {tf: ind.get("pct_b") for tf, ind in tfs.items()},
                "kdj": {tf: {"k": ind.get("kdj_k"), "d": ind.get("kdj_d"),
                             "j": ind.get("kdj_j")} for tf, ind in tfs.items()},
                "structure": {tf: ind.get("structure") for tf, ind in tfs.items()},
                "candle": {tf: (ind.get("candle_pattern") or {}).get("kind")
                           for tf, ind in tfs.items()},
                "rs20": r.get("rs20"),
                "vol_ratio_daily": (tfs.get("daily") or {}).get("vol_ratio"),
                "close_dir_daily": (tfs.get("daily") or {}).get("close_dir"),
                "sell_zone": r.get("sell_zone"),
                "sell_trigger": r.get("sell_trigger"),
                "fund_lean": fa.get("lean"),
                "fund_sharp_conflict": bool(fa.get("sharp_conflict")),
                "config": {"weights": dict(WEIGHTS),
                           "rsi_strong": CONFIG["rsi_strong"],
                           "rsi_weak": CONFIG["rsi_weak"],
                           "pct_b_threshold": CONFIG["pct_b_threshold"],
                           "vol_confirm_threshold": CONFIG.get("vol_confirm_threshold", 1.5),
                           "vol_confirm_points": CONFIG.get("vol_confirm_points", 0.5),
                           "kdj_period": CONFIG.get("kdj_period", 9),
                           "kdj_points": CONFIG.get("kdj_points", 0.5),
                           "j_high": CONFIG.get("j_high", 100),
                           "j_low": CONFIG.get("j_low", 0),
                           "pa_structure_points": CONFIG.get("pa_structure_points", 1.0),
                           "pa_candle_points": CONFIG.get("pa_candle_points", 0.5),
                           "pa_chart_points": CONFIG.get("pa_chart_points", 0.5),
                           "pa_gap_points": CONFIG.get("pa_gap_points", 0.5),
                           "pa_candle_vol_min": CONFIG.get("pa_candle_vol_min", 1.2),
                           "rs_threshold_pct": CONFIG.get("rs_threshold_pct", 8),
                           "rs_points": CONFIG.get("rs_points", 0.5),
                           "sma200_points": CONFIG.get("sma200_points", 0.5)},
            }
            # ATR-scaled scoring band (John, 2026-11-28): stored on
            # the row so maturation judges this call against its own
            # volatility, not a flat 1%.
            atr_pct = (tfs.get("daily") or {}).get("atr_pct")
            band = max(CONFIG.get("score_band_floor_pct", 1.0),
                       CONFIG.get("score_band_atr_mult", 0.5) * atr_pct) \
                if atr_pct else CONFIG.get("score_band_floor_pct", 1.0)
            new_row = {"date": run_date, "as_of": r["as_of"], "ticker": tk,
                       "price": r["price"], "call": r["call"], "scored": False,
                       "atr_pct": (round(atr_pct, 2)
                                   if atr_pct is not None else None),
                       "score_band_pct": round(band, 2),
                       # §§23 + 25 ledger labels (John, 2026-12-02):
                       # monthly trend + MACD sign, CMF daily/weekly
                       # + the quiet-accumulation tell. Annotation
                       # only — the December calibration slices on
                       # them; nothing scores off them. No fib
                       # snapshot in v1 (§24).
                       "monthly_trend": r.get("monthly_trend"),
                       "monthly_macd_up": r.get("monthly_macd_up"),
                       "cmf_daily": (round(r["cmf_daily"], 4)
                                     if r.get("cmf_daily") is not None
                                     else None),
                       "cmf_weekly": (round(r["cmf_weekly"], 4)
                                      if r.get("cmf_weekly") is not None
                                      else None),
                       "cmf_accumulating": r.get("cmf_accumulating"),
                       # RS 3m label (John, 2026-12-08).
                       "rs_3m_pct": r.get("rs_3m_pct"),
                       "rs_state": r.get("rs_state"),
                       # Alignment counter labels (John, 2026-12-05):
                       # the family counts + per-family detail and
                       # breadth, snapshotted so the December
                       # calibration can test whether
                       # high-alignment calls did better — the feed
                       # keeps only three editions, so without this
                       # the history evaporates. Annotation only.
                       "align_up": r.get("align_up"),
                       "align_down": r.get("align_down"),
                       "align_detail": r.get("align_detail"),
                       "align_breadth_up": r.get("align_breadth_up"),
                       "align_breadth_down":
                           r.get("align_breadth_down"),
                       "snapshot": snapshot}
            key = (run_date, tk)
            if key in existing:
                # Same-day re-run: refresh the still-unmatured row in
                # place (new call, new band) instead of duplicating
                # it; a scored row is history and never rewritten.
                idx = existing[key]
                if not rows[idx].get("scored"):
                    rows[idx] = new_row
                    changed = True
            else:
                rows.append(new_row)
                changed = True
    if changed:
        with open(LEDGER, "w") as f:
            for row in rows:
                f.write(json.dumps(row) + "\n")

    as_ofs = [r["as_of"] for r in results.values() if r.get("as_of")]
    latest_as_of = max(as_ofs) if as_ofs else run_date

    # Market regime (annotation only): SPY/QQQ daily trend state.
    regime = market_regime()
    # Regime conflict per stock (2026-11-29, annotation only): an
    # Up call against a unanimous Down regime (or the mirror).
    for r in results.values():
        if r.get("status") == "ok":
            r["regime_conflict"] = regime_conflict_flag(
                r.get("call"), regime)

    # Global macro layer (John, 2026-11-30; annotation only). The
    # CN edition uses its own macro variant (John, 2026-12-04).
    macro = build_macro_cn() if CN_MODE else build_macro()
    for tk, r in results.items():
        if r.get("status") != "ok":
            continue
        notes = macro_notes_for(tk, macro, funds.get(tk))
        if notes:
            r["macro_notes"] = notes

    # CN display names (John, 2026-12-04): every CN TA surface
    # shows the stock name under the code. Names come from the CN
    # fund row; CN_STOCK_NAMES covers the indices and the PENDING
    # seed name. US records are untouched.
    if CN_MODE:
        for tk, r in results.items():
            row = funds.get(tk) or {}
            nm, nmcn = row.get("name"), row.get("name_cn")
            if not nmcn and tk in CN_STOCK_NAMES:
                nm, nmcn = CN_STOCK_NAMES[tk]
            if nm:
                r["name"] = nm
            if nmcn:
                r["name_cn"] = nmcn

    payload = {"run_date": run_date, "as_of": latest_as_of, "accuracy": acc,
               "market_regime": regime, "macro": macro,
               "warnings": warnings, "squeeze_up": squeeze_up,
               "turnarounds": turnarounds,
               "buy_areas": buy_areas, "sell_areas": sell_areas,
               "stocks": results}
    # ta_latest.json is written further below, after the day-over-day
    # diff has been injected into `results` and `payload`.

    # ---- rolling 3-edition feed for the dashboard Watchlist-tab popup
    edition_stocks = []
    for tk in tickers:
        r = results[tk]
        if r.get("status") == "ok":
            fa = r.get("fundamentals") or {}
            _es = {
                "ticker": tk, "index": r.get("index"),
                "tf_short": r.get("tf_short"),
                "price": r["price"], "call": r["call"],
                "biases": r["biases"], "rsi_w": r["rsi_weekly"],
                "rsi_d": r["rsi_daily"],
                "rsi_4h": (r["timeframes"].get("4h") or {}).get("rsi"),
                "macd_sign": {tf: ((1 if ind["macd_hist"] > 0 else -1)
                                   if ind.get("macd_hist") is not None else 0)
                              for tf, ind in r["timeframes"].items()},
                "support": r["support"],
                "resistance": r["resistance"],
                "sr_near": r.get("sr_near"),
                "rs20": r.get("rs20"),
                "earnings_next": r.get("earnings_next"),
                "earnings_in_days": r.get("earnings_in_days"),
                "earn_suffix": r.get("earn_suffix"),
                "regime_conflict": r.get("regime_conflict"),
                "align_up": r.get("align_up"),
                "align_down": r.get("align_down"),
                "align_detail": r.get("align_detail"),
                "align_breadth_up": r.get("align_breadth_up"),
                "align_breadth_down": r.get("align_breadth_down"),
                # §§23–25 (John, 2026-12-02): monthly trend, Fib
                # 61.8% levels, CMF — annotation only.
                "monthly_trend": r.get("monthly_trend"),
                "monthly_macd_up": r.get("monthly_macd_up"),
                "fib": r.get("fib"),
                "fib_near": r.get("fib_near"),
                "fib_confluent": r.get("fib_confluent"),
                "cmf_daily": r.get("cmf_daily"),
                "cmf_weekly": r.get("cmf_weekly"),
                "cmf_state": r.get("cmf_state"),
                "cmf_accumulating": r.get("cmf_accumulating"),
                "rs_3m_pct": r.get("rs_3m_pct"),
                "rs_dir": r.get("rs_dir"),
                "rs_state": r.get("rs_state"),
                # Page contract aliases (popup renderer, 2026-12-08).
                "rs_3m": r.get("rs_3m_pct"),
                "rs_3m_trend": r.get("rs_dir"),
                "rs_bench": RS_BENCH,
                "rationale": r["rationale"],
                "fundamentals_note": fa.get("note"),
                "turnaround": r.get("turnaround"),
                "area": r.get("area"),
                "sell_zone": r.get("sell_zone"),
                "sell_trigger": r.get("sell_trigger"),
                "kdj": {tf: {"k": ind.get("kdj_k"), "d": ind.get("kdj_d"),
                             "j": ind.get("kdj_j")}
                        for tf, ind in r["timeframes"].items()},
                "structure": {tf: ind.get("structure")
                              for tf, ind in r["timeframes"].items()},
                "fvg": {tf: ind.get("fvg")
                        for tf, ind in r["timeframes"].items()},
                "hl": r.get("hl"),
                "options": r.get("options"),
                "vol_ratio": (r["timeframes"].get("daily") or {}).get("vol_ratio"),
                "atr_pct": (r["timeframes"].get("daily") or {}).get("atr_pct"),
                "atr_pct_rank": (r["timeframes"].get("daily") or {}).get("atr_pct_rank_1y"),
            }
            # macro_notes is present only when a sensitivity
            # intersects an active macro state (John, 2026-11-30).
            if r.get("macro_notes"):
                _es["macro_notes"] = r["macro_notes"]
            # CN display names (John, 2026-12-04): only CN records
            # carry them, so US feed records stay byte-identical.
            if r.get("name_cn"):
                _es["name"] = r.get("name")
                _es["name_cn"] = r["name_cn"]
            edition_stocks.append(_es)
        else:
            _es2 = {
                "ticker": tk, "index": r.get("index"),
                "tf_short": short_tf_label(tk),
                "price": r.get("price"), "call": None,
                "biases": {}, "rsi_w": None, "rsi_d": None, "rsi_4h": None,
                "macd_sign": None, "support": None,
                "resistance": None, "sr_near": None, "rationale": "",
                "rs20": None, "earnings_next": None,
                "earnings_in_days": None, "earn_suffix": None,
                "regime_conflict": None,
                "align_up": None, "align_down": None,
                "align_detail": None,
                "align_breadth_up": None, "align_breadth_down": None,
                # §§23–25 stubs: null on no-data records (ANT).
                "monthly_trend": None, "monthly_macd_up": None,
                "fib": None, "fib_near": None, "fib_confluent": None,
                "cmf_daily": None, "cmf_weekly": None,
                "cmf_state": None, "cmf_accumulating": None,
                "turnaround": None, "area": None,
                "sell_zone": None, "sell_trigger": None, "kdj": None,
                "structure": None, "fvg": None,
                "hl": None, "options": None,
                "vol_ratio": None, "atr_pct": None,
                "atr_pct_rank": None,
                "fundamentals_note": "no usable history on Yahoo yet (too few bars)"
                if r.get("status") == "no_data" else f"error: {r.get('error', '')}",
            }
            if r.get("name_cn"):
                _es2["name"] = r.get("name")
                _es2["name_cn"] = r["name_cn"]
            edition_stocks.append(_es2)
    edition = {"date": run_date, "as_of": latest_as_of,
               "market_regime": regime, "macro": macro,
               "warnings": warnings,
               "squeeze_up": squeeze_up, "turnarounds": turnarounds,
               "buy_areas": buy_areas, "sell_areas": sell_areas,
               "stocks": edition_stocks}
    feed = {"editions": []}
    if os.path.exists(FEED_JSON):
        try:
            with open(FEED_JSON) as f:
                feed = json.load(f)
        except Exception:
            feed = {"editions": []}

    # ---- turnaround confirmation vs the two previous editions
    # (the stored edition before prev_edition, for the day count).
    # Runs BEFORE the diff and the trader flag: the flag's
    # direction leg reads turnaround.confirmed, and the diff reads
    # the flag — so both must see the confirmed state.
    prev_edition = next(
        (e for e in feed.get("editions", []) if e.get("date") != run_date),
        None)
    prevprev_edition = None
    if prev_edition is not None:
        for e in feed.get("editions", []):
            if e is not prev_edition and e.get("date") != run_date:
                prevprev_edition = e
                break
    # ---- trigger-danger hysteresis + squeeze-coil annotation
    # (John, 2026-12-05): post-passes over the full records; both
    # must land before the trader flag and the major-changes
    # diff read hl / the records. The edition projections share
    # the records' hl dicts, so the hysteresis shows through;
    # the coil is copied onto the projections explicitly.
    _all_records = list(results.values())
    apply_trigger_hysteresis(_all_records, prev_edition)
    attach_squeeze_coils(_all_records, cn=CN_MODE)
    for es in edition_stocks:
        _c = (results.get(es["ticker"]) or {}).get("squeeze_coil")
        if _c:
            es["squeeze_coil"] = _c

    apply_turnaround_confirmations(edition_stocks, turnarounds,
                                   prev_edition, prevprev_edition)

    # ---- trader flag (John, 2026-12-01; spec §22): setup-gated,
    # annotation-only. The feed projection carries the flag, note
    # and LT marker per stock for the popup and chat card.
    trader_flags = build_trader_flags(results, funds, warnings, macro)
    for es in edition_stocks:
        _rr = results.get(es["ticker"]) or {}
        es["trader_flag"] = _rr.get("trader_flag")
        es["trader_note"] = _rr.get("trader_note")
        es["trader_lt"] = bool(_rr.get("trader_lt"))
    edition["trader_flags"] = trader_flags

    # ---- day-over-day major changes vs the previous stored edition
    # (the newest stored edition that is not today's own re-run).
    per_stock_changes, major_changes = compute_major_changes(
        prev_edition, edition)
    changes_vs = prev_edition.get("as_of") if prev_edition else None
    for es in edition_stocks:
        es["changes"] = per_stock_changes.get(es["ticker"], [])
    edition["major_changes"] = major_changes
    edition["changes_vs"] = changes_vs
    for tk, r in results.items():
        r["changes"] = per_stock_changes.get(tk, [])
    payload["major_changes"] = major_changes
    payload["changes_vs"] = changes_vs
    payload["trader_flags"] = trader_flags

    # ---- forward wall-touch ledger: score the previous edition's
    # walls against the new run's latest daily bar, seed records for
    # the new edition's walls, and stamp wall_touches / wall_since on
    # every wall (the edition stocks share the same options dicts, so
    # the feed picks the fields up too). Display only.
    update_wall_ledger(results, daily_frames, prev_edition, run_date)

    # ---- paper-trade ledger (spec §22): a newly set flag opens a
    # trade; open trades are checked on daily closes only.
    update_trades_ledger(results, prev_edition, run_date, daily_frames)

    editions = [e for e in feed.get("editions", []) if e.get("date") != run_date]
    editions.insert(0, edition)
    feed = {"editions": editions[:3]}
    with open(FEED_JSON, "w") as f:
        json.dump(feed, f, indent=1, default=str)
    with open(LATEST_JSON, "w") as f:
        json.dump(payload, f, indent=1, default=str)

    # ---- markdown report
    os.makedirs(REPORT_DIR, exist_ok=True)
    lines = [f"# Watchlist TA — {run_date} (data as of {latest_as_of} close)", ""]
    if acc:
        lines.append(
            f"**Call accuracy (last {acc['matured']} matured calls, each "
            f"judged against its own ATR-scaled band): "
            f"{acc['correct']}/{acc['matured']} = {acc['pct']}%**")
        lines.append("")
    if regime:
        lines.append("**Market regime (daily trend): "
                     + " · ".join(f"{k} {v}" for k, v in regime.items())
                     + "**")
        lines.append("")
    if macro and macro.get("line"):
        lines.append(f"**{macro['line']}**")
        lines.append("")
    lines.append("Calls are a bias read from trend/momentum alignment across "
                 "weekly (x3), daily (x2) and 4H (x1) timeframes — not guarantees.")
    lines.append("")
    lines.append("◆ = out-of-the-ordinary reading (extreme RSI or KDJ J, a "
                 "Bollinger band break, all three timeframes aligned, heavy "
                 "daily volume, extreme ATR, a MACD histogram flip, an "
                 "RSI divergence, a "
                 "price-action pattern, gap or structure flip, price "
                 "near the exit trigger or inside the sell zone, or a sharp "
                 "fundamentals conflict). ◆ lines are bolded.")
    lines.append("")
    if prev_edition is not None:
        lines.append(f"## 🔁 Major changes vs {changes_vs}")
        if major_changes:
            for mc in major_changes:
                lines.append(f"- **{mc['ticker']}** — "
                             + "; ".join(mc["changes"]))
        else:
            lines.append("- No major changes.")
        lines.append("")
    lines.append("## ⚠️ WARNINGS")
    _wk = {"downside": [], "top": [], "regime": [], "divergence": []}
    for wn in warnings:
        _wk.get(wn.get("kind", "downside"), _wk["downside"]).append(wn)
    if warnings:
        for wn in _wk["downside"]:
            lines.append(f"- **{wn['ticker']}** — ⚠️ Downside warning: "
                         f"{wn['why']}.")
        for wn in _wk["top"]:
            lines.append(f"- **{wn['ticker']}** — ⚠️ Top warning: {wn['why']}")
        for wn in _wk["regime"]:
            lines.append(f"- **{wn['ticker']}** — ⚠️ Regime: {wn['why']}")
        for wn in _wk["divergence"]:
            lines.append(f"- **{wn['ticker']}** — ⚠️ Divergence: {wn['why']}")
    else:
        lines.append("- None today.")
    lines.append("")
    lines.append("## 🚀 SQUEEZE-UP OPPORTUNITIES")
    if squeeze_up:
        for sq in squeeze_up:
            line = f"- **{sq['ticker']}** — {'; '.join(sq['conditions'])}. {sq['trigger_note']}."
            if sq.get("wall_note"):
                line += sq["wall_note"]
            if sq.get("earn_suffix"):
                line += sq["earn_suffix"]
            if sq.get("fund_note"):
                line += f" Fundamentals: {sq['fund_note']}."
            lines.append(line)
    else:
        lines.append("- None today.")
    lines.append("")
    lines.append("## 🔄 Turnaround watch")
    if turnarounds:
        for ta in turnarounds:
            line = (f"- **{ta['ticker']}** — {len(ta['signs'])} signs: "
                    + "; ".join(ta["signs"]))
            if ta.get("confirmed"):
                line += (f" · ✓ confirmed · day {ta.get('days')}"
                         f" ({ta.get('confirm_note')})")
            if ta["quality"]:
                line += " · quality setup"
            if ta["bounce_risk"]:
                line += " · bounce risk"
            if ta.get("earn_suffix"):
                line += ta["earn_suffix"]
            lines.append(line)
    else:
        lines.append("- None today.")
    lines.append("")
    lines.append("## 🎯 Buy / sell areas")
    if buy_areas or sell_areas:
        for ba in buy_areas:
            lines.append(f"- 🟢 **{ba['ticker']}** — BUY: {'; '.join(ba['reasons'])}"
                         + (ba.get("earn_suffix") or ""))
        for sa in sell_areas:
            lines.append(f"- 🔴 **{sa['ticker']}** — SELL: {'; '.join(sa['reasons'])}"
                         + (sa.get("earn_suffix") or ""))
    else:
        lines.append("- None today.")
    lines.append("")
    arrow = {"Up": "↑ Up", "Down": "↓ Down", "Sideways": "→ Sideways"}
    warns_by_ticker = {}
    for wn in warnings:
        warns_by_ticker.setdefault(wn["ticker"], []).append(wn)
    for tk in tickers:
        r = results[tk]
        if r.get("status") != "ok":
            note = "no usable history on Yahoo yet (too few bars)" if r.get("status") == "no_data" else f"error: {r.get('error', '')}"
            lines.append(f"### {tk} — {note}")
            lines.append("")
            continue
        b = r["biases"]
        hl = r.get("hl") or {}
        _area = r.get("area") or {}
        _earn = ""
        if r.get("earnings_next"):
            try:
                _ed = date.fromisoformat(r["earnings_next"])
                _earn = (f" · 📅 Earnings {_ed.strftime('%a %b ')}{_ed.day}"
                         f" (in {r.get('earnings_in_days')}d)")
            except Exception:
                _earn = f" · 📅 Earnings {r['earnings_next']}"
        lines.append(f"### {tk}{' ' + r['name_cn'] if r.get('name_cn') else ''} — ${r['price']:,.2f} — **{arrow[r['call']]}**"
                     + (" 🔄" if r.get("turnaround") else "")
                     + (" 🟢" if _area.get("buy") else "")
                     + (" 🔴" if _area.get("sell") else "")
                     + (" · ⚠ vs regime" if r.get("regime_conflict") else "")
                     + (f" · ▲{r['align_up']} ▼{r['align_down']}"
                        if r.get("align_up") is not None else "")
                     + _earn)
        def bias_lbl(tf_key, lbl):
            s = (r["timeframes"].get(tf_key) or {}).get("structure")
            base = f"{lbl} {b.get(tf_key, 'n/a')}"
            return base + (f" ({s})" if s else "")

        # §§23 + 25 (John, 2026-12-02): the monthly segment and the
        # money-flow segment ride on the bias line; absent when null.
        _bias_line = (f"- Biases: {bias_lbl('weekly', 'Weekly')} · "
                      f"{bias_lbl('daily', 'Daily')} · "
                      f"{bias_lbl('4h', r.get('tf_short') or '4H')}")
        _mt = r.get("monthly_trend")
        if _mt:
            _marrow = {"up": "↑ Up", "down": "↓ Down",
                       "mixed": "→ Mixed"}[_mt]
            _bias_line += f" · Monthly {_marrow}"
        _cmf_bits = []
        if r.get("cmf_daily") is not None:
            _cmf_bits.append(f"D {r['cmf_daily']:+.2f}")
        if r.get("cmf_weekly") is not None:
            _cmf_bits.append(f"W {r['cmf_weekly']:+.2f}")
        if _cmf_bits:
            _bias_line += " · CMF " + " · ".join(_cmf_bits)
            if r.get("cmf_accumulating"):
                _bias_line += " · accumulating"
        if r.get("rs_3m_pct") is not None:
            _bias_line += (f" · RS {r['rs_3m_pct']:+.1f}% vs {RS_BENCH}"
                           f" · {r.get('rs_dir') or ''}")
        lines.append(mark(
            _bias_line,
            bool(hl.get("aligned")) or any((hl.get("band_break") or {}).values())
            or any((hl.get("macd_flip") or {}).values())
            or any((hl.get("structure_flip") or {}).values())))
        lines.append(mark(
            f"- RSI: weekly {fmt(r['rsi_weekly'], 1)} · daily {fmt(r['rsi_daily'], 1)}",
            any((hl.get("rsi_extreme") or {}).values())))
        _tfs = r["timeframes"]
        lines.append(mark(
            "- KDJ " + " · ".join([kdj_seg(_tfs.get("weekly"), "W"),
                                    kdj_seg(_tfs.get("daily"), "D")]),
            any((hl.get("j_extreme") or {}).values())))
        # Price action line — only when something fired (a structure
        # flip, a candlestick / chart pattern, a gap, or an FVG zone).
        pa_bits = []
        _tf_lbl = {**TF_SHORT, "4h": r.get("tf_short") or "4H"}
        for tfk in ("weekly", "daily", "4h"):
            ind = _tfs.get(tfk) or {}
            if (ind.get("structure_flip")
                    and ind.get("structure") in ("HH/HL", "LH/LL")):
                pa_bits.append(
                    f"structure flipped "
                    f"{'up' if ind['structure'] == 'HH/HL' else 'down'} "
                    f"({_tf_lbl[tfk]})")
        for tfk in ("weekly", "daily"):
            ind = _tfs.get(tfk) or {}
            s = TF_SHORT[tfk]
            cp = ind.get("candle_pattern")
            if cp:
                bit = f"{CANDLE_LABEL.get(cp['kind'], cp['kind'])} ({s})"
                if not cp.get("scored"):
                    bit += " · light vol"
                pa_bits.append(bit)
            ch = ind.get("chart_pattern")
            if ch:
                bit = f"{CHART_LABEL.get(ch['kind'], ch['kind'])} ({s})"
                if not ch.get("fresh_break"):
                    bit += " · no break yet"
                elif not ch.get("scored", True):
                    bit += " · light vol"
                pa_bits.append(bit)
            gp = ind.get("gap")
            if gp:
                bit = (f"Gap {gp['dir']} · "
                       f"{'held' if gp['held'] else 'filled'} ({s})")
                if gp.get("held") and not gp.get("scored", True):
                    bit += " · light vol"
                pa_bits.append(bit)
            dv = ind.get("divergence")
            if dv:
                pa_bits.append(
                    f"{'Bearish' if dv == 'bearish' else 'Bullish'} "
                    f"RSI divergence ({s})")
            fv = ind.get("fvg") or {}
            for side in ("below", "above"):
                z = fv.get(side)
                if z:
                    state = (f"partial {z['filled_pct']}%"
                             if z.get("partial") else "unfilled")
                    pa_bits.append(
                        f"FVG ({s}) ${z['low']:,.2f}–${z['high']:,.2f} "
                        f"{side} · {state}")
                zv = fv.get(side + "_virgin")
                if zv:
                    pa_bits.append(
                        f"FVG ({s}) ${zv['low']:,.2f}–${zv['high']:,.2f} "
                        f"{side} · virgin, unfilled")
        if pa_bits:
            lines.append(mark("- Price action: " + " · ".join(pa_bits), True))
        _srn = r.get("sr_near") or {}
        _sup = fmt(r["support"])
        _res = fmt(r["resistance"])
        if _srn.get("support"):
            _sup = f"**{_sup}**"
        if _srn.get("resistance"):
            _res = f"**{_res}**"
        # §24 (John, 2026-12-02): a confluent Fib level tags the
        # level it reinforces; a near-but-not-confluent level gets
        # its one line — both appended to the levels line, nothing
        # when no level is near or confluent.
        _lv_line = f"- Support {_sup} · Resistance {_res}"
        _fib_bits = fib_display_bits(r)
        if _fib_bits:
            _lv_line += " · " + " · ".join(_fib_bits)
        lines.append(_lv_line)
        _opts = r.get("options")
        if _opts:
            _conf = _opts.get("confluence") or []
            obits = []
            _pw = _opts.get("put_wall") or {}
            if _pw.get("strike") is not None:
                t = f"put wall ${_pw['strike']:,.2f}"
                if _pw.get("oi_extreme"):
                    t = f"**{t}**"
                if _pw.get("oi") is not None:
                    t += f" ({_pw['oi']:,.0f})"
                if _pw.get("top_expiry"):
                    _el = _exp_label(_pw["top_expiry"])
                    if _el:
                        t += f" · exp {_el}"
                _seg, _high = wall_ratio_segment(_pw, "put")
                if _seg:
                    t += (f" · **{_seg.strip()}**" if _high
                          else f" · {_seg.strip()}")
                if _pw.get("near") and _pw.get("dist_pct") is not None:
                    _suf = f"{_pw['dist_pct']:.0f}% away"
                    t += (f" · **{_suf}**" if _pw.get("very_near")
                          else f" · {_suf}")
                for _seg in wall_touch_segments(_pw):
                    t += f" · {_seg['text']}"
                obits.append(t)
            _cw = _opts.get("call_wall") or {}
            if _cw.get("strike") is not None:
                t = f"call wall ${_cw['strike']:,.2f}"
                if _cw.get("oi_extreme"):
                    t = f"**{t}**"
                if _cw.get("oi") is not None:
                    t += f" ({_cw['oi']:,.0f})"
                if _cw.get("top_expiry"):
                    _el = _exp_label(_cw["top_expiry"])
                    if _el:
                        t += f" · exp {_el}"
                _seg, _high = wall_ratio_segment(_cw, "call")
                if _seg:
                    t += (f" · **{_seg.strip()}**" if _high
                          else f" · {_seg.strip()}")
                if _cw.get("near") and _cw.get("dist_pct") is not None:
                    _suf = f"{_cw['dist_pct']:.0f}% away"
                    t += (f" · **{_suf}**" if _cw.get("very_near")
                          else f" · {_suf}")
                for _seg in wall_touch_segments(_cw):
                    t += f" · {_seg['text']}"
                obits.append(t)
            if obits:
                oline = "- Options: " + " · ".join(obits)
                if _opts.get("thin"):
                    oline += " · thin chain"
                lines.append(oline)
            # Recent wall breaks directly below the walls (John,
            # 2026-12-05): a previous wall that closed through in
            # the last 14 days, with the OI it carried. Bolded —
            # the report's equivalent of the yellow highlight the
            # popup and chat card give the line.
            for _br in _opts.get("wall_breaks") or []:
                lines.append("- Wall break: **"
                             + wall_break_text(_br) + "**")
            # Recent wall expiries below the breaks (John,
            # 2026-12-05): a massive-imbalance wall whose dominant
            # expiry passed unbroken in the last 7 days — the level
            # is off the board now. Not bolded: a removal notice,
            # not an event.
            for _e in _opts.get("wall_expiries") or []:
                lines.append("- Wall expired: "
                             + wall_expiry_text(_e))
        # Squeeze coil (John, 2026-12-05): the weekly squeeze
        # scan's coil range for members — its low is usually the
        # same level as TA support. Annotation only.
        if r.get("squeeze_coil"):
            _sc = r["squeeze_coil"]
            lines.append(
                f"- Squeeze coil ${_sc['coil_low']:,.2f}–"
                f"${_sc['coil_high']:,.2f} · {_sc['weeks']}w in squeeze")
        if hl.get("vol_tier", 0) >= 1 or hl.get("atr_extreme"):
            _d = _tfs.get("daily") or {}
            bits = []
            if _d.get("vol_ratio") is not None:
                bits.append(f"Vol {_d['vol_ratio']:.1f}×")
            if _d.get("atr_pct") is not None:
                bits.append(f"ATR {_d['atr_pct']:.1f}%"
                            + (f" (1y rank {_d['atr_pct_rank_1y']:.0f})"
                               if _d.get("atr_pct_rank_1y") is not None else ""))
            if bits:
                lines.append(mark("- " + " · ".join(bits), True))
        if r.get("sell_zone"):
            z = r["sell_zone"]
            ext = " (extension zone)" if z.get("extension") else ""
            lines.append(mark(
                f"- Sell area ${z['low']:,.2f}–${z['high']:,.2f}{ext} · "
                f"exit trigger: close below ${fmt(r['sell_trigger'])}",
                bool(hl.get("trigger_danger") or hl.get("in_sell_zone"))))
        if r.get("trader_flag"):
            # Trader flag (John, 2026-12-01; spec §22): the note
            # already opens with the side, so strip that prefix
            # and bold the side word on the line itself.
            _lbl = ("BUY · LT" if r.get("trader_lt") else "BUY") \
                if r["trader_flag"] == "buy" else "SELL"
            _note = r.get("trader_note") or ""
            for _pfx in ("BUY · LT — ", "BUY — ", "SELL — "):
                if _note.startswith(_pfx):
                    _note = _note[len(_pfx):]
                    break
            lines.append(f"- Trader flag: **{_lbl}** — {_note}")
        for wn in warns_by_ticker.get(tk, []):
            _kind = wn.get("kind", "downside")
            if _kind == "downside":
                lines.append(
                    f"- ⚠️ **Downside warning:** {wn['why']}.")
            elif _kind == "top":
                lines.append(f"- ⚠️ **Top warning:** {wn['why']}.")
            elif _kind == "regime":
                lines.append(f"- ⚠️ **Regime:** {wn['why']}")
            elif _kind == "divergence":
                lines.append(f"- ⚠️ **Divergence:** {wn['why']}.")
        fa = r.get("fundamentals")
        lines.append(mark(
            f"- Fundamentals: {fa['note'] if fa else 'no dashboard row available'}",
            bool(hl.get("fund_conflict"))))
        if r.get("macro_notes"):
            lines.append("- Macro: " + "; ".join(r["macro_notes"]))
        lines.append(f"- {r['rationale']}")
        lines.append("")
    if CN_MODE:
        # Bilingual report (spec §28): the stored edition stays
        # language-neutral; the translation dictionary renders the
        # report bilingual at write time (and $ becomes ¥). A missing
        # dictionary is a hard failure — never ship an English-only
        # CN report silently.
        import ta_i18n_cn
        lines = ta_i18n_cn.translate_report_lines(lines)
    report_path = os.path.join(REPORT_DIR, f"{run_date}.md")
    with open(report_path, "w") as f:
        f.write("\n".join(lines))

    print(json.dumps({"mode": "cn" if CN_MODE else "us",
                      "run_date": run_date, "as_of": latest_as_of,
                      "report": report_path, "accuracy": acc,
                      "ok": sum(1 for r in results.values() if r.get("status") == "ok"),
                      "no_data": [t for t, r in results.items() if r.get("status") == "no_data"],
                      "errors": [t for t, r in results.items() if r.get("status") == "error"]}))
    return 0


# ------------------------------------------------------- single-ticker mode
def load_lookup_row(tk):
    """The ticker's lookup_ticker.py row (the same row the chat card is
    built from, so the fundamentals blend matches the card exactly):
    reuse lookup_<TICKER>.json when it exists, otherwise run
    lookup_ticker.py to build it. None when the lookup is unavailable —
    the TA then runs with no fundamentals row."""
    path = os.path.join(BASE, f"lookup_{tk}.json")
    if not os.path.exists(path):
        try:
            subprocess.run(
                [sys.executable, os.path.join(BASE, "lookup_ticker.py"), tk],
                capture_output=True, timeout=600)
        except Exception:
            pass
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return None


def analyze_lookup(tk):
    """On-demand TA for ANY ticker (John, 2026-11-28): when he gives a
    ticker in chat he gets the lookup card AND this TA.

        python3 ta_watchlist.py --ticker MSFT

    Runs the full watchlist analysis for the one ticker (analyze_ticker
    — the same code path as the daily run), blends fundamentals from
    the ticker's lookup row, and writes ta_lookup_<TICKER>.json with
    the same per-stock object shape as a ta_latest.json entry, plus
    feed-style convenience fields (rsi_w/d/4h, macd_sign, kdj,
    structure, fvg, vol_ratio, atr_pct) for renderers, the single
    stock's warning / squeeze entries, and "ok": true. Insufficient
    history writes {"ticker", "ok": false, "reason": "insufficient
    history"} instead. NEVER touches ta_latest.json, ta_feed.json,
    the ledger, or any state file.
    """
    tk = tk.strip().upper()
    out_path = os.path.join(BASE, f"ta_lookup_{tk}.json")
    r, _daily_df = analyze_ticker(tk)
    if r.get("status") != "ok":
        reason = ("insufficient history" if r.get("status") == "no_data"
                  else f"error: {r.get('error', 'unknown error')}")
        payload = {"ticker": tk, "ok": False, "reason": reason}
        with open(out_path, "w") as f:
            json.dump(payload, f, indent=1, default=str)
        print(json.dumps(payload))
        return 0
    # TA-only members (indices) have no fundamentals row by design —
    # never force a lookup_ticker run for them.
    if tk in load_ta_only():
        r["index"] = True
        fund_row = None
    else:
        fund_row = load_lookup_row(tk)
    fa = fund_assessment(fund_row, r["call"])
    r["fundamentals"] = fa
    if fa and fa["sharp_conflict"]:
        r["rationale"] += (f" ⚠ FUNDAMENTALS CONFLICT: {fa['conflict_reason']}"
                           " against the TA call")
    r["hl"] = build_hl(r)
    _reg = market_regime()
    r["market_regime"] = _reg
    r["regime_conflict"] = regime_conflict_flag(r.get("call"), _reg)
    single = {tk: r}
    warnings, squeeze_up = build_highlights(single)
    build_turnarounds(single, {tk: fund_row})
    build_areas(single, {tk: fund_row}, squeeze_up)
    # Alignment counter + macro notes (John, 2026-11-30): same
    # code path as the batch run, so a lookup card carries the
    # same ▲/▼ counts and macro notes as the popup.
    build_alignment(single)
    _mc = (build_macro_cn() if tk.endswith((".SS", ".SZ"))
           else build_macro())
    _mn = macro_notes_for(tk, _mc, fund_row)
    if _mn:
        r["macro_notes"] = _mn
    # Trigger-danger hysteresis + squeeze coil (John, 2026-12-05):
    # the same post-passes as the batch run; the previous danger
    # state comes from the stored latest edition of this ticker's
    # own market.
    _cn1 = tk.endswith((".SS", ".SZ"))
    _prev1 = None
    try:
        with open(CN_LATEST_JSON if _cn1 else LATEST_JSON) as _f:
            _lat = json.load(_f)
        _pr = (_lat.get("stocks") or {}).get(tk)
        if _pr:
            _prev1 = {"stocks": [_pr]}
    except Exception:
        _prev1 = None
    apply_trigger_hysteresis([r], _prev1)
    attach_squeeze_coils([r], cn=_cn1)
    # Earnings caveat on action tags (2026-11-29): same stamping as
    # the batch run, for this one stock's tag objects.
    _suf = r.get("earn_suffix")
    if _suf:
        if r.get("turnaround"):
            r["turnaround"]["earn_suffix"] = _suf
        _ar = r.get("area") or {}
        if _ar.get("buy") or _ar.get("sell"):
            _ar["earn_suffix"] = _suf
        if squeeze_up:
            squeeze_up[0]["earn_suffix"] = _suf
    r["warnings"] = warnings
    r["warning"] = warnings[0] if warnings else None
    r["squeeze"] = squeeze_up[0] if squeeze_up else None
    tfs = r["timeframes"]
    _sign = lambda v: (1 if v > 0 else -1) if v is not None else 0
    r["rsi_w"] = r["rsi_weekly"]
    r["rsi_d"] = r["rsi_daily"]
    r["rsi_4h"] = (tfs.get("4h") or {}).get("rsi")
    r["macd_sign"] = {tf: _sign(ind.get("macd_hist"))
                      for tf, ind in tfs.items()}
    r["kdj"] = {tf: {"k": ind.get("kdj_k"), "d": ind.get("kdj_d"),
                     "j": ind.get("kdj_j")} for tf, ind in tfs.items()}
    r["structure"] = {tf: ind.get("structure") for tf, ind in tfs.items()}
    r["fvg"] = {tf: ind.get("fvg") for tf, ind in tfs.items()}
    r["vol_ratio"] = (tfs.get("daily") or {}).get("vol_ratio")
    r["atr_pct"] = (tfs.get("daily") or {}).get("atr_pct")
    r["atr_pct_rank"] = (tfs.get("daily") or {}).get("atr_pct_rank_1y")
    # Wall-touch fields from the forward ledger — read-only here;
    # only the batch run updates the ledger.
    attach_wall_ledger_readonly(r.get("options"), tk)
    _lookup_turnaround_confirmation(tk, r)
    # Trader flag (John, 2026-12-01; spec §22): same builder as the
    # batch run, so a lookup card carries the same flag. No
    # paper-trade ledger write here — single-ticker mode never
    # touches state.
    build_trader_flags({tk: r}, {tk: fund_row}, r.get("warnings") or [],
                       _mc)
    r["changes"] = _lookup_changes(tk, r)
    r["ok"] = True
    with open(out_path, "w") as f:
        json.dump(r, f, indent=1, default=str)
    print(json.dumps({"ticker": tk, "ok": True, "call": r["call"],
                      "as_of": r["as_of"], "file": out_path}))
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--ticker":
        sys.exit(analyze_lookup(sys.argv[2]))
    if len(sys.argv) >= 2 and sys.argv[1] == "--cn":
        CN_MODE = True
    sys.exit(main())
