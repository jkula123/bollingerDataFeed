#!/usr/bin/env python3
"""Score dashboard stocks on fundamental quality to rank buy candidates.

Four legs, 7 raw points, scaled to /10 (raw kept in `score_raw`):
  Value      (0-2) +1 trailing P/E below its 15y median (10y fallback);
             +1 undervalued flag
  Health     (0-2) +1 Rule of 40 > 40 (FCF variant preferred, EBITDA fallback);
             +1 TTM free cash flow positive AND net cash >= 0 — or net debt
             within a materiality band of 5% of market cap and not flagged
             high-debt (token leverage, e.g. buyback-driven: ADBE's net debt
             is 1.4% of its cap; the flat sign test treated it like ABBV's
             ~21%. John approved the band 2026-12-05; a flat "not high-debt"
             test was measured and rejected — 114 of 200 rows would gain)
  Backing    (0-2) +1 insider net buying > $5M in the last 3 months;
             +1 13F net buying above a size-scaled bar in the latest quarter
             (Q3 2026): max($10M, 0.1% of market cap) — see f13_bar()
  Sentiment  (0-1) +1 analyst consensus Buy or better (mean <= 2.0,
             >= 5 analysts)

Design (John, 2026-12-05): the score ranks fundamental quality only.
The old Timing leg (4H SMA + RSI) was removed — the lists are already
timing screens (a band touch is the timing signal), a quality rank
should move at business speed, and timing already has its own surfaces
(RSI pill, SMA flag, the TA system). The Sentiment leg's put/call point
was removed with it: one day's options flow is timing, not quality.
An intraday "RSI recovering" Timing variant was built and shipped the
same day and superseded by this removal before completing a cycle.

Caveats, recorded in the output:
  - Financials have no Rule of 40 / FCF figures (banks report no revenue/FCF),
    so they score 0 on Health by construction, not because they are unhealthy.
  - The 13F bar scales with market cap (0.1%, $10M floor) since 2026-12-05;
    the old flat $100M bar was unreachable for mid/small caps (Backing leg
    averaged 0.00 under $10B cap vs 0.40 above $100B). The same scaled bar
    feeds the trap/opportunity 13F reasons. Mirrors the China holder bar.
  - Analyst targets go stale after sharp moves, so the score uses only
    the consensus rating, not the target (the target still shows in the
    tooltip as context).

Usage: score_list.py [--out FILE]  (default: prints ranked tables to stdout)
"""
import json
import os
import sys
import time
from datetime import date
import errcount

WEEKLY = "/home/hatch/workspace/stocks/dashboard_data.json"
MONTHLY = "/home/hatch/workspace/stocks/dashboard_data_monthly.json"

R40_BAR = 40.0
INSIDER_BUY_BAR = 5_000_000
F13_BUY_BAR = 100_000_000   # fallback only, when market cap is unknown
F13_BAR_PCT = 0.001         # 13F bar: 0.1% of market cap (mirrors the CN holder bar)
F13_BAR_FLOOR = 10_000_000  # never below the 13F "major move" $10M line
ANALYST_MEAN_BAR = 2.0      # consensus Buy or better (1 = strong buy, 5 = strong sell)
ANALYST_MIN_COUNT = 5       # a consensus from fewer analysts doesn't earn the point
PUT_CALL_BAR = 1.0          # legacy — the put/call score point was removed 2026-12-05

# Trap / opportunity flags: a flag needs several signals pointing the same
# way — one red flag is noise. Opportunity needs the higher bar (4) because
# its signals (beats, net cash, strong R40) co-occur in quality names; trap
# signals are individually rarer, so 3 is already selective. Verified on the
# 20 Nov 2026 lists: 4 trap flags, 6 opportunity flags (weekly); 1 trap,
# 0 opportunity (monthly). A flag also needs to dominate the other side,
# so mixed names (e.g. LITE, 2 trap vs 3 opp) carry neither flag.
TRAP_BAR = 3
OPP_BAR = 4
INSIDER_SELL_BAR = 25_000_000   # same as the dashboard's red insider threshold
F13_SELL_BAR = 100_000_000      # legacy; trap/opp now use the scaled f13_bar()
FWD_PE_COLLAPSE = 1.5   # forward P/E > 1.5x trailing = earnings expected to fall sharply
COVER_THIN = 2.5        # interest coverage below this is thin
COVER_DANGER = 1.5      # below this is danger
BURNING_CASH_COVER = 1.5  # interest coverage below this = barely paying
BURNING_CASH_RUNWAY = 2.0  # cash runway below this many years = low cash
# Dilution / buyback flags: 3-year change in diluted shares outstanding.
# +/-10% over 3y is ~3.2%/yr compounded — enough to matter to a holder.
# Verified on the 20 Nov 2026 lists: 13 diluting / 16 buying back
# (weekly); 5 / 4 (monthly).
SHARE_DILUTION_BAR = 10.0   # shares up this much over 3y = diluting
SHARE_BUYBACK_BAR = -10.0   # shares down this much over 3y = buying back

# Overvalued flag (Bollinger Tops): expensive relative to the stock's own
# history, not an absolute level — a P/E of 35 is dear for a bank but
# normal for a high-growth name, so an absolute bar would just flag every
# growth stock. Mirror of the 💎 undervalued test (P/E < 12, fwd < 15).
OVERVALUED_FWD_PE = 20.0   # forward P/E above this + trailing P/E above its median = overvalued
OVERBOUGHT_RSI = 70        # mirror of the oversold bar (RSI < 30)
NEAR_SELL_RSI_LOW = 60     # overvalued + RSI in 60-70 = near a screaming sell
NEAR_SELL_FWD_LOW = 15.0   # overbought + above median + fwd P/E in 15-20 = near (fails only the fwd leg)

# P/E highlight (own history + sector), 2026-11-21: the P/E cell is colored
# green when the stock looks cheap against its own history and/or its sector,
# red when it looks expensive — see add_pe_highlight. Only the P/E column
# carries the color; Avg P/E and Fwd P/E are untouched.
PE_HIGHLIGHT_BAR = 25.0    # % below/above a reference counts as cheap/expensive
SECTOR_PE_MEDIANS_FILE = "/home/hatch/workspace/stocks/sector_pe_medians.json"
SECTOR_PE_MAX_AGE_DAYS = 7  # refresh the medians when the file is older than this
_SECTOR_PE_CACHE = None    # process-level cache for the medians map


def _num(v):
    return isinstance(v, (int, float)) and v == v  # excludes None and NaN


def f13_bar(r):
    """Size-scaled 13F net-buying bar for one row: 0.1% of market cap,
    floored at $10M; the old flat $100M when the cap is unknown."""
    mc = r.get("market_cap")
    if _num(mc) and mc > 0:
        return max(F13_BAR_FLOOR, F13_BAR_PCT * mc)
    return F13_BUY_BAR


MEASURABLE_POINTS = 7   # seven Health dot families as points (2026-12-08)


def scale_score(raw):
    """Scale a raw leg total (0..MEASURABLE_POINTS) to /10, capped at 10."""
    return min(10, int(raw * 10 / MEASURABLE_POINTS + 0.5))


def tier(total):
    if total >= 9:
        return "Strongest"
    if total >= 7:
        return "Solid"
    if total >= 4:
        return "Mixed"
    return "Weak"


def _fmt_abs_money(v):
    """$269.2M / $1.89B for an absolute dollar amount (verb carries direction)."""
    if not _num(v):
        return None
    a = abs(v)
    return f"${a / 1e9:.2f}B" if a >= 1e9 else f"${a / 1e6:.1f}M"


def _median_pe(r):
    """(median P/E, years) used by the value test, or (None, None)."""
    if _num(r.get("pe15y")) and (r.get("pe15y_years") or 0) >= 5:
        return r["pe15y"], r["pe15y_years"]
    if _num(r.get("pe10y")) and (r.get("pe10y_years") or 0) >= 5:
        return r["pe10y"], r["pe10y_years"]
    return None, None


def trap_reasons(r):
    """Plain-language warning signs that a beaten-down stock may be a trap.

    Each item is one signal; a flag needs TRAP_BAR of them (see
    add_trap_opportunity). Reasons are written for the flag tooltip, in
    the same plain voice as the score tip.
    """
    out = []
    es = r.get("earn_surprise") or []
    if es and _num(es[0]) and es[0] < 0:
        out.append(f"missed earnings last quarter ({es[0]:+.1f}% vs what analysts expected)")
    pe, fwd = r.get("pe"), r.get("forward_pe")
    if _num(pe) and pe > 0 and _num(fwd) and fwd > 0 and fwd > pe * FWD_PE_COLLAPSE:
        out.append(f"earnings are expected to fall sharply (forward P/E {fwd:g} vs trailing P/E {pe:g})")
    r40, r40f, fcf = r.get("rule40"), r.get("rule40_fcf"), r.get("fcf_ttm")
    t3 = []
    if _num(fcf) and fcf < 0:
        t3.append("burning cash (free cash flow is negative)")
    if (_num(r40) and r40 < 0) or (_num(r40f) and r40f < 0):
        t3.append("growth plus profit margins are negative")
    if t3:
        out.append(" and ".join(t3))
    cov = r.get("int_coverage")
    if _num(cov) and (cov < COVER_DANGER or (r.get("high_debt") and cov < COVER_THIN)):
        if cov < 0:
            out.append(f"losing money at the operating level, so earnings don't cover interest at all (cover {cov}×)")
        elif r.get("high_debt"):
            out.append(f"debt is high and interest cover is thin ({cov}×)")
        else:
            out.append(f"earnings barely cover interest ({cov}×)")
    ins, f13 = r.get("insider_net_dollars_3m"), r.get("f13_net_dollars")
    t5 = []
    if _num(ins) and ins < -INSIDER_SELL_BAR:
        t5.append(f"insiders sold {_fmt_abs_money(ins)} of shares in the last 3 months")
    if _num(f13) and f13 < -f13_bar(r):
        t5.append(f"big funds sold {_fmt_abs_money(f13)} last quarter")
    if t5:
        out.append(" and ".join(t5))
    return out


def opp_reasons(r):
    """Plain-language positive signs that a beaten-down stock may be a bargain.

    Each item is one signal; a flag needs OPP_BAR of them (see
    add_trap_opportunity).
    """
    out = []
    es = r.get("earn_surprise") or []
    beats = [x for x in es if _num(x) and x >= 0]
    if es and len(beats) >= 2:
        out.append(f"beat earnings in {len(beats)} of the last {len(es)} quarters")
    nc, cov = r.get("net_cash"), r.get("int_coverage")
    if _num(nc) and nc >= 0 and (not _num(cov) or cov >= 3):
        out.append("holds more cash than debt and interest cover is comfortable"
                   if _num(cov) else "holds more cash than debt")
    r40, r40f = r.get("rule40"), r.get("rule40_fcf")
    fcf = r.get("fcf_ttm")
    if ((_num(r40) and r40 > R40_BAR) or (_num(r40f) and r40f > R40_BAR)) and _num(fcf) and fcf > 0:
        out.append("growing fast with strong cash margins (Rule of 40 over 40) and generating cash")
    ins, f13 = r.get("insider_net_dollars_3m"), r.get("f13_net_dollars")
    o4 = []
    if _num(ins) and ins > INSIDER_BUY_BAR:
        o4.append(f"insiders bought {_fmt_abs_money(ins)} of shares in the last 3 months")
    if _num(f13) and f13 > f13_bar(r):
        o4.append(f"big funds added {_fmt_abs_money(f13)} last quarter")
    if o4:
        out.append(" and ".join(o4))
    pe, fwd = r.get("pe"), r.get("forward_pe")
    med, yrs = _median_pe(r)
    if (_num(pe) and pe > 0 and _num(med) and pe < med
            and _num(fwd) and 0 < fwd < 15):
        out.append(f"P/E {pe:g} is below its usual {med:g} over the last {yrs} years, "
                   f"and forward P/E is only {fwd:g}")
    return out


def add_trap_opportunity(results):
    """Attach trap/opportunity flag fields to dashboard rows in place.

    Call before add_scores: score_row appends the flag line to the
    score tip, so mobile readers see the reasons in the Analysis block.
    """
    for r in results:
        t = trap_reasons(r)
        o = opp_reasons(r)
        r["trap_count"] = len(t)
        r["opp_count"] = len(o)
        r["trap_flag"] = len(t) >= TRAP_BAR and len(t) > len(o)
        r["opp_flag"] = len(o) >= OPP_BAR and len(o) > len(t)
        r["trap_tip"] = (f"Potential trap — {len(t)} warning signs: " + "; ".join(t) + "."
                         if r["trap_flag"] else None)
        r["opp_tip"] = (f"Potential opportunity — {len(o)} positive signs: " + "; ".join(o) + "."
                        if r["opp_flag"] else None)
    return results


def _fmt_runway(years):
    """'about 2.5 months' for under a year, 'about 1.5 years' otherwise."""
    if years < 1:
        m = years * 12
        return "about 1 month" if m < 1.5 else f"about {m:.0f} months"
    return f"about {years:.1f} years"


def burning_cash_reason(r):
    """Plain-language reason for the Burning Cash flag, or None.

    Flags when earnings barely cover interest (coverage <
    BURNING_CASH_COVER) AND the cash pile would run out within
    BURNING_CASH_RUNWAY years at the current burn rate (cash / |TTM
    free cash flow|). Needs a negative TTM FCF to burn at all, so
    cash-generating names never flag even with thin coverage.
    """
    cov = r.get("int_coverage")
    fcf = r.get("fcf_ttm")
    cash = r.get("cash")
    if not (_num(cov) and cov < BURNING_CASH_COVER):
        return None
    if not (_num(fcf) and fcf < 0 and _num(cash) and cash >= 0):
        return None
    runway = cash / abs(fcf)
    if runway >= BURNING_CASH_RUNWAY:
        return None
    if cov < 0:
        cov_bit = "losing money at the operating level, so earnings don't cover interest at all"
    elif cov == 0:
        cov_bit = "operating earnings are near zero, so they don't cover interest at all"
    else:
        cov_bit = f"earnings barely cover interest ({cov}×)"
    return (f"Burning cash — {cov_bit}, and at the current burn rate "
            f"({_fmt_abs_money(fcf)} a year) the {_fmt_abs_money(cash)} cash pile "
            f"lasts {_fmt_runway(runway)}.")


def add_burning_cash(results):
    """Attach Burning Cash flag fields to dashboard rows in place.

    Call before add_scores: score_row appends the flag line to the
    score tip, so mobile readers see the reason in the Analysis block.
    """
    for r in results:
        tip = burning_cash_reason(r)
        r["burning_cash"] = tip is not None
        r["burning_cash_tip"] = tip
        r["runway_years"] = (round(r["cash"] / abs(r["fcf_ttm"]), 2)
                             if tip is not None else None)
    return results


def share_flag_reason(r):
    """Plain-language reason for the dilution / buyback flag, or None.

    Flags on the 3-year change in diluted shares outstanding
    (shares_3y): up SHARE_DILUTION_BAR% or more = diluting (each share
    owns a shrinking slice); down to SHARE_BUYBACK_BAR% or less =
    buying back (each share owns a growing slice). The two directions
    are mutually exclusive by construction.
    """
    chg = r.get("shares_3y")
    if not _num(chg):
        return None, None
    if chg >= SHARE_DILUTION_BAR:
        return ("diluting",
                f"Diluting shareholders — shares outstanding up {chg:.1f}% "
                f"over 3 years, so each share owns a smaller slice of the "
                f"company.")
    if chg <= SHARE_BUYBACK_BAR:
        return ("buyback",
                f"Buying back shares — shares outstanding down {abs(chg):.1f}% "
                f"over 3 years, so each share owns a bigger slice of the "
                f"company.")
    return None, None


def add_share_flags(results):
    """Attach dilution / buyback flag fields to dashboard rows in place.

    Call before add_scores: score_row appends the flag line to the
    score tip, so mobile readers see the reason in the Analysis block.
    """
    for r in results:
        kind, tip = share_flag_reason(r)
        r["diluting"] = kind == "diluting"
        r["buyback"] = kind == "buyback"
        r["share_flag_tip"] = tip
    return results


CAPITULATION_VOL_MIN = 2.0
CAPITULATION_RSI_MAX = 30.0
CAPITULATION_DRAWDOWN = -50.0   # vs_ttm_high at/below = deep-drawdown marker
CAPITULATION_STRUCTURAL_MIN = 3  # negative markers that read "structural"


def _cap_markers(r):
    """Structural-decline markers on a row: (english bits, chinese
    bits, measures present). The markers are the observable footprint
    of a secular decline — shrinking revenue, compressing margins,
    falling FCF, a down long-run EPS fit, a deep drawdown — as
    opposed to an event washout in a still-growing company."""
    en, zh, present = [], [], 0
    rg = r.get("revenue_growth")
    if isinstance(rg, (int, float)):
        present += 1
        if rg < 0:
            en.append(f"revenue {rg:.0f}%")
            zh.append(f"\u8425\u6536 {rg:.0f}%")
    mt = r.get("margin_trend")
    if isinstance(mt, (int, float)):
        present += 1
        if mt < 0:
            en.append("margins falling")
            zh.append("\u5229\u6da6\u7387\u4e0b\u6ed1")
    fy = r.get("fcf_yoy")
    if isinstance(fy, (int, float)):
        present += 1
        if fy < 0:
            en.append("FCF falling")
            zh.append("\u81ea\u7531\u73b0\u91d1\u6d41\u4e0b\u6ed1")
    fg = r.get("fv_growth")
    if isinstance(fg, (int, float)):
        present += 1
        if fg < 0:
            en.append("EPS trend down")
            zh.append("EPS \u8d8b\u52bf\u5411\u4e0b")
    vh = r.get("vs_ttm_high")
    if isinstance(vh, (int, float)):
        present += 1
        if vh <= CAPITULATION_DRAWDOWN:
            en.append(f"{vh:.0f}% vs its high")
            zh.append(f"\u8f83\u6700\u9ad8\u70b9 {vh:.0f}%")
    return en, zh, present


def capitulation_context(r, cn=False):
    """The secular-decline note appended to a capitulation tip
    (John, 2026-12-06). Structural (>= 3 negative markers): warn
    that prints inside secular declines often repeat. Healthy (no
    negative markers across >= 3 measures): name the event-washout
    pattern whose prints have held best. Anything between: no note
    — the proxies cannot prove a decline is secular, so the wording
    stays hedged ('looks', 'often')."""
    en, zh, present = _cap_markers(r)
    if len(en) >= CAPITULATION_STRUCTURAL_MIN:
        note = (f"Caution: this decline looks structural "
                f"({', '.join(en)}) \u2014 capitulation prints inside "
                f"secular declines often repeat; the low is less "
                f"likely to hold.")
        if cn:
            note += (f" \u6ce8\u610f\uff1a\u8fd9\u8f6e\u4e0b\u8dcc"
                     f"\u504f\u7ed3\u6784\u6027\uff08"
                     f"{'\u3001'.join(zh)}\uff09\u2014\u2014\u7ed3"
                     f"\u6784\u6027\u4e0b\u8dcc\u4e2d\u7684\u6050"
                     f"\u614c\u629b\u552e\u5e38\u4f1a\u91cd\u590d"
                     f"\u51fa\u73b0\uff0c\u4f4e\u70b9\u672a\u5fc5"
                     f"\u5b88\u5f97\u4f4f\u3002")
        return note
    if present >= 3 and not en:
        note = ("Fundamentals still growing \u2014 the event-washout "
                "pattern whose prints have held best.")
        if cn:
            note += ("\u57fa\u672c\u9762\u4ecd\u5728\u589e\u957f"
                     "\u2014\u2014\u8fd9\u7c7b\u4e8b\u4ef6\u578b"
                     "\u6d17\u76d8\u7684\u4f4e\u70b9\u5386\u6765"
                     "\u6700\u5bb9\u6613\u5b88\u4f4f\u3002")
        return note
    return ""


def stamp_capitulation_from_section(results, cn=False):
    """Watchlist rows and chat lookup cards inherit the capitulation
    pill from the Capitulation SECTION (John, 2026-12-06): the flag
    itself is print-week-only, but a section member is by definition
    within 3 weekly closes of a print, so its watchlist row wears
    the pill with the section's tip until the section drops it.
    Section membership wins; non-members keep their own flag state.
    A missing section file leaves the rows untouched."""
    import json as _json
    import os as _os
    fname = ("dashboard_data_cn_capitulation.json" if cn
             else "dashboard_data_capitulation.json")
    path = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                         fname)
    try:
        with open(path) as f:
            members = {r["ticker"]: r.get("capitulation_tip")
                       for r in _json.load(f).get("stocks", [])}
    except Exception:
        return results
    for r in results:
        if r.get("ticker") in members:
            r["capitulation"] = True
            if members[r["ticker"]]:
                r["capitulation_tip"] = members[r["ticker"]]
    return results


def add_capitulation(results, cn=False):
    """Attach the capitulation flag fields to Bottoms rows in place.

    💥 CAPITULATION (John, 2026-12-06): the latest closed bar printed
    washout selling — volume at least 2x its 20-bar average AND RSI
    below 30 AND the close touched the lower Bollinger band (status
    "touching" on US rows, "touch" on CN rows). Weekly + monthly
    Bottoms only; computed entirely from fields already on the row, so
    the flag shows only for the bar that printed it. Call anywhere
    before the dump writes; the flag is display-only (never in score).
    """
    for r in results:
        vol, rsi = r.get("vol_ratio"), r.get("rsi")
        flag = (r.get("status") in ("touching", "touch")
                and isinstance(vol, (int, float))
                and vol >= CAPITULATION_VOL_MIN
                and isinstance(rsi, (int, float))
                and rsi < CAPITULATION_RSI_MAX)
        r["capitulation"] = bool(flag)
        if flag:
            tip = (f"Capitulation: washout selling — volume {vol:.1f}x "
                   f"average with RSI {rsi:.0f} at the lower band")
            if cn:
                tip = (f"Capitulation \u6050\u614c\u629b\u552e: washout "
                       f"selling — volume {vol:.1f}x average with RSI "
                       f"{rsi:.0f} at the lower band")
            note = capitulation_context(r, cn=cn)
            if note:
                tip = f"{tip} {note}"
            r["capitulation_tip"] = tip
        else:
            r["capitulation_tip"] = None
    return results


def add_overvalued(results):
    """Attach overvalued / overbought / screaming-sell flag fields in place.

    The Bollinger Tops mirror of the undervalued / oversold / screaming-buy
    flags. Runs after add_pe_history (needs the pe15y/pe10y medians).
    Sets:
    - overvalued: trailing P/E above its own median (15y, 10y fallback,
      >=5y history — same _median_pe as the Value leg) AND forward P/E
      above OVERVALUED_FWD_PE. Loss-makers (no P/E) never flag.
    - overbought: 14-bar RSI above OVERBOUGHT_RSI (also set by the tops
      scan; recomputed here so rows always carry it).
    - screaming_sell: overvalued AND overbought.
    - near_screaming_sell: (overvalued + RSI 60-70) OR (overbought + P/E
      above its median with forward P/E 15-20) — the mirror of the
      near-screaming-buy flag.
    Call before add_scores: score_row appends the overvalued line to
    the score tip.
    """
    for r in results:
        pe = r.get("pe")
        fwd = r.get("forward_pe")
        rsi = r.get("rsi")
        med, yrs = _median_pe(r)
        above_med = bool(_num(pe) and pe > 0 and _num(med) and pe > med)
        r["overvalued"] = bool(above_med and _num(fwd) and fwd > OVERVALUED_FWD_PE)
        r["overbought"] = bool(_num(rsi) and rsi > OVERBOUGHT_RSI)
        r["screaming_sell"] = bool(r["overvalued"] and r["overbought"])
        r["near_screaming_sell"] = bool(
            (r["overvalued"] and _num(rsi) and NEAR_SELL_RSI_LOW <= rsi <= OVERBOUGHT_RSI)
            or (r["overbought"] and above_med and _num(fwd)
                and NEAR_SELL_FWD_LOW <= fwd <= OVERVALUED_FWD_PE)
        )
        r["overvalued_tip"] = (
            f"Overvalued — P/E {pe} vs its {yrs}y median of {med}, forward P/E {fwd}."
            if r["overvalued"] else None)
    return results


def _load_sector_pe_medians():
    """Sector -> median trailing P/E, from sector_pe_medians.json.

    Refreshes the file via sector_pe_fetch when it is older than
    SECTOR_PE_MAX_AGE_DAYS. A failed or implausible refresh falls back to
    the existing file; a missing file means no sector leg (never fatal —
    the highlight is display-only, and the own-history leg still works).
    """
    global _SECTOR_PE_CACHE
    if _SECTOR_PE_CACHE is not None:
        return _SECTOR_PE_CACHE
    medians = {}
    try:
        with open(SECTOR_PE_MEDIANS_FILE) as f:
            raw = json.load(f)
        medians = {s: v["median_pe"] for s, v in raw.items()
                   if isinstance(v, dict) and _num(v.get("median_pe"))}
    except Exception:
        errcount.note('_load_sector_pe_medians')
        medians = {}
    try:
        age_days = (time.time() - os.path.getmtime(SECTOR_PE_MEDIANS_FILE)) / 86400
    except Exception:
        errcount.note('_load_sector_pe_medians')
        age_days = float("inf")
    if age_days > SECTOR_PE_MAX_AGE_DAYS:
        try:
            import sector_pe_fetch
            sector_pe_fetch.main()
            with open(SECTOR_PE_MEDIANS_FILE) as f:
                raw = json.load(f)
            fresh = {s: v["median_pe"] for s, v in raw.items()
                     if isinstance(v, dict) and _num(v.get("median_pe"))
                     and (v.get("n") or 0) >= 10}
            if len(fresh) >= 10:
                medians = fresh
        except Exception:
            errcount.note('_load_sector_pe_medians')
            pass  # keep the old medians (possibly empty)
    _SECTOR_PE_CACHE = medians
    return medians


def _pe_leg(pe, ref):
    """One comparison leg: (pct vs reference, verdict)."""
    if not _num(pe) or pe <= 0 or not _num(ref) or ref <= 0:
        return None, None
    pct = (pe / ref - 1) * 100
    if pct <= -PE_HIGHLIGHT_BAR:
        return pct, "cheap"
    if pct >= PE_HIGHLIGHT_BAR:
        return pct, "expensive"
    return pct, "neutral"


def add_pe_highlight(results):
    """Attach the P/E highlight fields in place.

    Two legs, each cheap (>=25% below its reference), expensive (>=25%
    above) or neutral:
    - own history: trailing P/E vs its own median (15y, 10y fallback,
      >=5y history — same _median_pe as the Value leg).
    - sector: trailing P/E vs its sector's median across the 518 index
      names (sector_pe_medians.json, refreshed weekly).
    Combined: green when cheap on at least one leg and expensive on
    neither; red when expensive on at least one and cheap on neither;
    plain (None) when the legs disagree or both are neutral. A leg with
    no reference (short history, unknown sector) is ignored; a row with
    neither leg stays plain. Loss-makers (no P/E) get no fields.
    Sets pe_vs_own_pct, pe_vs_sector_pct (rounded %, or None) and
    pe_highlight ("green" / "red" / None). Runs after add_pe_history
    (needs the pe15y/pe10y medians); call before add_scores with the
    other flag steps.
    """
    medians = _load_sector_pe_medians()
    for r in results:
        pe = r.get("pe")
        if not _num(pe) or pe <= 0:
            r["pe_vs_own_pct"] = None
            r["pe_vs_sector_pct"] = None
            r["pe_highlight"] = None
            continue
        med, _yrs = _median_pe(r)
        own_pct, own = _pe_leg(pe, med)
        sec_pct, sec = _pe_leg(pe, medians.get(r.get("sector")))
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


def _flag_lines(r):
    """Trap/opportunity/burning-cash/share/overvalued lines for the
    score tip (only when flagged; absent fields mean no line)."""
    flag_line = ""
    if r.get("trap_flag") and r.get("trap_tip"):
        flag_line = f"\n🪤 {r['trap_tip']}"
    elif r.get("opp_flag") and r.get("opp_tip"):
        flag_line = f"\n🎯 {r['opp_tip']}"
    if r.get("burning_cash") and r.get("burning_cash_tip"):
        flag_line += f"\n💸 {r['burning_cash_tip']}"
    if r.get("diluting") and r.get("share_flag_tip"):
        flag_line += f"\n💧 {r['share_flag_tip']}"
    elif r.get("buyback") and r.get("share_flag_tip"):
        flag_line += f"\n✂️ {r['share_flag_tip']}"
    if r.get("overvalued") and r.get("overvalued_tip"):
        flag_line += f"\n🔺 {r['overvalued_tip']}"
    return flag_line


_DOT_POINTS = {"g": 1.0, "a": 0.5, "r": 0.0}
_HEALTH_FAMILIES = ["ROIC", "Margins", "Cash", "Rule of 40", "Growth",
                    "Leverage", "Dilution"]


def score_row(r):
    """Score one dashboard row; returns the fields the dashboard needs.

    Redesign (John, 2026-12-08): the score answers "is the company
    good" — the seven Health dot families as points (green 1, amber
    ½, red/hollow 0), raw /7 scaled to /10. Value (price-dependent)
    is the separate value_verdict pill; backing/sentiment show as
    their own pills and no longer score. Dots and score agree by
    construction."""
    dots, health_tip, vals = _health_one(r)
    raw = sum(_DOT_POINTS.get(d, 0.0) for d in dots)
    total = scale_score(raw)
    raw_s = f"{raw:g}"
    # Score n/a (John, 2026-12-09): >=4 of 7 dots hollow means the
    # number measures missing data, not company quality (financials
    # median 1/10 on 5.6/7 hollow). Numeric fields stay in the data
    # for sorting/history; score_na tells surfaces to render
    # "— n/a" instead of a Weak verdict.
    missing = sum(1 for d in dots if d is None)
    score_na = missing >= 4
    tip = (f"{r.get('ticker')} scores {total}/10 — {tier(total)} "
           f"(company quality).\n"
           + (f"Insufficient comparable data ({missing}/7 measures "
              f"missing) — score not meaningful.\n" if score_na else "")
           + health_tip.replace("Health — ", "Health dots: ", 1)
           + _flag_lines(r)
           + f"\nScore scaled to /10 from the 7 quality points "
             f"(raw {raw_s}/7). Value vs price is the separate "
             f"Value pill.")
    return {
        "score": total,
        "score_raw": raw,
        "score_h": raw,
        "score_tier": tier(total),
        "score_na": score_na,
        "score_missing": missing,
        "score_tip": tip,
        "health_dots": dots,
        "health_tip": health_tip,
        "health_vals": vals,
    }


def _load_sector_ps_medians(cn=False):
    """Sector -> median P/S for the Value-pill fallback read
    (sector_ps_medians.json / cn_sector_ps_medians.json, written by the
    sector fetch scripts alongside the P/E medians). Missing file =
    no fallback read, never fatal."""
    path = ("/home/hatch/workspace/stocks/cn_sector_ps_medians.json" if cn
            else "/home/hatch/workspace/stocks/sector_ps_medians.json")
    try:
        with open(path) as f:
            raw = json.load(f)
        return {s: v["median_ps"] for s, v in raw.items()
                if isinstance(v, dict) and _num(v.get("median_ps"))
                and (v.get("n") or 0) >= 5}
    except Exception:
        errcount.note('_load_sector_ps_medians')
        return {}


def _load_cn_sector_pe_medians():
    """Sector -> median P/E for CSI 300 (cn_sector_pe_medians.json)."""
    try:
        with open("/home/hatch/workspace/stocks/cn_sector_pe_medians.json") as f:
            raw = json.load(f)
        return {s: v["median_pe"] for s, v in raw.items()
                if isinstance(v, dict) and _num(v.get("median_pe"))
                and (v.get("n") or 0) >= 5}
    except Exception:
        errcount.note('_load_cn_sector_pe_medians')
        return {}


def add_value_verdict(results):
    """Value pill (John, 2026-12-08): price vs fundamentals, separate
    from the quality score because it moves with today's price.
    Three independent reads, verdict = median, needing at least two:
      A multiple vs normal — P/E vs own history (±25%); fallbacks in
        order: forward-P/E > 40 guardrail (Expensive), P/E vs sector
        median (±25%), P/S vs sector median (±25%).
      B cash — FCF yield (cheap >= 5%, expensive < 2%).
      C price vs growth — forward P/E vs growth-implied fair multiple
        clamp(growth, 8, 30), ±25% bands; growth = fv_growth (EPS
        regression) else revenue_growth. Replaced the FV-gap read
        2026-12-08 (it double-counted read A).
    Shrinking override (John, 2026-12-09): revenue_growth < -2 turns
    a Fair/Cheap verdict into "shrinking" — the PEG read is undefined
    on negative growth, so Fair/Cheap would mislead (value trap).
    -2 aligns with the growth pill's ±2% Flat band: -2..0 is flat,
    not shrinking. Expensive is unchanged (already honest).
    Fields: value_verdict, value_tip, plus ps_vs_sector_pct /
    pe_vs_sector_pct / fwd_pe_guardrail / peg_read when used."""
    ps_medians, pe_medians = {}, {}
    for r in results:
        reads, parts = [], []
        for k in ("ps_vs_sector_pct", "pe_vs_sector_pct",
                  "fwd_pe_guardrail", "peg_read"):
            r.pop(k, None)
        cn = str(r.get("ticker", "")).endswith((".SS", ".SZ"))
        pv = r.get("pe_vs_own_pct")
        fwd = r.get("forward_pe")
        if _num(pv):
            reads.append("cheap" if pv <= -25 else
                         "expensive" if pv >= 25 else "fair")
            parts.append(f"P/E {pv:+.0f}% vs own history")
        elif _num(fwd) and fwd > 40:
            # Priced-for-perfection guardrail: forward (not trailing)
            # so trough earnings like ZETA (trailing 222, fwd 25.7) pass.
            reads.append("expensive")
            parts.append(f"Fwd P/E {fwd:.0f}")
            r["fwd_pe_guardrail"] = True
        else:
            if cn not in pe_medians:
                pe_medians[cn] = (_load_cn_sector_pe_medians() if cn
                                  else _load_sector_pe_medians())
            med = pe_medians[cn].get(r.get("sector"))
            pe = r.get("pe")
            if _num(pe) and pe > 0 and _num(med) and med > 0:
                vs = (pe / med - 1) * 100
                r["pe_vs_sector_pct"] = round(vs, 1)
                reads.append("cheap" if vs <= -25 else
                             "expensive" if vs >= 25 else "fair")
                parts.append(f"P/E {pe:.0f} vs sector {med:.0f} ({vs:+.0f}%)")
            else:
                if cn not in ps_medians:
                    ps_medians[cn] = _load_sector_ps_medians(cn)
                med = ps_medians[cn].get(r.get("sector"))
                ps = r.get("ps")
                if _num(ps) and ps > 0 and _num(med) and med > 0:
                    vs = (ps / med - 1) * 100
                    r["ps_vs_sector_pct"] = round(vs, 1)
                    reads.append("cheap" if vs <= -25 else
                                 "expensive" if vs >= 25 else "fair")
                    parts.append(f"P/S {ps:.1f} vs sector {med:.1f} ({vs:+.0f}%)")
        fy = r.get("fcf_yield")
        if _num(fy):
            reads.append("cheap" if fy >= 5 else
                         "expensive" if fy < 2 else "fair")
            parts.append(f"FCF yield {fy:.1f}%")
        g = r.get("fv_growth")
        if not _num(g):
            g = r.get("revenue_growth")
        if _num(fwd) and fwd > 0 and _num(g):
            if g > 0:
                peg = fwd / min(g, 25.0)
                reads.append("cheap" if peg < 1 else
                             "expensive" if peg > 2 else "fair")
                r["peg_read"] = round(peg, 2)
            else:
                reads.append("expensive" if fwd > 40 else "fair")
                r["peg_read"] = None
            parts.append(f"Fwd P/E {fwd:.0f} vs growth {g:.0f}%")
        verdict = None
        if len(reads) >= 2:
            if reads.count("cheap") >= 2:
                verdict = "cheap"
            elif reads.count("expensive") >= 2:
                verdict = "expensive"
            else:
                verdict = "fair"
        rg = r.get("revenue_growth")
        if verdict in ("fair", "cheap") and _num(rg) and rg < -2:
            parts.append(f"Revenue shrinking ({rg:+.1f}%) — no PEG "
                         f"read; multiple alone would read "
                         f"{verdict.capitalize()}")
            verdict = "shrinking"
        r["value_verdict"] = verdict
        r["value_tip"] = ("Value — " + " · ".join(parts)) if parts \
            else "Value — no read"
    return results


# ---------------------------------------------------------------------------
# Health dots (John, 2026-12-08): a seven-dot business-quality verdict row
# in the score column, separate from the score (which answers "worth
# buying"; the dots answer "good business"). Each dot is a composite of
# its stat family — existing card stats plus the new ROIC / gross margin /
# FCF margin / net-debt-to-EBITDA / SBC reads — graded green/amber/red by
# fixed thresholds; the tooltip carries every underlying number. Missing
# or not-applicable data (financials for most families) is a hollow dot,
# never a guessed color. Display only: dots change no score.
# Dot order: ROIC, Margins, Cash, Rule of 40, Growth, Leverage, Dilution.
# ---------------------------------------------------------------------------

_HEALTH_ORDER = {"r": 0, "a": 1, "g": 2}


def _worst(*states):
    """Worst of the non-null dot states, or None when all are null."""
    got = [s for s in states if s]
    return min(got, key=lambda s: _HEALTH_ORDER[s]) if got else None


def _downgrade(state):
    return {"g": "a", "a": "r", "r": "r"}.get(state)


def _stmt_ttm(df, row):
    if df is None or getattr(df, "empty", True) or row not in df.index:
        return None
    s = df.loc[row].dropna().sort_index(ascending=False)
    if len(s) < 4:
        return None
    return float(s.iloc[:4].sum())


def _health_one(r):
    """(dots, tip, vals) for one row. dots: 7 x 'g'/'a'/'r'/None."""
    tk = r.get("ticker") or ""
    fin = (r.get("sector") or "") == "Financial Services"
    vals = {}
    parts = []  # tooltip fragments, dot order

    qi = qc = None
    try:
        import fundamentals_cache as _fc
        qi = _fc.quarterly_income(tk)
        qc = _fc.quarterly_cashflow(tk)
    except Exception:
        pass
    rev = _stmt_ttm(qi, "Total Revenue")
    ebitda = _stmt_ttm(qi, "EBITDA")

    # 1. ROIC = NOPAT / (equity + net debt); equity from debt / (D/E).
    roic = None
    if not fin:
        oi = _stmt_ttm(qi, "Operating Income")
        tax = _stmt_ttm(qi, "Tax Provision")
        pre = _stmt_ttm(qi, "Pretax Income")
        trate = (min(max(tax / pre, 0.0), 0.35)
                 if (tax is not None and pre and pre > 0) else 0.21)
        debt, cash, de = r.get("debt"), r.get("cash"), r.get("debt_to_equity")
        equity = (debt / de) if (_num(debt) and _num(de) and de > 0) else None
        if oi is not None and equity and _num(cash):
            ic = equity + debt - cash
            if ic > 0:
                roic = oi * (1 - trate) / ic * 100
    vals["roic"] = round(roic, 1) if roic is not None else None
    d_roic = (None if roic is None else
              "g" if roic >= 15 else "a" if roic >= 8 else "r")
    parts.append(f"ROIC {roic:.1f}%" if roic is not None else "ROIC n/a")

    # 2. Margins: gross-margin trend (level in tip) + EBITDA margin trend.
    gm = gm_tr = None
    if not fin and qi is not None and not getattr(qi, "empty", True) \
            and "Gross Profit" in qi.index and "Total Revenue" in qi.index:
        gp = _stmt_ttm(qi, "Gross Profit")
        if gp is not None and rev:
            gm = gp / rev * 100
            if not (0 <= gm <= 100):
                gm = None
        g = qi.loc["Gross Profit"].dropna().sort_index(ascending=False)
        rv = qi.loc["Total Revenue"].dropna().sort_index(ascending=False)
        common = sorted(g.index.intersection(rv.index), reverse=True)
        if len(common) >= 5 and rv[common[0]] and rv[common[4]]:
            gm_tr = (g[common[0]] / rv[common[0]]
                     - g[common[4]] / rv[common[4]]) * 100
            if abs(gm_tr) > 30:  # tiny-base garbage (BMNR +130pp)
                gm_tr = None
    vals["gm"] = round(gm, 1) if gm is not None else None
    vals["gm_trend"] = round(gm_tr, 1) if gm_tr is not None else None
    d_gm = (None if gm_tr is None else
            "g" if gm_tr > 0.5 else "a" if gm_tr >= -0.5 else "r")
    mt = r.get("margin_trend")
    if not _num(mt) or abs(mt) > 50 or fin:
        mt = None
    vals["margin_trend"] = mt
    d_mt = (None if mt is None else
            "g" if mt > 0.5 else "a" if mt >= -0.5 else "r")
    d_margins = _worst(d_gm, d_mt)
    frag = []
    if gm is not None:
        frag.append(f"Gross margin {gm:.1f}%"
                    + (f" ({gm_tr:+.1f}pp)" if gm_tr is not None else ""))
    if mt is not None:
        frag.append(f"Margin trend {mt:+.1f}pp")
    parts.append(" · ".join(frag) if frag else "Margins n/a")

    # 3. Cash: FCF margin, downgraded by collapsing FCF YoY or poor
    #    FCF conversion (FCF / net income).
    fcf = r.get("fcf_ttm") if _num(r.get("fcf_ttm")) else _stmt_ttm(qc, "Free Cash Flow")
    fcf_mgn = (fcf / rev * 100) if (fcf is not None and rev and not fin) else None
    vals["fcf_margin"] = round(fcf_mgn, 1) if fcf_mgn is not None else None
    d_cash = (None if fcf_mgn is None else
              "g" if fcf_mgn >= 15 else "a" if fcf_mgn >= 5 else "r")
    fcf_yoy = r.get("fcf_yoy") if _num(r.get("fcf_yoy")) else None
    vals["fcf_yoy"] = fcf_yoy
    ni = _stmt_ttm(qi, "Net Income")
    conv = (fcf / ni) if (fcf is not None and ni and ni > 0) else None
    vals["fcf_conv"] = round(conv, 2) if conv is not None else None
    if d_cash and fcf_yoy is not None and fcf_yoy < -30:
        d_cash = _downgrade(d_cash)
    if d_cash == "g" and conv is not None and conv < 0.5:
        d_cash = "a"
    frag = []
    if fcf_mgn is not None:
        frag.append(f"FCF margin {fcf_mgn:.1f}%")
    if fcf_yoy is not None:
        frag.append(f"FCF YoY {fcf_yoy:+.1f}%")
    if conv is not None:
        frag.append(f"conversion {conv:.2f}×")
    parts.append(" · ".join(frag) if frag else "Cash n/a")

    # 4. Rule of 40 (FCF variant preferred, mirroring the score's Health
    #    point); absurd values from tiny bases go hollow.
    r40 = r.get("rule40_fcf") if _num(r.get("rule40_fcf")) else r.get("rule40")
    if not _num(r40) or abs(r40) > 300 or fin:
        r40 = None
    vals["r40"] = round(r40, 1) if r40 is not None else None
    d_r40 = (None if r40 is None else
             "g" if r40 > 40 else "a" if r40 >= 20 else "r")
    parts.append(f"R40 {r40:.0f}" if r40 is not None else "R40 n/a")

    # 5. Growth: revenue growth, downgraded by a bad earnings miss.
    rg = r.get("revenue_growth") if _num(r.get("revenue_growth")) else None
    vals["rev_growth"] = rg
    d_growth = (None if rg is None else
                "g" if rg > 10 else "a" if rg >= 0 else "r")
    es = r.get("earn_surprise") if _num(r.get("earn_surprise")) else None
    vals["earn_surprise"] = es
    if d_growth and es is not None and es < -10:
        d_growth = _downgrade(d_growth)
    frag = []
    if rg is not None:
        frag.append(f"Revenue {rg:+.1f}%")
    if es is not None:
        frag.append(f"earnings surprise {es:+.1f}%")
    parts.append(" · ".join(frag) if frag else "Growth n/a")

    # 6. Leverage/solvency: net debt/EBITDA (net-cash fallback), capped
    #    by high-debt / burning-cash flags and interest coverage.
    nd_ebitda = None
    debt, cash = r.get("debt"), r.get("cash")
    if not fin and _num(debt) and _num(cash) and ebitda and ebitda > 0:
        nd_ebitda = (debt - cash) / ebitda
    vals["nd_ebitda"] = round(nd_ebitda, 2) if nd_ebitda is not None else None
    if fin:
        d_lev = None
    elif nd_ebitda is not None:
        d_lev = "g" if nd_ebitda < 1.5 else "a" if nd_ebitda <= 3 else "r"
    elif _num(r.get("net_cash")):
        d_lev = "g" if r["net_cash"] >= 0 else "a"
    else:
        d_lev = None
    if r.get("high_debt") or r.get("burning_cash"):
        d_lev = "r" if not fin else d_lev
    ic_cov = r.get("int_coverage") if _num(r.get("int_coverage")) else None
    vals["int_coverage"] = ic_cov
    if d_lev and ic_cov is not None and not fin:
        if ic_cov < 2:
            d_lev = "r"
        elif ic_cov < 4:
            d_lev = _worst(d_lev, "a")
    frag = []
    if nd_ebitda is not None:
        frag.append("Net cash" if nd_ebitda < 0
                    else f"Net debt/EBITDA {nd_ebitda:.1f}×")
    elif _num(r.get("net_cash")) and not fin:
        frag.append("Net cash" if r["net_cash"] >= 0 else "Net debt")
    if ic_cov is not None and not fin:
        frag.append(f"interest coverage {ic_cov:.1f}×")
    if r.get("burning_cash"):
        frag.append("burning cash")
    parts.append(" · ".join(frag) if frag else "Leverage n/a")

    # 7. Dilution: share-count flag + stock comp as % of revenue.
    sbc = _stmt_ttm(qc, "Stock Based Compensation")
    sbc_pct = (sbc / rev * 100) if (sbc is not None and rev) else None
    vals["sbc_pct"] = round(sbc_pct, 1) if sbc_pct is not None else None
    d_sbc = (None if sbc_pct is None else
             "g" if sbc_pct < 3 else "a" if sbc_pct <= 10 else "r")
    d_share = ("r" if r.get("diluting") else
               "g" if r.get("buyback") else None)
    d_dil = _worst(d_sbc, d_share)
    frag = []
    if sbc_pct is not None:
        frag.append(f"SBC {sbc_pct:.1f}% of revenue")
    if r.get("diluting"):
        frag.append("diluting")
    elif r.get("buyback"):
        frag.append("buyback")
    parts.append(" · ".join(frag) if frag else "Dilution n/a")

    dots = [d_roic, d_margins, d_cash, d_r40, d_growth, d_lev, d_dil]
    tip = "Health — " + " · ".join(parts)
    return dots, tip, vals


def add_health_dots(results):
    """Attach health_dots / health_tip / health_vals to every row."""
    for r in results:
        try:
            dots, tip, vals = _health_one(r)
        except Exception:
            dots, tip, vals = [None] * 7, "Health — n/a", {}
        r["health_dots"] = dots
        r["health_tip"] = tip
        r["health_vals"] = vals
    return results


def add_scores(results):
    """Attach score fields to dashboard rows in place (used by the dump scripts)."""
    for r in results:
        r.pop("score_c", None)  # pre-rename leftover (Conviction -> Backing)
        r.pop("score_t", None)  # Timing leg removed 2026-12-05
        # Value/Backing/Sentiment legs left the score 2026-12-08
        # (quality-only score; value is the separate pill).
        for k in ("score_v", "score_b", "score_s"):
            r.pop(k, None)
        r.update(score_row(r))
    add_value_verdict(results)
    return results


def score_all(path):
    d = json.load(open(path))
    rows = []
    for r in d["stocks"]:
        sc = score_row(r)
        v = b = s = 0
        h = sc["score_h"]
        rows.append({
            "ticker": r["ticker"],
            "name": r.get("name", ""),
            "sector": r.get("sector", ""),
            "status": r.get("status", ""),
            "price": r.get("latest") if _num(r.get("latest")) else r.get("close"),
            "value": v, "health": h, "backing": b, "sentiment": s,
            "total": sc["score"],
            "tier": sc["score_tier"],
            "score_na": sc["score_na"],
            "pe": r.get("pe"),
            "pe15y": r.get("pe15y"),
            "fwd_pe": r.get("forward_pe"),
            "rule40_fcf": r.get("rule40_fcf"),
            "rule40": r.get("rule40"),
            "fcf_ttm": r.get("fcf_ttm"),
            "net_cash": r.get("net_cash"),
            "high_debt": bool(r.get("high_debt")),
            "sma4h": r.get("sma4h"),
            "rsi": r.get("rsi"),
            "vs_ttm_high": r.get("vs_ttm_high"),
            "insider_net": r.get("insider_net_dollars_3m"),
            "f13_net": r.get("f13_net_dollars"),
            "short_pct": r.get("short_pct"),
            "squeeze": bool(r.get("squeeze")),
            "undervalued": bool(r.get("undervalued")),
            "streak": r.get("weeks_touching", r.get("months_touching")),
        })
    # Rank: total desc, then value desc, then health desc, then ticker;
    # score_na rows last (missing data is not a Weak verdict).
    rows.sort(key=lambda x: (x["score_na"], -x["total"], -x["value"],
                             -x["health"], x["ticker"]))
    return d, rows


def fmt_money(v):
    if not _num(v):
        return "—"
    a = abs(v)
    s = f"${a / 1e9:.2f}B" if a >= 1e9 else f"${a / 1e6:.1f}M"
    return ("+" if v > 0 else "−" if v < 0 else "") + s


def fmt_num(v, nd=1):
    if not _num(v):
        return "—"
    return f"{v:.{nd}f}"


def render_table(title, as_of, rows, streak_label):
    lines = [f"## {title}", "", f"Data as of {as_of}. Scores out of 10, scaled from 7 quality points (Value 2 / Health 2 / Backing 2 / Sentiment 1).", ""]
    lines.append("| # | Ticker | Score | V | H | B | S | Price | P/E | 15y med | R40 FCF | FCF TTM | Net cash | 4H | RSI | Insider 3m | 13F net | Flags |")
    lines.append("|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---:|---:|---|")
    for i, r in enumerate(rows, 1):
        flags = []
        if r["undervalued"]:
            flags.append("💎")
        if r["high_debt"]:
            flags.append("⚠️ debt")
        if r["squeeze"]:
            flags.append("🔥")
        if _num(r["insider_net"]) and r["insider_net"] < -25_000_000:
            flags.append("insider selling")
        lines.append(
            f"| {i} | **{r['ticker']}** ({r['status']}) | **{r['total']}** | {r['value']} | {r['health']} | "
            f"{r['backing']} | {r['sentiment']} | {fmt_num(r['price'], 2)} | {fmt_num(r['pe'])} | "
            f"{fmt_num(r['pe15y'])} | {fmt_num(r['rule40_fcf'])} | {fmt_money(r['fcf_ttm'])} | "
            f"{fmt_money(r['net_cash'])} | {r['sma4h'] or '—'} | {fmt_num(r['rsi'], 0)} | "
            f"{fmt_money(r['insider_net'])} | {fmt_money(r['f13_net'])} | {' '.join(flags)} |"
        )
    return "\n".join(lines) + "\n"


def main():
    out_path = None
    if "--out" in sys.argv:
        out_path = sys.argv[sys.argv.index("--out") + 1]
    today = date.today().isoformat()
    doc = [f"# Buy scores — {today}", "",
           "Four quality legs, 7 raw points scaled to /10. All inputs come from the dashboard data files.",
           "",
           "- **Value (0–2):** +1 trailing P/E below its 15y median (10y fallback, needs ≥5 years of history); +1 💎 undervalued flag (P/E < 12, fwd P/E < 15, no high debt).",
           "- **Health (0–2):** +1 Rule of 40 above 40 (FCF variant preferred, EBITDA fallback); +1 TTM free cash flow positive and net cash ≥ 0 (or net debt ≤ 5% of market cap and not high-debt).",
           "- **Backing (0–2):** +1 insider net buying over $5M in the last 3 months; +1 13F net buying over a size-scaled bar (max of $10M and 0.1% of market cap) in Q3 2026.",
           "- **Sentiment (0–1):** +1 analyst consensus Buy or better (mean ≤ 2.0 from ≥5 analysts).",
           "",
           "Tiers (on the scaled score): 9–10 Strongest, 7–8 Solid, 4–6 Mixed, 0–3 Weak.",
           "",
           "Caveats: financials have no Rule of 40 / FCF figures, so they score 0 on Health by construction, not because they are unhealthy. "
           "13F data is as of 30 Sep 2026 (filed mid-Nov). Analyst targets go stale after sharp moves, so the score uses only the consensus rating, not the target. "
           "Timing is not scored — it lives in the RSI/SMA displays and the TA system. "
           "Scores are a screening aid, not a buy recommendation.",
           ""]
    wd, wrows = score_all(WEEKLY)
    doc.append(render_table("Weekly list", wd.get("as_of", ""), wrows, "weeks"))
    md, mrows = score_all(MONTHLY)
    doc.append(render_table("Monthly list", md.get("as_of", ""), mrows, "months"))
    text = "\n".join(doc)
    if out_path:
        open(out_path, "w").write(text)
        print(f"Wrote {out_path}")
    else:
        print(text)
    # Console summary of the top of each list
    for label, rows in [("WEEKLY", wrows), ("MONTHLY", mrows)]:
        print(f"\n{label} top 10:")
        for r in rows[:10]:
            print(f"  {r['total']}/10 {r['ticker']:6s} V{r['value']} H{r['health']} T{r['timing']} B{r['backing']} S{r['sentiment']}  "
                  f"P/E {fmt_num(r['pe'])} vs 15y {fmt_num(r['pe15y'])}  R40fcf {fmt_num(r['rule40_fcf'])}  "
                  f"4H {r['sma4h']}  RSI {fmt_num(r['rsi'], 0)}  ins {fmt_money(r['insider_net'])}  13F {fmt_money(r['f13_net'])}")
        from collections import Counter
        print(f"  tier counts: {dict(Counter(r['tier'] for r in rows))}")


if __name__ == "__main__":
    main()
