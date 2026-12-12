#!/usr/bin/env python3
"""Render the chat TA card for one ticker.

    python3 ta_chat_card.py TICKER

Reads ta_lookup_<TICKER>.json (written by `ta_watchlist.py --ticker
TICKER`) and writes ta_chat_<TICKER>.html — an HTML fragment mirroring
the dashboard TA popup's stock block (same lines, same order, same
highlight chips and colors) so a ticker John names in chat returns the
lookup card AND this TA block, visually consistent with the popup.

Cleanup round 2 (John, 2026-11-28): a highlight chip that a rendered
warning line already states is dropped from the strip (divergence chip
for a timeframe a divergence warning covers; the weekly MACD-flip chip
when a regime warning renders), and the Sell area · exit pair renders
dimmed one font step smaller when the stock is neither in its sell
zone nor within half an ATR of its exit trigger.

Display cleanup (John, 2026-12-03): the strip also drops the KDJ /
RSI overbought chip when the sell-area line cites that reading;
light-vol candle / chart-pattern chips are not rendered at all;
structure flips show one chip (highest timeframe) and candles +
chart patterns share one pattern chip (timeframe, then recency,
then strip order); the "🔁 Changed:" line skips trader-flag
set/cleared entries (the trader chip shows the flag); a
location-only sell tag renders no sell-area line.

Layout redesign (John, 2026-11-28, from his approved mockup; the
4px left accent border it originally included was removed the same
day at his direction — it duplicated the call pill): the levels
render as an aligned 2-column label/value grid
(Support | Resistance, Put wall | Call wall, Sell area | Exit
below) under a hairline; and warnings, turnaround, buy/sell area
lines and the fundamentals line form one annotation group at the
block bottom below a second hairline.

Options walls row (John, 2026-11-28): the put and call walls
render as a row of that same levels grid — Put wall in the left
cell under Support, Call wall in the right cell under Resistance —
instead of the standalone Options line, so each wall aligns under
the chart level it corresponds to. The thin-chain note moves into
the put wall cell. The walls row sits directly below the
Support/Resistance row (John, 2026-11-28), above Sell area |
Exit below.

Price alignment (John, 2026-11-28): every levels cell gives its
label a fixed width (--lvw, sized to the longest label), so the
price values start at the same horizontal offset down each column
and can be scanned vertically. The tinted sell/exit cells
(in-zone / trigger-danger) carry 8px of cell padding, so their
label width shrinks by that 8px to keep the price offset
identical; a value that opens with the soft-yellow highlight
span (near S/R, extreme-OI strike) pulls that span 4px left so
its digits, not just its box, start on the shared offset too.

MACD-flip chips render for weekly and daily only (John,
2026-11-28): the standalone 4H flip chip is never rendered — a
4H histogram flip is too noisy to stand alone. The 4H flip stays
in the data and still counts as a turnaround sign.

Colors are the canonical card palette from popup_card1_spec.md
(soft yellow #fdf0a6, green #166534 / #dcfce7, red #991b1b / #fee2e2,
warm amber #b45309, muted #5c6d7d), theme-aware through CSS variables
with a dark block mirroring the dashboard's dark palette. Fonts match
the popup: 14.5px header, 13.5px fundamentals, 13px detail. Popup
cleanup (John, 2026-11-28): no rationale line, no FVG lines, no
"(mixed)" structure label, levels as one two-line group, and the
fundamentals note trimmed to verdict + strongest item.

Day-over-day changes (John, 2026-11-28): when the lookup JSON
carries `changes` (major changes vs the previous edition, computed
by ta_watchlist.py), a soft-yellow "🔁 Changed: ..." line opens the
annotation group.

Market context chips (John, 2026-11-28): an "RS ±N% vs SPY" pill
when the stock's 20-day relative strength vs SPY reaches the
config chip bar, and a soft-yellow "📅 Earnings <date>" chip when
the next earnings date is inside the proximity window. The regime
line itself lives in the popup/report/cron message, not the card.

Fundamentals verdict color (John, 2026-11-29): only the verdict
word of the fundamentals line is color-coded — "confirm" wears a
green pill, "conflict" a soft-yellow highlight, and a sharp
conflict (hl.fund_conflict / fundamentals.sharp_conflict) a red
pill that takes precedence over the lean word. "mixed", "lean
positive" and "lean negative" stay plain. The rest of the line is
unchanged, including the amber remainder sharp conflicts already
painted via .tac-fund-conflict.

Alignment counter + macro notes (John, 2026-11-30; build Thu
2026-12-03): "▲ n · ▼ m" renders next to the call pill (tooltip
lists the counted families and their timeframes, from
align_detail), and the stock's macro_notes render as one muted
line at the end of the annotation group. Both read from the
lookup JSON's align_* / macro_notes fields, so a record from
before the counter renders neither.

Monthly trend + CMF + Fib (John, 2026-12-02; spec §§23–25):
"Monthly ↑ Up / ↓ Down / → Mixed" and the "CMF D +0.12 · W −0.03"
segment (daily value green when accumulating, red when
distributing, muted when neutral; "· accumulating" / "· distributing"
appended on the exact quiet-accumulation/distribution tells)
ride on the biases line, mirroring the popup/report. A confluent Fib 61.8% level tags the level cell it
reinforces in the levels grid; a near-but-not-confluent level (or
one confluent only with an FVG edge, which has no popup cell)
gets one small line under the grid. Nothing renders when no level
is near or confluent.
"""
import html
import json
import math
import os
import re
import sys

import warning_grouping

BASE = os.path.dirname(os.path.abspath(__file__))

# Display cap for the level-touch count (John, 2026-11-28), shared
# with ta_watchlist.wall_touch_segments via ta_config.json: the
# "level touched N×" segment shows N only up to the cap; above it the
# count is dropped and only "closed through before" remains when the
# level has closed through (nothing when it hasn't).
try:
    with open(os.path.join(BASE, "ta_config.json")) as _f:
        _CFG = json.load(_f)
    WALL_TOUCH_DISPLAY_CAP = _CFG.get("wall_touch_display_cap", 5)
    WALL_BREAK_VOL_MIN = _CFG.get("wall_break_vol_min", 1.5)
    WALL_IMBALANCE_MIN = _CFG.get("wall_imbalance_min", 4.0)
    RS_CHIP_PCT = _CFG.get("rs_chip_pct", 15)
except Exception:
    WALL_TOUCH_DISPLAY_CAP = 5
    WALL_BREAK_VOL_MIN = 1.5
    WALL_IMBALANCE_MIN = 4.0
    RS_CHIP_PCT = 15

CSS = """
.tacard{
  --ink:#131a20; --muted:#5c6d7d; --line:#dde3e8; --surface:#ffffff;
  --up-bg:#dcfce7; --up-ink:#166534;
  --red:#991b1b; --red-bg:#fee2e2; --red-line:#fca5a5;
  --pe-bg:#fdf0a6; --ps-amber:#b45309;
  --teal:#0f766e; --teal-bg:#e6f4f1;
  --score-top-bg:#166534; --score-top-ink:#ffffff;
  --lvw:74px;
  background:var(--surface); color:var(--ink);
  border:1px solid var(--line);
  border-radius:14px;
  padding:12px 14px 11px; font-variant-numeric:tabular-nums;
  font-family:inherit; max-width:640px;
}
html[data-theme="dark"] .tacard{
  --ink:#e8eef3; --muted:#9db0bf; --line:#2a3744; --surface:#161e26;
  --up-bg:#143527; --up-ink:#7ee2a8;
  --red:#fca5a5; --red-bg:#3f1d1d; --red-line:#991b1b;
  --pe-bg:#6b5410; --ps-amber:#fbbf24;
  --teal:#5eead4; --teal-bg:#12302c;
}
.tac-head{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap;font-size:14.5px}
.tac-name{font-size:13px;color:var(--muted);margin-top:1px}
.tac-ticker{font-weight:800}
.tac-call{font-weight:700;white-space:nowrap}
.tac-call-up{color:var(--up-ink)}
.tac-call-down{color:var(--red)}
.tac-call-side{color:var(--muted)}
.tac-call-pill-up{background:var(--score-top-bg);color:var(--score-top-ink);border-radius:999px;padding:2px 9px}
.tac-call-pill-down{background:#991b1b;color:#ffffff;border-radius:999px;padding:2px 9px}
.tac-trader-buy{background:var(--up-bg);color:var(--up-ink);border-radius:999px;padding:2px 9px;font-weight:700;white-space:nowrap}
.tac-trader-sell{background:var(--red-bg);color:var(--red);border-radius:999px;padding:2px 9px;font-weight:700;white-space:nowrap}
.tac-align{font-weight:700;color:var(--muted);white-space:nowrap}
.tac-detail{font-size:13px;color:var(--muted);line-height:1.5;margin-top:2px;overflow-wrap:break-word}
.tac-hl-strip{display:flex;flex-wrap:wrap;gap:5px 12px;align-items:center}
.tac-hl-pill{display:inline-block;border-radius:999px;padding:0 6px;line-height:1.45;font-weight:700;white-space:nowrap}
.tac-hl-os{background:var(--up-bg);color:var(--up-ink)}
.tac-hl-ob{background:var(--red-bg);color:var(--red)}
.tac-bias-up{color:var(--up-ink)}
.tac-bias-down{color:var(--red)}
.tac-bias-flip{font-weight:700}
.tac-vol-hi{background:var(--pe-bg);border-radius:4px;padding:0 4px;color:var(--ink)}
.tac-vol-bold{font-weight:700;color:var(--ink)}
.tac-atr-amber{color:var(--ps-amber);font-weight:700}
.tac-wall-vnear{color:var(--ps-amber);font-weight:700}
.tac-virgin{color:var(--teal);font-weight:700}
.tac-fvg-near{font-weight:700;background:var(--pe-bg);color:var(--ink);border-radius:4px;padding:0 4px}
.tac-sell-danger{background:var(--red-bg);color:var(--red);border-radius:6px;padding:3px 8px;font-weight:600}
.tac-sell-zone{background:var(--up-bg);color:var(--up-ink);border-radius:6px;padding:3px 8px;font-weight:600}
.tac-sell-quiet{font-size:12px;opacity:.72}
.tac-levels{display:grid;grid-template-columns:1fr 1fr;column-gap:20px;row-gap:3px;border-top:1px solid var(--line);margin-top:7px;padding-top:7px;font-size:13px;line-height:1.5}
.tac-lv{display:flex;align-items:baseline;gap:8px;min-width:0}
.tac-lv-label{color:var(--muted);white-space:nowrap;flex:0 0 var(--lvw)}
.tac-lv-val{text-align:left;overflow-wrap:break-word}
.tac-lv.tac-sell-danger .tac-lv-label,.tac-lv.tac-sell-zone .tac-lv-label{flex-basis:calc(var(--lvw) - 8px)}
.tac-lv-val>.tac-fvg-near:first-child{margin-left:-4px}
.tac-annotations{border-top:1px solid var(--line);margin-top:7px}
.tac-area{font-size:13.5px;line-height:1.5;font-weight:600;border-radius:8px;padding:8px 10px;margin-top:6px;overflow-wrap:break-word}
.tac-area-buy{color:var(--up-ink);background:var(--up-bg);border:1px solid var(--up-ink)}
.tac-area-sell{color:var(--red);background:var(--red-bg);border:1px solid var(--red-line)}
@media (max-width:480px){.tac-levels{grid-template-columns:1fr}}
.tac-warning{font-size:13.5px;line-height:1.5;font-weight:600;color:var(--red);background:var(--red-bg);border:1px solid var(--red-line);border-radius:8px;padding:8px 10px;margin-top:6px;overflow-wrap:break-word}
.tac-changed{font-size:13.5px;line-height:1.5;font-weight:600;color:var(--ink);background:var(--pe-bg);border:1px solid var(--line);border-radius:8px;padding:8px 10px;margin-top:6px;overflow-wrap:break-word}
.tac-turnaround{font-size:13.5px;line-height:1.5;font-weight:600;color:var(--teal);background:var(--teal-bg);border:1px solid var(--teal);border-radius:8px;padding:8px 10px;margin-top:6px;overflow-wrap:break-word}
.tac-squeeze{font-size:13.5px;line-height:1.5;font-weight:600;color:var(--up-ink);background:var(--up-bg);border:1px solid var(--up-ink);border-radius:8px;padding:8px 10px;margin-top:6px;overflow-wrap:break-word}
.tac-fund{font-size:13.5px;line-height:1.5;margin-top:3px;overflow-wrap:break-word}
.tac-macro{font-size:13.5px;line-height:1.5;margin-top:3px;color:var(--muted);overflow-wrap:break-word}
.tac-fund-label{color:var(--muted)}
.tac-fund-conflict{color:var(--ps-amber)}
.tac-fund-v-confirm{background:var(--up-bg);color:var(--up-ink);border-radius:999px;padding:0 6px;font-weight:700}
.tac-fund-v-conflict{background:var(--pe-bg);color:var(--ink);border-radius:4px;padding:0 4px;font-weight:700}
.tac-fund-v-sharp{background:var(--red-bg);color:var(--red);border-radius:999px;padding:0 6px;font-weight:700}
.tac-fib-tag{font-size:11px;color:var(--ink);background:var(--pe-bg);border:1px solid var(--line);border-radius:999px;padding:0 5px;font-weight:700;white-space:nowrap}
.tac-fib-line{grid-column:1/-1;font-size:12px;color:var(--muted)}
.tac-wallbreak-line{grid-column:1/-1;font-size:12px;color:var(--ink)}
.tac-wallbreak-y{color:#b45309}
.tac-imb-b{font-weight:700;color:#b45309}
.tac-wallexpiry{color:#5c6d7d}
.tac-tier2{display:block;font-size:11.5px;color:#5c6d7d;margin-top:1px;font-weight:400}
.tac-detail-sub{font-size:12px}
.tac-lifecycle{color:#5c6d7d}
.tac-fib-hl{background:var(--pe-bg);color:var(--ink);border-radius:4px;padding:0 4px}
.tac-monthly-contra{background:var(--pe-bg);color:var(--ink);border-radius:4px;padding:0 4px}
.tac-nodata{font-size:13.5px;color:var(--muted)}
"""

TFS = [("weekly", "Weekly", "W"), ("daily", "Daily", "D"), ("4h", "4H", "4H")]
CANDLE_LABEL = {"bullish_engulfing": "Bullish engulfing",
                "bearish_engulfing": "Bearish engulfing",
                "hammer": "Hammer", "shooting_star": "Shooting star"}
CHART_LABEL = {"double_bottom": "Double bottom", "double_top": "Double top",
               "range_break_up": "Range breakout up",
               "range_break_down": "Range breakdown down"}
CHART_UP = {"double_bottom", "range_break_up"}

T_RSI = "RSI under 30 is oversold, over 70 is overbought — momentum is stretched."
T_KDJ = ("KDJ J outside 0–100 is out of its normal range — momentum is "
         "stretched and prone to snap back.")
T_VOL = ("Daily volume vs its 20-day average. 1.5× or more = strong "
         "participation; 2× or more = exceptional.")
T_ATR = ("The daily range is in the top 10% of this stock's own past year — "
         "it is moving unusually violently for itself, so moves travel "
         "further and hit levels faster.")
T_BAND = ("The close is outside the Bollinger band — a genuine break, not "
          "just proximity to it.")
T_MACD = ("The MACD histogram just changed sign — the earliest momentum "
          "turning signal.")
T_STRUCT = ("The swing highs and lows just changed character — higher highs "
            "and higher lows is bullish structure, lower highs and lower "
            "lows is bearish.")
T_BOS = ("Break of structure: price closed through the most recent "
         "swing high/low. BOS = with the prior structure (trend "
         "continuation); structure change (CHoCH) = against it, the "
         "first sign the trend may be turning. Annotation only.")
T_CANDLE = ("A candlestick reversal pattern on the latest completed bar, "
            "at a meaningful place in the trend.")
T_CHART = ("A chart pattern from the swing points: double bottom/top, or "
           "a close breaking a 20-bar range.")
T_GAP = ("The bar opened beyond the prior bar's range and the gap held — "
         "a urgency signal in that direction.")
T_ALIGN = "All three timeframes — weekly, daily and 4H — agree on the direction."
T_SR_NEAR = ("Price is within half an ATR of this level — close enough "
             "that the level is in play now.")
T_SELL_DANGER = ("Price is within half an ATR of the exit trigger — one bad day "
                 "from invalidating the setup.")
T_SELL_ZONE = ("Price is inside the weekly sell area — the pre-defined "
               "zone to consider trimming into strength.")
T_WARN = ("Downside warning: aligned downtrend, breaking support, or "
          "weakening weekly momentum, escalated by fundamentals flags.")
T_DIV = ("Price and RSI disagree at the swing points: price made a "
         "higher high but RSI made a lower high (or the mirror at "
         "lows). Momentum is not confirming the move — an early "
         "reversal warning.")
T_TOP = ("Top warning: the stock has run far above its trend — heavily "
         "extended above its daily EMA50, overbought on RSI and KDJ "
         "together, or a volume climax — the conditions under which "
         "up-moves reverse hardest.")
T_REGIME = ("The weekly MACD histogram just flipped down. The weekly "
            "timeframe sets the regime, so a flip against the call is "
            "an early trend-change warning.")
T_OPTS = ("Options positioning from open interest (expiries "
          "within the next 30 days): the put wall is the strike "
          "below with the most put open interest (acts as support), "
          "the call wall the strike above with the most call open "
          "interest (acts as resistance). A highlighted strike "
          "holds 5% or more of the whole chain's open interest — "
          "concentrated positioning, where hedging flow is "
          "strongest. The 'exp' suffix names the expiry holding "
          "the largest share of the wall's open interest — the "
          "wall's shelf life. The parenthesized segment after "
          "the expiry shows the other side's open interest at "
          "the strike and the multiple between the two sides; "
          "it is highlighted when the multiple reaches 4× or "
          "more — a massive imbalance. "
          "The '% away' suffix appears when "
          "price is within 3% of a wall; in bold amber when within "
          "half an ATR — the wall is in play now. Open interest is "
          "the prior session's positioning.")
T_RS = ("Relative strength: this stock's 20-trading-day return minus "
        "the S&P 500's. Strongly positive = it is leading the market; "
        "strongly negative = it is lagging badly. It also feeds the "
        "daily bias.")
T_EARN = ("Earnings report inside the next week. A print can swamp "
          "the technical setup in either direction — size and stops "
          "should assume a gap is possible.")
T_TURN = ("A downtrend stock showing 2 or more early bottoming signs "
          "(KDJ, MACD, RSI or %B turns). An early-warning layer, not a "
          "buy call. Quality setup = fundamentals support it; bounce "
          "risk = trap or high-debt flags argue against it.")
T_AREA = ("Buy area: price is at a floor (support or an unfilled "
          "bullish Fair Value Gap) with early turn signals and no "
          "trap flag — or a quality-graded turnaround. Sell area: "
          "price is in its weekly sell zone, or at resistance with "
          "stretched/rolling momentum. Location tags, not orders — "
          "the call above still governs direction.")
T_CALL = ("The call is a weighted vote of the three timeframe "
          "biases — weekly ×3, daily ×2, short timeframe ×1. If "
          "neither side clears the cutoff the call is Conflict "
          "(timeframes disagree, no edge). "
          "Fundamentals never change the call; they only confirm "
          "or conflict with it.")
T_BIAS = ("Each timeframe's bias scores its trend (price and "
          "EMA20 vs EMA50, EMA50 slope), momentum (RSI zones, "
          "MACD), Bollinger %B and price action (swing structure, "
          "patterns, gaps), plus daily-only volume, relative "
          "strength and the 200-day average. Past the cutoff it "
          "reads Bullish or Bearish, else Neutral.")
T_MONTHLY = ("Primary trend from completed monthly bars only: "
             "Up when the monthly close is above EMA50 and "
             "EMA20 is above EMA50, Down mirrored, else Mixed. "
             "Annotation only — it never changes the call.")
T_CMF = ("Chaikin Money Flow (20 bars): each bar's volume "
         "weighted by where the close sits in its range, summed "
         "over 20 bars. Positive = money flowing in "
         "(accumulation), negative = flowing out (distribution). "
         "Green above +0.05, red below −0.05; a pill at "
         "|CMF| ≥ 0.25 marks extreme flow. 'Accumulating' = "
         "daily CMF positive while the 20-day price return is "
         "flat or down — quiet buying before price moves.")
T_TURN_CONF = ("Confirmed turnaround: the stock was already on "
               "the watch in the prior edition, at least one "
               "bottoming sign progressed, and the latest close "
               "held at or above the prior edition's support.")


def esc(x):
    return html.escape(str(x), quote=True)


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) \
        and math.isfinite(v)


def money(v):
    return f"${v:,.2f}"


def rnd_hl(v):
    """Whole-number rounding, halves to even — the popup's rndHl."""
    f = math.floor(v)
    d = v - f
    if d > 0.5:
        return f + 1
    if d < 0.5:
        return f
    return f if abs(f) % 2 == 0 else f + 1


def chip(cls, text, title=None):
    t = f' title="{esc(title)}"' if title else ""
    c = f' class="{cls}"' if cls else ""
    return f"<span{c}{t}>{esc(text)}</span>"


_ALIGN_LABELS = {"momentum_turn": "Momentum turn", "rsi_state": "RSI state",
                 "price_action": "Price action", "band": "Band behavior",
                 "tf_align": "Timeframe alignment",
                 "divergence": "Divergence"}


def align_title(s):
    """Tooltip text for the ▲n · ▼m chip (same wording as the
    popup — ta_spec §27): the counted families and their
    timeframes, plus breadth. None when the record carries no
    counter fields (an edition from before the counter)."""
    det = s.get("align_detail") or {}
    if not det:
        return None
    parts = []
    for side, sym in (("up", "▲"), ("down", "▼")):
        fams = [(fam, det[fam][side]) for fam in det
                if det[fam].get(side)]
        if not fams:
            continue
        segs = [f"{_ALIGN_LABELS.get(fam, fam)} ({', '.join(tfs)})"
                for fam, tfs in fams]
        parts.append(f"{sym} {len(fams)}: " + "; ".join(segs))
    if not parts:
        return None
    txt = " · ".join(parts)
    bu, bd = s.get("align_breadth_up"), s.get("align_breadth_down")
    broad = []
    if bu:
        broad.append(f"{bu} up famil{'y' if bu == 1 else 'ies'} on 2+ timeframes")
    if bd:
        broad.append(f"{bd} down famil{'y' if bd == 1 else 'ies'} on 2+ timeframes")
    if broad:
        txt += " · Broad: " + "; ".join(broad)
    return txt


def render(s):
    tk = s.get("ticker", "")
    # The short timeframe's label is data-driven: CN A-share records
    # carry tf_short "2H" (2-hour bars — one A-share session; John,
    # 2026-11-30), all others "4H". Shadow the module constants so
    # every label/tooltip below follows the record.
    _slbl = s.get("tf_short") or (
        "2H" if tk.upper().endswith((".SS", ".SZ")) else "4H")
    TFS = [("weekly", "Weekly", "W"), ("daily", "Daily", "D"),
           ("4h", _slbl, _slbl)]
    T_ALIGN = (f"All three timeframes — weekly, daily and {_slbl} — "
               "agree on the direction.")
    if not s.get("ok"):
        reason = s.get("reason") or "insufficient history"
        if reason == "insufficient history":
            line = (f"{tk} — no TA yet: the analysis needs more price "
                    f"history than this stock has.")
        else:
            line = f"{tk} — TA unavailable: {reason}"
        return (f"<style>{CSS}</style>\n"
                f'<div class="tacard"><div class="tac-nodata">'
                f'{esc(line)}</div></div>')

    hl = s.get("hl") if isinstance(s.get("hl"), dict) else None
    out = ['<div class="tacard">']

    # ---- header: ticker + price + call (solid pill when aligned)
    head = [f'<span class="tac-ticker">{esc(tk)}</span>']
    if is_num(s.get("price")):
        head.append(f"<span>{money(s['price'])}</span>")
    call = s.get("call")
    if call:
        cls = {"Up": "tac-call tac-call-up", "Down": "tac-call tac-call-down"}.get(
            call, "tac-call tac-call-side")
        title = T_CALL
        if hl and hl.get("aligned") == "up":
            cls += " tac-call-pill-up"
            title = T_ALIGN
        elif hl and hl.get("aligned") == "down":
            cls += " tac-call-pill-down"
            title = T_ALIGN
        arrow = {"Up": "↑", "Down": "↓"}.get(call, "→")
        t = f' title="{esc(title)}"' if title else ""
        _lbl = "Conflict" if call == "Sideways" else call
        head.append(f'<span class="{cls}"{t}>{arrow} {esc(_lbl)}</span>')
    # Trader flag (John, 2026-12-01; spec §22): a setup-gated
    # BUY / BUY · LT / SELL chip beside the call pill, native
    # tooltip = trader_note. Absent when the record carries no flag.
    _tf = s.get("trader_flag")
    if _tf in ("buy", "sell"):
        _lbl = "BUY · LT" if (_tf == "buy" and s.get("trader_lt")) \
            else _tf.upper()
        _tcls = "tac-trader-buy" if _tf == "buy" else "tac-trader-sell"
        _tip = s.get("trader_note")
        _tt = f' title="{esc(_tip)}"' if _tip else ""
        head.append(f'<span class="{_tcls}"{_tt}>{esc(_lbl)}</span>')
    # Alignment counter (John, 2026-11-30): "▲ n · ▼ m" next to
    # the call, tooltip listing the counted families and their
    # timeframes. Renders only when the record carries the
    # counter fields.
    au, ad = s.get("align_up"), s.get("align_down")
    if isinstance(au, int) and isinstance(ad, int):
        atip = align_title(s)
        t = f' title="{esc(atip)}"' if atip else ""
        head.append(f'<span class="tac-align"{t}>▲ {au} · ▼ {ad}</span>')
    out.append(f'<div class="tac-head">{" ".join(head)}</div>')
    # CN name line (John, 2026-12-04): the stock name under the
    # code. Only CN records carry name_cn, so US cards are
    # byte-identical.
    if s.get("name_cn"):
        _nm = esc(s["name_cn"])
        if s.get("name"):
            _nm += f" · {esc(s['name'])}"
        out.append(f'<div class="tac-name">{_nm}</div>')

    # ---- biases line (structure labels appended, as in the report)
    b = s.get("biases") or {}
    struct = s.get("structure") or {}
    if any(b.get(tf) for tf, _, _ in TFS):
        parts = []
        for tf, lbl, _short in TFS:
            if not b.get(tf):
                continue
            wcls = None
            bb = (hl or {}).get("band_break", {}).get(tf)
            if bb == "up":
                wcls = "tac-bias-up"
            elif bb == "down":
                wcls = "tac-bias-down"
            if hl and (hl.get("macd_flip") or {}).get(tf):
                wcls = (wcls + " " if wcls else "") + "tac-bias-flip"
            word = f'<span class="{wcls}">{esc(b[tf])}</span>' if wcls \
                else esc(b[tf])
            seg = f"{lbl} {word}"
            # Structure suffix only when directional — "(mixed)" is
            # hidden entirely (John, 2026-11-28).
            if struct.get(tf) in ("HH/HL", "LH/LL"):
                seg += f" ({esc(struct[tf])})"
            parts.append(seg)
        # §§23 + 25 (John, 2026-12-02): the monthly segment and the
        # money-flow segment are annotation layers, not timeframe
        # biases — since the 2026-12-05 tidiness pass they render
        # on their own quieter line under the biases line (the
        # popup mirrors this). Absent when null. The CMF daily
        # value wears the state color (green accumulating, red
        # distributing, muted neutral); the weekly value stays
        # muted.
        ann_parts = []
        if s.get("bearish_fade"):
            _rsiw = s.get("rsi_w")
            ann_parts.append(
                "Bearish faded (weekly RSI "
                + (f"{_rsiw:.0f} " if is_num(_rsiw) else "")
                + "< 35, vote neutralized)")
        _mc = s.get("monthly_conviction")
        if _mc == "high":
            ann_parts.append(
                "Monthly trend supports Down — high conviction context")
        elif _mc == "against":
            ann_parts.append(
                "Down against monthly uptrend — lower conviction")
        _mt = s.get("monthly_trend")
        if _mt:
            _marrow = {"up": "↑ Up", "down": "↓ Down",
                       "mixed": "→ Mixed"}[_mt]
            # Yellow when the monthly primary trend contradicts
            # the call (John, 2026-12-03): Up call in a monthly
            # downtrend, or a Down call in a monthly uptrend.
            # Mixed never contradicts; a Sideways call has no
            # direction to contradict.
            _contra = (call == "Up" and _mt == "down") or \
                      (call == "Down" and _mt == "up")
            _mcls = ' class="tac-monthly-contra"' if _contra else ""
            ann_parts.append(f'<span{_mcls} title="{esc(T_MONTHLY)}">'
                             f"Monthly {_marrow}</span>")
        _cmf_bits = []
        if is_num(s.get("cmf_daily")):
            _cd = s["cmf_daily"]
            if abs(_cd) >= 0.25:
                # Extreme flow (|CMF| >= 0.25, John 2026-12-03):
                # the value wears a pill — green accumulating,
                # red distributing — on either timeframe.
                _cd_txt = (f'<span class="tac-hl-pill '
                           f'{"tac-hl-os" if _cd > 0 else "tac-hl-ob"}">'
                           f'{_cd:+.2f}</span>')
            else:
                _ccls = {"acc": "tac-bias-up",
                         "dist": "tac-bias-down"}.get(s.get("cmf_state"))
                _cd_txt = (f'<span class="{_ccls}">{_cd:+.2f}</span>'
                           if _ccls else f"{_cd:+.2f}")
            _cmf_bits.append(f"D {_cd_txt}")
        if is_num(s.get("cmf_weekly")):
            _cw = s["cmf_weekly"]
            if abs(_cw) >= 0.25:
                _cw_txt = (f'<span class="tac-hl-pill '
                           f'{"tac-hl-os" if _cw > 0 else "tac-hl-ob"}">'
                           f'{_cw:+.2f}</span>')
            else:
                _cw_txt = f"{_cw:+.2f}"
            _cmf_bits.append(f"W {_cw_txt}")
        if _cmf_bits:
            _cseg = "CMF " + " · ".join(_cmf_bits)
            if s.get("cmf_accumulating"):
                _cseg += " · accumulating"
            if s.get("cmf_distributing"):
                _cseg += " · distributing"
            ann_parts.append(f'<span title="{esc(T_CMF)}">{_cseg}</span>')
        out.append(f'<div class="tac-detail" title="{esc(T_BIAS)}">'
                   f'{" · ".join(parts)}</div>')
        if ann_parts:
            out.append(f'<div class="tac-detail tac-detail-sub">'
                       f'{" · ".join(ann_parts)}</div>')

    # ---- warnings are resolved before the highlights strip:
    # cleanup round 2 (John, 2026-11-28) — a chip that a rendered
    # warning line already states is dropped from the strip below.
    # Divergence warnings name their timeframes in the why text
    # ("Bearish RSI divergence (W)", "(D)" or "(W+D)"); only an
    # actually-rendered warning suppresses a chip — a divergence
    # whose warning was spent-gated away keeps its chip.
    warn_list = s.get("warnings")
    if not isinstance(warn_list, list) or not warn_list:
        w0 = s.get("warning")
        warn_list = [w0] if isinstance(w0, dict) and w0 else []
    div_warn_tfs = set()
    has_regime_warn = False
    for w in warn_list:
        if not isinstance(w, dict):
            continue
        if w.get("kind") == "regime":
            has_regime_warn = True
        elif w.get("kind") == "divergence":
            m = re.search(r"\(([WD](?:\+[WD])*)\)", str(w.get("why") or ""))
            if m:
                for lbl in m.group(1).split("+"):
                    div_warn_tfs.add({"W": "weekly", "D": "daily"}[lbl])

    # ---- sell-area suppression (cleanup, John 2026-12-03): the
    # same dedupe as the warning rule above, extended to the
    # trimmed sell-area line — when that line cites "KDJ stretched
    # (J … W/D)" or "RSI overbought (… W/D)", the matching
    # J-extreme / RSI-overbought chip in the strip below is
    # dropped; the area line carries the reading on its own.
    _sell_txt = "; ".join(
        str(x) for x in ((s.get("area") or {}).get("sell_reasons") or []))
    _lbl2tf = {"W": "weekly", "D": "daily"}
    supp_kdj_ob = {_lbl2tf[m.group(1)] for m in
                   re.finditer(r"KDJ stretched \(J \d+ ([WD])\)", _sell_txt)}
    supp_rsi_ob = {_lbl2tf[m.group(1)] for m in
                   re.finditer(r"RSI overbought \(\d+ ([WD])\)", _sell_txt)}

    # ---- highlights strip (popup order; nothing renders when empty)
    if hl:
        chips = []
        rsi_of = {"weekly": s.get("rsi_w"), "daily": s.get("rsi_d"),
                  "4h": s.get("rsi_4h")}
        if hl.get("rsi_extreme"):
            for tf, _lbl, short in TFS:
                x = hl["rsi_extreme"].get(tf)
                v = rsi_of.get(tf)
                # Sell-area line already cites this overbought
                # reading — chip dropped (cleanup 2026-12-03).
                if x == "ob" and tf in supp_rsi_ob:
                    continue
                if x in ("os", "ob") and is_num(v):
                    chips.append(chip(
                        "tac-hl-pill " + ("tac-hl-os" if x == "os" else "tac-hl-ob"),
                        f"RSI {short} {rnd_hl(v)} · "
                        f"{'oversold' if x == 'os' else 'overbought'}", T_RSI))
        kdj = s.get("kdj") if isinstance(s.get("kdj"), dict) else None
        if hl.get("j_extreme") and kdj:
            for tf, _lbl, short in TFS[:2]:
                x = hl["j_extreme"].get(tf)
                kv = kdj.get(tf) or {}
                # Sell-area line already cites this stretched J —
                # chip dropped (cleanup 2026-12-03).
                if x == "ob" and tf in supp_kdj_ob:
                    continue
                if x in ("os", "ob") and is_num(kv.get("j")):
                    chips.append(chip(
                        "tac-hl-pill " + ("tac-hl-os" if x == "os" else "tac-hl-ob"),
                        f"KDJ {short} J {rnd_hl(kv['j'])} · "
                        f"{'oversold' if x == 'os' else 'overbought'}", T_KDJ))
        if is_num(hl.get("vol_tier")) and hl["vol_tier"] >= 1 \
                and is_num(s.get("vol_ratio")):
            chips.append(chip(
                "tac-vol-hi" if hl["vol_tier"] == 2 else "tac-vol-bold",
                f"Vol {s['vol_ratio']:.1f}×", T_VOL))
        # Tidiness pass (John, 2026-12-05): context chips — the
        # ATR extreme and the band-break notes — render as plain
        # muted text in the strip; pills are reserved for scored
        # extremes (patterns, divergence, RS, RSI/KDJ).
        if hl.get("atr_extreme") and is_num(s.get("atr_pct")):
            chips.append(chip(None,
                              f"ATR {s['atr_pct']:.1f}% · top decile", T_ATR))
        if hl.get("band_break"):
            for tf, _lbl, short in TFS:
                x = hl["band_break"].get(tf)
                if x in ("up", "down"):
                    chips.append(chip(
                        None,
                        ("Closed above upper band (" if x == "up"
                         else "Closed below lower band (") + short + ")",
                        T_BAND))
        if hl.get("macd_flip"):
            ms = s.get("macd_sign") if isinstance(s.get("macd_sign"), dict) else None
            if ms:
                # Weekly + daily only: the standalone 4H flip chip
                # is never rendered (John, 2026-11-28 — a 4H
                # histogram flip is too noisy to stand alone; the
                # flip itself stays in the data and still counts
                # as a turnaround sign).
                for tf, _lbl, short in TFS[:2]:
                    # The weekly flip chip is dropped when a regime
                    # warning line renders — it states the same flip
                    # (cleanup round 2). Daily chip unaffected.
                    if tf == "weekly" and has_regime_warn:
                        continue
                    if hl["macd_flip"].get(tf) and ms.get(tf) in (1, -1):
                        chips.append(chip(
                            "tac-bias-flip",
                            f"MACD flipped {'up' if ms[tf] > 0 else 'down'} "
                            f"({short})", T_MACD))
        if hl.get("structure_flip") and struct:
            # One structure chip per block (cleanup, John
            # 2026-12-03): the highest timeframe's flip wins
            # (W > D > short TF); TFS is already in that order.
            for tf, _lbl, short in TFS:
                st = struct.get(tf)
                if hl["structure_flip"].get(tf) and st in ("HH/HL", "LH/LL"):
                    chips.append(chip(
                        "tac-hl-pill " + ("tac-hl-os" if st == "HH/HL" else "tac-hl-ob"),
                        f"Structure flipped {'up' if st == 'HH/HL' else 'down'} "
                        f"({short})", T_STRUCT))
                    break
        # Fresh break of structure (John, 2026-12-11): one chip
        # per timeframe with a fresh (<=5 bars) event; annotation
        # only. Wording mirrors ta_watchlist.bos_text.
        if hl.get("bos"):
            for tf, _lbl, short in TFS[:2]:
                ev = hl["bos"].get(tf)
                if not ev or not ev.get("fresh"):
                    continue
                kind = {"bos": "BOS", "choch": "structure change",
                        "break": "structure break"}.get(
                            ev.get("kind"), "BOS")
                ago = ev.get("bars_ago") or 0
                when = ("latest bar" if ago == 0 else
                        f"{ago} bar{'s' if ago != 1 else ''} ago")
                chips.append(chip(
                    "tac-hl-pill " + ("tac-hl-os" if ev.get("dir") == "up"
                                      else "tac-hl-ob"),
                    f"{_lbl} {kind} {ev.get('dir')} through "
                    f"${ev.get('level'):,.2f} · {when}", T_BOS))
        # Pattern family (cleanup, John 2026-12-03): candlesticks
        # and chart patterns are ONE display family — at most one
        # pattern chip renders. Candidates rank by timeframe
        # (W > D), then by recency (a pattern completing on the
        # latest bar — every candle, and a fresh chart break —
        # beats an older non-fresh chart pattern), then by the
        # strip's existing order (candles before chart patterns).
        # Light-vol detections (scored False) never render at all:
        # a pattern that didn't count doesn't display.
        _pat = []
        _tf_rank = {tf: i for i, (tf, _l, _s) in enumerate(TFS)}
        if hl.get("candle_pattern"):
            for tf, _lbl, short in TFS[:2]:
                cp = hl["candle_pattern"].get(tf)
                if not cp or cp.get("kind") not in CANDLE_LABEL:
                    continue
                if cp.get("scored") is False:
                    continue  # light vol — display-only, hidden
                txt = f"{CANDLE_LABEL[cp['kind']]} ({short})"
                cls = None
                if (cp.get("dir") or 0) > 0:
                    cls = "tac-hl-pill tac-hl-os"
                elif (cp.get("dir") or 0) < 0:
                    cls = "tac-hl-pill tac-hl-ob"
                _pat.append((_tf_rank[tf], 0, len(_pat),
                             chip(cls, txt, T_CANDLE)))
        if hl.get("chart_pattern"):
            for tf, _lbl, short in TFS[:2]:
                pp = hl["chart_pattern"].get(tf)
                if not pp or pp.get("kind") not in CHART_LABEL:
                    continue
                # Volume gate (2026-11-29): a fresh break that did
                # not score on light volume is display-only — now
                # hidden entirely (cleanup 2026-12-03).
                if pp.get("fresh_break") and pp.get("scored") is False:
                    continue
                txt = f"{CHART_LABEL[pp['kind']]} ({short})"
                cls = "tac-hl-pill " + (
                    "tac-hl-os" if pp["kind"] in CHART_UP else "tac-hl-ob")
                _pat.append((_tf_rank[tf], 0 if pp.get("fresh_break") else 1,
                             len(_pat), chip(cls, txt, T_CHART)))
        if _pat:
            chips.append(min(_pat)[3])
        if hl.get("gap"):
            for tf, _lbl, short in TFS[:2]:
                gp = hl["gap"].get(tf)
                if not gp:
                    continue
                gdir = gp.get("dir")
                if gdir not in ("up", "down"):
                    continue
                txt = (f"Gap {gdir} · {'held' if gp.get('held') else 'filled'} "
                       f"({short})")
                # Volume gate (2026-11-29): a held gap that did not
                # score on light volume — suffix, no pill (mirrors
                # the candle treatment).
                light = bool(gp.get("held")) and gp.get("scored") is False
                if light:
                    txt += " · light vol"
                cls = ("tac-hl-pill " + ("tac-hl-os" if gdir == "up" else "tac-hl-ob")
                       ) if (gp.get("held") and not light) else None
                chips.append(chip(cls, txt, T_GAP))
        if hl.get("divergence"):
            for tf, _lbl, short in TFS[:2]:
                dv = hl["divergence"].get(tf)
                # A bearish chip is dropped for any timeframe a
                # rendered divergence warning covers (cleanup
                # round 2); bullish chips never have a warning line.
                if dv == "bearish" and tf in div_warn_tfs:
                    continue
                if dv == "bearish":
                    chips.append(chip("tac-hl-pill tac-hl-ob",
                                      f"Bearish divergence ({short})", T_DIV))
                elif dv == "bullish":
                    chips.append(chip("tac-hl-pill tac-hl-os",
                                      f"Bullish divergence ({short})", T_DIV))
        # Relative strength chip — only at extremes (|RS| >= the
        # config chip bar); the RS value itself is in the data for
        # every stock (John, 2026-11-28).
        if is_num(s.get("rs20")) and abs(s["rs20"]) >= RS_CHIP_PCT:
            chips.append(chip(
                "tac-hl-pill " + ("tac-hl-os" if s["rs20"] > 0 else "tac-hl-ob"),
                f"RS {s['rs20']:+.0f}% vs SPY", T_RS))
        # Earnings proximity chip (annotation only — never scores).
        if s.get("earnings_next"):
            try:
                from datetime import date as _date
                _ed = _date.fromisoformat(str(s["earnings_next"]))
                _etxt = (f"📅 Earnings {_ed.strftime('%a %b ')}"
                         f"{_ed.day}")
            except Exception:
                _etxt = f"📅 Earnings {s['earnings_next']}"
            chips.append(chip("tac-vol-hi", _etxt, T_EARN))
        if chips:
            out.append(f'<div class="tac-detail tac-hl-strip">'
                       f'{"".join(chips)}</div>')

    # ---- options walls: the put/call walls render as the second
    # row of the levels grid below (John, 2026-11-28) — Put wall
    # in the left cell under Support, Call wall in the right cell
    # under Resistance — replacing the old standalone Options line,
    # so each wall aligns under the chart level it corresponds to.
    # Each wall value is its strike figure, followed by the OI
    # count in parentheses (plain). The strike figure wears the
    # soft-yellow highlight when its OI is extreme — 5% or more of
    # the whole chain's open interest (oi_extreme, John 2026-11-28;
    # the highlight used to fire on confluence, which now only
    # appears in the tooltip). When price is within 3% of a wall
    # (near), a " · N% away" suffix follows the parentheses —
    # plain normally, bold warm amber when very_near (within half
    # an ATR). A thin chain is noted in muted text at the end of
    # the put wall cell (the call wall cell when there is no put
    # wall). Max pain is computed and stored in the data but no
    # longer displayed (John, 2026-11-28).
    def _wall_suffix(w):
        if not w.get("near") or not is_num(w.get("dist_pct")):
            return ""
        suf = f"{w['dist_pct']:.0f}% away"
        if w.get("very_near"):
            return f' · <span class="tac-wall-vnear">{suf}</span>'
        return f" · {suf}"

    # Touch callouts (John, 2026-11-28): the same wording the report
    # uses (ta_watchlist.wall_touch_segments) — "virgin level" in teal
    # when the strike was never touched in the 3-month window, else
    # "level touched N×" with the closed-through wording, plus
    # "wall touched M× since <date>" from the forward ledger. The
    # count is capped at WALL_TOUCH_DISPLAY_CAP (John, 2026-11-28):
    # above the cap the count segment is dropped and only
    # "closed through before" remains when the level closed through
    # (nothing when it hasn't). When the forward ledger recorded
    # this strike's break on a daily vol_ratio at or above
    # WALL_BREAK_VOL_MIN, the closed-through segment also gains an
    # "(on N.N× vol)" suffix (2026-11-29, mirroring the report).
    # Plain spans, no new pill; the tooltip text is unchanged.
    def _wall_touch_suffix(w, plain_virgin=False):
        segs = []
        _bv = w.get("broke_vol_ratio")
        _vol_suf = (f" (on {_bv:.1f}× vol)"
                    if is_num(_bv) and _bv >= WALL_BREAK_VOL_MIN
                    else "")
        if w.get("virgin"):
            # One highlight per tier (tidiness, John 2026-12-05):
            # when the imbalance segment is lit, "virgin level"
            # renders plain instead of bold teal.
            segs.append("virgin level" if plain_virgin else
                        '<span class="tac-virgin">virgin level</span>')
        elif is_num(w.get("level_touches")) and w["level_touches"]:
            if w["level_touches"] <= WALL_TOUCH_DISPLAY_CAP:
                t = f"level touched {w['level_touches']:.0f}×"
                if w.get("level_broke") \
                        and (w.get("level_broke_days") or 0) <= 1:
                    t += " (closed through once)" + _vol_suf
                segs.append(esc(t))
                if w.get("level_broke") \
                        and (w.get("level_broke_days") or 0) > 1:
                    segs.append("closed through before" + _vol_suf)
            elif w.get("level_broke"):
                segs.append("closed through before" + _vol_suf)
        if is_num(w.get("wall_touches")) and w["wall_touches"] >= 1 \
                and w.get("wall_since"):
            segs.append(esc(f"wall touched {w['wall_touches']:.0f}× "
                            f"since {w['wall_since']}"))
        return "".join(f" · {s}" for s in segs)

    def _exp_label(iso):
        try:
            from datetime import date as _date
            _d = _date.fromisoformat(str(iso)[:10])
            return f"{_d.strftime('%b')} {_d.day}"
        except Exception:
            return None

    def _wall_ratio_segment(w, side):
        # Mirror of ta_watchlist.wall_ratio_segment (John,
        # 2026-12-05): the other side's OI at the strike and the
        # multiple between the two sides, always shown; the
        # second return marks a massive imbalance (>= the bar in
        # either direction) for the yellow highlight.
        oi, opp = w.get("oi"), w.get("opp_oi")
        if not is_num(oi) or not is_num(opp) or oi <= 0:
            return "", False
        _opp = "calls" if side == "put" else "puts"
        if opp <= 0:
            return f" (no {_opp})", True
        _r = oi / opp
        _high = _r >= WALL_IMBALANCE_MIN \
            or (1.0 / _r) >= WALL_IMBALANCE_MIN
        return f" ({_r:.1f}× · {_opp} ({opp:,.0f}))", _high

    def _wall_val(w, side=None):
        # Two-tier wall cell (tidiness, John 2026-12-05): tier 1
        # is the level itself — strike (extreme-OI pill unchanged)
        # + OI; the annotations (exp suffix, imbalance segment,
        # % away, touch callouts) compose exactly as before but
        # render on a smaller muted second line. The popup
        # mirrors this split.
        fig = money(w["strike"])
        if w.get("oi_extreme"):
            fig = f'<span class="tac-fvg-near">{fig}</span>'
        bit = fig
        if is_num(w.get("oi")):
            bit += f" ({w['oi']:,.0f})"
        ann = ""
        if w.get("top_expiry"):
            _el = _exp_label(w["top_expiry"])
            if _el:
                ann += f" · exp {_el}"
        _high = False
        if side:
            _seg, _high = _wall_ratio_segment(w, side)
            if _seg:
                _seg = esc(_seg.strip())
                ann += (f' · <span class="tac-imb-b">{_seg}</span>'
                        if _high else f" · {_seg}")
        ann += _wall_suffix(w)
        ann += _wall_touch_suffix(w, plain_virgin=_high)
        if ann.startswith(" · "):
            ann = ann[3:]
        if ann:
            bit += f'<span class="tac-tier2">{ann}</span>'
        return bit

    # Recent wall breaks (John, 2026-12-05): the same wording the
    # report uses (ta_watchlist.wall_break_text), mirrored here —
    # rendered as full-width lines directly below the wall row of
    # the levels grid.
    def _wall_break_text(br):
        side = "Put" if br.get("side") == "put" else "Call"
        t = f"{side} wall {money(br['strike'])}"
        if is_num(br.get("broke_oi")):
            t += f" ({br['broke_oi']:,.0f})"
        t += " broke through"
        bd = br.get("broke_date")
        if bd:
            try:
                from datetime import date as _date
                _d = _date.fromisoformat(str(bd)[:10])
                t += f" {_d.strftime('%a %b')} {_d.day}"
            except Exception:
                pass
        _bv = br.get("broke_vol_ratio")
        if is_num(_bv) and _bv >= WALL_BREAK_VOL_MIN:
            t += f" · on {_bv:.1f}× vol"
        # Massive imbalance only (John, 2026-12-05), mirroring
        # ta_watchlist.wall_break_text: ratio + the other side's
        # exact OI, only at/above the imbalance bar.
        _bo, _bp = br.get("broke_oi"), br.get("broke_opp_oi")
        _imb = False
        if is_num(_bo) and is_num(_bp) and _bo > 0:
            _opp = "calls" if br.get("side") == "put" else "puts"
            if _bp <= 0:
                t += f" · one-sided (no {_opp})"
                _imb = True
            elif _bo / _bp >= WALL_IMBALANCE_MIN:
                t += (f" · one-sided ({_bo / _bp:.1f}× · "
                      f"{_opp} ({_bp:,.0f}))")
                _imb = True
            elif _bp / _bo >= WALL_IMBALANCE_MIN:
                t += (f" · outweighed ({_bp / _bo:.1f}× · "
                      f"{_opp} ({_bp:,.0f}))")
                _imb = True
        return t, _imb

    def _wall_expiry_text(e):
        # Mirror of ta_watchlist.wall_expiry_text (John,
        # 2026-12-05): a massive-imbalance wall whose dominant
        # expiry passed unbroken.
        side = "Put" if e.get("side") == "put" else "Call"
        t = f"{side} wall {money(e['strike'])}"
        if is_num(e.get("expired_oi")):
            t += f" ({e['expired_oi']:,.0f})"
        t += " expired unbroken"
        ed = e.get("expired_date")
        if ed:
            try:
                from datetime import date as _date
                _d = _date.fromisoformat(str(ed)[:10])
                t += f" {_d.strftime('%a %b')} {_d.day}"
            except Exception:
                pass
        _eo, _ep = e.get("expired_oi"), e.get("expired_opp_oi")
        if is_num(_eo) and is_num(_ep) and _eo > 0:
            _opp = "calls" if e.get("side") == "put" else "puts"
            if _ep <= 0:
                t += f" · (no {_opp})"
            else:
                t += (f" · ({_eo / _ep:.1f}× · "
                      f"{_opp} ({_ep:,.0f}))")
        return t

    opts = s.get("options") if isinstance(s.get("options"), dict) else None
    put_val = call_val = None
    otip = None
    if opts:
        pw = opts.get("put_wall") or {}
        if is_num(pw.get("strike")):
            put_val = _wall_val(pw, "put")
        cw = opts.get("call_wall") or {}
        if is_num(cw.get("strike")):
            call_val = _wall_val(cw, "call")
        if put_val is not None or call_val is not None:
            if opts.get("thin"):
                note = (' · <span style="color:var(--muted)">'
                        'thin chain</span>')
                if put_val is not None:
                    put_val += note
                else:
                    call_val += note
            otip = T_OPTS
            conf = opts.get("confluence") or []
            if conf:
                otip += (" Also lines up with the chart: "
                         + "; ".join(str(c) for c in conf) + ".")
            # Recorded-break volume (2026-11-29): the raw value
            # lives in the tooltip even when it is below the
            # segment-suffix threshold.
            for _w, _lbl in ((pw, "put"), (cw, "call")):
                if is_num(_w.get("broke_vol_ratio")):
                    otip += (f" The {_lbl} wall's recorded break was "
                             f"on {_w['broke_vol_ratio']:.1f}× volume.")
            # Dominant-expiry concentration (John, 2026-12-05):
            # the raw share lives in the tooltip.
            for _w, _lbl in ((pw, "put"), (cw, "call")):
                if _w.get("top_expiry") \
                        and is_num(_w.get("top_expiry_share")):
                    _el = _exp_label(_w["top_expiry"])
                    if _el:
                        otip += (f" The {_lbl} wall's open interest "
                                 f"is concentrated in the {_el} "
                                 f"expiry ({_w['top_expiry_share']:.0%}).")

    # ---- levels grid (layout redesign, John 2026-11-28): an
    # aligned 2-column grid of label/value pairs under a hairline —
    # row 1 Support | Resistance, row 2 Put wall | Call wall (the
    # options walls, computed above), row 3 Sell area | Exit below.
    # Every label takes the fixed --lvw width so the prices line
    # up down each column (John, 2026-11-28).
    # Near S/R values keep the soft-yellow proximity highlight; the
    # row-3 pair keeps the sell tints (green in-zone, red trigger
    # danger) or, when neither holds, the round-2 de-emphasis. The
    # FVG zone lines stay unrendered (display-only removal, John
    # 2026-11-28 — the engine still computes FVG for the report).
    srn = s.get("sr_near") or {}

    # ---- Fib 61.8% (§24, John 2026-12-02): a confluent level tags
    # the level cell it reinforces; a near-but-not-confluent level
    # — or one confluent only with an FVG edge, which has no cell
    # here (FVG lines stay unrendered) — gets one small line under
    # the grid. Nothing when no level is near or confluent.
    fib = s.get("fib") if isinstance(s.get("fib"), dict) else None
    fib_tags = {}
    fib_lines = []
    if fib and is_num(s.get("price")):
        for _tf, _lbl in (("weekly", "W"), ("daily", "D")):
            _e = fib.get(_tf)
            if not isinstance(_e, dict) or not is_num(_e.get("level")):
                continue
            _tag = f"Fib 61.8% ({_lbl})"
            _tip = (f"61.8% retracement of the recent {_tf} swing"
                    + (f" (${_e['swing_low']:,.2f}–${_e['swing_high']:,.2f})"
                       if is_num(_e.get("swing_low"))
                       and is_num(_e.get("swing_high")) else ""))
            if _e.get("confluent"):
                _cw = _e.get("confluent_with")
                _cell = {"support": "support", "resistance": "resistance",
                         "put wall": "put_wall", "call wall": "call_wall",
                         "sell zone": "sell_zone"}.get(_cw)
                if _cell:
                    # Tidiness (John, 2026-12-05): the tag is
                    # plain text now — it renders on the cell's
                    # muted tier-2 line (assembly below); the
                    # tooltip is unchanged.
                    fib_tags.setdefault(_cell, []).append(
                        f'<span title="'
                        f'{esc(_tip + " — lines up with " + str(_cw))}">'
                        f'{esc(_tag)}</span>')
                else:
                    fib_lines.append(
                        f"Fib 61.8% ({_lbl}) ${_e['level']:,.2f} — "
                        f"{_e['kind']}, confluent w/ {_cw or 'level'}")
            elif _e.get("near"):
                _dist = abs(_e["level"] - s["price"]) / s["price"] * 100.0
                fib_lines.append(
                    f"Fib 61.8% ({_lbl}) ${_e['level']:,.2f} — "
                    f"{_e['kind']}, {_dist:.1f}% away")

    def _lv(label, val_html, extra="", title=None):
        t = f' title="{esc(title)}"' if title else ""
        return (f'<div class="tac-lv{extra}"{t}>'
                f'<span class="tac-lv-label">{label}</span>'
                f'<span class="tac-lv-val">{val_html}</span></div>')

    def _sr_val(key):
        v = s.get(key)
        if not is_num(v):
            return None
        if srn.get(key):
            return (f'<span class="tac-fvg-near" '
                    f'title="{esc(T_SR_NEAR)}">{money(v)}</span>')
        return money(v)

    zone = s.get("sell_zone") if isinstance(s.get("sell_zone"), dict) else None
    sell_val = None
    if zone and is_num(zone.get("low")) and is_num(zone.get("high")):
        sell_val = f"{money(zone['low'])}–{money(zone['high'])}"
    exit_val = money(s["sell_trigger"]) if is_num(s.get("sell_trigger")) else None
    rowS_cls, rowS_title = " tac-sell-quiet", None
    if hl and hl.get("trigger_danger"):
        rowS_cls, rowS_title = " tac-sell-danger", T_SELL_DANGER
    elif hl and hl.get("in_sell_zone"):
        rowS_cls, rowS_title = " tac-sell-zone", T_SELL_ZONE

    cells = []
    sup_v, res_v = _sr_val("support"), _sr_val("resistance")
    if sup_v is not None and fib_tags.get("support"):
        sup_v += ('<span class="tac-tier2">'
                  + " · ".join(fib_tags["support"]) + '</span>')
    if res_v is not None and fib_tags.get("resistance"):
        res_v += ('<span class="tac-tier2">'
                  + " · ".join(fib_tags["resistance"]) + '</span>')
    if sup_v is not None or res_v is not None:
        cells.append(_lv("Support", sup_v or "") if sup_v is not None
                     else '<div class="tac-lv"></div>')
        cells.append(_lv("Resistance", res_v or "") if res_v is not None
                     else '<div class="tac-lv"></div>')
    if put_val is not None and fib_tags.get("put_wall"):
        put_val += ('<span class="tac-tier2">'
                    + " · ".join(fib_tags["put_wall"]) + '</span>')
    if call_val is not None and fib_tags.get("call_wall"):
        call_val += ('<span class="tac-tier2">'
                     + " · ".join(fib_tags["call_wall"]) + '</span>')
    if put_val is not None or call_val is not None:
        cells.append(_lv("Put wall", put_val, title=otip)
                     if put_val is not None
                     else '<div class="tac-lv"></div>')
        cells.append(_lv("Call wall", call_val, title=otip)
                     if call_val is not None
                     else '<div class="tac-lv"></div>')
    # Recent wall breaks: full-width lines directly below the
    # wall row (John, 2026-12-05). Style (unified lifecycle
    # lines, tidiness pass 2026-12-05): the line itself is muted
    # like the expiry and Fib lines; only a massive-imbalance
    # tag keeps the bold yellow font.
    if opts:
        for _br in opts.get("wall_breaks") or []:
            if isinstance(_br, dict) and is_num(_br.get("strike")):
                _bt, _imb = _wall_break_text(_br)
                if _imb:
                    _m = re.search(r" · (?:one-sided|outweighed) ",
                                   _bt)
                    if _m:
                        _html = (esc(_bt[:_m.start()])
                                 + ' · <span class="tac-imb-b">'
                                 + esc(_bt[_m.start() + 3:])
                                 + '</span>')
                    else:
                        _html = (f'<span class="tac-imb-b">'
                                 f'{esc(_bt)}</span>')
                else:
                    _html = esc(_bt)
                cells.append('<div class="tac-wallbreak-line">'
                             f'<span class="tac-lifecycle">'
                             f'{_html}</span></div>')
        # Recent wall expiries below the breaks (John, 2026-12-05):
        # plain muted text — a removal notice, not an event.
        for _e in opts.get("wall_expiries") or []:
            if isinstance(_e, dict) and is_num(_e.get("strike")):
                cells.append('<div class="tac-wallbreak-line">'
                             '<span class="tac-wallexpiry">'
                             + esc(_wall_expiry_text(_e))
                             + '</span></div>')
    if sell_val is not None and fib_tags.get("sell_zone"):
        sell_val += ('<span class="tac-tier2">'
                     + " · ".join(fib_tags["sell_zone"]) + '</span>')
    if sell_val is not None or exit_val is not None:
        cells.append(_lv("Sell area", sell_val or "", rowS_cls, rowS_title)
                     if sell_val is not None else '<div class="tac-lv"></div>')
        cells.append(_lv("Exit below", exit_val or "", rowS_cls, rowS_title)
                     if exit_val is not None else '<div class="tac-lv"></div>')
    for _fl in fib_lines:
        cells.append(f'<div class="tac-fib-line">'
                     f'<span class="tac-lifecycle">{esc(_fl)}</span></div>')
    # Squeeze coil (John, 2026-12-05): members of the weekly
    # squeeze scan get one muted lifecycle-style line under the
    # grid — the coil range the base is building in.
    if s.get("squeeze_coil"):
        _sc = s["squeeze_coil"]
        cells.append(
            f'<div class="tac-fib-line"><span class="tac-lifecycle">'
            f'Squeeze coil {money(_sc["coil_low"])}–'
            f'{money(_sc["coil_high"])} · {_sc["weeks"]}w in squeeze'
            f'</span></div>')
    if cells:
        out.append(f'<div class="tac-levels">{"".join(cells)}</div>')
    elif fib_lines:
        out.append('<div class="tac-detail">'
                   + "<br>".join(
                       f'<span class="tac-lifecycle">{esc(x)}</span>'
                       for x in fib_lines) + '</div>')


    # ---- annotation group (layout redesign, John 2026-11-28):
    # day-over-day major changes first (when the lookup carries
    # them), then warnings, turnaround, buy/sell area lines and the
    # fundamentals line form one grouped chunk at the block bottom,
    # below a hairline; the walls row above is part of the
    # levels grid.
    ann = []

    # ---- day-over-day major changes vs the previous edition
    # Trader-flag set/cleared entries are filtered out (cleanup,
    # John 2026-12-03): the trader chip beside the call pill
    # already shows the flag. The engine still records the
    # events; only this display skips them.
    chs = [c for c in (s.get("changes") or [])
           if not (str(c).startswith("Trader flag set:")
                   or str(c) == "Trader flag cleared")]
    if chs:
        ann.append(f'<div class="tac-changed">'
                   f'{esc("🔁 Changed: " + "; ".join(str(c) for c in chs))}'
                   f'</div>')

    # ---- regime conflict (2026-11-29, annotation only): the call
    # runs against a unanimous SPY/QQQ market regime.
    if s.get("regime_conflict") and call in ("Up", "Down"):
        opp = "Down" if call == "Up" else "Up"
        ann.append(f'<div class="tac-warning">'
                   f'{esc(f"⚠ {call} call against a {opp} market regime")}'
                   f'</div>')

    # ---- warnings: every kind renders in the same slot, labeled —
    # downside keeps its why + confirm note; top / regime /
    # divergence carry their own labels. Reasons render grouped by
    # family (John, 2026-12-10; warning_grouping.py), one grouped
    # line per family inside the warning box, kind label prefixed
    # to the first line. warn_list was resolved above, before the
    # highlights strip.
    for w in warn_list:
        if not isinstance(w, dict) or not w:
            continue
        kind = w.get("kind") or "downside"
        glines = warning_grouping.display_lines(w)
        if kind == "top":
            prefix, wtip = "⚠️ Top warning — ", T_TOP
        elif kind == "regime":
            prefix, wtip = "⚠️ Regime — ", T_REGIME
        elif kind == "divergence":
            prefix, wtip = "⚠️ Divergence — ", T_DIV
        else:
            prefix, wtip = "⚠️ ", T_WARN
            if not glines:
                glines = ["Downside warning"]
            wnote = str(w.get("confirm_note") or "")
            if wnote:
                glines = glines + [wnote]
        body = "<br>".join(
            esc((prefix if i == 0 else "") + ln)
            for i, ln in enumerate(glines))
        ann.append(f'<div class="tac-warning" title="{esc(wtip)}">'
                   f'{body}</div>')

    # ---- squeeze-up (the lookup payload has always carried the
    # stock's squeeze entry; the card renders it now so the
    # call-wall proximity note has its surface here, 2026-11-29 —
    # same wording as the report's 🚀 line)
    sq = s.get("squeeze")
    if isinstance(sq, dict) and sq:
        txt = "🚀 Squeeze-up — " + "; ".join(
            str(c) for c in (sq.get("conditions") or []))
        if sq.get("trigger_note"):
            txt += ". " + str(sq["trigger_note"])
        if sq.get("wall_note"):
            txt += str(sq["wall_note"])
        if sq.get("earn_suffix"):
            txt += str(sq["earn_suffix"])
        if sq.get("fund_note"):
            txt += f" Fundamentals: {sq['fund_note']}."
        ann.append(f'<div class="tac-squeeze">{esc(txt)}</div>')

    # ---- turnaround watch
    t = s.get("turnaround")
    if isinstance(t, dict) and t:
        signs = t.get("signs") or []
        txt = "🔄 Turnaround watch — " + ", ".join(str(x) for x in signs)
        if t.get("confirmed"):
            txt += f" · ✓ confirmed · day {t.get('days')}"
            if t.get("confirm_note"):
                txt += f" ({t['confirm_note']})"
        if t.get("quality"):
            txt += " · quality setup"
        if t.get("bounce_risk"):
            txt += " · bounce risk"
        if t.get("earn_suffix"):
            txt += str(t["earn_suffix"])
        _tt = T_TURN_CONF if t.get("confirmed") else T_TURN
        ann.append(f'<div class="tac-turnaround" title="{esc(_tt)}">'
                   f'{esc(txt)}</div>')

    # ---- buy / sell area tags (mirroring the popup lines)
    ar = s.get("area") if isinstance(s.get("area"), dict) else None
    if ar:
        _esuf = str(ar.get("earn_suffix") or "")
        if ar.get("buy"):
            reasons = "; ".join(str(x) for x in (ar.get("buy_reasons") or []))
            ann.append(f'<div class="tac-area tac-area-buy" '
                       f'title="{esc(T_AREA)}">'
                       f'{esc("🟢 Buy area — " + reasons + _esuf)}</div>')
        if ar.get("sell") and (ar.get("sell_reasons") or []):
            # Reasons-only line (cleanup, John 2026-12-03): a
            # location-only sell tag (empty reasons) renders no
            # line at all — the levels grid's Sell area cell
            # carries it.
            reasons = "; ".join(str(x) for x in (ar.get("sell_reasons") or []))
            ann.append(f'<div class="tac-area tac-area-sell" '
                       f'title="{esc(T_AREA)}">'
                       f'{esc("🔴 Sell area — " + reasons + _esuf)}</div>')

    # ---- fundamentals: verdict word + the single strongest item
    # only (the first item of the note's item list). The rationale
    # prose line is not rendered in the chat block at all, and the
    # full fundamentals note stays in the data/report (John,
    # 2026-11-28 popup cleanup).
    fa = s.get("fundamentals") if isinstance(s.get("fundamentals"), dict) else None
    fnote = (fa or {}).get("note")
    if fnote:
        verdict = (fa or {}).get("lean") or fnote.split(" — ", 1)[0]
        body = fnote.split(" — ", 1)[1] if " — " in fnote else fnote
        body = body.split(" (sharp conflict:")[0]
        first = body.split("; ")[0].strip()
        # Verdict-word color (John, 2026-11-29): a sharp conflict
        # wears a red pill (it takes precedence over the lean word),
        # "confirm" a green pill, "conflict" a soft-yellow
        # highlight; "mixed" / "lean positive" / "lean negative"
        # stay plain. Only the word is colored — the rest of the
        # line keeps its styling (including the amber remainder
        # .tac-fund-conflict paints on sharp conflicts).
        sharp = bool(hl and hl.get("fund_conflict")) or \
            bool((fa or {}).get("sharp_conflict"))
        if sharp:
            vcls = "tac-fund-v-sharp"
        elif verdict == "confirm":
            vcls = "tac-fund-v-confirm"
        elif verdict == "conflict":
            vcls = "tac-fund-v-conflict"
        else:
            vcls = ""
        vword = (f'<span class="{vcls}">{esc(verdict)}</span>' if vcls
                 else esc(verdict))
        short = f"{vword} — {esc(first)}" if first else vword
        span_cls = ' class="tac-fund-conflict"' if (hl and hl.get("fund_conflict")) else ""
        ann.append(f'<div class="tac-fund"><span class="tac-fund-label">'
                   f'Fundamentals: </span><span{span_cls}>{short}</span></div>')

    # ---- macro notes (John, 2026-11-30): the stock's
    # sensitivities that intersect an active macro state, as one
    # muted line at the end of the annotation group.
    mn = s.get("macro_notes") or []
    if mn:
        ann.append(f'<div class="tac-macro">'
                   f'{esc("Macro: " + "; ".join(str(x) for x in mn))}'
                   f'</div>')

    if ann:
        out.append(f'<div class="tac-annotations">{"".join(ann)}</div>')
    out.append("</div>")
    return f"<style>{CSS}</style>\n" + "\n".join(out)


def main(argv):
    if len(argv) != 2 or not argv[1].strip():
        print("usage: ta_chat_card.py TICKER", file=sys.stderr)
        return 2
    tk = argv[1].strip().upper()
    src = os.path.join(BASE, f"ta_lookup_{tk}.json")
    if not os.path.exists(src):
        print(f"error: {src} not found — run "
              f"`ta_watchlist.py --ticker {tk}` first", file=sys.stderr)
        return 1
    with open(src) as f:
        s = json.load(f)
    out_path = os.path.join(BASE, f"ta_chat_{tk}.html")
    with open(out_path, "w") as f:
        f.write(render(s))
    print(json.dumps({"ticker": tk, "ok": bool(s.get("ok")),
                      "file": out_path}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
