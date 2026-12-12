#!/usr/bin/env python3
"""Insider cluster-buying scan (John, 2026-12-06).

Surfaces CONCENTRATED insider buying anywhere in the universe —
not tied to a band touch. The idea: one insider buying is noise;
several converging at once is the informed-money footprint.

US rule (John's criteria): >= 3 DISTINCT insiders with open-market
purchases inside a rolling 30-day window. Data: EDGAR Form 4
filings directly (John upgraded the source 2026-12-06 from the
Yahoo per-transaction feed, which trails filings and
under-reports purchases). A purchase = a non-derivative
transaction with code 'P' (open-market) acquired in the window;
value = shares x price from the filing XML. Spike-verified on
COHR: EDGAR reconstructs 3 buyers / $53,293,152 vs Yahoo's
$53,293,153. Foreign private issuers (GRAB, NVO...) are exempt
from Section 16, so they file no Form 4s and can never appear —
correct behavior, not a gap.

CN rule: >= 3 DISTINCT executives （董监高） with share INCREASES
inside a rolling 90-day window (John's timeframe call: A-share
executives buy under pre-announced plans that drip over months,
so the US 30 days would fake clusters from one person's plan;
the distinct-person count is the real test). Data: Eastmoney
RPT_EXECUTIVE_HOLD_DETAILS — the same feed as the CN insider
columns (cn_holders). Increases only (CHANGE_SHARES > 0).

Membership = the name qualifies on the latest data at run time.
Events: entered / left. Episodes: one ledger row per cluster
completion (the date the 3rd distinct buyer's first purchase
landed), graded at +4 / +8 / +12 weekly closes from the close of
the completion week (forward return only). Members are full
dashboard rows via the shared enrichment (with the scans' reuse
rule); event data rides nested under `cluster_event`.

Usage: cluster_scan.py us|cn   (Saturday crons)
Writes dashboard_data_(cn_)cluster.json and prints a JSON
summary {region, members, entered, left, first_run, scorecard}.
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests
import yfinance as yf

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import bollinger_scan as bs  # noqa: E402
from history_cache import cached_download  # noqa: E402
import cn_holders  # noqa: E402
from squeeze_scan import enrich_cn, enrich_us  # noqa: E402
from state_io import save_json_atomic

MIN_BUYERS = 3
US_WINDOW_DAYS = 30
CN_WINDOW_DAYS = 90
SCORE_HORIZONS = (4, 8, 12)


def _fmt_money(v, sym):
    if v >= 1e6:
        return f"{sym}{v / 1e6:.1f}M"
    if v >= 1e3:
        return f"{sym}{v / 1e3:.0f}K"
    return f"{sym}{v:,.0f}"


def _date_span(ev):
    f = date.fromisoformat(ev["first_buy"])
    l = date.fromisoformat(ev["last_buy"])
    if f == l:
        return f.strftime("%b %d")
    if f.year == l.year and f.month == l.month:
        return f"{f.strftime('%b %d')}–{l.day}"
    return f"{f.strftime('%b %d')} – {l.strftime('%b %d')}"


def _buyer_detail(events):
    """Per-buyer aggregates over the window: shares, value and
    volume-weighted average price, sorted by value desc."""
    agg = {}
    for e in events:
        a = agg.setdefault(e["name"], {"name": e["name"],
                                       "shares": 0, "value": 0.0})
        a["shares"] += e["shares"]
        a["value"] += e["value"]
    out = []
    for a in agg.values():
        a = dict(a)
        a["avg_price"] = (round(a["value"] / a["shares"], 2)
                          if a["shares"] else 0.0)
        a["value"] = round(a["value"], 2)
        out.append(a)
    out.sort(key=lambda a: -a["value"])
    return out


def cluster_tip(ev, region):
    """Pill tooltip for a cluster member (CN: bilingual, house
    style). Summary line, then one line per buyer with their
    average price (John, 2026-12-06). US names arrive ALL CAPS
    from the feed — title-case them; CN names are Chinese
    already."""
    det = ev.get("buyers_detail") or []
    if region == "us":
        lines = [f"Cluster buying: {ev['buyers']} insiders bought "
                 f"{_fmt_money(ev['total_value'], '$')} "
                 f"({ev['total_shares']:,} sh), {_date_span(ev)}"]
        for b in det:
            lines.append(f"· {b['name'].title()} — avg "
                         f"${b['avg_price']:,.2f} · "
                         f"{b['shares']:,} sh")
        return "\n".join(lines)
    en = [f"Cluster buying: {ev['buyers']} executives increased "
          f"holdings by {_fmt_money(ev['total_value'], '¥')} "
          f"({ev['total_shares']:,} sh), {_date_span(ev)}"]
    for b in det:
        en.append(f"· {b['name']} — avg ¥{b['avg_price']:,.2f} · "
                  f"{b['shares']:,} sh")
    zh = [f"集中增持：{ev['buyers']}位高管增持 "
          f"{_fmt_money(ev['total_value'], '¥')}"
          f"（{ev['total_shares']:,}股），{_date_span(ev)}"]
    for b in det:
        zh.append(f"· {b['name']} — 均价 ¥{b['avg_price']:,.2f} · "
                  f"{b['shares']:,}股")
    return "\n".join(en) + "\n" + "\n".join(zh)


# ------------------------------------------------------------------
# US: EDGAR Form 4 filings
# ------------------------------------------------------------------

import threading  # noqa: E402
import time  # noqa: E402
import xml.etree.ElementTree as ET  # noqa: E402

_EDGAR_UA = {"User-Agent": "Strider Research research@example.com"}
_throttle_lock = threading.Lock()
_last_req = [0.0]


def _sec_get(url, timeout=30):
    """SEC fair access: <= 10 req/s. Global ~0.13s spacing."""
    with _throttle_lock:
        wait = 0.13 - (time.time() - _last_req[0])
        if wait > 0:
            time.sleep(wait)
        _last_req[0] = time.time()
    r = requests.get(url, headers=_EDGAR_UA, timeout=timeout)
    r.raise_for_status()
    return r


def _cik_map():
    m = _sec_get("https://www.sec.gov/files/company_tickers.json").json()
    return {v["ticker"]: str(v["cik_str"]) for v in m.values()}


def _form4_buys(cik, start, end):
    """All open-market purchase events (code 'P', acquired) with
    transaction dates in [start, end] from the issuer's recent
    Form 4 filings. Returns [{name, date, shares, value}]."""
    sub = _sec_get(
        f"https://data.sec.gov/submissions/CIK{cik.zfill(10)}.json"
    ).json()
    rec = sub["filings"]["recent"]
    file_from = start - timedelta(days=2)  # filings lag trades ~2d
    events = []
    for i in range(len(rec["form"])):
        if rec["form"][i] != "4":
            continue
        if rec["filingDate"][i] < file_from.isoformat():
            continue
        acc = rec["accessionNumber"][i].replace("-", "")
        doc = rec["primaryDocument"][i].replace("xslF345X06/", "")
        if not doc.endswith(".xml"):
            continue
        url = (f"https://www.sec.gov/Archives/edgar/data/"
               f"{int(cik)}/{acc}/{doc}")
        try:
            root = ET.fromstring(_sec_get(url).content)
        except Exception:
            continue
        owner = (root.findtext(
            ".//reportingOwner/reportingOwnerId/rptOwnerName") or "")
        owner = " ".join(owner.split()).upper()
        if not owner:
            continue
        for tx in root.iter("nonDerivativeTransaction"):
            if (tx.findtext("transactionCoding/transactionCode")
                    or "") != "P":
                continue
            if (tx.findtext(
                    "transactionAmounts/"
                    "transactionAcquiredDisposedCode/value")
                    or "A") != "A":
                continue
            raw = tx.findtext("transactionDate/value") or ""
            try:
                d = date.fromisoformat(raw)
            except ValueError:
                continue
            if d < start or d > end:
                continue
            try:
                sh = float(tx.findtext(
                    "transactionAmounts/transactionShares/value") or 0)
                pr = float(tx.findtext(
                    "transactionAmounts/transactionPricePerShare/value")
                    or 0)
            except ValueError:
                continue
            if sh <= 0:
                continue
            events.append({"name": owner, "date": d,
                           "shares": int(sh), "value": sh * pr})
    return events


def us_clusters(tickers, end):
    start = end - timedelta(days=US_WINDOW_DAYS)
    ciks = _cik_map()
    found = {}

    def work(sym):
        cik = ciks.get(sym)
        if not cik:
            return sym, []
        try:
            return sym, _form4_buys(cik, start, end)
        except Exception as e:
            print(f"  {sym}: EDGAR fetch failed {e}", file=sys.stderr)
            return sym, []

    with ThreadPoolExecutor(max_workers=6) as ex:
        for sym, events in ex.map(work, tickers):
            if not events:
                continue
            events.sort(key=lambda e: e["date"])
            seen, completion = set(), None
            for e in events:
                seen.add(e["name"])
                if completion is None and len(seen) >= MIN_BUYERS:
                    completion = e["date"]
            if completion is None:
                continue
            found[sym] = {
                "buyers": len(seen),
                "names": sorted(seen),
                "buyers_detail": _buyer_detail(events),
                "total_value": sum(e["value"] for e in events),
                "total_shares": sum(e["shares"] for e in events),
                "first_buy": str(events[0]["date"]),
                "last_buy": str(events[-1]["date"]),
                "completion_date": str(completion),
                "window_days": US_WINDOW_DAYS,
            }
    return found


# ------------------------------------------------------------------
# CN: Eastmoney executive-hold details
# ------------------------------------------------------------------

def _cn_events(ticker, end):
    """Buy events (share increases) in the trailing window for one
    ticker, from RPT_EXECUTIVE_HOLD_DETAILS — same request shape
    as cn_holders._fetch_insiders_live, but returns the raw buy
    events instead of the aggregate."""
    code, _ = cn_holders._split_ticker(ticker)
    cutoff = end - timedelta(days=CN_WINDOW_DAYS)
    events = []
    page = 1
    while page <= 5:
        params = {
            "reportName": "RPT_EXECUTIVE_HOLD_DETAILS", "columns": "ALL",
            "filter": f'(SECURITY_CODE="{code}")',
            "pageNumber": page, "pageSize": 500,
            "sortColumns": "CHANGE_DATE", "sortTypes": "-1",
            "source": "WEB", "client": "WEB",
        }
        r = requests.get(cn_holders._API, params=params,
                         headers=cn_holders._UA, timeout=30)
        r.raise_for_status()
        rows = (r.json().get("result") or {}).get("data") or []
        if not rows:
            break
        oldest = None
        for row in rows:
            raw = (row.get("CHANGE_DATE") or "")[:10]
            try:
                d = date.fromisoformat(raw)
            except ValueError:
                continue
            oldest = d if oldest is None else min(oldest, d)
            if d < cutoff or d > end:
                continue
            shares = row.get("CHANGE_SHARES")
            if not cn_holders._num(shares) or shares <= 0:
                continue
            amount = row.get("CHANGE_AMOUNT")
            price = row.get("AVERAGE_PRICE")
            if cn_holders._num(amount):
                value = float(amount)
            elif cn_holders._num(price):
                value = float(shares) * float(price)
            else:
                value = 0.0
            events.append({
                "name": str(row.get("PERSON_NAME") or "").strip(),
                "date": d, "shares": int(shares), "value": value,
            })
        if oldest is not None and oldest < cutoff:
            break
        page += 1
    return events


def cn_clusters(tickers, end):
    found = {}

    def work(tk):
        try:
            return tk, _cn_events(tk, end)
        except Exception as e:
            print(f"  {tk}: CN fetch failed {e}", file=sys.stderr)
            return tk, []

    with ThreadPoolExecutor(max_workers=6) as ex:
        for tk, events in ex.map(work, tickers):
            if not events:
                continue
            events.sort(key=lambda e: e["date"])
            seen, completion = set(), None
            for e in events:
                if e["name"]:
                    seen.add(e["name"])
                if completion is None and len(seen) >= MIN_BUYERS:
                    completion = e["date"]
            if completion is None:
                continue
            found[tk] = {
                "buyers": len(seen),
                "names": sorted(seen),
                "buyers_detail": _buyer_detail(events),
                "total_value": sum(e["value"] for e in events),
                "total_shares": sum(e["shares"] for e in events),
                "first_buy": str(events[0]["date"]),
                "last_buy": str(events[-1]["date"]),
                "completion_date": str(completion),
                "window_days": CN_WINDOW_DAYS,
            }
    return found


# ------------------------------------------------------------------
# Scorecard
# ------------------------------------------------------------------

def score_ledger(ledger_file):
    if not ledger_file.exists():
        return {"episodes": 0, "horizons": {}}
    rows = [json.loads(x) for x in
            ledger_file.read_text().splitlines() if x.strip()]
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
                    closes, _d = bs.drop_incomplete_week(closes)
                    dates = [str(x.date()) for x in closes.index]
                    # entry bar = the weekly bar containing the
                    # completion date (bars are Monday-dated)
                    cand = [i for i, ds in enumerate(dates)
                            if ds <= r["completion_date"]]
                    if not cand:
                        continue
                    idx = cand[-1]
                    r["entry_close"] = round(float(closes.iloc[idx]), 2)
                    for hz in SCORE_HORIZONS:
                        if (r.get(f"ret_{hz}w") is None
                                and idx + hz < len(closes)):
                            r[f"ret_{hz}w"] = round(
                                (float(closes.iloc[idx + hz])
                                 / r["entry_close"] - 1) * 100, 1)
                except Exception:
                    continue
            ledger_file.write_text(
                "".join(json.dumps(r, ensure_ascii=False) + "\n"
                        for r in rows))
    horizons = {}
    for hz in SCORE_HORIZONS:
        done = [r for r in rows if r.get(f"ret_{hz}w") is not None]
        if done:
            rets = sorted(r[f"ret_{hz}w"] for r in done)
            horizons[f"{hz}w"] = {
                "matured": len(done),
                "median_ret": rets[len(rets) // 2],
                "win_rate": round(
                    sum(1 for x in rets if x > 0) / len(rets) * 100)}
    return {"episodes": len(rows), "horizons": horizons}


# ------------------------------------------------------------------

def main():
    region = sys.argv[1] if len(sys.argv) > 1 else "us"
    assert region in ("us", "cn")
    today = date.today()
    if region == "us":
        tickers = [t for t in bs.build_universe()
                   if t not in bs.EXCLUDE_BROKEN_HISTORY]
        found = us_clusters(tickers, today)
        enrich = enrich_us
        state_file = BASE / "cluster_state.json"
        out_file = BASE / "dashboard_data_cluster.json"
        ledger_file = BASE / "cluster_ledger.jsonl"
        read_type = "weekly-cluster-buying"
    else:
        uni = json.loads((BASE / "cn_universe.json").read_text())
        tickers = list(uni["tickers"])
        found = cn_clusters(tickers, today)
        enrich = enrich_cn
        state_file = BASE / "cluster_state_cn.json"
        out_file = BASE / "dashboard_data_cn_cluster.json"
        ledger_file = BASE / "cluster_ledger_cn.jsonl"
        read_type = "weekly-cluster-buying-cn"

    members = []
    for tk, ev in found.items():
        p = {"ticker": tk, "as_of": ev["last_buy"]}
        try:
            row = enrich(p)
        except Exception as e:
            print(f"  enrich failed {tk}: {e}", file=sys.stderr)
            row = {}
        if not row:
            continue
        out = dict(row)
        out.pop("news_candidates", None)
        out["ticker"] = tk
        out["status"] = "cluster"
        out["cluster_event"] = ev
        out["cluster_tip"] = cluster_tip(ev, region)
        members.append(out)
    members.sort(key=lambda r: -r["cluster_event"]["total_value"])

    prev = {}
    if state_file.exists():
        try:
            prev = json.loads(state_file.read_text()).get("members") or {}
        except Exception:
            prev = {}
    first_run = not state_file.exists()
    now_map = {r["ticker"]: r["cluster_event"] for r in members}
    entered = ([] if first_run else
               [tk for tk in now_map if tk not in prev])
    left = ([] if first_run else
            [{"ticker": tk} for tk in prev if tk not in now_map])
    state_file.write_text(json.dumps(
        {"as_of": today.isoformat(), "members": now_map},
        indent=1, ensure_ascii=False))

    seen = set()
    if ledger_file.exists():
        for x in ledger_file.read_text().splitlines():
            if x.strip():
                r = json.loads(x)
                seen.add((r["ticker"], r["completion_date"]))
    new_rows = []
    for tk, ev in now_map.items():
        if (tk, ev["completion_date"]) in seen:
            continue
        if tk in prev and not first_run:
            continue  # continuing member, episode already recorded
        new_rows.append({
            "ticker": tk, "completion_date": ev["completion_date"],
            "buyers": ev["buyers"], "total_value": ev["total_value"],
            "first_buy": ev["first_buy"], "last_buy": ev["last_buy"]})
    if new_rows:
        with ledger_file.open("a") as f:
            for r in new_rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    scorecard = score_ledger(ledger_file)
    import signal_scorecard
    signal_scorecard.sync_legacy_ledgers()

    out = {"read_type": read_type, "region": region,
           "check_date": today.isoformat(), "stocks": members}
    save_json_atomic(out_file, out, indent=1, ensure_ascii=False)
    summary = {"region": region,
               "funnel": {"universe": len(tickers),
                          "members": len(members)},
               "members": [r["ticker"] for r in members],
               "entered": entered, "left": left,
               "first_run": first_run, "scorecard": scorecard}
    print(json.dumps(summary, ensure_ascii=False))
    return summary


if __name__ == "__main__":
    main()
