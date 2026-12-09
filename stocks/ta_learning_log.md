# TA Learning Log

How the watchlist TA system learns — a bounded, auditable loop:

1. **Snapshots.** Every call appended to `ta_calls.jsonl` carries the signal
   snapshot behind it (per-timeframe biases and scores, RSI per timeframe,
   MACD histogram sign, %B, volume ratio, whether fundamentals confirmed or
   conflicted, and the config in force). No snapshot, no post-mortem.
2. **Scoring.** Calls mature after 5 trading days, judged against each
   call's own ATR-scaled band (`score_band_pct` = max(1.0%, 0.5 × the
   daily ATR% at call time)): Up is correct if the 5-day move is > band,
   Down if < −band, Sideways if within ±band. Rows predating the field
   fall back to a flat 1%.
3. **Weekly review.** `ta_review.py` runs each Saturday as part of the
   daily TA run. It buckets all matured calls by signal features (with /
   against the weekly trend, all-three-aligned, 4H-driven, daily RSI zone,
   %B extremes, fundamentals confirm vs conflict) and computes win rates.
4. **Bounded adjustments.** Only four parameters in `ta_config.json`
   are learnable — `weights.weekly`, `rsi_strong`, `rsi_weak` and
   `pct_b_threshold` — and one of them may change ONLY when the
   supporting bucket has ≥15 matured calls AND its win rate differs from
   the overall win rate by ≥25 points. Each change is one small step
   (weight ±1, RSI cutoff ±3, %B ±0.05), parameters stay within fixed
   bounds, and at most 2 changes are made per review. Ambiguous evidence
   means no change. Nothing is ever adjusted on a single miss.
5. **Audit.** Every review appends an entry below — the bucket evidence
   and either the exact change made or the deliberate no-change decision.
   When a parameter changes, the Saturday daily update quotes the change
   and its evidence in one line.

## Review — 2026-11-28
No matured calls yet — nothing to learn from.
Decision: no change — no bucket met the evidence bar (≥15 matured calls and ≥25 points from the overall win rate), or evidence was ambiguous.
