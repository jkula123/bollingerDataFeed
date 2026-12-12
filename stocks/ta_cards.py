#!/usr/bin/env python3
"""Current-only TA for every dashboard card (John, 2026-12-10).

The card flip back is the stock's TA, same data/layout as the
watchlist TA popup, for ALL dashboard cards (Bottoms/Tops/Watchlist/
special views, US+CN) — not just the watchlist. Unlike the watchlist
TA feed this file carries CURRENT records only: no 3-edition history,
no changes diff.

Refresh cadence (John, 2026-12-10): names outside the watchlist
update only when the dashboard is pulled on its existing schedules
(weekly/monthly/intramonth Tops crons + the last Saturday special
scan run this script before the feed push). There is no daily
card-TA cadence. Default mode is incremental: if today's file
already exists, only tickers missing from it are analyzed (so a
later same-day special-scan run fills special-only names without
redoing the universe); otherwise the whole union refreshes.
--force always refreshes the whole union.

State safety: this script NEVER writes ta_latest/ta_feed, the calls
ledger, the paper-trade ledger, or the wall ledger (wall touch
fields are attached read-only). Trader flags are display-only here;
no paper trades open for non-watchlist names. A ticker whose
refresh fails keeps its previous good record (marked
stale_preserved) rather than dropping off the card; a ticker with
no previous record gets an explicit no-data stub.
"""
import argparse
import json
import multiprocessing as mp
import os
import sys
from datetime import date

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import momentum_strength
import ta_watchlist as tw
from state_io import load_json, save_json_atomic

# Dashboard dump files per region, best fundamentals source first:
# watchlist row wins, then weekly Bottoms/Tops, monthly, specials.
SOURCES = {
    "us": [
        "dashboard_data_watchlist.json",
        "dashboard_data.json",
        "dashboard_data_tops.json",
        "dashboard_data_monthly.json",
        "dashboard_data_monthly_tops.json",
        "dashboard_data_squeeze.json",
        "dashboard_data_capitulation.json",
        "dashboard_data_pullback.json",
        "dashboard_data_cluster.json",
    ],
    "cn": [
        "dashboard_data_cn_watchlist.json",
        "dashboard_data_cn.json",
        "dashboard_data_cn_tops.json",
        "dashboard_data_cn_monthly.json",
        "dashboard_data_cn_monthly_tops.json",
        "dashboard_data_cn_squeeze.json",
        "dashboard_data_cn_capitulation.json",
        "dashboard_data_cn_cluster.json",
    ],
}
OUT = {
    "us": os.path.join(BASE, "dashboard_data_ta_cards.json"),
    "cn": os.path.join(BASE, "dashboard_data_cn_ta_cards.json"),
}


def load_universe(region, base=BASE):
    """(tickers, funds) — union of dashboard rows for the region.

    funds[ticker] is the preferred fundamentals row (watchlist first,
    then source order; a later source never replaces an earlier
    pick). Missing/corrupt dumps are skipped, never fatal.
    """
    funds = {}
    for name in SOURCES[region]:
        data = load_json(os.path.join(base, name), {})
        if not isinstance(data, dict):
            continue
        for value in data.values():
            if not isinstance(value, list):
                continue
            for row in value:
                if isinstance(row, dict) and row.get("ticker"):
                    funds.setdefault(row["ticker"], row)
    return sorted(funds), funds


def load_seed(region, base=BASE):
    """Reuse current watchlist TA feed records (John, 2026-12-10:
    "Try to reuse data you already have") — watchlist names are
    never recomputed for the card file; the daily watchlist edition
    is authoritative and fresher than any card refresh. Returns
    {ticker: feed-style record} from the newest edition."""
    name = "ta_feed_cn.json" if region == "cn" else "ta_feed.json"
    feed = load_json(os.path.join(base, name), {}) or {}
    editions = feed.get("editions") or []
    if not editions:
        return {}
    ed = editions[0]
    warn_by_tk = {}
    for w in ed.get("warnings") or []:
        warn_by_tk.setdefault(w.get("ticker"), []).append(w)
    squeeze_by_tk = {x.get("ticker"): x
                     for x in ed.get("squeeze_up") or []}
    seed = {}
    for rec in ed.get("stocks") or []:
        tk = rec.get("ticker")
        if not tk:
            continue
        rec = dict(rec)
        rec.setdefault("as_of", ed.get("as_of"))
        rec.setdefault("cmf_distributing", None)
        rec.setdefault("level_strength", None)
        rec.setdefault("sr", None)
        rec.setdefault("support_tactical", None)
        rec.setdefault("resistance_tactical", None)
        rec.setdefault("trader_shadow", None)
        if rec.get("momentum_icons") is None:
            momentum_strength.apply_to_record(rec)
        for _k in ("insider_avg_buy_price_3m",
                   "insider_buy_dollars_3m",
                   "insider_net_dollars_3m",
                   "insider_buy_shares_3m"):
            rec.setdefault(_k, None)
        rec.setdefault("insider_dollars_partial", False)
        for _k in ("sector_rs_pct", "sector_rs_rising",
                   "sector_benchmark"):
            rec.setdefault(_k, None)
        rec["changes"] = []
        rec["warnings"] = warn_by_tk.get(tk, [])
        rec["warning"] = rec["warnings"][0] if rec["warnings"] else None
        rec["squeeze"] = squeeze_by_tk.get(tk)
        seed[tk] = rec
    return seed


def _analyze_one(tk):
    try:
        r, _daily = tw.analyze_ticker(tk)
        return tk, r
    except Exception as exc:  # analyze_ticker already guards; belt+braces
        return tk, {"ticker": tk, "status": "error",
                    "error": str(exc)[:200]}


def analyze_many(tickers, workers):
    if workers <= 1 or len(tickers) <= 1:
        return dict(_analyze_one(tk) for tk in tickers)
    ctx = mp.get_context("fork")
    with ctx.Pool(processes=min(workers, len(tickers))) as pool:
        return dict(pool.imap_unordered(_analyze_one, tickers,
                                        chunksize=2))


def project(r, cn=False):
    """Feed-style projection — same shape as a ta_feed edition stock
    (see ta_watchlist.main), plus as_of/warning/squeeze for the card
    renderer. No changes/history: current only."""
    tk = r["ticker"]
    if r.get("status") != "ok":
        rec = {
            "ticker": tk, "index": r.get("index"),
            "tf_short": tw.short_tf_label(tk),
            "as_of": r.get("as_of"), "price": r.get("price"),
            "call": None, "biases": {}, "rsi_w": None, "rsi_d": None,
            "rsi_4h": None, "macd_sign": None, "support": None,
            "resistance": None, "support_tactical": None,
            "resistance_tactical": None, "sr": None,
            "level_strength": None,
            "sr_near": None, "rs20": None,
            "earnings_next": None, "earnings_in_days": None,
            "earn_suffix": None, "regime_conflict": None,
            "align_up": None, "align_down": None, "align_detail": None,
            "align_breadth_up": None, "align_breadth_down": None,
            "monthly_trend": None, "monthly_macd_up": None,
            "bearish_fade": None, "monthly_conviction": None,
            "fib": None, "fib_near": None, "fib_confluent": None,
            "cmf_daily": None, "cmf_weekly": None, "cmf_state": None,
            "cmf_accumulating": None, "cmf_distributing": None,
            "momentum_norm": None, "momentum_icons": None,
            "insider_avg_buy_price_3m": None,
            "insider_buy_dollars_3m": None,
            "insider_net_dollars_3m": None,
            "insider_buy_shares_3m": None,
            "insider_dollars_partial": False,
            "sector_rs_pct": None, "sector_rs_rising": None,
            "sector_benchmark": None,
            "rs_3m_pct": None,
            "rs_dir": None, "rs_state": None, "rs_3m": None,
            "rs_3m_trend": None, "rs_bench": tw.RS_BENCH,
            "rationale": "", "turnaround": None, "area": None,
            "sell_zone": None, "sell_trigger": None, "kdj": None,
            "structure": None, "fvg": None, "hl": None, "bos": None,
            "options": None, "vol_ratio": None, "atr_pct": None,
            "atr_pct_rank": None, "trader_flag": None,
            "trader_note": None, "trader_lt": False,
            "trader_shadow": None,
            "warning": None, "warnings": [], "squeeze": None,
            "changes": [],
            "fundamentals_note": (
                "no usable history on Yahoo yet (too few bars)"
                if r.get("status") == "no_data"
                else f"error: {r.get('error', '')}"),
        }
    else:
        fa = r.get("fundamentals") or {}
        tfs = r["timeframes"]
        rec = {
            "ticker": tk, "index": r.get("index"),
            "tf_short": r.get("tf_short"), "as_of": r.get("as_of"),
            "price": r["price"], "call": r["call"],
            "biases": r["biases"], "rsi_w": r["rsi_weekly"],
            "rsi_d": r["rsi_daily"],
            "rsi_4h": (tfs.get("4h") or {}).get("rsi"),
            "macd_sign": {tf: ((1 if ind["macd_hist"] > 0 else -1)
                               if ind.get("macd_hist") is not None else 0)
                          for tf, ind in tfs.items()},
            "support": r["support"], "resistance": r["resistance"],
            "support_tactical": r.get("support_tactical"),
            "resistance_tactical": r.get("resistance_tactical"),
            "sr": r.get("sr"),
            "level_strength": r.get("level_strength"),
            "sr_near": r.get("sr_near"), "rs20": r.get("rs20"),
            "earnings_next": r.get("earnings_next"),
            "earnings_in_days": r.get("earnings_in_days"),
            "earn_suffix": r.get("earn_suffix"),
            "regime_conflict": r.get("regime_conflict"),
            "align_up": r.get("align_up"),
            "align_down": r.get("align_down"),
            "align_detail": r.get("align_detail"),
            "align_breadth_up": r.get("align_breadth_up"),
            "align_breadth_down": r.get("align_breadth_down"),
            "monthly_trend": r.get("monthly_trend"),
            "bearish_fade": bool(r.get("bearish_fade")),
            "monthly_conviction": r.get("monthly_conviction"),
            "monthly_macd_up": r.get("monthly_macd_up"),
            "fib": r.get("fib"), "fib_near": r.get("fib_near"),
            "fib_confluent": r.get("fib_confluent"),
            "cmf_daily": r.get("cmf_daily"),
            "cmf_weekly": r.get("cmf_weekly"),
            "cmf_state": r.get("cmf_state"),
            "cmf_accumulating": r.get("cmf_accumulating"),
            "cmf_distributing": r.get("cmf_distributing"),
            "momentum_norm": r.get("momentum_norm"),
            "momentum_icons": r.get("momentum_icons"),
            "insider_avg_buy_price_3m":
                r.get("insider_avg_buy_price_3m"),
            "insider_buy_dollars_3m":
                r.get("insider_buy_dollars_3m"),
            "insider_net_dollars_3m":
                r.get("insider_net_dollars_3m"),
            "insider_buy_shares_3m":
                r.get("insider_buy_shares_3m"),
            "insider_dollars_partial":
                bool(r.get("insider_dollars_partial")),
            "sector_rs_pct": r.get("sector_rs_pct"),
            "sector_rs_rising": r.get("sector_rs_rising"),
            "sector_benchmark": r.get("sector_benchmark"),
            "rs_3m_pct": r.get("rs_3m_pct"),
            "rs_dir": r.get("rs_dir"), "rs_state": r.get("rs_state"),
            "rs_3m": r.get("rs_3m_pct"),
            "rs_3m_trend": r.get("rs_dir"), "rs_bench": tw.RS_BENCH,
            "rationale": r["rationale"],
            "fundamentals_note": fa.get("note"),
            "turnaround": r.get("turnaround"), "area": r.get("area"),
            "sell_zone": r.get("sell_zone"),
            "sell_trigger": r.get("sell_trigger"),
            "kdj": {tf: {"k": ind.get("kdj_k"), "d": ind.get("kdj_d"),
                         "j": ind.get("kdj_j")}
                    for tf, ind in tfs.items()},
            "structure": {tf: ind.get("structure")
                          for tf, ind in tfs.items()},
            "fvg": {tf: ind.get("fvg") for tf, ind in tfs.items()},
            "bos": r.get("bos"),
            "hl": r.get("hl"), "options": r.get("options"),
            "vol_ratio": (tfs.get("daily") or {}).get("vol_ratio"),
            "atr_pct": (tfs.get("daily") or {}).get("atr_pct"),
            "atr_pct_rank": (tfs.get("daily") or {}).get(
                "atr_pct_rank_1y"),
            "trader_flag": r.get("trader_flag"),
            "trader_note": r.get("trader_note"),
            "trader_lt": bool(r.get("trader_lt")),
            "trader_shadow": r.get("trader_shadow"),
            "warning": r.get("warning"),
            "warnings": r.get("warnings") or [],
            "squeeze": r.get("squeeze"),
            "squeeze_coil": r.get("squeeze_coil"),
            "changes": [],
        }
        if r.get("macro_notes"):
            rec["macro_notes"] = r["macro_notes"]
    if r.get("name_cn"):
        rec["name"] = r.get("name")
        rec["name_cn"] = r.get("name_cn")
    return rec


def post_process(results, funds, cn, prev_stocks, regime, macro):
    """Same annotation layers as the watchlist batch, display-only.
    Mutates results; returns (warnings, squeeze_up)."""
    for tk, r in results.items():
        if r.get("status") != "ok":
            continue
        fa = tw.fund_assessment(funds.get(tk), r["call"])
        r["fundamentals"] = fa
        tw.attach_insider_avg(r, funds.get(tk))
        tw.attach_sector_rs(r, funds.get(tk),
                            region="cn" if cn else "us")
        if fa and fa["sharp_conflict"]:
            r["rationale"] += (f" ⚠ FUNDAMENTALS CONFLICT: "
                               f"{fa['conflict_reason']} against the TA call")
        r["hl"] = tw.build_hl(r)
        r["regime_conflict"] = tw.regime_conflict_flag(
            r.get("call"), regime)
        notes = tw.macro_notes_for(tk, macro, funds.get(tk))
        if notes:
            r["macro_notes"] = notes
        if cn:
            row = funds.get(tk) or {}
            nm, nmcn = row.get("name"), row.get("name_cn")
            if not nmcn and tk in tw.CN_STOCK_NAMES:
                nm, nmcn = tw.CN_STOCK_NAMES[tk]
            if nm:
                r["name"] = nm
            if nmcn:
                r["name_cn"] = nmcn
    tw.build_alignment(results)
    warnings, squeeze_up = tw.build_highlights(results)
    turnarounds = tw.build_turnarounds(results, funds)
    buy_areas, sell_areas = tw.build_areas(results, funds, squeeze_up)
    # Earnings caveat suffix on tag objects (same as batch).
    _ta_by_tk = {e["ticker"]: e for e in turnarounds}
    for tk, r in results.items():
        if r.get("status") != "ok":
            continue
        suf = r.get("earn_suffix")
        if suf:
            if r.get("turnaround"):
                r["turnaround"]["earn_suffix"] = suf
                if tk in _ta_by_tk:
                    _ta_by_tk[tk]["earn_suffix"] = suf
            _ar = r.get("area") or {}
            if _ar.get("buy") or _ar.get("sell"):
                _ar["earn_suffix"] = suf
    for e in buy_areas + sell_areas:
        suf = (results.get(e["ticker"]) or {}).get("earn_suffix")
        if suf:
            e["earn_suffix"] = suf
    for sq in squeeze_up:
        suf = (results.get(sq["ticker"]) or {}).get("earn_suffix")
        if suf:
            sq["earn_suffix"] = suf
    # Trigger hysteresis + squeeze coil vs the previous card file
    # (only when it is not today's own earlier run).
    prev_edition = ({"stocks": prev_stocks} if prev_stocks else None)
    tw.apply_trigger_hysteresis(list(results.values()), prev_edition)
    tw.attach_squeeze_coils(list(results.values()), cn=cn)
    # Turnaround confirmation needs projections; run it on throwaway
    # projections and copy the confirmed fields back.
    projections = [project(r, cn=cn) for r in results.values()
                   if r.get("status") == "ok"]
    tw.apply_turnaround_confirmations(
        projections, turnarounds, prev_edition, None)
    for p in projections:
        r = results.get(p["ticker"]) or {}
        if p.get("turnaround") is not None:
            r["turnaround"] = p["turnaround"]
    # Trader flags: display-only, no paper-trade ledger here.
    tw.build_trader_flags(results, funds, warnings, macro)
    # Per-stock warning/squeeze convenience fields for the renderer.
    warn_by_tk = {}
    for w in warnings:
        warn_by_tk.setdefault(w["ticker"], []).append(w)
    squeeze_by_tk = {s["ticker"]: s for s in squeeze_up}
    for tk, r in results.items():
        r["warnings"] = warn_by_tk.get(tk, [])
        r["warning"] = r["warnings"][0] if r["warnings"] else None
        r["squeeze"] = squeeze_by_tk.get(tk)
        if r.get("status") == "ok":
            tw.attach_wall_ledger_readonly(
                r.get("options"), tk,
                path=tw.CN_WALL_LEDGER if cn else tw.WALL_LEDGER)
    return warnings, squeeze_up


def run(region, force=False, workers=6, today=None, base=BASE,
        analyzer=None):
    cn = region == "cn"
    tw.CN_MODE = cn
    tw.REGIME_TICKERS = tw.CN_REGIME if cn else ("SPY", "QQQ")
    tw.RS_BENCH = tw.CN_RS_BENCH if cn else "SPY"
    today = today or date.today().isoformat()
    out_path = os.path.join(
        base, os.path.basename(OUT[region]))
    tickers, funds = load_universe(region, base=base)
    existing = load_json(out_path, {}) or {}
    existing_stocks = existing.get("stocks") or {}
    same_day = existing.get("generated_date") == today
    seed = load_seed(region, base=base)
    if force or not same_day:
        # Scheduled/forced refresh: outside-watchlist records are
        # stale and re-analyzed; watchlist records are reused from
        # the daily TA feed, never recomputed here.
        todo = [tk for tk in tickers if tk not in seed]
    else:
        todo = [tk for tk in tickers
                if tk not in existing_stocks and tk not in seed]
    # Previous-edition context only from an earlier day's file.
    prev_stocks = (list(existing_stocks.values())
                   if existing_stocks and not same_day else None)
    if todo:
        if analyzer is not None:
            results = {tk: analyzer(tk) for tk in todo}
        else:
            results = analyze_many(todo, workers)
        if same_day and not force and existing.get("market_regime"):
            regime = existing["market_regime"]
            macro = existing.get("macro") or {}
        else:
            regime = tw.market_regime()
            macro = tw.build_macro_cn() if cn else tw.build_macro()
        post_process(results, funds, cn, prev_stocks, regime, macro)
    else:
        results, regime, macro = {}, existing.get("market_regime") or {}, \
            existing.get("macro") or {}
    stocks = {}
    ok = stub = preserved = reused_seed = reused_existing = 0
    for tk in tickers:
        if tk in seed:
            # Dashboard row may be fresher for insider-average fields;
            # never overwrite seed values with an empty/missing row.
            _row = funds.get(tk) or {}
            if any(_row.get(_k) is not None for _k in (
                    "insider_avg_buy_price_3m",
                    "cn_insider_avg_buy_price_3m",
                    "insider_buy_dollars_3m",
                    "cn_insider_buy_value_3m")):
                tw.attach_insider_avg(seed[tk], _row)
            stocks[tk] = seed[tk]
            reused_seed += 1
            ok += 1 if seed[tk].get("call") else 0
            stub += 0 if seed[tk].get("call") else 1
        elif tk in results:
            rec = project(results[tk], cn=cn)
            prev = existing_stocks.get(tk)
            if rec.get("call") is None and prev and prev.get("call"):
                rec = dict(prev)
                rec["stale_preserved"] = True
                preserved += 1
            elif rec.get("call"):
                ok += 1
            else:
                stub += 1
            stocks[tk] = rec
        elif tk in existing_stocks:
            stocks[tk] = existing_stocks[tk]
            reused_existing += 1
            ok += 1 if stocks[tk].get("call") else 0
            stub += 0 if stocks[tk].get("call") else 1
        else:  # unreachable: todo covers missing; keep explicit anyway
            stocks[tk] = project(
                {"ticker": tk, "status": "no_data"}, cn=cn)
            stub += 1
    as_ofs = [s["as_of"] for s in stocks.values() if s.get("as_of")]
    payload = {
        "region": region,
        "generated_date": today,
        "as_of": max(as_ofs) if as_ofs else today,
        "market_regime": regime,
        "macro": macro,
        "stocks": stocks,
    }
    save_json_atomic(out_path, payload, indent=1, default=str)
    summary = {"region": region, "tickers": len(tickers),
               "analyzed": len(todo), "reused_watchlist": reused_seed,
               "reused_existing": reused_existing,
               "ok": ok, "stub": stub,
               "preserved": preserved, "as_of": payload["as_of"],
               "file": out_path,
               "bytes": os.path.getsize(out_path)}
    print(json.dumps(summary))
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--region", choices=("us", "cn"), required=True)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    run(args.region, force=args.force, workers=args.workers)
    return 0


if __name__ == "__main__":
    sys.exit(main())
