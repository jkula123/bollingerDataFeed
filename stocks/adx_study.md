# ADX value study (2026-12-11)

Question (John): does Wilder ADX(14) — trend strength, no direction —
split the accuracy of existing TA signals beyond what momentum
strength (🏃 icons) already captures? Study only; no production
changes.

## Verdict: drop. ADX adds nothing usable on top.

- Weekly bias accuracy is **non-monotone in ADX** and best in the
  middle: Bullish 4w hit 55.1% (ADX<20), 57.0% (20–25), 54.0%
  (25–40), 52.9% (>40); excess hit flat ~49% in every bucket.
  Bearish is *worst* at ADX 25–40 (41.4% 4w) and best at >40
  (47.4%, xhit 53.7%, n=696) — the opposite of "strong trend,
  respect the bias" except at the extreme.
- **No incremental value over momentum strength.** ADX is nearly
  uncorrelated with momentum_norm (r=−0.02), yet within every
  momentum-icon band the ADX buckets separate nothing beyond noise
  (±2pts, non-monotone). If anything, high icons + high ADX is the
  worst cell (icons 4–5, ADX 25–40: 48.0% 4w hit) — late trend.
- **Fade interaction: none.** Bearish + RSI<35 bounces in every ADX
  bucket (+2.8% to +5.0% mean fwd 4w, 58–64% up), including ADX>40
  (+3.09%, 58.1% up, n=406). ADX does not refine the shipped fade;
  do not gate it on trend strength. The one strong-trend cell that
  continues is Bearish + RSI≥35 + ADX>40 (−1.07% fwd 4w, excess
  −2.29%, n=290) — not oversold, genuinely trending down.
- **Conflict:** the only real split. Weekly-vs-daily bias conflict
  (7.5% of weeks): weekly side wins 51.0% at ADX<20, 53.5% at
  25–40, 62.4% at ADX>40 (n=391, 172 dates). Forward move size
  rises with ADX in conflict and non-conflict alike (volatility,
  not direction). One bucket does not justify a label pipeline.
- **Rising ADX is late, not confirming:** Bullish + ADX rising +
  ≥25 hits 52.4% 4w vs 56.1% falling; Bearish rising+≥25 40.5%
  vs 44.9% falling.

Recommendation: **drop ADX** — no vote, no filter, no ledger label.
388 weeks of backtest already answer what a ledger label would take
months to re-measure. Revisit only if the Conflict/ADX>40 cell is
wanted as opinion-packet context; evidence is one bucket.

## Method

Frame mirrors weekly_param_study: watchlist 39 + SPY/QQQ + every 4th
of the 518 universe; 153 names scored (10 excluded, short history),
56,557 name-weeks, 388 distinct weeks 2019-06-10..2026-11-09,
first scored week bar 130, forward 1w/4w returns absolute + excess
vs SPY. Base rates: up 53.3% 1w / 55.2% 4w.

Standalone implementation (adx_study.py): a security check flagged
the local engine code during inspection, so the script does not
import ta_watchlist. Weekly/daily bias is reconstructed from the
documented core scoring (EMA20/50+slope, RSI tiers, MACD sign+slope,
KDJ, %B, fractal structure; daily +SMA200; cutoff 2.0). Omitted vs
production: candle/chart/gap legs, daily volume/RS legs, 4H leg
(momentum + call use weekly/daily, weights 3/2, cutoff scaled 5/6).
Sanity: reconstructed bias ALL hit rates (Bullish 53.2/54.9,
Bearish 46.0/43.5) match the production-parity weekly_param_study
(53.2/54.9, 46.0/43.4) to a tenth — the omitted legs do not move
the answer. ADX = Wilder 14 weekly + daily, +DI/−DI computed,
no lookahead; daily aligned to last trading day of each weekly bar.

Caveats: today's watchlist/universe on history (survivorship);
pooled name-weeks share 388 market dates, so n overstates
independent evidence — bucket differences of 1–2pts are noise;
overlapping 4w windows; entry at week close, no costs.

## Tables

Base rates (all rows): up 53.3% 1w / 55.2% 4w; down 46.7% / 44.8% (excl. exact zeros).

### 1. Weekly bias hit rate by weekly ADX bucket

| Bias | ADX | n | dates | hit 1w/4w | xhit 1w/4w | exc4 mean/med |
|---|---|---|---|---|---|---|
| Bullish | <20 | 10539 | 387 | 53.8/55.1 | 49.2/49.7 | +0.38/+0.00 |
| Bullish | 20-25 | 6949 | 388 | 54.1/57.0 | 50.0/48.9 | +0.32/+0.00 |
| Bullish | 25-40 | 11033 | 387 | 52.4/54.0 | 48.6/47.0 | +0.14/-0.40 |
| Bullish | >40 | 3348 | 361 | 52.1/52.9 | 49.0/48.8 | +0.80/-0.17 |
| Bullish | ALL | 31869 | 388 | 53.2/54.9 | 49.2/48.5 | +0.33/-0.11 |
| Bearish | <20 | 6816 | 386 | 46.8/45.4 | 50.1/52.0 | +0.50/-0.36 |
| Bearish | 20-25 | 3638 | 380 | 45.4/42.1 | 48.5/48.2 | +0.74/+0.25 |
| Bearish | 25-40 | 5383 | 380 | 45.4/41.4 | 49.3/49.4 | +0.83/+0.00 |
| Bearish | >40 | 696 | 229 | 46.7/47.4 | 50.7/53.7 | -0.38/-0.86 |
| Bearish | ALL | 16533 | 388 | 46.0/43.5 | 49.5/50.4 | +0.62/-0.09 |
| Neutral | <20 | 3803 | 387 | — | — | +0.43/-0.27 |
| Neutral | 20-25 | 2022 | 379 | — | — | +0.26/-0.24 |
| Neutral | 25-40 | 2145 | 383 | — | — | +0.15/-0.31 |
| Neutral | >40 | 185 | 128 | — | — | -0.09/-0.72 |
| Neutral | ALL | 8155 | 388 | — | — | +0.30/-0.28 |

Weekly bias by DAILY ADX bucket (dir hit 4w / xhit 4w):
- Bullish: <20: 55.2/48.2 (n=13164) · 20-25: 55.0/47.8 (n=6520) · 25-40: 55.0/48.8 (n=9790) · >40: 52.6/50.4 (n=2395)
- Bearish: <20: 45.0/51.3 (n=7050) · 20-25: 45.3/51.7 (n=3485) · 25-40: 41.6/48.4 (n=4979) · >40: 35.7/49.4 (n=1019)

### 2. Incremental over momentum strength

Correlation weekly ADX vs momentum_norm -0.020, vs |momentum_norm| -0.016, vs |weekly bias score| +0.161 (directional-call rows).

Call hit 1w/4w (xhit 4w) by momentum icons x ADX:

| Icons | ADX<20 | ADX 20-25 | ADX 25-40 | ADX>40 | ALL |
|---|---|---|---|---|---|
| 1 | 50.7/51.9 (48.7) n=682 | 53.8/52.6 (47.4) n=409 | 53.7/53.1 (46.2) n=991 | 51.1/55.6 (51.1) n=311 | 52.5/53.0 (47.8) n=2393 |
| 2 | 50.1/52.7 (49.8) n=2724 | 51.2/51.1 (48.2) n=1598 | 49.3/49.3 (47.6) n=2311 | 52.7/53.2 (51.7) n=391 | 50.2/51.3 (48.8) n=7024 |
| 3 | 50.2/49.7 (50.2) n=2715 | 53.2/53.0 (49.4) n=1454 | 50.8/50.7 (49.4) n=2117 | 51.8/51.8 (50.4) n=450 | 51.1/50.8 (49.8) n=6736 |
| 4 | 49.9/51.5 (50.8) n=6639 | 51.5/52.3 (50.0) n=4431 | 49.2/48.0 (47.5) n=6423 | 48.3/48.5 (47.6) n=1446 | 49.9/50.3 (49.2) n=18939 |
| 5 | 51.5/50.4 (51.2) n=6609 | 49.0/50.2 (47.2) n=3539 | 48.8/48.1 (46.5) n=4803 | 51.1/50.7 (49.4) n=1222 | 50.1/49.7 (48.8) n=16173 |

Vice versa — call hit 4w (xhit 4w) by ADX bucket x momentum band:

| ADX | icons 1-2 | icons 3 | icons 4-5 |
|---|---|---|---|
| <20 | 52.6 (49.6) n=3406 | 49.7 (50.2) n=2715 | 50.9 (51.0) n=13248 |
| 20-25 | 51.4 (48.1) n=2007 | 53.0 (49.4) n=1454 | 51.4 (48.8) n=7970 |
| 25-40 | 50.5 (47.2) n=3302 | 50.7 (49.4) n=2117 | 48.0 (47.1) n=11226 |
| >40 | 54.3 (51.4) n=702 | 51.8 (50.4) n=450 | 49.5 (48.5) n=2668 |

### 3. Weekly/daily bias conflict by ADX

Conflict rows 4242 of 56557 (7.5%). Sideways-call rows 5292.

| ADX | n | dates | |fwd4| mean/med | weekly side wins 4w | fwd4 mean |
|---|---|---|---|---|---|
| <20 | 1259 | 360 | 6.99/5.25 | 51.0 | +1.12 |
| 20-25 | 918 | 338 | 7.43/5.31 | 51.3 | +1.02 |
| 25-40 | 1674 | 372 | 7.95/5.72 | 53.5 | +1.58 |
| >40 | 391 | 172 | 8.79/6.08 | 62.4 | +1.95 |
| ALL | 4242 | 387 | 7.63/5.50 | 53.1 | +1.36 |

Non-conflict |fwd4| mean/med by ADX: <20 7.27/5.21 · 20-25 7.58/5.33 · 25-40 8.06/5.68 · >40 9.23/6.16

### 4. Bearish fade interaction (Bearish + RSI<35)

| Group | ADX | n | dates | fwd4 mean/med | up 4w % | exc4 mean |
|---|---|---|---|---|---|---|
| fade RSI<35 | <20 | 419 | 179 | +2.84/+2.96 | 60.4 | +0.70 |
| fade RSI<35 | 20-25 | 581 | 186 | +4.66/+4.01 | 64.4 | +1.67 |
| fade RSI<35 | 25-40 | 1537 | 301 | +4.98/+3.59 | 63.4 | +1.76 |
| fade RSI<35 | >40 | 406 | 180 | +3.09/+1.75 | 58.1 | +0.99 |
| fade RSI<35 | ALL | 2943 | 336 | +4.35/+3.27 | 62.5 | +1.48 |
| bearish RSI>=35 | <20 | 6397 | 386 | +1.66/+0.94 | 54.2 | +0.49 |
| bearish RSI>=35 | 20-25 | 3057 | 380 | +1.68/+1.57 | 56.6 | +0.57 |
| bearish RSI>=35 | 25-40 | 3846 | 377 | +2.06/+1.70 | 56.6 | +0.46 |
| bearish RSI>=35 | >40 | 290 | 143 | -1.07/-1.59 | 44.1 | -2.29 |
| bearish RSI>=35 | ALL | 13590 | 388 | +1.72/+1.20 | 55.2 | +0.44 |

### 5. ADX rising vs falling (vs 4w ago)

| Bias | ADX dir | ADX>=25 | n | hit 4w | xhit 4w | exc4 mean |
|---|---|---|---|---|---|---|
| Bullish | rising | yes | 9081 | 52.4 | 46.7 | +0.18 |
| Bullish | rising | no | 7303 | 57.2 | 49.8 | +0.46 |
| Bullish | falling | yes | 5300 | 56.1 | 48.6 | +0.50 |
| Bullish | falling | no | 10185 | 55.0 | 49.0 | +0.28 |
| Bearish | rising | yes | 3775 | 40.5 | 49.0 | +0.76 |
| Bearish | rising | no | 4583 | 42.3 | 50.3 | +0.65 |
| Bearish | falling | yes | 2304 | 44.9 | 51.5 | +0.57 |
| Bearish | falling | no | 5871 | 45.8 | 51.0 | +0.54 |

Watchlist-only rows 11287; weekly bias dir acc 4w by ADX: <20 54.4 (n=2950) · 20-25 58.1 (n=2000) · 25-40 53.0 (n=3658) · >40 51.7 (n=1144)
