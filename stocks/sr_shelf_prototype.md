# S/R redefinition prototype — weekly consolidation shelves + ATH/ATL

Prototype only (John, 2026-12-11): the live 20-bar daily S/R is unchanged. Prices/old levels from the current TA editions (as_of 2026-12-10); shelves from completed weekly bars only.

Algorithm: weekly bars (Yahoo `period=max`, split-adjusted, not dividend-adjusted); shelves from the last 260 completed weeks (~5y); fractal swing highs+lows pooled (pivot 3/3), greedy-clustered within 2% of the band mean, band = center ±1%; evidence = touches (pivots in band), weeks closing inside the band, volume share, last touch; score = touches×2 + min(weeks-in-band,20)/4 + 1 if touched within 26 weeks; strong = score ≥ 6. ATH/ATL from the full weekly series Yahoo returns (first-bar date stated — a truncated series is not a true all-time record).

## US

### NVDA  — $125.57 (as of 2026-12-10)
- Old (20-bar daily): support $124.50 · resistance $177.54
- Shelf support, nearest strong: $111.88–114.14 (ctr $113.01, -10.0%) t1 (H0/L1) w2, vol 1% last 2025-02-03 score 2.5 [weak]  ← no strong shelf; nearest shown
- Shelf support, strongest: $47.37–48.33 (ctr $47.85, -61.9%) t2 (H2/L0) w2, vol 1% last 2023-10-09 score 4.5 [weak]
- Shelf resistance, nearest strong: $188.01–191.80 (ctr $189.90, +51.2%) t2 (H0/L2) w7, vol 1% last 2026-07-27 score 6.8
- ATH $243.37 (week of 2026-10-05, -48.4% from price) · ATL $0.03 (week of 1999-04-26, +376613.8%) · series from 1999-01-18 (1456 weekly bars); shelf window 260 completed weeks, 32 shelves

### SPY  — $703.50 (as of 2026-12-10)
- Old (20-bar daily): support $686.75 · resistance $763.04
- Shelf support, nearest strong: $686.83–700.71 (ctr $693.77, -1.4%) t2 (H2/L0) w8, vol 3% last 2026-01-26 score 6.0
- Shelf support, strongest: $404.43–412.61 (ctr $408.52, -41.9%) t4 (H1/L3) w17, vol 7% last 2023-10-23 score 12.2
- Shelf resistance, nearest strong: $715.61–730.07 (ctr $722.84, +2.7%) t2 (H0/L2) w4, vol 1% last 2026-07-27 score 6.0
- Shelf resistance, strongest: $747.45–762.55 (ctr $755.00, +7.3%) t2 (H1/L1) w6, vol 1% last 2026-09-14 score 6.5
- ATH $781.62 (week of 2026-10-05, -10.0% from price) · ATL $42.81 (week of 1993-02-15, +1543.2%) · series from 1993-01-25 (1768 weekly bars); shelf window 260 completed weeks, 19 shelves

### QQQ  — $632.60 (as of 2026-12-10)
- Old (20-bar daily): support $606.23 · resistance $695.57
- Shelf support, nearest strong: $369.08–376.53 (ctr $372.81, -41.1%) t3 (H3/L0) w5, vol 2% last 2023-10-09 score 7.2
- Shelf support, strongest: $310.76–317.03 (ctr $313.90, -50.4%) t4 (H2/L2) w4, vol 2% last 2023-04-24 score 9.0
- Shelf resistance, nearest strong: $627.93–640.62 (ctr $634.27, +0.3%) t3 (H3/L0) w1, vol 0% last 2026-01-26 score 6.2
- ATH $762.86 (week of 2026-10-05, -17.1% from price) · ATL $19.76 (week of 2002-10-07, +3101.4%) · series from 1999-03-08 (1449 weekly bars); shelf window 260 completed weeks, 25 shelves

### CRM  — $169.42 (as of 2026-12-10)
- Old (20-bar daily): support $167.88 · resistance $220.00
- Shelf support, nearest strong: $162.98–166.27 (ctr $164.63, -2.8%) t3 (H1/L2) w11, vol 6% last 2026-05-11 score 8.8
- Shelf resistance, nearest strong: $191.70–195.58 (ctr $193.64, +14.3%) t5 (H4/L1) w6, vol 3% last 2026-04-20 score 11.5
- Shelf resistance, strongest: $265.16–270.52 (ctr $267.84, +58.1%) t7 (H6/L1) w8, vol 3% last 2026-08-31 score 17.0
- ATH $369.00 (week of 2024-12-02, -54.1% from price) · ATL $2.25 (week of 2004-08-16, +7429.8%) · series from 2004-06-21 (1173 weekly bars); shelf window 260 completed weeks, 22 shelves

### NOW  — $79.95 (as of 2026-12-10)
- Old (20-bar daily): support $83.00 · resistance $103.65
- Shelf support, nearest strong: $70.02–71.43 (ctr $70.72, -11.5%) t1 (H0/L1) w0, vol 0% last 2023-01-02 score 2.0 [weak]  ← no strong shelf; nearest shown
- Shelf resistance, nearest strong: $80.46–82.09 (ctr $81.28, +1.7%) t4 (H0/L4) w2, vol 1% last 2026-04-06 score 8.5
- Shelf resistance, strongest: $96.48–98.43 (ctr $97.45, +21.9%) t6 (H3/L3) w3, vol 2% last 2026-02-09 score 12.8
- ATH $239.62 (week of 2025-01-27, -66.6% from price) · ATL $4.52 (week of 2012-07-09, +1667.2%) · series from 2012-06-25 (755 weekly bars); shelf window 260 completed weeks, 24 shelves

### VZ  — $48.01 (as of 2026-12-10)
- Old (20-bar daily): support $45.08 · resistance $49.56
- Shelf support, nearest strong: $45.10–46.01 (ctr $45.55, -5.1%) t3 (H2/L1) w5, vol 2% last 2025-08-18 score 7.2
- Shelf support, strongest: $38.40–39.17 (ctr $38.79, -19.2%) t9 (H2/L7) w12, vol 5% last 2026-01-19 score 21.0
- Shelf resistance, nearest strong: $50.91–51.94 (ctr $51.43, +7.1%) t5 (H3/L2) w8, vol 3% last 2026-09-14 score 13.0
- ATH $62.50 (week of 1999-10-04, -23.2% from price) · ATL $7.31 (week of 1983-12-26, +557.0%) · series from 1983-11-21 (2247 weekly bars); shelf window 260 completed weeks, 15 shelves

### CELH  — $34.83 (as of 2026-12-10)
- Old (20-bar daily): support $27.59 · resistance $36.05
- Shelf support, nearest strong: $33.77–34.45 (ctr $34.11, -2.1%) t3 (H3/L0) w4, vol 3% last 2026-11-02 score 8.0
- Shelf resistance, nearest strong: $35.69–36.41 (ctr $36.05, +3.5%) t3 (H2/L1) w2, vol 1% last 2026-08-24 score 7.5
- ATH $99.62 (week of 2024-03-11, -65.0% from price) · ATL $0.05 (week of 2011-08-08, +74535.2%) · series from 2007-01-22 (1038 weekly bars); shelf window 260 completed weeks, 28 shelves

### NEXT  — $6.13 (as of 2026-12-10)
- Old (20-bar daily): support $5.66 · resistance $6.83
- Shelf support, nearest strong: $5.60–5.71 (ctr $5.65, -7.7%) t2 (H0/L2) w9, vol 3% last 2026-10-19 score 7.2
- Shelf resistance, nearest strong: $6.35–6.48 (ctr $6.41, +4.6%) t5 (H4/L1) w7, vol 3% last 2025-12-08 score 11.8
- ATH $20.00 (week of 2017-07-24, -69.3% from price) · ATL $1.12 (week of 2020-05-11, +449.8%) · series from 2015-06-15 (600 weekly bars); shelf window 260 completed weeks, 26 shelves

### ASML  — $1,247.01 (as of 2026-12-10)
- Old (20-bar daily): support $1,235.10 · resistance $1,563.46
- Shelf support, nearest strong: $930.32–949.12 (ctr $939.72, -24.6%) t3 (H1/L2) w4, vol 2% last 2025-11-17 score 7.0
- Shelf support, strongest: $682.85–696.65 (ctr $689.75, -44.7%) t5 (H2/L3) w11, vol 4% last 2025-07-28 score 12.8
- Shelf resistance, nearest strong: $1,235.63–1,260.59 (ctr $1,248.11, +0.1%) t1 (H0/L1) w0, vol 0% last 2026-03-30 score 2.0 [weak]  ← no strong shelf; nearest shown
- Shelf resistance, strongest: $1,866.08–1,903.77 (ctr $1,884.92, +51.2%) t2 (H2/L0) w1, vol 0% last 2026-09-28 score 5.2 [weak]
- ATH $1,999.96 (week of 2026-06-29, -37.6% from price) · ATL $2.37 (week of 1995-03-13, +52423.6%) · series from 1995-03-13 (1657 weekly bars); shelf window 260 completed weeks, 28 shelves

### NVO  — $40.57 (as of 2026-12-10)
- Old (20-bar daily): support $37.75 · resistance $42.30
- Shelf support, nearest strong: $36.48–37.22 (ctr $36.85, -9.2%) t1 (H0/L1) w2, vol 2% last 2026-10-05 score 3.5 [weak]  ← no strong shelf; nearest shown
- Shelf resistance, nearest strong: $42.90–43.77 (ctr $43.33, +6.8%) t3 (H1/L2) w4, vol 2% last 2026-11-02 score 8.0
- Shelf resistance, strongest: $51.80–52.84 (ctr $52.32, +29.0%) t3 (H1/L2) w9, vol 3% last 2026-07-27 score 9.2
- ATH $148.15 (week of 2024-06-24, -72.6% from price) · ATL $0.09 (week of 1987-10-19, +46937.7%) · series from 1981-04-27 (2381 weekly bars); shelf window 260 completed weeks, 32 shelves

## CN

### 601888.SS 中国中免 — ¥53.78 (as of 2026-12-10)
- Old (20-bar daily): support ¥47.31 · resistance ¥52.26
- Shelf support, nearest strong: ¥49.71–50.71 (ctr ¥50.21, -6.6%) t1 (H0/L1) w4, vol 1% last 2026-07-13 score 4.0 [weak]  ← no strong shelf; nearest shown
- Shelf resistance, nearest strong: ¥54.05–55.14 (ctr ¥54.59, +1.5%) t5 (H2/L3) w5, vol 2% last 2026-11-02 score 12.2
- ATH ¥403.78 (week of 2021-02-15, -86.7% from price) · ATL ¥7.47 (week of 2009-11-02, +619.5%) · series from 2009-10-12 (895 weekly bars); shelf window 260 completed weeks, 25 shelves

### 300450.SZ 先导智能 — ¥27.63 (as of 2026-12-10)
- Old (20-bar daily): support ¥24.36 · resistance ¥32.01
- Shelf support, nearest strong: ¥26.81–27.35 (ctr ¥27.08, -2.0%) t1 (H0/L1) w8, vol 2% last 2026-10-19 score 5.0 [weak]  ← no strong shelf; nearest shown
- Shelf resistance, nearest strong: ¥38.71–39.49 (ctr ¥39.10, +41.5%) t3 (H2/L1) w5, vol 1% last 2026-10-05 score 8.2
- ATH ¥88.80 (week of 2021-11-08, -68.9% from price) · ATL ¥1.46 (week of 2015-05-18, +1791.7%) · series from 2015-05-18 (603 weekly bars); shelf window 260 completed weeks, 28 shelves

### 000725.SZ 京东方A — ¥4.38 (as of 2026-12-10)
- Old (20-bar daily): support ¥4.12 · resistance ¥4.85
- Shelf support, nearest strong: ¥4.28–4.37 (ctr ¥4.32, -1.3%) t5 (H5/L0) w16, vol 5% last 2026-04-20 score 14.0
- Shelf support, strongest: ¥3.98–4.06 (ctr ¥4.02, -8.3%) t8 (H6/L2) w27, vol 6% last 2025-05-12 score 21.0
- Shelf resistance, nearest strong: ¥4.48–4.57 (ctr ¥4.52, +3.3%) t5 (H5/L0) w5, vol 2% last 2026-03-02 score 11.2
- ATH ¥13.12 (week of 2008-01-14, -66.6% from price) · ATL ¥1.19 (week of 2005-07-11, +267.1%) · series from 2001-01-08 (1352 weekly bars); shelf window 260 completed weeks, 15 shelves

## Reading + recommendation (prototype v2)

What the sample shows:

- Range-bound / mean-reverting names get exactly what John
  asked for: VZ support shelf $45.10–46.01 (3 touches, 5 weeks
  in band) and resistance $50.91–51.94 (5 touches); 000725.SZ
  support ¥4.28–4.37 (5 touches, 16 weeks in band, 5% of 5y
  volume) vs the old ¥4.12 single-bar low. CELH, NEXT, CRM,
  SPY all have a strong shelf within ~8% on both sides.
- Flipped shelves tell the right story: NOW price $79.95 sits
  below the old $83.00 "support"; the shelf read says the
  $80.46–82.09 band (4 touches) is now resistance overhead.
- Trending or fallen names often have NO strong shelf near
  price, and the nearest strong one can be absurdly far as a
  trading level: QQQ support −41%, ASML support −25%, NVDA
  resistance +51%, 300450.SZ resistance +42%. That is honest —
  price is in a zone with no consolidation history — but as
  THE support/resistance it would break buy-area proximity,
  reward/risk and trigger logic downstream.
- "Strongest shelf" is dominated by ancient range-bound eras
  (SPY $408 shelf from 2023 scores 12.2; VZ $38.79 scores
  21.0). The recency bonus (+1) is too weak to demote them.
  Strongest is context, not a level.
- ATH distance is the useful extreme (NVDA −48% from ATH,
  601888.SS −87%); ATL % is meaningless for old listings.
  Yahoo weekly `period=max` reaches listing era for every
  sample name (first bars 1981–2015), so no truncation caveat
  fired here — the first-bar date stays in the output for
  names where it would.

Recommendation for phase two, pending John's call:

1. **Nearest strong shelf as the structural S/R**, but only
   when within a stated distance cap (suggest 15–20%): beyond
   the cap, fall back to the nearest shelf of any strength
   (flagged weak) or keep the old 20-bar daily level as the
   tactical level, with the shelf shown as structural context.
   A pure shelf replacement makes support −41% away on QQQ,
   which no downstream rule survives.
2. **Lookback 5 years (260 weeks)** is right: 3 years would
   lose the 2023 shelves that still matter (SPY $408, VZ
   $38.79); longer mostly adds ancient bands that dominate
   "strongest" without helping nearest.
3. Add **recency decay** to the score in phase two so a
   3-touch shelf from 2023 does not outrank a 2-touch shelf
   from this year.
4. Keep ATH (+ distance) as the ultimate overhead reference
   when price is above every shelf; ATL only as context.

Open questions for John: distance cap value; whether the old
20-bar level stays as "tactical" alongside shelf "structural"
levels, or shelves replace it outright where they exist within
the cap; score threshold for "strong" (6 here).

## V2 — nearest decently strong (John's ground-truth refinement)

Rules: nearest candidate clearing the strength bar (score ≥ 6.5; score = touches×2 + min(weeks-in-band,24)/3 + recency 1, plus big-move-origin / gap / ATH / ATL candidates), NO distance cap. Wide current consolidation (≥26w suffix episode, closes in a ≤32% band, sideways, ≥2 tests each bound) → S/R are the range bounds, interior shelves skipped. Fast big move (≥35% in ≤10w, no base since) → shelves run through in the move are skipped, the move origin is the level. A shelf price closed through (price across the band, ≥4 of last 8 weekly closes on the old side) is labeled broken and is not the S/R on that side. Unfilled weekly gaps ≥4% are candidates, marked [gap].

### US

#### NVDA  — $125.57 (as of 2026-12-10, mode nearest-strong)
- Old (20-bar daily): support $124.50 · resistance $177.54
- Support: $116.65–121.97 (ctr $121.97, -2.9%) [gap] score 9.6 — unfilled weekly gap +4.6% 2025-05-12
- Resistance: $173.07–186.64 (ctr $173.07, +37.8%) [gap] score 12.0 — unfilled weekly gap -7.3% 2026-11-09
  - skipped nearer: $125.59–128.13 (ctr $126.86, +1.0%) [shelf] score 2.7 — t1 (H0/L1) w2 last 2024-12-16 (run through in the big move, no base since)
  - skipped nearer: $129.95–132.57 (ctr $131.26, +4.5%) [shelf] score 2.7 — t1 (H1/L0) w2 last 2024-08-26 (run through in the big move, no base since)
  - skipped nearer: $140.68–143.52 (ctr $142.10, +13.2%) [shelf] score 6.3 — t2 (H2/L0) w7 last 2025-02-17 (run through in the big move, no base since)
  - skipped nearer: $151.48–154.54 (ctr $153.01, +21.9%) [shelf] score 4.0 — t2 (H2/L0) w0 last 2025-01-06 (run through in the big move, no base since)
- ATH $243.37 (-48.4%) · ATL $0.03 (+376613.8%)

#### SPY  — $703.50 (as of 2026-12-10, mode nearest-strong)
- Old (20-bar daily): support $686.75 · resistance $763.04
- Support: $686.83–700.71 (ctr $693.77, -1.4%) [shelf] score 6.7 — t2 (H2/L0) w8 last 2026-01-26
- Resistance: $747.45–762.55 (ctr $755.00, +7.3%) [shelf] score 7.0 — t2 (H1/L1) w6 last 2026-09-14
  - skipped nearer: $715.61–730.07 (ctr $722.84, +2.7%) [shelf] score 6.3 — t2 (H0/L2) w4 last 2026-07-27 (too weak)
- ATH $781.62 (-10.0%) · ATL $42.81 (+1543.2%)

#### QQQ  — $632.60 (as of 2026-12-10, mode nearest-strong)
- Old (20-bar daily): support $606.23 · resistance $695.57
- Support: $369.08–376.53 (ctr $372.81, -41.1%) [shelf] score 7.7 — t3 (H3/L0) w5 last 2023-10-09
  - skipped nearer: $576.21–587.85 (ctr $582.03, -8.0%) [shelf] score 5.3 — t2 (H1/L1) w4 last 2025-11-17 (too weak)
  - skipped nearer: $550.04–561.16 (ctr $555.60, -12.2%) [shelf] score 3.0 — t1 (H0/L1) w3 last 2026-03-30 (too weak)
  - skipped nearer: $534.58–545.38 (ctr $539.98, -14.6%) [shelf] score 4.3 — t2 (H2/L0) w1 last 2025-02-17 (too weak)
  - skipped nearer: $496.59–506.63 (ctr $501.61, -20.7%) [shelf] score 4.3 — t2 (H1/L1) w1 last 2025-01-13 (too weak)
- Resistance: $762.86 (ctr $762.86, +20.6%) [ATH] score 10.0 — ATH week of 2026-10-05
  - skipped nearer: $627.93–640.62 (ctr $634.27, +0.3%) [shelf] score 6.3 — t3 (H3/L0) w1 last 2026-01-26 (too weak)
  - skipped nearer: $654.53–667.75 (ctr $661.14, +4.5%) [shelf] score 3.7 — t1 (H0/L1) w2 last 2026-07-27 (too weak)
  - skipped nearer: $686.25–700.12 (ctr $693.18, +9.6%) [shelf] score 6.0 — t2 (H0/L2) w3 last 2026-09-14 (too weak)
  - skipped nearer: $734.20–749.03 (ctr $741.62, +17.2%) [shelf] score 6.0 — t2 (H2/L0) w3 last 2026-08-17 (too weak)
- ATH $762.86 (-17.1%) · ATL $19.76 (+3101.4%)

#### CRM  — $169.42 (as of 2026-12-10, mode nearest-strong)
- Old (20-bar daily): support $167.88 · resistance $220.00
- Support: $162.98–166.27 (ctr $164.63, -2.8%) [shelf] score 9.7 — t3 (H1/L2) w11 last 2026-05-11
- Resistance: $191.70–195.58 (ctr $193.64, +14.3%) [shelf] score 12.0 — t5 (H4/L1) w6 last 2026-04-20
  - skipped nearer: $172.82–176.32 (ctr $174.57, +3.0%) [shelf] score 3.3 — t1 (H0/L1) w4 last 2026-02-23 (too weak)
  - skipped nearer: $177.05–180.63 (ctr $178.84, +5.6%) [shelf] score 4.0 — t1 (H1/L0) w6 last 2023-01-30 (too weak)
  - skipped nearer: $182.60–186.28 (ctr $184.44, +8.9%) [shelf] score 5.0 — t1 (H0/L1) w9 last 2022-02-21 (too weak)
- ATH $369.00 (-54.1%) · ATL $2.25 (+7429.8%)

#### NOW  — $79.95 (as of 2026-12-10, mode nearest-strong)
- Old (20-bar daily): support $83.00 · resistance $103.65
- Support: none clearing the bar
  - skipped nearer: $70.02–71.43 (ctr $70.72, -11.5%) [shelf] score 2.0 — t1 (H0/L1) w0 last 2023-01-02 (too weak)
  - skipped nearer: $66.73–68.07 (ctr $67.40, -15.7%) [shelf] score 2.0 — t1 (H0/L1) w0 last 2022-10-10 (too weak)
- Resistance: $157.61–160.79 (ctr $159.20, +99.1%) [shelf] score 12.0 — t5 (H4/L1) w3 last 2026-10-19; big-move origin -50% in 6w
  - skipped nearer: $80.46–82.09 (ctr $81.28, +1.7%) [shelf] score 8.7 — t4 (H0/L4) w2 last 2026-04-06 (broken level, labeled separately)
  - skipped nearer: $85.15–86.87 (ctr $86.01, +7.6%) [shelf] score 7.0 — t3 (H2/L1) w3 last 2023-04-24 (run through in the big move, no base since)
  - skipped nearer: $88.50–90.28 (ctr $89.39, +11.8%) [shelf] score 5.0 — t1 (H0/L1) w6 last 2026-06-22 (run through in the big move, no base since)
  - skipped nearer: $90.61–92.45 (ctr $91.53, +14.5%) [shelf] score 5.3 — t1 (H0/L1) w7 last 2026-07-20 (run through in the big move, no base since)
- Broken support overhead: $80.46–82.09 (ctr $81.28, +1.7%) [broken support] score 8.7 — t4 (H0/L4) w2 last 2026-04-06
- ATH $239.62 (-66.6%) · ATL $4.52 (+1667.2%)

#### VZ  — $48.01 (as of 2026-12-10, mode nearest-strong)
- Old (20-bar daily): support $45.08 · resistance $49.56
- Support: $45.10–46.01 (ctr $45.55, -5.1%) [shelf] score 7.7 — t3 (H2/L1) w5 last 2025-08-18
  - skipped nearer: $47.21–48.16 (ctr $47.68, -0.7%) [shelf] score 6.0 — t2 (H1/L1) w6 last 2025-03-10 (too weak)
- Resistance: $50.91–51.94 (ctr $51.43, +7.1%) [shelf] score 13.7 — t5 (H3/L2) w8 last 2026-09-14
  - skipped nearer: $47.21–48.16 (ctr $47.68, -0.7%) [shelf] score 6.0 — t2 (H1/L1) w6 last 2025-03-10 (too weak)
  - skipped nearer: $48.47–49.45 (ctr $48.96, +2.0%) [shelf] score 3.7 — t1 (H1/L0) w5 last 2026-05-25 (too weak)
- ATH $62.50 (-23.2%) · ATL $7.31 (+557.0%)

#### CELH  — $34.83 (as of 2026-12-10, mode range)
- Old (20-bar daily): support $27.59 · resistance $36.05
- Support: $26.16–28.48 (ctr $26.99, -22.5%) [range lower bound] score 17.4 — 37w range 26.75–35.25 closes since 2026-03-23, 12 low tests; bound shelves t5
  - skipped nearer: $32.05–32.69 (ctr $32.37, -7.1%) [shelf] score 7.0 — t2 (H1/L1) w9 last 2025-05-05 (interior of range)
  - skipped nearer: $31.12–31.75 (ctr $31.43, -9.8%) [shelf] score 3.3 — t1 (H1/L0) w4 last 2023-03-27 (interior of range)
- Resistance: $33.77–34.45 (ctr $34.11, -2.1%) [range upper bound] score 8.3 — 37w range, 9 high tests; bound shelf t3 (H3/L0) w4 last 2026-11-02
- ATH $99.62 (-65.0%) · ATL $0.05 (+74535.2%)

#### NEXT  — $6.13 (as of 2026-12-10, mode nearest-strong)
- Old (20-bar daily): support $5.66 · resistance $6.83
- Support: $5.60–5.71 (ctr $5.65, -7.7%) [shelf] score 8.0 — t2 (H0/L2) w9 last 2026-10-19
  - skipped nearer: $6.13–6.25 (ctr $6.19, +1.0%) [shelf] score 5.0 — t1 (H0/L1) w9 last 2024-12-16 (too weak)
  - skipped nearer: $5.98–6.10 (ctr $6.04, -1.5%) [shelf] score 6.3 — t1 (H0/L1) w10 last 2026-07-27 (too weak)
- Resistance: $6.35–6.48 (ctr $6.41, +4.6%) [shelf] score 12.3 — t5 (H4/L1) w7 last 2025-12-08
- ATH $20.00 (-69.3%) · ATL $1.12 (+449.8%)

#### ASML  — $1,247.01 (as of 2026-12-10, mode nearest-strong)
- Old (20-bar daily): support $1,235.10 · resistance $1,563.46
- Support: $1,163.78–1,211.22 (ctr $1,211.22, -2.9%) [gap] score 9.1 — unfilled weekly gap +4.1% 2026-01-05
  - skipped nearer: $1,235.63–1,260.59 (ctr $1,248.11, +0.1%) [shelf] score 2.0 — t1 (H0/L1) w0 last 2026-03-30 (too weak)
- Resistance: $1,266.22–1,404.93 (ctr $1,266.22, +1.5%) [gap] score 12.0 — unfilled weekly gap +11.0% 2026-11-23
- ATH $1,999.96 (-37.6%) · ATL $2.37 (+52423.6%)

#### NVO  — $40.57 (as of 2026-12-10, mode nearest-strong)
- Old (20-bar daily): support $37.75 · resistance $42.30
- Support: none clearing the bar
  - skipped nearer: $36.48–37.22 (ctr $36.85, -9.2%) [shelf] score 3.7 — t1 (H0/L1) w2 last 2026-10-05 (too weak)
  - skipped nearer: $35.49–36.21 (ctr $35.85, -11.6%) [shelf] score 2.3 — t1 (H0/L1) w1 last 2026-03-02 (too weak)
  - skipped nearer: $34.77–35.47 (ctr $35.12, -13.4%) [shelf] score 2.0 — t1 (H0/L1) w0 last 2026-03-30 (too weak)
- Resistance: $42.90–43.77 (ctr $43.33, +6.8%) [shelf] score 8.3 — t3 (H1/L2) w4 last 2026-11-02
  - skipped nearer: $40.59–41.41 (ctr $41.00, +1.1%) [shelf] score 4.0 — t1 (H0/L1) w3 last 2026-06-08 (too weak)
- ATH $148.15 (-72.6%) · ATL $0.09 (+46937.7%)

### CN

#### 601888.SS 中国中免 — ¥53.78 (as of 2026-12-10, mode nearest-strong)
- Old (20-bar daily): support ¥47.31 · resistance ¥52.26
- Support: none clearing the bar
  - skipped nearer: ¥49.71–50.71 (ctr ¥50.21, -6.6%) [shelf] score 4.3 — t1 (H0/L1) w4 last 2026-07-13 (too weak)
  - skipped nearer: ¥47.61–48.57 (ctr ¥48.09, -10.6%) [shelf] score 3.0 — t1 (H0/L1) w0 last 2026-10-12 (too weak)
- Resistance: ¥54.05–55.14 (ctr ¥54.59, +1.5%) [shelf] score 12.7 — t5 (H2/L3) w5 last 2026-11-02
- ATH ¥403.78 (-86.7%) · ATL ¥7.47 (+619.5%)

#### 300450.SZ 先导智能 — ¥27.63 (as of 2026-12-10, mode nearest-strong)
- Old (20-bar daily): support ¥24.36 · resistance ¥32.01
- Support: ¥16.35–17.40 (ctr ¥17.40, -37.0%) [gap] score 11.4 — unfilled weekly gap +6.4% 2024-09-30
  - skipped nearer: ¥26.81–27.35 (ctr ¥27.08, -2.0%) [shelf] score 5.7 — t1 (H0/L1) w8 last 2026-10-19 (too weak)
  - skipped nearer: ¥26.21–26.74 (ctr ¥26.47, -4.2%) [shelf] score 4.7 — t2 (H1/L1) w2 last 2024-03-18 (too weak)
  - skipped nearer: ¥25.48–26.00 (ctr ¥25.74, -6.8%) [shelf] score 3.7 — t1 (H1/L0) w5 last 2025-06-23 (too weak)
  - skipped nearer: ¥24.75–25.25 (ctr ¥25.00, -9.5%) [shelf] score 3.3 — t1 (H1/L0) w4 last 2025-03-03 (too weak)
- Resistance: ¥38.71–39.49 (ctr ¥39.10, +41.5%) [shelf] score 8.7 — t3 (H2/L1) w5 last 2026-10-05
  - skipped nearer: ¥27.88–28.44 (ctr ¥28.16, +1.9%) [shelf] score 2.3 — t1 (H1/L0) w1 last 2024-11-18 (too weak)
  - skipped nearer: ¥28.62–29.20 (ctr ¥28.91, +4.6%) [shelf] score 5.7 — t2 (H1/L1) w2 last 2026-09-07 (too weak)
  - skipped nearer: ¥29.90–30.51 (ctr ¥30.20, +9.3%) [shelf] score 6.0 — t2 (H0/L2) w3 last 2026-07-20 (too weak)
  - skipped nearer: ¥33.82–34.50 (ctr ¥34.16, +23.6%) [shelf] score 3.7 — t1 (H0/L1) w5 last 2023-04-24 (too weak)
- ATH ¥88.80 (-68.9%) · ATL ¥1.46 (+1791.7%)

#### 000725.SZ 京东方A — ¥4.38 (as of 2026-12-10, mode nearest-strong)
- Old (20-bar daily): support ¥4.12 · resistance ¥4.85
- Support: ¥4.28–4.37 (ctr ¥4.32, -1.3%) [shelf] score 15.3 — t5 (H5/L0) w16 last 2026-04-20
- Resistance: ¥4.48–4.57 (ctr ¥4.52, +3.3%) [shelf] score 11.7 — t5 (H5/L0) w5 last 2026-03-02
- ATH ¥13.12 (-66.6%) · ATL ¥1.19 (+267.1%)

### Ground-truth verification (John's readings)

- CELH: support ctr $26.99 [range lower bound], resistance ctr $34.11 [range upper bound] — John's ≈27 / ≈34 ✓. Interior $32.37 shelf skipped.
- VZ: support $45.10–46.01, resistance $50.91–51.94 — unchanged from v1 ✓ ($47.68 shelf skipped-weak, score 6.0 < 6.5 bar).
- NOW: broken support $80.46–82.09 overhead, resistance $157.61–160.79 (ctr $159.20, +99.1%, big-move origin −50% in 6w) ✓. Support below: none clearing the bar (nearest weak $70.72).

### Ambiguous / bar-sensitive sample names

- QQQ resistance = ATH $762.86 (+20.6%) only because the at-price $634.27 shelf scores 6.3, just under the 6.5 bar. Lowering the bar to 6.0 would pick it — but would also break VZ (support would become the $47.68 shelf). The bar is calibrated on VZ; QQQ is the cost.
- SPY resistance $755.00 skips the $722.84 shelf (score 6.3, too weak) — same bar sensitivity.
- NVDA resistance is a [gap] edge at $173.07 (unfilled −7.3% weekly gap, 2026-11-09), nearer than the ATH/big-move origin $243.37. Gap levels are not run-through-skipped; if John wants origin to outrank gaps, NVDA resistance becomes $243.37.
- ASML both sides are [gap] picks (support edge $1,211.22, resistance edge $1,266.22); the nearest strong shelf support is $939.72. 300450.SZ support is a [gap] edge at ¥17.40 (−37%) with all nearer shelves weak. These stand or fall on whether gap levels count.
- NOW / NVO / 601888.SS support: none clearing the bar — nearest weak shelves shown instead of a far ATL. Whether 'none' is acceptable output, or nearest-weak should be shown labeled weak, is John's call.
- CRM resistance $193.64 stands only because the big-move origin window is ≤10w (its −37% decline from the $267.84 shelf took 13w). At ≤13w CRM resistance would jump to $267.84, skipping the strong $193.64 shelf — the origin-speed threshold is doing real work here.

## V3 — John's rulings: gaps count, bands, layered levels, 3y lookback

Changes from v2: lookback 156 completed weeks (3y; 104w/2y tested and breaks more — VZ becomes a false 104w range, 300450.SZ loses both sides); ATH/ATL still all-time. Fractal pivots 2/2 (3/3 missed QQQ's repeated ~700-706 weekly lows and NVO's fragmented bound shelves). At-price shelves (band contains price) are not S/R. Zone-test bonus: +1 per distinct approach-and-reverse episode, capped +3. Range detection widened to closes in a <=45% band, >=26w, start/end within 15% (NVO post-crash base). Bollinger bands (weekly 20 upper/lower + monthly 20 upper/lower; mid bands excluded — they pick by default in trends) are candidates only when respected in >=3 distinct episodes in the last 52w/24m, marked [band]; a shelf within 2% of a band level gets +2 confluence. Broken shelves are labeled, not excluded (exclusion only via fast big-move run-through). Layered output: nearest + next level each side. Slow big-move origins (<=16w) are layered candidates without run-through skipping (CRM ruling).

### US

#### NVDA  — $125.57 (as of 2026-12-10, mode nearest-strong, window 2023-12-11..2026-11-30)
- Old (20-bar daily): support $124.50 · resistance $177.54
- Support: $116.65–121.97 (ctr $121.97, -2.9%) [gap] score 9.6 — unfilled weekly gap +4.6% 2025-05-12
- Next support: $96.11–98.05 (ctr $97.08, -22.7%) [shelf] score 7.0 — t2 (H2/L0) w0 last 2024-03-25, 3 test episodes
- Resistance: $137.68 (ctr $137.68, +9.6%) [band] score 7.0 — weekly lower band, respected 4 episodes
- Next resistance: $173.07–186.64 (ctr $173.07, +37.8%) [gap] score 12.0 — unfilled weekly gap -7.3% 2026-11-09
  - skipped nearer: $130.21–132.85 (ctr $131.53, +4.7%) [shelf] score 7.7 — t2 (H1/L1) w2 last 2024-11-25, 5 test episodes (run through in the big move, no base since)
  - skipped nearer: $134.79–137.51 (ctr $136.15, +8.4%) [shelf] score 9.0 — t1 (H1/L0) w6 last 2024-07-08; weekly lower band confluence, 4 test episodes (run through in the big move, no base since)
- Broken support overhead: $162.53–165.81 (ctr $164.17, +30.7%) [broken support] score 4.7 — t2 (H0/L2) w2 last 2026-03-30
- ATH $243.37 (-48.4%) · ATL $0.03 (+376613.8%)

#### SPY  — $703.50 (as of 2026-12-10, mode nearest-strong, window 2023-12-11..2026-11-30)
- Old (20-bar daily): support $686.75 · resistance $763.04
- Support: $684.52–698.34 (ctr $691.43, -1.7%) [shelf] score 12.3 — t3 (H2/L1) w10 last 2026-11-16, 2 test episodes
- Next support: $664.49–677.91 (ctr $671.20, -4.6%) [shelf] score 6.7 — t1 (H0/L1) w5 last 2025-12-15, 3 test episodes
- Resistance: $711.53 (ctr $711.53, +1.1%) [band] score 7.0 — weekly lower band, respected 4 episodes
- Next resistance: $715.61–730.07 (ctr $722.84, +2.7%) [shelf] score 8.3 — t2 (H0/L2) w4 last 2026-07-27; weekly lower band confluence
- Broken support overhead: $715.61–730.07 (ctr $722.84, +2.7%) [broken support] score 6.3 — t2 (H0/L2) w4 last 2026-07-27
- ATH $781.62 (-10.0%) · ATL $42.81 (+1543.2%)

#### QQQ  — $632.60 (as of 2026-12-10, mode nearest-strong, window 2023-12-11..2026-11-30)
- Old (20-bar daily): support $606.23 · resistance $695.57
- Support: $597.22–609.29 (ctr $603.26, -4.6%) [shelf] score 11.0 — t2 (H0/L2) w9 last 2026-11-16, 6 test episodes
- Next support: $576.21–587.85 (ctr $582.03, -8.0%) [shelf] score 8.3 — t2 (H1/L1) w4 last 2025-11-17, 5 test episodes
- Resistance: $689.39–703.32 (ctr $696.36, +10.1%) [shelf] score 8.7 — t3 (H0/L3) w2 last 2026-09-14, 1 test episodes
- Next resistance: $735.46–750.32 (ctr $742.89, +17.4%) [shelf] score 11.3 — t3 (H3/L0) w4 last 2026-08-17, 4 test episodes
  - skipped nearer: $654.53–667.75 (ctr $661.14, +4.5%) [shelf] score 4.7 — t1 (H0/L1) w2 last 2026-07-27, 1 test episodes (too weak)
- Broken support overhead: $654.53–667.75 (ctr $661.14, +4.5%) [broken support] score 3.7 — t1 (H0/L1) w2 last 2026-07-27
- ATH $762.86 (-17.1%) · ATL $19.76 (+3101.4%)

#### CRM  — $169.42 (as of 2026-12-10, mode nearest-strong, window 2023-12-11..2026-11-30)
- Old (20-bar daily): support $167.88 · resistance $220.00
- Support: $162.29–165.56 (ctr $163.93, -3.2%) [shelf] score 10.0 — t2 (H0/L2) w3 last 2026-05-11; weekly lower band confluence, 4 test episodes
- Next support: $161.13 (ctr $161.13, -4.9%) [band] score 6.8 — weekly lower band, respected 3 episodes
- Resistance: $191.62–195.50 (ctr $193.56, +14.2%) [shelf] score 6.3 — t1 (H1/L0) w4 last 2026-04-20, 5 test episodes
- Next resistance: $209.55–213.79 (ctr $211.67, +24.9%) [shelf] score 8.7 — t2 (H1/L1) w2 last 2026-06-01, 3 test episodes
  - skipped nearer: $172.82–176.32 (ctr $174.57, +3.0%) [shelf] score 5.3 — t1 (H0/L1) w1 last 2026-02-23, 3 test episodes (too weak)
- Broken support overhead: $172.82–176.32 (ctr $174.57, +3.0%) [broken support] score 2.3 — t1 (H0/L1) w1 last 2026-02-23
- ATH $369.00 (-54.1%) · ATL $2.25 (+7429.8%)

#### NOW  — $79.95 (as of 2026-12-10, mode nearest-strong, window 2023-12-11..2026-11-30)
- Old (20-bar daily): support $83.00 · resistance $103.65
- Support: none clearing the bar
- Next support: none clearing the bar
- Resistance: $156.43–159.59 (ctr $158.01, +97.6%) [shelf] score 16.0 — t5 (H3/L2) w6 last 2026-10-19, 7 test episodes
- Next resistance: $160.35–163.59 (ctr $161.97, +102.6%) [shelf] score 12.7 — t3 (H3/L0) w5 last 2024-07-01; weekly upper band confluence, 7 test episodes
  - skipped nearer: $80.43–82.05 (ctr $81.24, +1.6%) [shelf] score 2.0 — t1 (H0/L1) w0 last 2026-04-06 (run through in the big move, no base since)
  - skipped nearer: $84.59–86.29 (ctr $85.44, +6.9%) [shelf] score 2.0 — t1 (H0/L1) w0 last 2026-05-11 (run through in the big move, no base since)
  - skipped nearer: $88.50–90.28 (ctr $89.39, +11.8%) [shelf] score 4.3 — t1 (H0/L1) w1 last 2026-06-22, 1 test episodes (run through in the big move, no base since)
  - skipped nearer: $90.61–92.45 (ctr $91.53, +14.5%) [shelf] score 4.7 — t1 (H0/L1) w2 last 2026-07-20, 1 test episodes (run through in the big move, no base since)
- Broken support overhead: $80.43–82.05 (ctr $81.24, +1.6%) [broken support] score 2.0 — t1 (H0/L1) w0 last 2026-04-06
- ATH $239.62 (-66.6%) · ATL $4.52 (+1667.2%)

#### VZ  — $48.01 (as of 2026-12-10, mode nearest-strong, window 2023-12-11..2026-11-30)
- Old (20-bar daily): support $45.08 · resistance $49.56
- Support: $45.31–46.22 (ctr $45.77, -4.7%) [shelf] score 11.0 — t3 (H3/L0) w6 last 2025-08-18, 5 test episodes
- Next support: $44.01–44.89 (ctr $44.45, -7.4%) [shelf] score 18.7 — t5 (H3/L2) w14 last 2026-06-01, 6 test episodes
  - skipped nearer: $46.89–47.83 (ctr $47.36, -1.4%) [shelf] score 5.7 — t1 (H1/L0) w5 last 2025-03-10, 2 test episodes (too weak)
- Resistance: $48.39–49.37 (ctr $48.88, +1.8%) [shelf] score 13.3 — t4 (H3/L1) w4 last 2026-07-27, 5 test episodes
- Next resistance: $51.31 (ctr $51.31, +6.9%) [band] score 7.0 — monthly upper band, respected 4 episodes
- Broken resistance below: $46.89–47.83 (ctr $47.36, -1.4%) [broken resistance] score 3.7 — t1 (H1/L0) w5 last 2025-03-10
- ATH $62.50 (-23.2%) · ATL $7.31 (+557.0%)

#### CELH  — $34.83 (as of 2026-12-10, mode range, window 2023-12-11..2026-11-30)
- Old (20-bar daily): support $27.59 · resistance $36.05
- Support: $25.18–28.48 (ctr $26.75, -23.2%) [range lower bound] score 20.7 — 37w range 26.75-35.25 closes since 2026-03-23; bound shelves t7
- Next support: none clearing the bar
  - skipped nearer: $31.23–31.87 (ctr $31.55, -9.4%) [shelf] score 3.0 — t1 (H0/L1) w3 last 2024-09-02 (interior of range)
  - skipped nearer: $29.97–30.57 (ctr $30.27, -13.1%) [shelf] score 3.3 — t1 (H1/L0) w4 last 2025-01-06 (interior of range)
- Resistance: $32.37–36.33 (ctr $34.20, -1.8%) [range upper bound] score 32.6 — 37w range 26.75-35.25 closes since 2026-03-23; bound shelves t13
- Next resistance: $39.41–40.21 (ctr $39.81, +14.3%) [shelf] score 9.7 — t3 (H2/L1) w2 last 2025-12-15, 3 test episodes
- ATH $99.62 (-65.0%) · ATL $0.05 (+74535.2%)

#### NEXT  — $6.13 (as of 2026-12-10, mode nearest-strong, window 2023-12-11..2026-11-30)
- Old (20-bar daily): support $5.66 · resistance $6.83
- Support: $5.98–6.10 (ctr $6.04, -1.5%) [shelf] score 6.7 — t1 (H0/L1) w2 last 2026-07-27, 7 test episodes
- Next support: $5.65 (ctr $5.65, -7.8%) [band] score 7.2 — weekly lower band, respected 5 episodes
- Resistance: $6.34–6.47 (ctr $6.40, +4.5%) [shelf] score 7.7 — t2 (H1/L1) w2 last 2025-12-08, 6 test episodes
- Next resistance: $6.63–6.76 (ctr $6.69, +9.2%) [shelf] score 9.7 — t3 (H1/L2) w2 last 2026-04-13, 6 test episodes
- ATH $20.00 (-69.3%) · ATL $1.12 (+449.8%)

#### ASML  — $1,247.01 (as of 2026-12-10, mode nearest-strong, window 2023-12-11..2026-11-30)
- Old (20-bar daily): support $1,235.10 · resistance $1,563.46
- Support: $1,163.78–1,211.22 (ctr $1,211.22, -2.9%) [gap] score 9.1 — unfilled weekly gap +4.1% 2026-01-05
- Next support: $1,053.54–1,074.83 (ctr $1,064.19, -14.7%) [shelf] score 9.7 — t3 (H3/L0) w5 last 2025-10-06, 2 test episodes
- Resistance: $1,266.22–1,404.93 (ctr $1,266.22, +1.5%) [gap] score 12.0 — unfilled weekly gap +11.0% 2026-11-23
- Next resistance: $1,521.25–1,551.98 (ctr $1,536.61, +23.2%) [shelf] score 10.0 — t3 (H2/L1) w0 last 2026-07-27, 3 test episodes
- Broken support overhead: $1,263.35–1,288.87 (ctr $1,276.11, +2.3%) [broken support] score 2.7 — t1 (H0/L1) w2 last 2026-03-09
- ATH $1,999.96 (-37.6%) · ATL $2.37 (+52423.6%)

#### NVO  — $40.57 (as of 2026-12-10, mode range, window 2023-12-11..2026-11-30)
- Old (20-bar daily): support $37.75 · resistance $42.30
- Support: $34.77–38.13 (ctr $36.39, -10.3%) [range lower bound] score 12.3 — 44w range 36.04-50.43 closes since 2026-02-02; bound shelves t4
- Next support: none clearing the bar
- Resistance: $47.74–52.94 (ctr $50.32, +24.0%) [range upper bound] score 12.7 — 44w range 36.04-50.43 closes since 2026-02-02; bound shelves t4
- Next resistance: $56.43–57.57 (ctr $57.00, +40.5%) [shelf] score 6.0 — t1 (H0/L1) w3 last 2025-04-21, 5 test episodes
  - skipped nearer: $40.59–41.41 (ctr $41.00, +1.1%) [shelf] score 4.0 — t1 (H0/L1) w3 last 2026-06-08 (interior of range)
  - skipped nearer: $42.88–43.74 (ctr $43.31, +6.8%) [shelf] score 10.3 — t4 (H1/L3) w4 last 2026-11-02 (interior of range)
  - skipped nearer: $44.65–45.55 (ctr $45.10, +11.2%) [shelf] score 4.7 — t2 (H0/L2) w2 last 2025-11-03 (interior of range)
- ATH $148.15 (-72.6%) · ATL $0.09 (+46937.7%)

### CN

#### 601888.SS 中国中免 — ¥53.78 (as of 2026-12-10, mode nearest-strong, window 2023-12-04..2026-11-30)
- Old (20-bar daily): support ¥47.31 · resistance ¥52.26
- Support: ¥49.71–50.71 (ctr ¥50.21, -6.6%) [shelf] score 7.3 — t1 (H0/L1) w4 last 2026-07-13, 4 test episodes
- Next support: ¥47.61–48.57 (ctr ¥48.09, -10.6%) [shelf] score 7.0 — t1 (H0/L1) w0 last 2026-10-12; weekly lower band confluence, 2 test episodes
- Resistance: ¥54.05–55.14 (ctr ¥54.59, +1.5%) [shelf] score 15.7 — t5 (H2/L3) w5 last 2026-11-02, 4 test episodes
- Next resistance: ¥58.89–60.08 (ctr ¥59.49, +10.6%) [shelf] score 17.0 — t6 (H2/L4) w3 last 2026-07-27, 4 test episodes
- ATH ¥403.78 (-86.7%) · ATL ¥7.47 (+619.5%)

#### 300450.SZ 先导智能 — ¥27.63 (as of 2026-12-10, mode nearest-strong, window 2023-12-04..2026-11-30)
- Old (20-bar daily): support ¥24.36 · resistance ¥32.01
- Support: ¥26.72–27.26 (ctr ¥26.99, -2.3%) [shelf] score 9.7 — t3 (H2/L1) w2 last 2026-10-19, 2 test episodes
- Next support: ¥26.36 (ctr ¥26.36, -4.6%) [band] score 6.8 — weekly lower band, respected 3 episodes
- Resistance: ¥34.73–35.43 (ctr ¥35.08, +27.0%) [shelf] score 7.0 — t1 (H1/L0) w3 last 2026-11-02, 4 test episodes
- Next resistance: ¥35.52–36.24 (ctr ¥35.88, +29.9%) [shelf] score 6.0 — t1 (H1/L0) w0 last 2026-08-10, 3 test episodes
  - skipped nearer: ¥27.88–28.44 (ctr ¥28.16, +1.9%) [shelf] score 4.0 — t1 (H1/L0) w0 last 2024-11-18, 2 test episodes (too weak)
  - skipped nearer: ¥28.73–29.31 (ctr ¥29.02, +5.0%) [shelf] score 4.3 — t1 (H0/L1) w1 last 2026-09-07, 1 test episodes (too weak)
  - skipped nearer: ¥30.20–30.80 (ctr ¥30.50, +10.4%) [shelf] score 5.7 — t1 (H0/L1) w2 last 2026-07-20, 2 test episodes (too weak)
- Broken support overhead: ¥28.73–29.31 (ctr ¥29.02, +5.0%) [broken support] score 3.3 — t1 (H0/L1) w1 last 2026-09-07
- ATH ¥88.80 (-68.9%) · ATL ¥1.46 (+1791.7%)

#### 000725.SZ 京东方A — ¥4.38 (as of 2026-12-10, mode nearest-strong, window 2023-12-04..2026-11-30)
- Old (20-bar daily): support ¥4.12 · resistance ¥4.85
- Support: ¥4.27–4.36 (ctr ¥4.32, -1.4%) [shelf] score 18.0 — t6 (H5/L1) w9 last 2026-04-20, 8 test episodes
- Next support: ¥4.09–4.18 (ctr ¥4.13, -5.6%) [shelf] score 25.3 — t8 (H2/L6) w16 last 2026-11-16, 10 test episodes
- Resistance: ¥4.42–4.50 (ctr ¥4.46, +1.8%) [shelf] score 10.3 — t2 (H2/L0) w10 last 2024-12-23, 9 test episodes
- Next resistance: ¥4.53–4.62 (ctr ¥4.58, +4.5%) [shelf] score 8.0 — t2 (H2/L0) w3 last 2026-03-02, 9 test episodes
- ATH ¥13.12 (-66.6%) · ATL ¥1.19 (+267.1%)

### Ground-truth verification (John's readings)

- CELH: support ctr $26.75, resistance ctr $34.20 [range bounds] — John's ≈27 / ≈34 ✓.
- VZ: support $45.31–46.22 (ctr $45.77) ✓ vs John's $45.10–46.01. Resistance does NOT reproduce: first resistance is now the $48.39–49.37 shelf (ctr $48.88, 2/2 pivots t4, 5 test episodes); John's $50.91–51.94 is the NEXT level, as weekly upper band $51.31 [band]. Flagged for John's judgment — the 48.88 zone is real overhead supply in the 3y window, but it is not what he read.
- NOW: broken support $80.43–82.05 overhead, resistance ctr $158.01 (zone $156.43–159.59) — John's broken ≈81 / resistance ≈159 ✓. Origin pivot Oct-2026, inside the 3y window.
- NVO: range mode. Support zone $34.77–38.13 (ctr $36.39) contains John's $36.13; resistance zone $47.74–52.94 (ctr $50.32) contains John's $50.50 ✓. What they are: bounds of the 44w post-crash base (closes $36.04–50.43 since 2026-02-02; Mar+Oct double-bottom lows ≈36, Jun–Jul ceiling highs ≈50.5–52.1). $36.13 is NOT a band value (weekly lower $35.08, monthly lower $29.12); $50.50 ≈ weekly upper band $49.82 / monthly mid $49.83 confluence. V2 missed because range detection was too narrow (32% band / 10% sideways) and bound shelves fragmented into single-touch bands.
- QQQ: resistance zone $689.39–703.32 (ctr $696.36) contains John's $702.85 ✓ — bottom of the May–Oct 2026 consolidation (weekly lows repeatedly 700–706). V2 missed because 3/3 fractals produced only 2 pivots there (score 6.0 < 6.5 bar) and the at-price $634 shelf blocked the read. 2/2 pivots + zone tests + at-price exclusion fix it generally.
- CRM: resistance shelf ctr $193.56 first ✓, next $211.67 shelf; big-move origin $267.84 (-37% in 13w) is the third layer, not next — John's 'shelf first, origin next' holds in spirit, with one more shelf between.

### Band picks and remaining ambiguous cases

- [band] first picks: NVDA resistance $137.68 weekly lower band (price below it), SPY resistance $711.53 weekly lower band. Both are 'band overhead after a break' reads; shelf/gap levels are next. For John's judgment whether bands should outrank nearer shelves/gaps.
- NEXT support ctr $6.04 shelf (t1 + 7 test episodes) ahead of weekly lower band $5.65; v2 support was $5.65. Test-episode bonus may be too generous for single-touch shelves.
- NOW next resistance $161.97 is arguably the same zone as $158.01 (distinct-level threshold 1.5%).
- Range widening (45% band / 15% sideways) is calibrated on CELH+NVO in this sample; only those two names trigger range mode at 156w.

### Lookback: 3y vs 5y vs 2y

156w chosen. 104w breaks more (false VZ range, 300450.SZ none/none, NOW origin shelf thins). Vs 5y v2, nearest-level changes: QQQ support $372.81→$603.26 and resistance ATH→$696.36 (right — nearer consolidation now detected); CRM support/resistance same zones; 601888.SS support none→$50.21, 300450.SZ support gap ¥17.40→shelf ¥26.99 and resistance ¥39.10→¥35.08 (right — nearer levels clear with test evidence); NVDA/SPY resistance become [band] picks (judgment call above); VZ resistance $51.43→$48.88 (flagged, does not match John's read); NEXT support $5.65→$6.04 (flagged).

## V4 / final — band condition (flat + neutral middle band)

John's rulings on v3: VZ first resistance 48.88 shelf acceptable (51.31 band zone next); NEXT support 6.04 correct; Bollinger bands may only be S/R if the middle band (20 SMA) is flat and neutral. Mechanical rule: flat = |20-SMA change| <= 2.0% over the last 8 completed weeks (weekly bands) / 4 completed months (monthly bands); neutral = price %B in [0.25, 0.75] (within 1 sigma of the mid band — oscillating around a flat mid, not trending away or pressing an outer band). Both must hold; the gate applies to band candidates and to the shelf band-confluence bonus. Everything else as v3 (156w lookback, nearest decently strong, range bounds, broken labels, gaps, origins, layered next levels, ATH/ATL all-time).

### US

#### NVDA  — $125.57 (as of 2026-12-10, mode nearest-strong, window 2023-12-11..2026-11-30)
- Mid-band state: weekly mid 202.11, slope -5.59%, price -37.9% vs mid, %B -0.09, flat=False, neutral=False → no; monthly mid 183.36, slope +9.52%, price -31.5% vs mid, %B -0.0, flat=False, neutral=False → no
- Old (20-bar daily): support $124.50 · resistance $177.54
- Support: $116.65–121.97 (ctr $121.97, -2.9%) [gap] score 9.6 — unfilled weekly gap +4.6% 2025-05-12
- Next support: $96.11–98.05 (ctr $97.08, -22.7%) [shelf] score 7.0 — t2 (H2/L0) w0 last 2024-03-25, 3 test episodes
- Resistance: $173.07–186.64 (ctr $173.07, +37.8%) [gap] score 12.0 — unfilled weekly gap -7.3% 2026-11-09
- Next resistance: $240.94–245.80 (ctr $243.37, +93.8%) [ATH / big-move origin] score 12.8 — -48% move in 8w from 2026-10-05
  - skipped nearer: $130.21–132.85 (ctr $131.53, +4.7%) [shelf] score 7.7 — t2 (H1/L1) w2 last 2024-11-25, 5 test episodes (run through in the big move, no base since)
  - skipped nearer: $134.79–137.51 (ctr $136.15, +8.4%) [shelf] score 7.0 — t1 (H1/L0) w6 last 2024-07-08, 4 test episodes (run through in the big move, no base since)
  - skipped nearer: $140.68–143.52 (ctr $142.10, +13.2%) [shelf] score 9.3 — t2 (H2/L0) w7 last 2025-02-17, 6 test episodes (run through in the big move, no base since)
  - skipped nearer: $151.48–154.54 (ctr $153.01, +21.9%) [shelf] score 7.0 — t2 (H2/L0) w0 last 2025-01-06, 3 test episodes (run through in the big move, no base since)
- Broken support overhead: $162.53–165.81 (ctr $164.17, +30.7%) [broken support] score 4.7 — t2 (H0/L2) w2 last 2026-03-30
- ATH $243.37 (-48.4%) · ATL $0.03 (+376613.8%)

#### SPY  — $703.50 (as of 2026-12-10, mode nearest-strong, window 2023-12-11..2026-11-30)
- Mid-band state: weekly mid 755.06, slope -0.26%, price -6.8% vs mid, %B -0.09, flat=True, neutral=False → no; monthly mid 688.40, slope +5.17%, price +2.2% vs mid, %B 0.56, flat=False, neutral=True → no
- Old (20-bar daily): support $686.75 · resistance $763.04
- Support: $684.52–698.34 (ctr $691.43, -1.7%) [shelf] score 12.3 — t3 (H2/L1) w10 last 2026-11-16, 2 test episodes
- Next support: $664.49–677.91 (ctr $671.20, -4.6%) [shelf] score 6.7 — t1 (H0/L1) w5 last 2025-12-15, 3 test episodes
- Resistance: $715.61–730.07 (ctr $722.84, +2.7%) [shelf] score 6.3 — t2 (H0/L2) w4 last 2026-07-27
- Next resistance: $747.64–762.75 (ctr $755.19, +7.3%) [shelf] score 11.0 — t3 (H2/L1) w6 last 2026-09-14, 2 test episodes
- Broken support overhead: $715.61–730.07 (ctr $722.84, +2.7%) [broken support] score 6.3 — t2 (H0/L2) w4 last 2026-07-27
- ATH $781.62 (-10.0%) · ATL $42.81 (+1543.2%)

#### QQQ  — $632.60 (as of 2026-12-10, mode nearest-strong, window 2023-12-11..2026-11-30)
- Mid-band state: weekly mid 700.57, slope -2.71%, price -9.7% vs mid, %B 0.04, flat=False, neutral=False → no; monthly mid 629.33, slope +6.74%, price +0.5% vs mid, %B 0.51, flat=False, neutral=True → no
- Old (20-bar daily): support $606.23 · resistance $695.57
- Support: $597.22–609.29 (ctr $603.26, -4.6%) [shelf] score 11.0 — t2 (H0/L2) w9 last 2026-11-16, 6 test episodes
- Next support: $576.21–587.85 (ctr $582.03, -8.0%) [shelf] score 8.3 — t2 (H1/L1) w4 last 2025-11-17, 5 test episodes
- Resistance: $689.39–703.32 (ctr $696.36, +10.1%) [shelf] score 8.7 — t3 (H0/L3) w2 last 2026-09-14, 1 test episodes
- Next resistance: $735.46–750.32 (ctr $742.89, +17.4%) [shelf] score 11.3 — t3 (H3/L0) w4 last 2026-08-17, 4 test episodes
  - skipped nearer: $654.53–667.75 (ctr $661.14, +4.5%) [shelf] score 4.7 — t1 (H0/L1) w2 last 2026-07-27, 1 test episodes (too weak)
- Broken support overhead: $654.53–667.75 (ctr $661.14, +4.5%) [broken support] score 3.7 — t1 (H0/L1) w2 last 2026-07-27
- ATH $762.86 (-17.1%) · ATL $19.76 (+3101.4%)

#### CRM  — $169.42 (as of 2026-12-10, mode nearest-strong, window 2023-12-11..2026-11-30)
- Mid-band state: weekly mid 217.68, slope +8.91%, price -22.2% vs mid, %B 0.07, flat=False, neutral=False → no; monthly mid 226.31, slope -6.84%, price -25.1% vs mid, %B 0.11, flat=False, neutral=False → no
- Old (20-bar daily): support $167.88 · resistance $220.00
- Support: $162.29–165.56 (ctr $163.93, -3.2%) [shelf] score 8.0 — t2 (H0/L2) w3 last 2026-05-11, 4 test episodes
- Next support: none clearing the bar
- Resistance: $191.62–195.50 (ctr $193.56, +14.2%) [shelf] score 6.3 — t1 (H1/L0) w4 last 2026-04-20, 5 test episodes
- Next resistance: $209.55–213.79 (ctr $211.67, +24.9%) [shelf] score 8.7 — t2 (H1/L1) w2 last 2026-06-01, 3 test episodes
  - skipped nearer: $172.82–176.32 (ctr $174.57, +3.0%) [shelf] score 5.3 — t1 (H0/L1) w1 last 2026-02-23, 3 test episodes (too weak)
- Broken support overhead: $172.82–176.32 (ctr $174.57, +3.0%) [broken support] score 2.3 — t1 (H0/L1) w1 last 2026-02-23
- ATH $369.00 (-54.1%) · ATL $2.25 (+7429.8%)

#### NOW  — $79.95 (as of 2026-12-10, mode nearest-strong, window 2023-12-11..2026-11-30)
- Mid-band state: weekly mid 121.37, slope +1.06%, price -34.1% vs mid, %B 0.02, flat=True, neutral=False → no; monthly mid 144.25, slope -8.94%, price -44.6% vs mid, %B 0.1, flat=False, neutral=False → no
- Old (20-bar daily): support $83.00 · resistance $103.65
- Support: none clearing the bar
- Next support: none clearing the bar
- Resistance: $156.43–159.59 (ctr $158.01, +97.6%) [shelf] score 16.0 — t5 (H3/L2) w6 last 2026-10-19, 7 test episodes
- Next resistance: $160.35–163.59 (ctr $161.97, +102.6%) [shelf] score 10.7 — t3 (H3/L0) w5 last 2024-07-01, 7 test episodes
  - skipped nearer: $80.43–82.05 (ctr $81.24, +1.6%) [shelf] score 2.0 — t1 (H0/L1) w0 last 2026-04-06 (run through in the big move, no base since)
  - skipped nearer: $84.59–86.29 (ctr $85.44, +6.9%) [shelf] score 2.0 — t1 (H0/L1) w0 last 2026-05-11 (run through in the big move, no base since)
  - skipped nearer: $88.50–90.28 (ctr $89.39, +11.8%) [shelf] score 4.3 — t1 (H0/L1) w1 last 2026-06-22, 1 test episodes (run through in the big move, no base since)
  - skipped nearer: $90.61–92.45 (ctr $91.53, +14.5%) [shelf] score 4.7 — t1 (H0/L1) w2 last 2026-07-20, 1 test episodes (run through in the big move, no base since)
- Broken support overhead: $80.43–82.05 (ctr $81.24, +1.6%) [broken support] score 2.0 — t1 (H0/L1) w0 last 2026-04-06
- ATH $239.62 (-66.6%) · ATL $4.52 (+1667.2%)

#### VZ  — $48.01 (as of 2026-12-10, mode nearest-strong, window 2023-12-11..2026-11-30)
- Mid-band state: weekly mid 47.02, slope +0.77%, price +2.1% vs mid, %B 0.61, flat=True, neutral=True → QUALIFIES; monthly mid 45.08, slope +2.27%, price +6.5% vs mid, %B 0.74, flat=False, neutral=True → no
- Old (20-bar daily): support $45.08 · resistance $49.56
- Support: $45.31–46.22 (ctr $45.77, -4.7%) [shelf] score 11.0 — t3 (H3/L0) w6 last 2025-08-18, 5 test episodes
- Next support: $44.01–44.89 (ctr $44.45, -7.4%) [shelf] score 18.7 — t5 (H3/L2) w14 last 2026-06-01, 6 test episodes
  - skipped nearer: $46.89–47.83 (ctr $47.36, -1.4%) [shelf] score 5.7 — t1 (H1/L0) w5 last 2025-03-10, 2 test episodes (too weak)
- Resistance: $48.39–49.37 (ctr $48.88, +1.8%) [shelf] score 13.3 — t4 (H3/L1) w4 last 2026-07-27, 5 test episodes
- Next resistance: $51.43 (ctr $51.43, +7.1%) [band] score 6.8 — weekly upper band, respected 3 episodes
- Broken resistance below: $46.89–47.83 (ctr $47.36, -1.4%) [broken resistance] score 3.7 — t1 (H1/L0) w5 last 2025-03-10
- ATH $62.50 (-23.2%) · ATL $7.31 (+557.0%)

#### CELH  — $34.83 (as of 2026-12-10, mode range, window 2023-12-11..2026-11-30)
- Mid-band state: weekly mid 29.58, slope -0.19%, price +17.7% vs mid, %B 1.09, flat=True, neutral=False → no; monthly mid 40.94, slope +0.92%, price -14.9% vs mid, %B 0.37, flat=True, neutral=True → QUALIFIES
- Old (20-bar daily): support $27.59 · resistance $36.05
- Support: $25.18–28.48 (ctr $26.75, -23.2%) [range lower bound] score 20.7 — 37w range 26.75-35.25 closes since 2026-03-23; bound shelves t7
- Next support: none clearing the bar
  - skipped nearer: $31.23–31.87 (ctr $31.55, -9.4%) [shelf] score 3.0 — t1 (H0/L1) w3 last 2024-09-02 (interior of range)
  - skipped nearer: $29.97–30.57 (ctr $30.27, -13.1%) [shelf] score 3.3 — t1 (H1/L0) w4 last 2025-01-06 (interior of range)
- Resistance: $32.37–36.33 (ctr $34.20, -1.8%) [range upper bound] score 32.6 — 37w range 26.75-35.25 closes since 2026-03-23; bound shelves t13
- Next resistance: $39.41–40.21 (ctr $39.81, +14.3%) [shelf] score 9.7 — t3 (H2/L1) w2 last 2025-12-15, 3 test episodes
- ATH $99.62 (-65.0%) · ATL $0.05 (+74535.2%)

#### NEXT  — $6.13 (as of 2026-12-10, mode nearest-strong, window 2023-12-11..2026-11-30)
- Mid-band state: weekly mid 6.71, slope -8.44%, price -8.6% vs mid, %B 0.23, flat=False, neutral=False → no; monthly mid 7.35, slope -2.95%, price -16.6% vs mid, %B 0.31, flat=False, neutral=True → no
- Old (20-bar daily): support $5.66 · resistance $6.83
- Support: $5.98–6.10 (ctr $6.04, -1.5%) [shelf] score 6.7 — t1 (H0/L1) w2 last 2026-07-27, 7 test episodes
- Next support: $5.58–5.69 (ctr $5.64, -8.0%) [shelf] score 11.3 — t3 (H1/L2) w4 last 2026-11-16, 8 test episodes
- Resistance: $6.34–6.47 (ctr $6.40, +4.5%) [shelf] score 7.7 — t2 (H1/L1) w2 last 2025-12-08, 6 test episodes
- Next resistance: $6.63–6.76 (ctr $6.69, +9.2%) [shelf] score 9.7 — t3 (H1/L2) w2 last 2026-04-13, 6 test episodes
- ATH $20.00 (-69.3%) · ATL $1.12 (+449.8%)

#### ASML  — $1,247.01 (as of 2026-12-10, mode nearest-strong, window 2023-12-11..2026-11-30)
- Mid-band state: weekly mid 1,626.51, slope -7.25%, price -23.3% vs mid, %B -0.04, flat=False, neutral=False → no; monthly mid 1,252.75, slope +16.70%, price -0.5% vs mid, %B 0.5, flat=False, neutral=True → no
- Old (20-bar daily): support $1,235.10 · resistance $1,563.46
- Support: $1,163.78–1,211.22 (ctr $1,211.22, -2.9%) [gap] score 9.1 — unfilled weekly gap +4.1% 2026-01-05
- Next support: $1,053.54–1,074.83 (ctr $1,064.19, -14.7%) [shelf] score 9.7 — t3 (H3/L0) w5 last 2025-10-06, 2 test episodes
- Resistance: $1,266.22–1,404.93 (ctr $1,266.22, +1.5%) [gap] score 12.0 — unfilled weekly gap +11.0% 2026-11-23
- Next resistance: $1,521.25–1,551.98 (ctr $1,536.61, +23.2%) [shelf] score 10.0 — t3 (H2/L1) w0 last 2026-07-27, 3 test episodes
- Broken support overhead: $1,263.35–1,288.87 (ctr $1,276.11, +2.3%) [broken support] score 2.7 — t1 (H0/L1) w2 last 2026-03-09
- ATH $1,999.96 (-37.6%) · ATL $2.37 (+52423.6%)

#### NVO  — $40.57 (as of 2026-12-10, mode range, window 2023-12-11..2026-11-30)
- Mid-band state: weekly mid 42.45, slope -5.98%, price -4.4% vs mid, %B 0.37, flat=False, neutral=True → no; monthly mid 49.83, slope -14.29%, price -18.6% vs mid, %B 0.28, flat=False, neutral=True → no
- Old (20-bar daily): support $37.75 · resistance $42.30
- Support: $34.77–38.13 (ctr $36.39, -10.3%) [range lower bound] score 12.3 — 44w range 36.04-50.43 closes since 2026-02-02; bound shelves t4
- Next support: none clearing the bar
- Resistance: $47.74–52.94 (ctr $50.32, +24.0%) [range upper bound] score 12.7 — 44w range 36.04-50.43 closes since 2026-02-02; bound shelves t4
- Next resistance: $56.43–57.57 (ctr $57.00, +40.5%) [shelf] score 6.0 — t1 (H0/L1) w3 last 2025-04-21, 5 test episodes
  - skipped nearer: $40.59–41.41 (ctr $41.00, +1.1%) [shelf] score 4.0 — t1 (H0/L1) w3 last 2026-06-08 (interior of range)
  - skipped nearer: $42.88–43.74 (ctr $43.31, +6.8%) [shelf] score 10.3 — t4 (H1/L3) w4 last 2026-11-02 (interior of range)
  - skipped nearer: $44.65–45.55 (ctr $45.10, +11.2%) [shelf] score 4.7 — t2 (H0/L2) w2 last 2025-11-03 (interior of range)
- ATH $148.15 (-72.6%) · ATL $0.09 (+46937.7%)

### CN

#### 601888.SS 中国中免 — ¥53.78 (as of 2026-12-10, mode nearest-strong, window 2023-12-04..2026-11-30)
- Mid-band state: weekly mid 52.18, slope -3.49%, price +3.1% vs mid, %B 0.67, flat=False, neutral=True → no; monthly mid 66.09, slope -3.29%, price -18.6% vs mid, %B 0.26, flat=False, neutral=True → no
- Old (20-bar daily): support ¥47.31 · resistance ¥52.26
- Support: ¥49.71–50.71 (ctr ¥50.21, -6.6%) [shelf] score 7.3 — t1 (H0/L1) w4 last 2026-07-13, 4 test episodes
- Next support: none clearing the bar
- Resistance: ¥54.05–55.14 (ctr ¥54.59, +1.5%) [shelf] score 15.7 — t5 (H2/L3) w5 last 2026-11-02, 4 test episodes
- Next resistance: ¥58.89–60.08 (ctr ¥59.49, +10.6%) [shelf] score 17.0 — t6 (H2/L4) w3 last 2026-07-27, 4 test episodes
- ATH ¥403.78 (-86.7%) · ATL ¥7.47 (+619.5%)

#### 300450.SZ 先导智能 — ¥27.63 (as of 2026-12-10, mode nearest-strong, window 2023-12-04..2026-11-30)
- Mid-band state: weekly mid 31.82, slope -13.25%, price -13.2% vs mid, %B 0.12, flat=False, neutral=False → no; monthly mid 40.67, slope +5.68%, price -32.1% vs mid, %B 0.26, flat=False, neutral=True → no
- Old (20-bar daily): support ¥24.36 · resistance ¥32.01
- Support: ¥26.72–27.26 (ctr ¥26.99, -2.3%) [shelf] score 9.7 — t3 (H2/L1) w2 last 2026-10-19, 2 test episodes
- Next support: ¥25.55–26.07 (ctr ¥25.81, -6.6%) [shelf] score 6.7 — t2 (H2/L0) w2 last 2025-06-23, 2 test episodes
- Resistance: ¥34.73–35.43 (ctr ¥35.08, +27.0%) [shelf] score 7.0 — t1 (H1/L0) w3 last 2026-11-02, 4 test episodes
- Next resistance: ¥35.52–36.24 (ctr ¥35.88, +29.9%) [shelf] score 6.0 — t1 (H1/L0) w0 last 2026-08-10, 3 test episodes
  - skipped nearer: ¥27.88–28.44 (ctr ¥28.16, +1.9%) [shelf] score 4.0 — t1 (H1/L0) w0 last 2024-11-18, 2 test episodes (too weak)
  - skipped nearer: ¥28.73–29.31 (ctr ¥29.02, +5.0%) [shelf] score 4.3 — t1 (H0/L1) w1 last 2026-09-07, 1 test episodes (too weak)
  - skipped nearer: ¥30.20–30.80 (ctr ¥30.50, +10.4%) [shelf] score 5.7 — t1 (H0/L1) w2 last 2026-07-20, 2 test episodes (too weak)
- Broken support overhead: ¥28.73–29.31 (ctr ¥29.02, +5.0%) [broken support] score 3.3 — t1 (H0/L1) w1 last 2026-09-07
- ATH ¥88.80 (-68.9%) · ATL ¥1.46 (+1791.7%)

#### 000725.SZ 京东方A — ¥4.38 (as of 2026-12-10, mode nearest-strong, window 2023-12-04..2026-11-30)
- Mid-band state: weekly mid 5.29, slope -13.65%, price -17.2% vs mid, %B 0.14, flat=False, neutral=False → no; monthly mid 4.66, slope +4.06%, price -6.1% vs mid, %B 0.44, flat=False, neutral=True → no
- Old (20-bar daily): support ¥4.12 · resistance ¥4.85
- Support: ¥4.27–4.36 (ctr ¥4.32, -1.4%) [shelf] score 18.0 — t6 (H5/L1) w9 last 2026-04-20, 8 test episodes
- Next support: ¥4.09–4.18 (ctr ¥4.13, -5.6%) [shelf] score 25.3 — t8 (H2/L6) w16 last 2026-11-16, 10 test episodes
- Resistance: ¥4.42–4.50 (ctr ¥4.46, +1.8%) [shelf] score 10.3 — t2 (H2/L0) w10 last 2024-12-23, 9 test episodes
- Next resistance: ¥4.53–4.62 (ctr ¥4.58, +4.5%) [shelf] score 8.0 — t2 (H2/L0) w3 last 2026-03-02, 9 test episodes
- ATH ¥13.12 (-66.6%) · ATL ¥1.19 (+267.1%)

### Ground-truth verification (John's readings, final)

- CELH support ctr $26.75 / resistance ctr $34.20 [range bounds] — John's ≈27 / ≈34 ✓.
- VZ support ctr $45.77, first resistance ctr $48.88 [shelf] (John: acceptable), next resistance $51.43 [band] — weekly upper band survives the gate because VZ's weekly mid band is flat (+0.77%/8w) and neutral (%B 0.61) ✓. Monthly mid fails flat (+2.27%/4m), so the v3 monthly-band pick is replaced by the weekly band at essentially the same zone.
- NOW broken support $80.43–82.05 overhead, resistance ctr $158.01 — John's broken ≈81 / resistance ≈159 ✓.
- NVO support zone contains $36.13, resistance zone contains $50.50 [range bounds] ✓.
- QQQ resistance zone $689.39–703.32 contains $702.85 ✓.
- CRM resistance shelf ctr $193.56 first, next shelf $211.67, origin third ✓.
- NEXT support ctr $6.04 [shelf] ✓ (John: correct); next support is now the $5.64 shelf — the v3 weekly lower band $5.65 is gated out (weekly mid slope -8.44%/8w, %B 0.23: sloping, not neutral).
- NVDA resistance: weekly lower band $137.68 gated out (mid slope -5.59%/8w, price -37.9% vs mid, %B -0.09) → resistance falls back to the $173.07 [gap] edge, next the $243.37 ATH/origin ✓.
- SPY resistance: weekly lower band $711.53 gated out — mid is flat by slope (-0.26%/8w) but price is below the lower band (%B -0.09), not neutral → resistance falls back to the $722.84 [shelf], next $755.19 [shelf] ✓.
- Sample mid-band qualifiers: VZ weekly and CELH monthly only; the only surviving [band] pick in the sample is VZ next resistance. CRM next support and 300450.SZ next support lose their v3 band picks (sloping mids) and fall back to shelf/none.

## Impact analysis — shelf S/R on the current editions (phase-two prep)

Scope of the simulation: record support/resistance replaced by the v4 shelf levels (nearest level center; none when nothing clears the bar), sr_near recomputed (0.5x daily ATR, unchanged yardstick), then the live build_highlights / build_areas / build_trader_flags re-run on the recorded edition inputs. sell_zone (weekly swing resistance) and sell_trigger (daily swing support) held unchanged — they are separate constructs; redefining them from shelves too is discussed in the recommendation. Simulator validated against the recorded edition first (old levels must reproduce areas, downside warnings, squeeze and flags exactly). Ledger rows keep the levels they were written with; a new definition applies going forward only, so calibration splits pre/post change.

### US (as_of 2026-12-10)

- Simulator validation (old levels): EXACT match — buy areas ['ASML', 'BMNR', 'CRM', 'NVDA', 'UBER', 'VG'], sell areas ['VZ'], downside warnings 32, squeeze ['CELH', 'SPCX'], flags [('VZ', 'sell')]
- ANT: status no_data — no TA record, excluded

| Name | Price | Old S → Shelf S (kind, dist) | Old R → Shelf R (kind, dist) | Next S / Next R | ATH dist |
|---|---|---|---|---|---|
| ADBE  | $204.01 | $206.65 → none | $251.34 → $224.40 [shelf] +10.0% | none / $244.28 [shelf] broken-sup $210.88 | -70.8% |
| AMD  | $407.45 | $370.40 → $226.45 [gap] -44.4% | $594.00 → $424.39 [gap] +4.2% | $198.67 [shelf] / $438.87 [shelf] broken-sup $424.03 | -38.1% |
| AMZN  | $249.89 | $235.96 → $243.41 [shelf] -2.6% | $274.87 → $258.60 [shelf] +3.5% | $236.84 [shelf] / $276.22 [shelf] | -13.0% |
| ARM  | $152.12 | $143.55 → $144.62 [shelf] -4.9% | $207.44 → $152.20 [gap] +0.1% | $137.83 [shelf] / $180.45 [gap] | -66.4% |
| ASML  | $1,247.01 | $1,235.10 → $1,211.22 [gap] -2.9% | $1,563.46 → $1,266.22 [gap] +1.5% | $1,064.19 [shelf] / $1,536.61 [shelf] broken-sup $1,276.11 | -37.6% |
| AVGO  | $322.66 | $278.00 → $320.86 [gap] -0.6% | $369.82 → $329.06 [shelf] +2.0% | $307.20 [shelf] / $335.81 [shelf] | -34.8% |
| AXP  | $302.18 | $300.90 → $287.36 [shelf] -4.9% | $325.66 → $307.82 [shelf] +1.9% | $254.88 [shelf] / $317.08 [shelf] | -22.0% |
| BA  | $158.04 | $155.56 → $155.56 [shelf] -1.6% | $177.80 → $163.05 [shelf] +3.2% | $145.74 [shelf] / $170.81 [shelf] broken-sup $163.05 | -64.6% |
| BE  | $180.31 | $136.88 → $176.04 [gap] -2.4% | $234.15 → $302.35 [shelf] +67.7% | $157.33 [shelf] / none broken-sup $185.93 | -48.7% |
| BMNR  | $11.65 | $11.03 → none | $19.47 → $16.41 [gap] +40.9% | none / $28.77 [gap] broken-sup $12.80 | -92.8% |
| CEG  | $233.16 | $230.53 → $229.71 [shelf] -1.5% | $284.97 → $238.40 [shelf] +2.2% | $220.41 [shelf] / $246.52 [shelf] broken-sup $246.52 | -43.5% |
| CELH  | $34.83 | $27.59 → $26.75 [range lower bound] -23.2% | $36.05 → $34.20 [range upper bound] -1.8% | none / $39.81 [shelf] | -65.0% |
| CRM  | $169.42 | $167.88 → $163.93 [shelf] -3.2% | $220.00 → $193.56 [shelf] +14.2% | none / $211.67 [shelf] broken-sup $174.57 | -54.1% |
| FOUR  | $39.90 | $37.60 → none | $46.48 → $45.70 [shelf] +14.5% | none / $51.36 [shelf] broken-sup $40.60 | -68.7% |
| GOOG  | $268.34 | $260.69 → $193.31 [shelf] -28.0% | $301.62 → $314.89 [shelf] +17.3% | $188.66 [shelf] / $330.16 [shelf] broken-sup $271.54 | -33.7% |
| GRAB  | $2.71 | $2.69 → $2.19 [ATL] -19.2% | $3.38 → $3.00 [shelf] +10.7% | none / $3.11 [shelf] broken-sup $2.74 | -85.0% |
| META  | $649.34 | $558.68 → $638.38 [shelf] -1.7% | $669.30 → $667.72 [shelf] +2.8% | $604.15 [shelf] / $689.83 [shelf] broken-res $638.38 | -18.5% |
| MRVL  | $145.17 | $117.80 → $126.82 [shelf] -12.6% | $174.53 → $301.27 [shelf] +107.5% | $98.82 [shelf] / none | -56.0% |
| NBIS  | $90.23 | $75.60 → $75.60 [shelf] -16.2% | $160.21 → $254.92 [shelf] +182.5% | $48.93 [gap] / $280.83 [shelf] broken-sup $94.63 | -69.9% |
| NEXT  | $6.13 | $5.66 → $6.04 [shelf] -1.5% | $6.83 → $6.40 [shelf] +4.5% | $5.64 [shelf] / $6.69 [shelf] | -69.3% |
| NFLX  | $59.99 | $56.56 → $58.33 [shelf] -2.8% | $64.56 → $61.39 [shelf] +2.3% | $56.56 [shelf] / $64.49 [shelf] broken-sup $61.39 | -55.3% |
| NOW  | $79.95 | $83.00 → none | $103.65 → $158.01 [shelf] +97.6% | none / $161.97 [shelf] broken-sup $81.24 | -66.6% |
| NVDA  | $125.57 | $124.50 → $121.97 [gap] -2.9% | $177.54 → $173.07 [gap] +37.8% | $97.08 [shelf] / $243.37 [ATH / big-move origin] broken-sup $164.17 | -48.4% |
| NVO  | $40.57 | $37.75 → $36.39 [range lower bound] -10.3% | $42.30 → $50.32 [range upper bound] +24.0% | none / $57.00 [shelf] | -72.6% |
| ONDS  | $4.11 | $3.48 → $1.35 [shelf] -67.2% | $5.90 → $4.89 [gap] +19.0% | $0.98 [shelf] / $7.98 [shelf] broken-sup $4.95 | -74.3% |
| ORCL  | $96.76 | $92.27 → none | $130.77 → $113.94 [shelf] +17.8% | none / $118.33 [shelf] broken-sup $101.74 | -72.0% |
| PATH  | $9.31 | $9.72 → $9.20 [ATL] -1.2% | $13.45 → $14.20 [shelf] +52.5% | none / $15.93 [shelf] broken-sup $9.87 | -89.7% |
| PLTR  | $180.87 | $142.28 → $166.35 [shelf] -8.0% | $189.35 → $188.86 [shelf] +4.4% | $163.02 [shelf] / $212.94 [ATH] | -15.1% |
| RDDT  | $93.52 | $84.60 → $91.61 [gap] -2.0% | $106.38 → $164.94 [big-move origin] +76.4% | $89.28 [shelf] / $173.56 [shelf] broken-sup $94.89 | -66.9% |
| SHOP  | $146.20 | $122.83 → $135.71 [shelf] -7.2% | $157.27 → $157.86 [shelf] +8.0% | $130.07 [shelf] / $171.94 [shelf] | -19.8% |
| SMCI  | $22.37 | $20.76 → $20.03 [gap] -10.5% | $31.19 → $25.55 [gap] +14.2% | none / $45.77 [shelf] broken-sup $23.38 | -81.8% |
| SOFI  | $12.65 | $11.95 → $8.57 [shelf] -32.3% | $16.83 → $13.79 [shelf] +9.0% | $8.00 [shelf] / $14.88 [shelf] broken-sup $13.79 | -61.4% |
| SPCX  | $139.22 | $112.93 → $104.83 [ATL] -24.7% | $147.60 → $176.04 [gap] +26.4% | none / none | -38.3% |
| UBER  | $60.55 | $60.77 → none | $71.09 → $63.41 [shelf] +4.7% | none / $65.41 [shelf] broken-sup $63.41 | -40.6% |
| VEEV  | $270.39 | $242.35 → $259.88 [shelf] -3.9% | $311.38 → $278.67 [shelf] +3.1% | $246.56 [shelf] / $294.26 [shelf] broken-sup $278.67 | -21.4% |
| VG  | $11.40 | $11.22 → $11.20 [gap] -1.8% | $13.47 → $11.82 [shelf] +3.6% | $10.35 [shelf] / $12.11 [shelf] broken-sup $11.82 | -52.5% |
| VZ  | $48.01 | $45.08 → $45.77 [shelf] -4.7% | $49.56 → $48.88 [shelf] +1.8% | $44.45 [shelf] / $51.43 [band] broken-res $47.36 | -23.2% |
| ZETA  | $34.09 | $29.31 → $32.03 [gap] -6.0% | $38.80 → $35.75 [shelf] +4.9% | $29.31 [shelf] / $38.50 [shelf] broken-res $32.81 | -12.1% |
| QQQ  | $632.60 | $606.23 → $603.26 [shelf] -4.6% | $695.57 → $696.36 [shelf] +10.1% | $582.03 [shelf] / $742.89 [shelf] broken-sup $661.14 | -17.1% |
| SPY  | $703.50 | $686.75 → $691.43 [shelf] -1.7% | $763.04 → $722.84 [shelf] +2.7% | $671.20 [shelf] / $755.19 [shelf] broken-sup $722.84 | -10.0% |

- sr_near support: ['ADBE', 'ASML', 'AXP', 'BA', 'CEG', 'CRM', 'GRAB', 'NVDA', 'UBER', 'VG'] → ['AVGO', 'BA', 'BE', 'CEG', 'META', 'NEXT', 'NVDA', 'PATH', 'RDDT', 'VG'] (gained ['AVGO', 'BE', 'META', 'NEXT', 'PATH', 'RDDT'], lost ['ADBE', 'ASML', 'AXP', 'CRM', 'GRAB', 'UBER'])
- sr_near resistance: [] → ['AMD', 'ARM', 'ASML', 'AVGO', 'CEG', 'CELH'] (gained ['AMD', 'ARM', 'ASML', 'AVGO', 'CEG', 'CELH'], lost [])
- buy area: ['ASML', 'BMNR', 'CRM', 'NVDA', 'UBER', 'VG'] → ['BMNR', 'NVDA', 'PATH', 'VG'] (gained ['PATH'], lost ['ASML', 'CRM', 'UBER'])
- sell area: ['VZ'] → ['AMD', 'VZ'] (gained ['AMD'], lost [])
- Downside warnings: 32 → 32 names; membership unchanged; risk-score changes: ADBE 8→6; NOW 8→6; PATH 9→7; UBER 8→6
  - ADBE why now: weekly bearish; daily EMA50 rolling over
  - NOW why now: weekly bearish; daily EMA50 rolling over
  - PATH why now: weekly bearish; daily EMA50 rolling over; insiders net sold $39M (3mo)
  - UBER why now: weekly bearish; daily EMA50 rolling over
- Squeeze-up: ['CELH', 'SPCX'] → ['CELH', 'SPCX']; trigger levels: CELH $36.05 → $34.20; SPCX $147.60 → $176.04
- Trader flags: [('VZ', 'sell')] → [('AXP', 'sell')]
  - AXP sell: FLAG GAINED (target $287.36, RR 1.09×)
  - VZ sell: FLAG LOST
- SELL geometry RR (price−support)/(sell-zone high−price) where it gates a flag or near-flag:
  - AMD: sell_raw True→True, RR 0.17 → 0.84 (support $370.40 → $226.45)
  - AMZN: sell_raw True→True, RR 0.78 → 0.36 (support $235.96 → $243.41)
  - ARM: sell_raw True→True, RR 0.35 → 0.31 (support $143.55 → $144.62)
  - ASML: sell_raw True→True, RR 0.03 → 0.1 (support $1,235.10 → $1,211.22)
  - AVGO: sell_raw True→True, RR 0.63 → 0.03 (support $278.00 → $320.86)
  - AXP: sell_raw True→True, RR 0.09 → 1.09 (support $300.90 → $287.36)
  - BA: sell_raw True→True, RR 0.21 → 0.21 (support $155.56 → $155.56)
  - CEG: sell_raw True→True, RR 0.15 → 0.2 (support $230.53 → $229.71)
  - CRM: sell_raw True→True, RR 0.05 → 0.16 (support $167.88 → $163.93)
  - FOUR: sell_raw True→True, RR 0.16 → None (support $37.60 → none)
  - GRAB: sell_raw True→True, RR 0.02 → 0.61 (support $2.69 → $2.19)
  - NBIS: sell_raw True→True, RR 0.38 → 0.38 (support $75.60 → $75.60)
  - NEXT: sell_raw True→True, RR 0.64 → 0.12 (support $5.66 → $6.04)
  - NVDA: sell_raw True→True, RR 0.07 → 0.22 (support $124.50 → $121.97)
  - ORCL: sell_raw True→True, RR 0.15 → None (support $92.27 → none)
  - PATH: sell_raw True→True, RR None → 0.02 (support $9.72 → $9.20)
  - RDDT: sell_raw True→True, RR 0.09 → 0.02 (support $84.60 → $91.61)
  - SMCI: sell_raw True→True, RR 0.13 → 0.19 (support $20.76 → $20.03)
  - VG: sell_raw True→True, RR 0.04 → 0.05 (support $11.22 → $11.20)
  - VZ: sell_raw True→True, RR 1.3 → 1.0 (support $45.08 → $45.77)
- Flat+neutral mid bands: ['AMZN weekly (slope +1.03%, %B 0.35)', 'AXP monthly (slope +1.33%, %B 0.29)', 'CELH monthly (slope +0.92%, %B 0.37)', 'META weekly (slope +1.74%, %B 0.58)', 'META monthly (slope +0.21%, %B 0.5)', 'VZ weekly (slope +0.77%, %B 0.61)']
- [band] level picks surviving the gate: ['VZ next_resistance $51.43 (weekly upper band, respected 3 episodes)']
- No shelf support clearing the bar: ['ADBE', 'BMNR', 'FOUR', 'NOW', 'ORCL', 'UBER']; no shelf resistance: none

### CN (as_of 2026-12-10)

- Simulator validation (old levels): EXACT match — buy areas [], sell areas ['601600.SS', '601888.SS'], downside warnings 13, squeeze [], flags [('300450.SZ', 'sell'), ('601600.SS', 'sell'), ('601888.SS', 'sell'), ('603918.SS', 'sell')]

| Name | Price | Old S → Shelf S (kind, dist) | Old R → Shelf R (kind, dist) | Next S / Next R | ATH dist |
|---|---|---|---|---|---|
| 002049.SZ 紫光国微 | ¥54.17 | ¥45.38 → ¥52.70 [shelf] -2.7% | ¥57.88 → ¥56.33 [shelf] +4.0% | ¥46.40 [shelf] / ¥58.50 [shelf] | -69.7% |
| 688825.SS 长鑫科技 | ¥41.75 | ¥32.17 → ¥32.17 [ATL] -22.9% | ¥43.42 → ¥42.79 [gap] +2.5% | none / ¥59.83 [shelf] | -32.4% |
| 603881.SS 数据港 | ¥19.48 | ¥16.70 → ¥18.96 [shelf] -2.7% | ¥21.28 → ¥21.17 [shelf] +8.7% | ¥16.26 [gap] / ¥21.82 [shelf] | -48.2% |
| 300458.SZ 全志科技 | ¥26.72 | ¥23.08 → ¥24.30 [shelf] -9.1% | ¥30.13 → ¥27.17 [shelf] +1.7% | ¥16.03 [gap] / ¥29.05 [shelf] | -42.6% |
| 600958.SS 东方证券 | ¥7.84 | ¥7.77 → ¥7.19 [ATL] -8.3% | ¥8.26 → ¥8.18 [shelf] +4.3% | none / ¥8.43 [shelf] | -81.6% |
| 601600.SS 中国铝业 | ¥7.92 | ¥7.39 → ¥7.65 [shelf] -3.3% | ¥8.19 → ¥8.26 [shelf] +4.3% | ¥7.36 [shelf] / ¥9.12 [shelf] | -86.9% |
| 000725.SZ 京东方A | ¥4.38 | ¥4.12 → ¥4.32 [shelf] -1.4% | ¥4.85 → ¥4.46 [shelf] +1.8% | ¥4.13 [shelf] / ¥4.58 [shelf] | -66.6% |
| 000767.SZ 晋控电力 | ¥2.69 | ¥2.63 → ¥2.66 [shelf] -1.1% | ¥3.00 → ¥2.78 [shelf] +3.3% | ¥2.55 [shelf] / ¥2.87 [shelf] broken-sup ¥2.78 | -84.4% |
| 002537.SZ 海联金汇 | ¥5.56 | ¥4.80 → ¥5.49 [shelf] -1.3% | ¥5.84 → ¥5.86 [shelf] +5.5% | ¥5.32 [shelf] / ¥6.05 [shelf] | -64.3% |
| 603918.SS 金桥信息 | ¥9.15 | ¥7.90 → ¥8.98 [shelf] -1.9% | ¥9.98 → ¥9.86 [shelf] +7.8% | none / ¥10.77 [shelf] | -76.3% |
| 300999.SZ 金龙鱼 | ¥25.32 | ¥24.11 → ¥24.73 [shelf] -2.3% | ¥25.84 → ¥26.95 [shelf] +6.4% | ¥23.94 [band] / ¥28.13 [shelf] | -82.6% |
| 601888.SS 中国中免 | ¥53.78 | ¥47.31 → ¥50.21 [shelf] -6.6% | ¥52.26 → ¥54.59 [shelf] +1.5% | none / ¥59.49 [shelf] | -86.7% |
| 300450.SZ 先导智能 | ¥27.63 | ¥24.36 → ¥26.99 [shelf] -2.3% | ¥32.01 → ¥35.08 [shelf] +27.0% | ¥25.81 [shelf] / ¥35.88 [shelf] broken-sup ¥29.02 | -68.9% |
| 000001.SS 上证综指 | ¥3,652.71 | ¥3,455.04 → ¥3,465.26 [shelf] -5.1% | ¥3,699.58 → ¥3,773.89 [shelf] +3.3% | ¥3,325.89 [shelf] / ¥3,911.59 [shelf] | -40.4% |
| 399001.SZ 深证成指 | ¥10,795.10 | ¥9,979.06 → ¥10,479.43 [shelf] -2.9% | ¥11,515.65 → ¥11,073.97 [shelf] +2.6% | ¥10,163.22 [shelf] / ¥12,562.88 [shelf] | -44.9% |

- sr_near support: ['600958.SS'] → ['000725.SZ', '000767.SZ', '002537.SZ', '300450.SZ', '603918.SS'] (gained ['000725.SZ', '000767.SZ', '002537.SZ', '300450.SZ', '603918.SS'], lost ['600958.SS'])
- sr_near resistance: [] → ['000725.SZ', '300458.SZ', '688825.SS'] (gained ['000725.SZ', '300458.SZ', '688825.SS'], lost [])
- buy area: [] → ['603918.SS'] (gained ['603918.SS'], lost [])
- sell area: ['601600.SS', '601888.SS'] → ['601600.SS', '601888.SS', '688825.SS'] (gained ['688825.SS'], lost [])
- Downside warnings: 13 → 13 names; membership unchanged; risk-score changes: none
- Squeeze-up: [] → []; trigger levels: 
- Trader flags: [('300450.SZ', 'sell'), ('601600.SS', 'sell'), ('601888.SS', 'sell'), ('603918.SS', 'sell')] → [('601888.SS', 'sell')]
  - 300450.SZ sell: FLAG LOST
  - 601600.SS sell: FLAG LOST
  - 601888.SS sell: target ¥47.31 → ¥50.21, RR 2.49× → 1.37× (trigger ¥56.38 unchanged)
  - 603918.SS sell: FLAG LOST
- SELL geometry RR (price−support)/(sell-zone high−price) where it gates a flag or near-flag:
  - 688825.SS: sell_raw False→True, RR None → None (support ¥32.17 → ¥32.17)
  - 603881.SS: sell_raw True→True, RR 0.43 → 0.08 (support ¥16.70 → ¥18.96)
  - 600958.SS: sell_raw True→True, RR 0.07 → 0.69 (support ¥7.77 → ¥7.19)
  - 601600.SS: sell_raw True→True, RR 1.33 → 0.66 (support ¥7.39 → ¥7.65)
  - 000725.SZ: sell_raw True→True, RR 0.81 → 0.2 (support ¥4.12 → ¥4.32)
  - 000767.SZ: sell_raw True→True, RR 0.15 → 0.07 (support ¥2.63 → ¥2.66)
  - 002537.SZ: sell_raw True→True, RR 0.88 → 0.08 (support ¥4.80 → ¥5.49)
  - 603918.SS: sell_raw True→True, RR 2.23 → 0.3 (support ¥7.90 → ¥8.98)
  - 601888.SS: sell_raw True→True, RR 2.49 → 1.37 (support ¥47.31 → ¥50.21)
  - 300450.SZ: sell_raw True→True, RR 1.34 → 0.26 (support ¥24.36 → ¥26.99)
  - 399001.SZ: sell_raw True→True, RR 1.36 → 0.53 (support ¥9,979.06 → ¥10,479.43)
- Flat+neutral mid bands: ['002537.SZ weekly (slope -1.88%, %B 0.42)', '300999.SZ weekly (slope +0.63%, %B 0.44)']
- [band] level picks surviving the gate: ['300999.SZ next_support ¥23.94 (weekly lower band, respected 6 episodes)']
- No shelf support clearing the bar: none; no shelf resistance: none

### Reading + recommendation (wiring scope)

What full field replacement does on this edition:

- sr_near churns hard: US near-support keeps the count (10) but only 4 names overlap (BA, CEG, NVDA, VG); near-resistance goes 0 → 6. CN near-support 1 → 5, near-resistance 0 → 3. The 0.5x daily-ATR yardstick against weekly structural levels means 'near' now reads 'at the structural shelf' — a different, arguably truer, statement.
- Buy areas: US 6 → 4 (ASML, CRM, UBER lose the tag — at tactical support with an oversold turn, but not at structural support; PATH gains it at ATL support). CN 0 → 1 (603918.SZ 金桥信息). Sell areas: US +AMD, CN +688825.SS 长鑫科技 (near shelf resistance with stretched momentum).
- Downside-warning membership is unchanged both regions; the +2 'broke below swing support' leg drops for ADBE, NOW, PATH, UBER (risk -2 each) — price is below the old 20-bar low but not below structural support (or none exists). NOW keeps its broken-support-overhead label in the shelf data even though the warning leg goes quiet.
- Trader flags flip 4 of 5: US VZ SELL lost (RR 1.30 → 0.996, shelf support $45.77 nearer than the old $45.08 target), AXP SELL gained (RR 0.09 → 1.09, shelf support $287.36 far below the old $300.90 just-under-price low); CN 先导智能 (1.34 → 0.26), 中国铝业 (1.33 → 0.66) and 金桥信息 (2.23 → 0.30) SELLs lost — structural support sits much nearer price than the 20-bar low, so downside room to target shrinks; 中国中免 kept (2.49 → 1.37). No BUY flags either way on this edition.
- Six US names have no shelf support clearing the bar (ADBE, BMNR, FOUR, NOW, ORCL, UBER): under full replacement their SELL geometry is undefined, so no SELL flag can fire for them at all. Far levels also exist (AMD support -44%, ONDS -67%, NBIS resistance +182%, MRVL +107%): honest nearest-strong reads, but the price bar needs off-scale handling beyond the current far-wall rule.
- Not simulated here, also downstream of the fields: chart-pattern range break, turnaround confirmation, Fib/options-wall confluence, level_strength, major-change support crosses, opinion packet. Squeeze triggers move with resistance (CELH $36.05 → $34.20 range top; SPCX $147.60 → $176.04 gap edge).

Recommendation: hybrid wiring, not full replacement in one step. Shelf levels become the displayed S/R (popup, card back, price bar with off-scale handling), the opinion-packet levels, sr_near, buy/sell areas and the warning support leg — those are location statements and the shelf definition is the truer location. Trader-flag geometry keeps the tactical family (SELL target = daily swing support, BUY target/stop = sell zone / sell trigger as now) until the flag ledger can judge shelf-target geometry; sell_zone/sell_trigger stay as they are. Trade-off, plainly: hybrid means two level families to explain (structural S/R vs tactical trigger/target, and a SELL flag whose target is not the displayed support), but flag continuity and calibration survive. Full replacement is one coherent definition everywhere, at the cost of flipping 4 of 5 current flags, undefined SELL geometry for no-support names, and a calibration break across areas, warnings and flags at once. Either way ledger rows keep their recorded levels; the new definition applies going forward only.

## V5 — monthly extension ("switch to monthly if you can't find")

John's method: primary window stays 156 completed weeks; ONLY a side with no qualifying weekly level extends, by switching to monthly bars (last 120 completed months, 10y cap). In-window weekly levels are never overridden. Monthly candidates: swing clusters (monthly lows for support, highs for resistance; greedy within 2% of running mean, span capped 4%, zone center ±1%; touches as episodes ≥2 months apart — monthly fractal pivots are too sparse to see a double bottom), unfilled monthly gaps ≥4%, big-move origins scaled to monthly (pivot ≤12m, ≥35% in ≤4m, no base since), ATH/ATL uncapped as last resort. Score = episodes×2 + min(months closing in zone,24)/3 + test episodes capped +3; bar 5.0 (lower than weekly 6.0: monthly touches are rarer, a double bottom plus one test clears it). A cluster traded >3% beyond after its last touch is broken/interior and skipped; re-touch after a break revalidates it. Nearest clearing the bar, no distance cap; extended levels marked [monthly] with formation dates and age.

### Sample (v4 sample; extension fills only empty sides)

| Name | Price | Support | Resistance |
|---|---|---|---|
| NVDA | $125.57 | $121.97 [gap] | $173.07 [gap] |
| SPY | $703.50 | $691.43 [shelf] | $722.84 [shelf] |
| QQQ | $632.60 | $603.26 [shelf] | $696.36 [shelf] |
| CRM | $169.42 | $163.93 [shelf] | $193.56 [shelf] |
| NOW | $79.95 | $70.49 [shelf [monthly]] | $158.01 [shelf] |
| VZ | $48.01 | $45.77 [shelf] | $48.88 [shelf] |
| CELH | $34.83 | $26.75 [range lower bound] | $34.20 [range upper bound] |
| NEXT | $6.13 | $6.04 [shelf] | $6.40 [shelf] |
| ASML | $1,247.01 | $1,211.22 [gap] | $1,266.22 [gap] |
| NVO | $40.57 | $36.39 [range lower bound] | $50.32 [range upper bound] |
| 601888.SS | ¥53.78 | ¥50.21 [shelf] | ¥54.59 [shelf] |
| 300450.SZ | ¥27.63 | ¥26.99 [shelf] | ¥35.08 [shelf] |
| 000725.SZ | ¥4.38 | ¥4.32 [shelf] | ¥4.46 [shelf] |

- Sample changes vs v4: NOW support: none clearing the bar → $69.78–71.19 (ctr $70.49, -11.8%) [shelf [monthly]] score 6.3 — monthly lows 2022-11-01, 2023-01-01 (2 episodes, 1 months closing in zone, 2 test episodes); formed 2022-11-01, last touch 2023-01-01 (3.9y ago)

### Watchlist empty sides (US+CN current editions) and their monthly extension

#### ADBE  — $204.01
- Support (weekly: none) → $173.23–176.73 (ctr $174.98, -14.2%) [shelf [monthly]] score 5.7 — monthly lows 2017-11-01, 2018-01-01 (2 episodes, 2 months closing in zone, 1 test episodes); formed 2017-11-01, last touch 2018-01-01 (8.9y ago)
  - skipped nearer monthly: $188.22–192.02 (ctr $190.12, -6.8%) [shelf] score 4.0 — monthly lows 2026-06-01 (1 episodes, 0 months closing in zone, 2 test episodes) (too weak)
  - skipped nearer monthly: $177.55–181.13 (ctr $179.34, -12.1%) [shelf] score 3.0 — monthly lows 2018-02-01 (1 episodes, 0 months closing in zone, 1 test episodes) (too weak)
- Resistance (weekly, unchanged): $222.16–226.64 (ctr $224.40, +10.0%) [shelf] score 7.0 — t2 (H0/L2) w3 last 2026-09-28, 1 test episodes

#### BMNR  — $11.65
- Support (weekly: none) → $3.92 (ctr $3.92, -66.4%) [ATL [monthly]] score 10.0 — ATL week of 2025-06-23; formed 2025-06-23, last touch 2025-06-23 (1.5y ago)
  - skipped nearer monthly: $3.88–3.96 (ctr $3.92, -66.4%) [shelf] score 3.0 — monthly lows 2025-06-01 (1 episodes, 0 months closing in zone, 1 test episodes) (too weak)
- Resistance (weekly, unchanged): $16.41–17.58 (ctr $16.41, +40.9%) [gap] score 11.7 — unfilled weekly gap -6.7% 2026-11-16

#### FOUR  — $39.90
- Support (weekly: none) → $36.30–37.03 (ctr $36.67, -8.1%) [shelf [monthly]] score 7.3 — monthly lows 2022-11-01, 2026-11-01 (2 episodes, 1 months closing in zone, 4 test episodes); formed 2022-11-01, last touch 2026-11-01 (0.1y ago)
  - skipped nearer monthly: $39.06–39.85 (ctr $39.45, -1.1%) [shelf] score 9.0 — monthly lows 2022-03-01, 2026-04-01, 2026-05-01, 2026-08-01 (3 episodes, 0 months closing in zone, 5 test episodes) (broken after formation (traded >3% beyond zone since last touch))
  - skipped nearer monthly: $37.38–38.14 (ctr $37.76, -5.4%) [shelf] score 7.0 — monthly lows 2020-08-01, 2022-05-01 (2 episodes, 0 months closing in zone, 5 test episodes) (broken after formation (traded >3% beyond zone since last touch))
- Resistance (weekly, unchanged): $45.24–46.16 (ctr $45.70, +14.5%) [shelf] score 7.3 — t1 (H1/L0) w4 last 2026-06-01, 7 test episodes

#### NOW  — $79.95
- Support (weekly: none) → $69.78–71.19 (ctr $70.49, -11.8%) [shelf [monthly]] score 6.3 — monthly lows 2022-11-01, 2023-01-01 (2 episodes, 1 months closing in zone, 2 test episodes); formed 2022-11-01, last touch 2023-01-01 (3.9y ago)
  - skipped nearer monthly: $77.39–78.95 (ctr $78.17, -2.2%) [shelf] score 4.7 — monthly lows 2020-07-01 (1 episodes, 2 months closing in zone, 2 test episodes) (broken after formation (traded >3% beyond zone since last touch))
  - skipped nearer monthly: $73.01–74.48 (ctr $73.75, -7.8%) [shelf] score 9.0 — monthly lows 2020-06-01, 2022-09-01, 2022-12-01 (3 episodes, 0 months closing in zone, 3 test episodes) (broken after formation (traded >3% beyond zone since last touch))
- Resistance (weekly, unchanged): $156.43–159.59 (ctr $158.01, +97.6%) [shelf] score 16.0 — t5 (H3/L2) w6 last 2026-10-19, 7 test episodes

#### ORCL  — $96.76
- Support (weekly: none) → $90.44–92.26 (ctr $91.35, -5.6%) [shelf [monthly]] score 5.3 — monthly lows 2021-11-01, 2023-04-01 (2 episodes, 1 months closing in zone, 1 test episodes); formed 2021-11-01, last touch 2023-04-01 (3.7y ago)
  - skipped nearer monthly: $92.91–94.79 (ctr $93.85, -3.0%) [shelf] score 3.7 — monthly lows 2023-05-01 (1 episodes, 2 months closing in zone, 1 test episodes) (too weak)
- Resistance (weekly, unchanged): $112.80–115.08 (ctr $113.94, +17.8%) [shelf] score 10.3 — t3 (H0/L3) w4 last 2026-07-27, 2 test episodes

#### UBER  — $60.55
- Support (weekly: none) → $58.74–59.92 (ctr $59.33, -2.0%) [shelf [monthly]] score 5.0 — monthly lows 2024-12-01 (1 episodes, 0 months closing in zone, 3 test episodes); formed 2024-12-01, last touch 2024-12-01 (2.0y ago)
- Resistance (weekly, unchanged): $62.78–64.05 (ctr $63.41, +4.7%) [shelf] score 11.7 — t4 (H0/L4) w2 last 2026-11-16, 2 test episodes

- In-window sides verified unchanged: 104 of 110 watchlist sides had a weekly level and kept it exactly; extension touched only empty sides.

### NOW verification (John's ground truth)

- NOW support: monthly double-bottom zone $69.78–71.19 (ctr $70.49, −11.8%) [shelf [monthly]], monthly lows Nov 2022 ($70.25) + Jan 2023 ($70.72) — John's ≈$71.19 from Nov 2022 + Jan 2023 sits at the zone top ✓. The nearer $73.75 cluster (monthly lows Jun 2020, Sep 2022, Dec 2022, score 9.0) is skipped as broken after formation: those are higher lows inside the 2022–23 base, undercut by the double-bottom lows themselves. The $78.17 cluster is weak and likewise undercut.

### Extended levels — sanity flags

- ADBE support ctr $174.98 [monthly] is old: formed Nov 2017–Jan 2018, last touch 8.9y ago. Nearer monthly lows were skipped weak ($190.12 Jun 2026 single low, score 4.0; $179.34 Feb 2018, 3.0), and the Dec 2018 low $204.95 sits at price. Honest nearest decently strong monthly shelf, but age is the story — flagged.
- BMNR support is its ATL $3.92 [monthly] (−66.4%, Jun 2025): only 18 completed months of history and no monthly low cluster below price clears the bar (the $3.92 cluster itself scores 3.0). Last-resort level on a young, violent name — flagged; 'none' would also be defensible.
- FOUR support ctr $36.67 [monthly] (monthly lows Nov 2022 + Nov 2026): the nearer $39.45 cluster (score 9.0) is broken after formation — price traded to $34.56 in Jun 2026 and $35.27 in Oct 2026 — so the re-touched $36.67 zone is the level. Sane.
- ORCL support ctr $91.35 [monthly] (monthly lows Nov 2021 + Apr 2023, −5.6%): nearer $93.85 weak; the stronger $87.29 cluster is broken after formation (2022 lows to $60.78). Sane.
- UBER support ctr $59.33 [monthly] (Dec 2024 monthly low, 3 test episodes, −2.0%) — same level the weekly window saw but scored too weak. Sane.
- No watchlist name lacks a weekly resistance, so the resistance extension is untested on live names this edition; the method is symmetric (monthly highs). No monthly gap or monthly origin candidate fired for any empty side — all six extensions are shelf clusters except BMNR's ATL.
- Monthly bar 5.0 and the >3% broken-after-formation rule are calibrated on NOW's double bottom (and checked sane on the other five); sample-fitted, like the range widening before it.

