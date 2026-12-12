#!/usr/bin/env python3
"""China insider + top-10 holder data for the CN Bollinger pipeline —
the A-share equivalents of the US insider feed and 13F, from Eastmoney's
data-center API (verified working 2026-11-27; plain GET with a browser
UA, no key, no anti-bot behaviour observed).

Two families:

1. 董监高增减持 — executive / major-holder buy-sell disclosures
   (report RPT_EXECUTIVE_HOLD_DETAILS, filtered by the 6-digit
   SECURITY_CODE). True per-transaction rows: person, role, SIGNED
   share change, average price, signed ¥ amount, date. Roughly T+1
   from disclosure; history back to 2017. Caveat (real, not a data
   gap): some blue-chip executives almost never trade — Moutai has
   exactly two events ever — so an empty result is normal for a name.
   Aggregated here over the trailing 90 days, and the individual
   transactions are kept for display as cn_insider_events (10 most
   recent): the person's name and role (职务) VERBATIM in Chinese
   exactly as the feed returns them — never romanized or translated.
   Holder names in family 2 are likewise kept verbatim.

2. 十大流通股东 — top-10 tradable shareholders (report
   RPT_F10_EH_FREEHOLDERS, filtered by SECUCODE like "600519.SH").
   Per quarter exactly 10 rows: holder name, type, shares, % of free
   float, QoQ change. Field notes from verification:
   - XZCHANGE is the true signed QoQ share delta (checked against the
     prior quarter's HOLD_NUM: CATL northbound Q2 894,158,187 ->
     Q3 800,682,980 = XZCHANGE -93,475,207). HOLD_NUM_CHANGE is
     measured against a different basis and its paired CHANGE_RATIO
     agrees with it, not with the actual delta — do not use either.
   - A 新进 (new entrant) row has XZCHANGE null; its change is the
     full HOLD_NUM.
   - 香港中央结算有限公司 (HKSCC) is the northbound (Stock Connect)
     position. Daily per-stock northbound data died with the HKEX
     rule change of 2024-08-19; the quarterly position inside this
     table is what survives. (HKSCC NOMINEES LIMITED is the H-share
     nominee — a different thing, not northbound.)

Institutional net value (cn_inst_net_value) sums the QoQ share change
x latest price over institutional holder types — mutual funds,
insurers, QFII, social security funds, investment companies — plus the
HKSCC northbound row, per John's 2026-11-27 spec. State controllers,
individuals and nominees are excluded.

Caching (this module's only state; CN files only):
- cn_insider_cache.json: per ticker, 7-day TTL.
- cn_holders_cache.json: per ticker keyed by report period; fresh
  while the cached period is the latest expected published period
  (quarter end + ~35 days publication lag) or the entry was fetched
  within 7 days.
An empty result (no trades in window / no holder rows) is cached too —
it is an answer, not a failure. Fetch failures are never cached and
never raise into the caller: the CN dumps treat this data as optional.

Usage: imported by cn_scan.enrich_cn_rows via attach_cn_holder_data;
the two fetch_* functions also work standalone.
"""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
INSIDER_CACHE_FILE = HERE / "cn_insider_cache.json"
HOLDERS_CACHE_FILE = HERE / "cn_holders_cache.json"

_API = "https://datacenter-web.eastmoney.com/api/data/v1/get"
_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                     "AppleWebKit/537.36 (KHTML, like Gecko) "
                     "Chrome/124.0 Safari/537.36"}
INSIDER_WINDOW_DAYS = 90
CACHE_TTL_DAYS = 7
_NORTHBOUND_NAME = "香港中央结算有限公司"
# Publication lag: Q3 (Sep 30) holders were published Oct 31, so a
# quarter's top-10 is expected ~35 days after the quarter ends.
_PERIOD_LAG_DAYS = 35


def _num(v):
    return isinstance(v, (int, float)) and v == v


def _split_ticker(ticker):
    """'600519.SS' -> ('600519', '600519.SH'); '300750.SZ' -> SZ as-is."""
    code, _, suffix = ticker.partition(".")
    return code, f"{code}.{'SH' if suffix == 'SS' else 'SZ'}"


def _get(report, filter_expr, page_size, sort_columns, sort_types):
    params = {
        "reportName": report, "columns": "ALL", "filter": filter_expr,
        "pageNumber": 1, "pageSize": page_size,
        "sortColumns": sort_columns, "sortTypes": sort_types,
        "source": "WEB", "client": "WEB",
    }
    r = requests.get(_API, params=params, headers=_UA, timeout=30)
    r.raise_for_status()
    return (r.json().get("result") or {}).get("data") or []


def _load_cache(path):
    try:
        return json.loads(path.read_text())
    except Exception:
        return {}


def _save_cache(path, cache):
    path.write_text(json.dumps(cache, ensure_ascii=False, indent=1))


def _fresh(entry, ttl_days=CACHE_TTL_DAYS):
    if not entry:
        return False
    try:
        fetched = date.fromisoformat(entry["fetched"])
    except Exception:
        return False
    return (date.today() - fetched).days < ttl_days


# ---------------------------------------------------------------------------
# Insiders: trailing-90-day aggregation of executive / major-holder trades
# ---------------------------------------------------------------------------

def _fetch_insiders_live(ticker):
    """Aggregate the trailing 90 days. Returns the cn_insider_* dict,
    or {} when there were no transactions in the window."""
    code, _ = _split_ticker(ticker)
    cutoff = date.today() - timedelta(days=INSIDER_WINDOW_DAYS)
    net_value = 0.0
    net_shares = 0
    buy_value = sell_value = 0.0
    buy_shares = sell_shares = 0
    buys = sells = 0
    events = []
    page = 1
    while page <= 5:  # sorted newest first; stop once past the window
        params = {
            "reportName": "RPT_EXECUTIVE_HOLD_DETAILS", "columns": "ALL",
            "filter": f'(SECURITY_CODE="{code}")',
            "pageNumber": page, "pageSize": 500,
            "sortColumns": "CHANGE_DATE", "sortTypes": "-1",
            "source": "WEB", "client": "WEB",
        }
        r = requests.get(_API, params=params, headers=_UA, timeout=30)
        r.raise_for_status()
        rows = (r.json().get("result") or {}).get("data") or []
        if not rows:
            break
        oldest = None
        for row in rows:
            raw_date = (row.get("CHANGE_DATE") or "")[:10]
            try:
                d = date.fromisoformat(raw_date)
            except ValueError:
                continue
            oldest = d if oldest is None else min(oldest, d)
            if d < cutoff:
                continue
            shares = row.get("CHANGE_SHARES")
            if not _num(shares) or shares == 0:
                continue
            amount = row.get("CHANGE_AMOUNT")
            price = row.get("AVERAGE_PRICE")
            if _num(amount):
                value = float(amount)
            elif _num(price):
                value = float(shares) * float(price)
            else:
                continue
            net_value += value
            net_shares += int(shares)
            if shares > 0:
                buys += 1
                buy_value += abs(value)
                buy_shares += int(shares)
            else:
                sells += 1
                sell_value += abs(value)
                sell_shares += abs(int(shares))
            # Individual transaction for display: name and role
            # verbatim in Chinese, exactly as the feed returns them.
            events.append({
                "name": row.get("PERSON_NAME"),
                "role": row.get("POSITION_NAME"),
                "direction": "buy" if shares > 0 else "sell",
                "shares": abs(int(shares)),
                "avg_price": (round(float(price), 2) if _num(price) else None),
                "date": raw_date,
            })
        if oldest is not None and oldest < cutoff:
            break
        page += 1
    if buys == 0 and sells == 0:
        return {}
    return {
        "cn_insider_net": int(round(net_value)),
        "cn_insider_net_shares": net_shares,
        "cn_insider_buys": buys,
        "cn_insider_sells": sells,
        "cn_insider_buy_value_3m": int(round(buy_value)),
        "cn_insider_sell_value_3m": int(round(sell_value)),
        "cn_insider_buy_shares_3m": buy_shares,
        "cn_insider_sell_shares_3m": sell_shares,
        "cn_insider_avg_buy_price_3m": (
            round(buy_value / buy_shares, 2) if buy_shares else None),
        "cn_insider_avg_sell_price_3m": (
            round(sell_value / sell_shares, 2) if sell_shares else None),
        # Rows arrive newest first; keep the 10 most recent.
        "cn_insider_events": events[:10],
    }


def fetch_cn_insiders(ticker, _cache=None):
    """cn_insider_* fields for one ticker ({} when no trades in the
    trailing 90 days or the fetch failed). 7-day cached."""
    own = _cache is None
    cache = _load_cache(INSIDER_CACHE_FILE) if own else _cache
    entry = cache.get(ticker)
    # Fresh within TTL — except an entry cached before cn_insider_events
    # existed, whose aggregates lack the events list; refetch those once
    # so the display field is not suppressed for a week. (An empty
    # entry needs no events: there were no trades to list.)
    if _fresh(entry) and (not entry.get("data")
                          or ("cn_insider_events" in entry["data"]
                              and "cn_insider_avg_buy_price_3m"
                              in entry["data"])):
        return dict(entry.get("data") or {})
    try:
        data = _fetch_insiders_live(ticker)
    except Exception:
        return {}
    cache[ticker] = {"fetched": date.today().isoformat(), "data": data}
    if own:
        _save_cache(INSIDER_CACHE_FILE, cache)
    return dict(data)


# ---------------------------------------------------------------------------
# Top-10 tradable holders: latest quarter
# ---------------------------------------------------------------------------

def _expected_latest_period(today=None):
    """Most recent quarter end whose top-10 should be published by now."""
    today = today or date.today()
    ends = [date(y, m, d) for y in (today.year - 1, today.year)
            for m, d in ((3, 31), (6, 30), (9, 30), (12, 31))]
    past = [e for e in ends if (today - e).days >= _PERIOD_LAG_DAYS]
    return max(past).isoformat()


def _holder_change(row):
    """Signed QoQ share change for one holder row (see module docstring
    for why XZCHANGE, and the full position for a new entrant)."""
    state = row.get("HOLDER_STATE_NEW") or row.get("HOLDNUM_CHANGE_NAME")
    hold = row.get("HOLD_NUM")
    if state == "新进":
        return int(hold) if _num(hold) else 0
    xz = row.get("XZCHANGE")
    if _num(xz):
        return int(xz)
    raw = row.get("HOLD_NUM_CHANGE")
    if _num(raw):
        return int(raw)
    try:
        return int(str(raw).replace(",", ""))
    except (TypeError, ValueError):
        return 0


def _is_institutional(row):
    """Funds, insurers, QFII, social security, investment companies —
    plus the HKSCC northbound row (per John's spec)."""
    if row.get("HOLDER_NAME") == _NORTHBOUND_NAME:
        return True
    newtype = row.get("HOLDER_NEWTYPE") or ""
    htype = row.get("HOLDER_TYPE") or ""
    if newtype in ("基金", "保险", "QFII", "社保"):
        return True
    if htype == "投资公司":
        return True
    if any(k in htype for k in ("基金", "保险", "QFII", "社保")):
        return True
    if "社保" in (row.get("HOLDER_NAME") or ""):
        return True
    return False


def _fetch_holders_live(ticker, price=None):
    """Latest quarter's top-10. Returns the cn_holders_* dict, or {}
    when the API returns no rows."""
    _, secucode = _split_ticker(ticker)
    rows = _get("RPT_F10_EH_FREEHOLDERS", f'(SECUCODE="{secucode}")', 50,
                "END_DATE,HOLDER_RANK", "-1,1")
    if not rows:
        return {}
    period = max((r.get("END_DATE") or "")[:10] for r in rows)
    rows = [r for r in rows if (r.get("END_DATE") or "")[:10] == period]
    rows.sort(key=lambda r: r.get("HOLDER_RANK") or 99)
    holders = []
    inst_change_shares = 0
    northbound = None
    for row in rows:
        hold = row.get("HOLD_NUM")
        change = _holder_change(row)
        prior = (hold - change) if _num(hold) else None
        change_pct = (round(change / prior * 100, 1)
                      if prior and prior > 0 and change != 0 else
                      0.0 if change == 0 else None)
        state = row.get("HOLDER_STATE_NEW") or row.get("HOLDNUM_CHANGE_NAME")
        if state not in ("新进", "加仓", "减仓", "不变"):
            state = "加仓" if change > 0 else "减仓" if change < 0 else "不变"
        holders.append({
            "name": row.get("HOLDER_NAME"),
            "type": row.get("HOLDER_TYPE"),
            "pct_float": (round(float(row["FREE_HOLDNUM_RATIO"]), 2)
                          if _num(row.get("FREE_HOLDNUM_RATIO")) else None),
            "change_shares": change,
            "change_pct": change_pct,
            "status": state,
        })
        if _is_institutional(row):
            inst_change_shares += change
        if row.get("HOLDER_NAME") == _NORTHBOUND_NAME:
            northbound = {
                "pct_float": (round(float(row["FREE_HOLDNUM_RATIO"]), 2)
                              if _num(row.get("FREE_HOLDNUM_RATIO")) else None),
                "change_shares": change,
                "change_pct": change_pct,
            }
    out = {"cn_holders": holders, "cn_holders_period": period,
           "_inst_change_shares": inst_change_shares}
    if northbound is not None:
        out["cn_northbound"] = northbound
    return out


def fetch_cn_holders(ticker, price=None, _cache=None):
    """cn_holders / cn_holders_period / cn_inst_net_value /
    cn_northbound for one ticker ({} on no data or fetch failure).

    cn_inst_net_value is priced at fetch time; a cached entry stores
    the raw institutional share change and is re-priced with the
    caller's current price, so the ¥ figure never goes stale with the
    cache."""
    own = _cache is None
    cache = _load_cache(HOLDERS_CACHE_FILE) if own else _cache
    entry = cache.get(ticker)
    fresh = bool(entry) and (
        (entry.get("period") or "") >= _expected_latest_period()
        or _fresh(entry))
    if fresh:
        data = dict(entry.get("data") or {})
        chg = data.pop("cn_inst_change_shares", None)
        if data and _num(price) and price > 0 and _num(chg):
            data["cn_inst_net_value"] = int(round(chg * price))
        return data
    try:
        data = _fetch_holders_live(ticker, price=price)
    except Exception:
        return {}
    if data:
        # Cache the raw share change, not the priced value (re-priced
        # on every read); the private key never leaves this module.
        chg = data.pop("_inst_change_shares", None)
        cached = dict(data)
        if _num(chg):
            cached["cn_inst_change_shares"] = chg
        cache[ticker] = {"fetched": date.today().isoformat(),
                         "period": data.get("cn_holders_period"),
                         "data": cached}
        if own:
            _save_cache(HOLDERS_CACHE_FILE, cache)
        if _num(price) and price > 0 and _num(chg):
            data["cn_inst_net_value"] = int(round(chg * price))
    return data


# ---------------------------------------------------------------------------
# Batch attach for cn_scan.enrich_cn_rows
# ---------------------------------------------------------------------------

def attach_cn_holder_data(results, max_workers=5):
    """Attach insider + holder fields to CN dashboard rows in place.

    Only the tickers in `results` are fetched (never the whole
    universe). Fields are merged only when a fetch returns them — a
    name with no insider trades in 90 days simply carries no
    cn_insider_* fields (CN convention: missing = absent)."""
    if not results:
        return results
    ins_cache = _load_cache(INSIDER_CACHE_FILE)
    hold_cache = _load_cache(HOLDERS_CACHE_FILE)
    lock = threading.Lock()

    def work(r):
        ticker = r["ticker"]
        price = r.get("latest") or r.get("close")
        try:
            ins = fetch_cn_insiders(ticker, _cache=ins_cache)
        except Exception:
            ins = {}
        try:
            hold = fetch_cn_holders(ticker, price=price, _cache=hold_cache)
        except Exception:
            hold = {}
        time.sleep(0.1)
        return r, ins, hold

    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        for r, ins, hold in ex.map(work, results):
            with lock:
                r.update(ins)
                r.update(hold)
    _save_cache(INSIDER_CACHE_FILE, ins_cache)
    _save_cache(HOLDERS_CACHE_FILE, hold_cache)
    return results
