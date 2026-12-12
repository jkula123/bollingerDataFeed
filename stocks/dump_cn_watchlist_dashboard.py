#!/usr/bin/env python3
"""Regenerate the CN Watchlist tab's dashboard data file.

Mirror of dump_watchlist_dashboard.py for the China tier (John,
2026-12-03; spec §28): the CN watchlist is a SEPARATE display-only
list in watchlist_cn.json ({"tickers": [...]}), chat-managed like the
US Watchlist tab — it does not feed the CN Bollinger scans or alerts,
and the scans never write to it.

Each ticker gets a full CN dashboard row via the per-ticker CN lookup
pipeline (lookup_ticker.build_base_row for band/RSI context, then
cn_scan.enrich_fundamentals_cn + cn_scan.enrich_cn_rows — the same
enrichment the CN dumps run), written to
dashboard_data_cn_watchlist.json in the same shape as
dashboard_data_cn.json (rows under "stocks", status "watch"). No news
is pulled for China, and no Short/13F columns exist for A-shares.

Reuse rule (same as the US dump): when a CN weekly tab (Bottoms first,
then Tops) already holds a row for the ticker AND that file's as_of is
the latest close, copy the row instead of pulling the ticker again.

A ticker with too few closed weeks for a 20-week band (e.g. 688825.SS
until its 21st closed week, the Dec 18 close) is PENDING, not a
failure: it stays on the list and joins the tab automatically once
Yahoo has the history — same treatment as ANT on the US side. Its TA
record is unaffected (daily/2H bars are enough for a TA call).

Usage:
  dump_cn_watchlist_dashboard.py
"""
import copy
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bollinger_scan as bs
from state_io import save_json_atomic
import errcount
import cn_scan
import lookup_ticker
import score_list

LIST_FILE = Path(__file__).resolve().parent / "watchlist_cn.json"
OUT = Path(__file__).resolve().parent / "dashboard_data_cn_watchlist.json"

# Chinese short names for watchlist names outside the CSI 300:
# cn_scan only knows constituent names from the CSIndex file, so a
# non-constituent gets no name_cn from enrichment. §28 seeds the
# first four names (002049.SZ is a constituent and gets its name
# from the file; the map is a fallback for it and the source for
# the rest); later entries are chat-added names (John). A future
# chat-added ticker outside the CSI 300 needs its name added here
# (or it renders with the English name only).
NAME_CN = {
    "002049.SZ": "紫光国微",
    "000158.SZ": "常山北明",
    "002122.SZ": "汇洲智能",
    "688825.SS": "长鑫科技",
    "603728.SS": "鸣志电器",
    "300229.SZ": "拓尔思",
    "603477.SS": "巨星农牧",
    "603881.SS": "数据港",
    "300458.SZ": "全志科技",
    "000686.SZ": "东北证券",
    "000767.SZ": "晋控电力",
    "002537.SZ": "海联金汇",
    "603918.SS": "金桥信息",
}


def load_tickers():
    if not LIST_FILE.exists():
        return []
    data = json.loads(LIST_FILE.read_text())
    return [str(t).strip().upper() for t in data.get("tickers", [])
            if str(t).strip()]


def load_reuse_map(as_of_date):
    """CN weekly-tab rows reusable for this run: ticker -> (row, None).

    A file contributes only when its as_of close date IS the latest
    close; Bottoms weekly is applied last so it wins over Tops weekly.
    """
    out = {}
    for fname in ("dashboard_data_cn_tops.json", "dashboard_data_cn.json"):
        p = Path(__file__).resolve().parent / fname
        if not p.exists():
            continue
        try:
            d = json.loads(p.read_text())
        except Exception:
            continue
        if str(d.get("as_of", ""))[:10] != as_of_date.isoformat():
            continue
        for r in d.get("stocks", []):
            out[r["ticker"]] = r
    return out


def main():
    today = datetime.now(SHANGHAI).date()
    read_type = "intra-week" if today.weekday() < 5 else "confirmed"
    as_of_date = cn_scan.latest_cn_close_date()
    tickers = load_tickers()
    reuse = load_reuse_map(as_of_date)
    results = []
    failures = []
    pending = []
    for sym in tickers:
        if sym in reuse:
            row = copy.deepcopy(reuse[sym])
            row["status"] = "watch"
            row.pop("is_new", None)
            row.pop("months_touching", None)
            results.append(row)
            print(f"  {sym}: reused CN weekly row (latest close)")
            continue
        try:
            row = lookup_ticker.build_base_row(sym)
        except lookup_ticker.LookupError as e:
            # Too new for a 20-week band (e.g. 688825.SS until the
            # Dec 18 close) or unknown to Yahoo. Not a failure: the
            # ticker stays on the list and joins the tab automatically
            # once Yahoo has the history.
            pending.append(sym)
            print(f"  {sym}: pending — no usable history yet ({e})")
            continue
        except Exception as e:
            failures.append((sym, str(e)))
            print(f"  {sym}: FAILED — {e}")
            continue
        results.append(row)
        print(f"  {sym}: base row ok")
    if results:
        results = cn_scan.enrich_fundamentals_cn(results)
        results = cn_scan.enrich_cn_rows(results, monthly=False, tops=False, signal_date=as_of_date.isoformat(), source="cn_watchlist")
        for r in results:
            r["status"] = "watch"
            r.pop("news_candidates", None)
            if not r.get("name_cn") and NAME_CN.get(r["ticker"]):
                r["name_cn"] = NAME_CN[r["ticker"]]
    results = bs.sort_by_pe(results)
    # Capitulation pill: inherited from the CN Capitulation section's
    # 3-week retention (the flag itself is print-week-only).
    results = score_list.stamp_capitulation_from_section(results, cn=True)
    indices, indices_date = cn_scan.fetch_indices_cn()
    regime = cn_scan.fetch_regime_cn()
    out = {
        "read_type": read_type,
        "check_date": today.isoformat(),
        "as_of": (as_of_date.isoformat() + " close ("
                  + as_of_date.strftime("%a") + ")"),
        "intraweek": read_type == "intra-week",
        "note": ("CN Watchlist — separate display-only list; updated "
                 "with the CN TA run."),
        "stocks": results,
        "indices": indices,
        "regime": regime,
        "indices_date": indices_date,
        "screaming_buys": [r["ticker"] for r in results
                           if r.get("undervalued") and r.get("oversold")],
        "undervalued": [r["ticker"] for r in results if r.get("undervalued")],
        "oversold": [(r["ticker"], r.get("rsi")) for r in results
                     if r.get("oversold")],
    }
    save_json_atomic(OUT, out, indent=1, ensure_ascii=False)
    print(f"wrote {len(results)} CN watchlist stocks (as of {out['as_of']}) "
          f"to {OUT}")
    if pending:
        print(f"PENDING ({len(pending)}, no usable history yet): "
              + ", ".join(pending))
    if failures:
        print(f"FAILURES ({len(failures)}): "
              + ", ".join(t for t, _ in failures))
        if not results:
            return 1
    return 0


if __name__ == "__main__":
    _rc = main()
    print(errcount.summary_line(), file=sys.stderr)
    sys.exit(_rc)
