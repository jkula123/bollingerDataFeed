#!/usr/bin/env python3
"""Friday watchlist AI opinion backend (John, 2026-12-10; spec §34).

Watchlist only (US+CN), plus the index pairs SPY/QQQ (US) and
000001.SS 上证综指 / 399001.SZ 深证成指 (CN) (John, 2026-12-11).
Every Friday Strider judges buy/sell/hold for each
watchlist stock from data already on disk — no network pulls.
This script only (1) builds a compact judgment packet from the
existing TA edition + watchlist dump + special-scan dumps, and
(2) validates/stores the AI judgments into the dashboard feed file
plus a point-in-time ledger for later scoring. Annotation only:
nothing here changes TA calls, trader flags, or any ledger of the
rule-based system.

Usage:
  ai_opinion.py --region us|cn --packet-out PATH [--headlines]
                (or stdout)
  ai_opinion.py --region us|cn --input PATH [--date YYYY-MM-DD]
  ai_opinion.py --region us|cn --ensure-empty
  ai_opinion.py --region us|cn --detect-material [--packet-out PATH]
  ai_opinion.py --region us|cn --partial-input PATH --tickers A,B
                [--date YYYY-MM-DD] [--reason TEXT]
  ai_opinion.py --score   (both regions; exact bars, 5/20d)

Input JSON: {"opinions": {TICKER: {verdict, conviction?, reason,
reason_zh, risk?, risk_zh?}}} — a bare {TICKER: {...}} dict or a
list of {ticker, ...} is also accepted. Every watchlist ticker
exactly once; unknown/missing/empty-reason rejects the whole store
and preserves the prior feed file.
"""
import argparse
import json
import os
import sys
import math
import statistics
import tempfile
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

BASE = os.path.dirname(os.path.abspath(__file__))
LEDGER = "ai_opinions.jsonl"
VERDICTS = ("buy", "sell", "hold")
CONVICTIONS = ("low", "medium", "high")

REGIONS = {
    "us": {
        "ta": "ta_latest.json",
        "watchlist_dump": "dashboard_data_watchlist.json",
        "watchlist_file": "watchlist_tab.json",
        "feed": "dashboard_data_ai_opinion.json",
        "specials": [("cluster", "dashboard_data_cluster.json"),
                     ("capitulation", "dashboard_data_capitulation.json"),
                     ("pullback", "dashboard_data_pullback.json"),
                     ("squeeze", "dashboard_data_squeeze.json")],
    },
    "cn": {
        "ta": "ta_latest_cn.json",
        "watchlist_dump": "dashboard_data_cn_watchlist.json",
        "watchlist_file": "watchlist_cn.json",
        "feed": "dashboard_data_cn_ai_opinion.json",
        "specials": [("cluster", "dashboard_data_cn_cluster.json"),
                     ("capitulation",
                      "dashboard_data_cn_capitulation.json"),
                     ("squeeze", "dashboard_data_cn_squeeze.json")],
    },
}
INDEX_TICKERS = {"SPY", "QQQ", "000001.SS", "399001.SZ"}
# Indices judged alongside the watchlist (John, 2026-12-11): US
# SPY/QQQ and CN 000001.SS 上证综指 / 399001.SZ 深证成指, both
# from the TA edition's regime pair.
INDEX_OPINION_TICKERS = {"us": ["SPY", "QQQ"],
                         "cn": ["000001.SS", "399001.SZ"]}
SHORT_HISTORY_FILE = "short_interest_history.jsonl"
# Breadth universes (John, 2026-12-11): the monitor universes —
# US 518 index constituents + 12-name scan watchlist, minus SNDK
# (broken Yahoo history); CN CSI 300.
BREADTH_UNIVERSE_FILES = {"us": "universe.json",
                          "cn": "cn_universe.json"}
BREADTH_EXCLUDE = {"SNDK"}


def _load(base, name, default=None):
    try:
        with open(os.path.join(base, name)) as f:
            return json.load(f)
    except Exception:
        return default


def _r(v, nd=2):
    return round(v, nd) if isinstance(v, (int, float)) else v


def _clean(d):
    """Drop None/empty values recursively (keeps False/0)."""
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            v = _clean(v)
        if v is None or v == "" or v == [] or v == {}:
            continue
        out[k] = v
    return out


def _load_short_history(base):
    """{ticker: [(date, short_pct), ...]} sorted, from the
    append-only snapshot file the TA run writes
    (short_interest_history.jsonl). {} when absent/unreadable."""
    hist = {}
    try:
        with open(os.path.join(base, SHORT_HISTORY_FILE)) as f:
            for line in f:
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                tk, d = r.get("ticker"), r.get("date")
                sp = r.get("short_pct")
                if tk and d and isinstance(sp, (int, float)):
                    hist.setdefault(tk, []).append((str(d), float(sp)))
    except Exception:
        return {}
    for tk in hist:
        hist[tk].sort()
    return hist


def short_interest_trend(tk, hist):
    """Change in short % of float vs ~3 months ago (John,
    2026-12-11). Latest held snapshot is the current value; the
    base is the snapshot nearest 90 days before it, or the
    earliest held when that is at least 14 days back. Null until
    two snapshots span >= 14 days — Yahoo short interest updates
    on settlement cycles, so a shorter span is noise, and a single
    reading has no trend. Returns {change_pp, base_pct, base_date,
    lookback_days} or None. Never raises."""
    try:
        snaps = hist.get(tk) or []
        if len(snaps) < 2:
            return None
        latest_date, latest = snaps[-1]
        cands = [s for s in snaps if s[0] < latest_date]
        if not cands:
            return None
        target = datetime.fromisoformat(latest_date) - timedelta(days=90)
        base = min(cands, key=lambda s: abs(
            (datetime.fromisoformat(s[0]) - target).days))
        span = (datetime.fromisoformat(latest_date)
                - datetime.fromisoformat(base[0])).days
        if span < 14:
            return None
        return {"change_pp": round(latest - base[1], 1),
                "base_pct": round(base[1], 1),
                "base_date": base[0], "lookback_days": span}
    except Exception:
        return None


def market_breadth(region, base=BASE, download_fn=None):
    """Market breadth from price data already held (John,
    2026-12-11): % of the monitor universe above its 50-day
    average plus advance/decline on the latest close. Reads daily
    closes through history_cache.cached_download (2y/1d, chunked
    like the scans) — the same Yahoo source the scans use, no new
    source; a warm session cache makes it a pure cache read, a
    cold one downloads the universe (a few minutes on Friday
    morning). `download_fn` is a test seam: when given it replaces
    cached_download entirely and must return yf.download-shaped
    data for the chunk. Returns {as_of, pct_above_50d, advancing,
    declining, unchanged, universe, with_data} or None when
    coverage is under half the universe or anything fails. Never
    raises — the packet builds without breadth rather than failing.
    """
    try:
        cfg = _load(base, BREADTH_UNIVERSE_FILES[region], {}) or {}
        tickers = sorted(set(cfg.get("tickers") or [])
                         - BREADTH_EXCLUDE)
        if region == "us":
            wl = _load(base, "watchlist.json", {}) or {}
            tickers = sorted(set(tickers)
                             | set(wl.get("tickers") or [])
                             - BREADTH_EXCLUDE)
        if not tickers:
            return None
        import history_cache
        frames = {}
        for i in range(0, len(tickers), 100):
            chunk = tickers[i:i + 100]
            try:
                if download_fn is not None:
                    data = download_fn(chunk)
                else:
                    data = history_cache.cached_download(
                        chunk, period="2y", interval="1d")
                frames.update(history_cache._split_frame(data, chunk))
            except Exception:
                continue
        above = adv = dec = unch = 0
        last_dates = []
        for tk, df in frames.items():
            try:
                closes = df["Close"].dropna().astype(float)
                if len(closes) < 2:
                    continue
                last_dates.append(str(closes.index[-1].date()))
                if closes.iloc[-1] > closes.iloc[-2]:
                    adv += 1
                elif closes.iloc[-1] < closes.iloc[-2]:
                    dec += 1
                else:
                    unch += 1
                if len(closes) >= 50:
                    if closes.iloc[-1] > closes.tail(50).mean():
                        above += 1
            except Exception:
                continue
        with_data = adv + dec + unch
        if with_data < len(tickers) / 2:
            return None
        as_of = max(set(last_dates), key=last_dates.count) \
            if last_dates else None
        n50 = sum(1 for tk, df in frames.items()
                  if len(df["Close"].dropna()) >= 50)
        return {"as_of": as_of,
                "pct_above_50d": round(above / n50 * 100, 1)
                if n50 else None,
                "advancing": adv, "declining": dec,
                "unchanged": unch,
                "universe": len(tickers), "with_data": with_data}
    except Exception:
        return None


def watchlist_tickers(region, base=BASE):
    cfg = REGIONS[region]
    data = _load(base, cfg["watchlist_file"], {}) or {}
    return [t for t in data.get("tickers", [])
            if t not in INDEX_TICKERS]


def _specials(region, base):
    """ticker -> {scan_name: compact event summary} from special dumps."""
    found = {}
    for name, fname in REGIONS[region]["specials"]:
        dump = _load(base, fname, {}) or {}
        for row in dump.get("stocks") or []:
            tk = row.get("ticker")
            if not tk:
                continue
            ev = (row.get(f"{name}_event") or row.get(name)
                  if isinstance(row.get(f"{name}_event") or
                                row.get(name), dict) else None)
            if name == "cluster" and ev:
                detail = ev.get("buyers_detail") or []
                total_sh = sum(b.get("shares") or 0 for b in detail)
                avg = (sum((b.get("avg_price") or 0) *
                           (b.get("shares") or 0) for b in detail)
                       / total_sh) if total_sh else None
                summary = {"buyers": ev.get("buyers"),
                           "total_value_m": _r(
                               (ev.get("total_value") or 0) / 1e6, 1),
                           "avg_buy_price": _r(avg),
                           "last_buy": ev.get("last_buy")}
            elif name == "capitulation" and ev:
                summary = {k: ev.get(k) for k in
                           ("print_week", "weeks_ago", "confirmation",
                            "vol_ratio", "rsi")}
            elif name == "pullback" and ev:
                summary = {k: ev.get(k) for k in
                           ("ignition_week", "run_age_wks", "dd_pct",
                            "dist_ema10_pct", "rsi")}
            elif name == "squeeze":
                summary = {"squeeze": True}
            else:
                summary = {"present": True}
            found.setdefault(tk, {})[name] = _clean(summary)
    return found


def headline_line(ticker, name, fetch_fn=None):
    """One material headline line for the Friday packet, or None.

    Friday generation only (spec §34): the most recent tier-0
    candidate from news.fetch_candidates — the company is mentioned
    AND the title carries an impact keyword (guidance, regulatory,
    M&A, ...). The company must be named in the TITLE itself: the
    packet line shows the title only, so a summary-only mention
    (e.g. a Heico story whose summary names Boeing) would present
    another company's headline as this ticker's. At most one line
    per ticker; None when there is no qualifying item or the fetch
    fails. Never raises.
    """
    try:
        if fetch_fn is None:
            from news import (fetch_candidates as fetch_fn,
                              _mention_terms, _mentions_company)
        else:
            from news import _mention_terms, _mentions_company
        cands = fetch_fn(ticker, name) or []
    except Exception:
        return None
    terms = _mention_terms(ticker, name)
    tier0 = [c for c in cands if isinstance(c, dict)
             and c.get("tier") == 0 and c.get("title")
             and _mentions_company(c["title"], terms)]
    if not tier0:
        return None
    # Most recent tier-0 by publish date (ISO strings sort
    # chronologically); do not trust caller ordering.
    c = max(tier0, key=lambda x: str(x.get("pubDate") or ""))
    day = ""
    try:
        day = datetime.fromisoformat(
            str(c.get("pubDate", "")).replace("Z", "+00:00")
        ).strftime("%b %d").replace(" 0", " ")
    except Exception:
        day = str(c.get("pubDate", ""))[:10]
    provider = (c.get("provider") or "").strip()
    head = f"{day} · {provider}: " if day or provider else ""
    return head + str(c["title"]).strip()


def _packet_record(tk, ta_rec, row, warning, specials, headline=None,
                   changes=None, short_trend=None):
    ta_rec = ta_rec or {}
    row = row or {}
    status = ta_rec.get("status") or ("ok" if row else "no_data")
    notes = []
    if status != "ok":
        notes.append("insufficient TA history/data")
    if tk in INDEX_TICKERS:
        notes.append("index — no company fundamentals; "
                     "judge on TA/macro only")
    elif not row:
        notes.append("no watchlist fundamentals row yet (pending)")
    tf = ta_rec.get("timeframes") or {}
    daily = tf.get("daily") or {}
    weekly = tf.get("weekly") or {}
    area = ta_rec.get("area") or {}
    fund = ta_rec.get("fundamentals") or {}
    opts = ta_rec.get("options") or {}
    hl = ta_rec.get("hl") or {}
    # Fib 61.8% (spec §24 display rule): only when near or
    # confluent — daily first, else weekly.
    fib = None
    for _f in ((ta_rec.get("fib") or {}).get("daily"),
               (ta_rec.get("fib") or {}).get("weekly")):
        if _f and (_f.get("near") or _f.get("confluent")):
            fib = {"level": _r(_f.get("level")),
                   "kind": _f.get("kind")}
            break
    # Unfilled bullish FVG below price: daily first, else weekly.
    fvg_below = None
    for _t in ("daily", "weekly"):
        _b = ((hl.get("fvg") or {}).get(_t) or {}).get("below")
        if _b:
            fvg_below = {"low": _r(_b.get("low")),
                         "high": _r(_b.get("high"))}
            break
    _im = opts.get("implied_move") or {}
    def wall(w):
        if not w:
            return None
        return _clean({"strike": _r(w.get("strike")),
                       "oi_share_pct": _r(
                           (w.get("oi_share") or 0) * 100, 1),
                       "extreme": w.get("oi_extreme") or None})
    # Full price action (John, 2026-12-11): weekly + daily swing
    # structure, candlestick, chart pattern, gap, RSI divergence
    # and FVG zones both sides incl. virgin — the packet carried
    # only structure_daily/divergence_daily/fvg_below before, so
    # location evidence (CELH call wall + range top + FVG supply
    # overhead) went uncited. volume_confirmed = the engine's
    # volume gate passed (scored); False = display-only light vol.
    def _fvg_zone(z):
        if not z:
            return None
        return _clean({
            "low": _r(z.get("low")), "high": _r(z.get("high")),
            "filled_pct": _r(z.get("filled_pct"), 0),
            "virgin": True if (z.get("filled_pct") or 0) == 0
                      else None})
    def _pa(ind):
        if not ind:
            return None
        candle = ind.get("candle_pattern") or {}
        chart = ind.get("chart_pattern") or {}
        gap = ind.get("gap") or {}
        fvg = ind.get("fvg") or {}
        return _clean({
            "structure": ind.get("structure"),
            "structure_flip": ind.get("structure_flip") or None,
            "candle": _clean({
                "kind": candle.get("kind"),
                "volume_confirmed": candle.get("scored")}),
            "chart_pattern": _clean({
                "kind": chart.get("kind"),
                "neckline": _r(chart.get("neckline")),
                "fresh_break": chart.get("fresh_break"),
                "volume_confirmed": chart.get("scored")}),
            "gap": _clean({
                "dir": gap.get("dir"), "held": gap.get("held"),
                "size_atr": _r(gap.get("size_atr")),
                "volume_confirmed": gap.get("scored")}),
            "divergence": ind.get("divergence"),
            "bos": _clean({
                "dir": (ind.get("bos") or {}).get("dir"),
                "kind": (ind.get("bos") or {}).get("kind"),
                "level": _r((ind.get("bos") or {}).get("level")),
                "bars_ago": (ind.get("bos") or {}).get("bars_ago"),
                "fresh": (ind.get("bos") or {}).get("fresh") or None,
                "volume_confirmed": (ind.get("bos") or {}).get(
                    "volume_confirmed")}),
            "fvg": _clean({
                "below": _fvg_zone(fvg.get("below")),
                "above": _fvg_zone(fvg.get("above")),
                "below_virgin": _fvg_zone(fvg.get("below_virgin")),
                "above_virgin": _fvg_zone(fvg.get("above_virgin"))}),
        }) or None
    price_action = _clean({"weekly": _pa(weekly),
                           "daily": _pa(daily)}) or None
    flags = [f for f in ("undervalued", "high_debt", "trap_flag",
                         "opp_flag", "burning_cash", "diluting",
                         "buyback", "squeeze") if row.get(f)]
    f13 = [{"mgr": m.get("mgr"), "action": m.get("action"),
            "m": _r((m.get("dollars") or 0) / 1e6)}
           for m in (row.get("f13_moves") or [])[:3]]
    rec = {
        "ticker": tk,
        "name": row.get("name") or ta_rec.get("name"),
        "name_cn": row.get("name_cn") or ta_rec.get("name_cn"),
        "sector": row.get("sector"),
        "price": _r(ta_rec.get("price") or row.get("close")),
        "day_change_pct": _r(row.get("day_change_pct"), 1),
        "as_of": ta_rec.get("as_of"),
        "status": status,
        "data_note": "; ".join(notes) or None,
        # Friday headline check only (spec §34): one material line
        # when a tier-0 item exists, else None (dropped by _clean).
        "headline": headline,
        "ta": {
            "call": ("Conflict" if ta_rec.get("call") == "Sideways"
                     else ta_rec.get("call")),
            "bearish_fade": ta_rec.get("bearish_fade") or None,
            "monthly_conviction": ta_rec.get("monthly_conviction"),
            "vote": ta_rec.get("vote"),
            "biases": ta_rec.get("biases"),
            "rationale": ta_rec.get("rationale"),
            "trader_flag": ta_rec.get("trader_flag"),
            "trader_rr": ta_rec.get("trader_rr"),
            "buy_area": area.get("buy") or None,
            "sell_area": area.get("sell") or None,
            "area_reasons": (area.get("buy_reasons") or []) +
                            (area.get("sell_reasons") or []),
            "warning": (warning or {}).get("why"),
            "turnaround": _clean({
                "signs": (ta_rec.get("turnaround") or {}).get("signs"),
                "confirmed": (ta_rec.get("turnaround") or {})
                .get("confirmed") or None}),
            "monthly_trend": ta_rec.get("monthly_trend"),
            "monthly_macd_up": ta_rec.get("monthly_macd_up"),
            "align_up": ta_rec.get("align_up"),
            "align_down": ta_rec.get("align_down"),
            "align_breadth_up": ta_rec.get("align_breadth_up"),
            "align_breadth_down": ta_rec.get("align_breadth_down"),
            "bw_pct_rank_1y": _r(ta_rec.get("bw_pct_rank_1y"), 1),
            "trigger_danger": (hl.get("trigger_danger") or None),
            "trader_note": ta_rec.get("trader_note"),
            "trader_lt": ta_rec.get("trader_lt") or None,
            "macro_notes": ta_rec.get("macro_notes"),
            "changes": changes,
            "regime_conflict": ta_rec.get("regime_conflict") or None,
        },
        "levels": {
            # Shelf S/R (John, 2026-12-11 full replacement):
            # nearest decently strong weekly consolidation level
            # each side, with kind/zone/next/broken/ATH-ATL.
            "support": _r(ta_rec.get("support")),
            "resistance": _r(ta_rec.get("resistance")),
            "sr": _clean(ta_rec.get("sr") or {}),
            # Level strength from shelf evidence (score label,
            # touches, weeks in band, test episodes).
            "support_strength": _clean(
                (ta_rec.get("level_strength") or {})
                .get("support") or {}),
            "resistance_strength": _clean(
                (ta_rec.get("level_strength") or {})
                .get("resistance") or {}),
            "sell_zone": [_r((ta_rec.get("sell_zone") or {}).get("low")),
                          _r((ta_rec.get("sell_zone") or {})
                             .get("high"))]
                         if ta_rec.get("sell_zone") else None,
            "bearish_confirmation": _r(ta_rec.get("sell_trigger")),
            "fib_61_8": fib,
            "fvg_below": fvg_below,
            "bollinger_lower": _r(row.get("lower")),
            "bollinger_upper": _r(row.get("upper")),
            "dist_to_lower_pct": _r(row.get("dist_to_lower_pct"), 1),
        },
        "momentum": {
            "rsi_weekly": _r(ta_rec.get("rsi_weekly"), 0),
            "rsi_daily": _r(ta_rec.get("rsi_daily"), 0),
            "kdj_daily_k": _r(daily.get("kdj_k"), 0),
            "kdj_daily_d": _r(daily.get("kdj_d"), 0),
            "kdj_weekly_k": _r(weekly.get("kdj_k"), 0),
            "kdj_weekly_d": _r(weekly.get("kdj_d"), 0),
            "kdj_weekly_j": _r(weekly.get("kdj_j"), 0),
            "j_extreme": _clean(hl.get("j_extreme") or {}),
            "macd_daily_above_signal": daily.get("macd_above_signal"),
            "structure_daily": daily.get("structure"),
            "divergence_daily": daily.get("divergence"),
            "vol_ratio": _r(row.get("vol_ratio")),
        },
        "price_action": price_action,
        "flow": {
            "cmf_daily": _r(ta_rec.get("cmf_daily"), 3),
            "cmf_weekly": _r(ta_rec.get("cmf_weekly"), 3),
            "cmf_state": ta_rec.get("cmf_state"),
            "quiet_accumulating": ta_rec.get("cmf_accumulating")
                                  or None,
            "quiet_distributing": ta_rec.get("cmf_distributing")
                                  or None,
            "rs_3m_pct": _r(ta_rec.get("rs_3m_pct"), 1),
            "rs_dir": ta_rec.get("rs_dir"),
            "rs_state": ta_rec.get("rs_state"),
            "sector_rs_pct": _r(ta_rec.get("sector_rs_pct"), 1),
            "sector_rs_rising": ta_rec.get("sector_rs_rising"),
            "sector_benchmark": ta_rec.get("sector_benchmark"),
            "momentum_icons": ta_rec.get("momentum_icons"),
            "momentum_norm": _r(ta_rec.get("momentum_norm"), 3),
            "rs20_pct": _r(ta_rec.get("rs20"), 1),
        },
        "earnings": {"next": ta_rec.get("earnings_next"),
                     "in_days": ta_rec.get("earnings_in_days")},
        "options": {"put_wall": wall(opts.get("put_wall")),
                    "call_wall": wall(opts.get("call_wall")),
                    "max_pain": _r(opts.get("max_pain")),
                    "thin": opts.get("thin") or None,
                    "implied_move_pct": _r(_im.get("pct"), 1),
                    "implied_move_expiry": _im.get("expiry"),
                    "implied_move_strike": _r(_im.get("strike"))},
        "fundamentals": {
            "score": "n/a" if row.get("score_na") else row.get("score"),
            "score_tier": row.get("score_tier"),
            # Health legs in order ROIC·Margins·Cash·R40·Growth·
            # Leverage·Dilution (g/a/r green/amber/red, null hollow)
            # — the points behind the /10 score, not the tip blob.
            "health_dots": row.get("health_dots"),
            "value": row.get("value_verdict"),
            "revenue_growth_pct": _r(row.get("revenue_growth"), 1),
            "pe": _r(row.get("pe"), 1),
            "forward_pe": _r(row.get("forward_pe"), 1),
            "pe15y": _r(row.get("pe15y"), 1),
            "pe15y_vs": _r(row.get("pe15y_vs"), 0),
            "ps": _r(row.get("ps"), 1),
            "fcf_yield_pct": _r(row.get("fcf_yield"), 1),
            "fcf_yoy_pct": _r(row.get("fcf_yoy"), 0),
            "fair_value": _r(row.get("fair_value")),
            "fv_pct": _r(row.get("fv_pct"), 1),
            "fair_pe": _r(row.get("fair_pe"), 1),
            "fv_growth": _r(row.get("fv_growth"), 1),
            "peg_read": _r(row.get("peg_read"), 1),
            "ebitda_margin": _r(row.get("ebitda_margin"), 1),
            "margin_trend": _r(row.get("margin_trend"), 1),
            "rule40": _r(row.get("rule40"), 1),
            "rule40_fcf": _r(row.get("rule40_fcf"), 1),
            "debt_to_equity": _r(row.get("debt_to_equity"), 2),
            "int_coverage": _r(row.get("int_coverage"), 1),
            "runway_years": _r(row.get("runway_years"), 1),
            "shares_3y_pct": _r(row.get("shares_3y"), 1),
            "opp_count": row.get("opp_count"),
            "trap_count": row.get("trap_count"),
            "analyst_count": row.get("analyst_count"),
            "analyst_mean": _r(row.get("analyst_mean"), 2),
            "analyst_target": _r(row.get("analyst_target")),
            "analyst_rec": row.get("analyst_rec"),
            "market_cap_b": _r((row.get("market_cap") or 0) / 1e9, 1)
                if row.get("market_cap") else None,
            "put_call_ratio": _r(row.get("put_call"), 2),
            "earn_surprise": row.get("earn_surprise"),
            "vs_ttm_high_pct": _r(row.get("vs_ttm_high"), 0),
            "beta": _r(row.get("beta")),
            "flags": flags,
            "lean": fund.get("lean"),
            "positives": fund.get("positives"),
            "negatives": fund.get("negatives"),
        },
        "estimate_revisions": {
            "pct_90d": _r(row.get("est_rev_pct"), 1),
            "state": row.get("est_rev_state"),
            "up": row.get("est_rev_up"), "down": row.get("est_rev_down"),
        },
        "holders": {
            "insider_net_m_3m": _r(
                (row.get("insider_net_dollars_3m") or 0) / 1e6, 1)
                if row.get("insider_net_dollars_3m") is not None else None,
            "insider_avg_buy_price_3m": _r(
                row.get("insider_avg_buy_price_3m")
                if row.get("insider_avg_buy_price_3m") is not None
                else ta_rec.get("insider_avg_buy_price_3m")),
            "insider_buy_m_3m": _r(
                ((row.get("insider_buy_dollars_3m")
                  if row.get("insider_buy_dollars_3m") is not None
                  else ta_rec.get("insider_buy_dollars_3m")) or 0)
                / 1e6, 1)
                if (row.get("insider_buy_dollars_3m") is not None
                    or ta_rec.get("insider_buy_dollars_3m")
                    is not None) else None,
            "short_pct": _r(ta_rec.get("short_pct")
                            if ta_rec.get("short_pct") is not None
                            else row.get("short_pct"), 1),
            "days_to_cover": _r(ta_rec.get("days_to_cover")
                                if ta_rec.get("days_to_cover")
                                is not None
                                else row.get("days_to_cover"), 1),
            "short_pct_change_pp": (short_trend or {}).get("change_pp"),
            "short_pct_base_date": (short_trend or {}).get("base_date"),
            "short_lookback_days": (short_trend or {}).get(
                "lookback_days"),
            "f13_net_m": _r((row.get("f13_net_dollars") or 0) / 1e6, 1)
                if row.get("f13_net_dollars") is not None else None,
            "f13_moves": f13,
            "cn_inst_net_m": _r(
                (row.get("cn_inst_net_value") or 0) / 1e6, 1)
                if row.get("cn_inst_net_value") is not None else None,
            "cn_northbound_pct_float": _r(
                (row.get("cn_northbound") or {}).get("pct_float")),
            "cn_northbound_change_pct": _r(
                (row.get("cn_northbound") or {}).get("change_pct"), 1),
        },
        "specials": specials.get(tk),
    }
    return _clean(rec)


def build_packet(region, base=BASE, headlines=False,
                  headline_fetch=None, breadth=False, breadth_fn=None):
    """Packet for judging. `headlines=True` runs the Friday-only
    headline check (one tier-0 line per ticker when one exists);
    `breadth=True` adds packet-level market breadth (% above the
    50-day + advance/decline for the monitor universe, via the
    shared history cache — a cold session cache downloads the
    universe, a few minutes). Every other caller (store,
    detect-material) leaves both off, so no network happens
    outside Friday generation. `headline_fetch` / `breadth_fn`
    are test seams.
    """
    import time
    cfg = REGIONS[region]
    ta = _load(base, cfg["ta"], {}) or {}
    dump = _load(base, cfg["watchlist_dump"], {}) or {}
    rows = {r.get("ticker"): r for r in dump.get("stocks") or []}
    warnings = {w.get("ticker"): w for w in ta.get("warnings") or []}
    specials = _specials(region, base)
    changes = {c.get("ticker"): c.get("changes")
               for c in ta.get("major_changes") or []
               if c.get("ticker") and c.get("changes")}
    short_hist = _load_short_history(base)
    breadth_data = (market_breadth(region, base,
                                   download_fn=breadth_fn)
                    if breadth else None)
    tickers = (watchlist_tickers(region, base)
               + INDEX_OPINION_TICKERS[region])
    prior_feed = _load(base, cfg["feed"], {}) or {}
    prior = prior_feed.get("opinions") or {}
    macro = ta.get("macro") or {}
    instructions = (
        "For each ticker judge buy/sell/hold as Strider would "
        "trade it now, from this packet only. Hold when neither "
        "buy nor sell is honest. Format (John-approved NVO mock): "
        "verdict + conviction (low/medium/high); reason = 2-3 "
        "sentences balancing valuation/fundamentals vs trend/"
        "flow, ending with what would change the verdict (buy "
        "trigger/pullback level and sell invalidation level from "
        "the packet levels); risk = the main risk in one short "
        "phrase. Also populate numeric buy_trigger and "
        "sell_invalidation when packet levels support them. "
        "The reason must name the strongest evidence AGAINST "
        "the verdict when it is material — an options wall or "
        "max pain on the wrong side, buying into shelf "
        "resistance or selling into shelf support, opposing "
        "price action (bearish divergence, shooting star / "
        "bearish engulfing, double top, FVG supply overhead, "
        "or the bullish mirrors against a sell) — not only "
        "the supporting case; conviction reflects that "
        "balance. price_action carries weekly+daily swing "
        "structure, candlestick, chart pattern with neckline, "
        "gap (held/filled, size in ATRs), RSI divergence, "
        "FVG zones both sides (virgin = never traded into) and "
        "bos (most recent break of structure: kind bos = with "
        "prior structure, choch = against it / structure "
        "change, break = mixed prior; fresh = within 5 bars); "
        "volume_confirmed false means light-volume, "
        "display-only in the TA vote — weigh it less."
        " health_dots are the 7 Health legs in order ROIC·"
        "Margins·Cash·R40·Growth·Leverage·Dilution (g/a/r "
        "green/amber/red, null hollow). implied_move_pct is the "
        "ATM-straddle expected swing into the named expiry (first "
        "expiry at/after earnings, else nearest) — a Buy/Sell "
        "into a large expected move needs a wider margin. "
        "short_pct_change_pp is the change in short % of float "
        "vs ~3 months ago (short_lookback_days states the actual "
        "span; null until history accumulates). "
        "levels.support/resistance are shelf levels (nearest "
        "decently strong weekly consolidation; kind says shelf/"
        "gap/band/range bound/big-move origin/ATH/ATL, monthly "
        "marks a monthly-chart extension with age). levels.sr "
        "carries zone lo-hi, next level each side, broken "
        "levels overhead/below, and ATH/ATL distance. "
        "support_strength/resistance_strength give each level's "
        "strength label (strong/medium/weak from shelf score) "
        "with touches, weeks in band and test episodes. Weigh "
        "it when picking buy triggers and invalidations: a "
        "strong shelf support is a likelier bounce point and a "
        "cleaner invalidation; a weak, monthly-extended or "
        "broken level deserves a wider margin or the next "
        "level." + (" reason_zh and risk_zh required (bilingual)."
                     " The macro line's US VIX is S&P implied vol —"
                     " US/global risk context only: weight it"
                     " lightly for A-shares and never cite it as"
                     " primary evidence for a CN verdict."
                     if region == "cn" else ""))
    if breadth_data:
        instructions += (
            " breadth is the % of the monitor universe above its "
            "50-day average plus advance/decline on the packet "
            "as_of — weight it for index calls, lightly for "
            "single names.")
    if headlines:
        instructions += (
            " A `headline` line, when present, is one material "
            "company-specific headline from the past week "
            "(guidance, regulatory action, M&A, etc.). It never "
            "overrides TA/fundamentals — it may only tip a close "
            "call or add a risk line to the reason.")
    stocks = []
    for tk in tickers:
        ta_rec = (ta.get("stocks") or {}).get(tk)
        row = rows.get(tk)
        hl = None
        if headlines:
            name = (row or {}).get("name") or (ta_rec or {}).get("name")
            hl = headline_line(tk, name, fetch_fn=headline_fetch)
            if headline_fetch is None:
                time.sleep(0.3)  # stay polite to Yahoo
        stocks.append(dict(_packet_record(
            tk, ta_rec, row, warnings.get(tk), specials, headline=hl,
            changes=changes.get(tk),
            short_trend=short_interest_trend(tk, short_hist)),
            **({"prior_opinion": prior[tk]} if tk in prior else {})))
    return {
        "region": region,
        "as_of": ta.get("as_of"),
        "ta_run_date": ta.get("run_date"),
        "watchlist_dump_as_of": dump.get("as_of"),
        "regime": ta.get("market_regime"),
        "macro": macro.get("line"),
        "breadth": breadth_data,
        "instructions": instructions,
        "tickers": tickers,
        "prior_generated_date": prior_feed.get("generated_date"),
        "headlines_checked": True if headlines else None,
        "stocks": stocks,
    }


def empty_feed(region):
    return {"region": region, "generated_date": None, "as_of": None,
            "opinions": {}}


def _atomic_write(path, data):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path),
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def ensure_empty(region, base=BASE):
    """Create the empty-shape feed file if absent (frontend contract
    exists before the first Friday; block hides on empty opinions)."""
    path = os.path.join(base, REGIONS[region]["feed"])
    if not os.path.exists(path):
        _atomic_write(path, empty_feed(region))
        return True
    return False


def _normalize_input(data):
    if isinstance(data, dict) and isinstance(data.get("opinions"), dict):
        return data["opinions"]
    if isinstance(data, list):
        return {item.get("ticker"): item for item in data
                if isinstance(item, dict)}
    if isinstance(data, dict):
        return data
    raise ValueError("input must be {opinions:{...}}, {TICKER:{...}}, "
                     "or a list of {ticker,...}")


def validate(region, opinions, packet, expected=None):
    """Return cleaned opinions dict or raise ValueError. Exact
    packet coverage (watchlist + index pair), no
    unknown/missing, non-empty reason (reason_zh required for CN)."""
    expected = list(expected or packet["tickers"])
    got = set(opinions)
    missing = [t for t in expected if t not in got]
    unknown = sorted(got - set(expected))
    if missing or unknown:
        raise ValueError(f"coverage mismatch: missing={missing} "
                         f"unknown={unknown}")
    by_tk = {s["ticker"]: s for s in packet["stocks"]}
    cleaned = {}
    for tk in expected:
        op = opinions[tk]
        if not isinstance(op, dict):
            raise ValueError(f"{tk}: opinion must be an object")
        verdict = str(op.get("verdict") or "").lower()
        if verdict not in VERDICTS:
            raise ValueError(f"{tk}: verdict must be buy/sell/hold")
        conviction = op.get("conviction")
        if conviction is not None:
            conviction = str(conviction).lower()
            if conviction not in CONVICTIONS:
                raise ValueError(f"{tk}: conviction must be "
                                 "low/medium/high")
        reason = str(op.get("reason") or "").strip()
        if not reason:
            raise ValueError(f"{tk}: empty reason")
        reason_zh = (str(op["reason_zh"]).strip()
                     if op.get("reason_zh") else None)
        if region == "cn" and not reason_zh:
            raise ValueError(f"{tk}: reason_zh required for CN")
        risk = str(op["risk"]).strip() if op.get("risk") else None
        risk_zh = (str(op["risk_zh"]).strip()
                   if op.get("risk_zh") else None)
        if region == "cn" and risk and not risk_zh:
            raise ValueError(f"{tk}: risk_zh required when risk given")
        rec = by_tk.get(tk) or {}
        triggers = {}
        for field in ("buy_trigger", "sell_invalidation"):
            value = op.get(field)
            if value is None:
                triggers[field] = None
                continue
            if (isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(value) or value <= 0):
                raise ValueError(
                    f"{tk}: {field} must be positive/finite")
            triggers[field] = round(float(value), 2)
        cleaned[tk] = {
            "verdict": verdict, "conviction": conviction,
            "reason": reason, "reason_zh": reason_zh,
            "risk": risk, "risk_zh": risk_zh,
            "price": op.get("price", rec.get("price")),
            "as_of": op.get("as_of", rec.get("as_of")
                             or packet.get("as_of")),
            **triggers,
            "context": {
                "ta_call": (rec.get("ta") or {}).get("call"),
                "trader_flag": (rec.get("ta") or {}).get(
                    "trader_flag"),
                "earnings_next": (rec.get("earnings") or {}).get(
                    "next"),
                "est_rev_pct": (rec.get("estimate_revisions")
                                or {}).get("pct_90d"),
                "est_rev_state": (rec.get("estimate_revisions")
                                  or {}).get("state"),
                "price": rec.get("price"),
                "as_of": rec.get("as_of") or packet.get("as_of"),
            },
        }
    return cleaned


def append_ledger(region, generated_date, as_of, opinions, base=BASE):
    """Point-in-time ledger, idempotent per region/ticker/
    opinion_date/update_reason. A material update is a separate row
    from the Friday opinion; scoring dedupes same ticker/as_of."""
    path = os.path.join(base, LEDGER)
    keep = []
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except Exception:
                    keep.append(line)
                    continue
                op = opinions.get(row.get("ticker"))
                if op is not None and row.get("region") == region:
                    row_date = (row.get("updated_date")
                                or row.get("generated_date"))
                    op_date = (op.get("updated_date")
                               or generated_date)
                    if (row_date == op_date
                            and row.get("update_reason")
                            == op.get("update_reason")):
                        continue
                keep.append(line)
    for tk, op in opinions.items():
        keep.append(json.dumps(
            {"region": region, "generated_date": generated_date,
             "as_of": as_of, "ticker": tk, **op},
            ensure_ascii=False, separators=(",", ":")))
    fd, tmp = tempfile.mkstemp(dir=base, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            f.write("\n".join(keep) + "\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def store(region, data, base=BASE, generated_date=None):
    """Validate + write feed file + ledger. On validation failure
    nothing is written (prior good feed preserved)."""
    packet = build_packet(region, base)
    opinions = validate(region, _normalize_input(data), packet)
    generated_date = generated_date or datetime.now(
        ZoneInfo("Asia/Shanghai")).date().isoformat()
    for op in opinions.values():
        op["updated_date"] = generated_date
        op["update_reason"] = "friday_refresh"
    feed = {"region": region, "generated_date": generated_date,
            "as_of": packet.get("as_of"), "opinions": opinions}
    _atomic_write(os.path.join(base, REGIONS[region]["feed"]), feed)
    append_ledger(region, generated_date, packet.get("as_of"),
                  opinions, base)
    return feed


def detect_material(region, base=BASE, packet=None):
    """Material-change detector only; generates no opinions.

    Triggers: earnings date change/passed, trader-flag change,
    price crossing stored buy_trigger/sell_invalidation,
    estimate-revision state change or >=5-point pct move, TA call
    change. Comparison is stored opinion context vs current packet.
    """
    packet = packet or build_packet(region, base)
    feed = _load(base, REGIONS[region]["feed"], {}) or {}
    prior = feed.get("opinions") or {}
    affected = []
    for rec in packet["stocks"]:
        tk = rec["ticker"]
        op = prior.get(tk)
        if not op:
            continue
        ctx = op.get("context") or {}
        reasons = []
        cur_earn = (rec.get("earnings") or {}).get("next")
        old_earn = ctx.get("earnings_next")
        if old_earn and packet.get("as_of") and \
                old_earn <= packet["as_of"] and cur_earn != old_earn:
            reasons.append(f"earnings_passed:{old_earn}")
        elif old_earn != cur_earn and (old_earn or cur_earn):
            # Only when a stored context exists; old opinions without
            # context cannot prove an earnings change.
            if ctx:
                reasons.append(
                    f"earnings_date_changed:{old_earn}->{cur_earn}")
        cur_flag = (rec.get("ta") or {}).get("trader_flag")
        if ctx and ctx.get("trader_flag") != cur_flag:
            reasons.append(
                f"trader_flag_changed:{ctx.get('trader_flag')}->{cur_flag}")
        cur_call = (rec.get("ta") or {}).get("call")
        # Sideways relabeled Conflict 2026-12-11: normalize old
        # stored context so the rename alone is not a material change.
        _old_call = ("Conflict" if ctx.get("ta_call") == "Sideways"
                     else ctx.get("ta_call"))
        if ctx and _old_call != cur_call:
            reasons.append(
                f"ta_call_changed:{ctx.get('ta_call')}->{cur_call}")
        cur_est = rec.get("estimate_revisions") or {}
        if ctx and ctx.get("est_rev_state") != cur_est.get("state"):
            reasons.append(
                "estimate_revision_state_changed:"
                f"{ctx.get('est_rev_state')}->{cur_est.get('state')}")
        old_pct, cur_pct = ctx.get("est_rev_pct"), cur_est.get("pct_90d")
        if isinstance(old_pct, (int, float)) and \
                isinstance(cur_pct, (int, float)) and \
                abs(cur_pct - old_pct) >= 5:
            reasons.append(
                f"estimate_revision_pct_changed:{old_pct}->{cur_pct}")
        old_price = ctx.get("price") or op.get("price")
        cur_price = rec.get("price")
        for field in ("buy_trigger", "sell_invalidation"):
            level = op.get(field)
            if isinstance(level, (int, float)) and \
                    isinstance(old_price, (int, float)) and \
                    isinstance(cur_price, (int, float)) and \
                    old_price != cur_price and \
                    (old_price - level) * (cur_price - level) <= 0 and \
                    not (old_price == level and cur_price == level):
                reasons.append(
                    f"price_crossed_{field}:{level} "
                    f"({old_price}->{cur_price})")
        if reasons:
            affected.append({"ticker": tk, "reasons": reasons,
                             "prior_opinion": op,
                             "current": rec})
    return {"region": region, "as_of": packet.get("as_of"),
            "generated_date": feed.get("generated_date"),
            "tickers": [a["ticker"] for a in affected],
            "affected": affected}


def store_partial(region, data, tickers, base=BASE, updated_date=None,
                  reason=None):
    """Replace only affected tickers. Original Friday
    generated_date is preserved; each replaced opinion carries
    updated_date/update_reason and appends a ledger row. A packet
    ticker not yet in the feed (e.g. CN indices added 2026-12-11
    after that Friday's store) may be added the same way."""
    tickers = list(dict.fromkeys(tickers or []))
    if not tickers:
        raise ValueError("partial update needs affected tickers")
    feed_path = os.path.join(base, REGIONS[region]["feed"])
    feed = _load(base, REGIONS[region]["feed"], None)
    if not feed or not feed.get("opinions"):
        raise ValueError("no stored Friday opinions to update")
    packet = build_packet(region, base)
    unknown = [t for t in tickers
               if t not in feed["opinions"]
               and t not in packet["tickers"]]
    if unknown:
        raise ValueError(f"affected tickers not in stored feed: {unknown}")
    raw = _normalize_input(data)
    opinions = validate(region, raw, packet, expected=tickers)
    updated_date = updated_date or datetime.now(
        ZoneInfo("Asia/Shanghai")).date().isoformat()
    for tk, op in opinions.items():
        op["updated_date"] = updated_date
        op["update_reason"] = (
            (raw.get(tk) or {}).get("update_reason") or reason
            or "material_change")
        feed["opinions"][tk] = op
    feed["as_of"] = packet.get("as_of") or feed.get("as_of")
    _atomic_write(feed_path, feed)
    append_ledger(region, feed.get("generated_date"),
                  packet.get("as_of"), opinions, base)
    return feed


BENCHMARKS = {"us": "SPY", "cn": "510300.SS"}
HOLD_BAND_PCT = 1.0


def _hit(verdict, excess_pct):
    if verdict == "buy":
        return excess_pct > 0
    if verdict == "sell":
        return excess_pct < 0
    return abs(excess_pct) <= HOLD_BAND_PCT


def _series_map(series):
    if not series:
        return {}, []
    if isinstance(series, dict):
        items = sorted(series.items())
    else:
        items = sorted(series)
    dates = [d for d, _ in items]
    return dict(items), dates


def score_opinion(op, series, rule_call=None):
    """Score one opinion at 5/20 trading days, exact bars only.

    Entry is opinion as_of and must exist for stock and benchmark.
    Exit is the horizon-th later stock trading bar; benchmark must
    have that exact date (no stale substitution). Buy hit excess>0,
    Sell hit excess<0, Hold hit |excess|<=1%.
    """
    bench_tk = BENCHMARKS[op["region"]]
    stock, dates = _series_map(series.get(op["ticker"]))
    bench, _ = _series_map(series.get(bench_tk))
    out = {}
    entry = op.get("as_of")
    if entry not in stock or entry not in bench:
        return {str(h): None for h in (5, 20)}
    idx = dates.index(entry)
    rule_verdict = {"Up": "buy", "Down": "sell",
                    "Sideways": "hold"}.get(rule_call)
    for horizon in (5, 20):
        if idx + horizon >= len(dates):
            out[str(horizon)] = None
            continue
        exit_date = dates[idx + horizon]
        if exit_date not in bench:
            out[str(horizon)] = None
            continue
        stock_ret = (stock[exit_date] / stock[entry] - 1) * 100
        bench_ret = (bench[exit_date] / bench[entry] - 1) * 100
        excess = stock_ret - bench_ret
        row = {"exit_date": exit_date,
               "return_pct": round(stock_ret, 3),
               "benchmark_return_pct": round(bench_ret, 3),
               "excess_pct": round(excess, 3),
               "hit": _hit(op["verdict"], excess),
               "benchmark": bench_tk}
        if rule_verdict:
            row["rule_call"] = rule_call
            row["rule_verdict"] = rule_verdict
            row["rule_hit"] = _hit(rule_verdict, excess)
            row["agreement"] = rule_verdict == op["verdict"]
        out[str(horizon)] = row
    return out


def _aggregate(rows):
    groups = {}
    def add(name, row, horizon, score):
        g = groups.setdefault((name, horizon), [])
        g.append((row, score))
    for row in rows:
        for horizon, score in row["scores"].items():
            if not score:
                continue
            add("overall", row, horizon, score)
            add(f"region={row['region']}", row, horizon, score)
            add(f"verdict={row['verdict']}", row, horizon, score)
            add(f"conviction={row.get('conviction') or 'unknown'}",
                row, horizon, score)
            add(f"region={row['region']}:verdict={row['verdict']}",
                row, horizon, score)
    out = []
    for (name, horizon), items in sorted(groups.items()):
        excess = [s["excess_pct"] for _, s in items]
        compared = [s for _, s in items if "rule_hit" in s]
        dates = {r.get("as_of") for r, _ in items}
        out.append({
            "group": name, "horizon": int(horizon), "n": len(items),
            "distinct_dates": len(dates),
            "hits": sum(s["hit"] for _, s in items),
            "hit_rate": round(
                sum(s["hit"] for _, s in items) / len(items) * 100, 1),
            "mean_excess_pct": round(statistics.mean(excess), 3),
            "median_excess_pct": round(statistics.median(excess), 3),
            "conclusive": len(items) >= 15 and len(dates) >= 5,
            "rule_compared": len(compared),
            "agreement": sum(s["agreement"] for s in compared),
            "ai_only_wins": sum(s["hit"] and not s["rule_hit"]
                                for s in compared),
            "ai_only_losses": sum(not s["hit"] and s["rule_hit"]
                                  for s in compared),
            "rule_only_wins": sum(s["rule_hit"] and not s["hit"]
                                  for s in compared),
            "rule_only_losses": sum(not s["rule_hit"] and s["hit"]
                                    for s in compared),
        })
    return out


def score_all(base=BASE, series=None, write=True):
    """Idempotent scorer/report. Friday and material updates are
    separate opinions, deduped by region/ticker/as_of (latest row
    wins) so same ticker/date is never double-counted."""
    path = os.path.join(base, LEDGER)
    raw = []
    if os.path.exists(path):
        raw = [json.loads(l) for l in open(path) if l.strip()]
    deduped = {}
    for row in raw:
        deduped[(row.get("region"), row.get("ticker"),
                 row.get("as_of"))] = row
    # Index opinions are never scored: SPY vs the SPY benchmark is
    # meaningless, QQQ vs SPY answers a different question than
    # the opinion asked, and 上证综指/深证成指 vs the 510300.SS
    # benchmark is near-meaningless for the indices themselves
    # (John, 2026-12-11; spec §38).
    opinions = [r for r in deduped.values()
                if r.get("ticker") not in INDEX_TICKERS]
    rule = {}
    for region, fname in (("us", "ta_calls.jsonl"),
                          ("cn", "ta_calls_cn.jsonl")):
        rpath = os.path.join(base, fname)
        if os.path.exists(rpath):
            for line in open(rpath):
                if line.strip():
                    r = json.loads(line)
                    rule[(region, r.get("ticker"),
                          r.get("date") or r.get("as_of"))] = r.get("call")
    if series is None:
        from signal_scorecard import fetch_series
        need = [r["ticker"] for r in opinions] + list(BENCHMARKS.values())
        series = fetch_series(need) if opinions else {}
    rows = []
    for op in opinions:
        scored = dict(op)
        scored["scores"] = score_opinion(
            op, series,
            rule_call=rule.get((op.get("region"), op.get("ticker"),
                                op.get("as_of"))))
        rows.append(scored)
    summary = _aggregate(rows)
    result = {"hold_band_pct": HOLD_BAND_PCT,
              "benchmarks": BENCHMARKS,
              "opinions": rows, "summary": summary}
    if write:
        _atomic_write(os.path.join(base, "ai_opinion_scores.json"),
                      result)
        lines = ["# Friday AI opinion scorecard", "",
                 "Buy hit: excess > 0. Sell hit: excess < 0. "
                 "Hold hit: |excess| <= 1%. Exact entry/exit bars; "
                 "US vs SPY, CN vs 510300.SS. Conclusive only at "
                 "n>=15 and >=5 distinct dates. Index opinions "
                 "(SPY/QQQ, 000001.SS/399001.SZ) are not scored.", ""]
        if not summary:
            lines.append("No matured opinions yet.")
        for s in summary:
            lines.append(
                f"- {s['group']} {s['horizon']}d: n={s['n']} "
                f"dates={s['distinct_dates']} hit={s['hit_rate']}% "
                f"mean excess {s['mean_excess_pct']:+.2f}% "
                f"median {s['median_excess_pct']:+.2f}% "
                f"agreement {s['agreement']}/{s['rule_compared']} "
                f"AI-only W/L {s['ai_only_wins']}/"
                f"{s['ai_only_losses']} rule-only W/L "
                f"{s['rule_only_wins']}/{s['rule_only_losses']}"
                + ("" if s["conclusive"] else " (not conclusive)"))
        with open(os.path.join(base, "ai_opinion_scorecard.md"),
                  "w") as f:
            f.write("\n".join(lines) + "\n")
    return result



def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--region", choices=sorted(REGIONS))
    ap.add_argument("--packet-out", help="write packet here "
                    "(default: stdout)")
    ap.add_argument("--headlines", action="store_true",
                    help="Friday-only headline check: one tier-0 "
                    "headline line per ticker when one exists")
    ap.add_argument("--breadth", action="store_true",
                    help="Friday-only market breadth: %% of the "
                    "monitor universe above its 50-day average "
                    "plus advance/decline (history cache; a cold "
                    "session cache downloads the universe)")
    ap.add_argument("--input", help="AI judgments JSON to store")
    ap.add_argument("--date", help="generated_date override "
                    "(YYYY-MM-DD)")
    ap.add_argument("--detect-material", action="store_true",
                    help="output material-change affected tickers")
    ap.add_argument("--partial-input",
                    help="material-update judgments JSON")
    ap.add_argument("--tickers", help="comma-separated affected "
                    "tickers for --partial-input")
    ap.add_argument("--reason", help="default update_reason")
    ap.add_argument("--score", action="store_true",
                    help="score opinions at 5/20d and write report")
    ap.add_argument("--ensure-empty", action="store_true",
                    help="create empty-shape feed file if absent")
    args = ap.parse_args(argv)
    if args.score:
        result = score_all()
        matured = sum(1 for r in result["opinions"]
                      for v in r["scores"].values() if v)
        print(f"ai opinions: {len(result['opinions'])} opinions, "
              f"{matured} matured horizon scores -> "
              "ai_opinion_scores.json, ai_opinion_scorecard.md")
        return 0
    if not args.region:
        ap.error("--region required unless --score")
    if args.detect_material:
        result = detect_material(args.region)
        text = json.dumps(result, ensure_ascii=False,
                          separators=(",", ":"))
        if args.packet_out:
            with open(args.packet_out, "w") as f:
                f.write(text)
            print(f"{args.region}: material {result['tickers']} "
                  f"-> {args.packet_out}")
        else:
            print(text)
        return 0
    if args.partial_input:
        with open(args.partial_input) as f:
            data = json.load(f)
        tickers = [t.strip() for t in (args.tickers or "").split(",")
                   if t.strip()]
        try:
            feed = store_partial(args.region, data, tickers,
                                 updated_date=args.date,
                                 reason=args.reason)
        except ValueError as e:
            print(f"REJECTED, prior feed preserved: {e}",
                  file=sys.stderr)
            return 1
        print(f"{args.region}: updated {tickers}; generated_date "
              f"preserved {feed['generated_date']}")
        return 0
    if args.ensure_empty:
        created = ensure_empty(args.region)
        print(f"{args.region}: empty feed "
              f"{'created' if created else 'already present'}")
        return 0
    if args.input:
        with open(args.input) as f:
            data = json.load(f)
        try:
            feed = store(args.region, data,
                         generated_date=args.date)
        except ValueError as e:
            print(f"REJECTED, prior feed preserved: {e}",
                  file=sys.stderr)
            return 1
        counts = {}
        for op in feed["opinions"].values():
            counts[op["verdict"]] = counts.get(op["verdict"], 0) + 1
        print(f"{args.region}: stored {len(feed['opinions'])} opinions "
              f"{counts} generated {feed['generated_date']} "
              f"as_of {feed['as_of']}")
        return 0
    packet = build_packet(args.region, headlines=args.headlines,
                           breadth=args.breadth)
    text = json.dumps(packet, ensure_ascii=False,
                      separators=(",", ":"))
    if args.packet_out:
        with open(args.packet_out, "w") as f:
            f.write(text)
        n_hl = sum(1 for s in packet["stocks"] if s.get("headline"))
        br = packet.get("breadth") or {}
        br_s = (f", breadth {br.get('pct_above_50d')}% above 50d "
                f"({br.get('advancing')}a/{br.get('declining')}d)"
                if br else ", no breadth")
        print(f"{args.region}: packet {len(packet['tickers'])} tickers, "
              f"{n_hl} with headline{br_s}, "
              f"{len(text)} bytes -> {args.packet_out}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
