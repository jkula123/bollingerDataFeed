#!/usr/bin/env python3
"""Merge intraweek developing Bollinger touches into the weekly dashboard.

John, 2026-12-12: "Can you add intraweek ones to dashboard if found and
make sure they have new tags".

The Wed/Fri intraweek warning runs flag developing touches (latest price
through the closed-week 20-week band) but, until now, those names only
reached the dashboard in Saturday's confirmed scan. This step runs right
after each intraweek warning check and merges the current developing
TOUCHES into the weekly dashboard data file as full enriched rows:

  - Confirmed (Saturday) rows are the untouched base; a ticker already
    confirmed never duplicates — confirmed wins.
  - Developing rows carry `developing: true` (frontend pill:
    "developing" / CN "developing 形成中") and status "touch".
  - NEW (`is_new`) on first appearance in the file only — the existing
    one-refresh semantics. A name still developing on the second
    intraweek run keeps its row (re-enriched at the newer price) but
    loses NEW. Saturday's confirmed dump diffs against the Friday file,
    so a name already shown developing does not get a second NEW when it
    confirms; a name first touching in Friday's session still gets its
    NEW on Saturday.
  - Near (within 2%) names are NOT added as developing rows — touches
    only. The weekly near section stays confirmed-only.
  - A developing name that stops touching by the next intraweek run is
    removed on that run's merge.
  - Saturday's confirmed dump overwrites the file wholesale, so no
    developing residue survives the weekend.

Alert state / chat counts are untouched: this reads the same scan
functions the warning check uses and never writes *_state.json. The
cron runs the push helper after this step (live Pages verification is
inside the helper).

Usage:
  intraweek_dashboard.py us|us-tops|cn|cn-tops [--dry-run]

Weekend runs are a no-op (no partial bar; Saturday's dump owns the
file). If the scan download fails, the merge aborts and the file is
left as-is — a failed scan must never strip developing rows.
"""
import copy
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import bollinger_scan as bs  # noqa: E402
import errcount  # noqa: E402
from state_io import save_json_atomic  # noqa: E402


# ---------------------------------------------------------------------------
# Enrichment (batch form of the dump pipelines, developing rows only)
# ---------------------------------------------------------------------------

def enrich_us_batch(rows, tops=False):
    """dump_weekly_dashboard[_tops] enrichment over a batch of rows.

    Skips the EDGAR validator (observational), signal-scorecard capture
    (Saturday confirmed rows own episodes) and news fetch (developing
    rows start with news=[]; carry-forward is the dumps' job). 13F uses
    the lookup path's cache-preserving merge so a developing-only batch
    cannot shrink the shared 13F cache.
    """
    import lookup_ticker
    import pe_history
    import sankey
    import score_list

    if not rows:
        return rows
    results = bs.enrich_fundamentals(rows)
    results = bs.add_insider_dollars(results)
    results = bs.add_fcf_growth(results)
    lookup_ticker.merge_13f_preserving_cache(results)
    results = pe_history.add_pe_history(results)
    for r in results:
        r.setdefault("pe15y", None)
        r.setdefault("pe15y_years", 0)
        r.setdefault("pe10y", None)
        r.setdefault("pe10y_years", 0)
    results = pe_history.add_fair_value(results)
    results = sankey.add_sankey(results)
    trends = bs.sma4h_trend([r["ticker"] for r in results])
    for r in results:
        if r["ticker"] in trends:
            r["sma4h"] = trends[r["ticker"]]
    ttm = bs.fetch_ttm_high([r["ticker"] for r in results])
    for r in results:
        a = ttm.get(r["ticker"])
        px = r.get("latest") or r.get("close")
        if a and px:
            r["ttm_high"] = a["ttm_high"]
            r["ttm_high_date"] = a["ttm_high_date"]
            r["vs_ttm_high"] = round((px - a["ttm_high"]) / a["ttm_high"] * 100)
            pe = r.get("pe")
            if isinstance(pe, (int, float)) and pe > 0:
                r["pe_ttm_high"] = round(a["ttm_high"] * pe / px, 1)
    pc = bs.fetch_putcall([r["ticker"] for r in results])
    for r in results:
        if r["ticker"] in pc:
            r.update(pc[r["ticker"]])
    sp = bs.fetch_sparkline([r["ticker"] for r in results])
    for r in results:
        if r["ticker"] in sp:
            r["spark"] = sp[r["ticker"]]
    es = bs.fetch_earnings_surprises([r["ticker"] for r in results])
    for r in results:
        if r["ticker"] in es:
            r.update(es[r["ticker"]])
    er = bs.fetch_estimate_revisions([r["ticker"] for r in results])
    for r in results:
        if r["ticker"] in er:
            r.update(er[r["ticker"]])
    ic = bs.fetch_interest_coverage([r["ticker"] for r in results])
    for r in results:
        if r["ticker"] in ic:
            r.update(ic[r["ticker"]])
    sc = bs.fetch_share_change([r["ticker"] for r in results])
    for r in results:
        if r["ticker"] in sc:
            r.update(sc[r["ticker"]])
    results = bs.add_margin_trend(results)
    dc = bs.fetch_day_change([r["ticker"] for r in results])
    for r in results:
        if r["ticker"] in dc:
            r["day_change_pct"] = dc[r["ticker"]]
    score_list.add_trap_opportunity(results)
    score_list.add_burning_cash(results)
    score_list.add_share_flags(results)
    if tops:
        score_list.add_overvalued(results)
    else:
        score_list.add_capitulation(results)
    score_list.add_pe_highlight(results)
    score_list.add_scores(results)
    for r in results:
        r.setdefault("news", [])
    return results


def enrich_cn_batch(rows, tops=False):
    """CN dump enrichment (enrich_cn_rows), no signal capture."""
    import cn_scan

    if not rows:
        return rows
    results = cn_scan.enrich_fundamentals_cn(rows)
    results = cn_scan.enrich_cn_rows(results, monthly=False, tops=tops)
    return results


# ---------------------------------------------------------------------------
# Merge
# ---------------------------------------------------------------------------

def merge_developing(data, intra_rows, enrich_fn, tops=False, today=None):
    """Merge current developing touches into a weekly dashboard dict.

    Pure with respect to `data` (deep-copied). `enrich_fn(rows)` returns
    enriched rows. Returns (new_data, summary dict).
    """
    today = today or datetime.now(SHANGHAI).date()
    data = copy.deepcopy(data)
    prev = data.get("stocks") or []
    prev_tickers = {r["ticker"] for r in prev}
    confirmed = [r for r in prev if not r.get("developing")]
    confirmed_tickers = {r["ticker"] for r in confirmed}
    prev_developing = {r["ticker"] for r in prev if r.get("developing")}

    candidates = [dict(r) for r in intra_rows
                  if r.get("status") == "touch"
                  and r["ticker"] not in confirmed_tickers]
    # Dedupe defensively (scan should not repeat a ticker).
    seen = set()
    uniq = []
    for r in candidates:
        if r["ticker"] not in seen:
            seen.add(r["ticker"])
            uniq.append(r)
    candidates = uniq

    enriched = enrich_fn(candidates) if candidates else []
    developing = []
    for r in enriched:
        r["developing"] = True
        r["status"] = "touch"
        r.pop("is_new", None)
        if r["ticker"] not in prev_tickers:
            r["is_new"] = True
        developing.append(r)

    stocks = confirmed + developing
    stocks = bs.sort_by_pe_desc(stocks) if tops else bs.sort_by_pe(stocks)
    data["stocks"] = stocks
    data["developing_count"] = len(developing)
    data["developing_as_of"] = today.isoformat()
    data["developing_tickers"] = sorted(r["ticker"] for r in developing)

    # Derived ticker lists follow the merged rows (same formulas as the
    # Saturday dumps), so developing names count everywhere confirmed do.
    if tops:
        data["screaming_sells"] = [r["ticker"] for r in stocks
                                   if r.get("overvalued") and r.get("overbought")]
        data["overvalued"] = [r["ticker"] for r in stocks if r.get("overvalued")]
        data["overbought"] = [(r["ticker"], r.get("rsi")) for r in stocks
                              if r.get("overbought")]
    else:
        data["screaming_buys"] = [r["ticker"] for r in stocks
                                  if r.get("undervalued") and r.get("oversold")]
        data["undervalued"] = [r["ticker"] for r in stocks if r.get("undervalued")]
        data["oversold"] = [(r["ticker"], r.get("rsi")) for r in stocks
                            if r.get("oversold")]

    summary = {
        "developing": sorted(r["ticker"] for r in developing),
        "new": sorted(r["ticker"] for r in developing if r.get("is_new")),
        "removed": sorted(prev_developing - {r["ticker"] for r in developing}),
        "confirmed": len(confirmed),
    }
    return data, summary


SURFACES = {
    "us": {
        "file": "dashboard_data.json", "tops": False,
        "scan": lambda: bs.scan_intraweek(bs.build_universe()),
        "enrich": lambda rows: enrich_us_batch(rows, tops=False),
        "err_context": "intraweek",
    },
    "us-tops": {
        "file": "dashboard_data_tops.json", "tops": True,
        "scan": lambda: bs.scan_intraweek_tops(bs.build_universe()),
        "enrich": lambda rows: enrich_us_batch(rows, tops=True),
        "err_context": "intraweek_tops",
    },
    "cn": {
        "file": "dashboard_data_cn.json", "tops": False,
        "scan": None,  # filled in main (cn_scan import is heavier)
        "enrich": lambda rows: enrich_cn_batch(rows, tops=False),
        "err_context": "intraweek",
    },
    "cn-tops": {
        "file": "dashboard_data_cn_tops.json", "tops": True,
        "scan": None,
        "enrich": lambda rows: enrich_cn_batch(rows, tops=True),
        "err_context": "intraweek_tops",
    },
}


def _cn_scan(tops):
    import cn_scan
    tickers = cn_scan.load_cn_universe()
    return (cn_scan.scan_intraweek_tops_cn(tickers) if tops
            else cn_scan.scan_intraweek_cn(tickers))


def run_surface(name, dry_run=False):
    cfg = SURFACES[name]
    today = datetime.now(SHANGHAI).date()
    if today.weekday() >= 5:
        print(f"{name}: weekend — no partial bar, Saturday dump owns "
              f"{cfg['file']}; nothing merged")
        return 0
    path = HERE / cfg["file"]
    data = json.loads(path.read_text())
    errcount.reset()
    intra = _cn_scan(cfg["tops"]) if name.startswith("cn") else cfg["scan"]()
    if errcount.counts().get(cfg["err_context"]):
        print(f"{name}: intraweek scan download failed — merge aborted, "
              f"{cfg['file']} left as-is", file=sys.stderr)
        return 1
    merged, summary = merge_developing(
        data, intra, cfg["enrich"], tops=cfg["tops"], today=today)
    print(f"{name}: {len(summary['developing'])} developing "
          f"({len(summary['new'])} NEW: {', '.join(summary['new']) or '—'}; "
          f"removed: {', '.join(summary['removed']) or '—'}) "
          f"merged into {cfg['file']} over {summary['confirmed']} confirmed rows")
    if dry_run:
        print(f"{name}: dry-run — {cfg['file']} not written")
        return 0
    save_json_atomic(path, merged, indent=1, default=str)
    return 0


def main(argv):
    args = [a for a in argv if a != "--dry-run"]
    dry_run = "--dry-run" in argv
    if len(args) != 1 or args[0] not in SURFACES:
        print(__doc__)
        return 2
    rc = run_surface(args[0], dry_run=dry_run)
    print(errcount.summary_line(), file=sys.stderr)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
