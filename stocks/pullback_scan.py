#!/usr/bin/env python3
"""Weekly uptrend pullback scan — TRIAL (John, 2026-12-06).

Finds stocks in a confirmed bull run that have pulled back to
their rising EMA10 line — "the dip," in John's frame. Four
prototype iterations shaped the rule:

  v1 (8-20% off the high, near the 10w SMA, RSI 35-55) returned
  consolidations hovering at a flat middle band.
  v2 (at the EMA10 line, middle band rising) graded flat.
  v3 added an IGNITION anchor (a thrust week: close above the
  upper band on >= 1.5x volume, structure unbroken since) — it
  discriminated by run age (<=13w the only positive bucket) but
  missed grind-up runs that never print a blast week (NVDA).
  v4 (this rule): the ignition is a 26-WEEK-HIGH BREAKOUT — the
  first weekly close inside the current unbroken structure above
  the prior 26 weeks' highest high. Age then measures proven
  durability: 27-52w structures were the best bucket (+4.9%
  median at 12w, 65% win, small n), and the anchor correctly
  excluded NVDA's Sep 2026 "pullback" (a recovery that stalled
  under its old high, then capitulated). John eye-validated the
  sole live output (RMD) against his requirements and approved
  the trial with run age TRACKED, not gated.

Gates, all on CLOSED weekly bars, at bar t:
  Structure: the current structure starts after the most recent
  close at/below the middle band; inside it, an ignition bar j
  (first close above the prior 26 weeks' highest high) with
  t-52 <= j <= t-3; middle band rising (SMA20 vs 3 weeks ago);
  EMA10 rising; close above the middle band.
  At the level: close within -2%..+3% of EMA10; close 3-15%
  below the highest high of the last 10 weeks; each of the last
  3 weekly ranges <= 1.3x the 20-week average range; no close
  at/below the lower band in the last 3 weeks; weekly RSI(14)
  40-65 (the band-walk study: RSI > 70 inside a run is strength,
  only > 80 cools — no overbought veto); mean volume of the
  last 3 weeks <= the prior 10 weeks' mean.

Trial scope (John, 2026-12-06): US universe only, Saturday run,
dashboard section below Capitulation in US Weekly Bottoms, NO
China edition. Members are full dashboard rows via the shared
enrichment (with the scans' reuse rule). Events: entered / left
(with reason: structure_broken when the latest close is at or
below the middle band, else moved_on). Scorecard: every entered
episode is graded at 4 / 8 / 12 weekly closes — forward return
and structure_held (no close below the entry week's middle band
inside the horizon). The trial's question, graded live: do
at-the-line pullbacks in ignited structures resolve up, and
does run age separate the good ones?

Usage: pullback_scan.py   (US only)
Writes dashboard_data_pullback.json and prints a JSON summary
{members, entered, left, first_run, scorecard} for the cron.
"""
import json
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import yfinance as yf

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import bollinger_scan as bs  # noqa: E402
from history_cache import cached_download  # noqa: E402
from squeeze_scan import enrich_us, rsi_series  # noqa: E402
from state_io import save_json_atomic

WARMUP = 62
IGNITION_MAX_AGE = 52
IGNITION_MIN_AGE = 3
SCORE_HORIZONS = (4, 8, 12)

STATE_FILE = BASE / "pullback_state.json"
OUT_FILE = BASE / "dashboard_data_pullback.json"
LEDGER_FILE = BASE / "pullback_ledger.jsonl"


def prep(df):
    if df is None or df.empty:
        return None
    df = df.dropna(subset=["Close"])
    closes = df["Close"].astype(float)
    closes, dropped = bs.drop_incomplete_week(closes)
    highs = df["High"].astype(float)
    lows = df["Low"].astype(float)
    vols = df["Volume"].astype(float) if "Volume" in df else None
    if dropped:
        highs = highs.iloc[:-1]
        lows = lows.iloc[:-1]
        if vols is not None:
            vols = vols.iloc[:-1]
    if vols is None or len(closes) < WARMUP + 5:
        return None
    return closes, highs, lows, vols, rsi_series(closes)


def series(c, h, l, v):
    mid = c.rolling(20).mean()
    sd = c.rolling(20).std(ddof=1)
    return {"mid": mid, "upper": mid + 2 * sd, "lower": mid - 2 * sd,
            "ema10": c.ewm(span=10, adjust=False).mean(),
            "vol_avg": v.rolling(20).mean()}


def find_ignition(c, s, t, h):
    """The current structure starts after the most recent close
    at or below the middle band; the ignition is the FIRST weekly
    close inside that structure above the prior 26 weeks' highest
    high. One structure, one ignition. Returns j or None."""
    start = max(WARMUP, t - IGNITION_MAX_AGE)
    for k in range(t, start - 1, -1):
        if pd.isna(s["mid"].iloc[k]):
            continue
        if float(c.iloc[k]) <= float(s["mid"].iloc[k]):
            start = k + 1
            break
    else:
        start = max(WARMUP, t - IGNITION_MAX_AGE)
    for j in range(start, t - IGNITION_MIN_AGE + 1):
        if j < 26 or pd.isna(h.iloc[j]):
            continue
        if float(c.iloc[j]) > float(h.iloc[j - 26:j].max()):
            return j
    return None


def gate_at(c, h, l, v, rsi, s, t):
    if t < WARMUP:
        return None
    mid, ema10, lower = s["mid"], s["ema10"], s["lower"]
    if pd.isna(lower.iloc[t]) or pd.isna(mid.iloc[t - 3]):
        return None
    if not float(mid.iloc[t]) > float(mid.iloc[t - 3]):
        return None
    if not float(ema10.iloc[t]) > float(ema10.iloc[t - 3]):
        return None
    close = float(c.iloc[t])
    if not close > float(mid.iloc[t]):
        return None
    dist_line = close / float(ema10.iloc[t]) - 1
    if not (-0.02 <= dist_line <= 0.03):
        return None
    hh10 = float(h.iloc[t - 9:t + 1].max())
    dd = close / hh10 - 1
    if not (-0.15 <= dd <= -0.03):
        return None
    rng = (h - l)
    avg_rng = float(rng.iloc[t - 19:t + 1].mean())
    if avg_rng <= 0:
        return None
    if any(float(rng.iloc[t - k]) > 1.3 * avg_rng for k in range(3)):
        return None
    if any(float(c.iloc[t - k]) <= float(lower.iloc[t - k])
           for k in range(3)):
        return None
    r = float(rsi.iloc[t])
    if pd.isna(r) or not (40 <= r <= 65):
        return None
    vol3 = float(v.iloc[t - 2:t + 1].mean())
    vol_prior = float(v.iloc[t - 12:t - 2].mean())
    if vol_prior <= 0 or vol3 > vol_prior:
        return None
    j = find_ignition(c, s, t, h)
    if j is None:
        return None
    return {"close": round(close, 2),
            "dist_ema10_pct": round(dist_line * 100, 1),
            "dd_pct": round(dd * 100, 1),
            "rsi": round(r, 1),
            "vol_ratio": round(vol3 / vol_prior, 2),
            "entry_mid": round(float(mid.iloc[t]), 2),
            "run_age_wks": int(t - j),
            "ignition_week": str(c.index[j].date())}


def technical_stack(tickers):
    """Download 3y weekly bars in chunks; return ({ticker: hit},
    {ticker: (last_close, last_mid)})."""
    hits, diag = {}, {}
    for i in range(0, len(tickers), 100):
        chunk = tickers[i:i + 100]
        print(f"Downloading weekly bars {i + 1}-{i + len(chunk)}...",
              file=sys.stderr)
        try:
            data = cached_download(chunk, period="3y", interval="1wk")
        except Exception as e:
            print(f"  chunk failed: {e}", file=sys.stderr)
            continue
        for tk in chunk:
            try:
                df = data.xs(tk, axis=1, level=1) if isinstance(
                    data.columns, pd.MultiIndex) else data
            except Exception:
                continue
            p = prep(df)
            if not p:
                continue
            c, h, l, v, rsi = p
            s = series(c, h, l, v)
            last = len(c) - 1
            if not pd.isna(s["mid"].iloc[last]):
                diag[tk] = (round(float(c.iloc[last]), 2),
                            round(float(s["mid"].iloc[last]), 2))
            d = gate_at(c, h, l, v, rsi, s, last)
            if d:
                d["ticker"] = tk
                d["as_of"] = str(c.index[last].date())
                hits[tk] = d
    return hits, diag


def score_ledger():
    """Episode scorecard: forward returns at 4 / 8 / 12 weekly
    closes after the entry bar, plus structure_held (no close
    below the entry week's middle band within the horizon)."""
    if not LEDGER_FILE.exists():
        return {"episodes": 0, "horizons": {}}
    rows = [json.loads(x) for x in
            LEDGER_FILE.read_text().splitlines() if x.strip()]
    open_rows = [r for r in rows
                 if any(r.get(f"ret_{h}w") is None for h in SCORE_HORIZONS)]
    if open_rows:
        tickers = sorted({r["ticker"] for r in open_rows})
        try:
            data = cached_download(tickers, period="3y", interval="1wk")
        except Exception as e:
            print(f"  scorecard download failed: {e}", file=sys.stderr)
            data = None
        if data is not None:
            for r in open_rows:
                try:
                    df = data.xs(r["ticker"], axis=1, level=1) \
                        if isinstance(data.columns, pd.MultiIndex) else data
                    closes = df["Close"].dropna().astype(float)
                    closes, _dropped = bs.drop_incomplete_week(closes)
                    dates = [str(d.date()) for d in closes.index]
                    if r["entry_date"] not in dates:
                        continue
                    idx = dates.index(r["entry_date"])
                    for hz in SCORE_HORIZONS:
                        key = f"ret_{hz}w"
                        if r.get(key) is None and idx + hz < len(closes):
                            r[key] = round(
                                (float(closes.iloc[idx + hz])
                                 / r["entry_close"] - 1) * 100, 1)
                            window = closes.iloc[idx + 1:idx + hz + 1]
                            r[f"structure_held_{hz}w"] = bool(
                                len(window)
                                and float(window.min()) > r["entry_mid"])
                except Exception:
                    continue
            LEDGER_FILE.write_text(
                "".join(json.dumps(r, ensure_ascii=False) + "\n"
                        for r in rows))
    horizons = {}
    for hz in SCORE_HORIZONS:
        done = [r for r in rows if r.get(f"ret_{hz}w") is not None]
        if done:
            held = sum(1 for r in done if r.get(f"structure_held_{hz}w"))
            horizons[f"{hz}w"] = {
                "matured": len(done), "structure_held": held,
                "held_rate": round(held / len(done) * 100),
                "median_ret": sorted(
                    r[f"ret_{hz}w"] for r in done)[len(done) // 2]}
    return {"episodes": len(rows), "horizons": horizons}


def main():
    tickers = [t for t in bs.build_universe()
               if t not in bs.EXCLUDE_BROKEN_HISTORY]
    hits, diag = technical_stack(tickers)

    members = []
    for tk, p in hits.items():
        try:
            row = enrich_us(p)
        except Exception as e:
            print(f"  enrich failed {tk}: {e}", file=sys.stderr)
            row = {}
        if not row:
            continue
        out = dict(row)
        out.pop("news_candidates", None)
        out["ticker"] = tk
        out["status"] = "pullback"
        out["pullback_event"] = {
            "ignition_week": p["ignition_week"],
            "run_age_wks": p["run_age_wks"],
            "dist_ema10_pct": p["dist_ema10_pct"],
            "dd_pct": p["dd_pct"], "rsi": p["rsi"],
            "vol_ratio": p["vol_ratio"],
            "entry_close": p["close"], "entry_mid": p["entry_mid"],
            "as_of": p["as_of"],
        }
        members.append(out)
    members.sort(key=lambda r: -r["pullback_event"]["run_age_wks"])

    prev = {}
    if STATE_FILE.exists():
        try:
            prev = json.loads(STATE_FILE.read_text()).get("members") or {}
        except Exception:
            prev = {}
    first_run = not STATE_FILE.exists()
    now_map = {r["ticker"]: r["pullback_event"] for r in members}
    entered, left = [], []
    if not first_run:
        for tk in now_map:
            if tk not in prev:
                entered.append(tk)
        for tk in prev:
            if tk not in now_map:
                lc, lm = diag.get(tk, (None, None))
                reason = ("structure_broken"
                          if lc is not None and lm is not None
                          and lc <= lm else "moved_on")
                left.append({"ticker": tk, "reason": reason})
    state = {"as_of": date.today().isoformat(),
             "members": {tk: {"ignition_week": ev["ignition_week"],
                              "run_age_wks": ev["run_age_wks"],
                              "entry_close": ev["entry_close"],
                              "entry_mid": ev["entry_mid"],
                              "as_of": ev["as_of"]}
                         for tk, ev in now_map.items()}}
    STATE_FILE.write_text(json.dumps(state, indent=1, ensure_ascii=False))

    # Episodes: one ledger row per entry (deduped by ticker +
    # entry week). The founding baseline is recorded too — the
    # trial grades live from its first list.
    seen = set()
    if LEDGER_FILE.exists():
        for x in LEDGER_FILE.read_text().splitlines():
            if x.strip():
                r = json.loads(x)
                seen.add((r["ticker"], r["entry_date"]))
    new_rows = []
    for tk, ev in now_map.items():
        if tk in prev or (tk, ev["as_of"]) in seen:
            continue
        new_rows.append({
            "ticker": tk, "entry_date": ev["as_of"],
            "entry_close": ev["entry_close"],
            "entry_mid": ev["entry_mid"],
            "ignition_week": ev["ignition_week"],
            "run_age_wks": ev["run_age_wks"],
            "dist_ema10_pct": ev["dist_ema10_pct"],
            "dd_pct": ev["dd_pct"], "rsi": ev["rsi"]})
    if new_rows:
        with LEDGER_FILE.open("a") as f:
            for r in new_rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    scorecard = score_ledger()
    import signal_scorecard
    signal_scorecard.sync_legacy_ledgers()

    out = {"read_type": "weekly-pullback", "region": "us",
           "check_date": date.today().isoformat(), "stocks": members}
    save_json_atomic(OUT_FILE, out, indent=1, ensure_ascii=False)
    summary = {"region": "us",
               "funnel": {"universe": len(tickers),
                          "members": len(members)},
               "members": [r["ticker"] for r in members],
               "entered": entered, "left": left,
               "first_run": first_run, "scorecard": scorecard}
    print(json.dumps(summary, ensure_ascii=False))
    return summary


if __name__ == "__main__":
    main()
