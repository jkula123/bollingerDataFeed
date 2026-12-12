#!/usr/bin/env python3
"""Bilingual rendering dictionary for the China TA edition (spec §28).

Every China TA surface (dashboard CN TA popup, CN chat TA card, CN daily
message, CN report) is bilingual in the China tier's convention:
English first, Chinese under/alongside — e.g. Up 上涨, Bullish 偏多,
BUY 买入. The stored CN edition data stays language-neutral (English,
like the US data); translation happens at render time through this
module.

Design: ONE left-to-right pass over the text with a single combined
regex. Rules are tried in priority order — numeric-template patterns
first, then exact phrases (longest first), then single-word rules —
and each match is replaced exactly once, so replacement text is never
re-scanned (no double translation). Numbers, tickers and dates are
never matched by any rule and pass through untouched. "$" is replaced
with "¥" up front: every $ in CN-rendered text is a ¥ price.

Covered sources (all read, not guessed): ta_watchlist.py —
build_rationale, timeframe_bias notes, build_highlights warning
why-parts, build_turnarounds signs, build_areas reasons,
build_trader_flags notes, align_tooltip_text, compute_major_changes
strings, macro_line, macro_notes_for, earnings_tag_suffix,
fib_display_bits, wall_touch_segments, kdj_seg, CANDLE/CHART_LABEL,
fund_assessment note items, the report builder in main();
ta_chat_card.py — render() labels, chips, tooltips; build_ta_message.py
headings and closing line. US-only strings that can never appear on a
CN surface (options walls, 13F) are still covered where cheap, so a
stray render is translated rather than leaked.

Public API:
  translate(text) -> str           bilingual rendering of one string
  translate_report_lines(lines)    translate a full English report
                                   line list (also $ -> ¥)
  scan_untranslated(text) -> list  English words/phrases left after
                                   translation (tickers, numbers,
                                   dates and known technical terms
                                   are exempt)
"""
import re

_CALL = {"Up": "Up 上涨", "Down": "Down 下跌", "Sideways": "Conflict 冲突", "Conflict": "Conflict 冲突"}
_BIAS = {"Bullish": "Bullish 偏多", "Bearish": "Bearish 偏空",
         "Neutral": "Neutral 中性"}
_TF = {"Weekly": "Weekly 周线", "Daily": "Daily 日线", "2H": "2H", "4H": "4H"}
_RSI_ZONE = {"oversold": "oversold 超卖", "weak": "weak 偏弱",
             "firm": "firm 偏强", "mid-range": "mid-range 中性区间"}

# ---------------------------------------------------------------- patterns
# (regex, replacement string or match->str function). Tried first.
PATTERNS = [
    # Rationale: daily RSI zone
    (r"daily RSI (\d+) (oversold|weak|firm|mid-range)",
     lambda m: f"daily RSI 日线RSI {m.group(1)} {_RSI_ZONE[m.group(2)]}"),
    # Rationale: short-TF MACD direction
    (r"(2H|4H) MACD (positive and rising|negative and falling)",
     lambda m: (f"{m.group(1)} MACD "
                + ("positive and rising 走强" if "positive" in m.group(2)
                   else "negative and falling 走弱"))),
    # Rationale: fundamentals conflict appended to the rationale.
    # The captured reason is translated too (translate() is defined
    # below; the lambda only runs at translate time).
    (r"⚠ FUNDAMENTALS CONFLICT: (.+) against the TA call",
     lambda m: (f"⚠ FUNDAMENTALS CONFLICT 基本面冲突： "
                f"{translate(m.group(1))} "
                "against the TA call 与技术信号相悖")),
    # Turnaround signs
    (r"KDJ washed out, K crossed up \(([^)]+)\)",
     lambda m: f"KDJ washed out, K crossed up KDJ超卖后K线上穿 ({m.group(1)})"),
    (r"MACD flipped up \(([^)]+)\)",
     lambda m: f"MACD flipped up MACD翻转向上 ({m.group(1)})"),
    (r"%B back inside band \(([^)]+)\)",
     lambda m: f"%B back inside band %B回到带内 ({m.group(1)})"),
    (r"(2H|4H) bullish, daily still bearish",
     lambda m: f"{m.group(1)} bullish 偏多，daily still bearish 日线仍偏空"),
    # Turnaround confirmation notes
    (r"· ✓ confirmed · day (\d+)",
     lambda m: f"· ✓ confirmed 已确认 · day 第{m.group(1)}天"),
    (r"signs (\d+)→(\d+)",
     lambda m: f"signs 信号 {m.group(1)}→{m.group(2)}"),
    (r"daily bias (Bullish|Bearish|Neutral)→(Bullish|Bearish|Neutral)",
     lambda m: (f"daily bias 日线偏向 {_BIAS[m.group(1)]}"
                f"→{_BIAS[m.group(2)]}")),
    (r"call (Up|Down|Sideways)→(Up|Down|Sideways)",
     lambda m: f"call 信号 {_CALL[m.group(1)]}→{_CALL[m.group(2)]}"),
    # Major-changes strings
    (r"Call (Up|Down|Sideways) → (Up|Down|Sideways)",
     lambda m: f"Call 信号 {_CALL[m.group(1)]} → {_CALL[m.group(2)]}"),
    (r"(Weekly|Daily|2H|4H) bias (Bullish|Bearish|Neutral) → (Bullish|Bearish|Neutral)",
     lambda m: (f"{_TF[m.group(1)]} bias 偏向 {_BIAS[m.group(2)]}"
                f" → {_BIAS[m.group(3)]}")),
    (r"▲ alignments (\d+)→(\d+)",
     lambda m: f"▲ alignments ▲信号 {m.group(1)}→{m.group(2)}"),
    (r"▼ alignments (\d+)→(\d+)",
     lambda m: f"▼ alignments ▼信号 {m.group(1)}→{m.group(2)}"),
    # Area reasons
    (r"KDJ oversold \(J (\d+) ([WD])\)",
     lambda m: f"KDJ oversold KDJ超卖 (J {m.group(1)} {m.group(2)})"),
    (r"RSI oversold \((\d+) ([WD])\)",
     lambda m: f"RSI oversold RSI超卖 ({m.group(1)} {m.group(2)})"),
    (r"KDJ stretched \(J (\d+) ([WD])\)",
     lambda m: f"KDJ stretched KDJ超买 (J {m.group(1)} {m.group(2)})"),
    (r"RSI overbought \((\d+) ([WD])\)",
     lambda m: f"RSI overbought RSI超买 ({m.group(1)} {m.group(2)})"),
    # Warning why-parts
    (r"broke below swing support ¥([\d,\.]+)",
     lambda m: f"broke below swing support 跌破摆动支撑 ¥{m.group(1)}"),
    (r"broke below shelf support ¥([\d,\.]+)",
     lambda m: f"broke below shelf support 跌破平台支撑 ¥{m.group(1)}"),
    (r"weekly RSI fell through 50 \((\d+)\)",
     lambda m: f"weekly RSI fell through 50 周线RSI跌破50 ({m.group(1)})"),
    (r"high short interest \(([\d\.]+)% of float, ([\d\.]+)d to cover\)",
     lambda m: (f"high short interest 高卖空 ({m.group(1)}% of float "
                f"占流通盘， {m.group(2)}d to cover 需{m.group(2)}天回补）")),
    (r"volume-backed breakout above ¥([\d,\.]+) \(vol ([\d\.]+)x\)",
     lambda m: (f"volume-backed breakout above 放量突破 ¥{m.group(1)} "
                f"(vol 量比 {m.group(2)}x)")),
    (r"Trigger: a push through ¥([\d,\.]+) resistance",
     lambda m: f"Trigger: a push through 触发：突破 ¥{m.group(1)} resistance 阻力"),
    (r" · call wall ¥([\d,\.]+) within reach \((\d+)% away\)",
     lambda m: (f" · call wall 看涨墙 ¥{m.group(1)} within reach "
                f"触手可及 ({m.group(2)}% away 仅差{m.group(2)}%)")),
    (r"extended ([\d\.]+)× ATR above daily EMA50",
     lambda m: f"extended 高出日线EMA50 {m.group(1)}× ATR"),
    (r"volume climax ([\d\.]+)× on a down close \(rejection day\)",
     lambda m: (f"volume climax 放量见顶 {m.group(1)}× on a down close "
                "收跌日 (rejection day 拒绝日）")),
    (r"overbought cluster \(([^)]+)\)",
     lambda m: f"overbought cluster 超买聚集 ({m.group(1)})"),
    # Confirm-note sentence (still in pre-cleanup stored data; the
    # engine no longer emits it, but old editions may carry it)
    (r"A close below ¥([\d,\.]+) \(the exit trigger\) confirms further downside",
     lambda m: (f"A close below ¥{m.group(1)} (the exit trigger) "
                f"confirms further downside 跌破 ¥{m.group(1)}"
                "（退出触发价）确认进一步下行")),
    (r"Already below ¥([\d,\.]+) \(the exit trigger\)",
     lambda m: (f"Already below ¥{m.group(1)} (the exit trigger) "
                f"已跌破 ¥{m.group(1)}（退出触发价）")),
    # Fib display bits
    (r"Fib 61\.8% \((W|D)\) ≈ ([^,]+)",
     lambda m: (f"Fib 61.8% 斐波那契 ({m.group(1)}) ≈ "
                f"{_FIB_WITH.get(m.group(2).strip(), m.group(2).strip())}")),
    (r"Fib 61\.8% \((W|D)\) ¥([\d,\.]+) — (\w+), ([\d\.]+)% away",
     lambda m: (f"Fib 61.8% 斐波那契 ({m.group(1)}) ¥{m.group(2)} — "
                f"{_FIB_KIND.get(m.group(3), m.group(3))}, "
                f"{m.group(4)}% away 差{m.group(4)}%")),
    # Wall-touch segments (US-only data, covered for safety)
    (r"level touched (\d+)×",
     lambda m: f"level touched 该价位触及 {m.group(1)}×"),
    (r"wall touched (\d+)× since ([\d-]+)",
     lambda m: f"wall touched 触及墙面 {m.group(1)}× （自{m.group(2)}起）"),
    (r"on ([\d\.]+)× vol",
     lambda m: f"on 量比 {m.group(1)}×"),
    # RS chip / bias note (CN benchmark is 上证综指, not SPY)
    (r"RS ([+-]?\d+)% vs SPY",
     lambda m: f"RS 相对强度 {m.group(1)}% vs 上证综指"),
    # RS 3-month read (spec §29): decimal excess vs the CN benchmark
    # code, with RS-line direction
    (r"RS ([+-]?[\d\.]+)% vs 000001\.SS · (rising|falling)",
     lambda m: (f"RS 相对强度 {m.group(1)}% vs 上证综指 · "
                f"{m.group(2)} {'上升' if m.group(2) == 'rising' else '下降'}")),
    # Earnings suffixes
    (r"📅 earnings (\w+ \w+ \d+) \(in (\d+)d\)",
     lambda m: f"📅 earnings 财报 {m.group(1)} (in {m.group(2)}d {m.group(2)}天后）"),
    (r"📅 Earnings (\w+ \w+ \d+) \(in (\d+)d\)",
     lambda m: f"📅 Earnings 财报 {m.group(1)} (in {m.group(2)}d {m.group(2)}天后）"),
    (r"\(in (\d+)d\)",
     lambda m: f"(in {m.group(1)}d {m.group(1)}天后）"),
    # Message per-stock RSI marker
    (r"RSI (\d+) (OS|OB)",
     lambda m: f"RSI {m.group(1)} {m.group(2)}"
               + (" 超卖" if m.group(2) == "OS" else " 超买")),
    # Regime conflict line on the chat card
    (r"⚠ (Up|Down) call against a (Up|Down) market regime",
     lambda m: (f"⚠ {_CALL[m.group(1)]} call 信号与 "
                f"{_CALL[m.group(2)]} market regime 市场方向相悖")),
    # Fundamentals fair-value items
    (r"price (\d+)% below fair value",
     lambda m: f"price 价格低于公允价值 {m.group(1)}%"),
    (r"price (>?[\d]+)% above fair value",
     lambda m: f"price 价格高于公允价值 {m.group(1)}%"),
    # Generic "% away" suffix (walls, Fib)
    (r"([\d\.]+)% away",
     lambda m: f"{m.group(1)}% away 差{m.group(1)}%"),
]

# ---------------------------------------------------------------- phrases
# (English fragment, bilingual rendering). Tried after patterns,
# longest first. Tooltip strings appear HTML-escaped in the chat card
# (esc() turns ' into &#x27; and & into &amp;), so their keys use the
# escaped form; strings that also occur in plain text carry both forms.
PHRASES = [
    # ---- report structure
    ("# Watchlist TA — ", "# 中国自选股 TA China Watchlist TA — "),
    ("Call accuracy (last ", "Call accuracy 准确率 (last "),
    (" matured calls, each judged against its own ATR-scaled band): ",
     " 个已成熟信号，每个按自身ATR波动带评判）： "),
    ("**Market regime (daily trend): ",
     "**Market regime 市场状态 (daily trend 日线趋势）: "),
    ("Calls are a bias read from trend/momentum alignment across "
     "weekly (x3), daily (x2) and 4H (x1) timeframes — not guarantees.",
     "Calls are a bias read from trend/momentum alignment across "
     "weekly (x3), daily (x2) and 2H (x1) timeframes — not guarantees. "
     "信号是基于周线（×3）、日线（×2）和2H（×1）趋势/动量一致性的偏向解读，并非保证。"),
    ("◆ = out-of-the-ordinary reading (extreme RSI or KDJ J, a Bollinger "
     "band break, all three timeframes aligned, heavy daily volume, "
     "extreme ATR, a MACD histogram flip, an RSI divergence, a "
     "price-action pattern, gap or structure flip, price near the exit "
     "trigger or inside the sell zone, or a sharp fundamentals "
     "conflict). ◆ lines are bolded.",
     "◆ = out-of-the-ordinary reading 异常读数（RSI或KDJ J极端、布林带突破、三周期一致、放量、ATR极端、MACD翻转、RSI背离、价格行为形态、跳空或结构翻转、接近退出触发价或位于卖出区域、基本面严重冲突）。◆ lines are bolded ◆行加粗。"),
    ("## 🔁 Major changes vs ", "## 🔁 Major changes 主要变化 vs "),
    ("- No major changes.", "- No major changes. 无重大变化。"),
    ("## ⚠️ WARNINGS", "## ⚠️ WARNINGS 警告"),
    ("- None today.", "- None today. 今日无。"),
    ("## 🚀 SQUEEZE-UP OPPORTUNITIES",
     "## 🚀 SQUEEZE-UP OPPORTUNITIES 挤压向上机会"),
    ("## 🔄 Turnaround watch", "## 🔄 Turnaround watch 反转观察"),
    ("## 🎯 Buy / sell areas", "## 🎯 Buy / sell areas 买卖区域"),
    ("⚠️ Downside warning: ", "⚠️ Downside warning 下行警告： "),
    ("⚠️ Top warning: ", "⚠️ Top warning 顶部警告： "),
    ("⚠️ Regime: ", "⚠️ Regime 机制警告： "),
    ("⚠️ Divergence: ", "⚠️ Divergence 背离警告： "),
    ("— BUY: ", "— BUY 买入： "),
    ("— SELL: ", "— SELL 卖出： "),
    ("no usable history on Yahoo yet (too few bars)",
     "no usable history on Yahoo yet (too few bars) 雅虎暂无可用历史数据（K线太少）"),
    ("Trader flag: **BUY · LT**", "Trader flag 交易员标记： **BUY · LT 买入·长期**"),
    ("Trader flag: **BUY**", "Trader flag 交易员标记： **BUY 买入**"),
    ("Trader flag: **SELL**", "Trader flag 交易员标记： **SELL 卖出**"),
    ("- Fundamentals: ", "- Fundamentals 基本面： "),
    ("- Macro: ", "- Macro 宏观： "),
    ("- Biases: ", "- Biases 偏向： "),
    ("- RSI: weekly ", "- RSI: weekly 周线 "),
    (" · daily ", " · daily 日线 "),
    ("- Price action: ", "- Price action 价格行为： "),
    ("- Support ", "- Support 支撑 "),
    (" · Resistance ", " · Resistance 阻力 "),
    ("- Vol ", "- Vol 量比 "),
    (" (1y rank ", " (1y rank 一年百分位 "),
    ("Sell area ", "Sell area 卖出区域 "),
    ("(extension zone)", "(extension zone 延伸区域）"),
    ("exit trigger: close below ", "exit trigger 退出触发： close below 跌破 "),
    (" · exit trigger: close below ", " · exit trigger 退出触发： close below 跌破 "),
    # ---- message / report headings
    ("🔁 MAJOR CHANGES", "🔁 MAJOR CHANGES 主要变化"),
    ("🎯 TRADER FLAGS", "🎯 TRADER FLAGS 交易员标记"),
    ("⚠️ WARNINGS", "⚠️ WARNINGS 警告"),
    ("⚠️ Warnings: none", "⚠️ Warnings: none 无警告"),
    ("🚀 SQUEEZE-UP OPPORTUNITIES", "🚀 SQUEEZE-UP OPPORTUNITIES 挤压向上机会"),
    ("🚀 Squeeze-up opportunities: none", "🚀 Squeeze-up opportunities: none 无挤压向上机会"),
    ("🔄 TURNAROUND WATCH", "🔄 TURNAROUND WATCH 反转观察"),
    ("🔄 Turnaround watch: none", "🔄 Turnaround watch: none 无反转观察"),
    ("🎯 BUY / SELL AREAS", "🎯 BUY / SELL AREAS 买卖区域"),
    ("🎯 Buy / sell areas: none", "🎯 Buy / sell areas: none 无买卖区域"),
    ("no data yet (too few bars on Yahoo)",
     "no data yet (too few bars on Yahoo) 暂无数据（雅虎K线太少）"),
    (" — no data yet (too few bars on Yahoo)",
     " — no data yet (too few bars on Yahoo) 暂无数据（雅虎K线太少）"),
    # ---- rationale bits
    ("weekly uptrend intact", "weekly uptrend intact 周线上升趋势完好"),
    ("weekly downtrend", "weekly downtrend 周线下降趋势"),
    ("weekly no weekly trend", "weekly no weekly trend 周线无趋势"),
    ("daily MACD turning up", "daily MACD turning up 日线MACD转强"),
    ("daily MACD deteriorating", "daily MACD deteriorating 日线MACD恶化"),
    ("daily above upper Bollinger band (extended)",
     "daily above upper Bollinger band 日线高于布林上轨 (extended 超买延伸）"),
    ("daily below lower Bollinger band (stretched)",
     "daily below lower Bollinger band 日线低于布林下轨 (stretched 超卖拉伸）"),
    ("sitting on daily support", "sitting on daily support 位于日线支撑"),
    ("pressing daily resistance", "pressing daily resistance 压近日线阻力"),
    ("sitting on shelf support", "sitting on shelf support 位于平台支撑"),
    ("pressing shelf resistance", "pressing shelf resistance 压近平台阻力"),
    # ---- timeframe_bias notes
    ("above EMA50", "above EMA50 高于EMA50"),
    ("below EMA50", "below EMA50 低于EMA50"),
    ("EMA20>EMA50", "EMA20>EMA50 EMA20高于EMA50"),
    ("EMA20<EMA50", "EMA20<EMA50 EMA20低于EMA50"),
    ("EMA50 rising", "EMA50 rising EMA50上升"),
    ("EMA50 falling", "EMA50 falling EMA50下降"),
    ("MACD hist rising", "MACD hist rising MACD柱状图走高"),
    ("MACD hist falling", "MACD hist falling MACD柱状图走低"),
    ("KDJ K>D", "KDJ K>D KDJ K高于D"),
    ("KDJ K<D", "KDJ K<D KDJ K低于D"),
    ("above 200-day SMA", "above 200-day SMA 高于200日均线"),
    ("below 200-day SMA", "below 200-day SMA 低于200日均线"),
    ("confirms up-move", "confirms up-move 确认上涨"),
    ("confirms down-move", "confirms down-move 确认下跌"),
    ("on light volume — not scored", "on light volume — not scored 轻量，未计分"),
    ("gap up held", "gap up held 向上跳空未回补"),
    ("gap down held", "gap down held 向下跳空未回补"),
    ("gap up held on light volume — not scored",
     "gap up held on light volume — not scored 向上跳空未回补，轻量，未计分"),
    ("gap down held on light volume — not scored",
     "gap down held on light volume — not scored 向下跳空未回补，轻量，未计分"),
    # Squeeze coil line (John, 2026-12-05): the weekly squeeze
    # scan's coil range on TA surfaces.
    ("Squeeze coil", "Squeeze coil 挤压区间"),
    ("in squeeze", "in squeeze 挤压中"),
    # ---- warning why-parts
    # Grouped warning family labels (John, 2026-12-10;
    # warning_grouping.py) — bilingual like every CN TA surface.
    ("Trend down · ", "Trend down 趋势向下 · "),
    ("Structure down · ", "Structure down 结构向下 · "),
    ("Momentum down · ", "Momentum down 动量向下 · "),
    ("Momentum divergence · ", "Momentum divergence 动量背离 · "),
    ("Fundamental risk · ", "Fundamental risk 基本面风险 · "),
    ("Overbought · ", "Overbought 超买 · "),
    ("Extension · ", "Extension 过度延伸 · "),
    ("Volume · ", "Volume 成交量 · "),
    ("Regime · ", "Regime 机制 · "),
    ("Options · ", "Options 期权 · "),
    ("weekly bearish", "weekly bearish 周线偏空"),
    ("all three timeframes aligned down",
     "all three timeframes aligned down 三周期一致向下"),
    ("daily EMA50 rolling over", "daily EMA50 rolling over 日线EMA50掉头向下"),
    ("broad downtrend alignment", "broad downtrend alignment 整体下行一致"),
    ("Bollinger bandwidth squeeze (lowest quartile of the past year) "
     "with momentum turning up",
     "Bollinger bandwidth squeeze 布林带宽挤压（过去一年最低四分位） "
     "with momentum turning up 动量转强"),
    ("No clear swing resistance", "No clear swing resistance 无明确摆动阻力"),
    ("No clear resistance", "No clear resistance 无明确阻力"),
    ("Bearish RSI divergence (W) — price made a higher high but RSI "
     "didn't confirm",
     "Bearish RSI divergence 看跌RSI背离 (W) — price made a higher high "
     "but RSI didn't confirm 价格新高但RSI未确认"),
    ("Bearish RSI divergence (W) — price made a higher high but RSI "
     "didn&#x27;t confirm",
     "Bearish RSI divergence 看跌RSI背离 (W) — price made a higher high "
     "but RSI didn't confirm 价格新高但RSI未确认"),
    ("Bearish RSI divergence (D) — price made a higher high but RSI "
     "didn't confirm",
     "Bearish RSI divergence 看跌RSI背离 (D) — price made a higher high "
     "but RSI didn't confirm 价格新高但RSI未确认"),
    ("Bearish RSI divergence (D) — price made a higher high but RSI "
     "didn&#x27;t confirm",
     "Bearish RSI divergence 看跌RSI背离 (D) — price made a higher high "
     "but RSI didn't confirm 价格新高但RSI未确认"),
    ("Bearish RSI divergence (W, D) — price made a higher high but RSI "
     "didn't confirm",
     "Bearish RSI divergence 看跌RSI背离 (W, D) — price made a higher high "
     "but RSI didn't confirm 价格新高但RSI未确认"),
    ("Bearish RSI divergence (W, D) — price made a higher high but RSI "
     "didn&#x27;t confirm",
     "Bearish RSI divergence 看跌RSI背离 (W, D) — price made a higher high "
     "but RSI didn't confirm 价格新高但RSI未确认"),
    ("Weekly MACD just flipped down — regime ",
     "Weekly MACD just flipped down 周线MACD刚刚翻转向下 — regime 机制 "),
    # ---- turnaround signs
    ("RSI recovering from <35", "RSI recovering from <35 RSI从<35回升"),
    ("RSI recovering from &lt;35",
     "RSI recovering from &lt;35 RSI从<35回升"),
    (" · quality setup", " · quality setup 优质反转"),
    (" · bounce risk", " · bounce risk 反弹风险"),
    # ---- area reasons
    ("at unfilled bullish FVG", "at unfilled bullish FVG 未回补的看涨FVG"),
    ("turnaround signs", "turnaround signs 反转信号"),
    ("quality turnaround", "quality turnaround 优质反转"),
    ("daily MACD flipped down", "daily MACD flipped down 日线MACD翻转向下"),
    # ---- trader-flag notes
    ("BUY · LT — ", "BUY · LT 买入·长期 — "),
    ("BUY — ", "BUY 买入 — "),
    ("SELL — ", "SELL 卖出 — "),
    ("entry ", "entry 入场 "),
    ("exit above ", "exit above 上方触发 "),
    ("target ", "target 目标 "),
    ("RR ", "RR 盈亏比 "),
    (" · LT: target is a waypoint, not an exit",
     " · LT: target is a waypoint, not an exit 长期：目标只是路标，不是出场点"),
    (" · vs regime", " · vs regime 与大盘相悖"),
    # ---- fundamentals items
    ("💎 undervalued", "💎 undervalued 低估"),
    ("🎯 opportunity flag", "🎯 opportunity flag 机会标记"),
    ("P/E cheap vs own history/sector",
     "P/E cheap vs own history/sector 市盈率低于自身历史/行业"),
    ("✂️ buyback shrinking share count",
     "✂️ buyback shrinking share count 回购缩减股本"),
    ("🪤 TRAP flag", "🪤 TRAP flag 陷阱标记"),
    ("⚠️ high debt", "⚠️ high debt 高负债"),
    ("💸 burning cash", "💸 burning cash 烧钱"),
    ("💧 diluting shareholders", "💧 diluting shareholders 稀释股东权益"),
    ("P/E expensive vs own history/sector",
     "P/E expensive vs own history/sector 市盈率高于自身历史/行业"),
    ("no strong fundamental signals",
     "no strong fundamental signals 无强基本面信号"),
    ("insiders net bought", "insiders net bought 内部人净买入"),
    ("executives net bought", "executives net bought 高管净买入"),
    ("insiders net sold", "insiders net sold 内部人净卖出"),
    ("executives net sold", "executives net sold 高管净卖出"),
    ("13F net buying", "13F net buying 13F净买入"),
    ("13F net selling", "13F net selling 13F净卖出"),
    ("top-10 holders net buying",
     "top-10 holders net buying 前十大股东净买入"),
    ("top-10 holders net selling",
     "top-10 holders net selling 前十大股东净卖出"),
    ("(3mo)", "(3mo 3个月）"),
    (" (sharp conflict: ", " (sharp conflict 严重冲突： "),
    ("🎯 opportunity flag with fundamental buying support",
     "🎯 opportunity flag with fundamental buying support 机会标记且有基本面买入支撑"),
    # ---- macro line + notes
    ("Macro: ", "Macro 宏观： "),
    ("10Y ", "10Y 十年期 "),
    ("3M ", "3M 三月期 "),
    ("curve ", "curve 收益率曲线 "),
    ("DXY", "DXY 美元指数"),
    ("US VIX", "US VIX 美国恐慌指数"),
    ("VIX", "VIX 恐慌指数"),
    ("credit ", "credit 信用 "),
    ("WTI ", "WTI 原油 "),
    ("copper ", "copper 铜 "),
    ("EEM ", "EEM 新兴市场 "),
    ("FXI ", "FXI 中国大盘股 "),
    ("Rates headwind (10Y rising)",
     "Rates headwind 利率逆风 (10Y rising 十年期上升）"),
    ("Rates tailwind (10Y falling)",
     "Rates tailwind 利率顺风 (10Y falling 十年期下降）"),
    # ---- CN macro variant (2026-12-04): China 10Y + USD/CNY legs
    ("CN 10Y ", "CN 10Y 中国十年期国债 "),
    ("USD/CNY", "USD/CNY 美元兑人民币"),
    ("Rates headwind (China 10Y rising)",
     "Rates headwind 利率逆风 (China 10Y rising 中国十年期国债上升）"),
    ("Rates tailwind (China 10Y falling)",
     "Rates tailwind 利率顺风 (China 10Y falling 中国十年期国债下降）"),
    ("Oil rising (WTI up)", "Oil rising 油价上涨 (WTI up 原油走强）"),
    ("Oil falling (WTI down)", "Oil falling 油价下跌 (WTI down 原油走弱）"),
    ("Dollar headwind (DXY up)", "Dollar headwind 美元逆风 (DXY up 美元走强）"),
    ("Dollar tailwind (DXY down)", "Dollar tailwind 美元顺风 (DXY down 美元走弱）"),
    # ---- alignment counter
    ("Momentum turn", "Momentum turn 动量转折"),
    ("RSI state", "RSI state RSI状态"),
    ("Price action", "Price action 价格行为"),
    ("Band behavior", "Band behavior 带宽行为"),
    ("Timeframe alignment", "Timeframe alignment 周期一致"),
    ("Divergence", "Divergence 背离"),
    ("Broad: ", "Broad: 广度： "),
    (" on 2+ timeframes", " on 2+ timeframes 在2个以上周期"),
    ("up families", "up families 上涨信号族"),
    ("down families", "down families 下跌信号族"),
    ("up family", "up family 上涨信号族"),
    ("down family", "down family 下跌信号族"),
    # ---- major-changes strings
    ("Now aligned on all 3 timeframes",
     "Now aligned on all 3 timeframes 现三周期一致"),
    ("No longer aligned", "No longer aligned 不再一致"),
    ("New ⚠️ downside warning", "New ⚠️ downside warning 新增下行警告"),
    ("New ⚠️ top warning", "New ⚠️ top warning 新增顶部警告"),
    ("New ⚠️ regime warning", "New ⚠️ regime warning 新增机制警告"),
    ("New ⚠️ divergence warning", "New ⚠️ divergence warning 新增背离警告"),
    ("Downside warning cleared", "Downside warning cleared 下行警告解除"),
    ("Top warning cleared", "Top warning cleared 顶部警告解除"),
    ("Regime warning cleared", "Regime warning cleared 机制警告解除"),
    ("Divergence warning cleared", "Divergence warning cleared 背离警告解除"),
    ("Entered turnaround watch", "Entered turnaround watch 进入反转观察"),
    ("Left turnaround watch", "Left turnaround watch 离开反转观察"),
    ("Now in a 🟢 buy area", "Now in a 🟢 buy area 进入买入区域"),
    ("Buy area tag cleared", "Buy area tag cleared 买入区域标记解除"),
    ("Now in a 🔴 sell area", "Now in a 🔴 sell area 进入卖出区域"),
    ("Sell area tag cleared", "Sell area tag cleared 卖出区域标记解除"),
    ("Entered 🚀 squeeze-up list", "Entered 🚀 squeeze-up list 进入挤压向上名单"),
    ("Left 🚀 squeeze-up list", "Left 🚀 squeeze-up list 离开挤压向上名单"),
    ("Entered the weekly sell zone", "Entered the weekly sell zone 进入周线卖出区域"),
    ("Left the weekly sell zone", "Left the weekly sell zone 离开周线卖出区域"),
    ("Now within 0.5x ATR of the exit trigger",
     "Now within 0.5x ATR of the exit trigger 距退出触发价0.5倍ATR以内"),
    ("No longer near the exit trigger",
     "No longer near the exit trigger 不再接近退出触发价"),
    ("Trader flag set: BUY · LT", "Trader flag set: 交易员标记已设置： BUY · LT 买入·长期"),
    ("Trader flag set: BUY", "Trader flag set: 交易员标记已设置： BUY 买入"),
    ("Trader flag set: SELL", "Trader flag set: 交易员标记已设置： SELL 卖出"),
    ("Trader flag cleared", "Trader flag cleared 交易员标记已清除"),
    # ---- indices
    ("000001.SS", "上证综指 000001.SS"),
    ("399001.SZ", "深证成指 399001.SZ"),
    # ---- chat-card labels
    ("🔁 Changed: ", "🔁 Changed 变化： "),
    ("⚠️ Top warning — ", "⚠️ Top warning 顶部警告 — "),
    ("⚠️ Regime — ", "⚠️ Regime 机制警告 — "),
    ("⚠️ Divergence — ", "⚠️ Divergence 背离警告 — "),
    ("Downside warning", "Downside warning 下行警告"),
    ("🚀 Squeeze-up — ", "🚀 Squeeze-up 挤压向上 — "),
    ("🔄 Turnaround watch — ", "🔄 Turnaround watch 反转观察 — "),
    ("🟢 Buy area — ", "🟢 Buy area 买入区域 — "),
    ("🔴 Sell area — ", "🔴 Sell area 卖出区域 — "),
    ("Fundamentals: ", "Fundamentals 基本面： "),
    (" · ⚠ vs regime", " · ⚠ vs regime 与大盘相悖"),
    (" ⚠ near exit trigger", " ⚠ near exit trigger 接近退出触发价"),
    ("virgin level", "virgin level 未触及"),
    ("closed through once", "closed through once 曾收盘突破一次"),
    ("closed through before", "closed through before 此前曾收盘突破"),
    ("thin chain", "thin chain 链稀疏"),
    ("Bullish engulfing", "Bullish engulfing 看涨吞没"),
    ("Bearish engulfing", "Bearish engulfing 看跌吞没"),
    ("Hammer", "Hammer 锤子线"),
    ("Shooting star", "Shooting star 射击之星"),
    ("Double bottom", "Double bottom 双底"),
    ("Double top", "Double top 双顶"),
    ("Range breakout up", "Range breakout up 区间向上突破"),
    ("Range breakdown down", "Range breakdown down 区间向下突破"),
    (" · light vol", " · light vol 轻量"),
    (" · no break yet", " · no break yet 尚未突破"),
    ("Bearish divergence (", "Bearish divergence 看跌背离 ("),
    ("Bullish divergence (", "Bullish divergence 看涨背离 ("),
    (" · held (", " · held 未回补 ("),
    (" · filled (", " · filled 已回补 ("),
    (" · unfilled", " · unfilled 未回补"),
    (" · partial ", " · partial 部分回补 "),
    # ---- chat-card tooltips (HTML-escaped keys where the source
    # contains ' or &; the card renders them in title attributes)
    ("RSI under 30 is oversold, over 70 is overbought — momentum is stretched.",
     "RSI under 30 is oversold, over 70 is overbought — momentum is stretched. RSI低于30为超卖，高于70为超买——动量已拉伸。"),
    ("KDJ J outside 0–100 is out of its normal range — momentum is "
     "stretched and prone to snap back.",
     "KDJ J outside 0–100 is out of its normal range — momentum is "
     "stretched and prone to snap back. KDJ J超出0–100正常区间——动量已拉伸，容易回落。"),
    ("Daily volume vs its 20-day average. 1.5× or more = strong "
     "participation; 2× or more = exceptional.",
     "Daily volume vs its 20-day average. 1.5× or more = strong "
     "participation; 2× or more = exceptional. 日成交量相对20日均量。1.5倍以上为参与强劲；2倍以上为异常。"),
    ("The daily range is in the top 10% of this stock&#x27;s own past year — "
     "it is moving unusually violently for itself, so moves travel "
     "further and hit levels faster.",
     "The daily range is in the top 10% of this stock's own past year — "
     "it is moving unusually violently for itself, so moves travel "
     "further and hit levels faster. 日波动幅度处于该股过去一年最高的10%——波动异常剧烈，走势会走得更远、更快触及关键位。"),
    ("The close is outside the Bollinger band — a genuine break, not "
     "just proximity to it.",
     "The close is outside the Bollinger band — a genuine break, not "
     "just proximity to it. 收盘价在布林带之外——是真正的突破，而非仅仅接近。"),
    ("The MACD histogram just changed sign — the earliest momentum "
     "turning signal.",
     "The MACD histogram just changed sign — the earliest momentum "
     "turning signal. MACD柱状图刚刚变号——最早的动量转向信号。"),
    ("The swing highs and lows just changed character — higher highs "
     "and higher lows is bullish structure, lower highs and lower "
     "lows is bearish.",
     "The swing highs and lows just changed character — higher highs "
     "and higher lows is bullish structure, lower highs and lower "
     "lows is bearish. 摆动高低点刚刚改变性质——更高高点和更高低点为看涨结构，更低高点和更低低点为看跌结构。"),
    ("A candlestick reversal pattern on the latest completed bar, "
     "at a meaningful place in the trend.",
     "A candlestick reversal pattern on the latest completed bar, "
     "at a meaningful place in the trend. 最新已完成K线上出现K线反转形态，位于趋势的关键位置。"),
    ("A chart pattern from the swing points: double bottom/top, or "
     "a close breaking a 20-bar range.",
     "A chart pattern from the swing points: double bottom/top, or "
     "a close breaking a 20-bar range. 由摆动点构成的图表形态：双底/双顶，或收盘突破20根K线区间。"),
    ("The bar opened beyond the prior bar&#x27;s range and the gap held — "
     "a urgency signal in that direction.",
     "The bar opened beyond the prior bar's range and the gap held — "
     "a urgency signal in that direction. K线开盘跳出前一根K线区间且缺口未回补——该方向的急迫信号。"),
    ("All three timeframes — weekly, daily and 2H — agree on the direction.",
     "All three timeframes — weekly, daily and 2H — agree on the direction. 三个周期——周线、日线和2H——方向一致。"),
    ("Price is within half an ATR of this level — close enough "
     "that the level is in play now.",
     "Price is within half an ATR of this level — close enough "
     "that the level is in play now. 价格距该价位不到半个ATR——该价位正在起作用。"),
    ("Price is within half an ATR of the exit trigger — one bad day "
     "from invalidating the setup.",
     "Price is within half an ATR of the exit trigger — one bad day "
     "from invalidating the setup. 价格距退出触发价不到半个ATR——再跌一天即破坏该形态。"),
    ("Price is inside the weekly sell area — the pre-defined "
     "zone to consider trimming into strength.",
     "Price is inside the weekly sell area — the pre-defined "
     "zone to consider trimming into strength. 价格位于周线卖出区域——预设的逢高减仓区域。"),
    ("Downside warning: aligned downtrend, breaking support, or "
     "weakening weekly momentum, escalated by fundamentals flags.",
     "Downside warning: aligned downtrend, breaking support, or "
     "weakening weekly momentum, escalated by fundamentals flags. 下行警告：一致下行趋势、跌破支撑或周线动量走弱，并由基本面标记加剧。"),
    ("Price and RSI disagree at the swing points: price made a "
     "higher high but RSI made a lower high (or the mirror at "
     "lows). Momentum is not confirming the move — an early "
     "reversal warning.",
     "Price and RSI disagree at the swing points: price made a "
     "higher high but RSI made a lower high (or the mirror at "
     "lows). Momentum is not confirming the move — an early "
     "reversal warning. 价格与RSI在摆动点背离：价格新高而RSI更低（低点处镜像）。动量未确认走势——早期反转警告。"),
    ("Top warning: the stock has run far above its trend — heavily "
     "extended above its daily EMA50, overbought on RSI and KDJ "
     "together, or a volume climax — the conditions under which "
     "up-moves reverse hardest.",
     "Top warning: the stock has run far above its trend — heavily "
     "extended above its daily EMA50, overbought on RSI and KDJ "
     "together, or a volume climax — the conditions under which "
     "up-moves reverse hardest. 顶部警告：股价远高于趋势——大幅高于日线EMA50、RSI与KDJ同时超买，或放量见顶——上涨最容易反转的条件。"),
    ("The weekly MACD histogram just flipped down. The weekly "
     "timeframe sets the regime, so a flip against the call is "
     "an early trend-change warning.",
     "The weekly MACD histogram just flipped down. The weekly "
     "timeframe sets the regime, so a flip against the call is "
     "an early trend-change warning. 周线MACD柱状图刚刚翻转向下。周线决定趋势方向，因此与信号相反的翻转是早期趋势变化警告。"),
    ("Relative strength: this stock's 20-trading-day return minus "
     "the S&amp;P 500&#x27;s. Strongly positive = it is leading the market; "
     "strongly negative = it is lagging badly. It also feeds the "
     "daily bias.",
     "Relative strength: this stock's 20-trading-day return minus "
     "the Shanghai Composite's. Strongly positive = it is leading the market; "
     "strongly negative = it is lagging badly. It also feeds the "
     "daily bias. 相对强度：该股20个交易日回报减上证综指回报。显著为正表示跑赢大盘；显著为负表示大幅落后。该值也计入日线偏向。"),
    ("Earnings report inside the next week. A print can swamp "
     "the technical setup in either direction — size and stops "
     "should assume a gap is possible.",
     "Earnings report inside the next week. A print can swamp "
     "the technical setup in either direction — size and stops "
     "should assume a gap is possible. 未来一周内公布财报。财报可能向任一方向淹没技术形态——仓位和止损应假设可能跳空。"),
    ("A downtrend stock showing 2 or more early bottoming signs "
     "(KDJ, MACD, RSI or %B turns). An early-warning layer, not a "
     "buy call. Quality setup = fundamentals support it; bounce "
     "risk = trap or high-debt flags argue against it.",
     "A downtrend stock showing 2 or more early bottoming signs "
     "(KDJ, MACD, RSI or %B turns). An early-warning layer, not a "
     "buy call. Quality setup = fundamentals support it; bounce "
     "risk = trap or high-debt flags argue against it. 下跌趋势股出现2个以上早期见底信号（KDJ、MACD、RSI或%B转向）。属于早期预警层，不是买入信号。优质反转表示基本面支持；反弹风险表示陷阱或高负债标记反对。"),
    ("Buy area: price is at a floor (support or an unfilled "
     "bullish Fair Value Gap) with early turn signals and no "
     "trap flag — or a quality-graded turnaround. Sell area: "
     "price is in its weekly sell zone, or at resistance with "
     "stretched/rolling momentum. Location tags, not orders — "
     "the call above still governs direction.",
     "Buy area: price is at a floor (support or an unfilled "
     "bullish Fair Value Gap) with early turn signals and no "
     "trap flag — or a quality-graded turnaround. Sell area: "
     "price is in its weekly sell zone, or at resistance with "
     "stretched/rolling momentum. Location tags, not orders — "
     "the call above still governs direction. 买入区域：价格位于底部（支撑或未回补的看涨公允价值缺口），伴有早期转向信号且无陷阱标记——或优质评级的反转。卖出区域：价格位于周线卖出区域，或在阻力处伴随拉伸/走弱动量。属于位置标记，不是交易指令——上方的信号仍决定方向。"),
    ("The call is a weighted vote of the three timeframe "
     "biases — weekly ×3, daily ×2, short timeframe ×1. If "
     "neither side clears the cutoff the call is Conflict "
     "(timeframes disagree, no edge). "
     "Fundamentals never change the call; they only confirm "
     "or conflict with it.",
     "The call is a weighted vote of the three timeframe "
     "biases — weekly ×3, daily ×2, short timeframe ×1. If "
     "neither side clears the cutoff the call is Conflict "
     "(timeframes disagree, no edge). "
     "Fundamentals never change the call; they only confirm "
     "or conflict with it. 信号是三个周期偏向的加权投票——周线×3、日线×2、短周期×1。任一方未越过阈值则为冲突（周期不一致，无优势）。基本面从不改变信号，只确认或冲突。"),
    ("Each timeframe&#x27;s bias scores its trend (price and "
     "EMA20 vs EMA50, EMA50 slope), momentum (RSI zones, "
     "MACD), Bollinger %B and price action (swing structure, "
     "patterns, gaps), plus daily-only volume, relative "
     "strength and the 200-day average. Past the cutoff it "
     "reads Bullish or Bearish, else Neutral.",
     "Each timeframe's bias scores its trend (price and "
     "EMA20 vs EMA50, EMA50 slope), momentum (RSI zones, "
     "MACD), Bollinger %B and price action (swing structure, "
     "patterns, gaps), plus daily-only volume, relative "
     "strength and the 200-day average. Past the cutoff it "
     "reads Bullish or Bearish, else Neutral. 每个周期的偏向为其趋势（价格与EMA20相对EMA50、EMA50斜率）、动量（RSI区间、MACD）、布林%B和价格行为（摆动结构、形态、跳空）打分，另加仅日线的成交量、相对强度和200日均线。超过阈值读为偏多或偏空，否则为中性。"),
    ("Primary trend from completed monthly bars only: "
     "Up when the monthly close is above EMA50 and "
     "EMA20 is above EMA50, Down mirrored, else Mixed. "
     "Annotation only — it never changes the call.",
     "Primary trend from completed monthly bars only: "
     "Up when the monthly close is above EMA50 and "
     "EMA20 is above EMA50, Down mirrored, else Mixed. "
     "Annotation only — it never changes the call. 仅按已完成月线判断的主要趋势：月收盘高于EMA50且EMA20高于EMA50为上涨，镜像为下跌，其余为震荡。仅作标注——从不改变信号。"),
    ("Chaikin Money Flow (20 bars): each bar&#x27;s volume "
     "weighted by where the close sits in its range, summed "
     "over 20 bars. Positive = money flowing in "
     "(accumulation), negative = flowing out (distribution). "
     "Green above +0.05, red below −0.05; a pill at "
     "|CMF| ≥ 0.25 marks extreme flow. &#x27;Accumulating&#x27; = "
     "daily CMF positive while the 20-day price return is "
     "flat or down — quiet buying before price moves.",
     "Chaikin Money Flow (20 bars): each bar's volume "
     "weighted by where the close sits in its range, summed "
     "over 20 bars. Positive = money flowing in "
     "(accumulation), negative = flowing out (distribution). "
     "Green above +0.05, red below −0.05; a pill at "
     "|CMF| ≥ 0.25 marks extreme flow. 'Accumulating' = "
     "daily CMF positive while the 20-day price return is "
     "flat or down — quiet buying before price moves. 柴金资金流量（20根K线）：每根K线的成交量按收盘价在区间中的位置加权，20根求和。为正表示资金流入（吸筹），为负表示流出（派发）。高于+0.05为绿，低于−0.05为红；|CMF|≥0.25时以药丸标记极端资金流。“吸筹中”表示日线CMF为正而20日价格回报持平或下跌——价格启动前的悄悄买入。"),
    ("Confirmed turnaround: the stock was already on "
     "the watch in the prior edition, at least one "
     "bottoming sign progressed, and the latest close "
     "held at or above the prior edition's support.",
     "Confirmed turnaround: the stock was already on "
     "the watch in the prior edition, at least one "
     "bottoming sign progressed, and the latest close "
     "held at or above the prior edition's support. 已确认反转：该股上一版已在观察名单，至少一个见底信号取得进展，且最新收盘价守住上一版的支撑。"),
]

# ---------------------------------------------------------------- maps
_FIB_WITH = {
    "support": "support 支撑",
    "resistance": "resistance 阻力",
    "put wall": "put wall 看跌期权墙",
    "call wall": "call wall 看涨期权墙",
    "sell zone": "sell zone 卖出区域",
    "FVG": "FVG 公允价值缺口",
}
_FIB_KIND = {"support": "support 支撑", "resistance": "resistance 阻力"}

# ---------------------------------------------------------------- extra
# Fragments found after the first PHRASES pass (chat-card chips / tags).
PHRASES.extend([
    ("Fib 61.8% (", "Fib 61.8% 斐波那契 ("),
    ("Closed above upper band (", "Closed above upper band 收盘高于上轨 ("),
    ("Closed below lower band (", "Closed below lower band 收盘低于下轨 ("),
    ("Structure flipped up (", "Structure flipped up 结构翻转向上 ("),
    ("Structure flipped down (", "Structure flipped down 结构翻转向下 ("),
    ("MACD flipped down (", "MACD flipped down MACD翻转向下 ("),
    ("Gap ", "Gap 跳空 "),
    (" · top decile", " · top decile 最高十分位"),
    (" · accumulating", " · accumulating 吸筹中"),
    (" · distributing", " · distributing 派发中"),
    (" · confirmed · day ", " · confirmed 已确认 · day 第"),
    ("sell trigger: close below ", "sell trigger 卖出触发： close below 跌破 "),
    ("exit trigger: close below ", "exit trigger 退出触发： close below 跌破 "),
    (" · exit trigger: close below ",
     " · exit trigger 退出触发： close below 跌破 "),
    ("exit trigger: close above ", "exit trigger 退出触发： close above 突破 "),
    (" · exit trigger: close above ",
     " · exit trigger 退出触发： close above 突破 "),
])
PATTERNS.extend([
    # Chat-card earnings chip (no "(in Nd)" suffix; the suffixed form
    # is covered by chunk-1 patterns above).
    (r"📅 Earnings (\w+ \w+ \d+)",
     lambda m: f"📅 Earnings 财报 {m.group(1)}"),
    # ISO-date earnings suffix (engine's earnings_tag_suffix).
    (r"📅 earnings (\d{4}-\d{2}-\d{2}) \(in (\d+)d\)",
     lambda m: f"📅 earnings 财报 {m.group(1)}（{m.group(2)}天后）"),
])

# ---------------------------------------------------------------- word rules
# Whole-word, applied last. Lowercase bias words stay English-only here
# because the surrounding pattern/phrase already translated them; the
# entries below cover standalone occurrences (report lines, chat chips).
WORDS = [
    ("Up", "Up 上涨"), ("Down", "Down 下跌"), ("Sideways", "Conflict 冲突"), ("Conflict", "Conflict 冲突"),
    ("Bullish", "Bullish 偏多"), ("Bearish", "Bearish 偏空"),
    ("Neutral", "Neutral 中性"), ("Mixed", "Mixed 混合"),
    ("Rising", "Rising 上升"), ("Falling", "Falling 下降"),
    ("oversold", "oversold 超卖"), ("overbought", "overbought 超买"),
    ("support", "support 支撑"), ("resistance", "resistance 阻力"),
    ("confirm", "confirm 确认"), ("conflict", "conflict 冲突"),
    ("mixed", "mixed 混合"), ("confirmed", "confirmed 已确认"),
    ("weekly", "weekly 周线"), ("daily", "daily 日线"),
    ("Monthly", "Monthly 月线"), ("CMF", "CMF 资金流"),
    ("calm", "calm 平静"), ("elevated", "elevated 偏高"),
    ("stressed", "stressed 高压"),
    ("Soft", "Soft 偏弱"), ("Firm", "Firm 偏强"),
    ("steepening", "steepening 趋陡"), ("flattening", "flattening 趋平"),
    ("accumulating", "accumulating 吸筹中"),
    ("distributing", "distributing 派发中"),
    ("lean positive", "lean positive 偏乐观"),
    ("lean negative", "lean negative 偏悲观"),
    ("bp", "bp 基点"),
    ("Vol", "Vol 量比"),
    ("up", "up 上"), ("down", "down 下"),
    ("Near", "Near 接近"), ("near", "near 接近"),
    ("buy", "buy 买入"), ("sell", "sell 卖出"),
    ("entry", "entry 入场"), ("target", "target 目标"),
    ("Turnaround", "Turnaround 反转"),
    ("Squeeze-up", "Squeeze-up 挤压向上"),
    ("Areas", "Areas 区域"),
    ("Regime", "Regime 机制"),
]

# ---------------------------------------------------------------- engine
_COMBINED = None


def _build():
    """Compile ONE alternation regex: patterns, then exact phrases
    (longest first), then whole-word rules. Alternation order is the
    priority order, so the longest/most specific fragment wins."""
    global _COMBINED
    if _COMBINED is not None:
        return _COMBINED
    parts = []
    repls = {}
    singles = {}
    for i, (pat, repl) in enumerate(PATTERNS):
        name = "p%d" % i
        parts.append("(?P<%s>%s)" % (name, pat))
        repls[name] = repl
        singles[name] = re.compile(pat)
    for j, (eng, bil) in enumerate(
            sorted(PHRASES, key=lambda p: -len(p[0]))):
        name = "h%d" % j
        parts.append("(?P<%s>%s)" % (name, re.escape(eng)))
        repls[name] = bil
    for k, (eng, bil) in enumerate(WORDS):
        name = "w%d" % k
        parts.append("(?P<%s>\\b%s\\b)" % (name, re.escape(eng)))
        repls[name] = bil
    _COMBINED = (re.compile("|".join(parts)), repls, singles)
    return _COMBINED


def translate(text):
    """Render English TA text bilingual: English first, Chinese
    under/alongside. One regex pass; each match replaced once, so
    translated output is never re-translated. Numbers, tickers and
    dates pass through untouched."""
    if not text:
        return text
    text = str(text).replace("$", "¥")
    rx, repls, singles = _build()

    def _sub(m):
        repl = repls[m.lastgroup]
        if not callable(repl):
            return repl
        # The combined regex renumbers groups, so re-match the hit
        # with the alternative's own regex to recover its groups.
        m2 = singles[m.lastgroup].match(m.group(0))
        return repl(m2)

    return rx.sub(_sub, text)


def translate_report_lines(lines):
    """Translate a report's line list (the engine's report builder
    hands us its lines in CN mode)."""
    return [translate(ln) for ln in lines]


_UNTRANSLATED_RE = re.compile(
    r"[A-Za-z]{3,}",
    re.UNICODE,
)


def scan_untranslated(text):
    """Return sorted English words in *text* that the translator left
    untouched (numbers, tickers, dates and known English remnants are
    filtered by the caller). Used by the proof gate: any word here
    that is not an allowed remnant is a translation gap."""
    out = set()
    for m in _UNTRANSLATED_RE.finditer(text):
        w = m.group(0)
        out.add(w)
    return sorted(out)

# ---------------------------------------------------------------- more phrases
# Message-specific fragments (build_ta_message_cn.py), added after the
# first pass — the builder translates the whole finished message, so
# these land in the same single pass as everything above.
PHRASES.extend([
    ("— BUY · LT: ", "— BUY · LT 买入·长期： "),
    ("exit trigger ", "exit trigger 退出触发 "),
    ("(S ", "(S 支撑 "),
    (" / R ", " / R 阻力 "),
    (" · Macro: ", " · Macro 宏观： "),
    ("Top warning: ", "Top warning 顶部警告： "),
    ("Regime: ", "Regime 机制： "),
    ("Divergence: ", "Divergence 背离： "),
    ("[Full TA report]", "[Full TA report 完整TA报告]"),
    ("Calls are a bias read from trend/momentum alignment "
     "(weekly ×3, daily ×2, 2H ×1) blended with fundamentals as "
     "context — not guarantees.",
     "Calls are a bias read from trend/momentum alignment "
     "(weekly ×3, daily ×2, 2H ×1) blended with fundamentals as "
     "context — not guarantees. 信号是基于周线（×3）、日线（×2）、"
     "2H（×1）趋势/动量一致性的偏向解读，并结合基本面作为背景——并非保证。"),
])
WORDS.extend([
    ("signs", "signs 信号"),
])

# ---------------------------------------------------------------- labels
# Chat-card levels-grid labels and the report biases-line timeframe
# labels are bare words (no surrounding phrase), so they need their
# own entries. Longer report phrases ("- Support ", "Sell area ")
# still win where they apply (phrases are tried longest-first).
PHRASES.extend([
    ("Sell area", "Sell area 卖出区域"),
    ("Exit below", "Exit below 跌破价"),
    ("Put wall", "Put wall 看跌期权墙"),
    ("Call wall", "Call wall 看涨期权墙"),
])
WORDS.extend([
    ("Weekly", "Weekly 周线"),
    ("Daily", "Daily 日线"),
    ("Support", "Support 支撑"),
    ("Resistance", "Resistance 阻力"),
    ("n/a", "n/a 暂无"),
])

# ---------------------------------------------------------------- flag chips
# The trader-flag chip in the card header is a bare BUY / BUY · LT /
# SELL label; longer phrases ("— BUY: ", "Trader flag: **BUY**")
# still win where they apply.
PHRASES.extend([
    ("BUY · LT", "BUY · LT 买入·长期"),
])
# Calibration display (John, 2026-12-11): bearish fade + monthly
# conviction annotation, bilingual.
PHRASES.extend([
    ("Bearish faded", "Bearish faded 看跌已淡化"),
    ("vote neutralized", "vote neutralized 投票已中和"),
    ("Monthly trend supports Down — high conviction context",
     "Monthly trend supports Down — high conviction context "
     "月线趋势支持下跌——高确信背景"),
    ("Down against monthly uptrend — lower conviction",
     "Down against monthly uptrend — lower conviction "
     "下跌与月线上升趋势相悖——确信度较低"),
])
WORDS.extend([
    ("BUY", "BUY 买入"),
    ("SELL", "SELL 卖出"),
])
