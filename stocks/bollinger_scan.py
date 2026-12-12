#!/usr/bin/env python3
"""Weekly Bollinger lower-band scanner for US index stocks.

Universe (mode "indices", set in universe_mode.json): union of S&P 500,
Nasdaq-100 and Dow Jones Industrial Average constituents from Wikipedia
(518 tickers). Mode "market_cap" instead uses NASDAQ Trader symbol files
filtered to common stocks with market cap > $10B via yfinance fast_info.
Universe is cached (default 30 days); the cache records its source so a
mode change triggers a rebuild.

Signal: last *completed* weekly close <= 20-week Bollinger lower band
(20-period SMA, 2 std dev, sample std). The in-progress weekly bar is dropped
on Mon-Fri runs so signals only use closed weeks; on Sat/Sun the last bar is
the completed week.

State: state.json records first-touch dates so repeat runs only report NEW
touches. Use --report-all to list every current touch.

Intra-week warnings (`intraweek` command): compares the latest price (the
current partial weekly bar's close) against the lower band computed from the
last 20 closed weeks. Warnings are tracked per week in
intraweek_state.json, so a developing touch is only reported once per week,
and tickers already in a confirmed touch (state.json) are skipped. Stocks
close to the band (within 2% above it) are tracked the same way and reported
as `new_near`.

Intra-month warnings (`intramonth` command): the same idea on monthly
bars — compares the latest price (the current partial monthly bar's
close) against the 20-month lower band computed from closed months
only. Warnings are tracked per month in intramonth_state.json, so a
developing touch is only reported once per month, and tickers already
in a confirmed monthly touch (monthly_state.json) are skipped. Runs on
the 10th, 20th and 28th of each month as early warnings ahead of the
month's close; the 1st-of-month `monthly` check stays the confirmed one.

Fundamentals: scan results are enriched with trailing P/E, forward P/E,
P/S and debt-to-equity from Yahoo Finance, plus a high-debt flag when
debt-to-equity exceeds 2x (or is negative) or net debt exceeds 50% of
market cap, and an undervalued flag when trailing P/E is below 12 and
forward P/E is below 15 (both positive) without the high-debt flag.
Sector and short interest (% of float) are included too, plus days to
cover (shares short / average daily volume) as a squeeze gauge, free
cash flow yield, revenue growth (YoY), and insider buying and selling
over the last 6 months (Yahoo's aggregate; display-only, never a
filter). Each result also carries a 14-bar Wilder's RSI (weekly bars
for the weekly/intra-week scans, monthly bars for the monthly scan),
with an `oversold` flag when RSI is below 30, a volume ratio (last
closed bar's volume vs its 20-bar average), and a weeks/months-touching
streak: consecutive closed bars at or below the lower band (the
intra-week check counts the in-progress week for a developing touch).
Results are sorted by trailing P/E ascending; stocks without a
trailing P/E (loss-making) go last.

Screaming buys (`screaming` and `screaming-monthly` commands): read-only
checks for the morning briefing — stocks on the weekly (resp. monthly)
Bollinger list that are both undervalued and oversold. Each also carries
free cash flow yield (freeCashflow / marketCap), revenue growth (YoY),
the volume ratio, and recent insider buying and selling (last 6 months),
shown for context only; none of these is used to filter stocks out.

Usage:
  bollinger_scan.py scan [--force-refresh-universe] [--report-all]
  bollinger_scan.py intraweek [--force-refresh-universe]
  bollinger_scan.py monthly [--force-refresh-universe]
  bollinger_scan.py intramonth [--force-refresh-universe]
  bollinger_scan.py watchlist [--mode weekly|intraweek]  # separate watchlist (watchlist.json)
  bollinger_scan.py screaming [--force-refresh-universe]  # undervalued + oversold, read-only
  bollinger_scan.py screaming-monthly [--force-refresh-universe]  # monthly version, read-only
  bollinger_scan.py universe [--force-refresh-universe]
  bollinger_scan.py tickers AAPL MSFT NVDA   # ad-hoc check, no state update
"""
import argparse
import io
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests
import yfinance as yf

import fundamentals_cache
import info_cache
from history_cache import cached_download
from state_io import save_json_atomic
import errcount

HERE = Path(__file__).resolve().parent
UNIVERSE_FILE = HERE / "universe.json"
UNIVERSE_MODE_FILE = HERE / "universe_mode.json"
STATE_FILE = HERE / "state.json"
INTRAWEEK_STATE_FILE = HERE / "intraweek_state.json"
MONTHLY_STATE_FILE = HERE / "monthly_state.json"
INTRAMONTH_STATE_FILE = HERE / "intramonth_state.json"
# Tickers whose Yahoo price history is known-corrupt: excluded from every
# scan (bottoms and tops) until the data is fixed. SNDK (Nov 2026): Yahoo
# returns 93 weekly bars, but the pre-2026-11-16 closes are ~7x too low vs
# actual trading (e.g. $110.63 for the week of 9 Nov vs ~$776 real), so any
# band computed from them is meaningless — it produced a false upper-band
# touch (price $755 vs a $259 band) in the first tops dump.
EXCLUDE_BROKEN_HISTORY = {"SNDK"}
# Bollinger Tops (upper band) mirrors, with their own alert state.
STATE_TOPS_FILE = HERE / "state_tops.json"
INTRAWEEK_STATE_TOPS_FILE = HERE / "intraweek_state_tops.json"
MONTHLY_STATE_TOPS_FILE = HERE / "monthly_state_tops.json"
INTRAMONTH_STATE_TOPS_FILE = HERE / "intramonth_state_tops.json"
WATCHLIST_FILE = HERE / "watchlist.json"
WATCHLIST_STATE_FILE = HERE / "watchlist_state.json"

MARKET_CAP_MIN = 10_000_000_000
BB_PERIOD = 20
BB_STD = 2.0
NEAR_PCT = 2.0  # within this % above the lower band counts as "near"
UNIVERSE_MAX_AGE_DAYS = 30
DEBT_EQUITY_FLAG = 2.0  # D/E above this (as a ratio) counts as significant debt
NET_DEBT_MCAP_FLAG = 0.5  # net debt above this share of market cap counts too
UNDERVALUED_PE = 12.0  # trailing P/E below this is very cheap
UNDERVALUED_FWD_PE = 15.0  # forward P/E must also be below this
SHORT_SQUEEZE_PCT = 10.0  # short % of float at/above this counts as heavily shorted
SHORT_SQUEEZE_DTC = 3.0  # days to cover at/above this counts as hard to exit

NASDAQ_URLS = {
    "nasdaq": "https://www.nasdaqtrader.com/dynamic/symdir/nasdaqlisted.txt",
    "other": "https://www.nasdaqtrader.com/dynamic/symdir/otherlisted.txt",
}

INDEX_URLS = {
    "S&P 500": "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
    "Nasdaq-100": "https://en.wikipedia.org/wiki/List_of_NASDAQ-100_companies",
    "DJIA": "https://en.wikipedia.org/wiki/List_of_Dow_Jones_Industrial_Average_companies",
}

UA_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}


def log(msg):
    print(f"[{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}] {msg}", flush=True)


def get_universe_mode():
    """Universe mode from universe_mode.json: 'indices' or 'market_cap'."""
    if UNIVERSE_MODE_FILE.exists():
        try:
            return json.loads(UNIVERSE_MODE_FILE.read_text()).get("mode", "market_cap")
        except Exception:
            return "market_cap"
    return "market_cap"


def fetch_index_symbols():
    """Union of S&P 500, Nasdaq-100 and DJIA constituents from Wikipedia."""
    union = set()
    for name, url in INDEX_URLS.items():
        r = requests.get(url, headers=UA_HEADERS, timeout=30)
        r.raise_for_status()
        tables = pd.read_html(io.StringIO(r.text))
        found = set()
        for t in tables:
            cols = [str(c).lower() for c in t.columns]
            if "symbol" in cols or "ticker" in cols:
                col = t.columns[cols.index("symbol")] if "symbol" in cols else t.columns[cols.index("ticker")]
                syms = set(t[col].astype(str).str.strip().str.upper())
                # yfinance uses BRK-B, not BRK.B
                syms = {s.replace(".", "-") for s in syms if s and s != "NAN" and len(s) <= 6}
                if len(syms) >= 25:
                    found = syms
                    break
        if not found:
            raise RuntimeError(f"No constituents table found for {name} at {url}")
        log(f"  {name}: {len(found)} tickers")
        union |= found
    return sorted(union)


def build_index_universe():
    log("Building universe from index constituents (S&P 500 + Nasdaq-100 + DJIA)...")
    tickers = fetch_index_symbols()
    log(f"  {len(tickers)} unique index stocks")
    UNIVERSE_FILE.write_text(json.dumps(
        {"as_of": date.today().isoformat(), "source": "indices",
         "count": len(tickers), "tickers": tickers}, indent=1))
    return tickers


def fetch_nasdaq_symbols():
    """All US-listed common-stock symbols from NASDAQ Trader files."""
    symbols = set()
    for name, url in NASDAQ_URLS.items():
        r = requests.get(url, timeout=30)
        r.raise_for_status()
        lines = r.text.strip().splitlines()
        header = lines[0].split("|")
        for line in lines[1:]:
            if line.startswith("File Creation Time"):
                continue
            fields = line.split("|")
            row = dict(zip(header, fields))
            sym = row.get("Symbol") or row.get("ACT Symbol") or ""
            sym = sym.strip()
            if not sym or "." in sym or "$" in sym or "+" in sym:
                continue  # units, warrants, rights, preferreds with specials
            if row.get("ETF", "N").strip() == "Y":
                continue
            if row.get("Test Issue", "N").strip() == "Y":
                continue
            if name == "other" and row.get("Exchange", "") not in ("N", "A", "P", "Z"):
                continue  # NYSE, NYSE American, NYSE Arca, Cboe (skip OTC etc.)
            # Skip obvious non-common-stock names
            sec_name = row.get("Security Name", "").lower()
            if any(k in sec_name for k in (" warrant", " right", " unit", " preferred", " notes ", " bonds ", " etf", " fund")):
                continue
            symbols.add(sym)
    return sorted(symbols)


def get_market_cap(sym, attempts=3):
    for i in range(attempts):
        try:
            mc = yf.Ticker(sym).fast_info.get("marketCap")
            if mc:
                return sym, float(mc)
        except Exception:
            errcount.note('get_market_cap')
            pass
        if i < attempts - 1:
            time.sleep(2 * (i + 1))
    return sym, None


def build_market_cap_universe():
    log("Building universe from NASDAQ Trader files...")
    symbols = fetch_nasdaq_symbols()
    log(f"  {len(symbols)} common-stock symbols; checking market caps...")
    t0 = time.time()
    kept = []
    with ThreadPoolExecutor(max_workers=10) as ex:
        for sym, mc in ex.map(get_market_cap, symbols):
            if mc and mc >= MARKET_CAP_MIN:
                kept.append(sym)
    log(f"  {len(kept)} stocks > $10B (took {time.time() - t0:.0f}s)")
    UNIVERSE_FILE.write_text(json.dumps(
        {"as_of": date.today().isoformat(), "source": "market_cap",
         "threshold": MARKET_CAP_MIN, "count": len(kept), "tickers": sorted(kept)}, indent=1))
    return sorted(kept)


def _with_watchlist(tickers):
    """Union the scan universe with the separate watchlist (watchlist.json).

    John asked 2026-11-19 for the watchlist names to be part of the scan, so
    they are merged in here rather than monitored separately. Deduped and
    sorted; the index cache itself stays pure index constituents.
    """
    extra = [t for t in load_watchlist() if t not in set(tickers)]
    if extra:
        log(f"Adding {len(extra)} watchlist tickers to the universe: {', '.join(extra)}")
    return sorted(set(tickers) | set(load_watchlist()))


def build_universe(force=False):
    """Return universe tickers for the configured mode (cached 30 days),
    plus the separate watchlist (watchlist.json) on every path."""
    mode = get_universe_mode()
    if not force and UNIVERSE_FILE.exists():
        cached = json.loads(UNIVERSE_FILE.read_text())
        as_of = date.fromisoformat(cached["as_of"])
        if cached.get("source", "market_cap") == mode and (date.today() - as_of).days < UNIVERSE_MAX_AGE_DAYS:
            log(f"Universe cache fresh ({cached['as_of']}, {cached.get('source')}, {len(cached['tickers'])} tickers)")
            return _with_watchlist(cached["tickers"])
    if mode == "indices":
        return _with_watchlist(build_index_universe())
    return _with_watchlist(build_market_cap_universe())


def bollinger_lower(closes):
    """20-week Bollinger bands; returns (sma, lower) Series."""
    sma = closes.rolling(BB_PERIOD).mean()
    std = closes.rolling(BB_PERIOD).std(ddof=1)
    return sma, sma - BB_STD * std


def touch_streak(closes, lower):
    """Consecutive bars (from the latest backward) closing at/below the lower band."""
    streak = 0
    for i in range(len(closes) - 1, -1, -1):
        lb = lower.iloc[i]
        if pd.isna(lb) or lb <= 0:
            break
        if float(closes.iloc[i]) <= float(lb):
            streak += 1
        else:
            break
    return streak


def bollinger_upper(closes):
    """20-period Bollinger bands; returns (sma, upper) Series."""
    sma = closes.rolling(BB_PERIOD).mean()
    std = closes.rolling(BB_PERIOD).std(ddof=1)
    return sma, sma + BB_STD * std


def touch_streak_upper(closes, upper):
    """Consecutive bars (from the latest backward) closing at/above the upper band."""
    streak = 0
    for i in range(len(closes) - 1, -1, -1):
        ub = upper.iloc[i]
        if pd.isna(ub) or ub <= 0:
            break
        if float(closes.iloc[i]) >= float(ub):
            streak += 1
        else:
            break
    return streak


def wilder_rsi(closes, period=14):
    """Wilder's RSI (default 14 bars) on a closes Series; last value or None."""
    d = closes.diff()
    gain = d.clip(lower=0)
    loss = -d.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False).mean()
    rsi = 100 - 100 / (1 + avg_gain / avg_loss)
    val = rsi.iloc[-1]
    return None if pd.isna(val) else round(float(val), 1)


def rsi_with_direction(closes, period=14):
    """(rsi, rsi_prev, rsi_dir) — 14-bar Wilder's RSI plus its direction vs
    the prior bar. Direction: 'up' if RSI rose >= 1pt, 'down' if it fell
    >= 1pt, else 'flat'. Same series as wilder_rsi, computed once."""
    d = closes.diff()
    gain = d.clip(lower=0)
    loss = -d.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False).mean()
    rsi = (100 - 100 / (1 + avg_gain / avg_loss)).dropna()
    if len(rsi) < 2:
        val = rsi.iloc[-1] if len(rsi) == 1 else None
        return (None if val is None or pd.isna(val) else round(float(val), 1),
                None, None)
    now, prev = float(rsi.iloc[-1]), float(rsi.iloc[-2])
    delta = now - prev
    direction = "up" if delta >= 1.0 else ("down" if delta <= -1.0 else "flat")
    return round(now, 1), round(prev, 1), direction


def volume_ratio(volumes):
    """Last closed bar's volume vs the 20-bar average (capitulation gauge).

    Above 1.0 means the latest bar traded heavier than average; a washout
    bar on 1.5x+ volume often marks a selling climax. Returns None when
    fewer than 20 bars are available. Weekly bars for the weekly scans,
    monthly bars for the monthly scan.
    """
    v = volumes.dropna()
    if len(v) < BB_PERIOD:
        return None
    avg = v.iloc[-BB_PERIOD:].mean()
    if not avg or pd.isna(avg) or avg <= 0:
        return None
    return round(float(v.iloc[-1] / avg), 2)


SMA4H_PERIOD = 20  # Bollinger center line: 20-period SMA, on 4h bars
SMA4H_LOOKBACK = 5  # bars to compare the SMA against (~3 trading days)
SMA4H_FLAT_PCT = 0.5  # SMA move within this % counts as flat


def sma4h_trend(tickers, batch=100):
    """4-hour Bollinger center-line (20-period SMA) direction per ticker.

    yfinance has no 4h bars, so 1h bars (60d) are resampled into 4h bars.
    Compares the latest 20-period SMA against the SMA 5 bars earlier:
    "up" if it rose more than 0.5%, "flat" if within +/-0.5%, "down"
    otherwise. Returns {ticker: direction}; tickers with too little
    data are omitted.
    """
    out = {}
    for i in range(0, len(tickers), batch):
        chunk = tickers[i:i + batch]
        log(f"Downloading 1h data for 4h SMA trend ({len(chunk)} tickers)...")
        try:
            data = yf.download(chunk, period="60d", interval="1h",
                               auto_adjust=False, progress=False, threads=True)
        except Exception as e:
            errcount.note('sma4h_trend')
            log(f"  download failed: {e}")
            continue
        if data.empty:
            continue
        closes = data["Close"]
        if isinstance(closes, pd.Series):  # single ticker
            closes = closes.to_frame()
        for sym in closes.columns:
            s = closes[sym].dropna()
            if s.empty:
                continue
            bars4h = s.resample("4h").last().dropna()
            sma = bars4h.rolling(SMA4H_PERIOD).mean().dropna()
            if len(sma) < SMA4H_LOOKBACK + 1:
                continue
            chg = ((sma.iloc[-1] - sma.iloc[-1 - SMA4H_LOOKBACK])
                   / sma.iloc[-1 - SMA4H_LOOKBACK] * 100)
            if chg > SMA4H_FLAT_PCT:
                out[sym] = "up"
            elif chg >= -SMA4H_FLAT_PCT:
                out[sym] = "flat"
            else:
                out[sym] = "down"
    return out


def fetch_ttm_high(tickers, batch=100):
    """Trailing-twelve-month high (intraday) per ticker, from monthly bars.

    Uses the last 12 monthly bars (the current month's partial bar included),
    so the high covers the last 12 months. The TTM high is the highest
    monthly High in that window, i.e. the highest intraday high in those
    months. Returns {ticker: {"ttm_high": price, "ttm_high_date":
    "YYYY-MM-DD"}}; tickers with no history are omitted. Split-adjusted,
    so old highs line up with current prices.
    """
    out = {}
    for i in range(0, len(tickers), batch):
        chunk = tickers[i:i + batch]
        log(f"Downloading max monthly data for TTM high ({len(chunk)} tickers)...")
        try:
            data = yf.download(chunk, period="max", interval="1mo",
                               auto_adjust=False, progress=False, threads=True)
        except Exception as e:
            errcount.note('ttm_high')
            log(f"  download failed: {e}")
            continue
        if data.empty:
            continue
        highs = data["High"]
        if isinstance(highs, pd.Series):  # single ticker
            highs = highs.to_frame()
        for sym in highs.columns:
            s = highs[sym].dropna().tail(12)
            if s.empty:
                continue
            high = float(s.max())
            out[sym] = {"ttm_high": round(high, 2),
                        "ttm_high_date": s.idxmax().strftime("%Y-%m-%d")}
    return out


def fetch_putcall(tickers, max_workers=10):
    """Put/call ratio per ticker, from options trading volume.

    Aggregates volume across all expiries 25-60 days out (never the nearest
    weekly: near-expiry volume is dominated by expiring contracts). Ratio =
    total put volume / total call volume. Below 1.0 means more call volume
    (bullish flow); above 1.0 means more put volume (bearish flow).
    Volume, not open interest: Yahoo's openInterest column is mostly blank
    (C's Dec 18 chain reports OI on 1 of 50 call contracts; INTC's on 0 of
    60 puts), which produced junk ratios (C 202x, INTC 0.0x). Volume is
    well populated for every ticker checked. Note volume is a single day's
    flow, not positioning, so it is noisier day to day than open interest
    would be. Returns {ticker: {"put_call": ratio, "put_call_expiry":
    "YYYY-MM-DD..YYYY-MM-DD"}}; tickers with no options, no usable expiry,
    or negligible total volume (< 100 contracts) are omitted. Options data
    is as of fetch time (intraday), not the dashboard's as-of close.
    """
    from concurrent.futures import ThreadPoolExecutor
    from datetime import date

    def one(sym):
        try:
            tk = yf.Ticker(sym)
            exps = tk.options or []
        except Exception:
            errcount.note('one')
            return sym, None
        if not exps:
            return sym, None
        today = date.today()
        window = []
        for e in exps:
            try:
                d = date.fromisoformat(e)
            except ValueError:
                continue
            if 25 <= (d - today).days <= 60:
                window.append(e)
        if not window:
            return sym, None
        put_vol = call_vol = 0.0
        used = []
        for e in sorted(window):
            try:
                chain = tk.option_chain(e)
                p = float(chain.puts["volume"].fillna(0).sum())
                c = float(chain.calls["volume"].fillna(0).sum())
            except Exception:
                errcount.note('one')
                continue
            if p + c <= 0:
                continue
            put_vol += p
            call_vol += c
            used.append(e)
        if call_vol <= 0 or put_vol + call_vol < 100 or not used:
            return sym, None
        return sym, {"put_call": round(put_vol / call_vol, 2),
                     "put_call_expiry": f"{used[0]}..{used[-1]}" if len(used) > 1 else used[0]}

    out = {}
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        for sym, res in ex.map(one, tickers):
            if res:
                out[sym] = res
    return out


# Yahoo's earnings-dates table disagrees with itself between some dual-class
# pairs (GOOG strips out equity-securities marks, GOOGL reports GAAP). Map
# a ticker to the class whose table to fetch instead.
EARNINGS_TICKER_OVERRIDES = {"GOOG": "GOOGL"}


def fetch_earnings_surprises(tickers, max_workers=10):
    """Earnings surprise history per ticker, last 3 reported quarters.

    From Yahoo's earnings dates table: Surprise(%) = (reported EPS -
    consensus EPS) / |consensus EPS| * 100 for each reported quarter.
    Returns {ticker: {"earn_surprise": [latest, prev, prev2]}} with the
    most recent quarter first, each rounded to 1dp. Only reported
    quarters count (future/unreported rows excluded). Tickers with no
    reported quarters (ETFs) are omitted. Note the % explodes when the
    consensus EPS is near zero (COIN +2973%, INTC +2108.7% two quarters
    back) — the dashboard shows the raw value.
    """
    from concurrent.futures import ThreadPoolExecutor

    def one(sym):
        # Yahoo carries inconsistent earnings data between Alphabet's two
        # classes: GOOG's series strips out the equity-securities marks
        # (Q3 2026: $2.67, ex-stakes) while GOOGL's carries GAAP EPS
        # ($2.12, matching TradingView and the SEC filing). Same company,
        # so fetch GOOGL's table for the GOOG row. (BRK-A/BRK-B differ
        # the same way, but BRK-B isn't on the dashboard.)
        fetch_sym = EARNINGS_TICKER_OVERRIDES.get(sym, sym)
        ed = fundamentals_cache.earnings_dates(fetch_sym)
        if ed is None or ed.empty or "Surprise(%)" not in ed.columns:
            return sym, None
        try:
            rep = ed[ed["Reported EPS"].notna()].sort_index(ascending=False)
            vals = [round(float(v), 1) for v in rep["Surprise(%)"].head(3)
                    if v is not None and v == v]
        except Exception:
            errcount.note('one')
            return sym, None
        if not vals:
            return sym, None
        return sym, {"earn_surprise": vals}

    out = {}
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        for sym, res in ex.map(one, tickers):
            if res:
                out[sym] = res
    return out


def estimate_revision_fields(current, ago90, up30, down30):
    """Pure computation for the estimate-revisions fields (John,
    2026-12-09). current/ago90: 0y EPS consensus now vs 90 days ago;
    up30/down30: analyst revision counts, last 30 days.

    est_rev_pct is null when ago90 <= 0 (incl. zero-filled history,
    common for A-shares), on sign flip (current <= 0 < ago90), or
    |pct| > 200 (near-zero base) — a % there is meaningless, and the
    dashboard renders nothing for null state. Counts pass through
    independently (NaN/missing -> null)."""
    def _f(v):
        try:
            v = float(v)
        except (TypeError, ValueError):
            return None
        return v if v == v and abs(v) != float("inf") else None

    def _count(v):
        v = _f(v)
        return int(v) if v is not None else None

    cur, ago = _f(current), _f(ago90)
    pct = None
    if cur is not None and ago is not None and ago > 0 and cur > 0:
        raw = (cur / ago - 1) * 100
        if abs(raw) <= 200:
            pct = round(raw, 1)
    state = None
    if pct is not None:
        state = "up" if pct > 2 else "down" if pct < -2 else "flat"
    return {"est_rev_pct": pct, "est_rev_up": _count(up30),
            "est_rev_down": _count(down30), "est_rev_state": state}


def fetch_estimate_revisions(tickers, max_workers=10):
    """Estimate revisions per ticker (John, 2026-12-09): % change in
    current-fiscal-year (0y) EPS consensus over 90 days + analyst
    up/down revision counts (30d), from Yahoo eps_trend/eps_revisions.

    Returns {ticker: {est_rev_pct, est_rev_up, est_rev_down,
    est_rev_state}} for every ticker (explicit nulls where Yahoo has
    no usable history — CN coverage is thin, e.g. zero-filled 90d
    history; null state renders nothing). Same-day cached via
    info_cache; pull failures are omitted (not cached) so the next
    consumer retries. GOOG reads GOOGL's tables like earnings
    surprises do."""
    from concurrent.futures import ThreadPoolExecutor

    def produce(sym):
        fetch_sym = EARNINGS_TICKER_OVERRIDES.get(sym, sym)
        tk = yf.Ticker(fetch_sym)
        trend = tk.eps_trend
        revs = tk.eps_revisions
        cur = ago = up = down = None
        if trend is not None and not trend.empty and "0y" in trend.index:
            row = trend.loc["0y"]
            cur, ago = row.get("current"), row.get("90daysAgo")
        if revs is not None and not revs.empty and "0y" in revs.index:
            row = revs.loc["0y"]
            up, down = row.get("upLast30days"), row.get("downLast30days")
        return estimate_revision_fields(cur, ago, up, down)

    def one(sym):
        try:
            fields = info_cache.cached_estimate_revisions(
                sym, lambda: produce(sym))
        except Exception:
            errcount.note('estimate_revisions')
            return sym, None
        return sym, fields

    out = {}
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        for sym, res in ex.map(one, tickers):
            if res:
                out[sym] = res
    return out


def fetch_interest_coverage(tickers, max_workers=10):
    """Interest coverage per ticker: EBIT / interest expense, latest annual.

    From Yahoo's annual income statement. Above 3x is comfortable, below
    2.5x is thin, below 1.5x is danger; negative means an operating loss
    (earnings don't cover interest at all). Returns {ticker:
    {"int_coverage": ratio}} rounded to 1dp. Tickers with no EBIT or
    interest rows (banks, ETFs) or zero interest are omitted — coverage
    is meaningless for financials, where interest expense is a cost of
    goods sold, not a financing cost.
    """
    from concurrent.futures import ThreadPoolExecutor

    def one(sym):
        fin = fundamentals_cache.annual_income(sym)
        if "EBIT" not in fin.index or "Interest Expense" not in fin.index:
            return sym, None
        try:
            ebit = float(fin.loc["EBIT"].iloc[0])
            inte = float(fin.loc["Interest Expense"].iloc[0])
        except Exception:
            errcount.note('one')
            return sym, None
        if inte == 0 or ebit != ebit or inte != inte:
            return sym, None
        return sym, {"int_coverage": round(ebit / inte, 1)}

    out = {}
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        for sym, res in ex.map(one, tickers):
            if res:
                out[sym] = res
    return out


def fetch_share_change(tickers, max_workers=10):
    """3-year change in diluted shares outstanding per ticker, in %.

    From Yahoo's annual income statement: latest Diluted Average Shares
    vs the figure 3 annual periods back. Positive = dilution (more shares
    chasing the same earnings); negative = buybacks shrinking the count.
    Yahoo's series is split-adjusted (verified on BKNG's 25:1 split, Apr
    2026: pre-split annual figures sit on the post-split basis), so no
    split correction is needed. Returns {ticker: {"shares_3y": pct}}
    rounded to 1dp. Tickers with fewer than 4 annual periods (young
    listings, ETFs) are omitted.
    """
    from concurrent.futures import ThreadPoolExecutor

    def one(sym):
        fin = fundamentals_cache.annual_income(sym)
        if fin is None or fin.empty or "Diluted Average Shares" not in fin.index:
            return sym, None
        try:
            s = fin.loc["Diluted Average Shares"].dropna()
            if len(s) < 4:
                return sym, None
            latest = float(s.iloc[0])
            base = float(s.iloc[3])
        except Exception:
            errcount.note('one')
            return sym, None
        if base == 0 or latest != latest or base != base:
            return sym, None
        return sym, {"shares_3y": round((latest / base - 1) * 100, 1)}

    out = {}
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        for sym, res in ex.map(one, tickers):
            if res:
                out[sym] = res
    return out


def fetch_indices():
    """Latest closes for the three benchmarks, for the dashboard's market strip.

    Returns (indices, date_str) where indices is [{name, value, change_pct,
    week_change_pct}] for the S&P 500, Nasdaq and Dow: change_pct is vs the
    prior session's close, week_change_pct is vs the last close before this
    week's Monday (i.e. the week-to-date move; on a Monday before the open
    it is the completed prior week's move). Returns ([], None) on failure.
    """
    try:
        data = yf.download(["^GSPC", "^IXIC", "^DJI"], period="10d", interval="1d",
                           auto_adjust=False, progress=False, threads=True)["Close"]
        data = data.dropna(how="all")
        if len(data) < 2:
            return [], None
        last = data.index[-1]
        monday = last - pd.Timedelta(days=last.weekday())
        prev = data[data.index < monday]
        base = prev.index[-1] if len(prev) else None
        out = []
        for sym, name in [("^GSPC", "S&P 500"), ("^IXIC", "Nasdaq"), ("^DJI", "Dow")]:
            v, p = float(data[sym].iloc[-1]), float(data[sym].iloc[-2])
            row = {"name": name, "value": round(v, 2),
                   "change_pct": round((v / p - 1) * 100, 2)}
            if base is not None:
                b = float(data[sym].loc[base])
                row["week_change_pct"] = round((v / b - 1) * 100, 2)
            out.append(row)
        return out, data.index[-1].strftime("%Y-%m-%d")
    except Exception as e:
        errcount.note('indices')
        log(f"  indices download failed: {e}")
        return [], None


def fetch_regime():
    """Market regime for the dashboard strip's regime pill (John,
    2026-12-06): the S&P 500 vs its 20-week middle band, on closed
    weekly bars. up = price above a RISING band; down = price
    below a FALLING band (slope vs 3 weeks ago); mixed = the two
    disagree (a bounce inside a downtrend, or a pullback inside an
    uptrend — the weeks a binary sign would mislabel). Returns a
    dict, or None on failure (the pill then hides)."""
    try:
        df = yf.download(["^GSPC"], period="2y", interval="1wk",
                         auto_adjust=False, progress=False)["Close"]
        closes = df.iloc[:, 0].dropna().astype(float)
        closes, _dropped = drop_incomplete_week(closes)
        if len(closes) < 24:
            return None
        mid = closes.rolling(20).mean()
        close = float(closes.iloc[-1])
        m_now, m_prev = float(mid.iloc[-1]), float(mid.iloc[-4])
        above, rising = close > m_now, m_now > m_prev
        if above and rising:
            state, label = "up", "Uptrend"
        elif not above and not rising:
            state, label = "down", "Downtrend"
        else:
            state, label = "mixed", "Mixed"
        return {"state": state, "label": label,
                "basis": "S&P 500 vs 20-week middle band",
                "price_vs_mid_pct": round((close / m_now - 1) * 100, 1),
                "mid_slope_pct": round((m_now / m_prev - 1) * 100, 2),
                "as_of": str(closes.index[-1].date())}
    except Exception as e:
        errcount.note('regime')
        log(f"  regime download failed: {e}")
        return None


def fetch_margin_debt():
    """FINRA margin debt for the dashboard strip (John, 2026-12-08):
    debit balances in customers' securities margin accounts, latest
    published month, with MoM and YoY change. FINRA publishes in the
    third week of the month following the reference month, so the
    value is cached in margin_debt.json and re-fetched at most every
    3 days; on fetch failure the stale cache is returned. Returns a
    dict, or None when nothing is available (the strip element then
    hides)."""
    import json as _json
    import re as _re
    import time as _time
    import urllib.request as _urlreq
    from pathlib import Path as _Path
    cache_path = _Path(__file__).resolve().parent / "margin_debt.json"
    cached = None
    try:
        cached = _json.loads(cache_path.read_text())
        if _time.time() - cached.get("_fetched_at", 0) < 3 * 86400:
            return {k: v for k, v in cached.items()
                    if not k.startswith("_")}
    except Exception:
        errcount.note('margin_debt')
        cached = None
    try:
        req = _urlreq.Request(
            "https://www.finra.org/rules-guidance/key-topics/"
            "margin-accounts/margin-statistics",
            headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) "
                                   "AppleWebKit/537.36"})
        html = _urlreq.urlopen(req, timeout=30).read().decode(
            "utf-8", "replace")
        rows = _re.findall(
            r"<t[dh][^>]*>\s*([A-Z][a-z]{2}-\d{2})\s*</t[dh]>"
            r"\s*<t[dh][^>]*>\s*([\d,]+)\s*</t[dh]>", html)
        if len(rows) < 2:
            raise ValueError("FINRA table parse found <2 rows")
        (month, debit_m), (prev_month, prev_m) = rows[0], rows[1]
        debit_bn = int(debit_m.replace(",", "")) / 1000
        prev_bn = int(prev_m.replace(",", "")) / 1000
        yoy_pct = None
        if len(rows) >= 13:
            year_ago_bn = int(rows[12][1].replace(",", "")) / 1000
            yoy_pct = round((debit_bn / year_ago_bn - 1) * 100, 1)
        out = {"month": month, "debit_bn": round(debit_bn, 1),
               "mom_pct": round((debit_bn / prev_bn - 1) * 100, 1),
               "yoy_pct": yoy_pct,
               "prev_month": prev_month,
               "prev_debit_bn": round(prev_bn, 1)}
        cache_path.write_text(_json.dumps(
            {**out, "_fetched_at": _time.time()}, indent=1))
        return out
    except Exception as e:
        errcount.note('margin_debt')
        log(f"  margin debt fetch failed: {e}")
        if cached:
            return {k: v for k, v in cached.items()
                    if not k.startswith("_")}
        return None


def mark_new(results, out_path):
    """Flag rows whose ticker wasn't in the previous dashboard snapshot.

    Reads the existing JSON at out_path (if any) and sets is_new=True on
    rows joining the list in this refresh. A name is NEW for one refresh
    only — the next run's diff sees it in the previous file.
    """
    import json as _json
    try:
        prev = {r["ticker"] for r in _json.load(open(out_path))["stocks"]}
    except Exception:
        prev = set()
    for r in results:
        r.pop("is_new", None)
        if r["ticker"] not in prev:
            r["is_new"] = True
    return results


def fetch_day_change(tickers):
    """Latest session's % move per ticker (last daily close vs the prior one).

    Used by the dashboard's Price column and heatmap (weekly tab).
    Returns {ticker: pct}; tickers with fewer than 2 daily closes omitted.
    """
    try:
        data = yf.download(tickers, period="5d", interval="1d", auto_adjust=False,
                           progress=False, threads=True)["Close"].dropna(how="all")
    except Exception as e:
        errcount.note('day_change')
        log(f"  day-change download failed: {e}")
        return {}
    out = {}
    for t in tickers:
        try:
            s = data[t].dropna()
        except (KeyError, TypeError):
            continue
        if len(s) >= 2:
            out[t] = round((float(s.iloc[-1]) / float(s.iloc[-2]) - 1) * 100, 2)
    return out


def fetch_month_change(tickers):
    """Last closed month's % move per ticker (vs the month before it).

    Used by the dashboard's monthly tab (Price column + heatmap). The last
    monthly bar is the in-progress month, so the last closed month is
    iloc[-2] and the one before it iloc[-3].
    Returns {ticker: pct}; tickers with fewer than 3 monthly closes omitted.
    """
    try:
        data = yf.download(tickers, period="6mo", interval="1mo", auto_adjust=False,
                           progress=False, threads=True)["Close"].dropna(how="all")
    except Exception as e:
        errcount.note('month_change')
        log(f"  month-change download failed: {e}")
        return {}
    out = {}
    for t in tickers:
        try:
            s = data[t].dropna()
        except (KeyError, TypeError):
            continue
        if len(s) >= 3:
            out[t] = round((float(s.iloc[-2]) / float(s.iloc[-3]) - 1) * 100, 2)
    return out


def fetch_sparkline(tickers, bars=12, batch=100):
    """Last N weekly closes per ticker, for dashboard sparklines.

    Batch-downloads 1y of weekly bars and returns {ticker: [closes]} with
    the most recent `bars` closes (the last bar is the in-progress week's
    close so far, so the sparkline runs up to the current price). Tickers
    with fewer than 2 usable closes are omitted. Split-adjusted closes
    (auto_adjust) so old points line up with current prices.
    """
    out = {}
    for i in range(0, len(tickers), batch):
        chunk = tickers[i:i + batch]
        try:
            data = yf.download(chunk, period="1y", interval="1wk",
                               auto_adjust=True, progress=False, threads=True)
        except Exception as e:
            errcount.note('sparkline')
            log(f"  sparkline download failed: {e}")
            continue
        if data.empty:
            continue
        closes = data["Close"]
        if isinstance(closes, pd.Series):  # single ticker
            closes = closes.to_frame()
        for sym in closes.columns:
            s = closes[sym].dropna().tail(bars)
            if len(s) < 2:
                continue
            out[sym] = [round(float(x), 2) for x in s]
    return out


def weekly_bars_from_daily(sym):
    """Fallback weekly bars resampled from 2y of daily data.

    Yahoo occasionally returns a truncated weekly history for a ticker
    (SNDK returned a single weekly bar in Nov 2026); rebuilding the weeks
    from daily bars keeps that ticker in the scan instead of silently
    dropping it. Weekly bars are Monday-dated like yfinance's own.
    Returns (closes, volumes) or (None, None) on failure.
    """
    try:
        d = yf.download(sym, period="2y", interval="1d",
                        auto_adjust=False, progress=False, threads=False)
    except Exception as e:
        log(f"  daily fallback download failed for {sym}: {e}")
        return None, None
    if d.empty:
        return None, None
    c = d["Close"]
    if isinstance(c, pd.DataFrame):
        c = c.iloc[:, 0]
    v = d["Volume"]
    if isinstance(v, pd.DataFrame):
        v = v.iloc[:, 0]
    closes = c.resample("W-MON").last().dropna()
    volumes = v.resample("W-MON").sum().dropna()
    if len(closes) < BB_PERIOD + 1:
        return None, None
    return closes, volumes


def drop_incomplete_week(closes):
    """Drop the current in-progress weekly bar on Mon-Fri.

    yfinance weekly bars are dated the Monday of their week. If the last bar
    is this week's Monday and today is before Saturday, the week isn't closed.
    Returns (closes, partial_week_dropped: bool).
    """
    if closes.empty:
        return closes, False
    today = date.today()
    last_bar_date = closes.index[-1].date()
    monday_this_week = today - timedelta(days=today.weekday())
    if last_bar_date >= monday_this_week and today.weekday() < 5:
        return closes.iloc[:-1], True
    return closes, False


def scan_tickers(tickers, batch=300):
    """Scan tickers; returns list of dicts for touches and near-misses."""
    tickers = [t for t in tickers if t not in EXCLUDE_BROKEN_HISTORY]
    results = []
    for i in range(0, len(tickers), batch):
        chunk = tickers[i:i + batch]
        log(f"Downloading weekly data for {len(chunk)} tickers ({i + 1}-{i + len(chunk)} of {len(tickers)})...")
        try:
            data = cached_download(chunk, period="2y", interval="1wk")
        except Exception as e:
            errcount.note('tickers')
            log(f"  download failed: {e}")
            continue
        if data.empty:
            continue
        closes = data["Close"]
        if isinstance(closes, pd.Series):  # single ticker
            closes = closes.to_frame()
        closes, partial_dropped = drop_incomplete_week(closes)
        volumes = data["Volume"]
        if isinstance(volumes, pd.Series):  # single ticker
            volumes = volumes.to_frame()
        volumes = volumes.loc[closes.index]  # same closed bars as closes
        for sym in closes.columns:
            s = closes[sym].dropna()
            vols = volumes[sym] if sym in volumes.columns else None
            if len(s) < BB_PERIOD + 1:
                # Yahoo sometimes truncates a ticker's weekly history;
                # rebuild the weeks from daily bars instead of dropping it.
                fb_c, fb_v = weekly_bars_from_daily(sym)
                if fb_c is None:
                    continue
                fb_c, _ = drop_incomplete_week(fb_c)
                s = fb_c.dropna()
                vols = fb_v.loc[s.index] if fb_v is not None else None
                if len(s) < BB_PERIOD + 1:
                    continue
                log(f"  {sym}: weekly history truncated, rebuilt from daily bars")
            sma, lower = bollinger_lower(s)
            last = float(s.iloc[-1])
            lb = float(lower.iloc[-1])
            mid = float(sma.iloc[-1])
            if pd.isna(lb):
                continue
            if lb <= 0:
                continue  # degenerate band (extreme volatility); distance is meaningless
            dist_pct = (last - lb) / lb * 100
            if last <= lb:
                status = "touch"
            elif dist_pct <= NEAR_PCT:
                status = "near"
            else:
                continue
            rsi, rsi_prev, rsi_dir = rsi_with_direction(s)
            results.append({
                "ticker": sym,
                "status": status,
                "close": round(last, 2),
                "week_of": s.index[-1].date().isoformat(),
                "partial_week_dropped": partial_dropped,
                "mid": round(mid, 2),
                "lower": round(lb, 2),
                "dist_to_lower_pct": round(dist_pct, 1),
                "weeks_touching": touch_streak(s, lower),
                "rsi": rsi,
                "rsi_prev": rsi_prev,
                "rsi_dir": rsi_dir,
                "oversold": rsi is not None and rsi < 30,
                "vol_ratio": volume_ratio(vols) if vols is not None else None,
            })
    return results


def scan_intraweek(tickers, batch=300):
    """Intra-week early warnings.

    Compares the latest price (current partial weekly bar's close) against
    the 20-week Bollinger lower band computed from closed weeks only.
    Returns a list of touch/near dicts. On Sat/Sun there is no partial bar,
    so the result is empty.
    """
    # Weekend guard (audit 2026-12-09): on Sat/Sun there is no partial
    # bar and every chunk was discarded after download
    # (today.weekday() >= 5 below) — return empty without downloading.
    if date.today().weekday() >= 5:
        return []
    tickers = [t for t in tickers if t not in EXCLUDE_BROKEN_HISTORY]
    results = []
    today = date.today()
    monday_this_week = today - timedelta(days=today.weekday())
    for i in range(0, len(tickers), batch):
        chunk = tickers[i:i + batch]
        log(f"Downloading weekly data for {len(chunk)} tickers ({i + 1}-{i + len(chunk)} of {len(tickers)})...")
        try:
            data = cached_download(chunk, period="2y", interval="1wk")
        except Exception as e:
            errcount.note('intraweek')
            log(f"  download failed: {e}")
            continue
        if data.empty:
            continue
        closes = data["Close"]
        if isinstance(closes, pd.Series):  # single ticker
            closes = closes.to_frame()
        last_bar_date = closes.index[-1].date()
        if last_bar_date < monday_this_week or today.weekday() >= 5:
            continue  # no partial bar this week; nothing intra-week to check
        partial_close = closes.iloc[-1]
        closed = closes.iloc[:-1]
        volumes = data["Volume"]
        if isinstance(volumes, pd.Series):  # single ticker
            volumes = volumes.to_frame()
        closed_vol = volumes.iloc[:-1]  # closed weeks only; partial week's volume is incomplete
        for sym in closed.columns:
            s = closed[sym].dropna()
            latest = partial_close.get(sym)
            closed_vol_sym = closed_vol[sym]
            if len(s) < BB_PERIOD:
                # Yahoo sometimes truncates a ticker's weekly history;
                # rebuild the weeks from daily bars instead of dropping it.
                fb_c, fb_v = weekly_bars_from_daily(sym)
                if fb_c is None:
                    continue
                # last resampled bar is the in-progress week
                s = fb_c.iloc[:-1].dropna()
                latest = float(fb_c.iloc[-1])
                closed_vol_sym = fb_v.iloc[:-1] if fb_v is not None else None
                if len(s) < BB_PERIOD:
                    continue
                log(f"  {sym}: weekly history truncated, rebuilt from daily bars")
            sma, lower = bollinger_lower(s)
            lb = float(lower.iloc[-1])
            mid = float(sma.iloc[-1])
            if latest is None or pd.isna(latest):
                continue
            latest = float(latest)
            if pd.isna(lb) or lb <= 0:
                continue  # degenerate band (extreme volatility); distance is meaningless
            dist_pct = (latest - lb) / lb * 100
            if latest <= lb:
                status = "touch"
            elif dist_pct <= NEAR_PCT:
                status = "near"
            else:
                continue
            rsi, rsi_prev, rsi_dir = rsi_with_direction(s)  # closed weeks only, like the band
            results.append({
                "ticker": sym,
                "status": status,
                "latest": round(latest, 2),
                "week_of": monday_this_week.isoformat(),
                "mid": round(mid, 2),
                "lower": round(lb, 2),
                "dist_to_lower_pct": round(dist_pct, 1),
                # count the in-progress week for a developing touch
                "weeks_touching": touch_streak(s, lower) + (1 if status == "touch" else 0),
                "rsi": rsi,
                "rsi_prev": rsi_prev,
                "rsi_dir": rsi_dir,
                "oversold": rsi is not None and rsi < 30,
                "vol_ratio": volume_ratio(closed_vol_sym) if closed_vol_sym is not None else None,
            })
    return results


def fetch_fundamentals(sym):
    """Trailing P/E, forward P/E, P/S and leverage for one ticker (None-safe)."""
    try:
        info = info_cache.fetch_info(sym)
    except Exception:
        errcount.note('fundamentals')
        return sym, {}
    # info is same-day cached (info_cache, audit item 7); its
    # mostRecentQuarter is still noted on every call and is the
    # refresh signal for the statement fetch cache (a new reported
    # quarter is what makes the cached statements stale). Detection
    # delay is at most intraday — see info_cache docstring.
    fundamentals_cache.note_info(sym, info)
    tpe = info.get("trailingPE")
    fpe = info.get("forwardPE")
    # No 2-year forward P/E: Yahoo publishes no +2y consensus EPS, and
    # the old PEG-implied projection (forward_pe_2y) was display-only
    # weight that no page code ever read — dropped 2026-11-28.
    ps = info.get("priceToSalesTrailing12Months")
    sector = info.get("sector")
    name = info.get("longName") or info.get("shortName")  # full company name
    # Analyst sentiment: consensus rating (1 = strong buy, 5 = strong sell),
    # how many analysts cover it, and their average price target. Targets go
    # stale after a sharp move (analysts update slowly), so the score uses
    # only the consensus rating; the target is display context.
    beta = info.get("beta")  # 5y monthly beta vs the S&P 500; None for ETFs
    analyst_rec = info.get("recommendationKey")
    analyst_mean = info.get("recommendationMean")
    analyst_count = info.get("numberOfAnalystOpinions")
    analyst_target = info.get("targetMeanPrice")
    spf = info.get("shortPercentOfFloat")  # fraction of float sold short
    shares_short = info.get("sharesShort")
    avg_vol = info.get("averageVolume")
    dtc = None  # days to cover: how many days of average volume shorts need to exit
    if isinstance(shares_short, (int, float)) and isinstance(avg_vol, (int, float)) and avg_vol > 0:
        dtc = shares_short / avg_vol
    elif isinstance(info.get("shortRatio"), (int, float)) and info.get("shortRatio") > 0:
        dtc = info.get("shortRatio")
    dte = info.get("debtToEquity")  # yfinance reports this as a percentage
    dte = (dte / 100.0) if isinstance(dte, (int, float)) else None
    debt = info.get("totalDebt")
    cash = info.get("totalCash")
    mcap = info.get("marketCap")
    fcf = info.get("freeCashflow")  # trailing-12-month free cash flow
    rg = info.get("revenueGrowth")  # YoY revenue growth, as a fraction
    em = info.get("ebitdaMargins")  # EBITDA margin, as a fraction
    # Rule of 40: revenue growth % + EBITDA margin %. An EBITDA margin of
    # exactly 0.0 is Yahoo's placeholder for "not applicable" (banks etc.),
    # so it scores nothing rather than a misleading low number.
    rule40 = None
    if isinstance(rg, (int, float)) and isinstance(em, (int, float)) and em != 0.0:
        rule40 = round((rg + em) * 100, 1)
    # R40 driver: which leg contributes more than half of the (EBITDA)
    # Rule of 40 score — revenue growth or EBITDA margin. Only meaningful
    # when the score is positive; ties go to margin (the durable leg).
    r40_driver = None
    if isinstance(rule40, (int, float)) and rule40 > 0:
        r40_driver = "growth" if rg > em else "margin"
    # Rule of 40 (FCF variant): revenue growth % + free cash flow margin %
    # (free cash flow / total revenue). Banks report no FCF/revenue here,
    # so they score nothing naturally.
    rev_total = info.get("totalRevenue")
    rule40_fcf = None
    if (isinstance(rg, (int, float)) and isinstance(fcf, (int, float))
            and isinstance(rev_total, (int, float)) and rev_total > 0):
        rule40_fcf = round(rg * 100 + fcf / rev_total * 100, 1)
    fcf_yield = None  # free cash flow yield: FCF / market cap, as a %
    if isinstance(fcf, (int, float)) and isinstance(mcap, (int, float)) and mcap > 0:
        fcf_yield = fcf / mcap * 100
    net_debt = (debt - cash) if isinstance(debt, (int, float)) and isinstance(cash, (int, float)) else None
    high_debt = False
    if dte is not None and (dte > DEBT_EQUITY_FLAG or dte < 0):
        high_debt = True
    if net_debt is not None and mcap and net_debt > NET_DEBT_MCAP_FLAG * mcap:
        high_debt = True
    undervalued = (
        isinstance(tpe, (int, float)) and 0 < tpe < UNDERVALUED_PE
        and isinstance(fpe, (int, float)) and 0 < fpe < UNDERVALUED_FWD_PE
        and not high_debt
    )
    # Possible short squeeze: heavily shorted AND hard for shorts to exit.
    # Display-only flag for the dashboard; never a filter.
    squeeze = (
        isinstance(spf, (int, float)) and spf * 100 >= SHORT_SQUEEZE_PCT
        and isinstance(dtc, (int, float)) and dtc >= SHORT_SQUEEZE_DTC
    )
    out = {}
    if isinstance(mcap, (int, float)) and mcap > 0:
        out["market_cap"] = int(mcap)  # heatmap tile sizing
    if isinstance(tpe, (int, float)):
        out["pe"] = round(tpe, 1)
    if isinstance(fpe, (int, float)):
        out["forward_pe"] = round(fpe, 1)
    if isinstance(ps, (int, float)):
        out["ps"] = round(ps, 2)
    if isinstance(fcf_yield, (int, float)):
        out["fcf_yield"] = round(fcf_yield, 1)
    if isinstance(rg, (int, float)):
        out["revenue_growth"] = round(rg * 100, 1)
    if isinstance(rule40, (int, float)):
        out["rule40"] = rule40
    if isinstance(rule40_fcf, (int, float)):
        out["rule40_fcf"] = rule40_fcf
    if isinstance(em, (int, float)) and em != 0.0:
        out["ebitda_margin"] = round(em * 100, 1)
    if r40_driver is not None:
        out["r40_driver"] = r40_driver
    if dte is not None:
        out["debt_to_equity"] = round(dte, 2)
    if isinstance(cash, (int, float)):
        out["cash"] = cash
    if isinstance(debt, (int, float)):
        out["debt"] = debt
    if net_debt is not None:
        out["net_cash"] = -net_debt  # cash minus debt; sorts the Cash/Debt column
    if isinstance(sector, str) and sector:
        out["sector"] = sector
    if isinstance(name, str) and name:
        out["name"] = name
    if isinstance(analyst_rec, str) and analyst_rec:
        out["analyst_rec"] = analyst_rec
    if isinstance(analyst_mean, (int, float)):
        out["analyst_mean"] = round(analyst_mean, 2)
    if isinstance(analyst_count, (int, float)):
        out["analyst_count"] = int(analyst_count)
    if isinstance(analyst_target, (int, float)):
        out["analyst_target"] = round(analyst_target, 2)
    if isinstance(beta, (int, float)):
        out["beta"] = round(beta, 2)
    # Company logo (Parqet's public ticker-based logo service; Clearbit's
    # logo API is dead — DNS fails in a real browser, verified Nov 2026).
    # The dashboard shows a styled initials tile if a logo fails to load.
    out["logo"] = f"https://assets.parqet.com/logos/symbol/{sym}"
    if isinstance(spf, (int, float)):
        out["short_pct"] = round(spf * 100, 1)
    if isinstance(dtc, (int, float)):
        out["days_to_cover"] = round(dtc, 1)
    out["high_debt"] = high_debt
    out["undervalued"] = undervalued
    out["squeeze"] = squeeze
    _, insider = fetch_insider_activity(sym)  # display-only, never filters
    out.update(insider)
    return sym, out


def enrich_fundamentals(results, max_workers=10):
    """Add P/E, forward P/E, P/S, D/E and a high-debt flag to scan results."""
    if not results:
        return results
    tickers = [r["ticker"] for r in results]
    log(f"Fetching fundamentals for {len(tickers)} tickers...")
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        fund = dict(ex.map(fetch_fundamentals, tickers))
    for r in results:
        r.update(fund.get(r["ticker"], {}))
        r.setdefault("high_debt", False)
        r.setdefault("undervalued", False)
        r.setdefault("squeeze", False)
    return results


def fetch_insider_activity(sym):
    """Same-day cached wrapper (info_cache, audit item 7). Only a
    result with insider_data=True is cached — empty/failure are
    indistinguishable in the live pull, so they retry next call."""
    stash = {}

    def produce():
        _, out = _fetch_insider_activity_live(sym)
        stash["out"] = out
        return out if out.get("insider_data") else None
    cached = info_cache.cached_insider(sym, "activity", produce)
    if cached is not None:
        return sym, cached
    return sym, stash["out"]


def _fetch_insider_activity_live(sym):
    """Insider buying and selling over the last 6 months, from Yahoo's aggregate.

    Uses Ticker.insider_purchases (Yahoo's 6-month summary): shares
    purchased/sold, number of purchase/sale transactions, and net shares
    purchased (buys minus sells). Display-only: never used to filter
    stocks out. Note: the per-transaction feed under-reports purchases,
    so the aggregate is the reliable source.
    """
    out = {"insider_data": False, "insider_buying": False, "insider_selling": False,
           "insider_buy_shares_6m": 0, "insider_buy_trans_6m": 0,
           "insider_sell_shares_6m": 0, "insider_sell_trans_6m": 0,
           "insider_net_shares_6m": 0, "insider_pct_buy_6m": 0.0}
    try:
        df = yf.Ticker(sym).insider_purchases
    except Exception:
        errcount.note('insider_activity_live')
        return sym, out
    if df is None or df.empty or df.shape[1] < 2:
        return sym, out
    try:
        labels = df.iloc[:, 0].astype(str).str.strip()
        shares = pd.to_numeric(df.iloc[:, 1], errors="coerce")
        trans = pd.to_numeric(df.iloc[:, 2], errors="coerce") if df.shape[1] > 2 else shares * 0

        def get(label):
            m = labels == label
            if not m.any():
                return 0.0, 0
            i = m.idxmax()  # first matching row
            s = shares.loc[i]
            t = trans.loc[i]
            return (float(s) if pd.notna(s) else 0.0,
                    int(t) if pd.notna(t) else 0)

        buy_sh, buy_tr = get("Purchases")
        sell_sh, sell_tr = get("Sales")
        net_sh, _ = get("Net Shares Purchased (Sold)")
        pct_buy, _ = get("% Buy Shares")
        out = {
            "insider_data": True,
            "insider_buying": net_sh > 0,
            "insider_selling": net_sh < 0,
            "insider_buy_shares_6m": int(buy_sh),
            "insider_buy_trans_6m": buy_tr,
            "insider_sell_shares_6m": int(sell_sh),
            "insider_sell_trans_6m": sell_tr,
            "insider_net_shares_6m": int(net_sh),
            "insider_pct_buy_6m": round(pct_buy * 100, 1),
        }
    except Exception:
        errcount.note('insider_activity_live')
        return sym, out
    return sym, out


def fetch_insider_dollars(sym, days=90):
    """Same-day cached wrapper (info_cache, audit item 7) for the
    default 90-day window. {} (failure/empty feed) is not cached;
    the genuine-zeros dict is."""
    if days != 90:
        return _fetch_insider_dollars_live(sym, days)
    stash = {}

    def produce():
        out = _fetch_insider_dollars_live(sym, days)
        stash["out"] = out
        return out or None
    cached = info_cache.cached_insider(sym, "dollars_v2", produce)
    return cached if cached is not None else stash["out"]


def _fetch_insider_dollars_live(sym, days=90):
    """Open-market insider dollars over the last `days` days (default 90,
    ~3 months), from Yahoo's per-transaction feed (insider_transactions).

    Keys are named for the default 3-month window. Uses each transaction's
    actual reported dollar Value where present. For buy/sell rows without
    a Value, prices the shares at the close on the transaction date; rows
    with no date use the latest close. Awards, gifts and option exercises
    carry no cash value and are excluded, so these are true open-market
    cash totals — unlike the aggregate, which counts awards as purchases.

    Note: Yahoo's feed caps at 150 rows, so tickers with very high insider
    activity return only the most recent transactions and the totals are
    partial (flagged by insider_dollars_partial). Returns {} on failure.
    """
    out = {}
    try:
        tx = yf.Ticker(sym).insider_transactions
    except Exception:
        errcount.note('insider_dollars_live')
        return out
    if tx is None or tx.empty:
        return out
    cutoff = pd.Timestamp(date.today() - timedelta(days=days))
    tx = tx.copy()
    tx["d"] = pd.to_datetime(tx.get("Start Date"), errors="coerce")
    # feed is most-recent-first and capped at 150 rows: partial if the
    # oldest returned row is still inside the window
    oldest = tx["d"].min()
    partial = len(tx) >= 150 and pd.notna(oldest) and oldest >= cutoff
    recent = tx[(tx["d"] >= cutoff) | tx["d"].isna()]
    if recent.empty:
        # feed exists but nothing in the window: genuinely zero open-market
        # trades, not missing data — return zeros (never fall back to the
        # 6-month aggregate estimate)
        return {
            "insider_buy_dollars_3m": 0,
            "insider_sell_dollars_3m": 0,
            "insider_net_dollars_3m": 0,
            "insider_buy_trans_3m": 0,
            "insider_sell_trans_3m": 0,
            "insider_buy_shares_3m": 0,
            "insider_sell_shares_3m": 0,
            "insider_avg_buy_price_3m": None,
            "insider_avg_sell_price_3m": None,
            "insider_dollars_partial": bool(partial),
        }

    def kind(txt):
        s = str(txt)
        if s.startswith("Purchase"):
            return "buy"
        if s.startswith("Sale"):
            return "sell"
        return None

    closes = None

    def price_on(d):
        nonlocal closes
        if closes is None:
            try:
                h = yf.download(sym, period="1y", interval="1d",
                                auto_adjust=False, progress=False, threads=False)
                c = h["Close"]
                if isinstance(c, pd.DataFrame):
                    c = c.iloc[:, 0]
                closes = c.dropna()
            except Exception:
                closes = pd.Series(dtype=float)
        if closes.empty:
            return None
        if d is None or pd.isna(d):
            return float(closes.iloc[-1])
        try:
            ts = pd.Timestamp(d).tz_localize("America/New_York")
            v = closes.asof(ts)
            return None if pd.isna(v) else float(v)
        except Exception:
            return float(closes.iloc[-1])

    buy_d, sell_d, buy_tr, sell_tr = 0.0, 0.0, 0, 0
    buy_sh, sell_sh = 0.0, 0.0
    for _, row in recent.iterrows():
        k = kind(row.get("Text"))
        if k is None:
            continue
        shares = row.get("Shares")
        if not isinstance(shares, (int, float)) or pd.isna(shares):
            continue
        val = row.get("Value")
        if isinstance(val, (int, float)) and not pd.isna(val) and val > 0:
            dollars = float(val)
        else:
            p = price_on(row.get("d"))
            if p is None:
                continue
            dollars = float(shares) * p
        if k == "buy":
            buy_d += dollars
            buy_sh += abs(float(shares))
            buy_tr += 1
        else:
            sell_d += dollars
            sell_sh += abs(float(shares))
            sell_tr += 1
    return {
        "insider_buy_dollars_3m": round(buy_d),
        "insider_sell_dollars_3m": round(sell_d),
        "insider_net_dollars_3m": round(buy_d - sell_d),
        "insider_buy_trans_3m": buy_tr,
        "insider_sell_trans_3m": sell_tr,
        "insider_buy_shares_3m": int(round(buy_sh)),
        "insider_sell_shares_3m": int(round(sell_sh)),
        "insider_avg_buy_price_3m": (round(buy_d / buy_sh, 2)
                                      if buy_sh > 0 else None),
        "insider_avg_sell_price_3m": (round(sell_d / sell_sh, 2)
                                       if sell_sh > 0 else None),
        "insider_dollars_partial": bool(partial),
    }


def sort_by_pe(results):
    """Sort by trailing P/E ascending; stocks without a trailing P/E go last."""
    return sorted(results, key=lambda r: (r.get("pe") is None, r.get("pe") or 0))


def sort_by_pe_desc(results):
    """Sort by trailing P/E descending (most stretched first); stocks without
    a trailing P/E go last. Used by the Bollinger Tops scans."""
    return sorted(results, key=lambda r: (r.get("pe") is None, -(r.get("pe") or 0)))


def add_insider_dollars(results, max_workers=10):
    """Net insider dollar value per row, from actual reported transaction
    values over the last 3 months (see fetch_insider_dollars). Falls back
    to the current-price estimate (6-month net shares x latest price)
    when the feed is unavailable. The 3-month open-market buy/sell
    transaction counts come along, so counts match the dollars shown.
    """
    def _one(r):
        dollars = fetch_insider_dollars(r["ticker"])
        if dollars:
            r.update(dollars)
        else:
            net = r.get("insider_net_shares_6m")
            price = r.get("close") if r.get("close") is not None else r.get("latest")
            for _k in ("insider_avg_buy_price_3m",
                       "insider_buy_dollars_3m", "insider_buy_shares_3m"):
                r[_k] = None
            if isinstance(net, (int, float)) and isinstance(price, (int, float)):
                r["insider_net_dollars_3m"] = round(net * price)
        return r

    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        list(ex.map(_one, results))
    return results


def fetch_fcf_growth(sym):
    """Trailing-12-month free cash flow and its growth, from Yahoo's
    quarterly cash-flow statement ("Free Cash Flow" row, most recent
    quarters first).

    - fcf_ttm: sum of the last 4 quarters' FCF (falls back to Yahoo's
      info freeCashflow when fewer than 4 quarters are available).
    - fcf_qoq: current TTM vs the TTM ending one quarter earlier
      (quarters 2-5), in %; needs 5 quarters.
    - fcf_yoy: latest quarter's FCF vs the same quarter last year,
      in %; needs 5 quarters.
    Growth uses (new - old) / |old| so a negative base does not flip
    the sign. Returns {} when no FCF history is available (banks
    typically have no meaningful FCF row).
    """
    try:
        q = fundamentals_cache.quarterly_cashflow(sym)
        if q is None or q.empty or "Free Cash Flow" not in q.index:
            raise ValueError("no quarterly FCF row")
        s = q.loc["Free Cash Flow"].dropna()
        s = s.sort_index(ascending=False)  # most recent first
        vals = [float(v) for v in s.tolist()]
        if not vals:
            raise ValueError("no FCF values")
        out = {}
        if len(vals) >= 4:
            out["fcf_ttm"] = round(sum(vals[:4]))
        else:
            info_fcf = info_cache.fetch_info(sym).get("freeCashflow")
            if isinstance(info_fcf, (int, float)):
                out["fcf_ttm"] = round(info_fcf)
            else:
                return {}
        if len(vals) >= 5:
            prev_ttm = sum(vals[1:5])
            if prev_ttm:
                out["fcf_qoq"] = round((out["fcf_ttm"] - prev_ttm) / abs(prev_ttm) * 100, 1)
            year_ago = vals[4]
            if year_ago:
                out["fcf_yoy"] = round((vals[0] - year_ago) / abs(year_ago) * 100, 1)
        return out
    except Exception:
        errcount.note('fcf_growth')
        return {}


def add_fcf_growth(results, max_workers=10):
    """Attach fcf_ttm / fcf_qoq / fcf_yoy per row (see fetch_fcf_growth).
    Rows with no FCF history get nothing; the dashboard shows just P/S.
    """
    def _one(r):
        g = fetch_fcf_growth(r["ticker"])
        if g:
            r.update(g)
        return r

    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        list(ex.map(_one, results))
    return results


def fetch_margin_trend(sym):
    """Year-over-year change in quarterly EBITDA margin, in percentage
    points: (EBITDA / Total Revenue) for the latest reported quarter
    minus the same ratio for the same quarter last year (4 quarters
    back), from Yahoo's quarterly income statement. Positive = margin
    expanding; negative = margin contracting. Returns the change
    rounded to 1dp, or None when unavailable (no EBITDA row — banks,
    financials and ETFs report none — fewer than 5 quarters with both
    rows, or zero/missing revenue).
    """
    try:
        q = fundamentals_cache.quarterly_income(sym)
    except Exception:
        errcount.note('margin_trend')
        return None
    if q is None or q.empty:
        return None
    if "EBITDA" not in q.index or "Total Revenue" not in q.index:
        return None
    try:
        e = q.loc["EBITDA"].dropna().sort_index(ascending=False)
        r = q.loc["Total Revenue"].dropna().sort_index(ascending=False)
        common = e.index.intersection(r.index)
        if len(common) < 5:
            return None
        cols = sorted(common, reverse=True)  # most recent first
        e0, r0 = float(e[cols[0]]), float(r[cols[0]])
        e4, r4 = float(e[cols[4]]), float(r[cols[4]])
    except Exception:
        errcount.note('margin_trend')
        return None
    if r0 == 0 or r4 == 0:
        return None
    m0, m4 = e0 / r0 * 100, e4 / r4 * 100
    if m0 != m0 or m4 != m4:  # NaN guard
        return None
    return round(m0 - m4, 1)


def add_margin_trend(results, max_workers=10):
    """Attach margin_trend per row (see fetch_margin_trend): the YoY
    change in quarterly EBITDA margin, in pp, for the R40 cell's trend
    line. Rows with no margin history (banks, ETFs) get an explicit
    null so the dashboard can tell "no data" from "not computed".
    """
    def _one(r):
        r["margin_trend"] = fetch_margin_trend(r["ticker"])
        return r

    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        list(ex.map(_one, results))
    return results


def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"touches": {}}  # ticker -> first touch week_of


def save_state(state):
    save_json_atomic(STATE_FILE, state, indent=1)


def cmd_scan(args):
    tickers = build_universe(force=args.force_refresh_universe)
    results = scan_tickers(tickers)
    touches = [r for r in results if r["status"] == "touch"]
    near = [r for r in results if r["status"] == "near"]
    touches = enrich_fundamentals(touches)
    near = enrich_fundamentals(near)
    touches = sort_by_pe(touches)
    near = sort_by_pe(near)
    state = load_state()
    today = date.today().isoformat()
    new_touches = []
    for r in touches:
        if r["ticker"] not in state["touches"]:
            state["touches"][r["ticker"]] = {"first_week": r["week_of"], "first_seen": today}
            new_touches.append(r)
    # Clear tickers no longer touching
    touching = {r["ticker"] for r in touches}
    state["touches"] = {k: v for k, v in state["touches"].items() if k in touching}
    save_state(state)

    out = {
        "as_of": today,
        "universe": len(tickers),
        "touches": touches,
        "new_touches": new_touches,
        "near": near,
    }
    print(json.dumps(out, indent=1))
    log(f"Done: {len(touches)} touching lower band ({len(new_touches)} new), "
        f"{len(near)} near, out of {len(tickers)} stocks.")
    return 0


def cmd_universe(args):
    tickers = build_universe(force=args.force_refresh_universe)
    print(json.dumps({"count": len(tickers), "tickers": tickers}, indent=1))
    return 0


def load_intraweek_state():
    if INTRAWEEK_STATE_FILE.exists():
        return json.loads(INTRAWEEK_STATE_FILE.read_text())
    return {"week_of": None, "warned": {}}  # ticker -> first-seen date


def save_intraweek_state(state):
    save_json_atomic(INTRAWEEK_STATE_FILE, state, indent=1)


def cmd_intraweek(args):
    tickers = build_universe(force=args.force_refresh_universe)
    today = date.today()
    week_of = (today - timedelta(days=today.weekday())).isoformat()
    results = scan_intraweek(tickers)
    confirmed = set(load_state().get("touches", {}))
    # Skip tickers already in a confirmed touch; only new developing ones warn.
    touches = [r for r in results if r["status"] == "touch" and r["ticker"] not in confirmed]
    near = [r for r in results if r["status"] == "near" and r["ticker"] not in confirmed]
    touches = enrich_fundamentals(touches)
    near = enrich_fundamentals(near)
    touches = sort_by_pe(touches)
    near = sort_by_pe(near)
    state = load_intraweek_state()
    if state.get("week_of") != week_of:
        state = {"week_of": week_of, "warned": {}, "near_warned": {}}
    state.setdefault("warned", {})
    state.setdefault("near_warned", {})
    new_warnings = []
    for r in touches:
        if r["ticker"] not in state["warned"]:
            state["warned"][r["ticker"]] = {"first_seen": today.isoformat()}
            new_warnings.append(r)
    new_near = []
    for r in near:
        if r["ticker"] not in state["near_warned"]:
            state["near_warned"][r["ticker"]] = {"first_seen": today.isoformat()}
            new_near.append(r)
    touching = {r["ticker"] for r in touches}
    state["warned"] = {k: v for k, v in state["warned"].items() if k in touching}
    nearing = {r["ticker"] for r in near}
    state["near_warned"] = {k: v for k, v in state["near_warned"].items() if k in nearing}
    save_intraweek_state(state)

    out = {
        "as_of": today.isoformat(),
        "week_of": week_of,
        "universe": len(tickers),
        "warnings": touches,
        "new_warnings": new_warnings,
        "near": near,
        "new_near": new_near,
    }
    print(json.dumps(out, indent=1))
    log(f"Done: {len(touches)} intra-week touches ({len(new_warnings)} new warnings), "
        f"{len(near)} near ({len(new_near)} newly close), out of {len(tickers)} stocks.")
    return 0


_MONTHLY_DOWNLOAD_CACHE = {}


def _download_monthly_5y(chunk):
    """5y monthly bars for a chunk, memoized per process (audit
    2026-12-09): monthly dumps run confirmed + intramonth scans back
    to back over the same universe, which downloaded identical bars
    twice. Callers only slice the frame, never mutate it."""
    key = tuple(chunk)
    if key not in _MONTHLY_DOWNLOAD_CACHE:
        _MONTHLY_DOWNLOAD_CACHE[key] = cached_download(
            chunk, period="5y", interval="1mo")
    return _MONTHLY_DOWNLOAD_CACHE[key]


def scan_monthly(tickers, batch=300):
    """Monthly Bollinger lower-band touches on closed monthly bars.

    Uses the 20-month band (2 std dev). The current in-progress month's bar
    is dropped, so signals use only completed months.
    """
    tickers = [t for t in tickers if t not in EXCLUDE_BROKEN_HISTORY]
    results = []
    today = date.today()
    for i in range(0, len(tickers), batch):
        chunk = tickers[i:i + batch]
        log(f"Downloading monthly data for {len(chunk)} tickers ({i + 1}-{i + len(chunk)} of {len(tickers)})...")
        try:
            data = _download_monthly_5y(chunk)
        except Exception as e:
            errcount.note('monthly')
            log(f"  download failed: {e}")
            continue
        if data.empty:
            continue
        closes = data["Close"]
        if isinstance(closes, pd.Series):  # single ticker
            closes = closes.to_frame()
        volumes = data["Volume"]
        if isinstance(volumes, pd.Series):  # single ticker
            volumes = volumes.to_frame()
        if closes.index[-1].year == today.year and closes.index[-1].month == today.month:
            closes = closes.iloc[:-1]
            volumes = volumes.iloc[:-1]  # keep volumes aligned with closed months
        for sym in closes.columns:
            s = closes[sym].dropna()
            if len(s) < BB_PERIOD + 1:
                continue
            sma, lower = bollinger_lower(s)
            last = float(s.iloc[-1])
            lb = float(lower.iloc[-1])
            mid = float(sma.iloc[-1])
            if pd.isna(lb) or lb <= 0:
                continue  # degenerate band (extreme volatility); distance is meaningless
            dist_pct = (last - lb) / lb * 100
            if last <= lb:
                status = "touch"
            elif dist_pct <= NEAR_PCT:
                status = "near"
            else:
                continue
            rsi, rsi_prev, rsi_dir = rsi_with_direction(s)
            results.append({
                "ticker": sym,
                "status": status,
                "close": round(last, 2),
                "month_of": s.index[-1].date().isoformat(),
                "mid": round(mid, 2),
                "lower": round(lb, 2),
                "dist_to_lower_pct": round(dist_pct, 1),
                "months_touching": touch_streak(s, lower),
                "rsi": rsi,
                "rsi_prev": rsi_prev,
                "rsi_dir": rsi_dir,
                "oversold": rsi is not None and rsi < 30,
                "vol_ratio": volume_ratio(volumes[sym]),
            })
    return results


def scan_intramonth(tickers, batch=300):
    """Intra-month early warnings.

    Compares the latest price (current partial monthly bar's close) against
    the 20-month Bollinger lower band computed from closed months only.
    Returns a list of touch/near dicts. If the current month has no bar
    yet (e.g. run on the 1st before trading), the result is empty.
    """
    tickers = [t for t in tickers if t not in EXCLUDE_BROKEN_HISTORY]
    results = []
    today = date.today()
    month_key = today.strftime("%Y-%m")
    for i in range(0, len(tickers), batch):
        chunk = tickers[i:i + batch]
        log(f"Downloading monthly data for {len(chunk)} tickers ({i + 1}-{i + len(chunk)} of {len(tickers)})...")
        try:
            data = _download_monthly_5y(chunk)
        except Exception as e:
            errcount.note('intramonth')
            log(f"  download failed: {e}")
            continue
        if data.empty:
            continue
        closes = data["Close"]
        if isinstance(closes, pd.Series):  # single ticker
            closes = closes.to_frame()
        volumes = data["Volume"]
        if isinstance(volumes, pd.Series):  # single ticker
            volumes = volumes.to_frame()
        last = closes.index[-1]
        if not (last.year == today.year and last.month == today.month):
            continue  # no partial bar this month; nothing intra-month to check
        partial_close = closes.iloc[-1]
        closed = closes.iloc[:-1]
        closed_vol = volumes.iloc[:-1]  # closed months only; partial month's volume is incomplete
        for sym in closed.columns:
            s = closed[sym].dropna()
            if len(s) < BB_PERIOD:
                continue
            sma, lower = bollinger_lower(s)
            lb = float(lower.iloc[-1])
            mid = float(sma.iloc[-1])
            latest = partial_close.get(sym)
            if latest is None or pd.isna(latest):
                continue
            latest = float(latest)
            if pd.isna(lb) or lb <= 0:
                continue  # degenerate band (extreme volatility); distance is meaningless
            dist_pct = (latest - lb) / lb * 100
            if latest <= lb:
                status = "touch"
            elif dist_pct <= NEAR_PCT:
                status = "near"
            else:
                continue
            rsi, rsi_prev, rsi_dir = rsi_with_direction(s)  # closed months only, like the band
            results.append({
                "ticker": sym,
                "status": status,
                "latest": round(latest, 2),
                "month_of": month_key,
                "mid": round(mid, 2),
                "lower": round(lb, 2),
                "dist_to_lower_pct": round(dist_pct, 1),
                # count the in-progress month for a developing touch
                "months_touching": touch_streak(s, lower) + (1 if status == "touch" else 0),
                "rsi": rsi,
                "rsi_prev": rsi_prev,
                "rsi_dir": rsi_dir,
                "oversold": rsi is not None and rsi < 30,
                "vol_ratio": volume_ratio(closed_vol[sym]),
            })
    return results


def load_monthly_state():
    if MONTHLY_STATE_FILE.exists():
        return json.loads(MONTHLY_STATE_FILE.read_text())
    return {"touches": {}}  # ticker -> first touch month


def save_monthly_state(state):
    save_json_atomic(MONTHLY_STATE_FILE, state, indent=1)


def cmd_monthly(args):
    tickers = build_universe(force=args.force_refresh_universe)
    results = scan_monthly(tickers)
    touches = [r for r in results if r["status"] == "touch"]
    near = [r for r in results if r["status"] == "near"]
    touches = enrich_fundamentals(touches)
    near = enrich_fundamentals(near)
    touches = sort_by_pe(touches)
    near = sort_by_pe(near)
    state = load_monthly_state()
    today = date.today().isoformat()
    new_touches = []
    for r in touches:
        if r["ticker"] not in state["touches"]:
            state["touches"][r["ticker"]] = {"first_month": r["month_of"], "first_seen": today}
            new_touches.append(r)
    touching = {r["ticker"] for r in touches}
    state["touches"] = {k: v for k, v in state["touches"].items() if k in touching}
    save_monthly_state(state)

    out = {
        "as_of": today,
        "universe": len(tickers),
        "touches": touches,
        "new_touches": new_touches,
        "near": near,
    }
    print(json.dumps(out, indent=1))
    log(f"Done: {len(touches)} touching monthly lower band ({len(new_touches)} new), "
        f"{len(near)} near, out of {len(tickers)} stocks.")
    return 0


def load_intramonth_state():
    if INTRAMONTH_STATE_FILE.exists():
        return json.loads(INTRAMONTH_STATE_FILE.read_text())
    return {"month": None, "warned": {}, "near_warned": {}}


def save_intramonth_state(state):
    save_json_atomic(INTRAMONTH_STATE_FILE, state, indent=1)


def cmd_intramonth(args):
    tickers = build_universe(force=args.force_refresh_universe)
    today = date.today()
    month_key = today.strftime("%Y-%m")
    results = scan_intramonth(tickers)
    confirmed = set(load_monthly_state().get("touches", {}))
    # Skip tickers already in a confirmed monthly touch; only new developing ones warn.
    touches = [r for r in results if r["status"] == "touch" and r["ticker"] not in confirmed]
    near = [r for r in results if r["status"] == "near" and r["ticker"] not in confirmed]
    touches = enrich_fundamentals(touches)
    near = enrich_fundamentals(near)
    touches = sort_by_pe(touches)
    near = sort_by_pe(near)
    state = load_intramonth_state()
    if state.get("month") != month_key:
        state = {"month": month_key, "warned": {}, "near_warned": {}}
    state.setdefault("warned", {})
    state.setdefault("near_warned", {})
    new_warnings = []
    for r in touches:
        if r["ticker"] not in state["warned"]:
            state["warned"][r["ticker"]] = {"first_seen": today.isoformat()}
            new_warnings.append(r)
    new_near = []
    for r in near:
        if r["ticker"] not in state["near_warned"]:
            state["near_warned"][r["ticker"]] = {"first_seen": today.isoformat()}
            new_near.append(r)
    touching = {r["ticker"] for r in touches}
    state["warned"] = {k: v for k, v in state["warned"].items() if k in touching}
    nearing = {r["ticker"] for r in near}
    state["near_warned"] = {k: v for k, v in state["near_warned"].items() if k in nearing}
    save_intramonth_state(state)

    out = {
        "as_of": today.isoformat(),
        "month": month_key,
        "universe": len(tickers),
        "warnings": touches,
        "new_warnings": new_warnings,
        "near": near,
        "new_near": new_near,
    }
    print(json.dumps(out, indent=1))
    log(f"Done: {len(touches)} intra-month touches ({len(new_warnings)} new warnings), "
        f"{len(near)} near ({len(new_near)} newly close), out of {len(tickers)} stocks.")
    return 0


def load_watchlist():
    """Tickers on the separate watchlist (watchlist.json), not index constituents."""
    if WATCHLIST_FILE.exists():
        data = json.loads(WATCHLIST_FILE.read_text())
        return data.get("tickers", []) if isinstance(data, dict) else data
    return []


def load_watchlist_state():
    if WATCHLIST_STATE_FILE.exists():
        return json.loads(WATCHLIST_STATE_FILE.read_text())
    return {"touches": {}, "week_of": None, "warned": {}, "near_warned": {}}


def save_watchlist_state(state):
    save_json_atomic(WATCHLIST_STATE_FILE, state, indent=1)


def cmd_watchlist(args):
    """Weekly Bollinger monitoring for the separate watchlist (watchlist.json).

    Mode weekly: confirmed touches on closed weekly bars (Saturday check).
    Mode intraweek: developing touches / near-band warnings vs the band from
    closed weeks (Wed/Fri checks). Same trimmed enrichment as the main
    monitor; state in watchlist_state.json so only new touches/warnings
    are reported.
    """
    tickers = load_watchlist()
    if not tickers:
        print(json.dumps({"tickers": [], "note": "watchlist is empty"}))
        return 0
    today = date.today()
    state = load_watchlist_state()
    state.setdefault("touches", {})
    state.setdefault("warned", {})
    state.setdefault("near_warned", {})
    if args.mode == "weekly":
        results = scan_tickers(tickers)
        touches = [r for r in results if r["status"] == "touch"]
        near = [r for r in results if r["status"] == "near"]
        touches = enrich_fundamentals(touches)
        near = enrich_fundamentals(near)
        touches = sort_by_pe(touches)
        near = sort_by_pe(near)
        new_touches = []
        for r in touches:
            if r["ticker"] not in state["touches"]:
                state["touches"][r["ticker"]] = {"first_seen": today.isoformat()}
                new_touches.append(r)
        touching = {r["ticker"] for r in touches}
        state["touches"] = {k: v for k, v in state["touches"].items() if k in touching}
        save_watchlist_state(state)
        out = {
            "as_of": today.isoformat(),
            "mode": "weekly",
            "universe": len(tickers),
            "touches": touches,
            "new_touches": new_touches,
            "near": near,
        }
        print(json.dumps(out, indent=1))
        log(f"Done: {len(touches)} watchlist touches ({len(new_touches)} new), "
            f"{len(near)} near, out of {len(tickers)} stocks.")
        return 0
    # intraweek mode
    week_of = (today - timedelta(days=today.weekday())).isoformat()
    results = scan_intraweek(tickers)
    confirmed = set(state.get("touches", {}))
    touches = [r for r in results if r["status"] == "touch" and r["ticker"] not in confirmed]
    near = [r for r in results if r["status"] == "near" and r["ticker"] not in confirmed]
    touches = enrich_fundamentals(touches)
    near = enrich_fundamentals(near)
    touches = sort_by_pe(touches)
    near = sort_by_pe(near)
    if state.get("week_of") != week_of:
        state["week_of"] = week_of
        state["warned"] = {}
        state["near_warned"] = {}
    new_warnings = []
    for r in touches:
        if r["ticker"] not in state["warned"]:
            state["warned"][r["ticker"]] = {"first_seen": today.isoformat()}
            new_warnings.append(r)
    new_near = []
    for r in near:
        if r["ticker"] not in state["near_warned"]:
            state["near_warned"][r["ticker"]] = {"first_seen": today.isoformat()}
            new_near.append(r)
    touching = {r["ticker"] for r in touches}
    state["warned"] = {k: v for k, v in state["warned"].items() if k in touching}
    nearing = {r["ticker"] for r in near}
    state["near_warned"] = {k: v for k, v in state["near_warned"].items() if k in nearing}
    save_watchlist_state(state)
    out = {
        "as_of": today.isoformat(),
        "mode": "intraweek",
        "week_of": week_of,
        "universe": len(tickers),
        "warnings": touches,
        "new_warnings": new_warnings,
        "near": near,
        "new_near": new_near,
    }
    print(json.dumps(out, indent=1))
    log(f"Done: {len(touches)} watchlist intra-week touches ({len(new_warnings)} new warnings), "
        f"{len(near)} near ({len(new_near)} newly close), out of {len(tickers)} stocks.")
    return 0


def cmd_screaming(args):
    """Screaming buys for the morning briefing (read-only, no state writes).

    Stocks on the weekly Bollinger list (touching the lower band or within
    2% above it) that are BOTH undervalued (trailing P/E < 12, forward
    P/E < 15, no high-debt flag) and oversold (14-week Wilder's RSI < 30).
    Each result also carries free cash flow yield, revenue growth (YoY),
    the volume ratio (last closed week's volume vs its 20-week average),
    and recent insider buying and selling (last 6 months) for context;
    none of these filters stocks out.
    Uses the latest price on weekdays (intra-week) and the last closed
    week on weekends. Never reads or writes alert state, so the daily
    briefing can run it without consuming Wed/Fri/Sat alerts.
    """
    tickers = build_universe(force=args.force_refresh_universe)
    closed = scan_tickers(tickers)
    intra = scan_intraweek(tickers)
    merged = {r["ticker"]: r for r in closed}
    for r in intra:  # fresher price/status wins on weekdays
        merged[r["ticker"]] = r
    results = enrich_fundamentals(sort_by_pe(list(merged.values())))
    for r in results:
        r["price"] = r.get("latest", r.get("close"))
    screaming = [r for r in results if r.get("undervalued") and r.get("oversold")]
    out = {
        "as_of": date.today().isoformat(),
        "universe": len(tickers),
        "screaming": screaming,
    }
    print(json.dumps(out, indent=1))
    log(f"Done: {len(screaming)} screaming buys out of {len(tickers)} stocks.")
    return 0


def cmd_screaming_monthly(args):
    """Monthly screaming buys for the morning briefing (read-only, no state writes).

    Stocks on the monthly Bollinger list (touching the 20-month lower band
    or within 2% above it) that are BOTH undervalued (trailing P/E < 12,
    forward P/E < 15, no high-debt flag) and oversold (14-month Wilder's
    RSI < 30). Each result also carries free cash flow yield, revenue
    growth (YoY), the volume ratio (last closed month's volume vs its
    20-month average), and recent insider buying and selling (last 6
    months) for context; none of these filters stocks out.
    Uses only closed monthly bars. Never reads or writes alert state, so
    the daily briefing can run it without consuming the monthly check.
    """
    tickers = build_universe(force=args.force_refresh_universe)
    results = scan_monthly(tickers)
    results = enrich_fundamentals(sort_by_pe(results))
    for r in results:
        r["price"] = r.get("close")
    screaming = [r for r in results if r.get("undervalued") and r.get("oversold")]
    out = {
        "as_of": date.today().isoformat(),
        "universe": len(tickers),
        "screaming": screaming,
    }
    print(json.dumps(out, indent=1))
    log(f"Done: {len(screaming)} monthly screaming buys out of {len(tickers)} stocks.")
    return 0


def cmd_tickers(args):
    results = scan_tickers(args.symbols)
    print(json.dumps(results, indent=1))
    return 0


# ---------------------------------------------------------------------------
# Bollinger Tops: the mirror of the lower-band scan. Same universe, same
# 20-period / 2-std-dev bands, but the UPPER band: a touch means the price
# closed at or above the upper band, near means within 2% below it. The
# point is overvaluation, not value: the overvalued flag (trailing P/E
# above its own 15y median with forward P/E above 20) and the overbought
# flag (14-bar RSI above 70) are the mirrors of undervalued / oversold.
# Tops scans keep their own alert state (*_tops.json) and never touch the
# bottoms state files.
# ---------------------------------------------------------------------------

def scan_tickers_tops(tickers, batch=300):
    """Confirmed weekly upper-band touches on closed weekly bars."""
    tickers = [t for t in tickers if t not in EXCLUDE_BROKEN_HISTORY]
    results = []
    for i in range(0, len(tickers), batch):
        chunk = tickers[i:i + batch]
        log(f"Downloading weekly data for {len(chunk)} tickers ({i + 1}-{i + len(chunk)} of {len(tickers)})...")
        try:
            data = cached_download(chunk, period="2y", interval="1wk")
        except Exception as e:
            errcount.note('tickers_tops')
            log(f"  download failed: {e}")
            continue
        if data.empty:
            continue
        closes = data["Close"]
        if isinstance(closes, pd.Series):  # single ticker
            closes = closes.to_frame()
        closes, partial_dropped = drop_incomplete_week(closes)
        volumes = data["Volume"]
        if isinstance(volumes, pd.Series):  # single ticker
            volumes = volumes.to_frame()
        volumes = volumes.loc[closes.index]  # same closed bars as closes
        for sym in closes.columns:
            s = closes[sym].dropna()
            vols = volumes[sym] if sym in volumes.columns else None
            if len(s) < BB_PERIOD + 1:
                fb_c, fb_v = weekly_bars_from_daily(sym)
                if fb_c is None:
                    continue
                fb_c, _ = drop_incomplete_week(fb_c)
                s = fb_c.dropna()
                vols = fb_v.loc[s.index] if fb_v is not None else None
                if len(s) < BB_PERIOD + 1:
                    continue
                log(f"  {sym}: weekly history truncated, rebuilt from daily bars")
            sma, upper = bollinger_upper(s)
            last = float(s.iloc[-1])
            ub = float(upper.iloc[-1])
            mid = float(sma.iloc[-1])
            if pd.isna(ub) or ub <= 0:
                continue  # degenerate band; distance is meaningless
            dist_pct = (last - ub) / ub * 100
            if last >= ub:
                status = "touch"
            elif dist_pct >= -NEAR_PCT:
                status = "near"
            else:
                continue
            rsi, rsi_prev, rsi_dir = rsi_with_direction(s)
            results.append({
                "ticker": sym,
                "status": status,
                "close": round(last, 2),
                "week_of": s.index[-1].date().isoformat(),
                "partial_week_dropped": partial_dropped,
                "mid": round(mid, 2),
                "upper": round(ub, 2),
                "dist_to_upper_pct": round(dist_pct, 1),
                "weeks_touching": touch_streak_upper(s, upper),
                "rsi": rsi,
                "rsi_prev": rsi_prev,
                "rsi_dir": rsi_dir,
                "overbought": rsi is not None and rsi > 70,
                "vol_ratio": volume_ratio(vols) if vols is not None else None,
            })
    return results


def scan_intraweek_tops(tickers, batch=300):
    """Intra-week early warnings for the upper band.

    Compares the latest price (current partial weekly bar's close) against
    the 20-week Bollinger upper band computed from closed weeks only.
    On Sat/Sun there is no partial bar, so the result is empty.
    """
    # Weekend guard (audit 2026-12-09): on Sat/Sun there is no partial
    # bar and every chunk was discarded after download
    # (today.weekday() >= 5 below) — return empty without downloading.
    if date.today().weekday() >= 5:
        return []
    tickers = [t for t in tickers if t not in EXCLUDE_BROKEN_HISTORY]
    results = []
    today = date.today()
    monday_this_week = today - timedelta(days=today.weekday())
    for i in range(0, len(tickers), batch):
        chunk = tickers[i:i + batch]
        log(f"Downloading weekly data for {len(chunk)} tickers ({i + 1}-{i + len(chunk)} of {len(tickers)})...")
        try:
            data = cached_download(chunk, period="2y", interval="1wk")
        except Exception as e:
            errcount.note('intraweek_tops')
            log(f"  download failed: {e}")
            continue
        if data.empty:
            continue
        closes = data["Close"]
        if isinstance(closes, pd.Series):  # single ticker
            closes = closes.to_frame()
        last_bar_date = closes.index[-1].date()
        if last_bar_date < monday_this_week or today.weekday() >= 5:
            continue  # no partial bar this week; nothing intra-week to check
        partial_close = closes.iloc[-1]
        closed = closes.iloc[:-1]
        volumes = data["Volume"]
        if isinstance(volumes, pd.Series):  # single ticker
            volumes = volumes.to_frame()
        closed_vol = volumes.iloc[:-1]  # closed weeks only; partial week's volume is incomplete
        for sym in closed.columns:
            s = closed[sym].dropna()
            latest = partial_close.get(sym)
            closed_vol_sym = closed_vol[sym]
            if len(s) < BB_PERIOD:
                fb_c, fb_v = weekly_bars_from_daily(sym)
                if fb_c is None:
                    continue
                # last resampled bar is the in-progress week
                s = fb_c.iloc[:-1].dropna()
                latest = float(fb_c.iloc[-1])
                closed_vol_sym = fb_v.iloc[:-1] if fb_v is not None else None
                if len(s) < BB_PERIOD:
                    continue
                log(f"  {sym}: weekly history truncated, rebuilt from daily bars")
            sma, upper = bollinger_upper(s)
            ub = float(upper.iloc[-1])
            mid = float(sma.iloc[-1])
            if latest is None or pd.isna(latest):
                continue
            latest = float(latest)
            if pd.isna(ub) or ub <= 0:
                continue  # degenerate band; distance is meaningless
            dist_pct = (latest - ub) / ub * 100
            if latest >= ub:
                status = "touch"
            elif dist_pct >= -NEAR_PCT:
                status = "near"
            else:
                continue
            rsi, rsi_prev, rsi_dir = rsi_with_direction(s)  # closed weeks only, like the band
            results.append({
                "ticker": sym,
                "status": status,
                "latest": round(latest, 2),
                "week_of": monday_this_week.isoformat(),
                "mid": round(mid, 2),
                "upper": round(ub, 2),
                "dist_to_upper_pct": round(dist_pct, 1),
                # count the in-progress week for a developing touch
                "weeks_touching": touch_streak_upper(s, upper) + (1 if status == "touch" else 0),
                "rsi": rsi,
                "rsi_prev": rsi_prev,
                "rsi_dir": rsi_dir,
                "overbought": rsi is not None and rsi > 70,
                "vol_ratio": volume_ratio(closed_vol_sym) if closed_vol_sym is not None else None,
            })
    return results


def scan_monthly_tops(tickers, batch=300):
    """Monthly Bollinger upper-band touches on closed monthly bars.

    Uses the 20-month band (2 std dev). The current in-progress month's bar
    is dropped, so signals use only completed months.
    """
    tickers = [t for t in tickers if t not in EXCLUDE_BROKEN_HISTORY]
    results = []
    today = date.today()
    for i in range(0, len(tickers), batch):
        chunk = tickers[i:i + batch]
        log(f"Downloading monthly data for {len(chunk)} tickers ({i + 1}-{i + len(chunk)} of {len(tickers)})...")
        try:
            data = _download_monthly_5y(chunk)
        except Exception as e:
            errcount.note('monthly_tops')
            log(f"  download failed: {e}")
            continue
        if data.empty:
            continue
        closes = data["Close"]
        if isinstance(closes, pd.Series):  # single ticker
            closes = closes.to_frame()
        volumes = data["Volume"]
        if isinstance(volumes, pd.Series):  # single ticker
            volumes = volumes.to_frame()
        if closes.index[-1].year == today.year and closes.index[-1].month == today.month:
            closes = closes.iloc[:-1]
            volumes = volumes.iloc[:-1]  # keep volumes aligned with closed months
        for sym in closes.columns:
            s = closes[sym].dropna()
            if len(s) < BB_PERIOD + 1:
                continue
            sma, upper = bollinger_upper(s)
            last = float(s.iloc[-1])
            ub = float(upper.iloc[-1])
            mid = float(sma.iloc[-1])
            if pd.isna(ub) or ub <= 0:
                continue  # degenerate band; distance is meaningless
            dist_pct = (last - ub) / ub * 100
            if last >= ub:
                status = "touch"
            elif dist_pct >= -NEAR_PCT:
                status = "near"
            else:
                continue
            rsi, rsi_prev, rsi_dir = rsi_with_direction(s)
            results.append({
                "ticker": sym,
                "status": status,
                "close": round(last, 2),
                "month_of": s.index[-1].date().isoformat(),
                "mid": round(mid, 2),
                "upper": round(ub, 2),
                "dist_to_upper_pct": round(dist_pct, 1),
                "months_touching": touch_streak_upper(s, upper),
                "rsi": rsi,
                "rsi_prev": rsi_prev,
                "rsi_dir": rsi_dir,
                "overbought": rsi is not None and rsi > 70,
                "vol_ratio": volume_ratio(volumes[sym]),
            })
    return results


def scan_intramonth_tops(tickers, batch=300):
    """Intra-month early warnings for the upper band.

    Compares the latest price (current partial monthly bar's close) against
    the 20-month Bollinger upper band computed from closed months only.
    If the current month has no bar yet (e.g. run on the 1st before
    trading), the result is empty.
    """
    tickers = [t for t in tickers if t not in EXCLUDE_BROKEN_HISTORY]
    results = []
    today = date.today()
    month_key = today.strftime("%Y-%m")
    for i in range(0, len(tickers), batch):
        chunk = tickers[i:i + batch]
        log(f"Downloading monthly data for {len(chunk)} tickers ({i + 1}-{i + len(chunk)} of {len(tickers)})...")
        try:
            data = _download_monthly_5y(chunk)
        except Exception as e:
            errcount.note('intramonth_tops')
            log(f"  download failed: {e}")
            continue
        if data.empty:
            continue
        closes = data["Close"]
        if isinstance(closes, pd.Series):  # single ticker
            closes = closes.to_frame()
        volumes = data["Volume"]
        if isinstance(volumes, pd.Series):  # single ticker
            volumes = volumes.to_frame()
        last = closes.index[-1]
        if not (last.year == today.year and last.month == today.month):
            continue  # no partial bar this month; nothing intra-month to check
        partial_close = closes.iloc[-1]
        closed = closes.iloc[:-1]
        closed_vol = volumes.iloc[:-1]  # closed months only; partial month's volume is incomplete
        for sym in closed.columns:
            s = closed[sym].dropna()
            if len(s) < BB_PERIOD:
                continue
            sma, upper = bollinger_upper(s)
            ub = float(upper.iloc[-1])
            mid = float(sma.iloc[-1])
            latest = partial_close.get(sym)
            if latest is None or pd.isna(latest):
                continue
            latest = float(latest)
            if pd.isna(ub) or ub <= 0:
                continue  # degenerate band; distance is meaningless
            dist_pct = (latest - ub) / ub * 100
            if latest >= ub:
                status = "touch"
            elif dist_pct >= -NEAR_PCT:
                status = "near"
            else:
                continue
            rsi, rsi_prev, rsi_dir = rsi_with_direction(s)  # closed months only, like the band
            results.append({
                "ticker": sym,
                "status": status,
                "latest": round(latest, 2),
                "month_of": month_key,
                "mid": round(mid, 2),
                "upper": round(ub, 2),
                "dist_to_upper_pct": round(dist_pct, 1),
                # count the in-progress month for a developing touch
                "months_touching": touch_streak_upper(s, upper) + (1 if status == "touch" else 0),
                "rsi": rsi,
                "rsi_prev": rsi_prev,
                "rsi_dir": rsi_dir,
                "overbought": rsi is not None and rsi > 70,
                "vol_ratio": volume_ratio(closed_vol[sym]),
            })
    return results


def _add_overvalued_flags(results):
    """Attach the overvalued / near-screaming-sell / screaming-sell flags.

    Needs the P/E medians, so it runs pe_history.add_pe_history first
    (30-day cache; cheap after the first run), then score_list's
    add_overvalued. Imported lazily: neither module is needed by the
    bottoms scans.
    """
    import pe_history
    import score_list
    pe_history.add_pe_history(results)
    score_list.add_overvalued(results)
    return results


def load_state_tops():
    if STATE_TOPS_FILE.exists():
        return json.loads(STATE_TOPS_FILE.read_text())
    return {"touches": {}}  # ticker -> first touch week_of


def save_state_tops(state):
    save_json_atomic(STATE_TOPS_FILE, state, indent=1)


def cmd_scan_tops(args):
    tickers = build_universe(force=args.force_refresh_universe)
    results = scan_tickers_tops(tickers)
    touches = [r for r in results if r["status"] == "touch"]
    near = [r for r in results if r["status"] == "near"]
    touches = _add_overvalued_flags(enrich_fundamentals(touches))
    near = _add_overvalued_flags(enrich_fundamentals(near))
    touches = sort_by_pe_desc(touches)
    near = sort_by_pe_desc(near)
    state = load_state_tops()
    today = date.today().isoformat()
    new_touches = []
    for r in touches:
        if r["ticker"] not in state["touches"]:
            state["touches"][r["ticker"]] = {"first_week": r["week_of"], "first_seen": today}
            new_touches.append(r)
    # Clear tickers no longer touching
    touching = {r["ticker"] for r in touches}
    state["touches"] = {k: v for k, v in state["touches"].items() if k in touching}
    save_state_tops(state)

    out = {
        "as_of": today,
        "universe": len(tickers),
        "touches": touches,
        "new_touches": new_touches,
        "near": near,
    }
    print(json.dumps(out, indent=1))
    log(f"Done: {len(touches)} touching upper band ({len(new_touches)} new), "
        f"{len(near)} near, out of {len(tickers)} stocks.")
    return 0


def load_intraweek_state_tops():
    if INTRAWEEK_STATE_TOPS_FILE.exists():
        return json.loads(INTRAWEEK_STATE_TOPS_FILE.read_text())
    return {"week_of": None, "warned": {}}  # ticker -> first-seen date


def save_intraweek_state_tops(state):
    save_json_atomic(INTRAWEEK_STATE_TOPS_FILE, state, indent=1)


def cmd_intraweek_tops(args):
    tickers = build_universe(force=args.force_refresh_universe)
    today = date.today()
    week_of = (today - timedelta(days=today.weekday())).isoformat()
    results = scan_intraweek_tops(tickers)
    confirmed = set(load_state_tops().get("touches", {}))
    # Skip tickers already in a confirmed touch; only new developing ones warn.
    touches = [r for r in results if r["status"] == "touch" and r["ticker"] not in confirmed]
    near = [r for r in results if r["status"] == "near" and r["ticker"] not in confirmed]
    touches = _add_overvalued_flags(enrich_fundamentals(touches))
    near = _add_overvalued_flags(enrich_fundamentals(near))
    touches = sort_by_pe_desc(touches)
    near = sort_by_pe_desc(near)
    state = load_intraweek_state_tops()
    if state.get("week_of") != week_of:
        state = {"week_of": week_of, "warned": {}, "near_warned": {}}
    state.setdefault("warned", {})
    state.setdefault("near_warned", {})
    new_warnings = []
    for r in touches:
        if r["ticker"] not in state["warned"]:
            state["warned"][r["ticker"]] = {"first_seen": today.isoformat()}
            new_warnings.append(r)
    new_near = []
    for r in near:
        if r["ticker"] not in state["near_warned"]:
            state["near_warned"][r["ticker"]] = {"first_seen": today.isoformat()}
            new_near.append(r)
    touching = {r["ticker"] for r in touches}
    state["warned"] = {k: v for k, v in state["warned"].items() if k in touching}
    nearing = {r["ticker"] for r in near}
    state["near_warned"] = {k: v for k, v in state["near_warned"].items() if k in nearing}
    save_intraweek_state_tops(state)

    out = {
        "as_of": today.isoformat(),
        "week_of": week_of,
        "universe": len(tickers),
        "warnings": touches,
        "new_warnings": new_warnings,
        "near": near,
        "new_near": new_near,
    }
    print(json.dumps(out, indent=1))
    log(f"Done: {len(touches)} intra-week upper touches ({len(new_warnings)} new warnings), "
        f"{len(near)} near ({len(new_near)} newly close), out of {len(tickers)} stocks.")
    return 0


def load_monthly_state_tops():
    if MONTHLY_STATE_TOPS_FILE.exists():
        return json.loads(MONTHLY_STATE_TOPS_FILE.read_text())
    return {"touches": {}}  # ticker -> first touch month


def save_monthly_state_tops(state):
    save_json_atomic(MONTHLY_STATE_TOPS_FILE, state, indent=1)


def cmd_monthly_tops(args):
    tickers = build_universe(force=args.force_refresh_universe)
    results = scan_monthly_tops(tickers)
    touches = [r for r in results if r["status"] == "touch"]
    near = [r for r in results if r["status"] == "near"]
    touches = _add_overvalued_flags(enrich_fundamentals(touches))
    near = _add_overvalued_flags(enrich_fundamentals(near))
    touches = sort_by_pe_desc(touches)
    near = sort_by_pe_desc(near)
    state = load_monthly_state_tops()
    today = date.today().isoformat()
    new_touches = []
    for r in touches:
        if r["ticker"] not in state["touches"]:
            state["touches"][r["ticker"]] = {"first_month": r["month_of"], "first_seen": today}
            new_touches.append(r)
    touching = {r["ticker"] for r in touches}
    state["touches"] = {k: v for k, v in state["touches"].items() if k in touching}
    save_monthly_state_tops(state)

    out = {
        "as_of": today,
        "universe": len(tickers),
        "touches": touches,
        "new_touches": new_touches,
        "near": near,
    }
    print(json.dumps(out, indent=1))
    log(f"Done: {len(touches)} touching monthly upper band ({len(new_touches)} new), "
        f"{len(near)} near, out of {len(tickers)} stocks.")
    return 0


def load_intramonth_state_tops():
    if INTRAMONTH_STATE_TOPS_FILE.exists():
        return json.loads(INTRAMONTH_STATE_TOPS_FILE.read_text())
    return {"month": None, "warned": {}, "near_warned": {}}


def save_intramonth_state_tops(state):
    save_json_atomic(INTRAMONTH_STATE_TOPS_FILE, state, indent=1)


def cmd_intramonth_tops(args):
    tickers = build_universe(force=args.force_refresh_universe)
    today = date.today()
    month_key = today.strftime("%Y-%m")
    results = scan_intramonth_tops(tickers)
    confirmed = set(load_monthly_state_tops().get("touches", {}))
    # Skip tickers already in a confirmed monthly touch; only new developing ones warn.
    touches = [r for r in results if r["status"] == "touch" and r["ticker"] not in confirmed]
    near = [r for r in results if r["status"] == "near" and r["ticker"] not in confirmed]
    touches = _add_overvalued_flags(enrich_fundamentals(touches))
    near = _add_overvalued_flags(enrich_fundamentals(near))
    touches = sort_by_pe_desc(touches)
    near = sort_by_pe_desc(near)
    state = load_intramonth_state_tops()
    if state.get("month") != month_key:
        state = {"month": month_key, "warned": {}, "near_warned": {}}
    state.setdefault("warned", {})
    state.setdefault("near_warned", {})
    new_warnings = []
    for r in touches:
        if r["ticker"] not in state["warned"]:
            state["warned"][r["ticker"]] = {"first_seen": today.isoformat()}
            new_warnings.append(r)
    new_near = []
    for r in near:
        if r["ticker"] not in state["near_warned"]:
            state["near_warned"][r["ticker"]] = {"first_seen": today.isoformat()}
            new_near.append(r)
    touching = {r["ticker"] for r in touches}
    state["warned"] = {k: v for k, v in state["warned"].items() if k in touching}
    nearing = {r["ticker"] for r in near}
    state["near_warned"] = {k: v for k, v in state["near_warned"].items() if k in nearing}
    save_intramonth_state_tops(state)

    out = {
        "as_of": today.isoformat(),
        "month": month_key,
        "universe": len(tickers),
        "warnings": touches,
        "new_warnings": new_warnings,
        "near": near,
        "new_near": new_near,
    }
    print(json.dumps(out, indent=1))
    log(f"Done: {len(touches)} intra-month upper touches ({len(new_warnings)} new warnings), "
        f"{len(near)} near ({len(new_near)} newly close), out of {len(tickers)} stocks.")
    return 0


def cmd_screaming_tops(args):
    """Screaming sells for the morning briefing (read-only, no state writes).

    Stocks on the weekly Bollinger Tops list (touching the upper band or
    within 2% below it) that are BOTH overvalued (trailing P/E above its
    own 15y median, 10y fallback, AND forward P/E above 20) and overbought
    (14-week Wilder's RSI above 70). The mirror of screaming buys.
    Uses the latest price on weekdays (intra-week) and the last closed
    week on weekends. Never reads or writes alert state.
    """
    tickers = build_universe(force=args.force_refresh_universe)
    closed = scan_tickers_tops(tickers)
    intra = scan_intraweek_tops(tickers)
    merged = {r["ticker"]: r for r in closed}
    for r in intra:  # fresher price/status wins on weekdays
        merged[r["ticker"]] = r
    results = _add_overvalued_flags(enrich_fundamentals(sort_by_pe_desc(list(merged.values()))))
    for r in results:
        r["price"] = r.get("latest", r.get("close"))
    screaming = [r for r in results if r.get("overvalued") and r.get("overbought")]
    out = {
        "as_of": date.today().isoformat(),
        "universe": len(tickers),
        "screaming_sells": screaming,
    }
    print(json.dumps(out, indent=1))
    log(f"Done: {len(screaming)} screaming sells out of {len(tickers)} stocks.")
    return 0


def cmd_screaming_monthly_tops(args):
    """Monthly screaming sells (read-only, no state writes).

    Stocks on the monthly Bollinger Tops list (touching the 20-month upper
    band or within 2% below it) that are BOTH overvalued and overbought
    (14-month Wilder's RSI above 70). Uses only closed monthly bars.
    """
    tickers = build_universe(force=args.force_refresh_universe)
    results = scan_monthly_tops(tickers)
    results = _add_overvalued_flags(enrich_fundamentals(sort_by_pe_desc(results)))
    for r in results:
        r["price"] = r.get("close")
    screaming = [r for r in results if r.get("overvalued") and r.get("overbought")]
    out = {
        "as_of": date.today().isoformat(),
        "universe": len(tickers),
        "screaming_sells": screaming,
    }
    print(json.dumps(out, indent=1))
    log(f"Done: {len(screaming)} monthly screaming sells out of {len(tickers)} stocks.")
    return 0


def main():
    p = argparse.ArgumentParser(description="Weekly Bollinger lower-band scanner")
    sub = p.add_subparsers(dest="cmd", required=True)
    ps = sub.add_parser("scan")
    ps.add_argument("--force-refresh-universe", action="store_true")
    ps.add_argument("--report-all", action="store_true",
                    help="(reserved) report all touches, not just new ones")
    ps.set_defaults(fn=cmd_scan)
    pi = sub.add_parser("intraweek")
    pi.add_argument("--force-refresh-universe", action="store_true")
    pi.set_defaults(fn=cmd_intraweek)
    pm = sub.add_parser("monthly")
    pm.add_argument("--force-refresh-universe", action="store_true")
    pm.set_defaults(fn=cmd_monthly)
    pim = sub.add_parser("intramonth")
    pim.add_argument("--force-refresh-universe", action="store_true")
    pim.set_defaults(fn=cmd_intramonth)
    pw = sub.add_parser("watchlist")
    pw.add_argument("--mode", choices=["weekly", "intraweek"], default="weekly")
    pw.set_defaults(fn=cmd_watchlist)
    pb = sub.add_parser("screaming")
    pb.add_argument("--force-refresh-universe", action="store_true")
    pb.set_defaults(fn=cmd_screaming)
    pbm = sub.add_parser("screaming-monthly")
    pbm.add_argument("--force-refresh-universe", action="store_true")
    pbm.set_defaults(fn=cmd_screaming_monthly)
    pst = sub.add_parser("scan-tops")
    pst.add_argument("--force-refresh-universe", action="store_true")
    pst.set_defaults(fn=cmd_scan_tops)
    pit = sub.add_parser("intraweek-tops")
    pit.add_argument("--force-refresh-universe", action="store_true")
    pit.set_defaults(fn=cmd_intraweek_tops)
    pmt = sub.add_parser("monthly-tops")
    pmt.add_argument("--force-refresh-universe", action="store_true")
    pmt.set_defaults(fn=cmd_monthly_tops)
    pimt = sub.add_parser("intramonth-tops")
    pimt.add_argument("--force-refresh-universe", action="store_true")
    pimt.set_defaults(fn=cmd_intramonth_tops)
    pbst = sub.add_parser("screaming-tops")
    pbst.add_argument("--force-refresh-universe", action="store_true")
    pbst.set_defaults(fn=cmd_screaming_tops)
    pbmt = sub.add_parser("screaming-monthly-tops")
    pbmt.add_argument("--force-refresh-universe", action="store_true")
    pbmt.set_defaults(fn=cmd_screaming_monthly_tops)
    pu = sub.add_parser("universe")
    pu.add_argument("--force-refresh-universe", action="store_true")
    pu.set_defaults(fn=cmd_universe)
    pt = sub.add_parser("tickers")
    pt.add_argument("symbols", nargs="+")
    pt.set_defaults(fn=cmd_tickers)
    args = p.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    _rc = main()
    print(errcount.summary_line(), file=sys.stderr)
    sys.exit(_rc)
