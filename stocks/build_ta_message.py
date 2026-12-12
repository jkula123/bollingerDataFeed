#!/usr/bin/env python3
"""Build the daily Watchlist TA chat message from ta_latest.json per the
scheduled-task delivery spec. Writes the message to stdout and to
~/workspace/stocks/ta_message_2026-11-30.md for the run record."""
import json

import warning_grouping
from datetime import datetime

LATEST = "/home/hatch/workspace/stocks/ta_latest.json"
WL = "/home/hatch/workspace/stocks/watchlist_tab.json"

d = json.load(open(LATEST))
wl = json.load(open(WL))
tickers = wl["tickers"]
ta_only = wl.get("ta_only", [])
stocks = d["stocks"]

def money(x):
    return f"${x:,.2f}"

def earn_date(s):
    dt = datetime.strptime(s, "%Y-%m-%d")
    return dt.strftime("%a %b %-d")

lines = []

# 1. Header
hdr = f"📊 Watchlist TA — {d['run_date']} (data as of {d['as_of']} close)"
acc = d.get("accuracy")
if acc:
    hdr += f"\nCall accuracy (last {acc['matured']} matured directional, Conflict excluded): {acc['correct']}/{acc['matured']} = {acc['pct']}%"
    _cf = acc.get("conflict") or {}
    if _cf.get("n"):
        hdr += f" · Conflict {_cf['correct']}/{_cf['n']} = {_cf['pct']}%"
    if acc.get("total_matured"):
        hdr += (f" ({acc['total_matured']} scored over "
                f"{acc['distinct_dates']} dates)")
lines.append(hdr)

# 1b. Market regime
mr = d.get("market_regime") or {}
if mr:
    lines.append(f"Market regime (daily): SPY {mr.get('SPY')} · QQQ {mr.get('QQQ')}")

# 1c. Macro line (John, 2026-11-30)
mc = d.get("macro") or {}
if mc.get("line"):
    lines.append(mc["line"])

# 2. Major changes
mc = d.get("major_changes") or []
if mc:
    lines.append("🔁 MAJOR CHANGES")
    for e in mc:
        lines.append(f"**{e['ticker']}** — {'; '.join(e['changes'])}")

# 2b. Trader flags (John, 2026-12-01; spec §22)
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
        entry = money(e["entry"]) if e.get("entry") is not None else "n/a"
        vix = ""
        if e.get("vix_level") is not None:
            vix = f" · VIX {e['vix_level']:.1f}"
            if e.get("vix_band"):
                vix += f" {e['vix_band']}"
        lines.append(f"**{e.get('ticker', '?')}** — {side}: entry "
                     f"{entry}, exit trigger "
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
                lines.append(f"**{t}** — {why}.")
            elif kind == "top":
                lines.append(f"**{t}** — Top warning: {why}")
            elif kind == "regime":
                lines.append(f"**{t}** — Regime: {why}")
            elif kind == "divergence":
                lines.append(f"**{t}** — Divergence: {why}")

# 4. Squeeze-up
sq = d.get("squeeze_up") or []
lines.append("🚀 SQUEEZE-UP OPPORTUNITIES")
if not sq:
    lines.append("🚀 Squeeze-up opportunities: none")
else:
    for e in sq:
        line = f"**{e['ticker']}** — {'; '.join(e['conditions'])}. {e['trigger_note']}."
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
        line = f"**{e['ticker']}** — {len(e['signs'])} signs: {'; '.join(e['signs'])}"
        if e.get("confirmed"):
            line += f" · ✓ confirmed · day {e['days']} ({e['confirm_note']})"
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
        line = f"**{e['ticker']}** — BUY: {e['reasons'][0]}"
        if e.get("earn_suffix"):
            line += e["earn_suffix"]
        lines.append(line)
    for e in sells:
        line = f"**{e['ticker']}** — SELL: {e['reasons'][0]}"
        if e.get("earn_suffix"):
            line += e["earn_suffix"]
        lines.append(line)

# 5. Per-stock lines: watchlist order, then TA-only indices
arrows = {"Up": "↑ Up", "Down": "↓ Down", "Sideways": "→ Conflict"}
for t in tickers + ta_only:
    s = stocks.get(t)
    if s is None:
        lines.append(f"{t} — no data yet (too few bars on Yahoo)")
        continue
    if s.get("status") == "no_data":
        lines.append(f"{t} — no data yet (too few bars on Yahoo)")
        continue
    call = arrows[s["call"]]
    hl = s.get("hl") or {}
    aligned = hl.get("aligned")
    prefix = "● " if aligned in ("up", "down") else ""
    # Alignment counter (John, 2026-11-30): "▲n ▼m" right after
    # the call, mirroring the popup/chat card placement.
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
    line = (f"{t} {money(s['price'])} {prefix}{call}{acounts} — {s['rationale']} "
            f"(S {money(s['support'])}{_kt(_sr.get('support'))} / "
            f"R {money(s['resistance'])}{_kt(_sr.get('resistance'))})")
    sz = s.get("sell_zone")
    st = s.get("sell_trigger")
    if sz and st is not None:
        ext = " (extension zone)" if sz.get("extension") else ""
        line += f" · Sell area {money(sz['low'])}–{money(sz['high'])}{ext} · exit trigger: close below {money(st)}"
    fund = s.get("fundamentals") or {}
    lean = fund.get("lean")
    note = fund.get("note")
    if note:
        if lean == "conflict" or "FUNDAMENTALS CONFLICT" in s.get("rationale", ""):
            line += f" · Fundamentals: {note}"
        else:
            line += f" · Fundamentals: {lean}"
    if s.get("earnings_next"):
        line += f" · 📅 Earnings {earn_date(s['earnings_next'])} (in {s['earnings_in_days']}d)"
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
lines.append(f"[Full TA report](sandbox://workspace/stocks/ta_reports/{d['run_date']}.md)")

# 7. Closing line
lines.append("Calls are a bias read from trend/momentum alignment (weekly ×3, daily ×2, 4H ×1) blended with fundamentals as context — not guarantees.")

msg = "\n".join(lines)
print(msg)
open("/home/hatch/workspace/stocks/ta_message_2026-11-30.md", "w").write(msg + "\n")
