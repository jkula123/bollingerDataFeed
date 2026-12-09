#!/usr/bin/env python3
"""15-year average P/E for China (CSI 300) dashboard stocks — the CN
mirror of pe_history.py, built 2026-11-27 when John approved a China
Avg P/E. Same construction as the US: for each fiscal year, the P/E is
the year-end close divided by that year's EPS, and the headline figure
is the MEDIAN of the annual year-end P/Es (15y window, 10y alongside),
so one trough year cannot distort the typical multiple. Same field
names as US rows (pe15y / pe15y_years / pe10y / pe10y_years / pe15y_vs)
so renderers and score code share paths.

Sources (EDGAR does not cover A-shares):
- EPS: Eastmoney data center, report RPT_F10_FINANCE_MAINFINADATA,
  annual reports only (A-share fiscal years ARE calendar years).
  Diluted EPS (EPSXS) preferred, basic EPS (EPSJB) as fallback —
  mirroring the US use of diluted EPS.
- Prices: Yahoo daily history, split-adjusted closes, last trading
  day on or before Dec 31 (closes.asof, as in pe_history.avg_pe).

SPLIT HANDLING — the trap this module exists to defuse. A-shares do
frequent bonus-share issues (送转) that change the share count by
large factors (BYD x3.0 in Jul 2025, CATL x1.8 in Apr 2023). Yahoo's
closes are split-adjusted to the current share basis, so the EPS must
be on the same basis. Eastmoney's stored EPS for year Y is NEITHER
purely as-reported NOR fully restated: it matches the figure in the
FY Y+1 annual report — the last mainstream report carrying year Y
(as the comparative year) — so it is restated for splits implemented
before that report appeared (~Mar Y+2) and NOT for later splits.
Verified 2026-11-27 against Eastmoney's own daily PE_TTM
(RPT_VALUEANALYSIS_DET) and hand calcs from net profit:
- BYD: 2023 EPS 10.32 is pre-split (implied shares 2.91B) while 2024
  EPS 4.61 is post-split (implied 8.73B) — naive close/EPS gives a
  2023 P/E of 6.4 against a true ~20.
- CATL: 2022 EPS is restated for the Apr 2023 split (implied shares
  4.29B), 2021 and earlier are not (implied ~2.3B).
- Moutai (no splits in the window): naive pairing is exact.
So each year's EPS is divided by the cumulative Yahoo split factor
for splits dated after Mar 31 of Y+2 — the pe_history
split_factor_after trick with the filing date replaced by that
proxy. On the three check names this reproduces every year-end P/E
to within TTM-vs-FY noise. It is a heuristic (a split implemented in
the few weeks around a report's publication can land on the wrong
side), and Yahoo occasionally misses an A-share bonus issue; the
median over >= 5 years absorbs a single bad year.

Results are cached (cn_pe_history_cache.json, 30-day TTL, failures
retried in 7 days) exactly like pe_history: the figure only moves
when a new fiscal year completes.

Usage: imported by cn_scan (enrich path + tops scan path); the two
functions also work standalone:
  cn_pe_history.py 600519.SS [300750.SZ ...]   # print medians as JSON
"""
import json
import statistics
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import yfinance as yf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cn_holders
import pe_history

HERE = Path(__file__).resolve().parent
CACHE = HERE / "cn_pe_history_cache.json"
YEARS = 15
CACHE_TTL_DAYS = 30


def _num(v):
    return isinstance(v, (int, float)) and v == v


def fetch_fy_eps_cn(ticker):
    """Annual EPS [(year_end_iso, eps), ...] ascending by year.

    Eastmoney main financial indicators, annual reports only; diluted
    EPS (EPSXS) preferred, basic (EPSJB) fallback. When a year appears
    more than once, the row with the latest UPDATE_DATE wins.
    """
    _, secucode = cn_holders._split_ticker(ticker)
    rows = cn_holders._get(
        "RPT_F10_FINANCE_MAINFINADATA",
        f'(SECUCODE="{secucode}")(REPORT_TYPE="年报")',
        60, "REPORT_DATE", "-1")
    by_year = {}
    for row in rows:
        raw_date = (row.get("REPORT_DATE") or "")[:10]
        try:
            year = int(raw_date[:4])
        except (ValueError, IndexError):
            continue
        eps = row.get("EPSXS")
        if not _num(eps):
            eps = row.get("EPSJB")
        if not _num(eps):
            continue
        upd = row.get("UPDATE_DATE") or ""
        cur = by_year.get(year)
        if cur is None or upd > cur[1]:
            by_year[year] = (float(eps), upd)
    return [(date(y, 12, 31).isoformat(), by_year[y][0])
            for y in sorted(by_year)]


def _effective_filed(year):
    """Proxy for when Eastmoney's year-`year` EPS was last set: the
    FY year+1 annual report, published around Mar of year+2 — the
    last report carrying `year` as its comparative (see docstring)."""
    return date(year + 2, 3, 31).isoformat()


def avg_pe_cn(ticker):
    """15y and 10y median year-end P/E for one CN ticker, or None.

    Mirrors pe_history.avg_pe: last 15 fiscal years of EPS, only
    positive-EPS years produce a P/E, pe10y is the median of the
    last 10 valid P/Es.
    """
    eps_rows = fetch_fy_eps_cn(ticker)
    if not eps_rows:
        return None
    eps_rows = eps_rows[-YEARS:]
    try:
        t = yf.Ticker(ticker)
        splits = t.splits
        start = (date.fromisoformat(eps_rows[0][0])
                 - timedelta(days=30)).isoformat()
        bars = yf.download(ticker, start=start, interval="1d",
                           auto_adjust=False, progress=False,
                           threads=False)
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
    for end, eps in eps_rows:
        year = date.fromisoformat(end).year
        try:
            adj = eps / pe_history.split_factor_after(
                splits, _effective_filed(year))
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


def add_pe_history_cn(results, max_workers=8):
    """Attach pe15y / pe15y_years / pe10y / pe10y_years / pe15y_vs.

    CN mirror of pe_history.add_pe_history: 30-day cache in
    cn_pe_history_cache.json; only missing or stale tickers are
    recomputed; failures are remembered briefly (retry in 7 days).
    """
    cached = {}
    if CACHE.exists():
        try:
            cached = json.loads(CACHE.read_text())
        except Exception:
            cached = {}
    today = date.today()
    todo = []
    seen = set()
    for r in results:
        t = r["ticker"]
        if t in seen:
            continue
        seen.add(t)
        c = cached.get(t)
        if (c and "pe10y" in c
                and (today - date.fromisoformat(
                    c.get("as_of", "2000-01-01"))).days < CACHE_TTL_DAYS):
            if c.get("pe15y") is not None:
                r["pe15y"] = c["pe15y"]
                r["pe15y_years"] = c["pe15y_years"]
            if c.get("pe10y") is not None:
                r["pe10y"] = c["pe10y"]
                r["pe10y_years"] = c["pe10y_years"]
        else:
            todo.append(t)
    if todo:
        def _one(t):
            try:
                return t, avg_pe_cn(t)
            except Exception:
                return t, None

        with ThreadPoolExecutor(max_workers=max_workers) as ex:
            for t, res in ex.map(_one, todo):
                if res:
                    cached[t] = {"as_of": today.isoformat(), **res}
                else:
                    # remember failures briefly so one bad ticker does
                    # not slow every run; retries in 7 days (as US)
                    cached[t] = {"as_of": (today - timedelta(
                        days=CACHE_TTL_DAYS - 7)).isoformat(),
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


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: cn_pe_history.py TICKER [TICKER ...]",
              file=sys.stderr)
        sys.exit(2)
    out = {}
    for t in sys.argv[1:]:
        out[t] = avg_pe_cn(t)
    print(json.dumps(out, indent=1))
