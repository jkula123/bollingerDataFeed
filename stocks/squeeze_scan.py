#!/usr/bin/env python3
"""Weekly Bollinger squeeze / post-capitulation base scan.

John's design (2026-12-04): find names that were washed out, fell
hard, and have gone quiet — a base, not a falling knife. Approved
for production the same day: US + China, weekly, feeding a
"Squeeze" section under the weekly Bottoms view of the dashboard.

Gates (all on CLOSED weekly bars, 20-week / 2-sigma bands):
  1. Washout:  lowest weekly Wilder RSI(14) over the trailing 26
     weeks < 30.
  2. Deep below: last close >= 25% below the all-time weekly high
     (Yahoo max history, split-adjusted, dividend-unadjusted).
  3. Coil: Bollinger bandwidth ((upper-lower)/middle) at or below
     its 25th percentile (quartile) of the trailing 52 weeks —
     the decile was tested and admitted 0: the trailing window is
     dominated by the pre-fall calm, so fresh bases can't reach
     it; quartile also matches the TA squeeze-up path. Middle
     band flat within +/-4% over the last 6 weeks (loosened from
     3% at John's call — ADBE missed at +3.15%). Last close
     inside the bands (a touch belongs to the touch scans).
  4. Position: %B of the last close within 0.10-0.80 — not riding
     the lower band, not pressing the upper (already breaking
     out). (Added 2026-12-04, John's pick; floor lowered from
     0.25 the same day, also John's call.)
  5. Volume dry-up: mean volume of the last 4 weeks at most 75%
     of the prior 26 weeks' mean — supply exhaustion in the base.
     (Added 2026-12-04, John's pick.)
  6. Solvent: not high-debt, not burning cash (existing flags via
     the enrichment pipelines).
  7. Size: market cap above $10B (CN: above $10B converted at the
     live USD/CNY rate). The P/S < 3 gate was tested and REMOVED
     at John's call (2026-12-04); P/S rides along as context.

Scorecard: fired_up / fired_down events are appended to
squeeze_ledger.jsonl / squeeze_ledger_cn.jsonl and scored at
4 / 8 / 12 weekly closes after the fire bar (did the move go the
fire's way?). Added 2026-12-04, John's pick.

Context per name: weeks in squeeze, coil range high/low, current
RSI (+ 26w minimum), % below 52-week high, and the lean (close vs
middle band, weekly MACD histogram sign, RSI vs 50 — majority
vote, context only, never a call).

Events (state squeeze_state.json / squeeze_state_cn.json):
entered (new member), fired_up / fired_down (a member whose
close breaks its stored coil range), left (member dropped out
any other way). The first run establishes the baseline silently.

Universes: US = the monitor's 530 (bollinger_scan.build_universe)
minus EXCLUDE_BROKEN_HISTORY; CN = the CSI 300 (cn_universe.json).

Usage: squeeze_scan.py [us|cn]   (default: us)
Writes dashboard_data_squeeze.json / dashboard_data_cn_squeeze.json
and prints a JSON summary {members, entered, fired_up, fired_down,
left, funnel} for the cron worker.
"""
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import bollinger_scan as bs  # noqa: E402
from history_cache import cached_download  # noqa: E402
from state_io import save_json_atomic

BW_PCTILE = 25.0        # bandwidth percentile gate (quartile)
BW_WINDOW = 52          # trailing weeks for the percentile
FLAT_WEEKS = 6          # middle-band flatness window
FLAT_MAX_PCT = 4.0      # max |middle-band move| over FLAT_WEEKS
ATH_MIN_DROP = 25.0     # % below all-time high
RSI_WINDOW = 26         # washout lookback, weeks
RSI_WASH = 30.0         # washout threshold
MCAP_MIN_USD = 10e9     # John's size gate (2026-12-04)
MIN_BARS = 75           # 20 band + 52 percentile + buffer
# Optimizations approved by John 2026-12-04:
PB_MIN, PB_MAX = 0.10, 0.80   # %B range: not riding the lower
                              # band (within a tenth of the band
                              # width of it), not pressing the upper
                              # (already breaking). Floor lowered
                              # 0.25 -> 0.10 at John's call
                              # 2026-12-04: bottom-of-range basing
                              # with dried volume is a normal base
                              # shape; active bleeding is already
                              # excluded by flatness + compression.
VOL_RECENT_W = 4              # volume dry-up: last 4 weeks' mean
VOL_BASE_W = 26               # volume vs the prior 26 weeks' mean
VOL_MAX_RATIO = 0.75          # (supply exhaustion in the base)
SCORE_HORIZONS = (4, 8, 12)   # fire scorecard forward windows, weeks


def rsi_series(closes, period=14):
    """Full Wilder RSI series, same construction as bollinger_scan."""
    d = closes.diff()
    gain = d.clip(lower=0)
    loss = -d.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False).mean()
    return (100 - 100 / (1 + avg_gain / avg_loss))


def bw_percentile_ok(bw, i):
    """True when bw[i] is at/below the BW_PCTILE-th percentile of
    the trailing BW_WINDOW values ending at i (inclusive)."""
    if i + 1 < BW_WINDOW:
        return False
    window = bw.iloc[i + 1 - BW_WINDOW:i + 1].dropna()
    if len(window) < BW_WINDOW:
        return False
    return float(bw.iloc[i]) <= float(np.percentile(window, BW_PCTILE))


def analyse(tk, df):
    """df: weekly OHLC frame for one ticker. Returns a result dict
    with per-gate booleans, or None when history is insufficient."""
    if df is None or df.empty:
        return None
    df = df.dropna(subset=["Close"])
    closes, highs, lows = df["Close"], df["High"], df["Low"]
    vols = df["Volume"] if "Volume" in df else None
    closes, dropped = bs.drop_incomplete_week(closes)
    if dropped:
        highs, lows = highs.iloc[:-1], lows.iloc[:-1]
        if vols is not None:
            vols = vols.iloc[:-1]
    if len(closes) < MIN_BARS:
        return None
    closes = closes.astype(float)
    highs = highs.astype(float)
    lows = lows.astype(float)

    mid = closes.rolling(20).mean()
    sd = closes.rolling(20).std()
    bw = (4 * sd) / mid
    last = len(closes) - 1
    if pd.isna(bw.iloc[last]) or pd.isna(mid.iloc[last]):
        return None

    price = float(closes.iloc[last])
    ath = float(highs.max())
    pct_below_ath = (price / ath - 1) * 100 if ath > 0 else None
    high52 = float(highs.iloc[-52:].max())
    pct_below_52 = (price / high52 - 1) * 100 if high52 > 0 else None

    rsi = rsi_series(closes)
    rsi_min_26 = float(rsi.iloc[-RSI_WINDOW:].min())
    rsi_now = float(rsi.iloc[-1])

    coil_now = bw_percentile_ok(bw, last)
    move = None
    flat = False
    if not pd.isna(mid.iloc[last - FLAT_WEEKS]):
        move = (float(mid.iloc[last]) / float(mid.iloc[last - FLAT_WEEKS])
                - 1) * 100
        flat = abs(move) <= FLAT_MAX_PCT
    upper = float(mid.iloc[last] + 2 * sd.iloc[last])
    lower = float(mid.iloc[last] - 2 * sd.iloc[last])
    contained = lower < price < upper
    pct_b = (price - lower) / (upper - lower) if upper > lower else None
    g_position = bool(pct_b is not None and PB_MIN <= pct_b <= PB_MAX)

    vol_ratio = None
    g_volume = False
    if vols is not None and len(vols) >= VOL_RECENT_W + VOL_BASE_W:
        v = vols.astype(float)
        recent = float(v.iloc[-VOL_RECENT_W:].mean())
        base = float(v.iloc[-(VOL_RECENT_W + VOL_BASE_W):-VOL_RECENT_W]
                     .mean())
        if base > 0:
            vol_ratio = recent / base
            g_volume = bool(vol_ratio <= VOL_MAX_RATIO)

    weeks_sq = 0
    if coil_now:
        i = last
        while i >= BW_WINDOW - 1 and bw_percentile_ok(bw, i):
            weeks_sq += 1
            i -= 1
        weeks_sq = min(weeks_sq, 26)
    coil_high = float(highs.iloc[-weeks_sq:].max()) if weeks_sq else None
    coil_low = float(lows.iloc[-weeks_sq:].min()) if weeks_sq else None

    ema12 = closes.ewm(span=12, adjust=False).mean()
    ema26 = closes.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    hist = macd - macd.ewm(span=9, adjust=False).mean()
    votes = [1 if price > float(mid.iloc[last]) else -1,
             1 if float(hist.iloc[-1]) > 0 else -1,
             1 if rsi_now >= 50 else -1]
    lean = ("up" if sum(votes) >= 2 else
            "down" if sum(votes) <= -2 else "flat")

    return {
        "ticker": tk, "price": round(price, 2),
        "as_of": str(closes.index[last].date()),
        "pct_b": round(pct_b, 2) if pct_b is not None else None,
        "vol_ratio": round(vol_ratio, 2) if vol_ratio is not None else None,
        "g_position": g_position, "g_volume": g_volume,
        "ath": round(ath, 2), "pct_below_ath": round(pct_below_ath, 1),
        "pct_below_52w": round(pct_below_52, 1),
        "rsi_now": round(rsi_now, 1), "rsi_min_26w": round(rsi_min_26, 1),
        "bandwidth_pct": round(float(bw.iloc[last]) * 100, 2),
        "weeks_in_squeeze": weeks_sq,
        "coil_high": round(coil_high, 2) if coil_high else None,
        "coil_low": round(coil_low, 2) if coil_low else None,
        "lean": lean,
        "g_washout": bool(rsi_min_26 < RSI_WASH),
        "g_deep": bool(pct_below_ath <= -ATH_MIN_DROP),
        "g_coil": bool(coil_now and flat and contained),
    }


def technical_stack(tickers):
    """Download max weekly history in chunks; return (all analysed
    rows, technical qualifiers after gates 1-3)."""
    analysed, quals = {}, []
    for i in range(0, len(tickers), 100):
        chunk = tickers[i:i + 100]
        print(f"Downloading max weekly history {i + 1}-{i + len(chunk)}...",
              file=sys.stderr)
        try:
            data = yf.download(chunk, period="max", interval="1wk",
                               auto_adjust=False, progress=False,
                               threads=True)
        except Exception as e:
            print(f"  chunk failed: {e}", file=sys.stderr)
            continue
        for tk in chunk:
            try:
                df = data.xs(tk, axis=1, level=1) if isinstance(
                    data.columns, pd.MultiIndex) else data
            except Exception:
                continue
            r = analyse(tk, df)
            if r:
                analysed[tk] = r
                if (r["g_washout"] and r["g_deep"] and r["g_coil"]
                        and r["g_position"] and r["g_volume"]):
                    quals.append(r)
    return analysed, quals


def usdcny_rate():
    try:
        h = yf.Ticker("CNY=X").history(period="5d", interval="1d")
        if len(h):
            return float(h["Close"].iloc[-1])
    except Exception:
        pass
    return 7.10


_REUSE_CACHE = {}


def _reuse_row(ticker, as_of, cn=False):
    """Copy-over rule (John, 2026-12-06 — the watchlist dump's
    reuse rule applied to the scans): when a dashboard file from
    this edition (its as_of IS the scan's latest close) already
    carries the ticker's full row, reuse it instead of re-pulling,
    so one ticker shows one snapshot in every section. Sources are
    the weekly Bottoms and Watchlist files (Bottoms wins); Tops
    files are NOT sources — their rows carry Tops-only fields
    (overvalued / overbought) that do not belong in a Bottoms-tier
    section. Anything not covered falls back to a fresh pull."""
    if not as_of:
        return None
    # The scan's as_of is the weekly bar's Monday; the dashboard
    # files carry the week's close date (usually Friday). A file
    # belongs to this edition when its as_of falls inside the
    # scan's latest week (Monday..Sunday).
    from datetime import date as _date, timedelta as _td
    try:
        bar_day = _date.fromisoformat(str(as_of)[:10])
    except Exception:
        return None
    key = (cn, as_of)
    if key not in _REUSE_CACHE:
        files = (("dashboard_data_cn_watchlist.json",
                  "dashboard_data_cn.json") if cn else
                 ("dashboard_data_watchlist.json",
                  "dashboard_data.json"))
        m = {}
        for fname in files:
            p = BASE / fname
            if not p.exists():
                continue
            try:
                d = json.loads(p.read_text())
                fday = _date.fromisoformat(str(d.get("as_of", ""))[:10])
            except Exception:
                continue
            if not (bar_day <= fday <= bar_day + _td(days=6)):
                continue
            for row in d.get("stocks", []):
                m[row["ticker"]] = row
        _REUSE_CACHE[key] = m
    row = _REUSE_CACHE[key].get(ticker)
    return json.loads(json.dumps(row)) if row else None


def enrich_us(r):
    reused = _reuse_row(r["ticker"], r.get("as_of"))
    if reused is not None:
        return reused
    import lookup_ticker
    row = lookup_ticker.build_base_row(r["ticker"])
    row, _q = lookup_ticker.enrich_row(row)
    return row


def enrich_cn(r):
    reused = _reuse_row(r["ticker"], r.get("as_of"), cn=True)
    if reused is not None:
        return reused
    import cn_scan
    import lookup_ticker
    row = lookup_ticker.build_base_row(r["ticker"])
    rows = cn_scan.enrich_fundamentals_cn([row])
    rows = cn_scan.enrich_cn_rows(rows, monthly=False, tops=False)
    return rows[0] if rows else {}


def score_ledger(ledger_file):
    """Fire scorecard (John-approved optimization, 2026-12-04):
    every fired_up / fired_down event is a ledger row; each later
    run fills in the forward returns at 4 / 8 / 12 weekly closes
    after the fire bar and whether the move went the fire's way.
    History can't be reconstructed later, so this accrues from
    the first fire onward."""
    if not ledger_file.exists():
        return {"fires": 0, "horizons": {}}
    rows = [json.loads(l) for l in
            ledger_file.read_text().splitlines() if l.strip()]
    open_rows = [r for r in rows
                 if any(r.get(f"ret_{h}w") is None
                        for h in SCORE_HORIZONS)]
    if open_rows:
        tickers = sorted({r["ticker"] for r in open_rows})
        try:
            data = cached_download(tickers, period="2y", interval="1wk")
        except Exception as e:
            print(f"  scorecard download failed: {e}", file=sys.stderr)
            data = None
        if data is not None:
            for r in open_rows:
                try:
                    df = data.xs(r["ticker"], axis=1, level=1) \
                        if isinstance(data.columns, pd.MultiIndex) \
                        else data
                    closes = df["Close"].dropna().astype(float)
                    closes, _ = bs.drop_incomplete_week(closes)
                    dates = [str(d.date()) for d in closes.index]
                    if r["fire_date"] not in dates:
                        continue
                    idx = dates.index(r["fire_date"])
                    for h in SCORE_HORIZONS:
                        key = f"ret_{h}w"
                        if r.get(key) is None and idx + h < len(closes):
                            ret = (float(closes.iloc[idx + h])
                                   / r["fire_close"] - 1) * 100
                            r[key] = round(ret, 1)
                            r[f"worked_{h}w"] = bool(
                                (r["direction"] == "up" and ret > 0)
                                or (r["direction"] == "down"
                                    and ret < 0))
                except Exception:
                    continue
            ledger_file.write_text(
                "".join(json.dumps(r, ensure_ascii=False) + "\n"
                        for r in rows))
    horizons = {}
    for h in SCORE_HORIZONS:
        done = [r for r in rows if r.get(f"ret_{h}w") is not None]
        if done:
            worked = sum(1 for r in done if r.get(f"worked_{h}w"))
            horizons[f"{h}w"] = {
                "matured": len(done), "worked": worked,
                "hit_rate": round(worked / len(done) * 100)}
    return {"fires": len(rows), "horizons": horizons}


def run_region(region):
    cn = region == "cn"
    if cn:
        uni = json.loads((BASE / "cn_universe.json").read_text())
        rows_u = uni.get("constituents") or uni
        tickers = [c["ticker"] for c in rows_u]
        name_cn = {c["ticker"]: c.get("name_cn") for c in rows_u}
        state_file = BASE / "squeeze_state_cn.json"
        out_file = BASE / "dashboard_data_cn_squeeze.json"
        mcap_min = MCAP_MIN_USD * usdcny_rate()
    else:
        tickers = [t for t in bs.build_universe()
                   if t not in bs.EXCLUDE_BROKEN_HISTORY]
        name_cn = {}
        state_file = BASE / "squeeze_state.json"
        out_file = BASE / "dashboard_data_squeeze.json"
        mcap_min = MCAP_MIN_USD

    analysed, quals = technical_stack(tickers)

    def _n(pred):
        return sum(1 for r in analysed.values() if pred(r))

    funnel = {"universe": len(tickers), "history_ok": len(analysed),
              "washout": _n(lambda r: r["g_washout"]),
              "deep": _n(lambda r: r["g_washout"] and r["g_deep"]),
              "coil": _n(lambda r: r["g_washout"] and r["g_deep"]
                         and r["g_coil"]),
              "position": _n(lambda r: r["g_washout"] and r["g_deep"]
                             and r["g_coil"] and r["g_position"]),
              "volume": len(quals)}

    members = []
    for r in quals:
        try:
            row = enrich_cn(r) if cn else enrich_us(r)
        except Exception as e:
            print(f"  enrich failed {r['ticker']}: {e}", file=sys.stderr)
            row = {}
        if row.get("high_debt") or row.get("burning_cash"):
            continue
        mc = row.get("market_cap")
        if not (mc and mc > mcap_min):
            continue
        # Full dashboard row (John, 2026-12-04: the Squeeze list
        # renders exactly like every other dashboard list, full
        # fundamentals) with the squeeze technicals nested under
        # "squeeze" so no dashboard field collides.
        out = dict(row)
        out.pop("news_candidates", None)
        out["ticker"] = r["ticker"]
        out["status"] = "squeeze"
        if cn and not out.get("name_cn"):
            out["name_cn"] = name_cn.get(r["ticker"])
        out["squeeze"] = {
            "price": r["price"], "ath": r["ath"],
            "pct_below_ath": r["pct_below_ath"],
            "pct_below_52w": r["pct_below_52w"],
            "rsi_now": r["rsi_now"], "rsi_min_26w": r["rsi_min_26w"],
            "bandwidth_pct": r["bandwidth_pct"],
            "weeks": r["weeks_in_squeeze"],
            "coil_low": r["coil_low"], "coil_high": r["coil_high"],
            "lean": r["lean"], "pct_b": r["pct_b"],
            "vol_ratio": r["vol_ratio"],
        }
        members.append(out)
    funnel["members"] = len(members)
    members.sort(key=lambda r: (-r["squeeze"]["weeks"],
                                r["squeeze"]["pct_below_ath"]))

    # ---- events vs previous state ----
    prev = {}
    if state_file.exists():
        try:
            prev = json.loads(state_file.read_text()).get("members") or {}
        except Exception:
            prev = {}
    first_run = not prev
    now_map = {r["ticker"]: r for r in members}
    entered, fired_up, fired_down, left = [], [], [], []
    if not first_run:
        for tk in now_map:
            if tk not in prev:
                entered.append(tk)
        for tk, old in prev.items():
            if tk in now_map:
                continue
            cur = analysed.get(tk)
            close = cur["price"] if cur else None
            if close is not None and old.get("coil_high") \
                    and close > old["coil_high"]:
                fired_up.append(tk)
            elif close is not None and old.get("coil_low") \
                    and close < old["coil_low"]:
                fired_down.append(tk)
            else:
                left.append(tk)
    state = {"as_of": date.today().isoformat(),
             "members": {r["ticker"]: {
                 "coil_high": r["squeeze"]["coil_high"],
                 "coil_low": r["squeeze"]["coil_low"],
                 "weeks": r["squeeze"]["weeks"]} for r in members}}
    state_file.write_text(json.dumps(state, indent=1, ensure_ascii=False))

    # ---- fire scorecard: record this run's fires, then score ----
    ledger_file = BASE / ("squeeze_ledger_cn.jsonl" if cn
                          else "squeeze_ledger.jsonl")
    if not first_run:
        new_rows = []
        for tk, direction in ([(t, "up") for t in fired_up]
                              + [(t, "down") for t in fired_down]):
            cur = analysed.get(tk)
            if not cur:
                continue
            old = prev.get(tk) or {}
            new_rows.append({
                "region": region, "ticker": tk, "direction": direction,
                "fire_date": cur["as_of"], "fire_close": cur["price"],
                "coil_high": old.get("coil_high"),
                "coil_low": old.get("coil_low"),
                "weeks_in_squeeze": old.get("weeks")})
        if new_rows:
            with ledger_file.open("a") as f:
                for r in new_rows:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
    scorecard = score_ledger(ledger_file)

    out = {"read_type": "weekly-squeeze", "region": region,
           "check_date": date.today().isoformat(),
           "stocks": members}
    save_json_atomic(out_file, out, indent=1, ensure_ascii=False)
    summary = {"region": region, "funnel": funnel,
               "members": [r["ticker"] for r in members],
               "entered": entered, "fired_up": fired_up,
               "fired_down": fired_down, "left": left,
               "first_run": first_run, "scorecard": scorecard}
    print(json.dumps(summary, ensure_ascii=False))
    return summary


def main():
    region = sys.argv[1] if len(sys.argv) > 1 else "us"
    run_region(region)


if __name__ == "__main__":
    main()
