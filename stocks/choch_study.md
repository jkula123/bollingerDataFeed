# CHoCH reversal-accuracy study

John, 2026-12-11. Study only — no production change. Question: when a change-of-character (CHoCH) break fires on the watchlist, how often does price actually reverse in the break direction?

Method: production BOS/CHoCH detection (`ta_watchlist._bos`, spec §10) generalized to every historical event — fractal 5/5 pivots, pivot confirms at p+5, break bar i > p+5 (no lookahead), each level breaks once (first close through), kind from prior structure. Primary sample collapses same-bar multi-level breaks and applies a cooldown (10 daily / 4 weekly bars per ticker/tf/kind/dir) because nearby pivot levels break in clusters with overlapping forward windows; raw counts reported as sensitivity. Entry = break-bar close. Horizons: daily 5/20 trading days, weekly 1/4 weeks. xhit = excess vs benchmark in break direction. Confirmed = swing structure prints in break direction before price closes back through the broken level (horizon 60 daily / 26 weekly bars; racing an opposite CHoCH would be tautological, since that requires structure to have flipped already; BOS confirmation is n/a). Failed = close back through the level within 5 daily / 2 weekly bars. Regime = benchmark vs weekly EMA50. Daily 5y, weekly 10y, in-progress final weekly bar dropped, unadjusted closes (split-adjusted, as production).


## US (benchmark SPY)


### Daily — horizons 5d/20d, data 2021-12-13 → 2026-12-10, parity 40/40 tickers vs production `_bos`, excluded (short/no data): ANT

| Sample | n | dates | hit h1 | hit h2 | xhit h1 | xhit h2 | med h1 | med h2 | confirmed | med bars | failed |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| CHoCH all | 699 | 460 | 49.9% (698) | 49.3% (692) | 47.7% | 47.4% | -0.01% | -0.23% | 27.6% (696) | 18 | 56.4% (698) |
| CHoCH bullish (up) | 366 | 260 | 51.0% (365) | 47.8% (364) | 44.9% | 43.7% | 0.25% | -0.62% | 27.1% (365) | 19 | 55.1% (365) |
| CHoCH bearish (down) | 333 | 233 | 48.6% (333) | 50.9% (328) | 50.8% | 51.5% | -0.06% | 0.41% | 28.1% (331) | 16 | 58.0% (333) |
| CHoCH vol-confirmed | 360 | 284 | 48.6% (360) | 49.6% (357) | 48.1% | 46.8% | -0.12% | -0.08% | 30.1% (359) | 16 | 54.4% (360) |
| CHoCH light volume | 339 | 257 | 51.2% (338) | 49.0% (335) | 47.3% | 48.1% | 0.18% | -0.27% | 24.9% (337) | 18 | 58.6% (338) |
| CHoCH regime up | 543 | 376 | 49.3% (542) | 46.8% (536) | 48.3% | 47.2% | -0.04% | -0.65% | 26.7% (540) | 18 | 57.9% (542) |
| CHoCH regime down | 156 | 84 | 51.9% (156) | 57.7% (156) | 45.5% | 48.1% | 0.35% | 2.40% | 30.8% (156) | 18 | 51.3% (156) |
| BOS all (control) | 811 | 518 | 52.1% (803) | 48.0% (788) | 46.8% | 44.7% | 0.21% | -0.55% | —% (0) | — | 59.3% (803) |
| BOS up | 453 | 319 | 55.5% (452) | 56.5% (451) | 47.8% | 46.6% | 0.42% | 2.03% | —% (0) | — | 56.4% (452) |
| BOS down | 358 | 235 | 47.6% (351) | 36.5% (337) | 45.6% | 42.1% | -0.34% | -3.99% | —% (0) | — | 63.0% (351) |
| CHoCH all, no cooldown (raw) | 974 | 580 | 49.2% (973) | 48.9% (963) | 47.1% | 46.5% | -0.04% | -0.29% | 26.2% (971) | 18 | 56.5% (973) |

Base rate (all eligible bars, n=44427): up hit 52.1% / 53.7%, down hit 47.7% / 46.2%, excess-up 48.5% / 48.7%, excess-down 48.8% / 48.5% (h1/h2). Structure ever flips into break direction within horizon in 90.3% of CHoCH events (confirmation column additionally requires the flip before any reclaim).


### Weekly — horizons 1w/4w, data 2016-12-12 → 2026-11-30, parity 39/39 tickers vs production `_bos`, excluded (short/no data): ANT, SPCX

| Sample | n | dates | hit h1 | hit h2 | xhit h1 | xhit h2 | med h1 | med h2 | confirmed | med bars | failed |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| CHoCH all | 237 | 154 | 46.8% (237) | 47.2% (233) | 44.7% | 44.6% | -0.22% | -0.69% | 18.5% (233) | 17 | 42.2% (237) |
| CHoCH bullish (up) | 107 | 83 | 55.1% (107) | 51.4% (107) | 47.7% | 47.7% | 0.24% | 0.62% | 24.3% (107) | 18 | 36.4% (107) |
| CHoCH bearish (down) | 130 | 79 | 40.0% (130) | 43.7% (126) | 42.3% | 42.1% | -1.26% | -1.19% | 13.5% (126) | 16 | 46.9% (130) |
| CHoCH vol-confirmed | 130 | 91 | 45.4% (130) | 42.3% (130) | 43.1% | 42.3% | -0.97% | -1.53% | 18.0% (128) | 17 | 43.1% (130) |
| CHoCH light volume | 107 | 86 | 48.6% (107) | 53.4% (103) | 46.7% | 47.6% | -0.10% | 0.96% | 19.0% (105) | 16 | 41.1% (107) |
| CHoCH regime up | 182 | 126 | 48.9% (182) | 50.5% (182) | 47.8% | 47.8% | -0.10% | 0.29% | 19.1% (178) | 16 | 36.3% (182) |
| CHoCH regime down | 55 | 28 | 40.0% (55) | 35.3% (51) | 34.5% | 33.3% | -3.09% | -5.43% | 16.4% (55) | 20 | 61.8% (55) |
| BOS all (control) | 285 | 194 | 49.5% (285) | 49.8% (283) | 44.2% | 41.0% | -0.04% | -0.06% | —% (0) | — | 41.8% (285) |
| BOS up | 189 | 140 | 55.0% (189) | 52.9% (189) | 46.6% | 40.7% | 0.36% | 0.91% | —% (0) | — | 38.6% (189) |
| BOS down | 96 | 64 | 38.5% (96) | 43.6% (94) | 39.6% | 41.5% | -1.71% | -1.52% | —% (0) | — | 47.9% (96) |
| CHoCH all, no cooldown (raw) | 293 | 180 | 45.7% (293) | 48.1% (287) | 44.0% | 44.9% | -0.43% | -0.64% | 17.7% (288) | 17 | 44.7% (293) |

Base rate (all eligible bars, n=15358): up hit 53.1% / 56.0%, down hit 46.7% / 43.9%, excess-up 49.2% / 49.5%, excess-down 47.6% / 47.3% (h1/h2). Structure ever flips into break direction within horizon in 65.8% of CHoCH events (confirmation column additionally requires the flip before any reclaim).


## CN (benchmark 510300.SS)


### Daily — horizons 5d/20d, data 2021-12-13 → 2026-12-11, parity 13/13 tickers vs production `_bos`

| Sample | n | dates | hit h1 | hit h2 | xhit h1 | xhit h2 | med h1 | med h2 | confirmed | med bars | failed |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| CHoCH all | 205 | 180 | 51.0% (204) | 52.2% (201) | 49.0% | 44.8% | 0.14% | 0.65% | 26.8% (205) | 17 | 56.9% (204) |
| CHoCH bullish (up) | 106 | 97 | 55.2% (105) | 47.1% (104) | 45.7% | 39.4% | 0.41% | -0.79% | 33.0% (106) | 16 | 54.3% (105) |
| CHoCH bearish (down) | 99 | 88 | 46.5% (99) | 57.7% (97) | 52.5% | 50.5% | 0.00% | 1.37% | 20.2% (99) | 18 | 59.6% (99) |
| CHoCH vol-confirmed | 120 | 109 | 55.0% (120) | 48.7% (119) | 45.8% | 40.3% | 0.44% | -0.44% | 32.5% (120) | 16 | 53.3% (120) |
| CHoCH light volume | 85 | 78 | 45.2% (84) | 57.3% (82) | 53.6% | 51.2% | -0.02% | 1.37% | 18.8% (85) | 18 | 61.9% (84) |
| CHoCH regime up | 80 | 71 | 50.0% (80) | 45.0% (80) | 52.5% | 45.0% | 0.08% | -0.60% | 25.0% (80) | 14 | 61.3% (80) |
| CHoCH regime down | 125 | 109 | 51.6% (124) | 57.0% (121) | 46.8% | 44.6% | 0.23% | 1.37% | 28.0% (125) | 17 | 54.0% (124) |
| BOS all (control) | 223 | 197 | 44.6% (222) | 48.8% (215) | 41.9% | 45.6% | -0.61% | -0.14% | —% (0) | — | 66.7% (222) |
| BOS up | 83 | 78 | 43.4% (83) | 48.2% (83) | 37.3% | 44.6% | -0.67% | -0.87% | —% (0) | — | 65.1% (83) |
| BOS down | 140 | 120 | 45.3% (139) | 49.2% (132) | 44.6% | 46.2% | -0.54% | -0.06% | —% (0) | — | 67.6% (139) |
| CHoCH all, no cooldown (raw) | 282 | 224 | 50.2% (281) | 51.1% (278) | 49.5% | 46.0% | 0.04% | 0.34% | 29.1% (282) | 16 | 55.9% (281) |

Base rate (all eligible bars, n=14248): up hit 45.5% / 43.4%, down hit 53.5% / 56.1%, excess-up 45.5% / 44.9%, excess-down 54.5% / 55.1% (h1/h2). Structure ever flips into break direction within horizon in 90.7% of CHoCH events (confirmation column additionally requires the flip before any reclaim).


### Weekly — horizons 1w/4w, data 2016-12-12 → 2026-12-07, parity 12/12 tickers vs production `_bos`, excluded (short/no data): 688825.SS

| Sample | n | dates | hit h1 | hit h2 | xhit h1 | xhit h2 | med h1 | med h2 | confirmed | med bars | failed |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| CHoCH all | 89 | 74 | 48.3% (89) | 59.1% (88) | 47.2% | 58.0% | 0.00% | 2.52% | 25.3% (87) | 17 | 34.8% (89) |
| CHoCH bullish (up) | 48 | 41 | 47.9% (48) | 60.4% (48) | 41.7% | 62.5% | 0.00% | 2.71% | 29.2% (48) | 17 | 37.5% (48) |
| CHoCH bearish (down) | 41 | 37 | 48.8% (41) | 57.5% (40) | 53.7% | 52.5% | 0.00% | 1.57% | 20.5% (39) | 16 | 31.7% (41) |
| CHoCH vol-confirmed | 44 | 39 | 47.7% (44) | 54.5% (44) | 38.6% | 54.5% | 0.00% | 1.53% | 27.3% (44) | 16 | 36.4% (44) |
| CHoCH light volume | 45 | 37 | 48.9% (45) | 63.6% (44) | 55.6% | 61.4% | 0.00% | 3.87% | 23.3% (43) | 18 | 33.3% (45) |
| CHoCH regime up | 56 | 44 | 42.9% (56) | 64.3% (56) | 44.6% | 64.3% | -0.05% | 2.82% | 32.1% (56) | 16 | 37.5% (56) |
| CHoCH regime down | 33 | 30 | 57.6% (33) | 50.0% (32) | 51.5% | 46.9% | 0.95% | -0.26% | 12.9% (31) | 18 | 30.3% (33) |
| BOS all (control) | 112 | 94 | 46.4% (112) | 46.7% (107) | 53.6% | 50.5% | 0.00% | -1.71% | —% (0) | — | 40.2% (112) |
| BOS up | 40 | 38 | 57.5% (40) | 47.5% (40) | 55.0% | 47.5% | 2.02% | -1.87% | —% (0) | — | 42.5% (40) |
| BOS down | 72 | 56 | 40.3% (72) | 46.3% (67) | 52.8% | 52.2% | -0.32% | -1.14% | —% (0) | — | 38.9% (72) |
| CHoCH all, no cooldown (raw) | 114 | 93 | 54.4% (114) | 59.3% (113) | 53.5% | 58.4% | 0.72% | 2.34% | 26.8% (112) | 16 | 33.3% (114) |

Base rate (all eligible bars, n=5734): up hit 46.7% / 46.3%, down hit 50.0% / 52.6%, excess-up 45.9% / 46.6%, excess-down 52.9% / 53.4% (h1/h2). Structure ever flips into break direction within horizon in 78.7% of CHoCH events (confirmation column additionally requires the flip before any reclaim).


## Recent CHoCH events (US, last 30 days to 2026-12-10)

| Date | Ticker | TF | Dir | Level | Close | Vol | Move in dir to date | Bars since |
|---|---|---|---|---:|---:|---|---:|---:|
| 2026-11-13 | NVDA | daily | down | 164.07 | 162.85 | confirmed | +22.89% | 18 |
| 2026-11-16 | ADBE | weekly | down | 224.67 | 217.71 | light | -0.41% | 2 |
| 2026-11-16 | NOW | weekly | down | 89.39 | 87.61 | light | +3.60% | 2 |
| 2026-11-16 | PATH | weekly | down | 11.57 | 10.96 | light | +4.74% | 2 |
| 2026-11-16 | SMCI | weekly | down | 23.38 | 21.65 | light | -13.30% | 2 |
| 2026-11-16 | SPY | weekly | down | 716.58 | 689.81 | confirmed | -5.55% | 2 |
| 2026-11-17 | PATH | daily | down | 12.73 | 12.39 | light | +24.86% | 16 |
| 2026-11-17 | VEEV | daily | down | 294.99 | 288.41 | light | +6.25% | 16 |
| 2026-11-18 | ADBE | daily | down | 227.00 | 226.20 | light | +9.81% | 15 |
| 2026-11-18 | NVO | daily | down | 39.53 | 39.43 | confirmed | -2.89% | 15 |
| 2026-11-19 | ADBE | daily | down | 224.67 | 221.68 | light | +7.97% | 14 |
| 2026-11-19 | PATH | daily | down | 11.57 | 11.23 | light | +17.10% | 14 |
| 2026-11-20 | NVDA | daily | down | 129.16 | 125.53 | confirmed | -0.03% | 13 |
| 2026-11-20 | NVO | daily | down | 37.96 | 37.82 | light | -7.27% | 13 |
| 2026-12-01 | BE | daily | up | 217.85 | 227.22 | confirmed | -20.65% | 7 |
| 2026-12-07 | META | daily | up | 648.45 | 650.60 | light | -0.19% | 3 |

Weekly event date = week-start (Monday) bar date; the break is known at that week's close. Recent tables use same-bar-collapsed events without cooldown, so a second leg of the same move can appear. Moves to date are immature where bars since < horizon.


## Recent CHoCH events (CN, last 30 days to 2026-12-11)

| Date | Ticker | TF | Dir | Level | Close | Vol | Move in dir to date | Bars since |
|---|---|---|---|---:|---:|---|---:|---:|
| 2026-11-16 | 000767.SZ | weekly | down | 2.76 | 2.75 | light | -0.36% | 3 |
| 2026-11-26 | 300999.SZ | daily | down | 24.73 | 24.38 | light | -4.51% | 11 |
| 2026-11-26 | 601888.SS | daily | down | 48.27 | 48.19 | light | -10.77% | 11 |
| 2026-12-03 | 002049.SZ | daily | up | 53.40 | 53.99 | confirmed | -4.07% | 6 |
| 2026-12-09 | 601600.SS | daily | up | 7.88 | 7.92 | light | -2.27% | 2 |

## Reading

- US daily CHoCH is a coin flip directionally: 49.9% hit at 5d, 49.3% at 20d (n=699), excess hit below 50% both horizons. Bullish daily CHoCH fades by 20d (47.8%); bearish holds up slightly better (50.9% at 20d, excess 51.5%).
- US weekly CHoCH is worse than a coin flip overall (46.8% 1w / 47.2% 4w), driven by bearish weekly CHoCH (40.0% / 43.7%) — weekly structure breaks down tend to arrive late and mean-revert, same pattern as the Bearish weekly bias in the weekly-parameter study. Bullish weekly CHoCH is the one respectable cell (55.1% / 51.4%), though still below the up base rate and excess hit is 47.7% at 4w.
- Volume confirmation does not rescue it (US daily vol-confirmed vs light: see table; weekly vol-confirmed is worse). Regime-down daily CHoCH looks better absolutely but not in excess — that is market beta after washouts, not stock-level reversal skill.
- Structure rarely confirms cleanly: only 27.6% of US daily and 18.5% of weekly CHoCH flip structure before price reclaims the level; 56.4% of daily CHoCH close back through the level within 5 bars. The break usually does not hold — CHoCH is first evidence, not a reversal, exactly as labelled.
- BOS control is not strong either (US daily BOS up 56.5% at 20d is the best cell; BOS down 36.5% — downside breaks mean-revert hard). CN mirrors the US daily coin-flip; CN weekly 4w looks strong (59.1%, n=89) but n is small, dates cluster, and CN weekly closes carry stale-print noise — treat as unproven.
- Verdict: keep CHoCH annotation-only. It marks where structure first cracked; as a standalone reversal signal it has no directional edge in this sample. Any future promotion needs it combined with confirmation (structure flip holding, volume, location) and judged on ledger labels, not the raw event.

## Limits

- Today's watchlist applied to history: survivorship / constituent bias (removed or dead names absent; recent listings contribute short histories).
- Events cluster on shared market dates (one market turn fires many names at once); distinct-date counts are shown and effective independent n is far below event n.
- Forward windows overlap across events and tickers even after cooldown.
- Entry at break-bar close assumes acting on the signal the bar it prints; no costs/slippage.
- Unadjusted closes: dividend yield not in returns (production convention).
- CN weekly Yahoo closes contain ~6-8% zero-change weeks (suspensions / stale prints), which compresses CN weekly medians toward zero.

