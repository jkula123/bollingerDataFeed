# News scoring rubric — card-back news for the Bollinger dashboard

The dashboard shows up to 3 news items on each stock's card back. The
candidates come from Yahoo headlines via yfinance (`news.fetch_candidates`),
already pre-filtered: last 7 days only, no video, and the deterministic
junk filter in `news.is_junk` has removed opinion pieces ("Should you
buy..."), ETF flow stories, and market-wide roundups. What remains still
needs judgement — keyword matching cannot tell real news from commentary,
a passing mention from a story about the company, or three outlets
covering the same event.

This file is the single source of truth for that judgement. It is read by
the agent (or subagents) that score candidates on every news refresh
(Sun/Wed/Fri cron `bollinger-news-refresh`) and by the main agent when
judging lookup candidates in chat.

## The question

For each candidate, ask: **is this a concrete event that could move this
stock?** Score 2, 1, or 0.

### Score 2 — a real event (pick these first)

- Earnings report or guidance (actual numbers, a beat/miss, a raise/cut)
- Analyst upgrade/downgrade or a price-target change by a named firm
- Regulatory approval/rejection, trial results, FDA action
- Lawsuit filed, settlement, SEC/DOJ investigation or action
- Merger, acquisition, buyout offer, activist stake
- CEO/CFO departure, appointment, or a credible poaching report
- Product launch, recall, major contract win/loss
- Dividend change, buyback announcement, stock split
- Short-seller report, bankruptcy, default, data breach, outage
- A major customer/supplier event that directly hits this company's revenue

### Score 1 — relevant context (fill remaining slots with these)

- A sector event that genuinely affects the company (a rival's drug
  approval, a tariff on its inputs, a peer's earnings that read across)
- Credible analysis tied to a specific recent event with a concrete thesis
- Notable insider buying/selling or a large institutional move
- A company statement or interview that says something new

### Score 0 — not news (never pick)

- Opinion and advice: "should you buy", "3 reasons", "looks undervalued",
  "the stock I'd buy", "is X a buy" — anything whose point is a
  recommendation rather than an event
- Market-wide pieces and futures roundups, even if the company is named
- ETF/index fund flows and holdings changes
- Passing mentions: the company appears in a story about other companies
  (a sector roundup, a list, a comparison) without being the subject
- Items about a different company (a competitor, a customer) with no clear
  read-across to this stock — when in doubt, 0
- Duplicates: see below

## Picking the 3

1. Take all score-2 items first, most recent first, then score-1 items.
2. **One item per story.** If two or more candidates cover the same event
   (e.g. three outlets on the CEO poaching story), keep exactly one — the
   best provider (wire/broadly-read outlet over a content farm) or, if
   equal, the earliest. Score the rest 0 as duplicates.
3. **One item per provider** per stock. If the same provider has two
   qualifying items, keep the higher-scored (then most recent) one.
4. **Fewer than 3 is fine.** If only one item scores above 0, pick one.
   An honest single item beats two listicles. If nothing scores above 0,
   pick nothing — the card shows "No major news in the last 7 days".
5. Never invent or reword: pick by index into the candidates list.

## Worked examples (from the 2026-11-21 audit)

- NVDA, "Should You Forget Nvidia? 2 AI Stocks With More Room to 10x"
  (Motley Fool) — 0, opinion listicle. (Now dropped by the junk filter.)
- NVDA, "Stock market today: Dow, S&P 500, Nasdaq futures continue to
  sell-off..." — 0, market-wide roundup. (Now dropped by the junk filter.)
- MSFT, three GuruFocus "SPDR ... Adds Apple and Microsoft" stories — 0,
  ETF flows. (Now dropped by the junk filter.)
- ARM, "Nvidia reportedly approaches Arm CEO Rene Haas in search for
  Jensen Huang successor" (Proactive) — 2, exec change risk. The two
  Barchart items on the same story are duplicates — 0.
- MU, "Micron CEO's Nvidia message comes with warning for 2027"
  (TheStreet) — 2, CEO guidance warning.
- MU, TIKR and Motley Fool both on Nvidia's $111B/$390B supply
  commitments — the same story twice; keep one (2), the other is a
  duplicate (0).
- ALNY, "With FDA nod, Regeneron brings an RNAi drug to autoimmune
  disease" (BioPharma Dive) — 1 at most: a rival's approval in ALNY's
  field, a real competitive read-across, but not news about Alnylam.
  Pick only if fewer than 3 items score 2.
- ONDS, "Red Cat Plunges 34% After Revenue Miss... Ondas and
  AeroVironment Dip" (24/7 Wall St.) — 0, ONDS is a passing mention in
  a story about Red Cat.
- CBRS, "Culper Research short seller targeting Cerebras" (Barron's) —
  2, a short-seller report.

## Output format

Picks are written as JSON: `{"TICKER": [0, 2]}` — indices into that
ticker's candidates list in `news_candidates.json`, in display order
(best first). Every ticker in the candidates file must appear in the
picks file, with `[]` when nothing qualifies. `refresh_news.py
--apply-picks` validates indices, caps at 3 per ticker, and writes the
picked items (without the `tier` field) into the dashboard JSONs.
