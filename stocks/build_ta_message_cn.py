#!/usr/bin/env python3
"""Build the daily China Watchlist TA chat message from ta_latest_cn.json,
mirroring build_ta_message.py (US) in structure and order, bilingual via
ta_i18n_cn (spec §28). Writes the message to stdout and to
ta_message_cn_<run_date>.md for the run record.

Usage: python3 build_ta_message_cn.py [path-to-ta_latest_cn.json]

Differences from the US builder:
- Header/regime/macro bilingual; regime pair is 000001.SS 上证综指 /
  399001.SZ 深证成指; closing line cites "2H ×1".
- Prices in ¥ (money() + translate() $ -> ¥).
- Indices come from the edition's market_regime keys (the regime pair),
  not from watchlist_cn.json.
- No confirm_note: the engine no longer emits it (Dec-3 cleanup);
  the US builder's direct w['confirm_note'] index would KeyError.
  This builder uses .get() and omits the sentence when absent.
"""
import json
import sys
from datetime import datetime

from ta_i18n_cn import translate
import warning_grouping

LATEST = "/home/hatch/workspace/stocks/ta_latest_cn.json"
WL = "/home/hatch/workspace/stocks/watchlist_cn.json"


def money(x):
    return f"¥{x:,.2f}"


def earn_date(s):
    dt = datetime.strptime(s, "%Y-%m-%d")
    return dt.strftime("%a %b %-d")


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else LATEST
    d = json.load(open(path))
    wl = json.load(open(WL))
    tickers = wl["tickers"]
    # Regime pair doubles as the TA-only indices, in engine order.
    indices = list((d.get("market_regime") or {}).keys()) or [
        "000001.SS", "399001.SZ"]
    stocks = d["stocks"]

    def L(t):
        """Ticker + Chinese name (John, 2026-12-04: the CN TA shows
        the stock name with the code). Falls back to the bare
        ticker when the record carries no name."""
        n = (stocks.get(t) or {}).get("name_cn")
        return f"{t} {n}" if n else t

    lines = []

    # 1. Header
    hdr = (f"📊 中国自选股 TA China Watchlist TA — {d['run_date']} "
           f"(data as of {d['as_of']} close)")
    acc = d.get("accuracy")
    if acc:
        hdr += (f"\nCall accuracy (last {acc['matured']} matured directional, Conflict excluded): "
                f"{acc['correct']}/{acc['matured']} = {acc['pct']}%")
        _cf = acc.get("conflict") or {}
        if _cf.get("n"):
            hdr += f" · Conflict 冲突 {_cf['correct']}/{_cf['n']} = {_cf['pct']}%"
        if acc.get("total_matured"):
            hdr += (f" ({acc['total_matured']} scored over "
                    f"{acc['distinct_dates']} dates "
                    f"共{acc['distinct_dates']}个日期)")
    lines.append(hdr)

    # 1b. Market regime (daily trend of the Shanghai + Shenzhen pair)
    mr = d.get("market_regime") or {}
    if mr:
        parts = " · ".join(f"{k} {v}" for k, v in mr.items())
        lines.append(f"Market regime (daily): {parts}")

    # 1c. Macro line (global macro, same as US)
    mc = d.get("macro") or {}
    if mc.get("line"):
        lines.append(mc["line"])

    # 2. Major changes
    changes = d.get("major_changes") or []
    if changes:
        lines.append("🔁 MAJOR CHANGES")
        for e in changes:
            lines.append(f"**{L(e['ticker'])}** — {'; '.join(e['changes'])}")

    # 2b. Trader flags (spec §22)
    tf = d.get("trader_flags") or []
    if tf:
        lines.append("🎯 TRADER FLAGS")
        for e in tf:
            side = {"buy": "BUY · LT" if e.get("lt") else "BUY",
                    "sell": "SELL"}.get(e.get("side"),
                                         (e.get("side") or "").upper())
            rr = f", RR {e['rr']:.1f}×" if e.get("rr") is not None else ""
            trig = money(e["trigger"]) if e.get("trigger") is not None else "n/a"
            tgt = money(e["target"]) if e.get("target") is not None else "n/a"
            vix = ""
            if e.get("vix_level") is not None:
                vix = f" · US VIX {e['vix_level']:.1f}"
                if e.get("vix_band"):
                    vix += f" {e['vix_band']}"
            lines.append(f"**{L(e['ticker'])}** — {side}: entry "
                         f"{money(e['entry'])}, exit trigger "
                         f"{trig}, target {tgt}{rr}{vix}")

    # 3. Warnings, grouped by kind
    warns = d.get("warnings") or []
    lines.append("⚠️ WARNINGS")
    if not warns:
        lines.append("⚠️ Warnings: none")
    else:
        order = ["downside", "top", "regime", "divergence"]
        for kind in order:
            for w in warns:
                if w["kind"] != kind:
                    continue
                t, why = w["ticker"], warning_grouping.display_why(w)
                if kind == "downside":
                    note = w.get("confirm_note")
                    suffix = f". {note}." if note else "."
                    lines.append(f"**{L(t)}** — {why}{suffix}")
                elif kind == "top":
                    lines.append(f"**{L(t)}** — Top warning: {why}")
                elif kind == "regime":
                    lines.append(f"**{L(t)}** — Regime: {why}")
                elif kind == "divergence":
                    lines.append(f"**{L(t)}** — Divergence: {why}")

    # 4. Squeeze-up
    sq = d.get("squeeze_up") or []
    lines.append("🚀 SQUEEZE-UP OPPORTUNITIES")
    if not sq:
        lines.append("🚀 Squeeze-up opportunities: none")
    else:
        for e in sq:
            line = (f"**{L(e['ticker'])}** — {'; '.join(e['conditions'])}. "
                    f"{e['trigger_note']}.")
            if e.get("wall_note"):
                line += e["wall_note"]
            if e.get("fund_note"):
                line += f" Fundamentals: {e['fund_note']}."
            if e.get("earn_suffix"):
                line += e["earn_suffix"]
            lines.append(line)

    # 4b. Turnarounds
    ta = d.get("turnarounds") or []
    lines.append("🔄 TURNAROUND WATCH")
    if not ta:
        lines.append("🔄 Turnaround watch: none")
    else:
        for e in ta:
            line = (f"**{L(e['ticker'])}** — {len(e['signs'])} signs: "
                    f"{'; '.join(e['signs'])}")
            if e.get("confirmed"):
                line += (f" · ✓ confirmed · day {e['days']} "
                         f"({e['confirm_note']})")
            if e.get("quality"):
                line += " · quality setup"
            if e.get("bounce_risk"):
                line += " · bounce risk"
            if e.get("earn_suffix"):
                line += e["earn_suffix"]
            lines.append(line)

    # 4c. Buy / sell areas
    buys = d.get("buy_areas") or []
    sells = d.get("sell_areas") or []
    lines.append("🎯 BUY / SELL AREAS")
    if not buys and not sells:
        lines.append("🎯 Buy / sell areas: none")
    else:
        for e in buys:
            line = f"**{L(e['ticker'])}** — BUY: {e['reasons'][0]}"
            if e.get("earn_suffix"):
                line += e["earn_suffix"]
            lines.append(line)
        for e in sells:
            line = f"**{L(e['ticker'])}** — SELL: {e['reasons'][0]}"
            if e.get("earn_suffix"):
                line += e["earn_suffix"]
            lines.append(line)

    # 5. Per-stock lines: watchlist order, then the two indices
    arrows = {"Up": "↑ Up", "Down": "↓ Down", "Sideways": "→ Conflict 冲突"}
    for t in tickers + indices:
        s = stocks.get(t)
        if s is None or s.get("status") == "no_data":
            lines.append(f"{L(t)} — no data yet (too few bars on Yahoo)")
            continue
        call = arrows[s["call"]]
        hl = s.get("hl") or {}
        aligned = hl.get("aligned")
        prefix = "● " if aligned in ("up", "down") else ""
        au, ad = s.get("align_up"), s.get("align_down")
        acounts = (f" ▲{au} ▼{ad}" if isinstance(au, int)
                   and isinstance(ad, int) else "")
    _sr = s.get("sr") or {}
    def _kt(lv):
        if not lv:
            return ""
        t = lv.get("kind") or ""
        if lv.get("monthly"):
            t += " monthly"
        return f" [{t}]" if t else ""
        line = (f"{L(t)} {money(s['price'])} {prefix}{call}{acounts} — "
                f"{s['rationale']} "
                f"(S {money(s['support'])}{_kt(_sr.get('support'))} / "
            f"R {money(s['resistance'])}{_kt(_sr.get('resistance'))})")
        sz = s.get("sell_zone")
        st = s.get("sell_trigger")
        if sz and st is not None:
            ext = " (extension zone)" if sz.get("extension") else ""
            line += (f" · Sell area {money(sz['low'])}–{money(sz['high'])}"
                     f"{ext} · exit trigger: close below {money(st)}")
        fund = s.get("fundamentals") or {}
        lean = fund.get("lean")
        note = fund.get("note")
        if note:
            if lean == "conflict" or "FUNDAMENTALS CONFLICT" in s.get("rationale", ""):
                line += f" · Fundamentals: {note}"
            else:
                line += f" · Fundamentals: {lean}"
        if s.get("earnings_next"):
            line += (f" · 📅 Earnings {earn_date(s['earnings_next'])} "
                     f"(in {s['earnings_in_days']}d)")
        if s.get("regime_conflict"):
            line += " · ⚠ vs regime"
        mn = s.get("macro_notes") or []
        if mn:
            line += " · Macro: " + "; ".join(str(x) for x in mn)
        rsi_ext = (hl.get("rsi_extreme") or {}).get("daily")
        if rsi_ext == "os":
            line += f" · RSI {round(s['rsi_daily'])} OS"
        elif rsi_ext == "ob":
            line += f" · RSI {round(s['rsi_daily'])} OB"
        if hl.get("trigger_danger"):
            line += " ⚠ near exit trigger"
        lines.append(line)

    # 6. Report link
    lines.append(f"[Full TA report](sandbox://workspace/stocks/ta_reports_cn/{d['run_date']}.md)")

    # 7. Closing line (2H ×1 for CN)
    lines.append("Calls are a bias read from trend/momentum alignment "
                 "(weekly ×3, daily ×2, 2H ×1) blended with fundamentals "
                 "as context — not guarantees.")

    msg = translate("\n".join(lines))
    print(msg)
    out = ("/home/hatch/workspace/stocks/"
           f"ta_message_cn_{d['run_date']}.md")
    open(out, "w").write(msg + "\n")
    print(f"\n[wrote {out}]", file=sys.stderr)


if __name__ == "__main__":
    main()
