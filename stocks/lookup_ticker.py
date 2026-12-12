#!/usr/bin/env python3
"""One-ticker lookup for the Bollinger dashboard.

Builds a single dashboard row — identical in schema to the rows the card1
card builders consume — for any ticker, not just the 284 on the band lists.
When John gives a ticker in chat, this is the script that pulls all of its
data so the card (front + flip back + news) can render for it.

Reuses the dump pipeline verbatim (dump_weekly_dashboard.py order):
base row from weekly bars -> enrich_fundamentals -> insider dollars ->
FCF growth -> 13F merge -> P/E history -> 4H SMA -> TTM high -> put/call
-> sparkline -> earnings surprises -> interest coverage -> share change
-> margin trend -> day change -> trap/opportunity -> burning cash ->
share flags -> scores -> news. Skips the EDGAR earnings validator
(observational only) and mark_new (no NEW badges on lookups).

Usage:
  lookup_ticker.py TICKER

Writes lookup_<TICKER>.json (the single row) and upserts the row into
lookup_data.json (top-level "stocks", newest first, deduped by ticker,
capped at 20). Read-only with respect to alert state and the four
dashboard JSONs; never pushes to GitHub (the dashboard Lookup shelf
comes later). Exit 0 on success, 1 on lookup failure, 2 on bad usage.
"""
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bollinger_scan as bs
import news
import pe_history
import sankey
import score_list
import thirteenf

HERE = Path(__file__).resolve().parent
LOOKUP_FILE = HERE / "lookup_data.json"
LOOKUP_CAP = 20


class LookupError(Exception):
    pass


def _split_partial(closes, volumes):
    """Split weekly bars into (closed bars, closed volumes, partial close).

    yfinance weekly bars are Monday-dated; on Mon-Fri the last bar is the
    in-progress week, so the band/RSI use closed weeks only while the
    latest price comes from the partial bar. Mirrors drop_incomplete_week
    but keeps the partial close instead of discarding it.
    """
    today = date.today()
    monday_this_week = today - timedelta(days=today.weekday())
    if (not closes.empty and closes.index[-1].date() >= monday_this_week
            and today.weekday() < 5):
        return closes.iloc[:-1], volumes.iloc[:-1], float(closes.iloc[-1])
    return closes, volumes, None


def _series(data, col):
    s = data[col]
    if isinstance(s, pd.DataFrame):
        s = s.iloc[:, 0]
    return s.dropna()


def build_base_row(sym):
    """Band context + RSI + volume for one ticker, from 2y of weekly bars.

    Same closed-bars discipline as the scans: the band, streak and RSI are
    computed from closed weeks only; `latest` is the partial week's close
    when the week is in progress, else the last closed close. status is
    always "lookup" — the card doesn't display band values, but the row
    stays complete. Raises LookupError for unknown tickers (no history),
    tickers with too little history for a 20-week band, or degenerate
    bands.
    """
    try:
        data = bs.yf.download(sym, period="2y", interval="1wk",
                              auto_adjust=False, progress=False, threads=False)
    except Exception as e:
        raise LookupError(f"weekly download failed for {sym}: {e}")
    if data is None or data.empty:
        raise LookupError(f"no weekly history for {sym} — unknown ticker?")
    closes = _series(data, "Close")
    volumes = _series(data, "Volume")
    closed, closed_vol, partial_close = _split_partial(closes, volumes)
    if len(closed) < bs.BB_PERIOD + 1:
        # Yahoo sometimes truncates a ticker's weekly history; rebuild the
        # weeks from daily bars, exactly like the scans do.
        fb_c, fb_v = bs.weekly_bars_from_daily(sym)
        if fb_c is None:
            raise LookupError(
                f"{sym} has only {len(closed)} closed weeks — need "
                f"{bs.BB_PERIOD + 1} for a 20-week band")
        closed, closed_vol, partial_close = _split_partial(fb_c, fb_v)
        if len(closed) < bs.BB_PERIOD + 1:
            raise LookupError(
                f"{sym} has only {len(closed)} closed weeks — need "
                f"{bs.BB_PERIOD + 1} for a 20-week band")
    sma, lower = bs.bollinger_lower(closed)
    _, upper = bs.bollinger_upper(closed)
    last_closed = float(closed.iloc[-1])
    latest = partial_close if partial_close is not None else last_closed
    lb = float(lower.iloc[-1])
    mid = float(sma.iloc[-1])
    ub = float(upper.iloc[-1])
    if pd.isna(lb) or lb <= 0:
        raise LookupError(f"{sym}: degenerate Bollinger band (lower {lb})")
    dist_pct = (latest - lb) / lb * 100
    if latest <= lb:
        streak = bs.touch_streak(closed, lower) + (1 if partial_close is not None else 0)
    else:
        streak = 0
    rsi, rsi_prev, rsi_dir = bs.rsi_with_direction(closed)
    return {
        "ticker": sym,
        "status": "lookup",
        "close": round(last_closed, 2),
        "latest": round(latest, 2),
        "week_of": closed.index[-1].date().isoformat(),
        "mid": round(mid, 2),
        "lower": round(lb, 2),
        "upper": round(ub, 2),
        "dist_to_lower_pct": round(dist_pct, 1),
        "weeks_touching": streak,
        "rsi": rsi,
        "rsi_prev": rsi_prev,
        "rsi_dir": rsi_dir,
        "oversold": rsi is not None and rsi < 30,
        "vol_ratio": bs.volume_ratio(closed_vol),
    }


def merge_13f_preserving_cache(results):
    """thirteenf.merge_moves without shrinking the shared 13F cache.

    build_moves rewrites thirteenf_data.json with only the tickers it was
    asked for, so a lookup would leave the cache covering just that ticker
    and force the next dump into a full EDGAR rebuild. Snapshot the cache
    first; when the period matches, write back the union of tickers and
    moves instead. On a quarter rollover (periods differ) the new cache
    stands and the next dump rebuilds, which is the correct behaviour.
    """
    cache = thirteenf.DATA_FILE
    before = None
    if cache.exists():
        try:
            before = json.loads(cache.read_text())
        except Exception:
            before = None
    quarter = thirteenf.merge_moves(results)
    if before is None:
        return quarter
    try:
        after = json.loads(cache.read_text())
    except Exception:
        return quarter
    if before.get("period") != after.get("period"):
        return quarter
    merged_tickers = sorted(set(before.get("tickers", [])) | set(after.get("tickers", [])))
    if merged_tickers == sorted(after.get("tickers", [])):
        return quarter  # lookup ticker was already cached; nothing to merge
    merged_moves = dict(before.get("moves", {}))
    merged_moves.update(after.get("moves", {}))
    after["tickers"] = merged_tickers
    after["moves"] = merged_moves
    cache.write_text(json.dumps(after, indent=1))
    return quarter


def enrich_row(row):
    """Run the dump enrichment pipeline over a single-row list, in place."""
    results = [row]
    sym = row["ticker"]
    results = bs.enrich_fundamentals(results)
    if not row.get("name"):
        # A listed ticker always has a Yahoo name; missing means the ticker
        # doesn't resolve (delisted, typo that still has stale bars, or a
        # failed info fetch) — fail loudly instead of writing a nameless row.
        raise LookupError(f"{sym} has price history but no Yahoo company "
                          f"profile — ticker may be delisted or mistyped")
    results = bs.add_insider_dollars(results)
    results = bs.add_fcf_growth(results)
    f13_quarter = merge_13f_preserving_cache(results)
    results = pe_history.add_pe_history(results)
    # add_pe_history only sets the pe-history keys when values exist on a
    # fresh compute (a cached no-history entry sets explicit nulls instead),
    # so normalize: dump rows for no-history tickers carry nulls + 0 years.
    row.setdefault("pe15y", None)
    row.setdefault("pe15y_years", 0)
    row.setdefault("pe10y", None)
    row.setdefault("pe10y_years", 0)
    results = pe_history.add_fair_value(results)
    results = sankey.add_sankey(results)
    trends = bs.sma4h_trend([sym])
    if sym in trends:
        row["sma4h"] = trends[sym]
    ttm = bs.fetch_ttm_high([sym])
    a = ttm.get(sym)
    px = row.get("latest") or row.get("close")
    if a and px:
        row["ttm_high"] = a["ttm_high"]
        row["ttm_high_date"] = a["ttm_high_date"]
        row["vs_ttm_high"] = round((px - a["ttm_high"]) / a["ttm_high"] * 100)
        pe = row.get("pe")
        if isinstance(pe, (int, float)) and pe > 0:
            row["pe_ttm_high"] = round(a["ttm_high"] * pe / px, 1)
    pc = bs.fetch_putcall([sym])
    if sym in pc:
        row.update(pc[sym])
    sp = bs.fetch_sparkline([sym])
    if sym in sp:
        row["spark"] = sp[sym]
    es = bs.fetch_earnings_surprises([sym])
    if sym in es:
        row.update(es[sym])
    er = bs.fetch_estimate_revisions([sym])
    if sym in er:
        row.update(er[sym])
    ic = bs.fetch_interest_coverage([sym])
    if sym in ic:
        row.update(ic[sym])
    sc = bs.fetch_share_change([sym])
    if sym in sc:
        row.update(sc[sym])
    results = bs.add_margin_trend(results)
    dc = bs.fetch_day_change([sym])
    if sym in dc:
        row["day_change_pct"] = dc[sym]
    score_list.add_trap_opportunity(results)
    score_list.add_burning_cash(results)
    score_list.add_share_flags(results)
    # Capitulation pill: the lookup row's own bar rarely printed this
    # week; inherit section membership (3-week retention) instead.
    score_list.stamp_capitulation_from_section(results)
    score_list.add_pe_highlight(results)
    score_list.add_scores(results)
    # News candidates: the chat agent judges these in-chat per
    # news_scoring.md (the same rubric as the dashboard refresh) when it
    # builds the card, then writes its picks back into `news` with
    # judge_lookup_news.py. Until judged, `news` mirrors the candidates
    # with the `tier` field stripped.
    cands = news.fetch_candidates(sym, row.get("name"))
    row["news_candidates"] = cands
    row["news"] = [
        {k: c[k] for k in ("title", "summary", "provider", "pubDate", "url")}
        for c in cands
    ]
    return row, f13_quarter


def upsert_lookup(row, f13_quarter):
    """Insert the row at the front of lookup_data.json, deduped, capped."""
    data = {"stocks": []}
    if LOOKUP_FILE.exists():
        try:
            data = json.loads(LOOKUP_FILE.read_text())
        except Exception:
            data = {"stocks": []}
    stocks = [r for r in data.get("stocks", [])
              if isinstance(r, dict) and r.get("ticker") != row["ticker"]]
    stocks.insert(0, row)
    data["stocks"] = stocks[:LOOKUP_CAP]
    if f13_quarter:
        data["f13_quarter"] = f13_quarter
    LOOKUP_FILE.write_text(json.dumps(data, indent=1, default=str))
    return len(data["stocks"])


def flag_labels(r):
    """Dashboard flag pills present on the row, for the summary line."""
    flags = []
    if r.get("undervalued"):
        flags.append("💎 UNDERVALUED")
    if r.get("high_debt"):
        flags.append("⚠️ HIGH DEBT")
    if r.get("squeeze"):
        flags.append("🔥 SQUEEZE")
    if r.get("trap_flag"):
        flags.append("🪤 TRAP")
    if r.get("opp_flag"):
        flags.append("🎯 OPPORTUNITY")
    if r.get("burning_cash"):
        flags.append("💸 BURNING CASH")
    if r.get("diluting"):
        flags.append("💧 DILUTING")
    if r.get("buyback"):
        flags.append("✂️ BUYBACK")
    if r.get("oversold"):
        flags.append("🔻 OVERSOLD")
    return flags


def main(argv):
    if len(argv) != 2 or not argv[1].strip():
        print("usage: lookup_ticker.py TICKER", file=sys.stderr)
        return 2
    sym = argv[1].strip().upper()
    t0 = time.time()
    if sym in bs.EXCLUDE_BROKEN_HISTORY:
        print(f"warning: {sym} is in EXCLUDE_BROKEN_HISTORY — Yahoo's weekly "
              f"history is known-corrupt, so the band, RSI and sparkline may "
              f"be wrong (fundamentals are unaffected)", file=sys.stderr)
    try:
        row = build_base_row(sym)
        row, f13_quarter = enrich_row(row)
    except LookupError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    single = HERE / f"lookup_{sym}.json"
    single.write_text(json.dumps(row, indent=1, default=str))
    count = upsert_lookup(row, f13_quarter)
    dt = time.time() - t0
    px = row.get("latest") or row.get("close")
    score = row.get("score")
    tier = row.get("score_tier", "")
    flags = flag_labels(row)
    news_n = len(row.get("news_candidates") or [])
    dist = row.get("dist_to_lower_pct")
    band = (f"{dist:+.1f}% vs lower band"
            if isinstance(dist, (int, float)) else "band n/a")
    dchg = row.get("day_change_pct")
    day = f"{dchg:+.2f}% today, " if isinstance(dchg, (int, float)) else ""
    print(f"{sym} {row.get('name', '')} — ${px} ({day}{band})")
    if row.get("score_na"):
        print(f"  score — n/a (insufficient comparable data, "
              f"{row.get('score_missing')}/7 measures missing)"
              + (f"  flags: {', '.join(flags)}" if flags else "  no flags")
              + f"  news candidates: {news_n}")
    else:
        print(f"  score {score}/10 ({tier})"
              + (f"  flags: {', '.join(flags)}" if flags else "  no flags")
              + f"  news candidates: {news_n}")
    print(f"  wrote {single.name} + upserted into lookup_data.json "
          f"({count} lookup(s) kept) in {dt:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
