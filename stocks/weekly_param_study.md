# Weekly parameter study — longer weekly indicators? (2026-12-11)

John's question: weekly indicators use standard daily parameters on
weekly bars (EMA20/50, RSI14, MACD 12/26/9, Bollinger 20, ATR14,
KDJ9, volume 20). 20 weekly bars is ~5 months — is that enough for
the primary trend timeframe (weekly bias carries vote weight ×3)?
Study only; production parameters, config and spec unchanged.
Script: `weekly_param_study.py`.

## Answer in one paragraph

No measured accuracy gain from longer parameters. Directional
accuracy (Bullish/Bearish weeks only) is 50.8%/51.0% at 1w/4w for
current parameters and 50.9%/51.1% for the combined longer set —
a tenth of a point, inside any reasonable noise band given pooled
weeks share market dates. The one real difference is whipsaw:
combined longer flips bias 7.1 times per name-year vs 8.8 current
(−19%), and calls Neutral less often (11.7% vs 14.5% of weeks).
The bigger finding is not about parameter length at all: the
Bearish weekly bias has negative absolute value (46.0%/43.4% hit
at 1w/4w; mean excess return after Bearish weeks is *positive*),
worst in a down regime at 4 weeks (34.7% hit) — a Bearish weekly
read tends to arrive late, near capitulation, and mean-reverts.
Lengthening parameters does not fix that; every variant shows it.

## Method

- Production logic reused verbatim: indicator series from
  `ta_watchlist` (ema/rsi_wilder/macd/pct_b/kdj/atr_wilder),
  price-action legs from its pivot/structure/candle/chart/gap
  helpers, every week scored by production
  `timeframe_bias(ind, tf="weekly")`. Variants only swap which
  series feed the ema20/ema50/rsi/macd_hist/pct_b slots.
  Parity check: study bias/score equalled production
  `tf_indicators` + `timeframe_bias` on truncated frames for
  NVDA/VZ/CELH/SPY at sampled weeks (12/12 exact).
- Weekly bias legs affected: price vs slow EMA ±1, fast vs slow
  EMA ±1, slow-EMA slope ±1, RSI ±1/±0.5, MACD hist sign ±1 and
  rising/falling ±0.5, %B ±0.5. KDJ9 (±0.5 + J extremes),
  structure ±1, candle/chart/gap ±0.5 are identical across
  variants. Weekly SMA200 and volume confirmation are daily-only
  legs in production and never score here. Candle hammer/star
  context uses EMA20 in all variants (as production) to isolate
  the tested parameters.
- Variants: (a) current EMA20/50, RSI14, MACD 12/26/9, BB20;
  (b) EMA30/60 only (slope off EMA60); (c) MACD 20/40/15 only;
  (d) Bollinger 30 only; (e) RSI21 only; (f) combined
  EMA30/60 + MACD 20/40/15 + BB30 + RSI21. Thresholds
  (RSI 60/50/40, %B 0.5, bias cutoff ±2.0) unchanged.
- Universe: US watchlist 39 + SPY/QQQ plus every 4th name from
  the 518-name universe (163 names fetched; full 530 would add
  correlated observations, not independent evidence). 10y weekly
  bars via the history cache, chunked. 153 names scored
  (35 watchlist; ANT/BMNR/NBIS/RDDT/SPCX/VG + 4 sample names
  excluded, <160 weekly bars). 56,557 name-weeks per variant,
  388 distinct week dates, 2019-06-10 to 2026-11-09. First
  scored week is bar 130 for every variant (identical weeks;
  EMA60/MACD40 warmup). Indicators at week t use bars ≤ t;
  scored weeks end 4 bars before frame end, so no in-progress
  week is ever scored.
- Scoring: bias at week close vs forward 1-week and 4-week close
  returns, absolute and excess vs SPY over the same dates.
  Regime split: SPY close above/below its weekly EMA50
  (down regime = 16.2% of pooled weeks). Base rates: forward
  return > 0 in 53.3% (1w) / 55.2% (4w) of all name-weeks.
- How often variants disagree with current bias: EMA30/60 3.9%
  of weeks, MACD-long 4.7%, BB30 2.3%, RSI21 3.5%, combined
  9.9%.

## Limits

- Survivorship/constituent bias: today's watchlist and universe
  applied to history; dead/delisted names absent, winners
  over-represented (watchlist forward excess is positive in
  every bias bucket for this reason).
- Pooled name-weeks share market dates: 56,557 rows but only
  388 distinct weeks, so effective sample is far smaller and
  sub-0.5pt differences are not distinguishable from noise.
- Production weekly frame is 5y; study frame is 10y. EMA
  seeding differs trivially in the overlap; all variants share
  the study frame, so the comparison is fair.
- Chart-pattern range break uses 20-bar swing levels
  (pre-2026-12-11 production behavior); historical shelf S/R
  per week was not reconstructed. The leg is rare and identical
  across variants.
- This scores the weekly bias alone, not the full call
  (weekly ×3 + daily ×2 + 4H ×1 + gates). A parameter set could
  in principle interact with the other timeframes differently;
  nothing here suggests it would.

## Reading the tables

Hit = forward return in the bias direction (Bullish > 0,
Bearish < 0). Dir acc = hits over Bullish+Bearish weeks;
Dir xacc = same on excess vs SPY. Exc = mean/median forward
excess vs SPY in % after weeks of that bias (for Bearish weeks,
negative would be good; observed is positive).

### All names pooled

| Variant | n | Bull% | Bear% | Neut% | Bull hit 1w/4w | Bear hit 1w/4w | Dir acc 1w/4w | Dir xacc 1w/4w | Flips/name-yr |
|---|---|---|---|---|---|---|---|---|---|
| a_current | 56557 | 56.5 | 29.0 | 14.5 | 53.2/54.9 | 46.0/43.4 | 50.8/51.0 | 49.3/49.1 | 8.8 |
| b_ema30_60 | 56557 | 56.7 | 27.6 | 15.7 | 53.2/54.8 | 45.9/43.2 | 50.8/51.0 | 49.3/49.1 | 9.0 |
| c_macd20_40_15 | 56557 | 56.8 | 29.6 | 13.7 | 53.3/54.9 | 46.0/43.5 | 50.8/51.0 | 49.3/49.1 | 7.8 |
| d_bb30 | 56557 | 57.6 | 29.6 | 12.8 | 53.3/54.9 | 46.2/43.7 | 50.9/51.1 | 49.3/49.2 | 8.2 |
| e_rsi21 | 56557 | 58.5 | 29.8 | 11.7 | 53.2/55.0 | 46.1/43.7 | 50.8/51.1 | 49.3/49.1 | 7.9 |
| f_combined | 56557 | 59.1 | 29.1 | 11.7 | 53.3/54.9 | 46.1/43.5 | 50.9/51.1 | 49.5/49.1 | 7.1 |

| Variant | Bull exc 1w mean/med | Bear exc 1w mean/med | Neut exc 1w mean/med | Bull exc 4w mean/med | Bear exc 4w mean/med |
|---|---|---|---|---|---|
| a_current | +0.08/+0.00 | +0.15/+0.01 | +0.10/-0.03 | +0.32/-0.11 | +0.63/-0.09 |
| b_ema30_60 | +0.08/+0.00 | +0.17/+0.01 | +0.09/-0.02 | +0.31/-0.10 | +0.68/-0.07 |
| c_macd20_40_15 | +0.08/+0.00 | +0.16/+0.01 | +0.09/-0.03 | +0.31/-0.12 | +0.64/-0.09 |
| d_bb30 | +0.08/+0.00 | +0.14/+0.01 | +0.11/-0.03 | +0.32/-0.11 | +0.58/-0.13 |
| e_rsi21 | +0.08/+0.00 | +0.14/+0.00 | +0.13/-0.01 | +0.32/-0.11 | +0.60/-0.11 |
| f_combined | +0.08/+0.00 | +0.15/+0.00 | +0.10/-0.03 | +0.31/-0.11 | +0.59/-0.12 |

### Watchlist only (39 + SPY/QQQ)

| Variant | n | Bull% | Bear% | Neut% | Bull hit 1w/4w | Bear hit 1w/4w | Dir acc 1w/4w | Dir xacc 1w/4w | Flips/name-yr |
|---|---|---|---|---|---|---|---|---|---|
| a_current | 11287 | 59.2 | 27.2 | 13.6 | 53.6/57.6 | 48.8/47.0 | 52.1/54.3 | 48.4/49.1 | 8.3 |
| b_ema30_60 | 11287 | 59.0 | 25.8 | 15.2 | 53.5/57.4 | 48.7/47.0 | 52.1/54.2 | 48.3/48.8 | 8.7 |
| c_macd20_40_15 | 11287 | 59.6 | 27.7 | 12.8 | 53.4/57.4 | 48.7/47.1 | 51.9/54.1 | 48.4/49.0 | 7.3 |
| d_bb30 | 11287 | 60.4 | 27.6 | 12.0 | 53.6/57.5 | 49.0/47.3 | 52.2/54.3 | 48.5/49.1 | 7.6 |
| e_rsi21 | 11287 | 61.2 | 28.0 | 10.8 | 53.6/57.4 | 48.8/47.5 | 52.1/54.3 | 48.6/49.1 | 7.5 |
| f_combined | 11287 | 62.0 | 27.1 | 10.9 | 53.6/57.2 | 48.9/47.5 | 52.2/54.2 | 48.6/49.0 | 6.4 |

| Variant | Bull exc 1w mean/med | Bear exc 1w mean/med | Neut exc 1w mean/med | Bull exc 4w mean/med | Bear exc 4w mean/med |
|---|---|---|---|---|---|
| a_current | +0.28/+0.00 | +0.39/+0.00 | +0.37/+0.00 | +1.17/+0.00 | +1.80/-0.00 |
| b_ema30_60 | +0.25/+0.00 | +0.46/+0.00 | +0.33/+0.00 | +1.09/+0.00 | +1.91/+0.00 |
| c_macd20_40_15 | +0.26/+0.00 | +0.41/+0.00 | +0.39/+0.00 | +1.12/+0.00 | +1.84/+0.00 |
| d_bb30 | +0.28/+0.00 | +0.39/+0.00 | +0.37/+0.00 | +1.17/+0.00 | +1.75/-0.07 |
| e_rsi21 | +0.28/+0.00 | +0.39/+0.00 | +0.35/+0.00 | +1.14/+0.00 | +1.69/-0.07 |
| f_combined | +0.26/+0.00 | +0.44/+0.00 | +0.35/+0.00 | +1.05/+0.00 | +1.74/-0.07 |

### Regime: SPY above weekly EMA50

| Variant | n | Bull% | Bear% | Neut% | Bull hit 1w/4w | Bear hit 1w/4w | Dir acc 1w/4w | Dir xacc 1w/4w | Flips/name-yr |
|---|---|---|---|---|---|---|---|---|---|
| a_current | 47375 | 62.0 | 23.8 | 14.2 | 53.3/54.9 | 46.6/47.3 | 51.4/52.8 | 49.4/49.6 | 8.5 |
| b_ema30_60 | 47375 | 62.0 | 22.7 | 15.3 | 53.2/54.8 | 46.6/47.1 | 51.5/52.7 | 49.4/49.6 | 8.6 |
| c_macd20_40_15 | 47375 | 62.2 | 24.3 | 13.4 | 53.3/54.8 | 46.7/47.3 | 51.5/52.7 | 49.5/49.6 | 7.5 |
| d_bb30 | 47375 | 63.0 | 24.5 | 12.5 | 53.3/54.8 | 46.8/47.5 | 51.5/52.8 | 49.5/49.6 | 7.9 |
| e_rsi21 | 47375 | 64.1 | 24.7 | 11.2 | 53.3/54.9 | 46.9/47.5 | 51.5/52.8 | 49.5/49.6 | 7.6 |
| f_combined | 47375 | 64.7 | 24.1 | 11.2 | 53.4/54.8 | 46.9/47.3 | 51.6/52.7 | 49.6/49.6 | 6.6 |

| Variant | Bull exc 1w mean/med | Bear exc 1w mean/med | Neut exc 1w mean/med | Bull exc 4w mean/med | Bear exc 4w mean/med |
|---|---|---|---|---|---|
| a_current | +0.07/-0.00 | +0.09/-0.06 | +0.09/-0.05 | +0.35/-0.07 | +0.30/-0.45 |
| b_ema30_60 | +0.07/-0.00 | +0.10/-0.07 | +0.09/-0.03 | +0.34/-0.08 | +0.34/-0.46 |
| c_macd20_40_15 | +0.08/+0.00 | +0.09/-0.06 | +0.07/-0.07 | +0.35/-0.10 | +0.31/-0.44 |
| d_bb30 | +0.08/+0.00 | +0.08/-0.07 | +0.08/-0.06 | +0.35/-0.09 | +0.24/-0.47 |
| e_rsi21 | +0.07/-0.00 | +0.07/-0.07 | +0.13/-0.02 | +0.34/-0.09 | +0.27/-0.46 |
| f_combined | +0.08/+0.00 | +0.07/-0.09 | +0.09/-0.06 | +0.33/-0.10 | +0.25/-0.48 |

### Regime: SPY below weekly EMA50

| Variant | n | Bull% | Bear% | Neut% | Bull hit 1w/4w | Bear hit 1w/4w | Dir acc 1w/4w | Dir xacc 1w/4w | Flips/name-yr |
|---|---|---|---|---|---|---|---|---|---|
| a_current | 9182 | 28.4 | 55.5 | 16.2 | 52.3/55.5 | 44.6/34.7 | 47.2/41.8 | 48.6/46.5 | 10.5 |
| b_ema30_60 | 9182 | 29.2 | 53.0 | 17.9 | 52.3/55.6 | 44.6/34.5 | 47.3/42.0 | 48.7/46.6 | 11.0 |
| c_macd20_40_15 | 9182 | 28.5 | 56.6 | 14.9 | 52.3/55.0 | 44.4/35.1 | 47.1/41.8 | 48.4/46.5 | 9.4 |
| d_bb30 | 9182 | 29.2 | 56.1 | 14.7 | 52.4/55.8 | 44.7/35.1 | 47.4/42.2 | 48.6/46.7 | 9.7 |
| e_rsi21 | 9182 | 29.7 | 56.4 | 13.9 | 52.4/56.0 | 44.4/35.1 | 47.2/42.3 | 48.6/46.7 | 9.8 |
| f_combined | 9182 | 30.5 | 55.0 | 14.5 | 52.5/55.9 | 44.3/34.9 | 47.2/42.4 | 48.7/46.9 | 9.3 |

| Variant | Bull exc 1w mean/med | Bear exc 1w mean/med | Neut exc 1w mean/med | Bull exc 4w mean/med | Bear exc 4w mean/med |
|---|---|---|---|---|---|
| a_current | +0.17/+0.10 | +0.30/+0.21 | +0.14/+0.00 | -0.08/-0.60 | +1.37/+0.61 |
| b_ema30_60 | +0.19/+0.13 | +0.31/+0.23 | +0.09/+0.00 | +0.05/-0.45 | +1.42/+0.67 |
| c_macd20_40_15 | +0.09/+0.06 | +0.32/+0.21 | +0.21/+0.03 | -0.17/-0.62 | +1.36/+0.59 |
| d_bb30 | +0.14/+0.08 | +0.29/+0.21 | +0.22/+0.00 | +0.03/-0.52 | +1.33/+0.57 |
| e_rsi21 | +0.15/+0.12 | +0.31/+0.21 | +0.12/+0.00 | +0.01/-0.49 | +1.33/+0.58 |
| f_combined | +0.13/+0.10 | +0.32/+0.21 | +0.15/+0.00 | +0.07/-0.33 | +1.37/+0.59 |


## Recommendation

Keep current weekly parameters. Longer parameters buy no
accuracy in any single-leg or combined variant, on the pooled
sample, the watchlist, or either regime; the combined set's
only real effect is ~19% fewer bias flips and fewer Neutral
weeks, at the cost of changing the bias in ~10% of weeks and
breaking calibration continuity (ledger labels, learning
review buckets) for no measured gain.

If whipsaw itself becomes the complaint, MACD 20/40/15 alone
is the cheapest lever: flips 8.8 → 7.8 per name-year with
identical accuracy, one leg changed. EMA30/60 alone actually
flips slightly *more* (9.0) — the slope leg off EMA60 is
noisier than expected — and should not be adopted on this
evidence.

The finding worth carrying into the mid-December calibration
is the Bearish weekly bias: 43–46% absolute hit rate, positive
mean excess after Bearish weeks, 34.7% 4-week hit rate in a
down regime. That is a bias-construction question (what the
Bearish vote should weigh, or whether late-stage Bearish reads
should be damped), not a parameter-length question — no
variant tested touches it.
