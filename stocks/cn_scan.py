#!/usr/bin/env python3
"""China (CSI 300) Bollinger scanner — the mirror of bollinger_scan.py
for A-shares, built for John's dashboard US/China tier (2026-11-27).

Universe: the CSI 300 constituents (cn_universe.json, built by
build_cn_universe.py from the official csindex.com.cn constituent file) —
300 large caps from the Shanghai (.SS) and Shenzhen (.SZ) exchanges.

Signals are IDENTICAL to the US monitor: 20-period, 2 std dev Bollinger
bands on CLOSED weekly/monthly bars only; Bottoms = close <= lower band
(near = within 2% above), Tops = close >= upper band (near = within 2%
below); 14-bar Wilder RSI on closed bars. The scan math itself is reused
from bollinger_scan.py (scan_tickers / scan_intraweek / scan_monthly /
scan_intramonth and the *_tops mirrors), so there is one implementation
of the band rules, not two.

What differs from the US pipeline, and why:
- Fundamentals come from fetch_fundamentals_cn below, NOT
  bs.fetch_fundamentals: Yahoo publishes no A-share short interest,
  insider transactions or options flow, and 13F / EDGAR P/E history do
  not cover A-shares. Those fields are ABSENT from CN rows (never
  null-filled): no short_pct / days_to_cover / squeeze, no US-style
  insider_* / f13_*, no put_call*, and no news anywhere. The insider
  and institutional-holder signals DO exist for A-shares from
  Eastmoney instead — cn_holders.py attaches them as cn_insider_* /
  cn_holders / cn_inst_net_value / cn_northbound (executive buy/sell
  disclosures + quarterly top-10 tradable shareholders), and they
  feed the Backing score leg (see below). P/E history exists too,
  from Eastmoney annual EPS instead of EDGAR: cn_pe_history.py
  attaches pe15y / pe10y (+ year counts, pe15y_vs) with the same
  construction as pe_history.py — see its docstring for the
  bonus-share (送转) restatement trap and how it is defused.
- D/E normalization: Yahoo's CN debtToEquity LOOKS mixed-scale (Moutai
  0.09 next to Ping An 168), but a balance-sheet check on 2026-11-27
  (info totalDebt / balance-sheet equity vs the raw value, 14 names
  across both exchanges and the full value range) showed every sampled
  raw value is percent-style: raw/100 reproduces the computed ratio
  (Moutai 0.0009 vs computed 0.0011; Great Wall Motor 0.191 vs 0.191;
  Baosteel 0.146 vs 0.159). Moutai's 0.09 is 0.09 PERCENT — its debt is
  near zero — not a 0.09 ratio. So CN divides by 100 unconditionally,
  exactly like bs.fetch_fundamentals does for US tickers; the raw Yahoo
  value is kept in `de_raw`. (An earlier threshold rule — divide only
  when >= 20 — misread the small percents as ratios and falsely flagged
  low-leverage names like Baosteel as high-debt; do not reintroduce it.)
- P/E highlight mirrors the US two legs: trailing P/E vs its own
  history median (cn_pe_history) and vs the CSI 300 sector median
  (cn_sector_pe_medians.json, from cn_sector_pe_fetch.py).
- Tops overvalued for CN: trailing P/E above its own-history median
  AND forward P/E > 20 — the US test, now that cn_pe_history provides
  the median; the CN sector median is the fallback when a name has
  < 5 years of own history, and the tip says which reference was
  used. Overbought (RSI > 70) and the screaming / near-screaming
  sell definitions mirror the US ones on that leg.
- The /10 score (score_list.add_scores) runs unchanged — since the
  2026-12-08 redesign it is the seven Health dot families as points
  (raw /7 scaled to /10), same for US and CN; the old
  apply_cn_backing / rescale_scores_cn legs were deleted then.
  add_score_tip_zh / add_health_tip_zh / add_value_tip_zh append the
  Chinese rendering under the English score/health/value tips.
- Trap / opportunity flags: signs 1–4 are score_list's, shared with
  the US; the fifth sign (insider/fund flow) is computed from the CN
  fields by add_trap_opportunity_cn with Backing-consistent bars
  (executives net sold > ¥25M / net bought > ¥5M in 90 days;
  institutional top-10 holders beyond ±0.1% of market cap QoQ).
  score_list's own fifth sign reads US fields CN rows never carry,
  so it could never fire here — CN opportunity silently needed 4 of
  the remaining 4 signs until the 2026-11-28 fix.
- Every row carries "ccy": "CNY".
- Alert state lives in cn_*_state.json files; nothing here reads or
  writes the US state files, and vice versa.

- Suspended stocks: A-share suspensions are common, and a stock suspended
  for the whole 20-bar window has identical closes, so std = 0 and
  lower == mid == upper — it would "touch" both bands at once. The CN
  scan wrappers below drop those degenerate rows (band width zero);
  the US code has no such case to handle in practice.

Dates: like bollinger_scan.py, the closed-bar logic keys off the local
date (this VM runs UTC; Shanghai is UTC+8, so early-morning Shanghai
runs still see the previous UTC weekday — the same convention the US
monitor already lives with).

Usage (mirrors bollinger_scan.py):
  cn_scan.py scan | intraweek | monthly | intramonth
  cn_scan.py scan-tops | intraweek-tops | monthly-tops | intramonth-tops
  cn_scan.py screaming | screaming-monthly | screaming-tops | screaming-monthly-tops
  cn_scan.py universe
  cn_scan.py tickers 600519.SS 300750.SZ   # ad-hoc check, no state update
"""
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import yfinance as yf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bollinger_scan as bs
import cn_holders
import cn_pe_history
import sankey
import score_list
from state_io import save_json_atomic
import errcount

HERE = Path(__file__).resolve().parent
CN_UNIVERSE_FILE = HERE / "cn_universe.json"
CN_SECTOR_PE_MEDIANS_FILE = HERE / "cn_sector_pe_medians.json"
CN_STATE_FILE = HERE / "cn_state.json"
CN_INTRAWEEK_STATE_FILE = HERE / "cn_intraweek_state.json"
CN_MONTHLY_STATE_FILE = HERE / "cn_monthly_state.json"
CN_INTRAMONTH_STATE_FILE = HERE / "cn_intramonth_state.json"
CN_STATE_TOPS_FILE = HERE / "cn_state_tops.json"
CN_INTRAWEEK_STATE_TOPS_FILE = HERE / "cn_intraweek_state_tops.json"
CN_MONTHLY_STATE_TOPS_FILE = HERE / "cn_monthly_state_tops.json"
CN_INTRAMONTH_STATE_TOPS_FILE = HERE / "cn_intramonth_state_tops.json"

_num = score_list._num


def log(msg):
    bs.log(msg)


# ---------------------------------------------------------------------------
# Universe
# ---------------------------------------------------------------------------

def load_cn_universe():
    """CSI 300 Yahoo tickers from cn_universe.json (build_cn_universe.py)."""
    data = json.loads(CN_UNIVERSE_FILE.read_text())
    return data["tickers"]


def cn_constituents():
    """ticker -> constituent record (English name, sector, exchange)."""
    data = json.loads(CN_UNIVERSE_FILE.read_text())
    return {c["ticker"]: c for c in data.get("constituents", [])}


# ---------------------------------------------------------------------------
# Scan wrappers: bs scan math + the suspended-stock degenerate filter
# ---------------------------------------------------------------------------

def _drop_degenerate(rows, tops):
    """Drop zero-width-band rows (suspended stocks: 20 identical closes,
    std = 0, band edges equal the midline, so the close trivially sits
    on both bands)."""
    if tops:
        return [r for r in rows
                if r.get("upper") is None or r.get("mid") is None
                or r["upper"] > r["mid"]]
    return [r for r in rows
            if r.get("lower") is None or r.get("mid") is None
            or r["lower"] < r["mid"]]


def scan_tickers_cn(tickers):
    return _drop_degenerate(bs.scan_tickers(tickers), tops=False)


def scan_intraweek_cn(tickers):
    return _drop_degenerate(bs.scan_intraweek(tickers), tops=False)


def scan_monthly_cn(tickers):
    return _drop_degenerate(bs.scan_monthly(tickers), tops=False)


def scan_intramonth_cn(tickers):
    return _drop_degenerate(bs.scan_intramonth(tickers), tops=False)


def scan_tickers_tops_cn(tickers):
    return _drop_degenerate(bs.scan_tickers_tops(tickers), tops=True)


def scan_intraweek_tops_cn(tickers):
    return _drop_degenerate(bs.scan_intraweek_tops(tickers), tops=True)


def scan_monthly_tops_cn(tickers):
    return _drop_degenerate(bs.scan_monthly_tops(tickers), tops=True)


def scan_intramonth_tops_cn(tickers):
    return _drop_degenerate(bs.scan_intramonth_tops(tickers), tops=True)


# ---------------------------------------------------------------------------
# Fundamentals (CN variant of bs.fetch_fundamentals)
# ---------------------------------------------------------------------------

def normalize_de(raw):
    """Yahoo CN debtToEquity is percent-style at every magnitude
    (verified against balance-sheet debt/equity on 2026-11-27 — see the
    module docstring), so divide by 100, exactly as bs.fetch_fundamentals
    does for US tickers. Returns the ratio, or None when raw is not a
    number."""
    if not isinstance(raw, (int, float)):
        return None
    return raw / 100.0


def fetch_fundamentals_cn(sym):
    """Trailing P/E, forward P/E, P/S and leverage for one A-share.

    A trimmed copy of bs.fetch_fundamentals: same field names and the
    same high-debt / undervalued rules, minus everything Yahoo does not
    publish for A-shares (short interest, insider activity) and with the
    CN D/E normalization above. The raw D/E is kept in `de_raw`.
    """
    try:
        info = bs.info_cache.fetch_info(sym)
    except Exception:
        errcount.note('fundamentals_cn')
        return sym, {}
    # Refresh signal for the statement cache (audit item 9, mirroring
    # bs.fetch_fundamentals): mostRecentQuarter exists for A-shares
    # and matches the latest quarterly column (probed 2026-12-09).
    bs.fundamentals_cache.note_info(sym, info)
    tpe = info.get("trailingPE")
    fpe = info.get("forwardPE")
    # No 2-year forward P/E — dropped with the US pipeline 2026-11-28
    # (PEG-implied projection, display-only, never read by the page).
    ps = info.get("priceToSalesTrailing12Months")
    sector = info.get("sector")
    name = info.get("longName") or info.get("shortName")
    beta = info.get("beta")  # 5y monthly beta vs the local index
    analyst_rec = info.get("recommendationKey")
    analyst_mean = info.get("recommendationMean")
    analyst_count = info.get("numberOfAnalystOpinions")
    analyst_target = info.get("targetMeanPrice")
    de_raw = info.get("debtToEquity")  # mixed scale for CN — see normalize_de
    dte = normalize_de(de_raw)
    debt = info.get("totalDebt")
    cash = info.get("totalCash")
    mcap = info.get("marketCap")
    fcf = info.get("freeCashflow")
    rg = info.get("revenueGrowth")
    em = info.get("ebitdaMargins")
    rule40 = None
    if isinstance(rg, (int, float)) and isinstance(em, (int, float)) and em != 0.0:
        rule40 = round((rg + em) * 100, 1)
    r40_driver = None
    if isinstance(rule40, (int, float)) and rule40 > 0:
        r40_driver = "growth" if rg > em else "margin"
    rev_total = info.get("totalRevenue")
    rule40_fcf = None
    if (isinstance(rg, (int, float)) and isinstance(fcf, (int, float))
            and isinstance(rev_total, (int, float)) and rev_total > 0):
        rule40_fcf = round(rg * 100 + fcf / rev_total * 100, 1)
    fcf_yield = None
    if isinstance(fcf, (int, float)) and isinstance(mcap, (int, float)) and mcap > 0:
        fcf_yield = fcf / mcap * 100
    net_debt = (debt - cash) if isinstance(debt, (int, float)) and isinstance(cash, (int, float)) else None
    high_debt = False
    if dte is not None and (dte > bs.DEBT_EQUITY_FLAG or dte < 0):
        high_debt = True
    if net_debt is not None and mcap and net_debt > bs.NET_DEBT_MCAP_FLAG * mcap:
        high_debt = True
    undervalued = (
        isinstance(tpe, (int, float)) and 0 < tpe < bs.UNDERVALUED_PE
        and isinstance(fpe, (int, float)) and 0 < fpe < bs.UNDERVALUED_FWD_PE
        and not high_debt
    )
    out = {}
    if isinstance(mcap, (int, float)) and mcap > 0:
        out["market_cap"] = int(mcap)
    if isinstance(tpe, (int, float)):
        out["pe"] = round(tpe, 1)
    if isinstance(fpe, (int, float)):
        out["forward_pe"] = round(fpe, 1)
    if isinstance(ps, (int, float)):
        out["ps"] = round(ps, 2)
    if isinstance(fcf_yield, (int, float)):
        out["fcf_yield"] = round(fcf_yield, 1)
    if isinstance(rg, (int, float)):
        out["revenue_growth"] = round(rg * 100, 1)
    if isinstance(rule40, (int, float)):
        out["rule40"] = rule40
    if isinstance(rule40_fcf, (int, float)):
        out["rule40_fcf"] = rule40_fcf
    if isinstance(em, (int, float)) and em != 0.0:
        out["ebitda_margin"] = round(em * 100, 1)
    if r40_driver is not None:
        out["r40_driver"] = r40_driver
    if isinstance(de_raw, (int, float)):
        out["de_raw"] = round(de_raw, 2)
    if dte is not None:
        out["debt_to_equity"] = round(dte, 2)
    if isinstance(cash, (int, float)):
        out["cash"] = cash
    if isinstance(debt, (int, float)):
        out["debt"] = debt
    if net_debt is not None:
        out["net_cash"] = -net_debt
    if isinstance(sector, str) and sector:
        out["sector"] = sector
    if isinstance(name, str) and name:
        out["name"] = name
    if isinstance(analyst_rec, str) and analyst_rec:
        out["analyst_rec"] = analyst_rec
    if isinstance(analyst_mean, (int, float)):
        out["analyst_mean"] = round(analyst_mean, 2)
    if isinstance(analyst_count, (int, float)):
        out["analyst_count"] = int(analyst_count)
    if isinstance(analyst_target, (int, float)):
        out["analyst_target"] = round(analyst_target, 2)
    if isinstance(beta, (int, float)):
        out["beta"] = round(beta, 2)
    out["logo"] = f"https://assets.parqet.com/logos/symbol/{sym}"
    out["high_debt"] = high_debt
    out["undervalued"] = undervalued
    return sym, out


def _has_cjk(s):
    return any("\u4e00" <= ch <= "\u9fff" for ch in s)


def enrich_fundamentals_cn(results, max_workers=10):
    """CN mirror of bs.enrich_fundamentals, plus ccy and the csindex
    English name/sector as fallback (Yahoo's longName is Chinese for
    some A-shares; the dashboard is English)."""
    if not results:
        return results
    tickers = [r["ticker"] for r in results]
    log(f"Fetching fundamentals for {len(tickers)} CN tickers...")
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        fund = dict(ex.map(fetch_fundamentals_cn, tickers))
    cons = cn_constituents()
    for r in results:
        r.update(fund.get(r["ticker"], {}))
        r.setdefault("high_debt", False)
        r.setdefault("undervalued", False)
        c = cons.get(r["ticker"]) or {}
        if not r.get("name") or _has_cjk(str(r.get("name"))):
            if c.get("name"):
                r["name"] = c["name"]
        if c.get("name_cn"):
            r["name_cn"] = c["name_cn"]
        if not r.get("sector") and c.get("sector"):
            r["sector"] = c["sector"]
        r["ccy"] = "CNY"
    return results


# ---------------------------------------------------------------------------
# CN sector medians + own-history medians: P/E highlight + Tops overvalued
# ---------------------------------------------------------------------------

_CN_MEDIANS_CACHE = None


def cn_sector_pe_medians():
    """sector -> median trailing P/E across the CSI 300 (positive P/E
    only), from cn_sector_pe_medians.json (cn_sector_pe_fetch.py)."""
    global _CN_MEDIANS_CACHE
    if _CN_MEDIANS_CACHE is not None:
        return _CN_MEDIANS_CACHE
    medians = {}
    try:
        raw = json.loads(CN_SECTOR_PE_MEDIANS_FILE.read_text())
        medians = {s: v["median_pe"] for s, v in raw.items()
                   if isinstance(v, dict) and _num(v.get("median_pe"))}
    except Exception:
        errcount.note('cn_sector_pe_medians')
        medians = {}
    _CN_MEDIANS_CACHE = medians
    return medians


def add_pe_highlight_cn(results):
    """P/E highlight for CN rows: both legs, as the US.

    Mirrors score_list.add_pe_highlight exactly, with the CN sector
    medians as the sector reference: own-history leg (trailing P/E vs
    its cn_pe_history median, 15y/10y fallback, >= 5y) plus sector
    leg, combined green when cheap on >= 1 leg and expensive on
    neither, red when expensive on >= 1 and cheap on neither, plain
    when the legs disagree or both are neutral. A leg with no
    reference is ignored. Runs after add_pe_history_cn.
    """
    medians = cn_sector_pe_medians()
    for r in results:
        pe = r.get("pe")
        if not _num(pe) or pe <= 0:
            r["pe_vs_own_pct"] = None
            r["pe_vs_sector_pct"] = None
            r["pe_highlight"] = None
            continue
        med, _yrs = score_list._median_pe(r)
        own_pct, own = score_list._pe_leg(pe, med)
        sec_pct, sec = score_list._pe_leg(pe, medians.get(r.get("sector")))
        legs = {v for v in (own, sec) if v}
        if "cheap" in legs and "expensive" in legs:
            hl = None
        elif "cheap" in legs:
            hl = "green"
        elif "expensive" in legs:
            hl = "red"
        else:
            hl = None
        r["pe_vs_own_pct"] = round(own_pct, 1) if own_pct is not None else None
        r["pe_vs_sector_pct"] = round(sec_pct, 1) if sec_pct is not None else None
        r["pe_highlight"] = hl
    return results


def add_overvalued_cn(results):
    """Tops flags for CN rows: overvalued / overbought / screaming sell.

    Mirror of score_list.add_overvalued: overvalued = trailing P/E
    above its own-history median (15y, 10y fallback, >= 5y history —
    the same _median_pe as the Value leg, from cn_pe_history) AND
    forward P/E > 20. When a name has no own-history median, the CN
    sector median stands in, and the tip says which reference was
    used. Near screaming sell mirrors the US definition on the same
    reference: (overvalued + RSI 60-70) OR (overbought + P/E above
    the reference with forward P/E 15-20).
    """
    medians = cn_sector_pe_medians()
    for r in results:
        pe = r.get("pe")
        fwd = r.get("forward_pe")
        rsi = r.get("rsi")
        med, yrs = score_list._median_pe(r)
        own_ref = _num(med)
        if not own_ref:
            med = medians.get(r.get("sector"))
        above_med = bool(_num(pe) and pe > 0 and _num(med) and pe > med)
        r["overvalued"] = bool(above_med and _num(fwd)
                               and fwd > score_list.OVERVALUED_FWD_PE)
        r["overbought"] = bool(_num(rsi) and rsi > score_list.OVERBOUGHT_RSI)
        r["screaming_sell"] = bool(r["overvalued"] and r["overbought"])
        r["near_screaming_sell"] = bool(
            (r["overvalued"] and _num(rsi)
             and score_list.NEAR_SELL_RSI_LOW <= rsi <= score_list.OVERBOUGHT_RSI)
            or (r["overbought"] and above_med and _num(fwd)
                and score_list.NEAR_SELL_FWD_LOW <= fwd <= score_list.OVERVALUED_FWD_PE)
        )
        if not r["overvalued"]:
            r["overvalued_tip"] = None
        elif own_ref:
            r["overvalued_tip"] = (
                f"Overvalued — P/E {pe} vs its {yrs}y median of {med}, "
                f"forward P/E {fwd}.")
        else:
            r["overvalued_tip"] = (
                f"Overvalued — P/E {pe} vs its sector median of {med}, "
                f"forward P/E {fwd}.")
    return results


# ---------------------------------------------------------------------------
# Full dump enrichment (the CN subset of the US dump pipeline, in order)
# ---------------------------------------------------------------------------

def enrich_cn_rows(results, monthly=False, tops=False,
                   signal_date=None, source=None):
    """Everything the CN dashboard dumps attach, in the US dumps' order:
    fundamentals -> P/E history (cn_pe_history) -> FCF growth ->
    TTM high -> sparkline -> earnings surprises -> interest
    coverage -> share change -> margin trend -> day/month change ->
    insider + top-10 holders (Eastmoney, cn_holders) ->
    trap/opportunity (fifth sign from the CN insider/holder fields,
    add_trap_opportunity_cn) -> burning cash -> share flags ->
    (tops: overvalued) -> P/E highlight -> sankey -> scores (with
    the CN Backing override) -> rescale.
    Skipped vs the US: put/call, EDGAR validation, news — none exist
    for A-shares.
    """
    if not results:
        return results
    results = cn_pe_history.add_pe_history_cn(results)
    results = bs.add_fcf_growth(results)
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
    if monthly:
        mc = bs.fetch_month_change([r["ticker"] for r in results])
        for r in results:
            if r["ticker"] in mc:
                r["month_change_pct"] = mc[r["ticker"]]
    else:
        dc = bs.fetch_day_change([r["ticker"] for r in results])
        for r in results:
            if r["ticker"] in dc:
                r["day_change_pct"] = dc[r["ticker"]]
    cn_holders.attach_cn_holder_data(results)
    add_trap_opportunity_cn(results)
    score_list.add_burning_cash(results)
    score_list.add_share_flags(results)
    if not tops:
        score_list.add_capitulation(results, cn=True)
    if tops:
        add_overvalued_cn(results)
    add_pe_highlight_cn(results)
    results = sankey.add_sankey(results)
    score_list.add_scores(results)
    add_score_tip_zh(results)
    add_health_tip_zh(results)
    add_value_tip_zh(results)
    if signal_date and source:
        import signal_scorecard
        signal_scorecard.capture_rows(results, "cn", signal_date, source)
    return results


# Points of the score that are measurable for A-shares, out of the
# 7 quality points (score_list.MEASURABLE_POINTS): Value 2 (undervalued
# + own-history median, via cn_pe_history), Health 2, Backing 2
# (Eastmoney insiders + top-10 holders), Sentiment 1 (analyst only).
# Every CN point is measurable since the Timing leg was removed
# 2026-12-05, so CN rows scale by the same x10/7 as US rows; this
# constant now only feeds the tip's scaling-note wording.
CN_MEASURABLE_POINTS = 7

# CN Backing bars (John, 2026-11-27). The insider bar mirrors the US
# leg's $5M at roughly ¥ parity. The institutional bar started as a
# flat ¥100M (the US $100M 13F bar) but fired for 58% of CN tickers —
# top-10 position sizes in CSI 300 names dwarf it — so John switched
# it to a size-scaled bar: 0.1% of the stock's own market cap.
CN_INSIDER_BUY_BAR = 5_000_000      # executive net buying, trailing 90d
CN_INST_BUY_BAR_FRAC = 0.001        # institutional top-10 net add, QoQ,
                                    # as a fraction of market cap
CN_INSIDER_SELL_TIP_BAR = 25_000_000  # tip wording only, mirrors the US
CN_INSIDER_SELL_BAR = 25_000_000    # executive net selling, trailing 90d
                                    # (trap/opp fifth sign; same ¥25M)


def _cn_inst_bar(r):
    """This row's institutional Backing bar in ¥: 0.1% of market cap,
    or None when market cap is missing (no bar, no holder point)."""
    mc = r.get("market_cap")
    if not _num(mc) or mc <= 0:
        return None
    return CN_INST_BUY_BAR_FRAC * mc


def _fmt_cny(v):
    """¥269.2M / ¥1.89B for an absolute amount (verb carries direction)."""
    if not _num(v):
        return None
    a = abs(v)
    if a >= 1e9:
        return f"¥{a / 1e9:.2f}B"
    if a >= 1e6:
        return f"¥{a / 1e6:.1f}M"
    return f"¥{a:,.0f}"


def _cn_backing_line(r, b):
    """The tip's Backing line, written from the CN (Eastmoney) fields —
    the US tip composes it from insider/13F fields
    that CN rows never carry."""
    bits = []
    ins = r.get("cn_insider_net")
    if _num(ins) and ins > CN_INSIDER_BUY_BAR:
        bits.append(f"company executives net bought {_fmt_cny(ins)} of "
                    f"shares in the last 3 months")
    elif _num(ins) and ins < -CN_INSIDER_SELL_TIP_BAR:
        bits.append(f"company executives net sold {_fmt_cny(ins)} of "
                    f"shares in the last 3 months")
    elif _num(ins):
        bits.append(f"executive buying and selling roughly balanced "
                    f"({_fmt_cny(ins)} net in the last 3 months)")
    else:
        bits.append("no executive trades in the last 3 months")
    inst = r.get("cn_inst_net_value")
    holders_word = ("big holders (funds, insurers, social security and "
                    "northbound investors)")
    bar = _cn_inst_bar(r)
    bar_note = (f" (bar: >{_fmt_cny(bar)} = 0.1% of market cap)"
                if bar is not None else "")
    if _num(inst) and bar is not None and inst > bar:
        bits.append(f"{holders_word} net bought {_fmt_cny(inst)} last "
                    f"quarter{bar_note}")
    elif _num(inst) and bar is not None and inst < -bar:
        bits.append(f"{holders_word} net sold {_fmt_cny(inst)} last "
                    f"quarter{bar_note}")
    elif r.get("cn_holders"):
        bits.append(f"{holders_word} roughly balanced "
                    f"({_fmt_cny(inst)} net last quarter){bar_note}"
                    if _num(inst) else f"{holders_word} unchanged last quarter")
    else:
        bits.append("no top-10 holder figures available")
    return f"Backing ({b}/2): " + "; ".join(bits) + "."


def _cn_trap_sign5(r):
    """The trap fifth sign (insider / big-holder selling) from the CN
    Eastmoney fields, as one combined reason item, or None."""
    parts = []
    ins = r.get("cn_insider_net")
    if _num(ins) and ins < -CN_INSIDER_SELL_BAR:
        parts.append(f"company executives net sold {_fmt_cny(ins)} of "
                     f"shares in the last 3 months")
    inst = r.get("cn_inst_net_value")
    bar = _cn_inst_bar(r)
    if _num(inst) and bar is not None and inst < -bar:
        parts.append(f"big holders net sold {_fmt_cny(inst)} last quarter")
    return " and ".join(parts) if parts else None


def _cn_opp_sign5(r):
    """The opportunity fifth sign (insider / big-holder buying) from
    the CN Eastmoney fields, as one combined reason item, or None."""
    parts = []
    ins = r.get("cn_insider_net")
    if _num(ins) and ins > CN_INSIDER_BUY_BAR:
        parts.append(f"company executives net bought {_fmt_cny(ins)} of "
                     f"shares in the last 3 months")
    inst = r.get("cn_inst_net_value")
    bar = _cn_inst_bar(r)
    if _num(inst) and bar is not None and inst > bar:
        parts.append(f"big holders net added {_fmt_cny(inst)} last quarter")
    return " and ".join(parts) if parts else None


def add_trap_opportunity_cn(results):
    """score_list.add_trap_opportunity with the fifth sign (insider /
    fund flow) computed from the CN fields. CN path only.

    Signs 1–4 come from the shared score_list.trap_reasons /
    opp_reasons, run on a probe copy with the US insider/13F fields
    removed (CN rows never carry them, so the shared fifth sign
    contributes nothing). The CN fifth sign is appended as one
    combined item, exactly like the shared one, with bars consistent
    with the CN Backing leg: executives net sold > ¥25M (trap) / net
    bought > ¥5M (opportunity) over the trailing 90 days, and
    institutional top-10 holders beyond ±0.1% of market cap QoQ
    (_cn_inst_bar). Counts, TRAP_BAR / OPP_BAR and the dominance rule
    are score_list's, unchanged — before this fix the fifth sign
    could never fire for China, so CN opportunity silently needed
    4 of the remaining 4 signs instead of 4 of 5.
    """
    for r in results:
        probe = dict(r)
        probe.pop("insider_net_dollars_3m", None)
        probe.pop("f13_net_dollars", None)
        t = score_list.trap_reasons(probe)
        o = score_list.opp_reasons(probe)
        t5 = _cn_trap_sign5(r)
        if t5:
            t.append(t5)
        o5 = _cn_opp_sign5(r)
        if o5:
            o.append(o5)
        r["trap_count"] = len(t)
        r["opp_count"] = len(o)
        r["trap_flag"] = len(t) >= score_list.TRAP_BAR and len(t) > len(o)
        r["opp_flag"] = len(o) >= score_list.OPP_BAR and len(o) > len(t)
        r["trap_tip"] = (f"Potential trap — {len(t)} warning signs: "
                         + "; ".join(t) + "." if r["trap_flag"] else None)
        r["opp_tip"] = (f"Potential opportunity — {len(o)} positive signs: "
                        + "; ".join(o) + "." if r["opp_flag"] else None)
    return results


# ---------------------------------------------------------------------------
# Bilingual score tip: a Chinese rendering under the English (John,
# 2026-12-05 — the tip was the one CN surface still English-only; the
# shared scorer writes it in English and the CN passes only ever
# adapted the Backing line and the currency symbol)
# ---------------------------------------------------------------------------

_TIER_ZH = {"Strongest": "最强", "Solid": "扎实", "Mixed": "中等", "Weak": "弱"}
_REC_ZH = {"strong_buy": "强力买入", "buy": "买入", "hold": "持有",
           "underperform": "跑输大盘", "sell": "卖出", "strong_sell": "强力卖出"}


def _zh_reason(text):
    """Translate one trap/opportunity reason string via its template;
    numbers carry over verbatim. Falls back to splitting a combined
    item on ' and '; returns None when nothing matches."""
    import re
    m = re.fullmatch(r"missed earnings last quarter \(([+-][\d.]+)% vs what analysts expected\)", text)
    if m:
        return f"上季度业绩不及预期（{m.group(1)}%，低于分析师预期）"
    m = re.fullmatch(r"earnings are expected to fall sharply \(forward P/E ([\d.]+) vs trailing P/E ([\d.]+)\)", text)
    if m:
        return f"盈利预计大幅下滑（预期市盈率 {m.group(1)} 远高于滚动市盈率 {m.group(2)}）"
    if text == "burning cash (free cash flow is negative)":
        return "烧钱（自由现金流为负）"
    if text == "growth plus profit margins are negative":
        return "增长与利润率合计为负"
    m = re.fullmatch(r"losing money at the operating level, so earnings don't cover interest at all \(cover ([-\d.]+)×\)", text)
    if m:
        return f"经营层面亏损，盈利完全无法覆盖利息（覆盖 {m.group(1)} 倍）"
    m = re.fullmatch(r"debt is high and interest cover is thin \(([-\d.]+)×\)", text)
    if m:
        return f"债务高且利息覆盖薄弱（{m.group(1)} 倍）"
    m = re.fullmatch(r"earnings barely cover interest \(([-\d.]+)×\)", text)
    if m:
        return f"盈利勉强覆盖利息（{m.group(1)} 倍）"
    m = re.fullmatch(r"beat earnings in (\d+) of the last (\d+) quarters", text)
    if m:
        return f"过去 {m.group(2)} 个季度中有 {m.group(1)} 个季度业绩超预期"
    if text == "holds more cash than debt and interest cover is comfortable":
        return "现金多于债务且利息覆盖充足"
    if text == "holds more cash than debt":
        return "现金多于债务"
    if text == "growing fast with strong cash margins (Rule of 40 over 40) and generating cash":
        return "增长快、现金利润率强（40 法则超过 40）且产生现金"
    m = re.fullmatch(r"P/E ([\d.]+) is below its usual ([\d.]+) over the last (\d+) years, and forward P/E is only ([\d.]+)", text)
    if m:
        return (f"市盈率 {m.group(1)} 低于过去 {m.group(3)} 年通常的 "
                f"{m.group(2)}，预期市盈率仅 {m.group(4)}")
    m = re.fullmatch(r"company executives net (bought|sold) (.+?) of shares in the last 3 months", text)
    if m:
        verb = "买入" if m.group(1) == "bought" else "卖出"
        return f"公司高管近 3 个月净{verb} {m.group(2)} 股份"
    m = re.fullmatch(r"big holders net (sold|added) (.+?) last quarter", text)
    if m:
        verb = "增持" if m.group(1) == "added" else "卖出"
        return f"大股东上季度净{verb} {m.group(2)}"
    if " and " in text:
        parts = [_zh_reason(p) for p in text.split(" and ")]
        if all(parts):
            return "；".join(parts)
    return None


def _zh_flag_line(r):
    """Chinese flag lines for the tip, mirroring _flag_lines'
    selection (trap elif opportunity, then burning cash, share flag,
    overvalued), translated from the stored English tips."""
    import re
    out = []
    for flag, tip_key, head in (
            ("trap_flag", "trap_tip", "🪤 潜在陷阱"),
            ("opp_flag", "opp_tip", "🎯 潜在机会")):
        tip = r.get(tip_key)
        if not (r.get(flag) and tip):
            continue
        m = re.fullmatch(r"Potential (?:trap|opportunity) — (\d+) (?:warning|positive) signs: (.*)\.", tip)
        if m:
            reasons = [_zh_reason(x) or x for x in m.group(2).split("; ")]
            label = "个警示信号" if flag == "trap_flag" else "个积极信号"
            out.append(f"{head} — {m.group(1)} {label}：" + "；".join(reasons) + "。")
        break
    if r.get("burning_cash") and r.get("burning_cash_tip"):
        tip = r["burning_cash_tip"]
        m = re.fullmatch(
            r"Burning cash — (.+), and at the current burn rate \((.+?) a year\) the (.+?) cash pile lasts about ([\d.]+) (months|years)\.", tip)
        if m:
            cov = {
                "losing money at the operating level, so earnings don't cover interest at all":
                    "经营层面亏损，盈利完全无法覆盖利息",
                "operating earnings are near zero, so they don't cover interest at all":
                    "经营盈利接近零，无法覆盖利息",
            }.get(m.group(1))
            if cov is None:
                cm = re.fullmatch(r"earnings barely cover interest \(([-\d.]+)×\)", m.group(1))
                cov = f"盈利勉强覆盖利息（{cm.group(1)} 倍）" if cm else m.group(1)
            unit = "个月" if m.group(5) == "months" else "年"
            fcf = m.group(2).replace("$", "¥")
            cash = m.group(3).replace("$", "¥")
            out.append(f"💸 烧钱 — {cov}，按当前烧钱速度（每年 {fcf}），"
                       f"{cash} 的现金储备约够 {m.group(4)} {unit}。")
        else:
            out.append("💸 " + tip)
    if r.get("share_flag_tip"):
        tip = r["share_flag_tip"]
        m = re.fullmatch(r"Diluting shareholders — shares outstanding up ([\d.]+)% over 3 years, so each share owns a smaller slice of the company\.", tip)
        if m:
            out.append(f"💧 股本稀释 — 股本 3 年增加 {m.group(1)}%，每股所占权益变小。")
        else:
            m = re.fullmatch(r"Buying back shares — shares outstanding down ([\d.]+)% over 3 years, so each share owns a bigger slice of the company\.", tip)
            if m:
                out.append(f"✂️ 股份回购 — 股本 3 年减少 {m.group(1)}%，每股所占权益变大。")
            else:
                out.append(tip)
    if r.get("overvalued") and r.get("overvalued_tip"):
        tip = r["overvalued_tip"]
        m = re.fullmatch(r"Overvalued — P/E ([\d.]+) vs its (\d+)y median of ([\d.]+), forward P/E ([\d.]+)\.", tip)
        if m:
            out.append(f"🔺 高估 — 市盈率 {m.group(1)} 高于其 {m.group(2)} 年中位数 {m.group(3)}，预期市盈率 {m.group(4)}。")
        else:
            m = re.fullmatch(r"Overvalued — P/E ([\d.]+) vs its sector median of ([\d.]+), forward P/E ([\d.]+)\.", tip)
            if m:
                out.append(f"🔺 高估 — 市盈率 {m.group(1)} 高于行业中位数 {m.group(2)}，预期市盈率 {m.group(3)}。")
            else:
                out.append("🔺 " + tip)
    return out


def _health_zh_line(r):
    """Chinese health-dot line from health_vals (shared by the score
    tip and the health tooltip)."""
    v = r.get("health_vals") or {}
    frag = []
    frag.append(f"ROIC {v['roic']:.1f}%" if v.get("roic") is not None
                else "ROIC 无数据")
    if v.get("gm") is not None:
        s = f"毛利率 {v['gm']:.1f}%"
        if v.get("gm_trend") is not None:
            s += f"（{v['gm_trend']:+.1f}pp）"
        frag.append(s)
    if v.get("margin_trend") is not None:
        frag.append(f"利润率趋势 {v['margin_trend']:+.1f}pp")
    if v.get("fcf_margin") is not None:
        frag.append(f"自由现金流率 {v['fcf_margin']:.1f}%")
    if v.get("fcf_yoy") is not None:
        frag.append(f"自由现金流同比 {v['fcf_yoy']:+.1f}%")
    if v.get("r40") is not None:
        frag.append(f"R40 {v['r40']:.0f}")
    if v.get("rev_growth") is not None:
        frag.append(f"营收 {v['rev_growth']:+.1f}%")
    if v.get("nd_ebitda") is not None:
        frag.append("净现金" if v["nd_ebitda"] < 0
                    else f"净债务/EBITDA {v['nd_ebitda']:.1f}×")
    if v.get("sbc_pct") is not None:
        frag.append(f"股权激励占营收 {v['sbc_pct']:.1f}%")
    return "健康 — " + " · ".join(frag)


def _score_tip_zh(r):
    """Chinese rendering of the quality score tip (2026-12-08 design:
    seven health-dot families as points)."""
    raw = r.get("score_raw")
    raw_s = f"{raw:g}" if _num(raw) else "?"
    lines = [f"{r['ticker']} 评分 {r.get('score')}/10 — "
             f"{_TIER_ZH.get(r.get('score_tier'), r.get('score_tier'))}"
             f"（公司质量）。"]
    if r.get("score_na"):
        lines.append(f"可比数据不足（7项中{r.get('score_missing')}项缺失）"
                     f"— 评分无意义。")
    lines.append(_health_zh_line(r))
    lines += _zh_flag_line(r)
    lines.append(f"评分按 7 个质量分项换算为 /10（原始分 {raw_s}/7）。"
                 f"价格与基本面的关系见单独的估值标签。")
    return lines


def add_score_tip_zh(results):
    """Append the Chinese rendering of the score tip under the English
    (the CN tier's Chinese-under-English convention). Idempotent: a
    tip that already carries the Chinese block is rebuilt, not doubled.
    CN path only."""
    for r in results:
        tip = r.get("score_tip")
        if not tip or not _num(r.get("score")):
            continue
        marker = f"\n{r['ticker']} 评分 "
        if marker in tip:
            tip = tip[:tip.index(marker)]
        r["score_tip"] = tip + "\n" + "\n".join(_score_tip_zh(r))
    return results


def add_health_tip_zh(results):
    """Append the Chinese health-dot line under the English tooltip.
    Idempotent. CN path only."""
    for r in results:
        tip = r.get("health_tip")
        if not tip:
            continue
        if "\n健康 —" in tip:
            tip = tip[:tip.index("\n健康 —")]
        r["health_tip"] = tip + "\n" + _health_zh_line(r)
    return results


def add_value_tip_zh(results):
    """Append the Chinese value-pill line under the English tooltip.
    Idempotent. CN path only."""
    for r in results:
        tip = r.get("value_tip")
        if not tip:
            continue
        if "\n估值 —" in tip:
            tip = tip[:tip.index("\n估值 —")]
        frag = []
        pv = r.get("pe_vs_own_pct")
        if _num(pv):
            frag.append(f"市盈率较自身历史 {pv:+.0f}%")
        elif r.get("fwd_pe_guardrail") and _num(r.get("forward_pe")):
            frag.append(f"预期市盈率 {r['forward_pe']:.0f}")
        elif _num(r.get("pe_vs_sector_pct")):
            frag.append(f"市盈率较行业 {r['pe_vs_sector_pct']:+.0f}%")
        elif _num(r.get("ps_vs_sector_pct")):
            frag.append(f"市销率较行业 {r['ps_vs_sector_pct']:+.0f}%")
        fy = r.get("fcf_yield")
        if _num(fy):
            frag.append(f"自由现金流收益率 {fy:.1f}%")
        if _num(r.get("peg_read")) and _num(r.get("forward_pe")):
            g = r.get("revenue_growth")
            frag.append(f"预期市盈率 {r['forward_pe']:.0f} 对比增长 "
                        f"{g:.0f}%" if _num(g) else
                        f"预期市盈率 {r['forward_pe']:.0f}")
        if r.get("value_verdict") == "shrinking" \
                and _num(r.get("revenue_growth")):
            frag.append(f"营收萎缩 ({r['revenue_growth']:+.1f}%) — "
                        f"无 PEG 读数；仅看倍数会读作公允/便宜")
        r["value_tip"] = tip + "\n估值 — " + (" · ".join(frag) if frag else "无数据")
    return results


# ---------------------------------------------------------------------------
# CN market strip + latest close
# ---------------------------------------------------------------------------

CN_INDICES = [("000001.SS", "Shanghai Composite"),
              ("000300.SS", "CSI 300"),
              ("399001.SZ", "Shenzhen Component")]


def fetch_indices_cn():
    """Latest closes for the CN benchmarks, for the dashboard's market
    strip. Same shape and week-to-date logic as bs.fetch_indices:
    (indices, date_str) with {name, value, change_pct, week_change_pct}.

    Yahoo quirk: it serves daily history for the Shanghai Composite and
    Shenzhen Component but only the current bar for the CSI 300 index
    (000300.SS) — so for CSI 300 the day change comes from fast_info's
    previousClose and week_change_pct is omitted rather than faked.
    """
    try:
        data = yf.download([s for s, _ in CN_INDICES], period="10d", interval="1d",
                           auto_adjust=False, progress=False, threads=True)["Close"]
        data = data.dropna(how="all")
        if data.empty:
            return [], None
        last = data.index[-1]
        monday = last - pd.Timedelta(days=last.weekday())
        prev = data[data.index < monday]
        base = prev.index[-1] if len(prev) else None
        out = []
        for sym, name in CN_INDICES:
            s = data[sym].dropna() if sym in data.columns else None
            if s is None or s.empty:
                continue
            v = float(s.iloc[-1])
            row = {"name": name, "value": round(v, 2)}
            if len(s) >= 2:
                p = float(s.iloc[-2])
                row["change_pct"] = round((v / p - 1) * 100, 2)
                if base is not None and base in s.index:
                    b = float(s.loc[base])
                    row["week_change_pct"] = round((v / b - 1) * 100, 2)
            else:
                # Single-bar index (CSI 300): day change vs fast_info's
                # previousClose; no honest week-to-date available.
                try:
                    pc = yf.Ticker(sym).fast_info.get("previousClose")
                except Exception:
                    errcount.note('indices_cn')
                    pc = None
                if isinstance(pc, (int, float)) and pc > 0:
                    row["change_pct"] = round((v / pc - 1) * 100, 2)
            out.append(row)
        return out, last.strftime("%Y-%m-%d")
    except Exception as e:
        errcount.note('indices_cn')
        log(f"  CN indices download failed: {e}")
        return [], None


def fetch_regime_cn():
    """Market regime for the China strip's regime pill (John,
    2026-12-06): the Shanghai Composite (000001.SS) vs its 20-week
    middle band, on closed weekly bars — the same rule as
    bs.fetch_regime for the S&P 500. up = price above a RISING
    band; down = below a FALLING band (slope vs 3 weeks ago);
    mixed = the two disagree. Returns a dict, or None on failure
    (the pill then hides). Yahoo serves full weekly history for
    000001.SS, so the CSI 300 single-bar quirk in fetch_indices_cn
    does not apply here."""
    try:
        df = yf.download(["000001.SS"], period="2y", interval="1wk",
                         auto_adjust=False, progress=False)["Close"]
        closes = df.iloc[:, 0].dropna().astype(float)
        closes, _dropped = bs.drop_incomplete_week(closes)
        if len(closes) < 24:
            return None
        mid = closes.rolling(20).mean()
        close = float(closes.iloc[-1])
        m_now, m_prev = float(mid.iloc[-1]), float(mid.iloc[-4])
        above, rising = close > m_now, m_now > m_prev
        if above and rising:
            state, label = "up", "Uptrend"
        elif not above and not rising:
            state, label = "down", "Downtrend"
        else:
            state, label = "mixed", "Mixed"
        return {"state": state, "label": label,
                "basis": "Shanghai Composite vs 20-week middle band",
                "price_vs_mid_pct": round((close / m_now - 1) * 100, 1),
                "mid_slope_pct": round((m_now / m_prev - 1) * 100, 2),
                "as_of": str(closes.index[-1].date())}
    except Exception as e:
        errcount.note('regime_cn')
        print(f"  CN regime download failed: {e}", file=sys.stderr)
        return None


def latest_cn_close_date():
    """Latest CN trading close, from CSI 300 index daily bars."""
    try:
        data = yf.download("000300.SS", period="5d", interval="1d",
                           auto_adjust=False, progress=False, threads=False)
        if not data.empty:
            return data.index[-1].date()
    except Exception:
        errcount.note('latest_cn_close_date')
        pass
    return date.today() - timedelta(days=1)


# ---------------------------------------------------------------------------
# Alert state (cn_* files only; mirrors bollinger_scan.py semantics)
# ---------------------------------------------------------------------------

def _load_state(path, default):
    if path.exists():
        return json.loads(path.read_text())
    return default


def _save_state(path, state):
    save_json_atomic(path, state, indent=1)


def _sort(rows, tops):
    return bs.sort_by_pe_desc(rows) if tops else bs.sort_by_pe(rows)


def _enrich_scan(rows, tops):
    rows = enrich_fundamentals_cn(rows)
    if tops:
        # Mirror of bollinger_scan._add_overvalued_flags: the
        # overvalued test needs the P/E medians, so attach the
        # own-history P/E first (sector median is the fallback inside
        # add_overvalued_cn for names without enough history).
        cn_pe_history.add_pe_history_cn(rows)
        add_overvalued_cn(rows)
    return rows


def _run_confirmed(tops, monthly):
    tickers = load_cn_universe()
    if monthly:
        results = scan_monthly_tops_cn(tickers) if tops else scan_monthly_cn(tickers)
        state_file = CN_MONTHLY_STATE_TOPS_FILE if tops else CN_MONTHLY_STATE_FILE
        period_key = "first_month"
    else:
        results = scan_tickers_tops_cn(tickers) if tops else scan_tickers_cn(tickers)
        state_file = CN_STATE_TOPS_FILE if tops else CN_STATE_FILE
        period_key = "first_week"
    touches = _sort(_enrich_scan([r for r in results if r["status"] == "touch"], tops), tops)
    near = _sort(_enrich_scan([r for r in results if r["status"] == "near"], tops), tops)
    state = _load_state(state_file, {"touches": {}})
    today = date.today().isoformat()
    new_touches = []
    for r in touches:
        if r["ticker"] not in state["touches"]:
            state["touches"][r["ticker"]] = {
                period_key: r.get("month_of") or r.get("week_of"),
                "first_seen": today,
            }
            new_touches.append(r)
    touching = {r["ticker"] for r in touches}
    state["touches"] = {k: v for k, v in state["touches"].items() if k in touching}
    _save_state(state_file, state)
    out = {"as_of": today, "universe": len(tickers), "touches": touches,
           "new_touches": new_touches, "near": near}
    print(json.dumps(out, indent=1))
    band = "upper" if tops else "lower"
    span = "monthly" if monthly else "weekly"
    log(f"Done: {len(touches)} touching {span} {band} band ({len(new_touches)} new), "
        f"{len(near)} near, out of {len(tickers)} CN stocks.")
    return 0


def _run_intra(tops, monthly):
    tickers = load_cn_universe()
    today = date.today()
    if monthly:
        results = scan_intramonth_tops_cn(tickers) if tops else scan_intramonth_cn(tickers)
        state_file = CN_INTRAMONTH_STATE_TOPS_FILE if tops else CN_INTRAMONTH_STATE_FILE
        confirmed_file = CN_MONTHLY_STATE_TOPS_FILE if tops else CN_MONTHLY_STATE_FILE
        period = today.strftime("%Y-%m")
        period_field = "month"
    else:
        results = scan_intraweek_tops_cn(tickers) if tops else scan_intraweek_cn(tickers)
        state_file = CN_INTRAWEEK_STATE_TOPS_FILE if tops else CN_INTRAWEEK_STATE_FILE
        confirmed_file = CN_STATE_TOPS_FILE if tops else CN_STATE_FILE
        period = (today - timedelta(days=today.weekday())).isoformat()
        period_field = "week_of"
    confirmed = set(_load_state(confirmed_file, {"touches": {}}).get("touches", {}))
    touches = _sort(_enrich_scan(
        [r for r in results if r["status"] == "touch" and r["ticker"] not in confirmed], tops), tops)
    near = _sort(_enrich_scan(
        [r for r in results if r["status"] == "near" and r["ticker"] not in confirmed], tops), tops)
    state = _load_state(state_file, {period_field: None, "warned": {}, "near_warned": {}})
    if state.get(period_field) != period:
        state = {period_field: period, "warned": {}, "near_warned": {}}
    state.setdefault("warned", {})
    state.setdefault("near_warned", {})
    new_warnings = []
    for r in touches:
        if r["ticker"] not in state["warned"]:
            state["warned"][r["ticker"]] = {"first_seen": today.isoformat()}
            new_warnings.append(r)
    new_near = []
    for r in near:
        if r["ticker"] not in state["near_warned"]:
            state["near_warned"][r["ticker"]] = {"first_seen": today.isoformat()}
            new_near.append(r)
    touching = {r["ticker"] for r in touches}
    state["warned"] = {k: v for k, v in state["warned"].items() if k in touching}
    nearing = {r["ticker"] for r in near}
    state["near_warned"] = {k: v for k, v in state["near_warned"].items() if k in nearing}
    _save_state(state_file, state)
    out = {"as_of": today.isoformat(), period_field: period, "universe": len(tickers),
           "warnings": touches, "new_warnings": new_warnings,
           "near": near, "new_near": new_near}
    print(json.dumps(out, indent=1))
    span = "intra-month" if monthly else "intra-week"
    band = "upper" if tops else "lower"
    log(f"Done: {len(touches)} {span} {band} touches ({len(new_warnings)} new warnings), "
        f"{len(near)} near ({len(new_near)} newly close), out of {len(tickers)} CN stocks.")
    return 0


def _run_screaming(tops, monthly):
    """Read-only screaming buys/sells for CN (no state writes)."""
    tickers = load_cn_universe()
    if monthly:
        results = scan_monthly_tops_cn(tickers) if tops else scan_monthly_cn(tickers)
        results = _sort(_enrich_scan(results, tops), tops)
        for r in results:
            r["price"] = r.get("close")
    else:
        closed = scan_tickers_tops_cn(tickers) if tops else scan_tickers_cn(tickers)
        intra = scan_intraweek_tops_cn(tickers) if tops else scan_intraweek_cn(tickers)
        merged = {r["ticker"]: r for r in closed}
        for r in intra:
            merged[r["ticker"]] = r
        results = _sort(_enrich_scan(list(merged.values()), tops), tops)
        for r in results:
            r["price"] = r.get("latest", r.get("close"))
    if tops:
        screaming = [r for r in results if r.get("overvalued") and r.get("overbought")]
        key = "screaming_sells"
    else:
        screaming = [r for r in results if r.get("undervalued") and r.get("oversold")]
        key = "screaming"
    out = {"as_of": date.today().isoformat(), "universe": len(tickers), key: screaming}
    print(json.dumps(out, indent=1))
    log(f"Done: {len(screaming)} CN {key} out of {len(tickers)} stocks.")
    return 0


def main():
    p = argparse.ArgumentParser(description="CSI 300 Bollinger scanner (CN mirror of bollinger_scan.py)")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn in [
        ("scan", lambda a: _run_confirmed(tops=False, monthly=False)),
        ("intraweek", lambda a: _run_intra(tops=False, monthly=False)),
        ("monthly", lambda a: _run_confirmed(tops=False, monthly=True)),
        ("intramonth", lambda a: _run_intra(tops=False, monthly=True)),
        ("scan-tops", lambda a: _run_confirmed(tops=True, monthly=False)),
        ("intraweek-tops", lambda a: _run_intra(tops=True, monthly=False)),
        ("monthly-tops", lambda a: _run_confirmed(tops=True, monthly=True)),
        ("intramonth-tops", lambda a: _run_intra(tops=True, monthly=True)),
        ("screaming", lambda a: _run_screaming(tops=False, monthly=False)),
        ("screaming-monthly", lambda a: _run_screaming(tops=False, monthly=True)),
        ("screaming-tops", lambda a: _run_screaming(tops=True, monthly=False)),
        ("screaming-monthly-tops", lambda a: _run_screaming(tops=True, monthly=True)),
    ]:
        sp = sub.add_parser(name)
        sp.set_defaults(fn=fn)

    def cmd_universe(args):
        tickers = load_cn_universe()
        print(json.dumps({"count": len(tickers), "tickers": tickers}, indent=1))
        return 0

    def cmd_tickers(args):
        results = bs.scan_tickers(args.symbols)
        print(json.dumps(results, indent=1))
        return 0

    pu = sub.add_parser("universe")
    pu.set_defaults(fn=cmd_universe)
    pt = sub.add_parser("tickers")
    pt.add_argument("symbols", nargs="+")
    pt.set_defaults(fn=cmd_tickers)
    args = p.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    _rc = main()
    print(errcount.summary_line(), file=sys.stderr)
    sys.exit(_rc)
