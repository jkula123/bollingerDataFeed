#!/usr/bin/env python3
"""13F top-investor moves for the Bollinger dashboard.

Tracks a fixed list of famous active managers (CIKs verified against SEC
EDGAR, Nov 2026), fetches each manager's two most recent 13F-HR filings,
and computes major position changes for a given set of tickers.

Major move = new position, full exit, or a change worth > $100M or > 25%
of the prior position (dollar size at the quarter-end close). New/exit
positions must be worth at least $10M to count. Options (put/call rows)
and principal-amount rows are excluded; duplicate CUSIP rows (voting
authority splits) are summed.

Holdings are cached by accession under thirteenf_cache/ (filings are
immutable once filed). The computed moves live in thirteenf_data.json and
are reused while they still cover the latest filed quarter.

Usage:
  thirteenf.py TICKER [TICKER ...]   # print major moves as JSON
"""
import json
import sys
import time
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests
import xml.etree.ElementTree as ET
import yfinance as yf

HERE = Path(__file__).resolve().parent
CACHE_DIR = HERE / "thirteenf_cache"
CUSIP_MAP = HERE / "cusip_map.json"
DATA_FILE = HERE / "thirteenf_data.json"
UA = {"User-Agent": "Strider Research research@example.com",
      "Accept": "application/json"}

# CIKs verified against data.sec.gov/submissions, 2026-11-19. All 15 filed
# a 13F-HR for Q3 2026 (period 2026-09-30). Dropped: Scion Asset Management
# (no 13F since Q3 2025).
MANAGERS = [
    {"key": "brk", "label": "Buffett", "fund": "Berkshire Hathaway", "cik": "1067983"},
    {"key": "ackman", "label": "Ackman", "fund": "Pershing Square", "cik": "2026053",
     "note": "holdings reported by public parent Pershing Square Inc. since Q2 2026"},
    {"key": "tiger", "label": "Tiger", "fund": "Tiger Global", "cik": "1167483"},
    {"key": "coatue", "label": "Coatue", "fund": "Coatue Management", "cik": "1135730"},
    {"key": "lonepine", "label": "Lone Pine", "fund": "Lone Pine Capital", "cik": "1061165"},
    {"key": "viking", "label": "Viking", "fund": "Viking Global", "cik": "1103804"},
    {"key": "thirdpoint", "label": "Third Point", "fund": "Third Point", "cik": "1040273"},
    {"key": "tepper", "label": "Tepper", "fund": "Appaloosa", "cik": "1656456"},
    {"key": "druck", "label": "Druckenmiller", "fund": "Duquesne Family Office", "cik": "1536411"},
    {"key": "einhorn", "label": "Einhorn", "fund": "Greenlight (DME Capital)", "cik": "1489933",
     "note": "Greenlight files via DME Capital Management since 2024"},
    {"key": "soros", "label": "Soros", "fund": "Soros Fund Management", "cik": "1029160"},
    {"key": "klarman", "label": "Klarman", "fund": "Baupost Group", "cik": "1061768"},
    {"key": "elliott", "label": "Elliott", "fund": "Elliott Investment Management", "cik": "1791786"},
    {"key": "d1", "label": "D1", "fund": "D1 Capital Partners", "cik": "1747057"},
    {"key": "cohen", "label": "Cohen", "fund": "Point72", "cik": "1603466",
     "note": "multi-manager pod shop; aggregated book, less of a single-thesis signal"},
]

MAJOR_DOLLARS = 100_000_000   # adds/trims above this are major
MAJOR_PCT = 0.25              # ... or above 25% of the prior position
NEW_EXIT_MIN = 10_000_000     # new/exit positions must be worth at least this

# Foreign-issuer CUSIPs OpenFIGI does not cover at all (verified Nov 2026
# against the Q3 2026 13F filings; the issuers are US-listed ADRs/ordinaries).
CUSIP_OVERRIDES = {
    "G7997R103": "STX",    # Seagate Technology Holdings plc (Ireland)
    "G29183103": "ETN",    # Eaton Corporation plc (Ireland)
    "N07059210": "ASML",   # ASML Holding N.V. (Netherlands)
    "N97284108": "NBIS",   # Nebius Group N.V. (Netherlands)
    "G8267P108": "SW",     # Smurfit Westrock plc (Ireland)
}


def quarter_label(period):
    y, m, _ = (int(x) for x in period.split("-"))
    return f"Q{(m - 1) // 3 + 1} {y}"


def sec_get(url, timeout=30):
    time.sleep(0.15)  # stay well under EDGAR's 10 req/s guidance
    r = requests.get(url, headers=UA, timeout=timeout)
    r.raise_for_status()
    return r


def latest_periods(cik):
    """Two most recent 13F periods, with every filing per period.

    Returns [(period, [(accession, form, filed), ...]), ...] newest first,
    each period's filings sorted by filed date (original first). Amendments
    are kept alongside the original; how they apply is decided by
    period_holdings(), not here.
    """
    d = sec_get(f"https://data.sec.gov/submissions/CIK{cik.zfill(10)}.json").json()
    by_period = {}
    forms = d["filings"]["recent"]
    for f, acc, filed, rep in zip(forms["form"], forms["accessionNumber"],
                                  forms["filingDate"], forms["reportDate"]):
        if f not in ("13F-HR", "13F-HR/A") or not rep:
            continue
        by_period.setdefault(rep, []).append((acc, f, filed))
    out = []
    for rep, fl in by_period.items():
        fl.sort(key=lambda x: x[2])
        out.append((rep, fl))
    out.sort(key=lambda x: x[0], reverse=True)
    return out[:2]


def amendment_type(cik, accession):
    """'NEW HOLDINGS' or 'RESTATEMENT' for a 13F-HR/A, else None."""
    acc_nodash = accession.replace("-", "")
    base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc_nodash}"
    try:
        root = ET.fromstring(sec_get(base + "/primary_doc.xml").content)
    except Exception:
        return None
    for el in root.iter():
        if _local(el.tag) == "amendmentType" and el.text:
            return el.text.strip().upper()
    return None


def period_holdings(cik, filings):
    """Holdings for one period, applying amendments correctly.

    The original 13F-HR is the base. A RESTATEMENT amendment replaces it;
    a NEW HOLDINGS amendment only adds holdings the original omitted, so
    its rows are merged in. (Treating a NEW HOLDINGS /A as a replacement
    falsely turns every original holding into a NEW position next quarter
    -- Pershing Square Q2 2026, Nov 2026.)
    """
    holdings = {}
    for acc, form, _filed in filings:
        h = fetch_holdings(cik, acc)
        if form == "13F-HR":
            holdings = dict(h)
        else:
            at = amendment_type(cik, acc)
            if at == "RESTATEMENT":
                holdings = dict(h)
            else:
                if at != "NEW HOLDINGS":
                    print(f"warning: {cik} {acc} amendment type {at!r}, "
                          "merging instead of replacing", file=sys.stderr)
                for c, sh in h.items():
                    holdings[c] = holdings.get(c, 0) + sh
    return holdings


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _child_text(el, name):
    for ch in el:
        if _local(ch.tag) == name and ch.text:
            return ch.text.strip()
    return None


def _descendant_text(el, name):
    for sub in el.iter():
        if _local(sub.tag) == name and sub.text:
            return sub.text.strip()
    return None


def fetch_holdings(cik, accession):
    """CUSIP -> shares for one 13F-HR filing (long shares only, cached)."""
    CACHE_DIR.mkdir(exist_ok=True)
    cache = CACHE_DIR / f"{cik}_{accession}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    acc_nodash = accession.replace("-", "")
    base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc_nodash}"
    idx = sec_get(base + "/index.json").json()
    names = [it["name"] for it in idx["directory"]["item"]
             if it["name"].lower().endswith(".xml")]
    cands = [n for n in names if n.lower() != "primary_doc.xml"]
    if not cands:
        cands = ["primary_doc.xml"]
    # prefer an obvious information-table file, else the only other xml
    cands.sort(key=lambda n: (0 if "infotable" in n.lower() else 1, n))
    holdings = {}
    for name in cands:
        try:
            root = ET.fromstring(sec_get(base + "/" + name).content)
        except Exception:
            continue
        for row in root.iter():
            if _local(row.tag) != "infoTable":
                continue
            cusip = _child_text(row, "cusip")
            sh = _descendant_text(row, "sshPrnamt")
            typ = _descendant_text(row, "sshPrnamtType")
            putcall = _child_text(row, "putCall")
            if not cusip or not sh or typ != "SH" or putcall:
                continue
            try:
                holdings[cusip.strip()] = holdings.get(cusip.strip(), 0) + int(float(sh))
            except ValueError:
                continue
        if holdings:
            break
    if holdings:
        cache.write_text(json.dumps(holdings))
    else:
        # never cache an empty parse: a failed parse cached as {} would
        # silently turn every prior holding into an EXIT (Viking Q3 2026)
        print(f"warning: no holdings parsed for {cik} {accession}",
              file=sys.stderr)
    return holdings


def cusip_to_ticker(cusips):
    """CUSIP -> ticker via OpenFIGI (cached in cusip_map.json).

    Maps in the CUSIP -> ticker direction because OpenFIGI's TICKER lookup
    does not return CUSIPs, while its ID_CUSIP lookup returns the ticker.
    Only US-exchange tickers are kept. OpenFIGI returns several listings
    per CUSIP (foreign venues first for some names), so every result is
    scanned for a US exchange code (FIGI codes starting with "U") instead
    of trusting the first row. The unauthenticated tier allows 10
    mapping jobs per request and 25 requests/minute, so batches are small
    and paced; results are cached, so this cost is mostly one-time.
    """
    known = json.loads(CUSIP_MAP.read_text()) if CUSIP_MAP.exists() else {}
    known.update(CUSIP_OVERRIDES)
    missing = [c for c in sorted(set(cusips)) if c not in known]

    def _map_batch(batch):
        try:
            r = requests.post("https://api.openfigi.com/v3/mapping",
                              headers={"Content-Type": "application/json"},
                              json=batch, timeout=30)
        except Exception as e:
            print(f"OpenFIGI request failed: {e}", file=sys.stderr)
            return []
        if r.status_code == 413 and len(batch) > 1:
            mid = len(batch) // 2
            return _map_batch(batch[:mid]) + _map_batch(batch[mid:])
        if r.status_code != 200:
            print(f"OpenFIGI HTTP {r.status_code}: {r.text[:120]}",
                  file=sys.stderr)
            return []
        try:
            return r.json()
        except Exception:
            print("OpenFIGI returned non-JSON", file=sys.stderr)
            return []

    for i in range(0, len(missing), 10):
        chunk = missing[i:i + 10]
        batch = [{"idType": "ID_CUSIP", "idValue": c} for c in chunk]
        res = _map_batch(batch)
        for c, item in zip(chunk, res):
            t = None
            for data in item.get("data") or []:
                if (data.get("exchCode") or "").startswith("U") and data.get("ticker"):
                    t = data["ticker"]
                    break
            known[c] = t  # None remembered too, so failures are not retried
        if i + 10 < len(missing):
            time.sleep(2.5)  # OpenFIGI free tier: 25 req/min unauthenticated
    if missing:
        CUSIP_MAP.write_text(json.dumps(known, indent=1, sort_keys=True))
    return {c: known[c] for c in cusips if known.get(c)}


def quarter_end_prices(tickers, period):
    """Close on the last trading day on/before the quarter-end date."""
    end = date.fromisoformat(period) + timedelta(days=5)
    start = date.fromisoformat(period) - timedelta(days=12)
    try:
        data = yf.download(tickers, start=start.isoformat(), end=end.isoformat(),
                           interval="1d", auto_adjust=False, progress=False,
                           threads=False)
        closes = data["Close"]
    except Exception:
        return {}
    if isinstance(closes, pd.Series):
        closes = closes.to_frame()
    closes = closes.dropna(how="all")
    if closes.empty:
        return {}
    last = closes.iloc[-1]
    return {t: float(last[t]) for t in tickers
            if t in last.index and pd.notna(last[t])}


def build_moves(tickers):
    """Major 13F moves for the given tickers. Returns the data dict."""
    tickers = sorted(set(tickers))
    # latest periods per manager (cheap submissions checks)
    periods = {}
    for m in MANAGERS:
        try:
            p = latest_periods(m["cik"])
        except Exception:
            p = []
        if len(p) >= 2:
            periods[m["key"]] = p
    if not periods:
        raise RuntimeError("no manager 13F periods found")
    latest = Counter(p[0][0] for p in periods.values()).most_common(1)[0][0]
    # fast path: cached data already covers this quarter and these tickers
    if DATA_FILE.exists():
        try:
            cached = json.loads(DATA_FILE.read_text())
            if (cached.get("period") == latest
                    and set(tickers) <= set(cached.get("tickers", []))):
                return cached
        except Exception:
            pass
    # first pass: per-manager changed CUSIPs (old vs new shares differ)
    changes = {}
    mgr_info = []
    for m in MANAGERS:
        p = periods.get(m["key"])
        if not p:
            mgr_info.append({**m, "period": None, "filed": None, "status": "unavailable"})
            continue
        (per_new, fl_new), (per_old, fl_old) = p[0], p[1]
        filed_new = max(f for _, _, f in fl_new)
        try:
            new_h = period_holdings(m["cik"], fl_new)
            old_h = period_holdings(m["cik"], fl_old)
        except Exception:
            mgr_info.append({**m, "period": per_new, "filed": filed_new,
                             "status": "fetch failed"})
            continue
        mgr_info.append({**m, "period": per_new, "filed": filed_new, "status": "ok"})
        ch = {}
        for cusip in set(new_h) | set(old_h):
            old, new = old_h.get(cusip, 0), new_h.get(cusip, 0)
            if old != new:
                ch[cusip] = (old, new)
        changes[m["key"]] = (m, per_new, ch)
    # map only the changed CUSIPs to tickers, then keep dashboard tickers
    all_changed = set()
    for _, _, ch in changes.values():
        all_changed.update(ch)
    c2t = cusip_to_ticker(all_changed)
    prices = quarter_end_prices(tickers, latest)
    wanted = set(tickers)
    moves = {}
    for key, (m, per_new, ch) in changes.items():
        for cusip, (old, new) in ch.items():
            t = c2t.get(cusip)
            if t is None or t not in wanted or t not in prices:
                continue
            price = prices[t]
            if old == 0:
                dollars = new * price
                if dollars < NEW_EXIT_MIN:
                    continue
                action, pct = "NEW", None
            elif new == 0:
                dollars = -old * price
                if -dollars < NEW_EXIT_MIN:
                    continue
                action, pct = "EXIT", None
            else:
                dollars = (new - old) * price
                pct = round((new - old) / old * 100, 1)
                if abs(dollars) < MAJOR_DOLLARS and abs(pct) < MAJOR_PCT * 100:
                    continue
                action = "ADD" if dollars > 0 else "TRIM"
            moves.setdefault(t, []).append({
                "mgr": m["label"], "action": action,
                "shares": new - old, "dollars": round(dollars),
                "pct": pct, "period": per_new,
            })
    for t in moves:
        moves[t].sort(key=lambda mv: abs(mv["dollars"]), reverse=True)
    data = {
        "generated": date.today().isoformat(),
        "period": latest,
        "quarter": quarter_label(latest),
        "tickers": tickers,
        "managers": mgr_info,
        "moves": moves,
    }
    DATA_FILE.write_text(json.dumps(data, indent=1))
    return data


def merge_moves(results):
    """Attach f13_moves / f13_net_dollars to dashboard rows. Returns quarter."""
    tickers = [r["ticker"] for r in results]
    try:
        data = build_moves(tickers)
    except Exception as e:
        print(f"13F enrichment failed: {e}", file=sys.stderr)
        for r in results:
            r["f13_moves"] = []
            r["f13_net_dollars"] = 0
        return None
    for r in results:
        mv = data["moves"].get(r["ticker"], [])
        r["f13_moves"] = mv
        r["f13_net_dollars"] = sum(m["dollars"] for m in mv)
    return data["quarter"]


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: thirteenf.py TICKER [TICKER ...]", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(build_moves(sys.argv[1:]), indent=1))
