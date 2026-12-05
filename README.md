# Dashboard v1.2 — China (snapshot, tagged 2026-11-27; rolled forward 2026-12-05, latest to v258)

This directory is the rollback point for the Bollinger Watchlist Dashboard,
tagged "v1.2" at John's request — the China release. The platform keeps only
the newest 10 versions, so the tagged build cannot be relied on to stay
restorable via `artifact.restore` — this snapshot is the durable copy.
Supersedes the v1.1 snapshot (`~/workspace/stocks/dashboard_v1.1/`, tag `1.1`).

## What is tagged

- Platform version: **v258** (growth pill star + slimmer cards). The tag
  was **rolled forward a sixth time on 2026-12-05 at John's request**
  to v258, absorbing the twenty-two builds published after v236:
  - v237–v248 — the options-walls series: wall-break line under the
    put/call walls, the 30-day OI window with dominant-expiry suffix
    and opposite-side imbalance segment (bold yellow at ≥4×), the
    wall-expiry line, and the TA popup tidiness pass (two-tier wall
    cells, biases sub-line, demoted context chips).
  - v249–v250 — imbalance emphasis switched to bold yellow font;
    wall-expiry lines in the TA popup.
  - v251 — TA popup tidiness pass applied (five changes, NVDA mockup).
  - v252 — squeeze-coil annotation line in the TA popup.
  - v253 — TA popup filter pills (Turnaround / Buy area).
  - v254 — CN card score tooltips fully bilingual (data-side ZH block).
  - v255 — **growth label pill** in card headers (Growing/Shrinking/
    Flat on revenue YoY, ±2% flat band, all-growth tooltip).
  - v256 — growth breadth count + solid filled all-fronts state.
  - v257 — card widening for China headers (popup 660→880px, compare
    690px slots, mobile header wrap).
  - v258 — all-fronts becomes a ★, "hollow" wording removed, cards
    shrunk back (popup 800px, compare 620px slots).
  The v236 roll (below) absorbed the thirteen builds published after v223.
  Platform version at that roll: **v236** (the Squeeze sections made
  identical to the other sections). The tag was **rolled forward a
  fifth time on 2026-12-04 at John's request** to v236 (develop commit
  6d4c542), absorbing the thirteen builds published after v223:
  - v224 — TA macro layer + alignment counter in the popup; day-switcher
    pills reordered oldest-left → newest-right.
  - v225 — trader flag (§22) chips in the TA popup and chat card.
  - v226 — monthly primary trend (§23), Fibonacci 61.8% (§24) and
    Chaikin Money Flow (§25) in the TA popup.
  - v227 — CMF extreme pill (|CMF| ≥ 0.25) and soft-yellow Fib tags.
  - v228 — TA popup cleanup: trimmed downside-warning text, sell-area
    lines reasons-only, light-vol pattern chips hidden, chip caps.
  - v229–v230 — explainer tooltips (macro, call vote, Monthly, CMF,
    turnaround) and the Monthly segment's soft-yellow call
    contradiction.
  - v231 — China Watchlist tab and the China TA edition (bilingual
    popup, Shanghai + Shenzhen regime pair).
  - v232 — CN popup China-legs macro tooltip (China 10Y, USD/CNY).
  - v233 — CN TA stock-name line under the ticker code.
  - v234 — Squeeze section under Weekly Bottoms in both tiers
    (slim rows).
  - v235 — Squeeze rows rebuilt as full-fundamentals dashboard rows
    with cards and Compare.
  - v236 — Squeeze sections stripped to match the other sections
    exactly: squeeze columns, card line and subtitle removed,
    Score-descending default sort.
  The v223 roll (below) absorbed the ten builds published after v213.
  Platform version at that roll: **v223** (the TA popup sell-danger
  tooltip wording fix). The tag was first cut at v182 on 2026-11-27, **rolled forward
  the same evening at John's request** to v186, **rolled forward again
  on 2026-11-28 at John's request** to v193, **rolled forward a third
  time on 2026-11-28 at John's request** to v213, and **rolled forward
  a fourth time on 2026-11-29 at John's request** to v223, absorbing
  the ten builds published after v213:
  - v214 — wall-touch count display capped at 5 in the TA popup.
  - v215 — options walls moved into the TA popup levels grid.
  - v216 — wall row reordered under Support/Resistance, with the grid's
    prices aligned to a shared offset per column.
  - v217 — TA popup: earnings-proximity chips, the SPY/QQQ
    market-regime line, and relative-strength chips.
  - v218 — fundamentals verdict word color-coded in the TA popup
    (confirm = green pill, conflict = soft-yellow highlight, sharp
    conflict = red pill).
  - v219 — turnaround confirmation segment ("✓ confirmed · day N")
    on TA popup turnaround lines.
  - v220 — TA audit fix set rendered: downside warnings show the
    exit-trigger confirm note, regime-conflict lines, earnings
    caveats on tags, light-volume suffixes on price-action chips.
  - v221 — wall break-volume suffix ("(on N.N× vol)") and the
    squeeze call-wall note in the TA popup.
  - v222 — TA popup **Indices section**: SPY/QQQ (TA-only names)
    grouped at the top of the stock list.
  - v223 — TA popup sell-danger tooltip wording: "within half an ATR
    of the exit trigger" (was "within 2%") — text only, matching the
    chat TA card.
  The v213 roll absorbed the twenty builds published after v193 —
  the whole **Watchlist TA popup series**:
  - v194 — **Watchlist technical-analysis popup**: a "Technical analysis"
    button in the Watchlist section header opens per-stock TA blocks
    (weekly/daily/4H calls, sell areas, warnings, squeeze-ups) with a
    day switcher over the last 3 editions, fed by a tenth feed file
    (`dashboard_data_ta.js`, global `__BOLLINGER_TA__`).
  - v195 — downside warnings moved inside each stock's block.
  - v196 — weekly-resistance sell areas baked in (daily exit triggers
    unchanged).
  - v197 — KDJ (weekly/daily/4H at first) + the 9-rule highlights layer;
    desktop Money flow panel enlarged.
  - v198 — KDJ ignores 4H; popup lists technical values only when a
    highlight fires.
  - v199 — **turnaround watch** lines in the blocks.
  - v200 — brief explanation tooltips on every TA highlight element.
  - v201 — pulsing dot on the TA button until the popup is first opened.
  - v202 — **price-action layer**: swing structure, volume-gated
    candlesticks, chart patterns, gaps and Fair Value Gaps (weekly +
    daily; candles/patterns/gaps skip 4H).
  - v203 — FVG significance tightening + support/resistance proximity
    highlight (soft yellow within 0.5× daily ATR).
  - v204 — 🟢 buy-area / 🔴 sell-area tags + popup cleanup round 1
    (rationale line and FVG lines removed from the popup display).
  - v205 — three new warning kinds (RSI divergence, top warning, weekly
    MACD regime) + **options levels** (put/call walls from the nearest
    two expiries).
  - v206 — max pain removed from the options display; each wall's OI
    count shown in parentheses.
  - v207 — wall highlight switched from confluence to extreme open
    interest (≥5% of the chain).
  - v208 — wall proximity "% away" suffix (whole-percent rounding) +
    the divergence spent-gate (15%).
  - v209 — popup cleanup round 2 + layout redesign (aligned levels
    grid, annotation group).
  - v210 — direction accent bar removed (duplicated the call pill).
  - v211 — standalone 4H MACD-flip chip removed (the flip remains a
    turnaround sign only).
  - v212 — **day-over-day major-changes layer**: "🔁 What changed"
    section + "Δ changed" pill per changed stock.
  - v213 — **options wall-touch callouts**: "· virgin level" (teal),
    "· level touched N×" with closed-through wording, and
    "· wall touched M× since <date>" from the forward wall ledger
    (seeded 2026-11-28).
  The v193 roll absorbed the seven builds published after v186:
  - v187 — **Money flow Sankey**: a "Money flow" button on every card with
    a `sankey` field opens the latest-FY revenue→net-income Sankey
    (US + China; standard and bank shapes; exactly-balanced flows from
    yfinance annual income statements).
  - v188 — Money flow button moved from the card footer to the header,
    next to Compare, with the Compare button's exact pill styling.
  - v189 — **YoY % on every Sankey node**, on its own line under the value
    line with favorability coloring (revenue/profit up = green; cost/tax
    inverted; CN reads 同比）.
  - v190 — **dynamic 13F legends** (the US legend line is rebuilt from
    each view's `f13_quarter` on every feed application) + corrected CN
    legend wording (opportunity P/E leg = own-history median; bilingual
    insider/holder sign line with the ¥ bars).
  - v191 — verification build for v190 (zero source changes).
  - v192 — the "About this snapshot" footer's 13F reference made dynamic
    the same way.
  - v193 — **formatter refactor** (audit item 8): all 32 popup/mobile
    formatter pairs consolidated into one shared `CardFmt` set, *Live
    variants eliminated (287 → 247 unique functions); golden-master diff
    85/85 rendered states byte-identical to v192 — no visible change.
  - Plus the 2026-11-28 audit-fix data refreshes: **CN trap/opportunity
    fifth sign** wired to the CN insider/holder fields (insider trap
    < −¥25M / opp > +¥5M over 90d; holders ∓0.1% of market cap — CN
    🪤 +10 and 🎯 +12 flag gains, no losses) and `forward_pe_2y` dropped
    from all data files.
- Previous tag: 1.1 → platform v165 (exact-ticker search build).
- Data as of: US weekly Bottoms 9 rows and weekly Tops 85 (Fri
  27 Nov 2026 close); US monthly Bottoms 4 and monthly Tops 98 (Nov
  2026 in progress); Watchlist 38 rows with data (39 tickers, ANT
  pending; Fri 27 Nov 2026 close); China weekly Bottoms 29 and weekly
  Tops 32 (Fri 27 Nov 2026 close); China monthly Bottoms 12 and
  monthly Tops 22 (Nov 2026 in progress). The nine JSONs are the
  current data files as of the 2026-11-29 roll — US weekly Bottoms
  and Watchlist were refreshed after the v213 snapshot; the other
  seven are byte-identical to it.
- New since 1.1: the **China tier** (US | China region tier over the
  Bottoms/Tops tabs; CSI 300 universe scanned under the same Bollinger
  rules; bilingual CN flag pills, group labels "Bollinger Bottoms 机会" /
  "Bollinger Tops 警告", Chinese company names, Shanghai Composite +
  Shenzhen Component strip); **China insider/holder data** （董监高增减持
  executive trades + 十大流通股东 top-10 tradable holders incl. the HKSCC
  northbound row, Eastmoney) rendered as CN Insiders/Holders columns and
  card blocks, with the Backing leg feeding the CN score (insider point
  > ¥5M/90d; holder point = institutional net buying > 0.1% of market
  cap); **China Avg P/E** (own-history 10y/15y medians from Eastmoney EPS
  × Yahoo year-end closes — CN tables gained the Avg P/E column, cards the
  two Avg P/E rows, Tops overvalued now tests the own median with the
  sector median as fallback, CN score rescaled over 8 measurable points);
  bilingual EN/ZH hover tooltips on every China card stat; CN Compare
  button reads "Compare 对比"; **fair value** (FAST Graphs method — EPS
  growth by log-linear regression fit over the window's positive-EPS
  years, 10y preferred / 5y fallback; fair P/E capped at 25, Graham tier
  floored at g=0 — under the Beta line on tables and cards, the FV dollar
  value pilled green/red when the gap to fair value is ≥ 50%, EPS anchor
  = current-year normalized EPS estimate with GAAP fallback); **FCF YoY
  coloring** (green ≥ +30%, red ≤ −10%, US + China tables and cards);
  desktop column-spacing rebalance (uniform 3px padding, widths summing
  to 100%, 13F never wraps).
- The HTML export is byte-for-byte the live v223 build (SHA-256
  7941a4240810f4a4add998511105d6db5bfb9d6d1ecdb13ffde96d5259bd91af,
  3,037,882 bytes). Its baked table data is the snapshot the build last
  re-baked; current data lives in the nine JSONs below and on the live
  GitHub Pages feed.

## Files

- `bollinger-watchlist-dashboard.html` — self-contained export of the page.
- `dashboard_data.json` — US weekly Bottoms tab data.
- `dashboard_data_monthly.json` — US monthly Bottoms tab data.
- `dashboard_data_tops.json` — US weekly Tops tab data.
- `dashboard_data_monthly_tops.json` — US monthly Tops tab data.
- `dashboard_data_watchlist.json` — Watchlist tab data.
- `dashboard_data_cn.json` — China weekly Bottoms tab data.
- `dashboard_data_cn_monthly.json` — China monthly Bottoms tab data.
- `dashboard_data_cn_tops.json` — China weekly Tops tab data.
- `dashboard_data_cn_monthly_tops.json` — China monthly Tops tab data.

## Git tag

Tag `1.2` on the `develop` branch of `jkula123/bollingerDataFeed` is an
annotated tag ("v1.2 — China tier"). As first cut it pointed at commit
`2cbf9b7af13a9a7f33bf4305b28e483fe4024e46` (platform v182); the
2026-11-27 roll-forward moved it to tag object
`06379cd99c64dda4fed4dcbdfb031ff957d39289` → commit
`2e415328ecffe0e4b33e0d4f083c6ac428d64964` (platform v186); the
2026-11-28 roll-forward moved it to tag object
`2dffec6052a2b8ef25db0f8f542cf6eadaee5f4a` → commit
`69b6260edf5c0bfbac25921b7b2edc09d384af1a` (platform v193); the second
2026-11-28 roll-forward moved it to tag object
`1bf24813768833f4075c5ca26a479b6fd44e1ffa` → commit
`88761d33fae219b45c61b185d05e9551644ea3ce`, whose tree holds the same ten
files as this directory (platform v213 HTML + the nine current JSONs,
blob SHAs verified against the local snapshot via the GitHub API);
the 2026-11-29 roll-forward moved it to tag object
`49589ebfa6259f743efd83dc1bf3d86af3957860` → commit
`89c8395fff410f0484a75aeb0cb31c8c342c6bc5` (annotated tag message
"v1.2 — China tier (v223)"), whose tree holds the same ten files
(platform v223 HTML + the nine current JSONs, blob SHAs verified
against the local snapshot via the GitHub API).
The previous tag `1.1` points at `29b733b`.

## How to roll back

If John says "roll back to 1.2":
1. Check `artifact.status` for slug `bollinger-watchlist-dashboard`. If
   v258 is still in the newest-10 window, restore it directly with
   `artifact.restore` (slug + version v258).
2. If v258 has been pruned, rebuild from this snapshot: create a new static
   web artifact from the HTML here (or edit the live artifact to match),
   using the nine JSONs as the data source, then re-share the public link.
