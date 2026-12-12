# TA calibration analysis — 2026-12-11

John approved running this now. **Analysis + recommendations only;
no parameter/config/spec rule changed.** Script:
`ta_calibration_2026-12-11.py` (slices + Sideways sims + flag stats;
`--fade` adds the bearish-weekly oversold-fade backtest on the
`weekly_param_study` frame).

## Headline

- US: 200 scored calls, 5 as_of dates (2026-11-27…12-03), all Down
  regime. Absolute 60.0%, relative vs SPY 69.0%.
- CN: 30 scored calls, 2 as_of dates (2026-12-02, 12-04; only 4 rows
  scored on 12-02), all Down regime. Absolute 16.7%, relative vs
  510300.SS 36.7%. **No CN bucket can be conclusive** (max 2 dates).
- Bucket verdicts: conclusive = n≥15 over ≥5 distinct dates;
  suggestive = n≥15 over 2–4 dates; thin = otherwise. US buckets are
  "conclusive" only in the clustered-rule sense — 5 shared market
  dates in one falling regime is still one regime, so treat every
  US conclusion as regime-conditional.
- Scoring asymmetry (verified 200/200 US, 30/30 CN): absolute Up/Down
  needs the 5d move beyond the ATR band; relative Up/Down needs only
  excess sign; Sideways needs |move| and |excess| inside the band on
  both. Relative accuracy is therefore structurally flattered for
  directional calls and Sideways is judged hardest.

## 1. Call accuracy slices

### US (n=200, 5 dates)

By call — all conclusive:

| Call | n | Abs % | Rel % | Mean move % | Mean excess % |
|---|---|---|---|---|---|
| Down | 141 | 68.8 | 73.0 | −4.79 | −2.79 |
| Up | 34 | 41.2 | 70.6 | −0.89 | +1.30 |
| Sideways | 25 | 36.0 | 44.0 | −1.23 | +1.07 |

By date: abs 47.5% (11-27) rising to 70.0% (12-03) as the selloff
deepened; rel 62.5–72.5%. Regime: all 200 Down — no regime split
exists in the scored set.

Monthly trend (conclusive): down 76.9/74.4 (n=39), mixed 82.9/85.7
(n=35), up 44.8/60.4 (n=96), None 60.0/70.0 (n=30). The split is
driven by Down calls: Down-in-monthly-down 88.9/88.9 (n=27),
Down-in-monthly-mixed 84.8/87.9 (n=33), Down-in-monthly-up
51.9/55.6 (n=54) — all conclusive. Monthly MACD up: 44.9/44.9
(n=49) vs MACD down 66.1/78.5 (n=121), conclusive. Up-in-monthly-up
is still only 37.0 abs / 70.4 rel (n=27): relative picking works,
absolute direction against the tape does not.

CMF: daily distribution state 65.3/74.1 (n=147), neutral 50.0/60.5
(n=38), accumulation 33.3/40.0 (n=15) — conclusive buckets, but
call-mix confounded (accumulation rows are mostly Up/Sideways into a
selloff; mean excess only −0.08%). Quiet accumulating: 27.3/36.4,
n=11 over 4 dates, thin — but mean excess +2.66%, i.e. those names
held up relatively while absolute calls failed. Quiet distributing:
59.5/71.4 (n=42), indistinguishable from baseline. Weekly CMF state
barely separates (54–63 abs). No CMF promotion case yet.

Momentum icons: no monotone relationship. Grouped 0–1: 52.2/60.9
(n=46), 2–3: 68.6/72.9 (n=70), 4–5: 57.1/70.2 (n=84), all
conclusive. Icons describe, they do not rank accuracy.

Weekly bias: Bearish 71.0/73.2 (n=138; move-in-direction 84.8%),
Bullish 38.5/66.7 (n=39), Neutral 27.8/44.4 (n=18, mean move
+1.91% — weekly-neutral names bounced). Daily bias similar shape.
In this falling-regime window the bearish weekly bias worked; the
10y backtest (§3) says that is regime luck, not a general property.

Vote: −6: 70.2/73.8 (n=84), −5: 75.0/71.4 (n=28), 0: 45.0/45.0
(n=20), +6: 33.3/73.3 (n=15) — conclusive; intermediate votes thin.
Full alignment (+6) Up calls were the worst absolute bucket with
size; full alignment Down was strong. Alignment-counter labels exist
on only 40 scored US rows (2026-12-03, 1 date) — every alignment
bucket thin, no separation visible. Sector RS rising: 63.1/69.2
(n=65) vs not 60.8/68.0 (n=125) — no separation. Fund lean confirm
62.2/73.0 (n=74) vs conflict 58.6/67.2 (n=58) — weak separation.

Unavailable on the scored set (labels started after the scored
dates; zero scored rows): estimate revisions, score tier, value
pill, buy/sell areas, trader-flag presence, regime conflict,
earnings distance, RS-3m (US labels from 2026-12-08/10), BOS/Fib
(from 2026-12-11 CN / 12-12 US). Turnaround and warning presence are
not ledger labels at all. These slices become possible as the
Dec 4–10 editions mature; nothing here should be read as evidence
about them.

### CN (n=30, 2 dates — suggestive at best)

Down 17.9/32.1 (n=28, suggestive), Up 0/100 (n=2, thin), no
Sideways. Weekly Bearish move-in-direction 48.0%, excess-in-direction
36.0% (n=25); daily Bearish 36.0/28.0. Mean move after Down calls
+0.39%, mean excess +0.94% — the calls were wrong in both senses,
not just tape. Monthly trend does not rescue it (Down-in-monthly-down
18.2 abs, n=11 thin). CMF/alignment/momentum buckets all thin or
suggestive with no clean separation. Two clustered dates into a
bounce cannot distinguish "CN parameters wrong" from "bad week";
§6 keeps CN parameter changes in wait.

## 2. Sideways deep-dive (US n=25, conclusive bucket; CN none)

Sideways is not neutrality — it is timeframe conflict. Vote is
exactly 0 in 20/25, +1 in 4, −1 in 1. Bias combos: Bullish-weekly/
Bearish-daily/Bearish-short 9, Bearish/Bullish/Bullish 7,
all-Neutral only 3. Weekly structure HH/HL in 15/25, mixed 6,
LH/LL 3. Median 5d move −1.61%, range −12.12%…+12.02%. Failures
broke down 12 times, up 4 times — in a Down regime, conflict
resolved downward.

Relabeling simulations on the full scored set (baseline
60.0 abs / 69.0 rel):

| Variant | Abs % | Rel % |
|---|---|---|
| Exclude Sideways ("No edge") | 63.4 (n=175) | 72.6 |
| Sideways → direction by vote sign (0 stays) | 60.0 | 68.0 |
| Sideways → vote sign, 0 → Down | 59.5 | 66.5 |
| call_cutoff 1 | 60.0 | 68.0 |
| call_cutoff 3 | 57.0 | 65.5 |
| Sideways only if weekly structure mixed | 60.5 | 68.5 |
| Sideways scoring band ×1.5 / ×2.0 | 36.0 / 60.0 (Sideways only) | — |

No redefinition makes Sideways directional; vote sign carries no
information at vote 0 (by construction) and structure-gating gains
0.5pt abs, loses 0.5pt rel — noise. Widening the scoring band is
grading oneself easier, not a fix. The honest fix is presentational:
relabel Sideways as conflict/no-edge and report headline accuracy
excluding it (63.4/72.6), while keeping it in the ledger.

## 3. Bearish weekly bias + oversold fade

Ledger window contradicts the backtest, and the backtest has 388
dates against the ledger's 5: weekly Bearish hit 46.0% (1w) /
43.4% (4w) pooled, 34.7% at 4w in down regimes
(`weekly_param_study.md`). Stronger bearish score is worse:
score ≤−5 hit4 40.4%, −5…−3.5: 43.5%, −3.5…−2: 45.8%.

Fade test on the same frame (153 names, 56,557 name-weeks,
a_current bias; bearish + weekly RSI below threshold relabeled):

| Variant | Bear hit 1w/4w | Dir acc 1w/4w | Watchlist dir 1w/4w |
|---|---|---|---|
| Baseline | 46.0/43.4 | 50.8/51.0 | 52.1/54.3 |
| RSI<30 → Neutral (n=991) | 46.3/43.9 | 51.0/51.4 | 52.3/54.6 |
| RSI<35 → Neutral (n=2,948) | 46.8/44.7 | 51.3/51.9 | 52.6/55.1 |
| RSI<40 → Neutral (n=6,821) | 47.2/45.5 | 51.8/52.8 | 53.0/56.0 |
| RSI<40 → Bullish contrarian | 47.2/45.5 | 52.4/53.7 | 53.0/56.1 |
| %B<0 → Neutral | 46.6/44.4 | 51.1/51.6 | — |
| KDJ J≤0 → Neutral | 46.5/44.2 | 51.2/51.7 | — |
| Bullish & RSI>70 → Neutral | — | 50.7/50.8 | — |

Affected subset (bearish & RSI<40): mean fwd +0.79% (1w) / +3.23%
(4w), excess +1.18% at 4w — these weeks bounce. Caveats: RSI<40 is
42% of bearish weeks and the RSI leg itself contributes −1 to the
bearish score below 40, so the fade partly undoes a construction
choice; the test relabels the weekly bias alone, not the full
weekly×3+daily×2+short×1 call; pooled weeks share dates;
survivorship as in the parent study. The symmetric bullish fade
does nothing — asymmetry is real in this frame. CN ledger: Down
calls with weekly RSI<40 were 21.4 abs (n=14, thin) vs 14.3 without
— no CN fade evidence either way; do not port blindly.

## 4. Trader flags

US: 31 rows, all SELL, 6 closed / 25 open. Closed all hit target:
R = +1.20, +0.49, +0.24, +0.20, +0.11, +0.01; sum +2.25R, mean
+0.375R, win 6/6 — but 24 of 31 entries are the 2026-12-03 batch
with entry RR<1 in 15/31 (min 0.01), i.e. pre-gate geometry where
"target hit" pays almost nothing. No stop-outs yet; 15-day expiry
of the Dec 3 batch lands ~Dec 24. CN: 17 rows, all SELL (2
shadow-only), 0 closed, entry RR median 1.44, none <1.

Shelf sell-zone loosening (sim SELLs US 1→4, CN 1→3) has no closed
post-change trades yet (first live CN 2026-12-11, US 2026-12-12).
Watch: first stop-outs, shadow-vs-shelf R gap, closed count. No RR
gate change is evidence-supported until ≥15 closed post-shelf flags;
raising the gate now would be tuning on 6 tiny-R wins.

## 5. AI opinion vs rules

Nothing matured. First opinions 2026-12-11 (US 41 incl. SPY/QQQ,
as_of 12-10; CN 15 incl. indices, as_of 12-11). 5-trading-day
scoring matures ~2026-12-17 (US) / ~12-18 (CN); 20-day ~early
January. Any opinion-vs-rules comparison before then would be fake.

## 6. Recommendations, ranked

### Act now (conclusive bucket or 388-date backtest)

1. **Neutralize the bearish weekly vote when weekly RSI < 40**
   (bias label unchanged; weekly vote contribution 0 instead of −3).
   Evidence: dir acc 51.0→52.8% at 4w pooled, 54.3→56.0% watchlist;
   affected weeks mean +3.23% fwd. Exact change: in `overall_call`,
   weekly Bearish + weekly RSI<40 contributes 0. Risk: full-call
   interaction untested; ledger window (5d horizon, falling regime)
   still showed Down+RSI<40 at 65.5% abs, so live Down accuracy may
   dip in selloffs. Falsified if: shadow-scored pre-change calls
   beat post-change calls over the next ≥10 edition dates. Safer
   variant if John prefers smaller step: RSI<35 (dir 51.9/55.1).
   Contrarian flip to Bullish is NOT recommended — bigger vote swing
   (+6) on bias-alone evidence.
2. **Relabel Sideways as conflict/no-edge in display and headline
   accuracy** (ledger unchanged). Evidence: conclusive 36.0/44.0,
   conflict composition, no sim improves it. Risk: none to scoring.
   Falsified if Sideways accuracy recovers ≥55% over next 10 dates.
3. **Monthly-trend conviction annotation on Down calls**: Down in
   monthly-up (51.9/55.6, n=54) vs monthly-down/mixed (~85–89,
   n=60), both conclusive. Display-only downgrade note; no vote
   change yet. Falsified if the gap closes over next 10 dates.

### Wait for more dates (suggestive/thin)

4. CN-specific parameters or CN fade: 2 dates cannot support either.
   Revisit at ≥5 scored CN dates.
5. CMF quiet-accumulation promotion, momentum-icon weighting,
   alignment-counter weighting, fund-lean weighting: thin or
   confounded or non-monotone. Ledger labels now exist; slice again
   when Dec 4–10 editions mature.
6. SELL RR gate change: wait for ≥15 closed post-shelf flags.
7. Estimate-revision / value / score-tier / area / flag-presence
   slices: zero scored rows today; first reads when Dec 10 edition
   matures (~Dec 17).

### Drop (dead on current evidence)

8. Longer weekly parameters (parent study: no gain), call_cutoff
   changes (sims equal/worse), structure-gated Sideways (noise),
   symmetric bullish RSI fade (no effect), BOS/CHoCH or Fib vote
   promotion (CHoCH coin-flip study; Fib/BOS labels unscored),
   widening the Sideways scoring band (self-grading).

## Limits

One falling regime; clustered dates (effective n ≪ row n);
survivorship in backtest frame; fade tested on weekly bias alone,
not full call; context-label slices impossible until labels mature;
CN scored set is 30 rows over 2 dates with partial 12-02 coverage.
