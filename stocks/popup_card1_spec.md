# Popup card design — "card1" (approved 2026-11-20)

**Single source of truth for ALL card surfaces** (John, 2026-11-20): the desktop popup, the mobile cards, AND the chat lookup card all follow this spec. When a card format/layout change is made on any surface, update this spec first, then apply the same change to every other surface — never let the chat lookup card drift from the dashboard card.

The desktop row-click popup for the Bollinger dashboard. NVDA reference mockup:
widget-052ae3f2; ONDS reference mockup: widget-90cae29d. All values real data.

## Layout (top to bottom)
- Header: logo, ticker 19px bold, name · sector muted, score pill sized to match
  the Compare button exactly — **12.5px / weight 800, padding 5px 12px,
  line-height 18.125px** (was 14px before 2026-11-20) — × close. Score pill
  colors follow the tier (Mixed green, Weak red, etc.). Same score-pill size on
  compare-mode cards; the mobile score pill stays 14px / 3px 8px. (v144,
  2026-11-21: the v143 sizing was right but the Compare button's global 36px
  min-height inflated the button, so the pill still looked misaligned — fixed by
  giving the pill the matching 1px border and centering the header group's items,
  so the pill's box truly matches the button's.) The × sits IN the header's
  right group, in-flow and center-aligned with the Compare button and score
  pill — the same arrangement on front and back (fixed 2026-11-21: the front ×
  used to float at a fixed offset and sat misaligned; the back was already
  correct).
- **Growth label pill** (John, 2026-12-05): in the header, immediately after
  the score pill — a one-glance "Growing · +X%" / "Shrinking · −X%" /
  "Flat · ±X%" pill whose number is `revenue_growth` (latest quarter's
  revenue vs the same quarter a year ago; already the Revenue YoY line in
  Valuation — the pill is the summary, the line stays). Bands: > +2%
  Growing (green pill `#dcfce7`/`#166534`), < −2% Shrinking (red pill
  `#fee2e2`/`#991b1b`), in between Flat (muted). (A " · hollow"
  marker for revenue-up-but-FCF-and-margin-down was built and then
  REMOVED the same day at John's direction, 2026-12-05: "The numbers
  already tell me" — the breadth count below carries it; do not
  re-add.) Missing `revenue_growth` → no pill. Basis is revenue
  only by John's decision (FCF growth too lumpy — GOOG +24.7% revenue
  vs −137% FCF on capex; margin is a quality gauge, not a size gauge;
  net income rejected for one-off noise and zero-crossing arithmetic).
  CN cards bilingual: "Growing 增长" / "Shrinking 收缩" / "Flat 持平".
  **Breadth count + all-fronts state** (John, 2026-12-05): the pill
  also carries a breadth count over the growth measures the row has —
  `revenue_growth`, `fcf_yoy`, `margin_trend`, `fv_growth` when
  present; a measure counts positive when > 0 (margin trend > 0 =
  expanding). Suffix " · k/n" after the percent
  ("Growing · +24.7% · 2/4" — GOOG: revenue and the
  EPS fit positive, FCF and margin negative). When k = n with n ≥ 3
  the count is replaced by a **star: " ★"** (John, 2026-12-05 — a
  star instead of the words "all fronts", CN included, so the pill
  stays short) and,
  for the Growing/Shrinking states, the pill goes SOLID filled (green
  `#166534` bg / white text; red `#991b1b` bg / white text) — growing
  (or shrinking) on every axis at once. The tooltip gains a final
  line when starred: "★ = growing on every measure" (CN bilingual).
  A Flat pill with full breadth
  keeps the muted style and the " · n/n" count. Note the EPS fit is a
  long-run regression among three current measures — the star
  means currently growing on revenue, cash and margin with the
  long-run earnings trend also up.
  **Tooltip (John, 2026-12-05): the pill's tooltip shows ALL the
  growth figures** — one line each for every field the row carries:
  "Revenue YoY +24.7%", "FCF YoY (TTM) −137.1%", "Margin trend
  −15.9pp" (pp, not %), and "EPS growth (FV fit) +28.3%" when
  `fv_growth` exists (US FV rows only); missing fields are omitted.
  CN tooltips bilingual labels （营收同比 / 自由现金流同比 / 利润率趋势 /
  EPS 增长（公允价值拟合）). All three card surfaces (desktop popup,
  mobile card, chat lookup card); the table is untouched.
- Desktop front fonts (bumped twice 2026-11-20 at John's request, readability;
  second bump +1px across the board, 22:28; front values stepped back down
  2026-11-21, clarity — the card still looked bold and squished at 14.5px/500):
  field rows 13.5px (line-height 1.35 since v155, 1.4 in v147 — tightened to
  fund the row padding), second lines 12.5px (line-height 1.3 since v155), section labels 12px,
  flag pills one step larger than 12px (2026-11-21, visibility — ~3.5px taller
  pills), RSI/Vol/vs-TTM lines 14px, price 18px, day change 14px, 13F moves
  14px, Analysis toggle 15px, Analysis body 14.5px, flip hint 13px. Ticker
  stays 19px. Mobile front keeps its own smaller sizes. Compare-mode cards are
  built by the desktop popup builders (since v145) and share the desktop sizes;
  their values are 14px.
- Row spacing (loosened 2026-11-21 at John's request — the card felt "a little
  too squished"): desktop front stat rows 2px padding (0.5px originally;
  1.5px in v144, 1px in v146 to fund the label spacing, 2.5px in v148, 1.75px
  in v150, 1.1px in v152 to fund the divider space, 2px in v155 funded by
  tightening line-heights); mobile/compare rows 5.5px (3.5px originally,
  4.5px in v144, 5.5px in v148). 13F move rows: desktop 1.25px,
  mobile/compare 4.5px. Sub-lines under values get no space above them on the
  desktop front (2px in v148, 1px in v150, 0 in v152).
- Section dividers (hairlines above the price block, VALUATION/HEALTH,
  SENTIMENT, 13F, Analysis): desktop front 8px above / 7px below the line
  (15px total; flush 0 in v148, 4/3 in v150, 8/7 in v152) vs the back's 18px
  above / 13px below (31px total) — NOT matched: an exact match on all five
  front dividers would add ~115px against ~3px of slack in the no-scroll
  budget, so 8/7 is the closest the fit allows. Compare/mobile base 18px
  above / 13px below (price block 16px/14px, mobile stacked-column divider
  16px/13px).
- Bold is reserved for important call-outs (2026-11-21): the price, pill values
  (R40, Insiders, 13F net), and colored/highlighted values (earnings surprises,
  colored Revenue YoY / margin trend, amber P/S, yellow P/E). Ordinary values
  render at weight 400 (regular), not bold — v146's weight 500 still read as
  bold, so v147 dropped to 400.
- Section labels (VALUATION / HEALTH / SENTIMENT, RECENT NEWS): BOLD + the
  theme's primary text color — white in dark mode, near-black in light mode.
  John asked for "white bolded" 2026-11-20; literal white would be invisible on
  the light card, so it is theme-aware. PROS/CONS labels stay green/red (the
  color carries the pro/con meaning) but are bold too. Labels carry 3px space
  above and 4px below (4px/5px in v146, trimmed in v147 to fund the front's top
  padding; desktop front 0/2px since v152 (1px/3px in v150), trimmed to fund the divider
  space). Applies to the desktop popup and the mobile cards.
- RSI line: "RSI 32.5 ↓" — arrow green ↑ improving / red ↓ worsening / muted → flat.
  The NUMBER wears a soft pill when it crosses a band (John picked the pill
  style from a mockup, 2026-11-26): green pill (R40 green colors) when
  RSI < 30 (oversold), red pill (R40 red colors) when RSI > 70
  (overbought); 30–70 plain, no pill. Same on the table's Score column,
  both card builders, and chat lookup cards.
- Flags row: ALL flag pills on their own row, wrapping (💎 🔶 ⚠️ 📈/➡️ 🔥 NEW 🪤 🎯
  💸 💧 ✂️ 💥, Tops adds 🔺 + 🔶-sell). Flag outcomes (trap / opportunity /
  screaming buy / cluster / capitulation / pullback / estimate revisions)
  are scored in the signal outcome scorecard — see `signal_scorecard.md`. NVDA carries only 🎯 OPPORTUNITY; ONDS carries
  🔥 SQUEEZE, 🪤 TRAP, 💧 DILUTING, NEW. 💥 CAPITULATION (added 2026-12-06) is a red
  pill (CN bilingual 💥 CAPITULATION 恐慌抛售） whose tooltip is the row's
  capitulation_tip: the washout figures, plus — when the row's growth measures say
  the decline looks structural (≥3 of revenue < 0, margin trend < 0, FCF YoY < 0,
  EPS fit < 0, ≥50% below the TTM high) — a caution sentence that prints inside
  secular declines often repeat, or, when no measure is negative, the mirror line
  that the fundamentals are still growing (data-side rule:
  score_list.capitulation_context; the Capitulation section below Squeeze carries
  the same rows and tips). On Bottoms rows the flag is print-week-only; on
  Watchlist rows and chat lookup cards the pill is stamped from the section
  file (score_list.stamp_capitulation_from_section), so a member keeps the
  pill for the section's 3-week retention and loses it when the section
  drops it.
- Price block: price + day/month change + Vol on ONE line ("$88.87 −1.90% today ·
  Vol 0.8×" — Vol moved onto the day-change line 2026-11-20 at John's request,
  middot separator; bold + soft yellow `--pe-bg` at unrounded vol_ratio ≥ 2.0,
  applied to the Vol text in its new position); **vs High on its own line**
  below ("−40% vs High $243.37", plain muted, no color — the label was
  "vs TTM high" until 2026-11-21); sparkline right.
  On narrow mobile widths the price line may wrap gracefully; the sparkline
  stays on the right. On CARDS, a Beta line sits directly under the sparkline
  ("Beta 2.25", muted label, value plain; bold + soft yellow when ≥ 1.5;
  "—" when Yahoo has no beta) — moved there 2026-11-26 at John's request,
  cards only; the table instead carries beta in its Score column (see
  Highlights). On cards, an FV line sits directly under the Beta line; in
  the table it sits directly under the Beta line in the Score column (see
  Fair value).
- VALUATION / HEALTH: independent two-column lists, one stat per row, label left
  muted, value right at weight 400 (regular; bold only for call-outs — see the
  bold rule
  above). Columns are NOT row-aligned to each other (shared-grid
  version tried and reverted 2026-11-20 — John preferred independent columns).
  - VALUATION order: P/E, Avg P/E 10y, Avg P/E 15y, Fwd P/E, P/S, Revenue YoY,
    Earnings. P/E second line "(26.2 High)" small muted UNDER the number
    ("(26.2 at high)" until 2026-11-21; the table shows "(26.2) High").
    P/E value wears the green/red highlight pill per pe_highlight; soft yellow
    only when the P/E is missing (incl. "—").
    Earnings: latest surprise % (green ≥ +5%, red ≤ −5%) with the 3 quarter dots
    CENTERED under the number.
  - HEALTH order: R40 EBITDA, R40 FCF, Driver, Margin Trend, FCF TTM, Cash, Debt,
    Cover. Driver shows the word ("Growth" / "Margin") with the % on a small
    regular-weight line under it (full precision restored — "1,558.6%" — the
    ≥200% rounding rule is no longer needed now the % has its own line; the %
    line was bold until v154, 2026-11-21). FCF TTM second line
    "(+58.9% YoY)" small muted under the number (whole numbers when
    |%| ≥ 200). Cash green only when ≥ 2× debt; debt red only when ≥ 2× cash.
    Cover tiers: green ≥ 3×, amber 1.5–3×, red < 1.5× (negative shown red).
- SENTIMENT: 2-column grid — Insiders ("Sold $960M" + "(0B/5S)" small muted under;
  label is just "Insiders", no "3mo"), Short ("41.9%" + "4.5d" small muted under),
  Analysts ("Buy (1.79)", count in the label "Analysts · 55"), Target ("$16.68" +
  "+294%" small muted under), Put/call ("0.34 · bullish"), Estimates (estimate-
  revisions pill, see Highlights; absent when `est_rev_state` is null — CN
  coverage is thin). (Beta was briefly the
  sixth Sentiment item on 2026-11-26; John moved it under the sparkline the
  same day — see the price block and Highlights.)
- 13F: its OWN full-width row below Sentiment, hairline above. Header row
  "13F funds · Q3" + "Net" as a plain muted label OUTSIDE the pill + the signed
  amount inside the colored pill (green net buying / red net selling) — the
  word "Net" is NOT part of the pill, exactly like the table (fixed 2026-11-21;
  before, the card put "Net +$958M" whole inside the pill). Moves mirror the
  table cell's three-span shape, EXCEPT the manager name: on cards the manager
  is regular weight 400 in the normal text color like the other values (since
  v153, 2026-11-21 — the bold ink read like a category heading; the table's
  `.f13-mgr` stays bold). The action word + amount grouped together on the right as one
  unit ("TRIM −$289.3M") — the action word in its own muted small-caps span
  (the table's `.f13-act` — ADD/TRIM/NEW/EXIT are NEVER colored), and only the
  signed amount (+ ADD/TRIM position %; NEW/EXIT have no %) in green ink
  `--r40-ink` for buys or red ink `--r40-neg-ink` for sells. The action word
  must sit next to its number (fixed 2026-11-21: the first three-span split
  left the action word stranded mid-row). "No moves" (muted) when f13_moves is
  empty. ALL four move types appear (NEW, ADD, TRIM, EXIT — same set as the
  table shows for the row, no cap). (Fixed 2026-11-21: the card builders had
  merged the action word into the colored amount span, so "ADD" rendered green
  — John spotted it; the v140 sync never touched the 13F action word.)
- Analysis: COLLAPSED behind "Why this score ▸" — full five-leg score_tip text
  plus the trap/opportunity/diluting/buyback lines. Monthly popup: months-touching
  in the header, month change instead of day change.

## Flip back (added 2026-11-20; SUPERSEDED 2026-12-10 — see Card-back TA at end)
- Clicking anywhere on the card flips it over (CSS 3D rotateY, 0.5s); clicking again
  flips back. The × close button and the "Why this score" toggle do NOT flip
  (stopPropagation). Hint line at the bottom of the front: "↻ Click card to flip —
  see what stands out"; back has "↻ Click card to flip back".
- Back header: ticker + "What stands out" + score pill. The × close button sits
  TOP-RIGHT on the back, exactly like the front (right-aligned via margin-left:auto
  on the score pill — a build that omitted this rendered the × top-left, reported
  by John 2026-11-20 and fixed). Body: the strip's call-outs
  (same 9 rules, same priority order within each group): PROS section (green label),
  CONS section (red label) — on the DESKTOP popup back and the compare-card
  backs the two sections sit side by side in two columns (2026-11-21; mobile
  backs keep the stacked layout) — then Vol neutral under a hairline. Icons as
  on the strip
  (👤 🏦 📊 📉 🔄 💹 💵 📐 🌡️). Single-group cards show no empty section.
  Desktop back fonts (bumped twice 2026-11-20 at John's request, readability;
  second bump +1px, 22:28): call-out lines 16px, PROS/CONS labels 12px. Mobile
  back keeps the smaller sizes.
- The back also carries the card's flag pills (2026-11-21): the same set as the
  front's flags row, on all surfaces (desktop popup, mobile cards, compare
  cards, chat card).
- **NO LIMIT on call-outs on the back** (John, 2026-11-20): show every qualifying
  call-out, up to all 9 rules. The strip cards' display cap of 8 does NOT apply
  here — do not copy it into the popup builder. NVDA has 5 (3 Pros, 1 Con, Vol);
  ONDS has 5 (3 Pros: R40, Revenue, Margin; 2 Cons: Short, Shares; no Vol —
  0.77× is under the 2.0 threshold).
- **Flip height** (added 2026-11-20, John: a short back left "huge empty space
  below"): when a card flips to the back, the container's height ANIMATES (0.5s,
  synced with the flip) to fit the back's content — it SHRINKS for a short back
  and GROWS for a tall one. Flipping back animates to the front's height, then
  the front returns to normal flow and the explicit height is cleared, so the
  "Why this score" Analysis toggle still resizes the card naturally afterward.
  Applies to the desktop popup, the mobile tap-to-flip cards, and BOTH
  compare-mode cards (each adjusts independently). Implementation: a shared
  `createFlipFit()` helper measures the target face's inner content wrapper +
  the face's own padding/border; faces have `overflow:hidden` (the backs' old
  internal `overflow-y:auto` was removed — the container fits the back
  instead); height transitions are disabled under `prefers-reduced-motion`.
  Reopening the popup on another row resets flip/height state
  (`popFit.reset()` in openPopup). Rapid flips within one transition window
  end correctly on the target face (generation guard).
- **Flip opacity rule** (transparency regression fixed 2026-11-20 — John: the
  flipped card showed the other side mirrored through blank areas): the v142
  flip-height change left the front face in the layout at full height,
  absolute and unclipped, below the shrunken flipped card, and
  `backface-visibility:hidden` alone let it paint mirrored through the back's
  blank area (confirmed: flipped GOOG card 225px tall while its front face
  stayed 727px tall). The fix: the shared flip-fit helper also
  VISIBILITY-hides the face turned away once the flip settles, and the back
  starts hidden — on the popup, compare cards, and mobile cards alike. The
  flip animation and height adjustment work exactly as before. Rule for every
  surface (including the chat lookup card, which uses the same front-absolute
  approach): a turned-away face must be `visibility:hidden` once the flip
  settles; `backface-visibility` alone is NOT sufficient.

## Mobile cards (mirror card1, built 2026-11-20 v138)
- ≤760px cards mirror the popup front: same header (no R40 header badges — R40
  lives in Health), RSI line, flags row, price block with sparkline, stacked
  full-width Valuation → Health → Sentiment lists (Sentiment stacked, not
  2-col), full-width 13F row, collapsed Analysis, tap-to-flip backs with
  uncapped call-outs (click-based so scrolling never flips; Analysis toggle
  never flips). Monthly: months-touching + month change. Tops: 🔺/🔶-sell flags.
- Desktop font bumps do NOT apply to mobile (mobile keeps its own sizes). Pill
  highlights, bold section labels and the back × position rules apply to both
  surfaces.
- Front-fit rule: the popup front must fit without an inner scroll at 1440×900
  (the NVDA front measured 953px vs 801px usable — spacing tightened to 788px
  with no font/content changes). After the 22:28 font bump + tightened front
  spacing, the tallest of all 284 card fronts measures 798px against the 801px
  usable height (tops-monthly V; GOOGL 797px) — every front fits with no modal
  scroll. (Pre-bump, GOOGL was 824px and did scroll — the tightening fixed a
  pre-existing overflow too.) Front and back faces share the same top padding —
  20px on the desktop popup (fixed 2026-11-21: the front had been squeezed to
  3px and the header sat flush against the top edge); compare cards 16px on
  both faces; mobile faces share one spacing rule.

## Chat lookup card (template, 2026-11-20; revised 2026-11-21)
- Mirrors the desktop popup front: same header, RSI line, flags row, price block (Vol on the day-change line), VALUATION / HEALTH as a fixed 2-column grid (`grid-template-columns: 1fr 1fr`, children `min-width:0`), SENTIMENT as a fixed 2-column grid the same way, full-width 13F row, collapsed Analysis, click-to-flip back with uncapped call-outs + news.
- The chat card's back keeps PROS/CONS stacked (phone widths) — the desktop popup's two-column back does not apply here. Flag pills appear on the back like the other surfaces.
- Inner label/value rows use `flex-wrap:wrap` so a value drops below its label instead of being cut off on narrow widths — this is what protects the Insiders pill, NOT a wrapping section layout.
- Do NOT use a wrapping (`flex-wrap`) section layout for the chat card: on phone widths the sections stack into one long single column (reported 2026-11-21 — "cards in chat so long now and not two column like before"). The wrapping layout was tried 2026-11-20 to fix a squeezed Insiders pill and was replaced by the wrapping inner rows above.
- Fonts follow the desktop popup sizes (v147: field rows 13.5px, second lines 12.5px, labels 12px, flag pills 13px (one step larger, 2026-11-21), price 18px, day change 14px, call-outs 16px, score pill 12.5px matching the Compare button). Canonical colors (see Highlights). Turned-away face `visibility:hidden` once the flip settles (see Flip back). Row spacing follows the desktop loosening (see Layout). Values render at weight 400 (regular); bold only for call-outs (price, pills, colored values) — same rule as the dashboard (2026-11-21). Section labels carry 3px above / 4px below like the dashboard.
- 13F follows the table's three-span shape (see Layout): manager regular weight 400 in the normal text color like the other values (since v153 — the table keeps bold ink), action word muted (never colored) grouped with its amount on the right as one unit ("TRIM −$289.3M"), amount colored; "Net" is a plain muted label outside the pill, only the amount inside. The chat cards sent before 2026-11-21 used the merged-span form (action word colored, "Net" inside the pill) — do not copy that form into new cards.
- P/E value wears the green/red highlight pill per pe_highlight (see Highlights), with a title tooltip naming both legs when the pcts exist; the second line reads "(26.2 High)" and the price line "vs High" like the dashboard.
- Narrow-column abbreviations (chat card only, 2026-11-21): the Margin Trend value drops "YoY" ("↓ −13.4pp") and the FCF YoY second line drops "YoY" ("(+13.7%)") — with the desktop +1px fonts these two rows are the longest in HEALTH and their values wrap below their labels on phone widths otherwise (reported 2026-11-21). The dashboard popup keeps the full "YoY" forms (its columns are wider).
- Avg P/E is always two rows ("Avg P/E 10y", "Avg P/E 15y") even when the windows coincide — never a collapsed "Avg P/E · 10y/15y" label (reported 2026-11-21; the collapsed label was a chat-only invention, the popup shows two rows).
- Fair value, FCF YoY coloring and Money flow apply to the chat card exactly as on the dashboard cards — the chat card must carry all three: (a) the FV line directly under the Beta line in the price block, with the |fv_pct| ≥ 50% dollar-value pill rule (see Fair value); (b) the FCF TTM second line colored like Revenue YoY — green at ≥ +30%, red at ≤ −10%, plain otherwise (see Highlights → FCF YoY; the chat-only "YoY"-dropping abbreviation above still applies to its text); (c) the Money flow button in the header next to the score pill, opening the Sankey as an expanding panel under the card (see Money flow — Sankey chart).

## Card-back news (pipeline live 2026-11-20; SCRAPPED 2026-12-10 — see Card-back TA at end)
- On the flip back, BELOW the call-outs, hairline above, "📰 Recent news" label.
  Same on the mobile card back.
- Up to 3 items from row.news: headline as a LINK to item.url (opens in a new
  tab; render as plain text when url is empty), one-line summary muted under it,
  provider + age on the same line ("Motley Fool · 2d ago").
- Empty state (news is []): "No major news in the last 7 days" (muted).
- Pipeline (news.py + refresh_news.py, Sun/Wed/Fri 07:30 cron): Yahoo headlines,
  last 7 days, video excluded. Since 2026-11-21 the picks are AI-judged, not
  keyword-ranked (John: "Judge them properly with AI scoring" — the old tier
  ranking filled slots with listicles, market roundups and ETF-flow stories):
  candidates are pre-filtered by the junk filter in news.is_junk (opinion
  pieces, ETF flows, market roundups dropped) and by tier (tier 0-1 company
  mentions first; tier 2 keyword-only only when fewer than 3 tier 0-1 items;
  tier 3 never), then scored 2/1/0 by the rubric in news_scoring.md — "is
  this a concrete event that could move the stock?" — one item per story,
  one per provider, max 3, fewer is fine. refresh_news.py runs in two
  phases (--fetch-only writes news_candidates.json; --apply-picks writes
  the judged picks and pushes). First judged run 2026-11-21: 738
  candidates, 205 picks, 137 tickers with news, 65 honestly empty.
  Company mention is matched on title + summary against the ticker and the
  distinctive words of the company name (GOOG/GOOGL also match "google", META
  also "facebook"). Each item: title, summary (≤140 chars), provider, pubDate,
  url. Chat lookups use the same judged path since 2026-11-26 (John's
  request): lookup_ticker.py stores `news_candidates` from fetch_candidates
  (plus an unjudged mirror in `news`), the chat agent judges them in-chat
  per news_scoring.md, and judge_lookup_news.py writes the picks back into
  `news` (both lookup files) before the card is built — the card's news is
  therefore always the judged picks, never the keyword ranking.

## Money flow — Sankey chart (added 2026-11-27, John's request)
- A **"Money flow" button** sits in the card header's right group — moved
  there from the card-front footer row on 2026-11-27 at John's request
  (in the footer it read as one control with the "Why this score ▸"
  toggle, though the two do different things — the toggle expands in
  place, the button opens an overlay; the header is where the card-level
  actions live). Placement per surface: desktop popup — in
  `.pop-head-right` next to the Compare button; compare cards — the
  same, in each card's header right group; mobile cards — in the header
  right group next to the score pill; chat lookup cards — next to the
  score pill. The card-front footer row carries ONLY the "Why this
  score ▸" Analysis toggle again. The button is a pill that matches the
  Compare button EXACTLY — same height, padding, font size/weight,
  border and border radius, vertically center-aligned with the other
  header items (the score pill was sized to the Compare button on the
  same rule, see Layout) — on the desktop popup and compare cards; on
  mobile it gets the same pill treatment beside the score pill. CN cards use the bilingual label
  **"Money flow 资金流"** (same convention as the CN Compare button).
  The button renders ONLY when the row carries a `sankey` field; no
  field, no button (never a disabled placeholder). Clicking it does
  NOT flip the card (stopPropagation, like the Analysis toggle and the ×).
- Tapping it opens the stock's **Sankey for its latest fiscal year**:
  Revenue → Cost of revenue → Gross profit → R&D / SG&A / Other operating
  costs → Operating income → (Interest & other) → Pre-tax income → Tax →
  Net income. Banks/financials (no cost-of-revenue/gross-profit/operating-
  income lines) get the simplified shape: Revenue → Operating expenses →
  Pre-tax income → Tax → Net income.
- Presentation: an OVERLAY on desktop (centered panel over the modal, wider
  than the card, ~860px max) and a FULL-SCREEN view on mobile (≤760px).
  Close via its ×, a backdrop tap, or Esc; on mobile the view replaces the
  card until closed. Header: "TICKER — where the money went, FY<year>" +
  a muted sub-line (fiscal year-end date · currency · values in billions).
  CN overlays are bilingual like the CN cards: the sub-line and every node
  label carry the Chinese alongside the English ("Gross profit 毛利润").
- Renderer: a JS port of the `sankey_demo.py` column layout (fixed columns
  by node id: rev 0; cogs/gp 1; rnd/sga/othop/opinc/oth/opex 2; pre/othexp 3;
  tax/net 4), drawn as SVG that scales to the container width — the overlay
  must never introduce horizontal scrolling. Node colors are the demo's
  fixed palette (revenue slate, costs rose/red, gross profit teal, operating
  income emerald, interest & other sky, pre-tax blue, tax amber, net income
  green); text uses the theme's text/muted variables like the rest of the
  card. Every node label shows the value and its % of revenue (Revenue
  itself has no %). When the node carries a `yoy` (see Data), it renders
  on its OWN line directly under the value line — "+18.2% YoY", CN
  "+18.2% 同比" — colored by FAVORABILITY: revenue/profit nodes (rev,
  gp, opinc, oth, pre, net) green when up and red when down; cost and
  tax nodes (cogs, rnd, sga, othop, opex, tax, othexp) inverted — up is
  red, down is green; a 0.0% YoY renders muted. (Own line, not appended
  to the value line: the value line already fills the inter-column gap,
  so an inline append would collide with the next column and clip at
  the right edge — as built in v189.) Nodes without a `yoy` show
  nothing extra (never a placeholder). Hover (desktop) / tap (mobile) on a band or node shows
  "Source → Target: $X.XB (Y% of revenue)" — ¥ for CNY rows — and a node's
  own title appends its YoY the same way. On mobile a tap
  on the chart must not flip the underlying card.
- Data: `row.sankey` = `{fy_end: "2026-01-31", ccy: "USD"|"CNY",
  nodes: [{id, label, label_zh, value, yoy?}], links: [{from, to, value}]}` —
  values in BILLIONS (3dp), built by `sankey.py` from yfinance's latest-FY
  annual `income_stmt`, cached 30 days. `yoy` is the node's signed %
  change vs the prior fiscal year (1dp): `sankey.py` runs the same
  balanced construction on the prior-year column of the same statement,
  matches nodes by id, and sets `yoy = (cur − prior) / prior × 100` only
  when the node exists in BOTH years and the prior-year value is > 0 —
  otherwise the key is absent (a node that appears or disappears between
  years, or whose prior value is ≤ 0, shows no YoY). Cache entries carry
  a `"ver"` marker (`sankey.SANKEY_VERSION`); entries without the current
  marker are treated as stale and recomputed. Construction guarantees balance:
  every intermediate node's inflow equals its outflow (integer-million
  arithmetic; residuals, never fudged totals — the one exception is the
  sub-0.5%-of-revenue interest gap folded into the Operating income →
  Pre-tax band, where the Pre-tax node keeps its reported value): Cost of revenue is
  the Revenue − Gross profit residual (validated against the reported
  line); "Other operating costs" is the Gross profit residual after R&D,
  SG&A and Operating income, shown as its own node ONLY when > 1% of
  revenue (otherwise folded into Operating income); "Interest & other" is
  the Pre-tax − Operating income gap — an inflow node when positive, an
  outflow node ("Interest & other expense") when negative, folded away
  when within ±0.5% of revenue; Net income is Pre-tax − Tax (the
  consolidated figure, minority interests included — that is what makes
  CN statements balance; it can differ slightly from the attributable
  net income shown elsewhere). When Yahoo drops the Tax Provision line
  entirely (AMZN), Tax is derived as the Pre-tax − Net income residual
  instead — reported figures only, balance stays exact.
- NO `sankey` field (and therefore no button) when: revenue is missing or
  ≤ 0; operating income, pre-tax income or net income is negative; the tax
  line is a benefit larger than 1% of revenue; or the statement cannot
  balance within tolerance (gross-profit identity off by > 1% of revenue,
  cost residual off by > 2%, reported net income off the Pre-tax − Tax
  residual by > 5% of pre-tax). ETFs and pre-revenue names simply have no
  field.
- Chat lookup cards carry the same button (in the header, next to the
  score pill) and field (lookup_ticker.py runs `sankey.add_sankey` in
  enrich_row); in chat the chart opens as an expanding panel under the
  card instead of an overlay.

## Fair value (added 2026-11-27, John's request; US only)
- Method — FAST Graphs style, computed by `pe_history.add_fair_value`:
  the fair P/E comes from EPS growth g, where g is a **log-linear
  regression fit** of ln(EPS) over the window's positive-EPS years
  (10y window preferred, ≥5 positive points; 5y fallback, ≥4 points;
  positive points must span ≥ ~70% of the window). Fair P/E by tier:
  g ≤ 5% → min(8.5 + 2g, 15) with **g floored at 0**; 5–15% → 15;
  ≥ 15% → g itself, **capped at 25**. Fair value = anchor EPS × fair
  P/E, where the anchor is the **current-year normalized EPS estimate**
  (Yahoo `earnings_estimate` 0y average; GAAP TTM EPS as fallback when
  the estimate is missing or non-positive). Row fields: `fv_growth`,
  `fv_window`, `fair_pe`, `fair_value`, `fv_pct` (signed % of price vs
  fair value), `fv_eps`, `fv_eps_src` ("est" / "gaap"). US rows only —
  China rows carry no FV fields. Rows without enough positive-EPS
  history carry no FV fields and show no FV line anywhere.
- TABLE (US): in the Score column, TWO stacked lines directly under the
  Beta line — "FV $233.28" on the first line, "(−36.0%)" on the second.
  The % is green when the price is under fair value, red when over.
  Values ≥ $1,000 drop the cents; |%| ≥ 200 renders as a whole number.
  The tooltip on the FV line carries the growth, window, fair P/E, and
  the anchor EPS with its source.
- CARDS (desktop popup, mobile, compare, chat lookup): a SINGLE FV line
  directly under the Beta line in the price block (under the sparkline)
  — "FV $233.28 (−36.0%)" on one line, same % coloring and number
  formatting as the table.
- **Display cap (John, 2026-12-09):** fv_pct above +300% renders as
  ">+300%" on every surface (table, cards, chat lookup, TA fundamentals
  line as "price >300% above fair value") — a trough anchor EPS makes
  the raw % explode (TSLA +2,697%) and the digits stop meaning
  anything. Display only: the raw `fv_pct` value in data/ledgers is
  unchanged (trader-flag LT variant and the pill rule read the raw
  value). The negative side is bounded by −100%, so no cap there.
  Python formatter: `pe_history.format_fv_pct`.
- **Pill rule (John, 2026-11-27):** when |fv_pct| ≥ 50%, the FV DOLLAR
  VALUE wears a pill — green pill when under fair value, red pill when
  over (the table's green/red pill colors). The % itself NEVER wears
  the pill; it stays plain colored text. Applies on the table and on
  every card surface.
- The US legend's FV line describes the normalized-estimate anchor
  (fair value = current-year normalized EPS estimate × a fair P/E set
  by regression-fit EPS growth) — keep the legend text in step with the
  anchor if the anchor ever changes.

## Watchlist tab (added 2026-11-26, John's request)
- Third group in the toggle: Bottoms | Tops | Watchlist. The list is John's
  SEPARATE display-only watchlist (`~/workspace/stocks/watchlist_tab.json`)
  — not the 12-name scan watchlist in watchlist.json; the Bollinger scans
  and alerts are untouched by it, and John declined the combined list.
- Data: `dashboard_data_watchlist.json` (feed global `__BOLLINGER_WATCHLIST__`),
  same file shape as the weekly file; rows under `stocks` with status
  "watch", built by `dump_watchlist_dashboard.py` via the lookup pipeline
  (full enrichment, weekly basis). Refreshed Sun/Wed/Fri as phase 0 of the
  bollinger-news-refresh cron, and on demand when John adds/removes a
  ticker in chat (edit watchlist_tab.json → dump → push; a newly added
  ticker's judged news is seeded from its lookup card so its back isn't
  empty until the next refresh). Reuse rule (John, 2026-11-26): the dump
  copies a ticker's weekly-tab row (Bottoms first, then Tops) instead of
  re-pulling it ONLY when that file's as_of is the latest close — Sunday
  runs reuse Saturday's rows for overlaps; Wed/Fri runs pull fresh.
- View: ONE flat section (no Touching/Near split, no Most-interesting
  strip, no screaming section), the weekly table layout (no Months
  touching column), same cards (popup + mobile + compare), search, sector
  filter and flag chips as Bottoms; the Weekly/Monthly period toggle is
  hidden in this view. Default sort Score desc, ties lowest P/E. Rows may
  lack `is_new` (no NEW badges here). Empty state when the list is empty:
  a line telling John to ask Strider to add stocks.

## Highlights (must match the table)
- Every rule below is a TABLE rule first. The desktop popup, the mobile cards,
  and the chat lookup card must implement each one identically — same thresholds,
  same colors, reusing the table's own CSS classes/variables. Never invent a new
  shade. The table's runtime passes (passPsPe, passCashDebt, etc.) apply these
  after every live-feed rebuild; the baked HTML alone does not show them.
- **P/E**: green pill (`.r40-pill-good`) when `pe_highlight` is "green", red pill
  (`.r40-neg-pill`) when "red", plain otherwise — the own-history-plus-sector
  highlight (2026-11-21; each leg cheap/expensive at ±25% vs its reference —
  see score_list.add_pe_highlight). Soft yellow `.pe-hl` ONLY when the P/E is
  missing (the "—" placeholder); the > 100 yellow was removed 2026-11-21 — a
  > 100 P/E is colored by pe_highlight instead. Tooltip on the value names
  both legs. ✓ in cards.
- **P/S**: bold warm amber `.ps-lead` (needs the class pair `ps-main ps-lead`)
  whenever P/E is missing or > 100 — the trigger is the P/E VALUE, not the
  P/E cell's color (since 2026-11-21 the P/E yellow applies only when P/E is
  missing, so the two no longer read as a pair). ✓ FIXED 2026-11-20
  (repair-authorized build, John approved): both card builders now apply the
  pair whenever P/E is missing or > 100.
- **Earnings surprise %**: green at ≥ +5%, red at ≤ −5%, plain otherwise; the
  3 quarter dots are colored per beat/miss. ✓ in cards.
- **Estimate revisions** (added 2026-12-09, John's request): % change in
  current-fiscal-year (0y) EPS consensus over 90 days (Yahoo `eps_trend`),
  fields `est_rev_pct` (1dp) / `est_rev_up` / `est_rev_down` (analyst
  revision counts, last 30 days) / `est_rev_state`. Pill: "Estimates ↑ +6%"
  green when pct > +2, "Estimates ↓ −9%" red when pct < −2, "Estimates →
  flat" muted within ±2. Placement: TABLE — Earnings column, line under the
  EPS surprise dots (surprise = past vs estimate, revisions = estimate
  moving); CARDS — Sentiment grid with Analysts/Target. Tooltip carries the
  counts ("forward EPS revised up 6% in 90 days · 18 up / 2 down"). Null
  state renders NOTHING (no pill, no line): backend nulls pct when the
  90-days-ago consensus is ≤ 0 (incl. zero-filled history, common for
  A-shares), on sign flip, or |pct| > 200. CN label bilingual:
  盈利预期上调 (up) / 盈利预期下调 (down) / 盈利预期持平 (flat); CN coverage
  thin by data, not by design — nulls are expected there. Display-only,
  never part of the score.
- **Revenue YoY**: green `.earn-rev-up` at ≥ +30%, red `.earn-rev-down` at
  ≤ −10%, plain otherwise. ✓ FIXED 2026-11-20 (repair-authorized build):
  both card builders now color it like the table's earnings cell.
- **FCF YoY** (added 2026-11-27, John): the FCF TTM second line colors like
  Revenue YoY — green at ≥ +30%, red at ≤ −10%, plain otherwise (text color,
  no pill). Applies to the table P/S & FCF cell and to cards, US and China.
  The FCF TTM value itself stays plain.
- **R40 (EBITDA and FCF variants)**: green pill when > 40, red pill when
  negative, plain 0–40 (`.r40-pill-good` / `.r40-neg-pill`). ✓ in cards.
- **Margin Trend**: green when up, red when down, MUTED when exactly flat
  (`.r40-trend-flat`). ✓ FIXED 2026-11-20 (repair-authorized build): the flat
  case now renders muted at normal weight (`.pop-muted`, mirroring
  `.r40-trend-flat`) instead of bold ink.
- **Cash / Debt**: green pill `.cd-hl .cd-cash` on cash when cash ≥ 2× debt;
  red pill `.cd-hl .cd-debt` on debt when debt ≥ 2× cash. ✓ FIXED 2026-11-20
  (repair-authorized build): cards now use the table's soft pills instead of
  text color only.
- **Cover**: green ≥ 3×, amber 1.5–3×, red < 1.5× (negative shown red). ✓ in
  cards (same colors and thresholds as the table's `.cd-cover-*` classes).
- **Insiders net**: green pill when net buying > +$5M, red pill when net
  selling < −$25M, plain otherwise. ✓ in cards.
- **13F net**: green pill when net buying, red pill when net selling. ✓ in cards.
- **Vol**: bold + soft yellow `.vol-hi` at UNROUNDED vol_ratio ≥ 2.0 (a ratio
  that merely displays as 2.0× does not qualify). ✓ in cards.
- **Beta** (added 2026-11-26, John's request): Yahoo's 5y monthly beta
  (`beta` field from fetch_fundamentals; absent for ETFs and a few names —
  render "—"). Placement differs by surface (John, 2026-11-26): in the TABLE
  it is a third line in the Score column under the RSI line ("Beta 2.25",
  label muted, value plain). On CARDS it sits directly UNDER THE SPARKLINE
  in the price block (it was briefly the sixth Sentiment item; John moved it
  under the chart line, cards only — the table kept the Score-column line).
  Highlight: bold + soft yellow (`.vol-hi` / `--pe-bg`, same treatment as
  Vol) when beta ≥ 1.5; plain otherwise. Display-only — never part of the
  score.
- **Score pill**: tier colors (Strongest/Solid/Mixed/Weak). ✓ in cards.
- **Health dots + quality score + Value pill** (John, 2026-12-08, final
  design same day): the SCORE answers "is the company good" — the seven
  Health dot families ARE the points (green 1, amber ½, red/hollow 0),
  raw /7 scaled to /10, tiers unchanged. Value/Backing/Sentiment legs
  left the score. Placement: TABLE — compressed 4-line stack (John approved mockup
  2026-12-08): score pill + Value pill side by side, Health dots
  (unlabeled) below, RSI · Beta one line, FV last; CARDS — same stack
  under FV in the price block; chat card same. Dot order: ROIC · Margins (gross-margin trend + EBITDA margin
  trend) · Cash (FCF margin, downgraded by FCF YoY < −30% or conversion
  < 0.5×) · Rule of 40 (FCF variant preferred) · Growth (revenue growth,
  downgraded by earnings miss < −10%) · Leverage (net debt/EBITDA, capped
  by high-debt/burning-cash flags and interest coverage) · Dilution
  (share-count flag + SBC % of revenue). Each dot green/amber/red by the
  fixed thresholds in `score_list._health_one`; missing/not-applicable
  (financials for most families) renders a hollow ○ scoring 0; absurd
  tiny-base values (R40 > 300, margin trend > 50pp, GM trend > 30pp) also
  go hollow. Tooltip = `health_tip` with every underlying number; CN rows
  append the Chinese line (`cn_scan.add_health_tip_zh`). **Value pill**
  (price-dependent, separate from score): Cheap (green) / Fair (amber) /
  Expensive (red) / Shrinking (brown, override below) / n/a, median of
  three independent reads (John,
  2026-12-08): (A) multiple vs normal — P/E vs own history ±25%,
  fallbacks in order: forward P/E > 40 guardrail (Expensive), P/E vs
  sector median ±25%, P/S vs sector median ±25%; (B) FCF yield
  (≥5% / 2–5% / <2%); (C) price vs growth — forward P/E vs
  growth-implied fair multiple clamp(growth, 8, 30) at ±25% bands,
  growth = fv_growth else revenue_growth (replaced the FV-gap read,
  which double-counted A). **Shrinking override** (John, 2026-12-09):
  revenue_growth < −2% turns a Fair/Cheap verdict into **Shrinking**
  (CN: 营收萎缩) — the PEG read is undefined on negative growth, so
  Fair/Cheap would mislead for a shrinking business (value trap);
  −2% aligns with the growth pill's ±2% Flat band (−2..0 stays
  Fair/Cheap); Expensive is unchanged. Tooltip carries "Revenue shrinking (X%) —
  no PEG read; multiple alone would read Fair/Cheap" (+ CN line).
  Needing ≥2 reads; fields
  `value_verdict`/`value_tip`/`ps_vs_sector_pct`/`pe_vs_sector_pct`/
  `fwd_pe_guardrail`/`peg_read`, CN bilingual tip. The page renders the
  feed's `value_verdict`/`value_tip` when present (single source of
  truth).
  Computed inside `add_scores`, so every scored row carries
  `health_dots`/`health_tip`/`health_vals`/`value_verdict`/`value_tip`.
  **Score n/a** (John, 2026-12-09): ≥4 of 7 dots hollow → `score_na`
  true (+ `score_missing` count) — the number measures missing data,
  not company quality (financials median 1/10 on 5.6/7 hollow), so
  surfaces render a grey "— n/a" pill instead of a Weak verdict;
  numeric score fields stay in the data for sorting/history, n/a
  rows sort last in backend rankings, tooltip carries "Insufficient
  comparable data (k/7 measures missing) — score not meaningful"
  (+ CN 可比数据不足…评分无意义).
- **RSI arrow**: green ↑ improving / red ↓ worsening / muted → flat. ✓ in cards.
- **vs High**: plain muted, NO color — confirm it stays plain on every
  surface. ✓ in cards.
- Exact hex values — CONFIRMED 2026-11-20 from the artifact CSS `:root`
  blocks (light / dark), read verbatim by inspection (declared values, not
  computed in a browser): `--pe-bg` #fdf0a6 / #6b5410 (P/E yellow AND Vol-hi
  yellow — same variable by design); `--ps-amber` #b45309 / #fbbf24; green
  pill bg `--r40-bg` #dcfce7 / #143527, text `--r40-ink` #166534 / #7ee2a8,
  border `--r40-line` #86efac / #2e6b4a; red pill bg `--r40-neg-bg` #fee2e2 /
  #3f1d1d, text `--r40-neg-ink` #991b1b / #fca5a5, border `--r40-neg-line`
  #fca5a5 / #991b1b; muted text `--muted` #5c6d7d / #9db0bf; amber cover
  `--amber-ink` #92400e / #fcd34d. Green/red TEXT on cards is `--r40-ink` /
  `--r40-neg-ink` (#166534 / #991b1b light), NOT #16a34a / #dc2626 — the chat
  lookup card used the latter two plus #fef3c7 for the yellow before this
  lookup; future chat cards must use the canonical values above.
- History: the v137 fix (2026-11-20) synced only R40, Insiders, and 13F pills;
  the four gaps above (P/S amber, Revenue YoY, Cash/Debt pill form, flat Margin
  Trend) were found by inspection 2026-11-20 after John asked why the card
  highlight still differed from the table. PLTR (P/E 108, revenue +96%) trips
  both wholly-missing rules, which made the mismatch obvious. All four gaps
  were fixed 2026-11-20 in a repair-authorized build (John approved "Fix all
  four"), verified in source against the table's own render code. The two
  in-page builders are duplicated implementations with no shared highlight
  code — a future fix should ideally extract one shared highlight helper so
  the next table rule cannot drift again.

## Data notes
- Popup shows ALL table data (verified 2026-11-20): surprise % + dots, FCF YoY,
  coverage, sparkline, 13F moves, insider counts, P/E at High — plus analysts,
  target, put/call (from the score legs, not table columns).
- No-wrap was tried and reverted: forcing nowrap clipped long values on narrow
  screens. Values wrap only between tokens; long %s are rounded instead.
- Row order note: P/S sits ABOVE Revenue YoY in Valuation (John, 2026-11-20).

## Compare mode (desktop popup, added 2026-11-20)
- Desktop only (≥761px): a "Compare" button sits in the popup front's header,
  in the right-aligned pill group (`.pop-head-right`); the header stays one
  line and the single-card front-fit rule is unchanged. Hidden at ≤760px;
  mobile cards unchanged.
- Clicking it opens a ticker picker INSIDE the modal: search input filtering
  the UNIQUE tickers across all four data arrays (live-fed first, baked
  fallback — the same sources the popup reads), matching ticker + company
  name, live as the user types. Each result shows ticker, name, and a tag per
  tab it appears on ("Weekly" / "Monthly" / "Tops · Weekly" / "Tops ·
  Monthly"). The currently open ticker is excluded. Esc (or the picker's ×,
  or a backdrop click) closes the picker back to the view it was opened from.
- Row selection for a ticker on multiple tabs: the SAME tab as the first card
  first; otherwise any weekly row over any monthly row, Bottoms over Tops
  within the same period.
- The pair renders side by side in the same modal, each card up to ~620px
  (pair up to 1280px), built by the DESKTOP popup builders (buildPopFront/
  buildPopBack) — the same two-column VALUATION/HEALTH lists, two-column
  SENTIMENT grid, flags row, 13F block, Analysis, and flip back (with
  two-column PROS/CONS) as the single card (2026-11-21, John: the compare
  layout looked different from the single card; the v141–v144 mobile-builder
  version was replaced). The two cards flip TOGETHER — flipping one flips
  both, in both directions (John, 2026-11-21; this overrides the v141
  independent-flips design). Each card's height still adjusts to its own back
  independently. The modal scrolls vertically as one unit (faces share a grid
  cell, so no face scrolls internally).
- Second card chrome: a "Change" button (reopens the picker) and its own ×
  (returns to the single-card view) in the front header's right group; the
  back header carries the × too. The second card carries NO tab tag in its
  header — the small muted tag naming its tab was REMOVED 2026-11-20 at John's
  request (the picker's result tags stay — they help choose which tab a ticker
  comes from). Backdrop click / Esc closes the whole modal (Esc closes an open
  picker first).
- Flip hints on compare cards read "Click card", not the mobile "Tap card".

## Outlier highlighting — REMOVED (2026-11-20)
- A "⚡ Outliers:" line under the flags row was mocked on ONDS and removed at John's
  request. Do not re-add it or propose in-row outlier highlighting unprompted.

## TA test popup — US-only trial (John, 2026-12-10)
Separate "TA test" entry beside existing US TA button; existing TA
popup canonical, CN unchanged until promotion. Simplified hierarchy
(verdict, context chips, Why incl. CMF inflow/outflow, Watch
exceptions, price-position bar without Trigger marker and scaled to
include all plotted levels incl. walls, two-column Levels with
wall/extreme-OI callouts, one muted context line), NO Detail section,
no click-to-expand. Full design in ta_spec.md §18.

## Card-back TA (John, 2026-12-10; supersedes Flip back + Card-back news)
- Every dashboard card flip (US+CN, Bottoms/Tops/Watchlist/special,
  desktop popup / mobile / compare) shows that stock's CURRENT TA
  on the back, same data and layout as the watchlist TA popup.
  No pros/cons, no news, no 3-day history/changes on the card back.
- Data: `dashboard_data_ta_cards.json` / `dashboard_data_cn_ta_cards.json`
  via `ta_cards.py` (ta_spec.md §33). Watchlist records reuse the
  daily TA feed; outside-watchlist TA refreshes only on existing
  scheduled dashboard pulls, never a new daily cadence.
- The news pull is stopped; stale `news` fields may remain in dump
  rows unused. News code is dormant, not deleted.

## Insider-average + sector-RS data contract (2026-12-10)

TA/feed/card records carry `insider_avg_buy_price_3m`,
`insider_buy_dollars_3m`, `insider_net_dollars_3m`,
`insider_buy_shares_3m`, `insider_dollars_partial` (CN values ¥,
normalized from `cn_insider_*` dashboard fields). Whale marker:
cluster-buying average first; otherwise insider average only when
net > 0 and buy value ≥ 1M local currency, 🐋 Bought $X (CN ¥).
Sector RS contract is exactly `sector_rs_pct`,
`sector_rs_rising`, `sector_benchmark` (US SPDR ETF; CN explicit
nulls — no honest broad benchmark history yet). Both annotation
only. See ta_spec.md §36–§37.

## Shelf S/R on TA surfaces (John, 2026-12-11)
Card-back TA and the TA popup show shelf support/resistance
(ta_spec.md §39): price-bar markers at shelf centers, levels
beyond ±40% as dashed off-scale end labels, broken levels
striped/✕, Levels boxes with zone lo–hi + kind tag + monthly
mark/age + next/broken lines + ATH distance. Records without
`sr` render as before; tactical levels never displayed.
US+CN in sync, CN bilingual.

## Intraweek developing rows (John, 2026-12-12)
- Wed/Fri intraweek runs merge developing TOUCHES (latest price through
  the closed-week band) into the four weekly dashboard files
  (US/CN × Bottoms/Tops) as full enriched rows via
  `intraweek_dashboard.py`, run by the intraweek crons after the warning
  check, followed by the feed push. Near (within 2%) names are NOT
  added — touches only; the near section stays confirmed-only.
- Developing rows carry `developing: true`, status "touch", and show a
  small "developing" pill (CN: "developing 形成中") beside the ticker on
  table + cards, distinct from the teal NEW badge. File metadata:
  `developing_count`, `developing_as_of`, `developing_tickers`.
- NEW (`is_new`) on first appearance in the file only (one-refresh
  semantics): still developing on the second intraweek run keeps the
  row, loses NEW; a name that stops touching is removed on that merge.
  Confirmed Saturday rows are the untouched base (confirmed wins, no
  duplicates). Saturday's dump overwrites wholesale — no developing
  residue; a name already shown developing gets no second NEW when it
  confirms, a name first touching Friday's session gets NEW Saturday.
- Counts, sections, filters, heatmap and derived lists
  (screaming/undervalued/oversold, tops equivalents) include developing
  rows like confirmed rows. Alert state/chat counts unchanged.
