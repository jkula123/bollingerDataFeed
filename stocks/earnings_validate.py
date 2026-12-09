#!/usr/bin/env python3
"""Validate Yahoo earnings surprises against EDGAR quarterly EPS.

Background — read before changing the logic. Yahoo's earnings-dates table
carries HEADLINE (usually non-GAAP/adjusted) EPS, and its consensus
estimates are on the same basis, so the surprise % is internally
consistent and matches what TradingView shows. EDGAR's
us-gaap EarningsPerShareDiluted is GAAP EPS, which legitimately differs
from the headline figure — often by a lot: stock comp and amortization
make the headline higher every quarter (DDOG +$0.49, CSCO +$0.26), and
one-time items swing GAAP wildly (FIS Q1 2026: GAAP $4.58 on a $2.2B
Worldpay gain vs adjusted $1.36; GEV Q1 2026: GAAP $17.44 on a $4.5B
Prolec gain vs adjusted $2.01; LITE Q4 FY2026: GAAP -$94 on an
impairment vs adjusted +$3.23). Recomputing surprises from GAAP actuals
and Yahoo estimates would mix bases and corrupt the data — a first
version of this module did exactly that and "corrected" 49 of 77
tickers, including absurdities like INTC -7400%. Do NOT reintroduce
auto-correction.

What this module DOES do, two checks that catch real Yahoo errors
without touching any data:

1. Dual-class consistency: when both classes of a pair are in the
   universe, their surprise series must agree — the same company cannot
   have two different EPS figures. This is the precise check that would
   have caught the GOOG error (Yahoo's GOOG table carried ex-stakes EPS
   while GOOGL carried GAAP). A disagreement is flagged for review; the
   module never decides which class is right.

2. Gap-anomaly review flags: for each ticker, the Yahoo-minus-GAAP gap
   is normally stable (it is the standing non-GAAP adjustment). A
   quarter whose gap deviates sharply from the ticker's own median gap
   is flagged for review — either a one-time GAAP item (usually) or a
   Yahoo basis error like GOOG's (pre-override gaps +0.55, -6.26, -2.35,
   max deviation $3.91). Rule: deviation > $2.00 AND > 20% of the
   median |GAAP EPS| over the compared quarters. Tuned on the Nov 2026
   universe: flags ~5 tickers per refresh, all one-time items or real
   errors, never the stable-gap majority.

Both checks are observational: validate_earnings() never modifies a row.
Wired into both dump scripts (called right after the earnings-surprise
merge) so every refresh validates. EDGAR data is cached 30 days
(earnings_edgar_cache.json); a cache entry that does not cover the latest
Yahoo quarter is refetched when older than 7 days.

Usage:
  earnings_validate.py                 # dry-run: validate both dashboard JSONs
  earnings_validate.py TICKER [TICKER...]  # dry-run: show Yahoo vs EDGAR gaps
"""
import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import requests
import yfinance as yf

import fundamentals_cache

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pe_history
from bollinger_scan import EARNINGS_TICKER_OVERRIDES

CACHE = HERE / "earnings_edgar_cache.json"
CACHE_TTL_DAYS = 30
UA = pe_history.UA

# Gap-anomaly rule (see module docstring): a quarter's Yahoo-minus-GAAP
# gap deviates from the ticker's median gap by more than this many dollars
# AND more than this fraction of the median |GAAP EPS|.
GAP_DEVIATION_ABS = 2.00
GAP_DEVIATION_PCT = 0.20
# Dual-class backstop: flag when the two classes' surprise % for the same
# quarter differ by more than this many percentage points.
DUAL_CLASS_PP = 10.0
# A Yahoo earnings announcement should fall within this many days after
# the fiscal period end it reports on (typical gap is 2-6 weeks).
MATCH_WINDOW_DAYS = 75
MAX_QUARTERS = 8
# If the cached EDGAR data does not cover the latest Yahoo quarter, refetch
# when the cache entry is older than this (a fresh 10-Q may have landed);
# younger entries are left alone (the 10-Q probably isn't filed yet).
REFETCH_AFTER_DAYS = 7

DUAL_CLASS_PAIRS = [("GOOG", "GOOGL"), ("NWS", "NWSA"), ("BRK-A", "BRK-B")]


def _parse_date(s):
    try:
        return date.fromisoformat(s)
    except (ValueError, TypeError):
        return None


def fetch_edgar_eps(cik):
    """Quarterly diluted EPS from EDGAR, {period-end: eps}.

    Quarterly rows (fp Q1/Q2/Q3, 80-100 day spans) plus Q4 rows derived
    as FY EPS minus Q1-Q3 for the same fiscal year (EDGAR carries no Q4
    tag). Latest-filed value wins per period end. Returns {} when the
    filing data genuinely has no quarterly rows, None on transport
    failure (the caller retries those and never caches them as empty).
    """
    time.sleep(0.15)
    try:
        r = requests.get(
            f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik}/"
            "us-gaap/EarningsPerShareDiluted.json", headers=UA, timeout=30)
    except Exception:
        return None
    if r.status_code != 200:
        return None
    rows = []
    for unit_rows in r.json().get("units", {}).values():
        rows.extend(unit_rows)
    q_by_end = {}
    fy_by_end = {}
    for u in rows:
        try:
            fp = u.get("fp")
            if fp not in ("Q1", "Q2", "Q3", "FY"):
                continue
            end = _parse_date(u.get("end"))
            start = _parse_date(u.get("start"))
            val = float(u["val"])
            filed = u.get("filed", "")
            if end is None or start is None:
                continue
            span = (end - start).days
        except (KeyError, ValueError, TypeError):
            continue
        if fp == "FY":
            if not 300 <= span <= 400:
                continue
            cur = fy_by_end.get(end)
            if cur is None or filed > cur[2]:
                fy_by_end[end] = (val, u.get("fy"), filed)
        else:
            if not 80 <= span <= 100:
                continue
            cur = q_by_end.get(end)
            if cur is None or filed > cur[3]:
                q_by_end[end] = (val, u.get("fy"), fp, filed)
    out = {end.isoformat(): v[0] for end, v in q_by_end.items()}
    by_fy = {}
    for end, (val, fy, fp, filed) in q_by_end.items():
        by_fy.setdefault(fy, {})[fp] = val
    for end, (fy_val, fy, filed) in fy_by_end.items():
        qs = by_fy.get(fy, {})
        if all(k in qs for k in ("Q1", "Q2", "Q3")):
            out[end.isoformat()] = round(fy_val - qs["Q1"] - qs["Q2"] - qs["Q3"], 4)
    return out


def _load_cache():
    if CACHE.exists():
        try:
            return json.loads(CACHE.read_text())
        except Exception:
            return {}
    return {}


def _cik_for(ticker, cik_map):
    if ticker in cik_map:
        return cik_map[ticker]
    # SEC uses slashes for class shares (BRK/B); we use dashes (BRK-B)
    return cik_map.get(ticker.replace("-", "/"))


def _covers_latest(eps, latest_date):
    """True if any cached EDGAR period end could be the latest Yahoo quarter."""
    for e in eps:
        end = _parse_date(e)
        if end and end < latest_date and (latest_date - end).days <= MATCH_WINDOW_DAYS:
            return True
    return False


def edgar_quarterly_eps(tickers, tables=None, max_workers=5):
    """{ticker: ({period-end: eps}, reason)}; reason None when data exists.

    tables is {ticker: yahoo rows} from yahoo_earnings_table, used for the
    freshness check: a cache entry that does not cover the latest Yahoo
    quarter is refetched when older than REFETCH_AFTER_DAYS.
    """
    cached = _load_cache()
    today = date.today()
    out = {}
    todo = []
    for t in tickers:
        c = cached.get(t)
        if c:
            age = (today - date.fromisoformat(c.get("as_of", "2000-01-01"))).days
            if age < CACHE_TTL_DAYS:
                eps = c.get("eps", {})
                fresh = True
                if tables and tables.get(t) and eps:
                    latest = tables[t][0]["date"]
                    if not _covers_latest(eps, latest) and age > REFETCH_AFTER_DAYS:
                        fresh = False
                if fresh:
                    out[t] = (eps, c.get("reason"))
                    continue
        todo.append(t)
    if todo:
        cik_map = pe_history.ticker_cik_map()

        def _one(t):
            cik = _cik_for(t, cik_map)
            if not cik:
                return t, {}, "no CIK in SEC ticker map"
            eps = fetch_edgar_eps(cik)
            if eps is None:  # transport failure: one retry, never cache as empty
                time.sleep(2)
                eps = fetch_edgar_eps(cik)
            if eps is None:
                return t, None, "EDGAR fetch failed (transient, not cached)"
            if not eps:
                return t, {}, "no us-gaap quarterly EPS in EDGAR"
            return t, eps, None

        with ThreadPoolExecutor(max_workers=max_workers) as ex:
            for t, eps, reason in ex.map(_one, todo):
                if eps is None:
                    out[t] = ({}, reason)
                elif eps:
                    eps = dict(sorted(eps.items())[-MAX_QUARTERS:])
                    cached[t] = {"as_of": today.isoformat(), "eps": eps, "reason": None}
                    out[t] = (eps, None)
                else:
                    # genuinely no quarterly rows: remember briefly so one
                    # uncovered ticker does not slow every run; as_of
                    # backdated so it retries in 7 days
                    cached[t] = {"as_of": (today - timedelta(days=CACHE_TTL_DAYS - 7)).isoformat(),
                                 "eps": {}, "reason": reason}
                    out[t] = ({}, reason)
        CACHE.write_text(json.dumps(cached, indent=1, sort_keys=True))
    return out


def yahoo_earnings_table(ticker):
    """Reported quarters from Yahoo: [{date, estimate, reported, surprise}].

    Most recent first. Uses the dual-class override (GOOG -> GOOGL).
    One retry on failure — Yahoo's earnings endpoint is transiently flaky.
    Returns [] on failure.
    """
    fetch_sym = EARNINGS_TICKER_OVERRIDES.get(ticker, ticker)
    # The fetch-layer cache serves the same table bollinger_scan's
    # surprises just used (one fetch per run, not two); it returns an
    # empty frame on failure, which the check below treats as no table.
    ed = fundamentals_cache.earnings_dates(fetch_sym)
    if ed is None or ed.empty or "Reported EPS" not in ed.columns:
        return []

    def _f(v):
        try:
            v = float(v)
            return v if v == v else None
        except (TypeError, ValueError):
            return None

    out = []
    try:
        rep = ed[ed["Reported EPS"].notna()].sort_index(ascending=False)
        for dt, row in rep.head(6).iterrows():
            d = dt.date() if hasattr(dt, "date") else dt
            out.append({"date": d,
                        "estimate": _f(row.get("EPS Estimate")),
                        "reported": _f(row.get("Reported EPS")),
                        "surprise": _f(row.get("Surprise(%)"))})
    except Exception:
        return []
    return out


def align_rows(stored, yahoo_rows):
    """Map stored surprise positions to Yahoo rows.

    Matches by surprise value (stored values are Yahoo's rounded to 1dp),
    so a quarter reported after the stored list was built cannot shift the
    alignment; falls back to positional matching for unmatched values.
    Returns {stored_index: yahoo_row}.
    """
    used = set()
    mapping = {}
    for i, s in enumerate(stored):
        for j, row in enumerate(yahoo_rows):
            if j in used or row["surprise"] is None:
                continue
            if abs(row["surprise"] - s) <= 0.051:
                used.add(j)
                mapping[i] = row
                break
    for i, s in enumerate(stored):
        if i not in mapping and i < len(yahoo_rows) and i not in used:
            used.add(i)
            mapping[i] = yahoo_rows[i]
    return mapping


def match_edgar(yahoo_date, edgar_eps, used):
    """EDGAR (end, eps) for the quarter announced on yahoo_date, or None.

    The latest period end within MATCH_WINDOW_DAYS before the announcement
    date, skipping ends already used by another quarter.
    """
    ends = sorted(date.fromisoformat(e) for e in edgar_eps)
    cands = [e for e in ends
             if e < yahoo_date
             and (yahoo_date - e).days <= MATCH_WINDOW_DAYS
             and e not in used]
    if not cands:
        return None
    e = max(cands)
    used.add(e)
    return e.isoformat(), edgar_eps[e.isoformat()]


def gap_series(ticker, stored, yahoo_rows, edgar_eps):
    """Yahoo-minus-GAAP EPS gaps for the dashboard's quarters.

    Returns [{quarter_end, earnings_date, yahoo_eps, edgar_eps, gap}],
    most recent first. Quarters with no EDGAR match are skipped.
    """
    gaps = []
    used_ends = set()
    for i, row in sorted(align_rows(stored, yahoo_rows).items()):
        if row["reported"] is None:
            continue
        m = match_edgar(row["date"], edgar_eps, used_ends)
        if m is None:
            continue
        end, edgar_val = m
        gaps.append({"ticker": ticker, "quarter_end": end,
                     "earnings_date": row["date"].isoformat(),
                     "yahoo_eps": row["reported"], "edgar_eps": edgar_val,
                     "gap": round(row["reported"] - edgar_val, 4)})
    return gaps


def gap_anomalies(ticker, gaps):
    """Flag quarters whose gap deviates sharply from the ticker's own median.

    Needs at least 2 compared quarters. A flag means: review this quarter —
    either a one-time GAAP item (usual) or a Yahoo basis error like GOOG's.
    Never an auto-correction: the two look identical from EDGAR alone.
    """
    if len(gaps) < 2:
        return []
    vals = [g["gap"] for g in gaps]
    median_gap = statistics.median(vals)
    scale = statistics.median([abs(g["edgar_eps"]) for g in gaps])
    out = []
    for g in gaps:
        dev = abs(g["gap"] - median_gap)
        if dev > GAP_DEVIATION_ABS and dev > GAP_DEVIATION_PCT * max(scale, 0.5):
            out.append({**g, "median_gap": round(median_gap, 2),
                        "deviation": round(dev, 2)})
    return out


def dual_class_check(results):
    """Flag dual-class pairs whose surprise series disagree."""
    by_ticker = {r["ticker"]: r.get("earn_surprise") for r in results}
    flags = []
    for a, b in DUAL_CLASS_PAIRS:
        sa, sb = by_ticker.get(a), by_ticker.get(b)
        if not sa or not sb:
            continue
        for i in range(min(len(sa), len(sb))):
            if sa[i] is None or sb[i] is None:
                continue
            if abs(sa[i] - sb[i]) > DUAL_CLASS_PP:
                flags.append({"pair": f"{a}/{b}", "position": i,
                              a: sa[i], b: sb[i]})
                break
    return flags


def validate_earnings(results, max_workers=5):
    """Validate earn_surprise on dashboard rows against EDGAR.

    OBSERVATIONAL ONLY — never modifies a row. Runs the dual-class check
    and the gap-anomaly check, prints any flags, and returns a report dict.
    """
    tickers = [r["ticker"] for r in results if r.get("earn_surprise")]
    tables = {}
    with ThreadPoolExecutor(max_workers=10) as ex:
        for t, rows in ex.map(lambda t: (t, yahoo_earnings_table(t)), tickers):
            tables[t] = rows
    edgar = edgar_quarterly_eps(tickers, tables, max_workers=max_workers)

    report = {"checked": 0, "quarters_compared": 0, "anomalies": [],
              "dual_class": [], "no_edgar": [], "no_yahoo": [], "gaps": []}
    for t in tickers:
        rows = tables.get(t) or []
        eps, reason = edgar.get(t, ({}, "no EDGAR data"))
        if not rows:
            report["no_yahoo"].append(t)
            continue
        if not eps:
            report["no_edgar"].append({"ticker": t, "reason": reason})
            continue
        stored = next(r["earn_surprise"] for r in results if r["ticker"] == t)
        gaps = gap_series(t, stored, rows, eps)
        if not gaps:
            report["no_edgar"].append({"ticker": t,
                                       "reason": "no EDGAR row matched any Yahoo quarter"})
            continue
        report["checked"] += 1
        report["quarters_compared"] += len(gaps)
        report["gaps"].extend(gaps)
        for a in gap_anomalies(t, gaps):
            report["anomalies"].append(a)
            print(f"earnings validation: REVIEW {t} {a['quarter_end']}: Yahoo "
                  f"${a['yahoo_eps']:.2f} vs GAAP ${a['edgar_eps']:.2f} "
                  f"(gap ${a['gap']:+.2f} vs median gap ${a['median_gap']:+.2f}) — "
                  f"one-time GAAP item or Yahoo basis error, check the release")
    report["dual_class"] = dual_class_check(results)
    for f in report["dual_class"]:
        a, b = f["pair"].split("/")
        print(f"earnings validation: dual-class mismatch {f['pair']} quarter {f['position']}: "
              f"{a} {f[a]:+.1f}% vs {b} {f[b]:+.1f}% — Yahoo disagrees with itself")
    report["summary"] = (f"checked {report['checked']} tickers, "
                         f"{report['quarters_compared']} quarters compared, "
                         f"{len(report['anomalies'])} gap anomalies, "
                         f"{len(report['dual_class'])} dual-class flags, "
                         f"no EDGAR coverage {len(report['no_edgar'])}, "
                         f"no Yahoo table {len(report['no_yahoo'])}")
    return report


def _gap_buckets(gaps):
    buckets = {"gap $0.00": 0, "$0.01-0.25": 0, "$0.26-1.00": 0, "> $1.00": 0}
    for g in gaps:
        a = abs(g["gap"])
        if a < 0.005:
            buckets["gap $0.00"] += 1
        elif a <= 0.25:
            buckets["$0.01-0.25"] += 1
        elif a <= 1.00:
            buckets["$0.26-1.00"] += 1
        else:
            buckets["> $1.00"] += 1
    return buckets


def main(argv):
    if argv:
        # Per-ticker dry run: show Yahoo vs EDGAR gaps and anomalies.
        tickers = argv
        tables = {t: yahoo_earnings_table(t) for t in tickers}
        edgar = edgar_quarterly_eps(tickers, tables)
        for t in tickers:
            rows = tables.get(t) or []
            eps, reason = edgar.get(t, ({}, "no EDGAR data"))
            print(f"\n{t}: Yahoo rows {len(rows)}, EDGAR quarters {len(eps)}"
                  + (f" ({reason})" if reason else ""))
            stored = [r["surprise"] for r in rows[:3] if r["surprise"] is not None]
            gaps = gap_series(t, stored, rows, eps)
            for g in gaps:
                print(f"  {g['quarter_end']}: Yahoo ${g['yahoo_eps']:.2f} vs "
                      f"GAAP ${g['edgar_eps']:.2f} (gap {g['gap']:+.2f})")
            for a in gap_anomalies(t, gaps):
                print(f"  ANOMALY {a['quarter_end']}: gap ${a['gap']:+.2f} vs "
                      f"median ${a['median_gap']:+.2f} (deviation ${a['deviation']:.2f})")
        return 0
    # Full dry run over both dashboard files (no writes).
    all_gaps = []
    for name in ("dashboard_data.json", "dashboard_data_monthly.json"):
        path = HERE / name
        with open(path) as f:
            d = json.load(f)
        rows = d["stocks"]
        print(f"\n== {name}: {len(rows)} stocks ==")
        report = validate_earnings(rows)
        print("earnings validation:", report["summary"])
        if report["no_edgar"]:
            print("  no EDGAR coverage:")
            for e in report["no_edgar"]:
                print(f"    {e['ticker']}: {e['reason']}")
        if report["no_yahoo"]:
            print("  no Yahoo table:", ", ".join(report["no_yahoo"]))
        all_gaps.extend(report["gaps"])
    print("\n== |Yahoo - GAAP| gap distribution over all compared quarters ==")
    for k, v in _gap_buckets(all_gaps).items():
        print(f"  {k}: {v}")
    print("  (a stable non-zero gap is the standing non-GAAP adjustment, "
          "not an error)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
