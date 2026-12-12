#!/usr/bin/env python3
"""15-year average P/E for dashboard stocks.

For each ticker: fiscal-year diluted EPS from SEC EDGAR company facts,
paired with the share price at each fiscal year-end. The 15y average P/E
is the MEDIAN of the annual year-end P/Es over the last 15 fiscal years
with positive EPS -- the median, not the mean, so a single trough year
(CSCO's FY2018 one-time tax charge, which put its annual P/E over 2,000)
cannot distort the typical multiple.

EPS handling: each fiscal period appears in several 10-Ks (comparative
figures); the latest-filed value wins. Values are then split-adjusted for
splits after their filing date (companies restate comparative EPS for
splits only up to the filing date), using yfinance split history, so old
EPS lines up with split-adjusted prices.

Results are cached (pe_history_cache.json, 30-day TTL): the figure only
moves when a new fiscal year completes, so there is no need to recompute
it on every dashboard refresh.

Usage:
  pe_history.py TICKER [TICKER ...]   # print 15y avg P/E as JSON
"""
import json
import math
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests
import yfinance as yf

HERE = Path(__file__).resolve().parent
CIK_MAP = HERE / "ticker_cik_map.json"
CACHE = HERE / "pe_history_cache.json"
UA = {"User-Agent": "Strider Research research@example.com",
      "Accept": "application/json"}
YEARS = 15
CACHE_TTL_DAYS = 30


def ticker_cik_map():
    """Ticker -> CIK from SEC company_tickers.json (cached 30 days)."""
    if CIK_MAP.exists():
        try:
            d = json.loads(CIK_MAP.read_text())
            as_of = date.fromisoformat(d.get("as_of", "2000-01-01"))
            if (date.today() - as_of).days < CACHE_TTL_DAYS:
                return d["map"]
        except Exception:
            pass
    time.sleep(0.15)
    r = requests.get("https://www.sec.gov/files/company_tickers.json",
                     headers=UA, timeout=30)
    r.raise_for_status()
    raw = r.json()
    m = {v["ticker"]: str(v["cik_str"]).zfill(10) for v in raw.values()}
    CIK_MAP.write_text(json.dumps({"as_of": date.today().isoformat(),
                                   "map": m}))
    return m


def fetch_fy_eps(cik):
    """Fiscal-year diluted EPS, latest-filed value per period end.

    Returns [(end_date, eps, filed_date), ...] sorted by end date.
    """
    time.sleep(0.15)
    r = requests.get(
        f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik}/"
        "us-gaap/EarningsPerShareDiluted.json", headers=UA, timeout=30)
    if r.status_code != 200:
        return []
    units = r.json().get("units", {})
    rows = []
    for unit_rows in units.values():
        rows.extend(u for u in unit_rows if u.get("fp") == "FY")
    by_end = {}
    for u in rows:
        try:
            end = u["end"]
            val = float(u["val"])
            filed = u.get("filed", "")
            # EDGAR tags quarterly-note values in a 10-K as FY too; only
            # keep values covering a full fiscal year (~12 months)
            start = date.fromisoformat(u["start"])
            span = (date.fromisoformat(end) - start).days
            if not 300 <= span <= 400:
                continue
        except (KeyError, ValueError, TypeError):
            continue
        cur = by_end.get(end)
        if cur is None or filed > cur[2]:
            by_end[end] = (end, val, filed)
    return sorted(by_end.values())


def split_factor_after(splits, filed):
    """Cumulative split factor for splits dated after `filed` (YYYY-MM-DD)."""
    if splits is None or len(splits) == 0 or not filed:
        return 1.0
    try:
        f = pd.Timestamp(filed)
        idx = splits.index
        if getattr(idx, "tz", None) is not None:
            idx = idx.tz_localize(None)
        later = splits[idx > f]
        factor = float(later.prod()) if len(later) else 1.0
        return factor if factor > 0 else 1.0
    except Exception:
        return 1.0


def avg_pe(ticker, cik_map=None):
    """15y and 10y median P/E for one ticker, or None if it cannot be computed."""
    if cik_map is None:
        cik_map = ticker_cik_map()
    cik = cik_map.get(ticker)
    if not cik:
        return None
    eps_rows = fetch_fy_eps(cik)
    if not eps_rows:
        return None
    eps_rows = eps_rows[-YEARS:]
    try:
        t = yf.Ticker(ticker)
        splits = t.splits
        start = (date.fromisoformat(eps_rows[0][0]) - timedelta(days=30)).isoformat()
        bars = yf.download(ticker, start=start, interval="1d",
                           auto_adjust=False, progress=False, threads=False)
        closes = bars["Close"]
        if isinstance(closes, pd.DataFrame):
            closes = closes.iloc[:, 0]
        closes = closes.dropna()
    except Exception:
        return None
    if closes.empty:
        return None
    closes.index = pd.DatetimeIndex(closes.index).tz_localize(None)
    pes = []
    for end, eps, filed in eps_rows:
        try:
            adj = eps / split_factor_after(splits, filed)
        except Exception:
            continue
        if adj <= 0:
            continue
        try:
            price = closes.asof(pd.Timestamp(end))
        except Exception:
            continue
        if price is None or pd.isna(price) or price <= 0:
            continue
        pes.append(round(float(price) / adj, 1))
    if not pes:
        return None
    pes10 = pes[-10:]
    return {"pe15y": round(statistics.median(pes), 1),
            "pe15y_years": len(pes),
            "pe10y": round(statistics.median(pes10), 1),
            "pe10y_years": len(pes10)}


def add_pe_history(results, max_workers=8):
    """Attach pe15y / pe15y_years / pe10y / pe10y_years / pe15y_vs.

    Uses the 30-day cache; only missing or stale tickers are recomputed.
    Entries cached before the 10y field existed are treated as stale.
    """
    cached = {}
    if CACHE.exists():
        try:
            cached = json.loads(CACHE.read_text())
        except Exception:
            cached = {}
    today = date.today()
    todo = []
    for r in results:
        t = r["ticker"]
        c = cached.get(t)
        if (c and "pe10y" in c
                and (today - date.fromisoformat(c.get("as_of", "2000-01-01"))).days < CACHE_TTL_DAYS):
            r["pe15y"] = c["pe15y"]
            r["pe15y_years"] = c["pe15y_years"]
            r["pe10y"] = c["pe10y"]
            r["pe10y_years"] = c["pe10y_years"]
        else:
            todo.append(t)
    if todo:
        cik_map = ticker_cik_map()

        def _one(t):
            try:
                return t, avg_pe(t, cik_map)
            except Exception:
                return t, None

        with ThreadPoolExecutor(max_workers=max_workers) as ex:
            for t, res in ex.map(_one, todo):
                if res:
                    cached[t] = {"as_of": today.isoformat(), **res}
                else:
                    # remember failures briefly so one bad ticker does not
                    # slow every run; as_of backdated so it retries in 7 days
                    cached[t] = {"as_of": (today - timedelta(days=CACHE_TTL_DAYS - 7)).isoformat(),
                                 "pe15y": None, "pe15y_years": 0,
                                 "pe10y": None, "pe10y_years": 0}
        CACHE.write_text(json.dumps(cached, indent=1, sort_keys=True))
        for r in results:
            if r["ticker"] in todo:
                c = cached.get(r["ticker"], {})
                if c.get("pe15y") is not None:
                    r["pe15y"] = c["pe15y"]
                    r["pe15y_years"] = c["pe15y_years"]
                if c.get("pe10y") is not None:
                    r["pe10y"] = c["pe10y"]
                    r["pe10y_years"] = c["pe10y_years"]
    for r in results:
        pe, avg = r.get("pe"), r.get("pe15y")
        if isinstance(pe, (int, float)) and isinstance(avg, (int, float)) and avg > 0:
            r["pe15y_vs"] = round((pe - avg) / avg * 100)
    return results


# ---------------------------------------------------------------------------
# FAST Graphs-style fair value (added 2026-11-27, John's method + cap)
#
# Growth g = annual diluted EPS growth from EDGAR (this module's EPS
# feed), preferring a 10-year window and falling back to 5 years. The
# growth is a log-linear regression fit over the window's positive-EPS
# years (switched from endpoint CAGR 2026-11-27, John: a single
# distorted endpoint year — AMD's FY2020 tax-benefit spike — set the
# whole multiple under CAGR). Fair P/E:
#   g <= 5%      -> Graham-Dodd 8.5 + 2g applied literally (negative g
#                   included), capped at 15, with a minimum fair P/E of
#                   5 so deep decliners stay sane (John, 2026-11-27:
#                   flooring g at 0 made every slow grower read 8.5,
#                   e.g. VZ vs FAST Graphs' ~12)
#   5% < g < 15% -> 15
#   g >= 15%     -> g (P/E = G), capped at 25 (John's cap: uncapped P/E=G
#                   turned NVDA's +68% 10y CAGR into a $638 "fair value")
# Fair value = anchor EPS x fair P/E. The anchor is the current-year
# normalized EPS estimate (yfinance earnings_estimate '0y' avg — the
# same adjusted basis FAST Graphs uses; John, 2026-11-27: GAAP TTM EPS
# made lumpy names like NOW read absurdly cheap/expensive), falling back
# to TTM GAAP EPS = price / trailing P/E from the row itself when no
# positive estimate exists. fv_eps / fv_eps_src record which anchor was
# used ('est' or 'gaap'). fv_pct = price / fair value - 1 (negative =
# under fair value). Growth is cached 30 days like the P/E history,
# estimates 7 days; the money fields are recomputed on every call.
# ---------------------------------------------------------------------------

FV_CACHE = HERE / "fair_value_cache.json"
EST_CACHE = HERE / "fv_eps_cache.json"
FV_PE_CAP = 25.0
EST_TTL_DAYS = 7
# Growth-method tag stored in every fair_value_cache entry. Entries
# without it predate the regression fit (they hold endpoint-CAGR
# values) and are treated as stale, so the method switch invalidates
# the old cache without deleting the file.
FV_METHOD = "reg1"
# Display cap for fv_pct (John, 2026-12-09): a trough anchor EPS makes
# fv_pct explode (TSLA +2,697%) and the digits stop meaning anything.
# Display only — the raw fv_pct in data/ledgers is unchanged. The
# negative side is bounded by -100, so no cap is needed there.
FV_PCT_DISPLAY_CAP = 300.0


def format_fv_pct(fv_pct, decimals=1, signed=True):
    """Render fv_pct for display, capped at >+300%.

    None -> "". signed=False drops the leading '+' (for phrases like
    "price >300% above fair value"); the cap marker stays either way.
    """
    if fv_pct is None:
        return ""
    if fv_pct > FV_PCT_DISPLAY_CAP:
        return ">+300%" if signed else ">300%"
    if signed:
        return f"{fv_pct:+.{decimals}f}%"
    return f"{fv_pct:.{decimals}f}%"


def fy_eps_series(ticker, cik_map=None):
    """Split-adjusted annual diluted EPS [(end_date, eps), ...] ascending.

    Same EDGAR fetch and split adjustment as avg_pe, but keeps every
    fiscal year (avg_pe drops non-positive years; the growth fit needs
    to see every year's sign to exclude the non-positive ones).
    """
    if cik_map is None:
        cik_map = ticker_cik_map()
    cik = cik_map.get(ticker)
    if not cik:
        return []
    eps_rows = fetch_fy_eps(cik)
    if not eps_rows:
        return []
    try:
        splits = yf.Ticker(ticker).splits
    except Exception:
        splits = None
    out = []
    for end, eps, filed in eps_rows:
        try:
            adj = eps / split_factor_after(splits, filed)
        except Exception:
            continue
        out.append((end, adj))
    return out


FV_MIN_POINTS = {10: 5, 5: 4}
FV_SPAN_FRAC = 0.70
FV_SPAN_TOL_YEARS = 0.15  # fiscal year-end dates jitter by weeks


def _minus_years(d, years):
    try:
        return d.replace(year=d.year - years)
    except ValueError:  # Feb 29 -> Feb 28
        return d.replace(year=d.year - years, day=28)


def _reg_growth(series, years):
    """EPS growth over the ~`years` window ending at the latest fiscal
    year, as a log-linear least-squares fit: the slope of ln(EPS)
    against time (actual fiscal year-end dates, in years) over the
    window's positive-EPS fiscal years; growth = exp(slope) - 1.

    Non-positive years inside the window are excluded from the fit
    (they cannot be logged), but the window itself is measured on the
    calendar. A window qualifies only with enough positive points
    (>=5 for 10y, >=4 for 5y) spanning at least ~70% of the nominal
    window (small tolerance for fiscal year-end jitter), so a few
    clustered years cannot fake a decade of growth. Returns a fraction.
    """
    if len(series) < 2:
        return None
    end_d = date.fromisoformat(series[-1][0])
    cutoff = _minus_years(end_d, years)
    pts = []
    for d_str, eps in series:
        d = date.fromisoformat(d_str)
        if cutoff < d <= end_d and eps > 0:
            pts.append((d, eps))
    if len(pts) < FV_MIN_POINTS[years]:
        return None
    span = (pts[-1][0] - pts[0][0]).days / 365.25
    if span < FV_SPAN_FRAC * years - FV_SPAN_TOL_YEARS:
        return None
    t0 = pts[0][0]
    xs = [(d - t0).days / 365.25 for d, _ in pts]
    ys = [math.log(e) for _, e in pts]
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 0:
        return None
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    return math.exp(slope) - 1.0


def eps_growth(ticker, cik_map=None):
    """(fv_growth_pct, fv_window) preferring the 10y window, or None."""
    series = fy_eps_series(ticker, cik_map)
    for window in (10, 5):
        g = _reg_growth(series, window)
        if g is not None:
            return round(g * 100, 1), window
    return None


def fair_pe_for_growth(g_pct):
    """FAST Graphs fair P/E for an EPS growth rate in %. The Graham
    tier is min(8.5 + 2g, 15) with g floored at 0 (shrinking EPS gets
    the no-growth multiple 8.5, never negative); continuous at the
    seams: g=5 and g=15 both give 15."""
    g = float(g_pct)
    if g <= 5:
        return round(min(8.5 + 2 * max(g, 0.0), 15.0), 1)
    if g < 15:
        return 15.0
    return round(min(g, FV_PE_CAP), 1)


def fetch_eps_estimate(ticker):
    """Current-year normalized EPS estimate (earnings_estimate '0y'
    average), or None when unavailable / non-numeric."""
    try:
        ee = yf.Ticker(ticker).earnings_estimate
        if ee is None:
            return None
        if isinstance(ee, dict):
            row = ee.get("0y") or {}
            v = row.get("avg")
        else:
            if len(ee) == 0 or "0y" not in ee.index:
                return None
            v = ee.loc["0y", "avg"]
        v = float(v)
        if v != v:  # NaN
            return None
        return v
    except Exception:
        return None


def eps_estimates(tickers, max_workers=8):
    """{ticker: positive current-year EPS estimate} with a 7-day cache.

    Estimates move slowly, so successes are cached for EST_TTL_DAYS;
    failures are backdated to retry after ~1 day (the same backoff shape
    add_pe_history uses, scaled to this cache's TTL) and simply absent
    from the result, so callers fall back to GAAP EPS.
    """
    cached = {}
    if EST_CACHE.exists():
        try:
            cached = json.loads(EST_CACHE.read_text())
        except Exception:
            cached = {}
    today = date.today()
    out = {}
    todo = []
    for t in tickers:
        c = cached.get(t)
        if (c and (today - date.fromisoformat(
                c.get("as_of", "2000-01-01"))).days < EST_TTL_DAYS):
            if c.get("eps_est") is not None:
                out[t] = c["eps_est"]
        else:
            todo.append(t)
    if todo:
        def _one(t):
            v = fetch_eps_estimate(t)
            return t, v if (v is not None and v > 0) else None

        with ThreadPoolExecutor(max_workers=max_workers) as ex:
            for t, v in ex.map(_one, todo):
                if v is not None:
                    cached[t] = {"as_of": today.isoformat(), "eps_est": v}
                    out[t] = v
                else:
                    cached[t] = {"as_of": (today - timedelta(
                        days=EST_TTL_DAYS - 1)).isoformat(),
                        "eps_est": None}
        EST_CACHE.write_text(json.dumps(cached, indent=1, sort_keys=True))
    return out


def add_fair_value(results, max_workers=8):
    """Attach fv_growth / fv_window / fair_pe / fair_value / fv_pct /
    fv_eps / fv_eps_src.

    Rows with no computable EPS growth, no price, and no usable EPS
    anchor (neither a positive current-year estimate nor a positive
    trailing P/E to derive GAAP TTM EPS from) keep none of the fields
    (absent, not null — the house convention).
    """
    cached = {}
    if FV_CACHE.exists():
        try:
            cached = json.loads(FV_CACHE.read_text())
        except Exception:
            cached = {}
    today = date.today()
    growth = {}
    todo = []
    seen = set()
    for r in results:
        t = r["ticker"]
        if t in seen:
            continue
        seen.add(t)
        c = cached.get(t)
        if (c and c.get("method") == FV_METHOD
                and (today - date.fromisoformat(
                    c.get("as_of", "2000-01-01"))).days < CACHE_TTL_DAYS):
            if c.get("fv_growth") is not None:
                growth[t] = (c["fv_growth"], c.get("fv_window"))
        else:
            todo.append(t)
    if todo:
        cik_map = ticker_cik_map()

        def _one(t):
            try:
                return t, eps_growth(t, cik_map)
            except Exception:
                return t, None

        with ThreadPoolExecutor(max_workers=max_workers) as ex:
            for t, res in ex.map(_one, todo):
                if res:
                    cached[t] = {"as_of": today.isoformat(),
                                 "fv_growth": res[0], "fv_window": res[1],
                                 "method": FV_METHOD}
                    growth[t] = res
                else:
                    # remember failures briefly (retry in 7 days), the
                    # same backoff add_pe_history uses
                    cached[t] = {"as_of": (today - timedelta(
                        days=CACHE_TTL_DAYS - 7)).isoformat(),
                        "fv_growth": None, "fv_window": None,
                        "method": FV_METHOD}
        FV_CACHE.write_text(json.dumps(cached, indent=1, sort_keys=True))
    est = eps_estimates(sorted(growth), max_workers=max_workers)
    for r in results:
        g = growth.get(r["ticker"])
        px = r.get("latest") or r.get("close")
        if (g is None or not isinstance(px, (int, float)) or px <= 0):
            continue
        e = est.get(r["ticker"])
        pe = r.get("pe")
        if e is not None and e > 0:
            anchor, src = float(e), "est"
        elif isinstance(pe, (int, float)) and pe > 0:
            anchor, src = px / pe, "gaap"
        else:
            continue
        g_pct, window = g
        fpe = fair_pe_for_growth(g_pct)
        fv = anchor * fpe
        r["fv_growth"] = g_pct
        r["fv_window"] = window
        r["fair_pe"] = fpe
        r["fair_value"] = round(fv, 2)
        r["fv_pct"] = round((px / fv - 1) * 100, 1)
        # 2dp normally; sub-$1 EPS keeps 4dp so the stored anchor still
        # reproduces the fair value
        r["fv_eps"] = round(anchor, 2) if anchor >= 1 else round(anchor, 4)
        r["fv_eps_src"] = src
    return results


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: pe_history.py TICKER [TICKER ...]", file=sys.stderr)
        sys.exit(2)
    cik_map = ticker_cik_map()
    out = {}
    for t in sys.argv[1:]:
        out[t] = avg_pe(t, cik_map)
    print(json.dumps(out, indent=1))
