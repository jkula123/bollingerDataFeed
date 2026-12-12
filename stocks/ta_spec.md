# Watchlist TA — rules spec

**Single source of truth for the Watchlist technical-analysis system**
(John, 2026-11-29): the TA counterpart to `popup_card1_spec.md`. When an
engine rule, a config parameter, or a TA display rule changes, update this
spec in the same pass, alongside the code — never let the spec drift from
`ta_watchlist.py`. Where this spec and the code disagree, **the code wins**
and the spec is the bug.

Scope: the daily TA over the dashboard Watchlist — engine
`ta_watchlist.py`, parameters `ta_config.json` (mirrored by `DEFAULT_CONFIG`
in the engine), chat renderer `ta_chat_card.py`, learning loop
`ta_review.py` + `ta_learning_log.md`. Rule values below name their config
key; numbers in parentheses are the values in force at the time of writing
and are read from config at runtime, not hard-coded here.

## 1. Purpose, universe, data inputs

- Purpose: a daily directional read — Up / Down / Sideways — for the next
  few days to a week on every Watchlist name, from trend/momentum
  alignment across weekly, daily and 4H timeframes. Calls are a bias
  read, never a guarantee, and never a per-stock buy/sell verdict (see
  §20).
- Universe: the tickers in `watchlist_tab.json`'s `tickers` list, plus
  its `ta_only` list (SPY, QQQ). `ta_only` members join the TA universe
  only: no dashboard Watchlist row, no fundamentals card, no buy-score
  row, no news judging. Their per-stock records carry `"index": true`
  in both `ta_latest.json` and the feed projection, so renderers group
  them apart (§18).
- A ticker with too little history is `no_data`, never an error: bars
  exist but no timeframe reaches the 30-bar minimum (ANT, listed
  2026-11-19, is the standing example), or Yahoo returns nothing.
  `no_data` names are reported as "no data" and skipped by every layer.
- Data per ticker (`fetch_frames`, all closed bars only — the latest
  bar of each frame is the last completed one):
  - daily: 2 years of 1d bars;
  - weekly: 5 years of 1wk bars;
  - short timeframe: 60 days of 1h bars resampled (origin anchored at
    09:30 of the first day); discarded when fewer than 15 resampled
    bars result. The resample is **4h for all tickers except China
    A-shares (.SS / .SZ), which use 2h** — the A-share day is two
    2-hour sessions, so a 2H bar is exactly one session (John,
    2026-11-30). The timeframe's internal dict key stays `"4h"`
    whatever its bar size, so every rule that keys off the short
    timeframe (KDJ exclusion, candle/pattern exclusion, vote weight
    ×1, SMA200 exclusion) follows it automatically. Each record
    carries `tf_short` — `"2H"` for CN tickers, `"4H"` otherwise —
    and every surface that names the timeframe (bias lines, rationale,
    turnaround sign text, diff strings, report, chat card) takes the
    label from that field, never hard-coded.
    > **Correction (found 2026-12-03, hand-verified):** the "one
    > session" wording above is inaccurate against Yahoo's 1h grid.
    > Yahoo serves A-share 1h bars at 09:30 / 10:30 / 11:30 (0-vol
    > stub) / 12:30 / 13:30 / 14:30 (0-vol stub), so a fixed 2h grid
    > from origin 09:30 yields **three** bars per day: [09:30–11:30)
    > the morning session, [11:30–13:30) the first afternoon hour
    > (+ lunch stub), [13:30–15:30) the second afternoon hour
    > (+ close stub). The afternoon session is split across two
    > "2H" bins. The engine's resample was verified bar-for-bar
    > against an independent resample (script
    > `ta_verify_cn_002049.py`) — this is the standing rule in
    > production since 2026-11-30, not a bug in the resample code.
    > A session-aligned resample (one bar per session) would be a
    > redesign and needs John's call; until then the "2H" label
    > means "2-hour grid bars", not "one session".
  - short interest from `info`: `short_pct` = short % of float,
    `days_to_cover` = short ratio.
- A timeframe participates only when its frame has ≥ 30 bars. Price and
  `as_of` come from the daily frame's last bar (weekly frame as
  fallback). Edition `as_of` = the latest per-stock `as_of`.
- Benchmarks: SPY and QQQ daily bars (2y) are fetched once per run for
  the market regime (§5) and the RS leg (§3).

## 2. Indicators per timeframe

Computed by `tf_indicators` on every participating timeframe:

- EMA20, EMA50; EMA50 slope = latest EMA50 vs 5 bars earlier
  (up / down / flat).
- SMA200 — weekly and daily only (`with_sma200`); the short TF never
  computes it.
- Wilder RSI(14), plus the previous bar's RSI and the last 3 RSI values
  (the turnaround RSI-recovery sign needs the path).
- MACD(12,26,9): histogram, previous histogram, line-above-signal flag.
- Bollinger %B: (close − lower) / (upper − lower) on a 20-bar, 2σ band;
  plus the previous bar's %B.
- ATR(14) Wilder, and ATR% = ATR / close × 100. Each timeframe also
  carries its ATR%'s rank within its own past year of bars
  (`atr_pct_rank_1y`, needs ≥ 60 bars); only the daily rank is consumed
  (highlight rule 7, §14).
- Volume ratio: latest volume ÷ the mean of the prior 20 bars' volume.
- Swing support/resistance (tactical only since 2026-12-11, §39):
  the 20-bar low / high **excluding** the last bar. Record
  `support`/`resistance` are shelf levels (§39); the timeframe
  swing levels feed `sell_trigger` construction and the
  `*_tactical` shadow fields only (`sell_zone` is the shelf
  resistance band, §6).
- KDJ(`kdj_period` = 9): RSV over 9 bars; K = ⅔·K_prev + ⅓·RSV;
  D = ⅔·D_prev + ⅓·K; J = 3K − 2D; K/D seeded at 50 and held at the
  seed until the first full RSV window exists. Computed and stored on
  all three timeframes; **scored on weekly + daily only** (§3). The
  snapshot also carries `kdj_cross_up_recent`: a K-cross-above-D on the
  latest bar or the one before it, past the seed window (turnaround
  sign 1, §9).
- Price-action fields (§10): swing structure on all timeframes;
  candlestick, chart pattern, gap, FVG and RSI divergence on weekly +
  daily only — the short-TF fields stay null by construction.

## 3. Per-timeframe bias — `timeframe_bias`

One transparent rule set turns a timeframe's indicators into a score;
score ≥ +`bias_cutoff` (2.0) = Bullish, ≤ −`bias_cutoff` = Bearish,
else Neutral. Legs:

**Trend stack (all timeframes, ±1 each):**
- price vs EMA50: above +1, below −1;
- EMA20 vs EMA50: above +1, below −1;
- EMA50 slope: up +1, down −1, flat 0.

**Momentum:**
- RSI zones: ≥ `rsi_strong` (60) +1; ≥ `rsi_mild` (50) +0.5;
  ≥ `rsi_weak` (40) −0.5; below −1. The full +1 is paid at any level
  ≥ 60 — RSI 95 earns the same as RSI 61 (audit item 1, deferred, §20).
- MACD histogram: sign +1 / −1; rising vs previous bar +0.5, falling
  −0.5.
- KDJ — **weekly + daily only** (the short-TF score never includes KDJ
  and short-TF notes never cite it): K > D +`kdj_points` (0.5), K < D
  −`kdj_points`; J ≥ `j_high` (100) −0.5 (overbought), J ≤ `j_low` (0)
  +0.5 (oversold). The J legs are a fixed ±0.5 in code, not config.

**Band:** %B ≥ `pct_b_threshold` (0.5) +0.5, below it −0.5. %B is
never volume-gated.

**Price action** (§10): swing structure ±`pa_structure_points` (1.0) on
all timeframes; candlestick ±`pa_candle_points` (0.5), fresh
chart-pattern break ±`pa_chart_points` (0.5), held gap
±`pa_gap_points` (0.5) — weekly + daily only, and the candle / break /
gap legs score **only** when that timeframe's volume ratio ≥
`pa_candle_vol_min` (1.2); below the gate they are display-only and
the note says "on light volume — not scored". Filled gaps score 0.
FVGs never score.

**Daily-only legs** (weekly and the short TF never receive them):
- SMA200 anchor: price above the daily SMA200 +`sma200_points` (0.5),
  below −`sma200_points`; no SMA200 (short history) scores 0.
- Relative strength: `rs20` = the stock's 20-trading-day return minus
  SPY's, in percent. `rs20` ≥ +`rs_threshold_pct` (8) +`rs_points`
  (0.5); ≤ −`rs_threshold_pct` −`rs_points`.
- Volume confirmation: when the daily volume ratio ≥
  `vol_confirm_threshold` (1.5), the bar's own close direction is
  confirmed: +`vol_confirm_points` (0.5) for an up close,
  −`vol_confirm_points` for a down close. Below the threshold, no
  effect.

The bias also returns human-readable notes naming the decisive legs;
renderers and the report quote them.

## 4. Overall call — `overall_call`

- Weighted vote over the timeframe bias labels (Bullish +1, Bearish
  −1, Neutral 0) with `weights`: weekly ×3, daily ×2, short TF ×1.
- Vote ≥ +`call_cutoff` (2.0) = Up; ≤ −`call_cutoff` = Down; else
  Sideways. The returned vote is the raw weighted sum.
- **Bearish weekly fade (John, 2026-12-11 calibration):** weekly
  bias Bearish AND weekly RSI < `bearish_fade_rsi` (35) → the weekly
  vote contributes 0 (neutralized); the Bearish bias label still
  displays, with a faded note ("Bearish faded (weekly RSI n < 35,
  vote neutralized)") on report/chat card/popup biases line. Record
  carries `bearish_fade` + `shadow_call` (unfaded call, only when
  faded); ledger rows snapshot both so calibration can judge
  pre/post. US+CN both (shared engine; CN evidence thin, rule
  symmetric). Evidence: bearish+oversold weeks mean-revert
  (ta_calibration_2026-12-11.md); RSI<35 chosen over <40 as the
  smaller step.
- **Sideways display label (John, 2026-12-11):** internal call value
  stays `Sideways` in data/ledger/scoring for continuity; every
  display surface (popup, card-back, chat card, report, daily
  message, major-changes text, opinion packet) shows **Conflict**
  (CN: Conflict 冲突) — calibration showed Sideways is timeframe
  conflict, not neutrality (36% accurate).
- Missing-timeframe renormalization: when a timeframe is absent (e.g.
  no weekly history for a recent listing), the cutoff scales by
  available weight ÷ total weight — a daily+short-TF-only name faces
  `call_cutoff` × 3/6 = 1.0. Per-timeframe bias labels are unaffected.

## 5. Annotation-only context layers

These layers NEVER change a bias score or the call.

**Fundamentals verdict** (`fund_assessment`, from the stock's dashboard
Watchlist row; `ta_only` names and names without a row get None):
- Positive items: 💎 undervalued; 🎯 opportunity flag; insider net
  buying > $5M (3mo); 13F net buying > $100M; price ≥ 20% below fair
  value (`fv_pct` ≤ −20); P/E highlight green; ✂️ buyback.
- Negative items: 🪤 TRAP flag; ⚠️ high debt; insider net selling
  > $25M; 13F net selling > $100M; 💸 burning cash; 💧 diluting;
  price ≥ 30% above fair value (`fv_pct` ≥ +30); P/E highlight red.
- net = positives − negatives. Lean: Up call — net ≥ +1 `confirm`,
  ≤ −1 `conflict`, else `mixed`; Down call mirrors; Sideways —
  net ≥ +2 `lean positive`, ≤ −2 `lean negative`, else `mixed`.
- Sharp conflict: an Up call on a TRAP or burning-cash name; or a Down
  call on an opportunity-flag name that also has undervalued or
  insider buying > $5M. Sets `sharp_conflict` + `conflict_reason`,
  appends a "⚠ FUNDAMENTALS CONFLICT" line to the rationale, and
  drives highlight rule 9 (§14).
- The note shows at most the first 3 positives + first 3 negatives.
- Display coloring (popup + chat card; the verdict WORD only, the rest
  of the line is untouched): `confirm` → green pill (#dcfce7 / #166534);
  `conflict` → soft-yellow highlight (#fdf0a6); sharp conflict → red
  pill (#fee2e2 / #991b1b), taking precedence over the lean word;
  `mixed`, `lean positive`, `lean negative` → plain.

**Market regime** (`market_regime`): SPY and QQQ daily trend state from
the two EMA50 legs — price vs EMA50 (±1) and EMA50 slope (±1 / 0 flat):
legs sum ≥ +2 = Up, ≤ −2 = Down, else Mixed; needs ≥ 60 daily bars.
Shown in the report header, at the top of the TA popup, and as line 1b
of the cron message.
- `regime_conflict` per stock: true when the call runs against a
  UNANIMOUS regime — Up with SPY and QQQ both Down, or Down with both
  Up. A Mixed or missing regime never flags. Rendered as an annotation
  line in the popup/chat card and as "⚠ vs regime" in the report and
  the cron's per-stock lines.

**Earnings proximity**: the next earnings date on/after `as_of`
(yfinance `get_earnings_dates`, cached per ticker per day in
`earnings_cache.json`) within `earnings_window_days` (7) calendar days
sets `earnings_next` / `earnings_in_days`. Display: a chip
"📅 Earnings <Wed Dec 2>" in the popup/chat strip and the report/cron
per-stock lines. In addition, the `earn_suffix` string
(" · 📅 earnings <Wed Dec 2> (in Nd)") is stamped onto the stock's
buy/sell-area, squeeze and turnaround tag objects so every surface
appends the identical caveat to the tag line.

## 6. Sell levels — `sell_levels`

- `sell_zone` = the shelf resistance band itself (John,
  2026-12-11, aligned to §39 later the same day — it was the last
  old-style level, anchored to fractal weekly swing highs + the
  20-week resistance, R → R + 0.5 × weekly ATR; daily-based before
  2026-11-28): zone low/high = the `sr` resistance Level lo/hi,
  whatever its kind (shelf / range upper bound / gap zone /
  big-move origin / band / ATH / monthly; band and ATH levels are
  zero-width, lo == hi == center). Price can sit inside the band
  (range top — CELH 32.37–36.33 at $34.83), so `hl.in_sell_zone`
  (price ≥ zone low) now fires where the old construction (zone
  low always above price) never did. When there is no shelf
  resistance (price above every shelf / ATH territory, or `sr`
  unusable), the extension fallback stands: zone = price + 1 ×
  weekly ATR → price + 1.5 × weekly ATR, flagged `extension: true`;
  no weekly ATR either → zone null. Calibration: pre/post split at
  2026-12-11 like §39 — sell-area membership, BUY reward (zone low)
  and SELL stop (zone high) all move with the band; past editions
  and ledger rows keep their recorded zones.
- `sell_trigger` (daily, unchanged by either switch): the nearest daily
  swing support below price (fractal swing lows plus the daily 20-bar
  support, taking the highest below price); fallback = price − 1 ×
  daily ATR. A daily close below it invalidates the setup.
- Trigger danger (`hl.trigger_danger`): price within
  `trigger_danger_atr_mult` (0.5) × daily ATR **above** the trigger —
  (price − trigger) ≤ 0.5 × daily ATR; already below the trigger
  counts. Without a daily ATR, only an actual breach (price ≤ trigger)
  counts. (Replaced a hard-coded 2% band 2026-11-29; the chat-card
  tooltip and the major-changes string were reworded to "within half
  an ATR" / "within 0.5x ATR" the same day.)
  **Hysteresis (John, 2026-12-05):** the stored flag is the
  *effective* state — entry is immediate at the 0.5× band, but once
  on, the state persists until price clears
  `trigger_danger_off_mult` (0.75) × daily ATR above the trigger
  (`apply_trigger_hysteresis`, run against the previous edition
  before the trader flag and the major-changes diff; the no-ATR
  fallback keeps the raw breach rule). The dead band stops the
  sell-row tint, the §22 SELL path and the entry/exit change
  events flickering when price hovers at the band edge.
  `hl.trigger_danger_raw` keeps the un-hysteresised state.

**Squeeze coil line (John, 2026-12-05).** When a TA name is a
member of the weekly squeeze scan, its record carries
`squeeze_coil {coil_low, coil_high, weeks}` (attached by
`attach_squeeze_coils` from the scan's dashboard dump — US or
CN file by edition; membership is the scan's and refreshes on
its Saturday cadence, so the line can lag a membership change
by one TA run). One muted lifecycle-style line under the
levels grid on popup + chat card ("Squeeze coil $47.31–$55.40
· 15w in squeeze"; CN surfaces bilingual per §28) and a
"- Squeeze coil: …" line in the report. Annotation only — the
coil is context (its low usually coincides with TA support);
it feeds no score, flag or warning.

**Level strength (John, 2026-12-11; repointed same day).**
Annotation only; `level_strength {support, resistance}` reads
shelf evidence (§39): label from shelf score (≥10 strong,
≥7.5 medium, else weak — every chosen level already cleared
the decently-strong bar) plus kind/monthly/touches/weeks-in/
tests/last-touch/dist/evidence. Friday-opinion packet input
(§34); no dashboard surface of its own. The original
daily-swing episode/confluence machinery retired with the S/R
redefinition.

## 7. Warnings

All warnings are annotation-only. Every entry carries a `kind`; the
combined list is ordered downside first (risk-sorted), then top,
regime, divergence (ticker order within the last three groups).

**Downside** (`kind: "downside"`) — fires on a Down call. Risk score:
- +2 weekly timeframe Bearish;
- +3 all three timeframes Bearish (aligned down);
- +2 price below shelf support (support broken, §39) — the
  firing condition and the score use the shelf support;
- +1 daily EMA50 slope down (EMA50 rolling over);
- +1 weekly RSI crossing down through 50 (previous ≥ 50 > latest);
- fundamentals boost (tie-break only — it never creates a warning):
  🪤 TRAP +2, ⚠️ high debt +1, insider net selling +1, 💸 burning
  cash +1.
Sorted by (−risk_score, vote). The warning's confirm level is the
stock's **exit trigger** (`sell_trigger`), not shelf support —
one invalidation level everywhere (audit item 2 fix, 2026-11-29);
it is carried as data (`confirm_level`).
**Display cleanup (John, 2026-12-03):** the displayed `why` text
no longer repeats what the block already states — the +3 aligned
leg still scores but its phrase ("all three timeframes aligned
down") is not printed (the biases line states the alignment), and
the old `confirm_note` sentence ("A close below $X (the exit
trigger) confirms further downside" / "Already below $X …") is
not carried at all (the levels grid shows the exit level). Every
other why part prints as before; risk scores, warning presence
and ranking are unchanged.

**RSI divergence** (`kind: "divergence"`) — a bearish divergence
(§10) on the weekly or daily that is still **unspent**; fires
regardless of the call. Spent gate: the signal is live only while
price remains within the gate fraction of its pivot —
`_div_spent_frac` = min(max(`pa_div_spent_atr_mult` (3.0) × that
timeframe's own ATR%, `pa_div_spent_floor_pct` (5.0)),
`pa_div_spent_cap_pct` (25.0)) ÷ 100. Bearish: live while
price ≥ pivot_high × (1 − frac); once price has fallen further, the
warned-about move has already happened and the warning retires.
(The cap exists because an uncapped ATR gate on a volatile weekly
chart — NVDA weekly ATR% 14.3% → a 42.8% gate — revived divergences
that were plainly spent.)

**Top warning** (`kind: "top"`) — call Up or Sideways AND ≥ 2 of:
- extension: (price − daily EMA50) / daily ATR ≥
  `pa_top_extension_atr` (2.5);
- overbought cluster: RSI ≥ 70 on weekly or daily AND KDJ J ≥
  `j_high` (100) on weekly or daily;
- volume climax: daily volume ratio ≥ 2.0 with a down close
  (close < open).

**Regime warning** (`kind: "regime"`) — call Up or Sideways AND the
weekly MACD histogram flipped positive → negative on the latest
completed weekly bar. Distinct from the `regime_conflict` flag (§5):
this one is the stock's own weekly MACD, not the index regime.

**Warning grouping (John, 2026-12-10, display only).** Warning
reasons render grouped by family (`warning_grouping.py`): Trend
down / Structure down / Momentum down / Overbought / Extension /
Volume / Fundamental risk / Momentum divergence / Regime / Options,
one grouped line per family with the original detail verbatim
(e.g. "Trend down · weekly bearish; daily EMA50 rolling over",
"Fundamental risk · 🪤 TRAP flag; ⚠️ high debt"). Earnings/event
and unknown reasons stay standalone exception lines — no reason is
ever dropped. `build_highlights` stamps `grouped_lines` /
`grouped_why` on every warning (feed contract for the dashboard
popup; fallback grouping from `why` for older stored editions);
report, chat message and chat card render the grouped form, CN
family labels bilingual via `ta_i18n_cn`. Identical grouped lines
are rendered once even when a card-TA record carries the same
warning in both `warning` and `warnings`. Detection, risk scores,
ranking, votes, calls, flags and the ledger are unchanged.

## 8. Squeeze-up — `build_highlights`

Membership: overall call Up AND at least one of —
- (a) high short interest: short % of float ≥ 10% AND days-to-cover
  ≥ 3 (the dashboard's 🔥 SQUEEZE definition);
- (b) Bollinger bandwidth in its lowest quartile of the past year
  (`bw_pct_rank_1y` ≤ 25) with daily MACD histogram or RSI turning up;
- (c) volume-backed breakout: price above the nearest daily swing
  resistance on a daily volume ratio ≥ 1.5.

Fundamentals rank the list (never create membership): opportunity
flag +2, undervalued +1, insider buying +1, 13F buying +1; sorted by
descending rank. `trigger_note` names the resistance push-through.

Call-wall note (annotation only; membership unchanged): when the
stock's call wall (§12) is `near` or `very_near`, the squeeze entry
gains `wall_note` — " · call wall $X within reach (N% away)" with the
whole-percent distance — rendered in the report, the popup squeeze
line and the chat card.

## 9. Turnaround watch — `build_turnarounds`

Annotation only; the call never changes.

- Eligibility: weekly bias Bearish or Neutral AND overall call not Up.
- Needs ≥ 2 of 6 bottoming signs:
  1. KDJ washed out and turning: J < 0 on weekly or daily, AND a fresh
     K-cross-above-D on the daily or short TF within the last 2 bars
     (`kdj_cross_up_recent`);
  2. MACD histogram flip up (negative → positive) on the daily or short TF
     on the latest bar;
  3. RSI recovering: the last 3 RSI values strictly rising with the
     minimum < 35 — weekly or daily only;
  4. %B re-entry: previous bar %B < 0 and latest ≥ 0 — daily or short TF
     only;
  5. Lower-timeframe lead: short-TF bias Bullish while daily bias Bearish;
  6. Bullish RSI divergence on the weekly or daily, still unspent
     (price within the §7 spent gate above the pivot low).
- Fundamentals grading (annotation only, from the dashboard row):
  quality = 🎯 opportunity flag OR 💎 undervalued OR `fv_pct` ≤ −25%;
  bounce_risk = 🪤 TRAP flag OR ⚠️ high debt (a bounce-risk name can
  carry the 🪤 TRAP display in the report/cron).
- List order: most signs first, quality before non-quality, then
  ticker.

**Confirmation layer** (`_turnaround_confirmation` /
`apply_turnaround_confirmations`, wired after the major-changes
injection): a watch name is **confirmed** when —
- it was on the watch in the previous edition (so `days` ≥ 2), AND
- ≥ 1 progression marker vs the previous edition: sign count up
  ("signs 1→2"), daily bias rank up ("daily bias Bearish→Neutral"),
  or call rank up ("call Down→Sideways") — multiple markers join
  with ", " into `confirm_note`, AND
- the latest close is NOT below the previous edition's recorded
  `support` (a new low blocks confirmation).
`days` = consecutive editions on the watch including the current one,
capped at 3 by the stored feed history. Display: " · ✓ confirmed ·
day N (note)" appended to the turnaround line in the report, popup,
chat card, and named in the cron's turnaround section. Single-ticker
mode computes the same fields against the stored editions
(`_lookup_turnaround_confirmation`); tickers absent from the stored
editions get day 1, never confirmed.

## 10. Price action

All price action is computed in `tf_indicators`. Fractal pivots use a
5-left / 5-right window with a unique-extremum rule.

**Swing structure (all timeframes).** From the last two pivot highs
and lows: HH/HL bullish, LH/LL bearish, anything else `mixed`. Scores
±`pa_structure_points` (1.0); `mixed` scores 0 and its label is hidden
in displays. `structure_flip` = the classification changed vs the
classification with the single most recent pivot dropped.

**Candlesticks (weekly + daily only, latest completed bar).** Bullish
/ bearish engulfing; hammer (lower wick ≥ 2× body, small upper wick,
preceded by a down-move: close below EMA20 or a negative 5-bar
return); shooting star (mirror). Scores ±`pa_candle_points` (0.5)
**only** when the pattern bar's own-timeframe volume ratio ≥
`pa_candle_vol_min` (1.2); below the gate the pattern is display-only
("· light vol" in the report's notes; since the 2026-12-03 cleanup
its chip is hidden in the popup / chat card strips — §14).

**Chart patterns (weekly + daily only).** Double bottom / top: two
adjacent pivot lows / highs within `pa_double_tol_pct` (2.0%), at
least `pa_double_min_bars` (5) bars apart, with an intervening
counter-pivot as the neckline. A **fresh break** = latest close
beyond the neckline by more than `pa_break_atr_mult` (0.25) × ATR.
Range break: latest close beyond shelf support / resistance (§39) by
the same margin. A fresh break scores ±`pa_chart_points` (0.5) only
under the same volume gate as candles (≥ `pa_candle_vol_min`);
otherwise display-only with "· light vol" (report notes only since
2026-12-03; the strip chip is hidden — §14). A completed double
pattern without the break is display-only ("· no break yet").

**Gaps (weekly + daily only, latest bar).** The bar opens beyond the
prior bar's range by ≥ `pa_gap_atr_mult` (0.5) × ATR. Held = the bar
never traded back into the prior range; filled = it re-entered
intraday. A held gap scores ±`pa_gap_points` (0.5) only under the
volume gate; filled gaps score 0.

**RSI divergence (weekly + daily only).** Bearish: the latest swing
high is at or above the prior swing high while RSI at the latest
pivot is ≥ `pa_div_rsi_min` (2.0) points **lower** than RSI at the
prior pivot. Bullish mirrors at the swing lows (equal-or-lower low,
RSI ≥ 2.0 points higher). The latest pivot must sit within the last
`pa_div_recent_bars` (10) bars. If both sides fire, the side whose
latest pivot is more recent wins. Divergence never scores; it feeds
the §7 warning (bearish) and turnaround sign 6 (bullish), both
through the spent gate.

**Fair Value Gaps (display-only, never scored).** ICT 3-bar imbalance
zones on weekly + daily, lookback `pa_fvg_lookback` (60) bars on
daily and `pa_fvg_lookback_weekly` (156) on weekly (weekly extended
2026-12-05 — GOOG's virgin Sep-2025 zone at $215.34–$233.38 sat just
outside the 60-bar window). A zone
counts only if it passes the significance filter: width ≥
`pa_fvg_min_width_atr` (0.5) × ATR **and** the middle (displacement)
bar's true range ≥ `pa_fvg_displacement_atr` (1.0) × ATR. A later bar
crossing the far edge fills the zone; entering without crossing is
partial mitigation (tracked as `filled_pct`). The engine keeps the
nearest unfilled/partial bullish zone at-or-below price and the
nearest bearish zone at-or-above price, plus `below_virgin` /
`above_virgin`: the nearest never-touched (0% filled) zone on each
side when it is not already the stored nearest (report prints it as
an extra "· virgin, unfilled" bit; buy-area Path A still reads only
the nearest `below`). `fvg_near` (highlight data):
price inside a zone or within `pa_fvg_near_atr_mult` (0.5) × ATR of
an edge. **Display status: FVG zones render in the markdown report
only — never in the popup or the chat card** (lines removed 2026-11-28;
the engine still computes them and buy-area Path A still uses them).
This is the ICT Fair Value Gap, not FAST Graphs fair value.

**Break of structure (BOS/CHoCH, John, 2026-12-11 — annotation +
ledger label ONLY, never scored; no vote, gate or flag reads it;
promotion needs calibration evidence + John's decision, same
pattern as monthly trend §23 / CMF §25).** Weekly + daily
(`_bos` in `tf_indicators`; short-TF field null). A break is the
FIRST completed close beyond a fractal swing pivot level (5/5,
unique extremum) after that pivot confirmed: pivot at bar p
confirms at bar p+5, so the breaking bar must be strictly later
(i > p+5) — a pivot the breaking bar helped confirm never counts
(no lookahead). Each level breaks at most once; the most recent
event per timeframe is kept within the lookback
(`pa_bos_lookback_daily` 60 bars, `pa_bos_lookback_weekly` 52),
else null. Kind: `bos` when the break runs with the structure in
place before the break bar (bullish out of HH/HL, bearish out of
LH/LL — structure from pivots confirmed strictly before the
break bar), `choch` when against it (bullish out of LH/LL,
bearish out of HH/HL), plain `break` when prior structure is
mixed/undeterminable. Record `bos {weekly, daily}` (also
`hl.bos` per timeframe, feed + card projections, null on stubs):
`{dir, kind, level, bars_ago, close, volume_confirmed,
dist_pct, fresh}` — volume_confirmed = break-bar volume ratio
vs prior 20 bars ≥ `pa_candle_vol_min` (1.2×, the candle gate);
dist_pct = % the breaking close landed beyond the level
(positive); fresh = bars_ago ≤ `pa_bos_fresh_bars` (5). Ledger:
fresh events snapshot `bos_weekly`/`bos_daily` ("<kind>_<dir>")
+ `bos_*_bars_ago` on ta_calls rows, else null — NO backfill,
labels start with the first edition after wiring (CN 2026-12-11,
US 2026-12-12). Opinion packet: `price_action.{weekly,daily}.bos`
(§34). Display, fresh only: one line in the popup Why/Watch
list ("Daily BOS up through $34.20 · 2 bars ago"; CHoCH reads
"structure change", mixed "structure break"; CN bilingual),
same line as a chat-card chip, and a bit on the report's
price-action line (`bos_text`).

**S/R proximity** (`sr_near`): support / resistance is "near" when
price is within `sr_near_atr_mult` (0.5) × daily ATR of the shelf
support / resistance (§39; daily swing level before 2026-12-11). Near levels render with the soft-yellow highlight in the
popup and chat card and bold in the report. (The generated rationale
prose separately uses fixed 1.02 / 0.98 factors for its "sitting on /
pressing" phrases — prose only, not the flag.)

## 11. Buy / sell area tags — `build_areas`

Annotation-only price-location tags; most stocks carry neither. A
stock may carry both.

**🟢 BUY AREA** — never on a name with the 🪤 TRAP flag:
- Path A (location + turn): (near shelf support per `sr_near` (§39)
  OR price at an unfilled bullish FVG-below zone — inside it or within
  `pa_fvg_near_atr_mult` × ATR of an edge) AND (turnaround present OR
  KDJ J oversold on weekly/daily OR RSI oversold on weekly/daily);
- Path B (quality turnaround): a turnaround with quality = true and
  bounce_risk = false.

**🔴 SELL AREA** — never for a squeeze-up stock:
- price inside the shelf sell zone (`hl.in_sell_zone`, §6), OR
- (at shelf resistance per `sr_near` (§39) OR within 3% below the
  sell-zone low) AND (weekly/daily KDJ J ≥ 90 OR weekly/daily
  RSI ≥ 70 OR a daily MACD histogram flip down). The MACD-flip leg
  is suppressed when weekly/daily KDJ or RSI is oversold (John,
  2026-12-09 — NVDA carried buy+sell at once: near support with
  J ~0 W/D, 1.1% below the zone low, flip after the drop; a flip
  at the lows is washout, not topping). The J ≥ 90 bar and
  the 3% zone-approach are literals in the code — they are NOT
  `j_high` and NOT `opt_wall_near_pct`, despite the similar values.

**Line tints** (popup + chat card levels grid): green when price is
INSIDE the shelf sell zone; red when price is in trigger danger
(§6); neither → the Sell area / Exit pair is de-emphasized (one font
step smaller, dimmed).

**Sell line text (cleanup, John 2026-12-03):** `sell_reasons`
carries ONLY the momentum reasons (KDJ stretched / RSI overbought
/ daily MACD flipped down, at most two joined with " + "). The
location clauses ("inside shelf sell zone", "at resistance",
"just below shelf sell zone") restated the levels grid's Sell
area cell and are gone. A location-only tag (inside the zone, no
momentum reason) still sets `area.sell` — the 🔴 header marker,
the trader flag and the diff state are unchanged — but
`sell_reasons` is empty, the stock stays out of the top-level
`sell_areas` list, and no surface renders a sell-area annotation
line for it; the grid cell carries it. Buy-area lines are
unchanged.

## 12. Options levels — `fetch_options_levels`

Display/annotation only — zero scoring impact. From yfinance chains
for **every expiry within the next `opt_window_days` days (30** —
changed 2026-12-05 from the nearest two expiries: with Mon/Wed/Fri
weeklies two expiries could span 2–4 days, so large positioning just
outside the window entered the count at full size when the window
rolled onto it — the META $680 case; when no expiry falls inside
the window the single nearest expiry is used), open interest
aggregated by strike (cached per ticker per day in
`options_cache.json`; entries carry `window_days` and a mismatched
entry is re-pulled):

- `put_wall` = the strike below price with the most put OI;
  `call_wall` = the strike above price with the most call OI.
- Each wall also carries `top_expiry` / `top_expiry_share` — the
  expiry holding the largest share of the strike's OI, the wall's
  shelf life — rendered as a " · exp Dec 18" suffix after the OI on
  the wall line (report, chat card, popup), with the share in the
  Options tooltip; and `opp_oi` — the opposite side's OI at the
  same strike inside the window — stored on the wall and carried
  into the wall ledger (below) for the break line's imbalance read.
- The live wall line always shows the other side's segment right
  after the exp suffix (`wall_ratio_segment`, John, 2026-12-05):
  "· (9.6× · calls (9,188))" — the opposite side's OI at the strike
  and the multiple between the two sides, shown at every value;
  the segment wears bold yellow font (bold in the report) only
  when the multiple reaches `wall_imbalance_min` (4.0×) in either
  direction — a massive imbalance. "· (no calls)" (bold yellow)
  when the other side is zero. The "% away" suffix likewise wears
  bold amber when the wall is very_near (≤ 0.5× daily ATR) — a
  rule that predates the imbalance segment. The conjunction
  (very_near AND ≥ 4×) needs no rule of its own (John asked,
  2026-12-05): both segments light together, which is the
  escalation — the wall's test moment reads at a glance. (The break line below keeps its
  worded tag — "one-sided (…)" / "outweighed (…)" — shown only
  when massive.)
- **Bad-pull guard** (John, 2026-12-09): Yahoo occasionally returns
  a chain with OI missing at the normal strikes (NVDA 2026-12-08:
  total OI 82,623 vs 5.64M prior edition; walls landed on $17 /
  $2,280 tail strikes). If today's total chain OI is below 25% of
  the median of the last 5 prior cached pulls (same window), a
  fresh pull retries once; still collapsed → `options` is null
  that day (no walls rather than garbage). The collapsed pull
  stays cached so same-day calls don't re-hammer Yahoo; the
  median baseline keeps a cached collapse from legitimizing the
  next one. US-only in practice (CN has no chain).
- `thin` when total chain OI < 5,000 (literal in code); rendered as a
  small muted "thin chain" note. No usable chain → `options` is null
  and no wall row renders (CN names land here — §19).
- `oi_share` = the wall's OI ÷ total chain OI; `oi_extreme` when
  share ≥ 0.05 (literal in code). An extreme strike renders bold +
  soft yellow — extreme OI is the wall highlight driver (confluence
  is NOT; see below).
- `dist_pct` = |strike − price| as a whole percent of price (rounded
  to nearest). `near` when `dist_pct` ≤ `opt_wall_near_pct` (3.0) →
  a " · N% away" suffix. `very_near` when |strike − price| ≤
  `sr_near_atr_mult` (0.5) × daily ATR → the suffix renders bold warm
  amber (#b45309).
- Confluence: a wall within 1% of the daily support / resistance /
  sell-zone low produces a `confluence` string. It appears in the
  options tooltip only — never as the highlight driver, never in a
  tag (feeding it into buy-area Path A is deferred item 8b, §20).
- **Max pain** is computed from the first expiry in the pull
  window (nearest expiry) and stored as `options.max_pain` with
  that expiry as `options.max_pain_expiry` (John, 2026-12-11;
  null whenever max pain is null — a value is never paired with
  the wrong expiry, and a failed first-expiry chain leaves both
  null). Display only: 🧲 price-bar magnet ("Max pain $X ·
  12/12") + Levels footer "🧲 Max pain $X · exp 12/12 · −1.0%
  from price" (MM/DD date, John 2026-12-11; date segments
  omitted when the feed predates the field). Never a vote/gate
  (§20).
- **Options-implied move** (John, 2026-12-11): the ATM straddle
  for the first pulled expiry at/after the earnings date when one
  is known, else the nearest pulled expiry — the market's expected
  swing into that expiry, as % of price. Computed from the same
  chain responses the walls already use (no new fetch): per expiry
  the call + put mid at the strike nearest price where both legs
  are priced ((bid+ask)/2, lastPrice fallback; a leg whose live
  spread is wider than 50% of its mid is not a price and that
  strike is skipped; ties break to the lower strike). Stored on
  the record as `options.implied_move` {pct, expiry, strike,
  straddle} and carried into the opinion packet (§34). Null
  honestly when there is no usable chain/straddle, when earnings
  is known but no pulled expiry reaches it (the straddle that
  prices the earnings swing is outside the 30-day pull window —
  the window itself is untouched), or when the cached straddles
  were computed at a price more than 2% from today's (same-day
  cache reuse at a moved price). Annotation + opinion-packet input
  only — never a vote, never a display element yet. Verified
  2026-12-11: ORCL Dec 18 straddle $15.35 → 15.86% (earnings
  Dec 14), NVDA Dec 11 straddle $4.61 → 3.67%, both matched by
  hand computation from the same chains. US-only in practice
  (CN has no chain).

## 13. Wall touches — `wall_level_touches`, `wall_ledger.json`

Historical OI-by-strike is unavailable from Yahoo, so past walls
cannot be reconstructed; two substitutes:

**Level touches (per wall, computed every run).** Over the last 63
daily bars (`WALL_LEVEL_BARS`, a code constant) **excluding the
latest bar**: a call-wall touch day = high ≥ strike; a put-wall touch
day = low ≤ strike. Fields: `level_touches`, `level_broke` (≥ 1
daily close beyond the strike in the window), `level_broke_days`,
`virgin` (`level_touches` == 0).

**Forward ledger** (`wall_ledger.json`, batch runs only —
`update_wall_ledger`, called after the major-changes diff, before
the edition is written). Records keyed ticker|side|strike:
{first_flagged, last_flagged, touches[], broke_date, status
open/broken/rolled}. Each run checks the PREVIOUS edition's still-open
walls against the new run's latest daily bar: a close beyond the
strike marks the record broken; a range touch appends the bar's date.
New touches store the bar's daily volume ratio in a `touch_vol` map;
breaks store `broke_vol_ratio`. A still-open wall whose strike is no
longer the wall in the new edition is marked rolled. New-edition walls
are seeded when absent and stamped with `wall_touches` / `wall_since`
from their open record. Single-ticker mode attaches the same fields
read-only and never updates the ledger. Records also carry the wall's
open interest: `oi` / `oi_share` are seeded at first flag and refreshed
while the strike stays the wall, and at a break `broke_oi` /
`broke_oi_share` are copied from the previous edition's wall — the OI
the wall carried when it broke (John, 2026-12-05; the 26 records
broken before this was stored were backfilled from the stored feed
editions and dated reports, 26/26 recovered). Records likewise carry
`opp_oi` (the opposite side's OI at the strike, seeded/refreshed with
`oi`); at a break `broke_opp_oi` is copied from the previous edition's
wall, falling back to the record's stored `opp_oi`.

**Recent wall breaks** (`options.wall_breaks`, John, 2026-12-05 —
"I need to know if it broke through recently and how many open
interest was on it", displayed directly below the put/call walls):
`recent_wall_breaks` attaches the newest broken record per side whose
`broke_date` is within 14 calendar days of the edition date,
excluding a strike that is the current same-side wall again (that
wall's own line already carries the closed-through wording). Entries:
{side, strike, broke_date, broke_oi, broke_opp_oi, broke_vol_ratio}.
Batch runs attach it in `update_wall_ledger`; single-ticker mode
attaches it read-only. Wording is `wall_break_text`, shared by the
report and the chat card and mirrored in the popup: "Put wall
$100.00 (12,504) broke through Fri Dec 4" — the wall's OI in
parentheses after the strike, mirroring the wall line (John,
2026-12-05) — plus "· on N.N× vol" when
the break's `broke_vol_ratio` ≥ `wall_break_vol_min`, plus a
**massive-imbalance tag** (John, 2026-12-05 — shown ONLY when one
side outweighs the other at the strike by `wall_imbalance_min`, 4.0×,
or more, always with the ratio and the other side's exact OI):
"· one-sided (5.3× · puts (2,383))" when the wall's own side
dominates, "· outweighed (5.2× · puts (48,210))" when the other
side does, "· one-sided (no puts)" when the other side is zero —
the other side's OI in parentheses after its name, mirroring the
wall line's strike (OI) format (John, 2026-12-05). Breaks recorded
before `opp_oi` existed carry no tag. Surfaces: report line
("- Wall break: …") directly under the Options line; chat card and
popup as a full-width line directly under the wall row of the levels
grid. US only in practice — CN records carry no options, so nothing
attaches or renders there. Emphasis rule (John, 2026-12-05;
restyled the same day in the tidiness pass below): the break
line renders in the unified muted lifecycle style (with the
expiry and Fib lines); only a massive-imbalance tag keeps the
bold yellow font, and only on the tag portion of the line.
Bold in the markdown report either way.

**Tidiness pass — popup + chat card presentation (John,
2026-12-05, mockup approved).** Five presentational rules on
the rendered surfaces (the markdown report is unchanged):
(1) wall cells are two-tier — tier 1 the strike + OI (the
extreme-OI pill unchanged), tier 2 a smaller muted line with
the exp suffix, imbalance segment, % away and touch callouts;
(2) one highlight per tier — "virgin level" keeps its bold
teal only when the imbalance segment is not lit; Fib tags on
level cells are plain muted text on the tier-2 line, and Fib
lines under the grid are muted like the other lifecycle
lines; (3) the ATR-extreme and band-break chips render as
plain muted text in the highlights strip — pills are reserved
for scored extremes; (4) the Monthly and CMF segments render
on their own quieter line under the biases line on popup and
chat card (the report keeps them appended to the bias line);
(5) break / expiry / Fib lines share the one muted lifecycle
style, grouped under the wall row in that order.

**Expired unbroken** (John, 2026-12-05 — "the level is off the
board now"): a wall record whose strike stops being the wall is
marked `expired` instead of `rolled` when ALL of these hold
(`_wall_expired`): its dominant expiry has passed (top_expiry
on/before the edition date); that expiry held ≥ 50% of the
strike's OI (the pile left with it); the wall carried a massive
imbalance (own OI ≥ `wall_imbalance_min` × the other side's, or
no other side); and the strike was actually tested while the
wall stood (`was_tested`, latched at refresh: a ledger-recorded
touch, a very-near flag, or a close within
`wall_expiry_tested_pct`, 1.0%). Records store `top_expiry` /
`top_expiry_share` from the refresh pass. `recent_wall_expiries`
attaches the newest expired record per side within
`wall_expiry_recent_days` (7) to `options.wall_expiries`,
excluding a strike that is the current same-side wall again (it
re-formed). Wording is `wall_expiry_text`: "Put wall $120.00
(87,801) expired unbroken Fri Dec 18 · (9.6× · calls (9,188))" —
the other-side segment in the wall line's format, "(no calls)"
when the other side was zero. Surfaces: report line ("- Wall
expired: …", NOT bolded) under the Options line after the break
lines; chat card and popup as a full-width line under the wall
row after the break lines, in plain muted text — a removal
notice, not an event. US only in practice (CN has no options).

**Display** (report and chat card share `wall_touch_segments`
wording; the popup mirrors it):
- "· virgin level" (teal) when virgin;
- else "· level touched N×" + " (closed through once)" when
  `level_broke_days` == 1, or a separate " · closed through before"
  segment when > 1;
- plus " · wall touched M× since <wall_since>" when the forward
  ledger count ≥ 1;
- **display cap**: the count N shows only when N ≤
  `wall_touch_display_cap` (5); above the cap the count is dropped
  and only "· closed through before" remains when the level has
  closed through (nothing when it hasn't). Virgin and forward-ledger
  segments are unaffected by the cap;
- when a recorded break's `broke_vol_ratio` ≥ `wall_break_vol_min`
  (1.5), the closed-through segment gains " (on N.N× vol)"; below
  1.5 the value appears only in the options tooltip.

## 14. Highlights layer — `build_hl`

Per-stock `hl` in `ta_latest.json` / the feed. Nine rules:

1. `rsi_extreme` per timeframe: RSI < 30 → "os", > 70 → "ob"
   (30/70 are literals in the code).
2. `j_extreme` per timeframe: J ≥ `j_high` → "ob", J ≤ `j_low` →
   "os". The short-TF entry is forced to None — KDJ is ignored on the short TF.
3. `aligned`: "up" / "down" when all three timeframe biases agree
   (all Bullish / all Bearish), else None. **A solid call pill = all
   three timeframes aligned; no pill = a weighted vote with at least
   one dissenting timeframe.**
4. `vol_tier` (daily): 2 when volume ratio ≥ 2.0, 1 when ≥
   `vol_confirm_threshold` (1.5), else 0.
5. `band_break` per timeframe: %B > 1 → "up", < 0 → "down".
6. Trigger proximity: `trigger_danger` per the §6 ATR rule, and
   `in_sell_zone` (price ≥ sell-zone low). `trigger_proximity_pct`
   is also carried.
7. `atr_extreme`: the daily ATR% rank within its own past year ≥ 90
   (its own top decile).
8. `macd_flip` per timeframe: the MACD histogram changed sign vs the
   previous bar.
9. `fund_conflict`: the fundamentals assessment is a sharp conflict
   (§5).

Plus per-timeframe price-action mirrors (structure_flip,
candle_pattern, chart_pattern, gap, divergence, fvg, fvg_near) and
two market-context fields: `rs20` and `earnings` ({date, in_days}
when flagged).

**Chips** (popup strip + chat card strip, same order): RSI extremes,
KDJ J extremes (weekly/daily), volume tier, ATR extreme, band breaks,
MACD flips, structure flips, candle / chart / gap chips (gap chips
keep the "· light vol" suffix when unscored), divergence chips, the RS chip
(only when |`rs20`| ≥ `rs_chip_pct` (15)) and the earnings chip.
Chip-suppression rules (cleanup round 2): a bearish divergence chip
is dropped for any timeframe a rendered divergence warning covers;
the weekly MACD-flip chip is dropped when a regime warning renders;
the standalone **short-TF MACD-flip chip is never rendered** (the short-TF flip
remains turnaround sign 2 only). In the markdown report, affected
lines are bolded with a leading ◆ instead of chips.
**Display cleanup (John, 2026-12-03), popup + chat card strips:**
(a) light-vol pattern chips are hidden entirely — a candlestick
with `scored` false, or a fresh chart-pattern break with `scored`
false, renders no chip (the engine data and the report's notes
are unchanged; gap chips are not pattern chips and keep their
suffix); (b) one chip per family — structure flips keep only the
highest timeframe (W > D > short TF), and candlesticks + chart
patterns form ONE pattern family with at most one chip, ranked by
timeframe (W > D), then recency (a pattern completing on the
latest bar — every candle, and a fresh chart break — beats an
older non-fresh chart pattern), then strip order (candles before
chart patterns); (c) the suppression rule extends to the sell-area
line: when it cites "KDJ stretched (J … W/D)" the KDJ
J-overbought chip on that timeframe is dropped, and when it cites
"RSI overbought (… W/D)" the RSI-overbought chip on that
timeframe is dropped. Suppression runs first; the family caps
pick among what remains.

## 15. Major-changes diff — `compute_major_changes`

Each edition is diffed against the previous stored edition (the
newest stored edition whose date ≠ run date); `changes_vs` records
that edition's `as_of`. Per-stock `changes` lists, in this fixed
order, ONLY these events:

1. call change;
2. weekly / daily / short-TF bias changes (the short TF is labeled from the record's `tf_short`);
3. alignment gained / lost;
4. warning KINDS added / cleared (by kind, in the order downside,
   divergence, top, regime — not by individual warning);
5. turnaround entry / exit;
6. 🟢 / 🔴 area tags gained / cleared;
7. squeeze-up membership gained / lost;
8. entering / leaving the shelf sell zone (§6);
9. entering / leaving trigger danger.

NOT diffed: price / RSI / level drift, chip churn, wall-OI drift,
fundamentals-note edits. The top-level `major_changes` list orders
call-changes first (alphabetical), then the rest alphabetical.
Stocks missing from either edition, or without a call on either
side, are skipped. Read-only annotation — zero call/bias impact.
Surfaces: report section, popup "🔁 What changed" + "Δ changed" pill,
chat card soft-yellow "🔁 Changed:" line, and the cron message's
first section. **Display filter (John, 2026-12-03):** the popup
and chat-card changed displays skip trader-flag set/cleared
entries — the trader chip beside the call pill already shows the
flag (a stock whose only change is a flag event shows no changed
line / marker at all). The engine still records the events; the
report section and the cron message are unfiltered. The trigger-danger change string reads "Now within
0.5x ATR of the exit trigger", matching the §6 ATR rule (fixed
2026-11-29; it previously read "within 2%", a leftover from the
pre-ATR band).

## 16. Outputs, state, scoring, learning

**Outputs of a batch run:**
- `ta_latest.json` — the full edition: run_date, as_of, accuracy,
  market_regime, warnings, squeeze_up, turnarounds, buy_areas,
  sell_areas, stocks (full per-stock records incl. `changes`,
  `regime_conflict`, turnaround confirmation fields), major_changes,
  changes_vs.
- `ta_feed.json` — rolling last **3** editions for the popup
  (`{"editions": [...]}`; a same-date edition replaces, never
  duplicates). Each edition carries a per-stock feed projection
  (price, call, biases, RSI per timeframe, MACD signs, support /
  resistance, sr_near, rs20, earnings fields, earn_suffix,
  regime_conflict, rationale, fundamentals_note, turnaround, area,
  sell_zone, sell_trigger, KDJ, structure, FVG, hl, options,
  vol_ratio, atr_pct, atr_pct_rank, `index`, `changes`). A no-data
  stock projects as a stub whose fundamentals_note explains the
  missing history. Pushed to the GitHub feed as
  `dashboard_data_ta.js` (global `__BOLLINGER_TA__`).
- `ta_reports/YYYY-MM-DD.md` — the markdown report (§18).
- `ta_calls.jsonl` — the prediction ledger (below).
- Side state: `wall_ledger.json` (§13), `options_cache.json` and
  `earnings_cache.json` (per-ticker per-day caches).

**Ledger.** One row per ok stock per run: date, as_of, ticker, price,
call, atr_pct, score_band_pct, scored flag, and a signal snapshot
(biases + bias scores, RSI / MACD-sign / %B / KDJ / structure /
candle per timeframe, rs20, daily volume ratio + close direction,
sell zone / trigger, fundamentals lean + sharp-conflict flag, and
the config values in force). Same-day re-runs refresh the
still-unmatured row in place (deduped by date+ticker); a scored row
is history and is never rewritten.

**Call scoring** (`score_matured_calls`, run inside every batch run):
a call matures at **5 trading days**, judged on the freshly fetched
daily bars (the bar on/just before the call's as_of, stepped 5
trading days forward). The band is **ATR-scaled per call**:
`score_band_pct` = max(`score_band_floor_pct` (1.0),
`score_band_atr_mult` (0.5) × the stock's daily ATR% at call time),
stored on the row. Up correct if the move > band; Down if < −band;
Sideways if within ±band. Legacy rows without the field fall back to
a flat 1%. Edition `accuracy` headline = the last 20 matured
DIRECTIONAL (Up/Down) calls, Conflict excluded (John, 2026-12-11);
Conflict count/accuracy ride separately in `accuracy.conflict` and
on the chat/report accuracy lines. Scoring itself is unchanged.
Plus
the clustered view (John, 2026-12-09): pooled total, distinct
edition-date count and per-date accuracy (`total_matured`,
`distinct_dates`, `by_date`). Pooled rows are NOT independent
observations — one edition date is ~40 tickers sharing one market
move (120 scored = 3 dates) — so calibration reads accuracy
clustered by date, and the chat/report lines carry the distinct-
date count.

**Learning loop** (`ta_review.py`, run by the Saturday cron run;
every review appended to `ta_learning_log.md`): matured calls are
bucketed by snapshot features (with/against weekly, aligned-all-3,
4H-driven, daily RSI zone, high-RSI-up, low-RSI-down, %B extreme,
fundamentals confirm/conflict). A bucket qualifies only with
≥ 15 matured calls (`MIN_BUCKET`) over ≥ 5 distinct edition dates
(`MIN_BUCKET_DATES`, clustered-evidence gate 2026-12-09 — pooled
rows from few dates cannot move a parameter) AND a win rate
≥ 25 points (`MIN_GAP`) from the overall win rate. Reviews log
per-date accuracy and per-bucket distinct-date counts. At most 2 adjustments per
review (`MAX_CHANGES`), one small step each, one per parameter, and
only these bucket → parameter mappings exist:
- `against_weekly` → `weights.weekly` (step 1, bounds 1–6);
- `high_rsi_up` → `rsi_strong` (step 3, bounds 55–70);
- `low_rsi_down` → `rsi_weak` (step 3, bounds 35–45);
- `pctb_extreme` → `pct_b_threshold` (step 0.05, bounds 0.30–0.70).
An underperforming bucket tightens its own signal; an outperforming
one loosens it. Ambiguous evidence = no change; never adjust on a
single miss. **No other parameter is learnable today** — the
volume-confirmation, KDJ, price-action (incl. the spent-gate),
options, wall, RS, SMA200, earnings-window, score-band and
trigger-danger parameters have no bucket mapping and no bounds
entry, so the loop cannot tune them.

**Evidence-threshold alerts** (`evidence_alerts.py`, approved
2026-12-10): each calibration cell — absolute overall / by call /
snapshot buckets / context splits (value, score tier) / label
splits (monthly trend, CMF, alignment net, estimate revisions),
benchmark-relative primary overall / by call / by regime, US+CN,
plus signal-scorecard cells — surfaces once when it first reaches
≥ 15 matured over ≥ 5 distinct dates. State
`evidence_alerts_state.json` (flock + atomic); reruns silent, no
re-alerts, no rule/display change. Secondary-benchmark (QQQ)
cells are excluded so the same evidence does not alert twice.

## 17. Schedule and delivery

- Cron `watchlist-ta-daily`: **Tue–Sat 06:45 Asia/Shanghai**, owner
  goal `weekly-bollinger-stock-monitor`. Each run reads the previous
  US session's close, then pushes the TA feed via
  `push_dashboard_data.py`.
- **Holiday silence:** the run compares the new edition's `as_of`
  against `ta_last_delivered.json`; when they match (the latest US
  daily bar has not advanced — a US holiday), NO chat message is
  sent. The Saturday learning review may still send its line(s)
  alone when it changed a parameter.
- **Saturday:** `ta_review.py` runs after the engine; any parameter
  change is quoted in the chat update, one line per change with its
  bucket evidence.
- **Chat message section order:** header ("📊 Watchlist TA —
  <run_date> (data as of <as_of> close)" + the accuracy line when
  non-null) → 1b market regime line → 🔁 MAJOR CHANGES → ⚠️ WARNINGS
  (grouped downside, then top, regime, divergence) → 🚀 SQUEEZE-UP
  (wall_note and earn_suffix appended verbatim when present) → 🔄
  TURNAROUND WATCH (✓ confirmed markers named) → 🎯 BUY / SELL AREAS
  → one line per stock in watchlist order → full-report link →
  closing line. Per-stock line markers (only these three): ● prefix
  when `hl.aligned` is up/down; "· RSI <n> OS/OB" for a daily RSI
  extreme; " ⚠ near exit trigger" at the end of the line when
  `hl.trigger_danger`. Also appended per stock when present: the
  earnings flag (" · 📅 Earnings <date> (in Nd)") and " · ⚠ vs
  regime" when `regime_conflict`. ANT renders as a no-data line.
  Empty sections render as a one-line "none" (warnings, squeeze,
  turnaround, areas); the regime and major-changes sections are
  skipped silently when empty.

## 18. Displays

Three surfaces render the same per-stock block and must stay in sync:
the dashboard TA popup, the chat TA card (`ta_chat_card.py`), and the
markdown report. The chat card mirrors the popup stock block — same
lines, same order, same chips and colors (canonical palette from
`popup_card1_spec.md`: soft yellow #fdf0a6, green pill #dcfce7 /
#166534, red pill #fee2e2 / #991b1b, warm amber #b45309, muted
#5c6d7d; theme-aware).

**Explainer tooltips (John, 2026-12-03).** Beyond the chip/warning/
wall/area tooltips, six elements carry a plain-English explainer on
popup + chat card: the call pill (the weighted vote — weekly ×3,
daily ×2, short ×1; fundamentals never change the call; the aligned
solid pill keeps its alignment tooltip instead), the biases line
(what a timeframe bias scores), the Monthly segment (§23 rule), the
CMF segment (§25: formula, ±0.05 bands, the 0.25 pill, the
accumulating tell), and the turnaround line when confirmed (the
confirmation rule replaces the watch tooltip). The popup's macro
line (§26) carries its own tooltip glossing every component (yield
curve, DXY, VIX bands, HYG/LQD credit, oil, copper, EEM/FXI) —
popup-only, as the line itself is.

**TA popup** (opened by the "Technical analysis" button in the
Watchlist tab header; the button carries a pulsing teal dot until
the popup is first opened in the session):
- Day-switcher pills across the stored editions (up to 3),
  OLDEST on the left, MOST RECENT on the right (John, 2026-12-01);
  the DEFAULT selected day is the newest edition, exactly as
  before. Display order only — the feed file's storage order
  (newest first) is unchanged.
- The market regime line sits under the day pills; the macro line
  (§26, the edition's `macro.line`) sits directly under the regime
  line, same muted styling. Editions without a `macro` object or
  without a `line` render nothing extra.
- When the displayed edition contains `index: true` records, an
  **"Indices" section** sits at the TOP of the stock list with the
  SPY/QQQ blocks (rendered by the identical stock-block renderer),
  ahead of the regular stocks under "All watchlist stocks". Editions
  without index records render exactly as before.
- Stock block line order: header (ticker, price, call pill — solid
  when aligned, §14 rule 3 — plus a "Δ changed" pill when the stock
  has `changes`, plus the alignment counter "▲ n · ▼ m" (§27)
  immediately next to the call pill, with its tooltip) → biases
  line → chips strip (only when non-empty) → levels grid →
  hairline → annotation group.
- Levels grid: 2 columns, rows — Support | Resistance; Put wall |
  Call wall; Sell area | Exit below — with fixed-width labels (76px
  popup / 74px chat card) so prices align down each column; the grid
  collapses to one column at phone width. The wall row renders only
  when the stock has options; a row renders only when at least one
  of its cells has a value.
- Annotation group order: 🔁 changes line first (chat card; the popup
  shows its "🔁 What changed" section + Δ pill instead), then the
  regime-conflict line, warnings (reasons grouped by family, §7 —
  one grouped line per family inside the warning box), squeeze line, turnaround line,
  buy/sell area lines, the fundamentals line, and the macro notes
  line (§26) last. The fundamentals line shows verdict word + the
  single strongest item only — the full note stays in the
  data/report; the rationale prose line is NOT rendered in popup or
  chat card.
- Every highlight element carries an explanation tooltip (what the
  chip/level means); the options tooltip includes the confluence
  appendix and the recorded-break volume when present.
- NOT rendered in popup/chat: FVG lines (§10), max pain (§12), the
  standalone short-TF MACD-flip chip (§14), "(mixed)" structure suffixes,
  the rationale line.

**TA test popup (US-only trial, John, 2026-12-10).** A separate
clearly-labeled "TA test" entry beside the existing US TA button opens
a TEST popup for desktop comparison; existing TA popup remains
canonical and CN is unchanged until John promotes the layout (CN sync
resumes on promotion). Hierarchy with ALL info visible, no
click-to-expand detail: verdict sentence, context chips (score/tier,
value, estimate revisions, insider/flags where present), Why
(grouped warnings/reasons), Levels, Detail rows. Levels desktop one
row — Support · Trigger · Sell zone · Resistance — mobile wraps 2×2.
Every field the current US popup shows is carried (vote, per-TF bias
scores/notes, KDJ, %B, volume, structure, divergence, buy/sell area
+ reasons, turnaround, squeeze, trader flag/note/RR/VIX, earnings,
short interest/days-to-cover, options walls/put-call/breaks/expiry,
regime/macro, major changes, fundamentals lean, growth, trap/opp,
FV gap, monthly trend, CMF, Fib, FVG, alignment detail,
ATR/volatility); null/absence rules follow current popup. Same live
TA feed + page-side watchlist context; no engine/ledger/call change.
Code isolated/marked TEST for clean promotion or removal. Readability
fix same day (John: coloring flattened, Detail hard to absorb, walls/
extreme OI not quick-glance): semantic coloring restored throughout
(bullish/bearish, RSI/KDJ extreme pills, CMF, alignment, warnings,
trader flag, value/score chips); options walls are prominent tinted
callouts inside Support/Resistance (strike+OI at level size, EXTREME
OI badge, % of chain, expiry/imbalance/distance) with an options strip
(put/call when in feed, max pain, total OI, expiries, confluence) and
tinted wall-break/expiry lines in Levels; Detail grouped under
Timeframes / Momentum / Structure / Volatility / Options /
Fundamentals / Changes, two-column muted-label/color-coded-value rows
on desktop, all visible. Detail simplification same day (John: exact
KDJ etc. not needed): Detail becomes state rows — Trend (TF arrows +
monthly), Momentum (RSI band, KDJ state/cross/extreme, MACD state),
Money flow (CMF state), RS exact % + leader/laggard, Volatility state
+ squeeze, Structure plain language, Gaps/Fib exact levels, Options
state, Positioning exact short %/days-to-cover, earnings exact days,
Changes. Exact diagnostics no longer displayed in test Detail (KDJ
numbers, %B decimals, MACD histogram, ATR percentile, bias decimals,
FVG fill %); their states/exceptions (fresh crosses, divergence,
extreme OI, wall breaks, turnaround) still surface. Walls/extreme OI
callouts stay prominent in Levels; semantic coloring kept.
Simplified layout same day (John approved NVDA mock; Detail section
still too dense): NO Detail section, no click-expand. Order is verdict
sentence → context chips (score/value/estimates/insider-flags) → Why
→ Watch → Levels → one muted context line. Why carries trend per
timeframe + monthly, momentum state (RSI band, KDJ state/cross, MACD
state), money flow as CMF inflow/outflow daily+weekly plus the
accumulating tell (John explicitly wants CMF inflow visible; exact CMF
not displayed), relative strength exact % + leader/laggard, and grouped
warnings integrated. Watch is exceptions only: divergence, fresh
crosses, extreme OI, wall breaks, turnaround signs, volatility/squeeze
state, earnings proximity. Levels unchanged (desktop Support ·
Trigger · Sell zone · Resistance, walls/extreme OI callouts prominent
inside support/resistance, mobile 2×2); muted line under Levels carries
FVG, Fib, short interest/days, options state/max pain/expiry where
present. Exact display dropped in test popup: KDJ values, %B, MACD
histogram, CMF exact, bias decimals, ATR percentile, FVG fill %,
alignment family detail, volume exact unless extreme, structure codes,
Fib anchors, total OI/expiry list, full macro line, minor changes.
Semantic coloring kept; trader flag + note/RR/VIX prominent when
present; buy/sell area tags visible. Price-position bar + two-column
levels same day (John desktop review): a linear bar above Levels with
labeled markers — Support, Current price (thick marker + "Current
price $X" label above bar, colored by the TA call with the arrow
following the horizontal bar / predicted direction, John
2026-12-10: Up = green "Current price $X →", Down = red "Current
price $X ←", Sideways = neutral "Current price $X ◆"), Sell zone,
Resistance, Put wall (thick green),
Call wall (thick red) — every marker dotted-guided to a
staggered/combined label with no overlap desktop or mobile; bar
labels are short whole-dollar / whole-percent, wrapping at most two
lines (exact values stay in Levels) — except the current-price
and support/resistance labels, which show the actual price with
decimals (John, 2026-12-11); EXTREME
OI badge + OI share on wall labels; bar hidden when levels
insufficient. Bearish confirmation (the trigger, renamed in the test
popup — John, 2026-12-10; existing popup and CN keep "Trigger") IS
plotted on the bar (John added it back same day after first removing
it): distinct dark-red diamond marker + short wrapped "Bearish
confirmation $X" label (whole dollars on bar, exact in Levels),
dotted guide, included in scale. Bar scale spans
min/max across plotted levels (support, resistance, price, sell
zone, put/call walls, bearish confirmation, max pain if plotted)
with padding (ADBE: put wall 155 must show even though
support is 213.38) — EXCEPT far options walls, capped per the
40% rule below. Price below support labels "Support broken $X";
price above resistance labels "Resistance broken $X". Levels are two
columns (Support + put-wall callout left, Resistance + call-wall
callout right, price/trigger center desktop; sell zone + max pain
footer). Why/Watch unchanged. Price-bar emphasis same day (John:
support/resistance must read at a glance; current price stays
white): neutral bar track with NO green/red zone shading (John
approved removing the shading, 2026-12-10). Marker system (John
approved, 2026-12-10): support thick solid green, put wall thin
hollow green, current price white with dark outline, bearish
confirmation dark-red diamond, resistance thick solid red, call
wall thin hollow red; labels match marker colors. Broken level
marker itself shows it (John, 2026-12-10): price below support →
support marker hollow/striped green with red ✕ overlay + "Support
broken $X" label; intact support thick solid green. Symmetric for
resistance broken (hollow/striped red + ✕ + "Resistance broken
$X"); intact resistance thick solid red. Current
price marker is white with a dark outline and its label is white
"Current price" text on a dark chip in both themes; only the price
number and the arrow on the label's second line take the
prediction color (Up green "──→", Down red "←──", Sideways
neutral "◆"); the arrow is half the earlier length with a solid
line, not dotted/dashed segments (John, 2026-12-10). Full-range scale, short wrapped
labels, dotted guides, staggered lanes unchanged; near-identical
levels (e.g. PLTR call wall = sell-zone low) stagger rather than
re-clamp the scale. Stock-section separation same day (John approved
mock, 2026-12-10; scrolling the test popup, each new stock blended
into the previous ticker): each stock is its own bordered rounded
card with a shaded ticker header band (ticker large/bold + call),
an accent rule under the header, and a clear vertical gap between
stocks. Content, price bar, markers, and labels unchanged.
Header-band color fix same day (John: the green-tinted band made
every stock look like it was going up): the header band is neutral
grey/blue-grey with a neutral accent rule — no green/red tint
regardless of TA call; only the call pill/text keeps the prediction
color (green Up / red Down / neutral Sideways).
Type hierarchy same day (John, 2026-12-10): Why/Watch/Levels
headings bold, body copy under them regular (non-bold) weight;
semantic colors kept.
Plain-language momentum same day (John, 2026-12-10): KDJ shown
only as "Momentum falling / washed out / turning up / stretched"
(no K/D/J numbers or K<D jargon); RSI shown as state only
(oversold / overbought / neutral, no number); weekly/daily
timeframe context in plain words where useful.
Broken-level Levels boxes same day (John, 2026-12-10: "The
support box below the price bar don't show when support
broken"): in the test popup only, price below support makes
the Levels support box read "Support broken" + exact value
with hollow/striped broken styling and a ✕ badge matching
the price-bar marker; symmetric for price above resistance
("Resistance broken"). Intact support/resistance boxes
unchanged; existing popup and CN unchanged. Sell zone is dotted on the price bar itself, NOT a dotted Levels box
(John corrected same day: "Sell zone dotted on the price bar..not
actual box"); the Levels sell-zone box keeps a solid border.
Momentum-strength arrow same day (John, 2026-12-10): the
price-bar second-line arrow encodes momentum strength —
strong = longer/thicker solid arrow (━━━→ / ←━━━) with a
tiny "strong" word under it, weak = shorter/thinner
(─→ / ←─) with tiny "weak", medium = current ──→ / ←──
with no word; Sideways keeps neutral ◆, no word. Prediction
color, white marker/label, only price number + arrow (+
strength word) colored, unchanged. Display-only derivation
from existing feed fields, no call/vote/engine change:
call-direction score, TF weights weekly 3 / daily 2 / 4H 1 —
bias Bullish +1 / Bearish −1 (×weight), MACD sign
(×weight/2), KDJ K−D clamped /20 (×weight/2), RSI distance
from 50 clamped /25 (×weight/2), normalized by available
maximum; ≥0.45 strong, ≤0.15 weak, else medium. Bar shifted
down to fit the strength word without overlap.
CMF plain-language strength same day (John, 2026-12-10):
Why Money flow reads "Strong inflow / Inflow / Neutral /
Outflow / Strong outflow" for daily and weekly, display-only
from cmf_daily/cmf_weekly — strong at |CMF| ≥0.15,
inflow/outflow beyond ±0.05, Neutral within ±0.05 (exact CMF
still not shown); quiet-accumulation tell kept when present.
No engine/vote/call change; existing popup and CN unchanged.

Later price-bar refinements same day (John, 2026-12-10, published
after his final "Publish now"; existing popup and CN unchanged):
- Far-wall cap: an options wall more than 40% from current price is
  not plotted to scale (BA's $300 call wall, +85% from ~$162, crowded
  the bar); it becomes an off-scale label with its marker placed at
  the bar end. Walls within 40% plot normally.
- Money flow on the bar: a "💰 Strong inflow" (green) / "💰 Strong
  outflow" (red) label under the current price; quiet
  accumulation/distribution notice as a pill on the bar when present
  (accumulation = inflow while price flat/down over 20 days;
  distribution = the outflow mirror). Accuracy is unproven —
  annotation only, judged at the December calibration; no
  call/vote/engine change.
- Momentum vs flow wording must not blur: the arrow label reads
  "🏃 strong momentum" / "🏃 weak momentum" (running-man icon,
  strong arrow extra thick, solid CSS arrow with no glyph gap),
  flow keeps "💰 Strong inflow/outflow"; momentum and flow labels
  share one font size. MACD/KDJ crosses surface only as plain
  "momentum turning up/down".
- Ticker on its own line above the "Current price" label.
- Support/resistance icons sit directly above their bar markers,
  not in the labels: 🛡️ support, 🚧 resistance (🧱 was unclear).
  No sell-zone icon (John cancelled it).
- Bullish confirmation (close above resistance) is plotted on the
  bar and shown in the Levels box below, mirroring bearish
  confirmation; no separate Price box above it (John had it removed).
- What's changed is visual: colored chips, one change per row,
  material changes first (call flip, trader flag, buy/sell area),
  minor bias shuffles dropped; the Δ changed pill on the ticker
  header is restored.
- Upcoming earnings date chip in the ticker header band (John:
  important); the feed currently carries the date only within
  7 days, so further-out names show no chip yet.
- Fib 61.8% (§24) shows as a price-bar marker only when near price,
  otherwise a small Levels line.
- NOT built at that publish: daily/weekly/monthly trend chips were
  proposed but John went straight to "Publish now" — built later the
  same day, see promotion note below.

Promotion + final refinements (John, 2026-12-10, published live):
- Timeframe direction chips under the header (Monthly/Weekly/Daily/
  4H, colored) and a fundamentals-lean line at the bottom of Why —
  the two important items missing from the new popup vs the old.
- Flow strength is 1–5 💰 money bags by CMF strength (John chose
  bags over $ signs or a Strong word); momentum strength is the
  matching 1–5 🏃 running men. Display-only, no call/vote change.
  Momentum formula (US+CN identical, Up/Down calls only): per
  timeframe (weekly weight 3, daily 2, short TF 1), alignment with
  call direction from bias (full weight) + MACD sign, KDJ K−D
  (clamped /20), RSI−50 (clamped /25) at half weight each;
  normalized by available maximum. Normalized ≥0.65→5, ≥0.45→4,
  ≥0.30→3, >0.15→2, otherwise 1.
- Layout cleanup published (tighter spacing, aligned chip rows,
  short bar tags), then John promoted the test design to the main
  TA popup and removed TA test; CN synced bilingual in the same
  pass per §28. This supersedes the "existing popup and CN
  unchanged" notes above.
- Bullish confirmation removed on promotion (John: it is the same
  level as resistance); bearish-confirmation diamond stays. This
  supersedes the bullish-confirmation bullet above.
- Whale marker (John, 2026-12-10): 🐋 "Bought $X" on the price bar
  at the share-weighted average price cluster buyers paid
  (cluster_event buyers_detail avg_price via the cluster feed;
  CN sync reads the China cluster feed, label bilingual). No
  marker is invented from insider net $/counts (mismatched
  windows, no honest average); absent a cluster event for the
  ticker, no whale shows — at publish no US or CN watchlist name
  qualified. A whale >40% from price takes the far-wall off-scale
  treatment. Annotation only.
- Max pain magnet (John, 2026-12-11): 🧲 marker + "Max pain $X ·
  12/12" label on the price bar at the nearest-expiry max pain
  strike (US only; CN has no options; MM/DD date segment omitted
  on feeds without `max_pain_expiry`). Included in bar scale;
  >40% from price takes the far-wall off-scale treatment.
  Annotation only — a magnet reference into expiry, never a
  direction signal. The Levels footer max pain line stays and
  carries the fuller expiry form ("🧲 Max pain $X · exp 12/12 ·
  −1.0% from price").

**Markdown report** (`ta_reports/YYYY-MM-DD.md`): header with the
accuracy line, market regime, and the macro line (§26) directly
under it; the ◆ legend; 🔁 Major changes (only when a previous
edition exists); ⚠️ WARNINGS grouped by kind; 🚀 SQUEEZE-UP;
🔄 Turnaround watch; 🎯 Buy / sell areas; then one block per stock:
header line (price, call arrow, 🔄 / 🟢 / 🔴 tag markers, "· ⚠ vs
regime", the alignment counts "· ▲n ▼m" (§27), earnings flag),
biases, RSI, KDJ (weekly + daily segments only), price-action line
(structure flips, candles, chart patterns, gaps, divergences,
**FVG zones**), Support · Resistance (near levels bolded), Options
line (walls with OI counts, % away suffixes, touch segments, "thin
chain"), volume/ATR line when tier ≥ 1 or ATR-extreme, sell-area
line, the stock's warning lines, the fundamentals line (full note),
the macro line (§26, when the stock carries notes), and the
rationale. Markdown has no color: out-of-the-ordinary lines are
bolded with a leading ◆ (the ◆ set = the §14 highlights).

## 19. Single-ticker mode

`python3 ta_watchlist.py --ticker TICKER` → `ta_lookup_<TICKER>.json`,
for ANY ticker John names in chat (he gets the lookup card AND this
TA). Semantics:

- Runs the identical `analyze_ticker` code path as the batch run,
  then the same annotation builders over the single stock.
- **State safety: it never writes `ta_latest.json`, `ta_feed.json`,
  the calls ledger, the wall ledger, or any state file.** The wall
  ledger is attached read-only; `changes` and turnaround
  confirmation are computed against the stored editions (reused
  verbatim when the stored edition's `as_of` matches the run's).
- Fundamentals come from the ticker's lookup row (`lookup_<T>.json`,
  built via `lookup_ticker.py` when absent) so the blend matches the
  chat card exactly. **`ta_only` tickers skip this entirely** — no
  lookup is ever forced for them; their fundamentals stay None and
  the record carries `index: true`.
- Insufficient history writes exactly
  `{"ticker": ..., "ok": false, "reason": "insufficient history"}`
  — no crash.
- CN tickers (e.g. `000158.SZ`) run as-is: `options` is null (no
  usable Yahoo chain), so no wall row renders; values are ¥ even
  though the chat renderer prints "$".

## 20. Standing decisions — do not re-add / deferred

Removed or declined; do not re-add without a fresh instruction:
- **Direction accent bar** in the popup (removed — it duplicates the
  call pill).
- **Standalone short-TF MACD-flip chip** (removed — too noisy alone; the
  flip remains data + turnaround sign 2).
- **Max pain as a decision signal** (display only: Levels footer +
  🧲 price-bar magnet, John 2026-12-11; never a vote/gate).
- **FVG lines in the popup / chat card** (report only).
- **Daily-based sell areas** (superseded by the shelf-resistance
  sell zone, §6).
- **Per-stock buy/sell verdicts** — the TA deliberately has no
  buy/sell verdict per stock; the 🟢/🔴 area tags are
  opportunity-only price-location tags (§11). John confirmed this
  design 2026-11-29. **Refined 2026-12-01:** John asked for a
  day-specific buy/sell *flag* — the setup-gated trader flag (§22)
  is the agreed exception. It is not a standing verdict: absent
  unless a defined setup qualifies that day.

Deferred BY AGREEMENT, each with a data test attached — do not
implement before the data exists (both due once a few hundred calls
have matured, ~mid-December 2026; edition 1 matures ~2026-12-04/05):
- **Audit item 1 — RSI vs KDJ philosophy.** The bias pays RSI the
  full +1 at any level ≥ `rsi_strong` while KDJ J ≥ `j_high`
  subtracts 0.5 for exhaustion, and RSI ≥ 70 is simultaneously a
  top-warning ingredient. Test: compare hit rates of Up calls made
  with daily RSI ≥ 80 or J ≥ 100 vs other Up calls; only if
  materially worse, add a discount (e.g. RSI ≥ 85 → +0.5 instead
  of +1).
- **Audit item 10 — trend-family weight.** The EMA trend stack alone
  (3.0) exceeds `bias_cutoff` (2.0), and with structure (±1.0) and
  the MACD sign (±1 — mechanically another EMA spread) the correlated
  trend family is ≈ 48% of the weekly score range, ≈ 71% of 4H,
  ≈ 46% of daily. John's counter stands: multiple confirmations may
  genuinely add weight — but only when independent; correlated legs
  also flip together at turns. Test: split matured calls into
  "carried by the trend stack alone" (the trend legs by themselves
  crossed the cutoff) vs the rest and compare hit rates; cap the
  family only if stack-carried calls did clearly worse.
- **Audit item 8b — confluence into buy-area Path A.** Deferred
  because the 🟢 tag is young (first edition 2026-11-28, a single
  first member) and has no track record yet; confluence stays
  tooltip-only until it does.

## 21. Before shipping a TA change

Run the pre-ship checklist in the custom skill
`ta_feature_validation` (`~/workspace/custom-skills/ta_feature_validation/SKILL.md`):
timeframe scaling, staleness/distance checks, duplication checks, and
rendered-surface verification (table/card/chat parity) on large and
small names. Then update this spec (§ header rule).

## 22. Trader flag — `build_trader_flags` (defined 2026-12-01; build scheduled Fri 2026-12-04)

John's request (2026-12-01): a simple flag in the TA popup saying
whether the system would buy or sell the stock **on that specific
day** — swing horizon, with a longer-term variant when the value
case is there. This is the narrow exception to §20's "no per-stock
verdicts": the flag is **setup-gated, not a standing verdict**. The
normal state is absent; it appears only on days a defined setup
qualifies, and disappears when it stops qualifying.

Per-stock, per-edition field `trader_flag`: `"buy"`, `"sell"`, or
null, plus `trader_note` (the one-line setup text used by the
tooltip and report). Evaluated after every other layer from fields
already on the record; **annotation-only** — it changes no call,
bias, score, warning or tag. Index records (SPY/QQQ) never carry it.
A stock carries at most one side; if both sides' conditions ever
hold, **SELL wins** (risk first).

**BUY (swing) — ALL must hold:**
1. Direction: `call == "Up"`, OR the turnaround is confirmed
   (`turnaround.confirmed == true`, §9).
2. Location: `area.buy == true` (§11 — at support or an unfilled
   bullish FVG with oversold/turnaround signs, or a quality
   turnaround without bounce risk; never with 🪤 TRAP by §11
   construction).
3. Fundamentals not net negative — judged on the fundamentals'
   own balance, NOT the call-relative lean word. `lean` is
   relative to the call, so on a Down call "conflict" means the
   fundamentals are GOOD (they disagree with the drop — NVDA,
   2026-11-30 edition: Down call, lean conflict, 🎯 opportunity +
   13F buying + 38% below fair value). Veto only when
   `len(fundamentals.positives) − len(fundamentals.negatives)
   ≤ −1` (in lean terms: conflict on an Up call, confirm on a
   Down call, lean negative on Sideways), or on an Up-side sharp
   conflict (TRAP / burning cash under an Up call). A Down-side
   sharp conflict (🎯 opportunity with undervalued / insider
   buying) is a value signal and never vetoes — it is the
   strongest form of the turnaround case. (Gate corrected
   2026-12-01 after John spotted that the original call-relative
   wording would have vetoed exactly the falling-stock /
   good-fundamentals buys the turnaround path exists for.)
4. Not extended: `hl.in_sell_zone == false`.
5. Reward ≥ 2× risk: `risk = price − sell_trigger`,
   `reward = sell_zone.low − price`; both levels present,
   `risk > 0`, `reward > 0`, `reward / risk ≥ trader_min_rr`
   (2.0). Extension sell zones are allowed; this gate is what
   disciplines them.
6. Regime — SPLIT (John, 2026-12-01): the gate depends on which
   direction leg carried the flag. **Up-call path:**
   `regime_conflict` must be false — momentum against a Down
   regime stays silent (breakouts into a falling index are
   usually bounces). **Confirmed-turnaround path:** exempt —
   bottoms form while the index is still down, so gating this
   path would silence the flag exactly when the turnaround
   machinery is most valuable; instead the flag's `trader_note`
   carries a "vs regime" marker whenever `regime_conflict` is
   true. (A trader sizes counter-regime buys smaller; a binary
   flag cannot size, so the split + the note is the substitute.
   The December calibration may revisit it.)
7. Earnings are a caveat, not a blocker: when
   `earnings_in_days ≤ earnings_window_days` the flag carries the
   record's `earn_suffix`, same as the §5/§11 tags.
8. VIX context (John, 2026-12-08): the flag's `trader_note` (and
   the `trader_flags` entry's `vix_level`/`vix_band` fields, which
   the cron message and CN message render) carries a
   "VIX <level> <band>" bit from the edition's macro dict — the
   fear level at the setup. Context only, never a gate: a VIX
   spike marks washouts, so it must not veto the flag. Bands are
   the macro layer's (calm <20, elevated 20–30, stressed ≥30);
   CN surfaces localize via ta_i18n_cn and label the bit
   "US VIX 美国恐慌指数" (John, 2026-12-11 — S&P implied vol is
   global risk context for A-shares, not a domestic gauge; the
   `vix_level`/`vix_band` fields are unchanged).

**Long-term variant:** when BUY fires and the source fundamentals
row also shows a real value case — `fv_pct ≤ trader_lt_fv_pct`
(−25.0) or the 💎 undervalued flag — the flag is the LT variant
(displayed "BUY · LT"). Same entry discipline; the horizon note in
`trader_note` says the target is a waypoint, not an exit.

**SELL (a holder's exit day) — ANY one:**
1. `area.sell == true` (§11 — in the shelf sell zone, or just
   below it with stretched KDJ/RSI or a daily MACD flip down; never
   fires for squeeze_up stocks by §11 construction).
2. Invalidation imminent: `hl.trigger_danger == true` (price
   within 0.5 × daily ATR above the exit trigger) AND a downside
   warning (`kind == "downside"`) exists for the stock in this
   edition.

**PLUS a geometry gate (John, 2026-12-04):** either path fires
only when the short's reward/risk — `(price − support) /
(sell_zone.high − price)`, support = shelf support (§39) and
sell_zone.high = the resistance band top (§6; a close above the
band invalidates the sell) — is
≥ `trader_min_rr_sell` (1.0). **Shadow geometry (John,
2026-12-11):** the old 20-bar tactical support is scored
alongside (`trader_shadow {target, rr, would_flag}` on the
record/feed; ledger rows carry `shadow_target`/`shadow_rr`/
`shadow_status`/`shadow_close_reason`/`shadow_r_multiple`,
and shadow-only SELLs — old geometry would have flagged, shelf
did not — open `shadow_only` rows). `flag_geometry_report`
reports live vs shadow closed/avg R in the report header. The
shadow never drives the live flag.
The Dec 3 edition printed 22 SELLs, most with RR near zero
(ADBE 0.01×, NOW 0.05×): names already sitting on support, or
whose invalidation zone is far above, are bad shorts by
construction. When the RR cannot be computed (no sell zone or
no support) there is no defined stop, so no flag either.
Already-open paper trades are unaffected — the gate applies to
new flags only. BUY's gate stays `trader_min_rr` (2.0). The CN
edition inherits the gate via the shared code (§28 sync rule).

**Ledger and scoring — `ta_trades.jsonl`.** A flag that was not
set in the previous edition opens a paper trade:
`{date, ticker, side, entry (edition close), trigger, target, rr}`
— BUY: trigger = `sell_trigger`, target = `sell_zone.low`; SELL:
trigger = `sell_zone.high`, target = shelf `support` (§39;
shadow target = `support_tactical`). Open trades are
checked on each later edition's daily **closes only** (the
closed-bars doctrine): BUY closes stopped on the first close
≤ trigger (−1R), at target on the first close ≥ target (+rr R),
else expires after `trader_expire_days` (15) trading days, scored
at the market R. SELL mirrors. R multiples are recorded on the
row. The learning loop does **not** tune these parameters; flag
outcomes are reported by the Saturday review only once ≥ 15
trades have closed.

**Config:** `trader_min_rr` (2.0), `trader_min_rr_sell` (1.0),
`trader_expire_days` (15), `trader_lt_fv_pct` (−25.0).

**Surfaces.** TA popup: a chip beside the call pill — green pill
"BUY" / "BUY · LT", red pill "SELL" (canonical §18 colors), native
tooltip = `trader_note` (entry, exit trigger, target, RR, plus
regime/earnings caveats). Absent when null — no placeholder. Chat
TA card: same chip beside the call. Report: a "Trader flag:" line
in the stock block when set. Daily cron delivery gains a
"🎯 Trader flags" section after Major changes, one line per
flagged stock (ticker, side, entry / trigger / target, RR);
omitted when empty. The major-changes diff (§15) gains two events:
trader flag set / cleared. The feed projection carries
`trader_flag`, `trader_note` and `trader_lt` (true for the BUY · LT
variant) per stock; the top-level `trader_flags` list carries one
entry per flagged stock (ticker, side, lt, entry, trigger, target,
rr, note). Closed ledger rows also carry `status`, `close_date`,
`close_reason` (stopped / target / expired), `close_price` and
`r_multiple`.

## 23. Monthly primary trend — annotation + ledger label (approved 2026-12-02; build scheduled Sat 2026-12-05)

**Purpose.** Answer the one question the three voting timeframes
cannot: what kind of move is this inside the stock's primary
(multi-year) trend? A weekly downtrend inside a monthly uptrend
is a dip in a bull; inside a monthly downtrend it is a
bear-market name whose bounces fail differently. The label
exists to (a) give John that context at a glance and (b) let the
December calibration test whether Up calls and confirmed
turnarounds made in monthly downtrends actually did worse.

**Computation.** Monthly bars (1mo, ~10y) from Yahoo, COMPLETED
months only — the current partial month is dropped, so the
label changes at most once a month and never wobbles
intra-month. From the completed monthly closes: EMA20, EMA50,
and MACD(12,26,9) histogram sign. `monthly_trend`:
- **up** — last completed close > EMA50 AND EMA20 > EMA50
- **down** — last completed close < EMA50 AND EMA20 < EMA50
- **mixed** — otherwise
Fewer than 50 completed months → `monthly_trend` is null (young
listings; no display, ledger row stores null). The record also
carries `monthly_macd_up` (bool) so calibration can slice on it.
US and CN names use the identical rule.

**Hard limits.** ANNOTATION ONLY, and NOT a vote: the monthly
timeframe never enters `timeframe_bias`, the weighted vote, any
warning, tag, turnaround sign, trader-flag gate, or the learning
loop. It is a slower thermometer on the same price series;
promoting it requires the December evidence (Up calls /
turnarounds in monthly downtrends underperforming), John's
decision, and a spec amendment — the same evidence bar as audit
items 1 and 10.

**Storage.** Per-record `monthly_trend` + `monthly_macd_up` in
ta_latest / ta_feed. Every new `ta_calls.jsonl` row snapshots
both fields. The build BACKFILLS both fields onto all existing
ledger rows, computed as of each row's own date from months
completed before that date (no lookahead), so the whole ledger
is sliceable from day one.

**Config:** `monthly_ema_fast` (20), `monthly_ema_slow` (50)
under a `monthly` section in ta_config.json.

**Monthly-conviction annotation (John, 2026-12-11).** Display-only
line on Down calls, from `monthly_conviction` on the record/feed:
monthly down/mixed → "Monthly trend supports Down — high conviction
context" (`high`; calibration Down accuracy 88.9%/84.8%); monthly up
→ "Down against monthly uptrend — lower conviction" (`against`;
51.9%). Popup + card-back + chat card + report biases line, CN
bilingual. No vote/gate change.

**Surfaces.** TA popup: one segment in the stock block's biases
area — "Monthly ↑ Up" / "Monthly ↓ Down" / "Monthly → Mixed",
muted, absent when null. Chat TA card: same segment. Report:
appended to each stock's bias line. The daily cron message is
UNCHANGED (the popup is one tap away; 41 extra suffixes would
bloat it). No major-changes event for monthly flips (they are
monthly by construction). (Since the 2026-12-05 tidiness pass,
the popup and chat card render the Monthly and CMF segments on
their own line under the biases line; the report is unchanged.)
**Yellow on contradiction (John, 2026-12-03):** when the
monthly trend contradicts the call — call Up with monthly
down, or call Down with monthly up — the segment wears the
soft-yellow highlight (popup + chat card). Monthly mixed never
contradicts, and a Sideways call has no direction to
contradict. Display only; the label itself is unchanged.

## 24. Fibonacci 61.8% retracement level — annotation only (approved 2026-12-02; builds with §23 on Sat 2026-12-05)

**Scope — deliberately narrow (John's choice):** ONE ratio
only, **61.8%**. No 38.2%, no 50%, no extensions, no standing
grid of lines. The level earns display only by being *near
price* or *confluent with a level the system already trusts* —
a bare Fib line floating in space is the weakest level in the
system and is not shown.

**Anchors — mechanical, no discretion.** Per timeframe
(weekly, daily), take the most recent major swing:
- Lookback: weekly 52 weeks, daily 126 trading days.
- Find the highest high and lowest low in the lookback and
  which extreme is more recent. If the high is more recent,
  the leg is the advance from the lowest low BEFORE that high
  to that high; the 61.8% level = high − 0.618 × (high − low),
  a pullback **support**. If the low is more recent, mirror:
  the leg is the decline from the highest high before that low
  to that low; the level = low + 0.618 × (high − low), a bounce
  **resistance**.
- Degenerate swings (high == low, or insufficient bars) → no
  level for that timeframe.

**Storage.** Per record, `fib`: {weekly: {level, kind,
swing_high, swing_low} | null, daily: same | null}, plus
derived `fib_near` (a level within 0.5 × daily ATR of price —
the system's standing proximity yardstick) and `fib_confluent`
(a level within 1% of support, resistance, an FVG edge, a wall
strike, or a sell-zone edge — the 1% convention from options
confluence, §14). Each timeframe's level entry also carries its
own `near` / `confluent` / `confluent_with` flags (the latter
naming the reinforced level: "support", "resistance", "put wall",
"call wall", "sell zone" or "FVG") so renderers know which level
a tag rides on.

**Ledger labels (John, 2026-12-11).** Every `ta_calls` row
snapshots `fib_near`, `fib_confluent`, `fib_dist_pct` (signed
distance to the nearest weekly/daily level:
(price/level − 1) × 100, positive = price above the level) and
`fib_kind` (that nearest level's side, support/resistance);
nulls when no level exists. Purpose: the December calibration
slices on them to test whether near-Fib names actually bounce
(or reject) more than base rate — until then the level is
unproven and display stays annotation-only. No backfill: labels
start with the first editions after wiring (CN 2026-12-11,
US 2026-12-12).

**Hard limits.** ANNOTATION ONLY: never a score, vote, bias,
warning, tag, turnaround sign, or trader-flag input.

**Config:** `fib_ratio` (0.618), `fib_near_atr_mult` (0.5),
`fib_confluence_pct` (1.0), `fib_weekly_weeks` (52),
`fib_daily_days` (126), under a `fib` section in ta_config.json.

**Surfaces.** TA popup levels area: when a level is confluent,
a small "Fib 61.8% (W)" / "(D)" tag rides on the level it
reinforces; when a level is near price but not confluent, one
small line "Fib 61.8% (D) $X — support, N% away". Nothing shown
otherwise. Chat TA card mirrors the popup. Report: the same
tag/line appended to the stock's levels line. Daily cron
message UNCHANGED. No major-changes event in v1.
**Yellow when it appears (John, 2026-12-03):** whenever the
tag or the line renders, it wears the soft-yellow highlight
(`#fdf0a6` family, theme-aware variable) with ink text — the
tag as a filled pill, the line as a highlighted span. Still no
kind coloring: support and resistance tags look the same.

## 25. Chaikin Money Flow — annotation + ledger label (approved 2026-12-02; builds with §23/§24 on Sat 2026-12-05)

**Purpose.** The system's volume inputs are all per-bar
(ratios, gates). CMF is the first *cumulative* volume-flow
measure: is money flowing into or out of the stock over the
last 20 bars? Its classic tell — price flat or falling while
money flow is positive (quiet accumulation) — is invisible to
every current layer, including the turnaround watch. v1 is
annotation + a ledger label so December's data can judge
whether the tell predicts; it is NOT a turnaround sign in v1.

**Computation.** Standard Chaikin Money Flow, period
`cmf_period` (20): Money Flow Multiplier =
((C−L) − (H−C)) / (H−L), defined as 0 when H == L; Money Flow
Volume = MFM × volume; CMF = Σ MFV(20) / Σ Volume(20), in
[−1, +1]. Computed on **daily and weekly** bars (both already
fetched; no new data pull). Short TF excluded — hourly-volume
resamples are the noisiest input the engine has, and flow is a
slow signal by design.
- Per record: `cmf_daily`, `cmf_weekly` (null when fewer than
  20 bars or zero total volume).
- `cmf_state` (from the daily value): "acc" when CMF >
  +`cmf_deadband` (0.05), "dist" when < −0.05, else "neutral";
  null when `cmf_daily` is null.
- `cmf_accumulating` (the tell, bool): `cmf_daily` > 0 AND the
  20-trading-day price return ≤ 0 — money flowing in while
  price has not risen. The return is `ret20_pct`: last close vs
  the close 20 trading bars earlier (21 closes).
- `cmf_distributing` (quiet distribution, bool; John spotted the
  tracking gap 2026-12-10): the exact mirror — `cmf_daily` < 0
  AND that same 20-trading-day price return ≥ 0 — money flowing
  out while price has not fallen. It is a tracked field, not a
  display proxy: display reads `cmf_distributing` itself.

**Hard limits.** ANNOTATION ONLY in v1: never a score, vote,
bias, warning, tag, trader-flag input, or turnaround sign.
Promotion to a turnaround sign requires the December evidence
(confirmed turnarounds / Up calls with `cmf_accumulating` true
outperforming), John's decision, and a spec amendment — the
same evidence bar as §23.

**Storage.** Per-record fields in ta_latest / ta_feed and the
card-TA records (US+CN). Every new `ta_calls.jsonl` /
`ta_calls_cn.jsonl` row snapshots `cmf_daily`, `cmf_weekly`,
`cmf_accumulating`, `cmf_distributing`. The original build
backfilled the first three onto existing ledger rows as of each
row's own date; `cmf_distribution_backfill.py` backfills
`cmf_distributing` the same no-lookahead way (bars truncated at
each row/record `as_of`, scored fields preserved, null when the
label cannot be computed honestly) across both ledgers, both
ta_latest/ta_feed files, and both card-TA files.

**Config:** `cmf_period` (20), `cmf_deadband` (0.05) under a
`cmf` section in ta_config.json.

**Surfaces.** TA popup: a money-flow segment in the stock
block's biases area, beside the §23 monthly segment —
"CMF D +0.12 · W −0.03", with the daily value colored green
when state is "acc", red when "dist", muted when neutral; when
`cmf_accumulating` is true, append "· accumulating", and when
`cmf_distributing` is true, append "· distributing" (CN
bilingual). Absent when both values are null. **Extreme pill (John, 2026-12-03):**
on either timeframe, a value with |CMF| ≥ 0.25 wears a pill
instead of plain colored text — green pill (`#dcfce7` /
`#166534`) when positive, red pill (`#fee2e2` / `#991b1b`)
when negative; the threshold is a display literal in both
renderers (Appendix B). Chat TA card mirrors. Report:
appended to the bias line. Daily cron message UNCHANGED. No
major-changes event in v1.

## 26. Global macro layer — annotation only (approved 2026-11-30; built Thu 2026-12-03)

**Purpose.** The TA reads each stock in isolation; the macro layer
adds the market weather around it — rates, curve, dollar, VIX,
credit, oil, copper, EM — as edition-level context plus a note on
the few stocks genuinely sensitive to a state. It is annotation
only: it never changes a call, bias, score, warning, tag or ledger
row. Proof of that (zero call/bias changes across the 41-name
universe when the layer was wired in) is in the build record.

**Computation** (`build_macro`, daily closes ~1y via yfinance, same
pull pattern as SPY/QQQ; series in config `macro.tickers`):
- Price-like series (dollar `DX-Y.NYB`, oil `CL=F`, copper `HG=F`,
  EEM, FXI): Up / Down / Mixed from the market-regime helper's
  logic — close vs EMA50 + EMA50 slope (`market_regime_state`).
- Yields (`^TNX` 10Y, `^IRX` 3M): same logic, labeled Rising /
  Falling / Mixed.
- Curve: 10Y − 3M spread in bp (`curve_bp`), plus
  steepening/flattening vs `curve_lookback_bars` (20) trading days
  ago (`curve_change_bp`, `curve`).
- VIX: state (same logic) plus a level band — under `vix_calm`
  (20) calm, 20–30 elevated, over `vix_elevated` (30) stressed.
- Credit: HYG/LQD ratio vs its own EMA50 + slope → Firm / Soft /
  Mixed.

**Storage.** Edition-level `macro` object in ta_latest / ta_feed
next to `market_regime`, with a preformatted `line`:
"Macro: 10Y Mixed 5.08% · 3M Rising 4.22% · curve +86bp,
flattening −7bp/20d · DXY Up · VIX Up 21.2 elevated · credit Soft
· WTI Down · copper Down · EEM Down · FXI Down". Segments are
omitted when their series fails to fetch; an empty `line` renders
nothing anywhere.

**Per-stock notes** (`macro_notes`, present only when a sensitivity
intersects an active state):
- Rates: a fundamentals row with `forward_pe` ≥ `fwd_pe_rates`
  (25) gets "Rates headwind (10Y rising)" when the 10Y state is
  Rising, "Rates tailwind (10Y falling)" when Falling. No note
  when the 10Y is Mixed.
- Oil: `oil_tickers` (CEG, NEXT, VG) get "Oil rising (WTI up)" /
  "Oil falling (WTI down)" when the oil state is Up / Down.
- Dollar: `dollar_ticker` (GRAB) gets "Dollar headwind (DXY up)"
  / "Dollar tailwind (DXY down)" when the dollar state is Up / Down.
- VIX, credit, curve, EEM/FXI are edition-level context only — no
  per-stock notes.

**Config:** `macro` section in ta_config.json (tickers, `vix_calm`,
`vix_elevated`, `curve_lookback_bars`, `fwd_pe_rates`,
`oil_tickers`, `dollar_ticker`). No learning-loop wiring —
annotation-only layers are not tuned.

**China variant** (`build_macro_cn`, John 2026-12-04): the CN TA
edition does NOT reuse the US macro object — US HYG/LQD credit
and the US curve are poor proxies for A-share conditions. The CN
macro object (edition-level in ta_latest_cn / ta_feed_cn,
`variant: "cn"`) keeps the global legs (DXY, VIX + band, WTI,
copper, EEM, FXI — same state logic) and drops US yields, the
curve and US credit. It adds the domestic drivers: the **China
10Y government yield** (Eastmoney `RPTA_WEB_TREASURYYIELD`,
field `EMM00166466`; Rising/Falling/Mixed from the same EMA50
legs, value in %) and **USD/CNY** (Yahoo `CNY=X`; Up = the pair
rising = a weaker yuan). The VIX leg is labeled **US VIX**
(John, 2026-12-11; bilingual "US VIX 美国恐慌指数") on every CN
surface — macro line, trader-flag bit (§22), chat message,
report, popup — because ^VIX is S&P implied vol: global risk
context for A-shares, never domestic evidence. Line format:
"Macro: CN 10Y Falling
1.56% · USD/CNY Down 6.65 · DXY Up · US VIX Down 18.5 calm · WTI
Down · copper Down · EEM Down · FXI Down" (segments omitted on
fetch failure, as US). The CN rates note keys off the China 10Y
with the same `fwd_pe_rates` threshold: "Rates headwind (China
10Y rising)" / "Rates tailwind (China 10Y falling)". Oil/dollar
notes never fire in the CN edition (the named tickers are US).
The US edition is untouched by the variant. This is a §28
CN-specific adaptation, like the 2H rule — the sync rule's
exception for what is US-only by nature.

**Surfaces.** Report: the `macro.line` as a bold line directly
under the market-regime line, plus per-stock "Macro: …" lines in
the stock's annotation area. Popup: same edition-level line under
the regime line + per-stock notes in the annotation group. Chat
card: per-stock notes as a muted line at the end of the annotation
group. Cron message: line 1c after the regime line + per-stock
notes among the per-stock suffixes.

## 27. Alignment counter — annotation only (approved 2026-11-30; multi-timeframe 2026-12-01; built Thu 2026-12-03)

**Purpose.** One compact read of how many independent signal
families currently point the same way: per stock, `align_up` (▲)
and `align_down` (▼), counted at FAMILY level — each family
contributes at most 1 per side. It is the general layer alongside
the turnaround watch (which is NOT removed or altered). It never
changes a call, bias, score, warning, tag or ledger row; the
December calibration will test whether broad alignments
predicted better, so the data for that test must be stored now.

**Families** (`build_alignment`, from fields the engine already
computes; six, in fixed order):
1. **Momentum turn**: MACD histogram flip (sign change on the
   latest bar) OR a fresh KDJ cross (K crossing D within the last
   2 bars) — the direction of the flip/cross decides the side.
2. **RSI state**: recovering — RSI rose over each of the last 2
   bars after having been < `rsi_recover_below` (35) within the
   last 3 bars (mirrors turnaround sign 3), or crossed up through
   `rsi_mid` (50) — → ▲; rolling over — fell over each of the
   last 2 bars after > `rsi_rollover_above` (65, the mirror of 35),
   or crossed down through 50 — → ▼.
3. **Price action**: a SCORED event only (volume-gated, per the
   existing pa rules — light-volume patterns never count):
   bullish candle / fresh range break up / double bottom → ▲;
   bearish candle / break down / double top → ▼.
4. **Band behavior**: %B re-entry from below (previous bar %B < 0,
   latest ≥ 0 — mirrors turnaround sign 4) → ▲; fall back from
   above (previous %B > 1, latest ≤ 1) → ▼.
5. **Timeframe alignment**: all three timeframe biases agree —
   Bullish → ▲, Bearish → ▼.
6. **Divergence**: spent-gated bullish RSI divergence → ▲;
   spent-gated bearish → ▼ (the same `_div_live` gate as the
   warnings and the turnaround watch).

**Multi-timeframe rule (John's explicit requirement).** Every
family is evaluated on EVERY timeframe where it exists,
respecting the standing restrictions (KDJ weekly+daily only,
never the short timeframe; candlesticks and chart patterns
weekly+daily only; MACD flips, RSI, %B and structure on all
three). A family still counts only ONCE per side no matter how
many timeframes it fires on — timeframes must not inflate the
count. Breadth is recorded: per stock `align_detail` — for each
counted family, which side and on which timeframes it fired
(e.g. `{"momentum_turn": {"up": ["D"]}, "tf_align": {"down":
["W", "D", "4H"]}}`) — and per side a breadth figure =
how many of that side's counted families fired on 2 or more
timeframes (`align_breadth_up`, `align_breadth_down`).

**Out of scope.** Fundamentals and options/short-interest
positioning stay OUT of the counter (fundamentals keeps its own
verdict line; options confluence is unchanged).

**Storage.** `align_up`, `align_down`, `align_detail`,
`align_breadth_up`, `align_breadth_down` on each stock record in
ta_latest / ta_feed. Ledger snapshot added 2026-12-05 (John):
the same five fields ride on every ta_calls.jsonl row (CN
ledger likewise), so the December calibration can test the
counter against matured calls — the feed's three-edition window
was too short to calibrate from. Rows for the 2026-12-03 and
2026-12-04 editions were backfilled from the stored feed
editions (no-lookahead, the §23 pattern); editions before the
counter existed carry none.

**Major changes.** An event when either counter moves by ≥
`major_change_min` (2) between editions: "▲ alignments 1→3" /
"▼ alignments 2→0". Editions from before the counter (align
fields absent on either side) never fabricate an event.

**Tooltip wording** (popup and chat card, identical): the counted
families and their timeframes, plus breadth — e.g. "▲ 2: Momentum
turn (D); RSI state (W) · ▼ 1: Timeframe alignment (W, D, 4H) ·
Broad: 1 down family on 2+ timeframes".

**Config:** `counter` section in ta_config.json
(`rsi_recover_below`, `rsi_rollover_above`, `rsi_mid`,
`major_change_min`). Reuses the existing gates (volume gate,
divergence spent gate, recent-bars windows) — no parallel ones.

**Surfaces.** Popup: "▲ n · ▼ m" next to the call pill, with
the tooltip above; absent when the record carries no counter
fields. Chat card: the same chip next to the call, same tooltip
text as a title attribute. Report: the counts on each stock's
summary line. Cron message: "▲n ▼m" appended to the per-stock
one-line format, right after the call.

## 28. China watchlist + China TA edition (approved 2026-12-03; builds after §23/§24/§25)

**What John asked for:** a separate watchlist for China
stocks in the dashboard's China tier, with the SAME TA
analysis as the US Watchlist — the only engine difference
being the standing China rule (.SS/.SZ short timeframe is 2H,
never 4H) — and **Chinese translation for everything** on the
China TA surfaces.

**The list.** `~/workspace/stocks/watchlist_cn.json`,
`{"tickers": [...]}` — seeded 2026-12-03 with the four names
John has examined: 002049.SZ 紫光国微, 000158.SZ 常山北明,
002122.SZ 汇洲智能, 688825.SS 长鑫科技 (CXMT). Chat-managed
adds/removes exactly like the US Watchlist tab (no in-page
UI). 688825.SS is TA-ready now (daily/2H fine, weekly short)
but its fundamentals card needs 21 closed weeks — until the
Dec 18 close its tab row is PENDING, same treatment as ANT
on the US side.

**Dashboard tab.** The China tier gains a third group beside
Bottoms | Tops: "Watchlist 自选", neutral styling like the US
Watchlist pill. Data: `dump_cn_watchlist_dashboard.py`
(CN lookup pipeline per ticker: build_base_row →
enrich_fundamentals_cn → enrich_cn_rows) →
`dashboard_data_cn_watchlist.json`, feed global
`__BOLLINGER_CN_WATCHLIST__`. Same tables/cards/compare/
filters as the CN scan views (bilingual, Insiders + Holders
columns, no Short, no 13F), period toggle hidden, default
sort Score desc. Removals are instant (filter + push);
additions run the dump.

**China TA edition — separate everything.** Own state so the
US edition is never touched: `ta_latest_cn.json`,
`ta_feed_cn.json` (feed file `dashboard_data_ta_cn.js`,
global `__BOLLINGER_TA_CN__`), `ta_calls_cn.jsonl`,
`ta_trades_cn.jsonl`, reports under `ta_reports_cn/`,
delivery watermark `ta_last_delivered_cn.json`. Engine run
mode reads `watchlist_cn.json`. Universe = the list tickers
plus two index records, 上证综指 000001.SS and 深证成指
399001.SZ, which play the SPY/QQQ role: edition regime pair
(same regime logic), RS benchmark (rs20 vs 000001.SS), and an
"Indices 指数" section atop the CN TA popup. They are not tab
rows and carry no trader flag. (John first asked for
Shanghai only on 2026-12-03, then reversed the same evening —
the pair stands.) Every CN record carries `name` / `name_cn`
(from the CN fund row; `CN_STOCK_NAMES` covers the two indices
and 688825 while its fund row is PENDING), and every CN TA
surface shows the stock name under the code — popup block,
chat card, daily message, report (John, 2026-12-04).

**Engine parity, CN differences.** Everything the US TA has
applies unchanged: calls (weekly ×3, daily ×2, short ×1),
biases, highlights, warnings (downside/top/regime/divergence),
squeeze-up, turnaround watch + confirmation, buy/sell areas,
sell zones/triggers, alignment counter (§27), macro line
(§26 — same global edition-level line; per-stock notes: the
rates rule applies from the CN row's forward P/E; the named
US oil/dollar tickers simply never occur), monthly trend
(§23), Fib 61.8 (§24), CMF (§25), trader flags (§22 — the LT
variant's fv_pct leg never fires for CN, no fair value; the
💎 leg can), major-changes diff, learning review on the CN
ledger (same rules; the CN edition runs Mon–Fri, so its
review folds into the Friday CN run). Differences, all from
field absence rather than special cases: options are null
(no single-stock options exist for A-shares) so the popup
levels grid omits the wall row; short interest is absent so
squeeze-up rests on the bandwidth and volume-breakout paths;
prices in ¥; fundamentals verdict from the CN dashboard row
(same call-relative lean logic, CN positives/negatives).
**Sync rule (John, 2026-12-03, standing):** the CN edition
stays in sync with the US — every US TA fix, improvement or
display change applies to CN in the same pass. In particular
the 2026-12-03 display cleanup (§7 warning text trims, §11
sell-line reasons-only, §14 chip rules, §15 changed-line
filter) is inherited by the CN surfaces from the start: the
engine text is shared, and the CN renderers apply the same
strip/changed-line rules (with the Chinese renderings).

**Sync rule (John, 2026-12-03 — standing).** The China TA
edition stays in sync with the US edition permanently: every
US TA fix, improvement, or display change applies to the CN
edition in the same pass. The shared engine and renderer
logic make most changes inherit automatically — whoever makes
a US change verifies the CN inheritance and ports anything
the CN surfaces handle separately (CN renderers, translation
dictionary, CN report/message). The CN edition must never
silently lag a US change; if a change is US-only by nature
(e.g. options walls), the spec says so explicitly at the
change site.

**Bilingual — everything (John's explicit requirement).**
Every China TA surface is bilingual in the China tier's
established convention (English with Chinese under/alongside,
as in the CN dashboard rules): the CN TA popup, the CN chat
TA card, the CN daily TA message, and the CN report. This
covers ALL fixed and templated strings: section headings
(Major changes 主要变化, Warnings 警告, Squeeze-up 挤压向上,
Turnaround watch 反转观察, Buy/sell areas 买卖区域, Indices
指数), call words (Up 上涨 / Down 下跌 / Sideways 震荡),
bias words (Bullish 偏多 / Bearish 偏空 / Neutral 中性),
regime and macro lines, rationale fragments, warning texts,
turnaround signs, area reasons, trader-flag chips (BUY 买入 /
SELL 卖出 / BUY · LT 买入·长期), alignment counter labels,
earnings suffixes, the closing methodology line, AND every
tooltip — the chip/warning/wall/area explainers and the six
§18 explainer tooltips (call vote, biases, Monthly, CMF,
turnaround, macro) all render bilingually on CN surfaces.
Tickers, prices, dates and numbers stay as-is. The translation source
is a dictionary over the engine's templated fragments — the
CN renderers translate at render time; the stored CN edition
data stays language-neutral like the US data.

**Cron.** `watchlist-ta-daily-cn`, Mon–Fri 15:40
Asia/Shanghai (after the 15:00 A-share close; reads that
day's close). Steps mirror the US job: refresh the CN
watchlist dump + push; run the CN TA; holiday silence via
`ta_last_delivered_cn.json` as_of comparison; push the CN TA
feed; deliver the bilingual message in the US message's
format (header, regime, macro, major changes, warnings,
squeeze, turnarounds, trader flags, buy/sell areas, one line
per stock, report link, closing line with "2H ×1"). Friday's
run also runs the CN learning review on `ta_calls_cn.jsonl`.

**Built 2026-12-03 (evening, on John's ask to run it now).**
Engine `--cn` mode (`ta_watchlist.py`, `ta_review.py --cn`),
`ta_i18n_cn.py` (translation dictionary, render-time,
language-neutral stored data), `build_ta_message_cn.py`,
`ta_chat_card_cn.py`, `dump_cn_watchlist_dashboard.py`.
First edition 2026-12-03, as_of 2026-12-02: 002049.SZ Down,
000158.SZ Up, 002122.SZ Up, 688825.SS Down (SELL flag),
regime 上证综指 Down · 深证成指 Down. Both feeds pushed
(`dashboard_data_cn_watchlist.js`,
`dashboard_data_ta_cn.js`); dashboard edit (CN Watchlist tab
+ CN TA popup) dispatched for John's one-tap Update; cron
`watchlist-ta-daily-cn` created (first run Fri 2026-12-04
15:40). US-untouched proof passed (40 stored US records'
fund_assessment identical, regime-flag logic identical on
all 48 combos, US state files byte-identical).
> **Known data lag (found 2026-12-03, needs John's call):**
> Yahoo serves the latest A-share *daily* bar with a NaN
> close (volume present) — the close only appears in the
> daily series a day later — while the weekly and 1h bars
> carry the current close (Dec 3 close 002049.SZ ¥53.99 is
> in the weekly bar and the last 1h bar). So a 15:40 CN TA
> run reads daily/weekly as of T−1 while the 2H frame is
> current: the first edition is as_of Dec 2 although Dec 3
> closed hours earlier. Filling the daily close from the
> hourly bars would be an engine change, not done in this
> build; the edition is honest about its as_of.

## Appendix A — config key index

Every key in `ta_config.json`, and where this spec covers it:

| Key | § |
|---|---|
| `weights` (weekly/daily/4h) | 4, 16 |
| `bias_cutoff` | 3 |
| `call_cutoff` | 4 |
| `rsi_strong`, `rsi_mild`, `rsi_weak` | 3, 16 |
| `pct_b_threshold` | 3, 16 |
| `vol_confirm_threshold`, `vol_confirm_points` | 3, 14 |
| `kdj_period`, `kdj_points`, `j_high`, `j_low` | 2, 3, 7, 14 |
| `pa_structure_points` | 3, 10 |
| `pa_candle_points`, `pa_chart_points`, `pa_gap_points` | 3, 10 |
| `pa_candle_vol_min` | 3, 10 |
| `pa_double_tol_pct`, `pa_double_min_bars`, `pa_break_atr_mult` | 10 |
| `pa_gap_atr_mult` | 10 |
| `pa_fvg_min_width_atr`, `pa_fvg_displacement_atr`, `pa_fvg_lookback`, `pa_fvg_near_atr_mult` | 10, 11 |
| `pa_div_rsi_min`, `pa_div_recent_bars` | 10 |
| `pa_div_spent_atr_mult`, `pa_div_spent_floor_pct`, `pa_div_spent_cap_pct` | 7, 9 |
| `pa_top_extension_atr` | 7 |
| `sr_near_atr_mult` | 6, 10, 12 |
| `trigger_danger_atr_mult` | 6, 14 |
| `opt_wall_near_pct` | 12 |
| `wall_touch_display_cap` | 13 |
| `wall_break_vol_min` | 13 |
| `earnings_window_days` | 5 |
| `rs_threshold_pct`, `rs_points`, `rs_chip_pct` | 3, 14 |
| `sma200_points` | 3 |
| `score_band_floor_pct`, `score_band_atr_mult` | 16 |
| `trader_min_rr`, `trader_min_rr_sell`, `trader_expire_days`, `trader_lt_fv_pct` | 22 |
| `monthly_ema_fast`, `monthly_ema_slow` | 23 |
| `fib_ratio`, `fib_near_atr_mult`, `fib_confluence_pct`, `fib_weekly_weeks`, `fib_daily_days` | 24 |
| `cmf_period`, `cmf_deadband` | 25 |
| `macro` (tickers, `vix_calm`, `vix_elevated`, `curve_lookback_bars`, `fwd_pe_rates`, `oil_tickers`, `dollar_ticker`) | 26 |
| `counter` (`rsi_recover_below`, `rsi_rollover_above`, `rsi_mid`, `major_change_min`) | 27 |

## Appendix B — literals in code (NOT config keys)

Values a rebuild must take from the code, since config does not carry
them: fractal pivot window 5/5; tactical S/R = 20-bar extremes
excluding the last bar, shelf S/R per §39 (literals in
`sr_levels.py`); timeframe minimum 30 bars; RSI extreme 30/70 (§14 rule 1);
volume tier-2 bar 2.0; ATR-extreme rank ≥ 90; KDJ J scoring legs
±0.5; sell-area J ≥ 90 and 3% zone approach (§11); squeeze short
interest ≥ 10% / ≥ 3 days and bandwidth rank ≤ 25; downside risk
weights 2/3/2/1/1 and fundamentals boosts 2/1/1/1; fundamentals dollar
bars ($5M / $25M / $100M, fv −20% / +30%, turnaround quality
fv ≤ −25%); `oi_extreme` share 0.05; thin chain 5,000 OI; confluence
1%; `WALL_LEVEL_BARS` 63; fib: fewer than 10 bars in the
lookback window → no level for that timeframe (§24); the live
monthly cutoff drops bars in the current US-Eastern calendar
month, so a month's bar lands the morning after it closes
(§23); accuracy window = last 20 matured calls;
learning-loop `MIN_BUCKET` 15 / `MIN_GAP` 25 / `MAX_CHANGES` 2 and
its bounds table (in `ta_review.py`); CMF extreme-pill threshold
|CMF| ≥ 0.25 in both renderers (§25).

## 29. RS 3-month read (approved 2026-12-08)

Annotation + ledger label ONLY, never a vote — the existing 20-day RS
leg in the daily bias (±0.5pt at |RS| ≥ 8%) is unchanged. Fields per
record: `rs_3m_pct` (63-trading-day excess return vs the edition
benchmark — SPY US, 000001.SS CN — in percent), `rs_dir`
(rising/falling: price/benchmark ratio vs its 50-day mean),
`rs_state` (leader = excess > 0 and rising; laggard = excess ≤ −10%
and falling; else neutral). Displayed on the report bias line and the
TA popup (highlight only at extremes: leader green, laggard red,
otherwise muted); snapshotted on every ledger row (`rs_3m_pct`,
`rs_state`) so calibration can test whether Up calls with rising RS
did better. Promotion to any gate/vote requires that evidence +
John's decision.

## 30. Estimate revisions — ledger label only (approved 2026-12-10)

Annotation/ledger label ONLY: no vote, no gate, no trader-flag
change, no chat/dashboard display change in this pass. Every new
`ta_calls.jsonl` / `ta_calls_cn.jsonl` row (shared ledger builder;
CN inherits in the same pass per §28 sync rule) snapshots
`est_rev_pct` / `est_rev_up` / `est_rev_down` / `est_rev_state`
from `bollinger_scan.fetch_estimate_revisions` (same-day cached):
current-fiscal-year (0y) EPS consensus % change over 90 days,
analyst up/down revision counts over 30 days, state up > +2% /
down < −2% / flat within ±2%. Failure or thin coverage (incl.
SPY/QQQ and CN index records) writes explicit nulls and never
breaks the TA run. Purpose: calibration can test whether calls
with rising estimates did better. Promotion to any gate/vote
requires that evidence + John's decision.

## 31. Benchmark-relative call scoring — reports only (approved 2026-12-10)

Absolute accuracy (§16) stays primary and remains the chat headline.
Relative scoring exists so calibration can separate stock-picking
skill from regime tailwind: in a falling market most Down calls are
absolutely correct without any edge. No vote, gate, trader-flag or
learning-loop parameter reads it.

For every matured ledger row, excess return = the stored
`move_5d_pct` minus the benchmark return over the exact same
entry/exit bar dates absolute scoring used (entry bar on/just
before `as_of`, exit 5 trading bars later; benchmark bars must
exist on those exact dates — no stale-bar substitution, no
lookahead). Benchmarks: SPY primary + QQQ secondary (US),
510300.SS CSI 300 ETF (CN — Yahoo 000300.SS index history is
broken, as in the signal scorecard). Fields on the row:
`rel_benchmark`, `rel_entry_date`, `rel_exit_date`,
`rel_bench_ret_pct`, `rel_excess_pct`, `rel_correct`, `rel_regime`
(plus `rel2_*` for QQQ). Benchmark fetch failure writes explicit
nulls, notes errcount, retries next run, never breaks the TA run.

Relative hit: Up if excess > 0; Down if excess < 0; Sideways if
|excess| ≤ the call's stored ATR-scaled `score_band_pct` (legacy
fallback 1% — the same band absolute scoring uses). The primary
benchmark's own calls (SPY vs SPY ≡ 0) are stored but excluded
from summaries. `rel_regime` is the edition regime pair
(SPY/QQQ US, 000001.SS/399001.SZ CN) evaluated point-in-time at
the entry bar with the market-regime EMA50 rule: both Up → Up,
both Down → Down, else Mixed, incomplete pair → null.

Reporting: TA report and `ta_review.py` log/JSON carry a
benchmark-relative section — overall, by call direction, by
regime at call (QQQ overall/by-call secondary) — each cell n,
distinct edition dates, hit rate, mean/median excess; cells with
n < 15 or < 5 distinct dates are marked not conclusive (clustered
evidence, §16). Existing matured rows are backfilled by
recomputation from price history (`python3 ta_relative.py`);
CN inherits via shared code per §28 sync rule.

## 32. Context-complete ledger labels (approved 2026-12-10)

Annotation/ledger labels ONLY: no vote, gate, trader-flag, call,
chat, report-headline or dashboard display change. Every new
`ta_calls.jsonl` / `ta_calls_cn.jsonl` row (shared builder in
`main()`; CN inherits in the same pass per §28 sync rule) carries
point-in-time non-TA context beside the alignment tally (§27) and
estimate revisions (§30), so combinations (call + company + price
+ revisions) can be tested at calibration instead of each signal
alone. Promotion of any label to a gate/vote requires that
evidence + John's decision.

Fields: `score`, `score_na`, `score_tier`, `value_verdict`
(cheap/fair/expensive/shrinking/n/a as stored), `growth_state`
(growing/flat/shrinking on the growth pill's ±2% revenue band),
`revenue_growth`, `trap_count`, `opp_count`, `trap_flag`,
`opp_flag`, `buy_area`, `sell_area`, `trader_flag`
(buy_lt/buy/sell/none; null for indices), `trader_lt`, `regime`
(edition pair states, e.g. `{"SPY": "Down", "QQQ": "Down"}` /
`{"000001.SS": ..., "399001.SZ": ...}`), `regime_conflict`,
`earnings_in_days` (full next-earnings distance, not just the
≤7d display window), `fv_pct` (US; CN null), `undervalued`,
`high_debt`, `squeeze`, `burning_cash`, `diluting`,
`context_as_of`, `context_data_as_of`.

Sources and as-of handling: company/price fields come from the
watchlist enrichment row `fund_assessment` already reads
(`dashboard_data_watchlist.json` / `dashboard_data_cn_watchlist.json`)
— no new downloads. The CN dump runs immediately before the CN TA
cron, so CN context is same-close; the US dump refreshes
Wed/Fri/Sun, so a US edition can carry fundamentals from an
earlier session. That lag is explicit, never hidden:
`context_as_of` is the dump's `check_date` and
`context_data_as_of` its `as_of` stamp. No lookahead: the dump
always predates the TA run that reads it. Area tags, trader flag
and regime come from the TA record/edition itself (trader flag
and regime finalize after those layers run; the ledger write is
deferred to that point). Earnings distance reuses the cached
`fetch_next_earnings` date list from `analyze_ticker`. Indices
(SPY/QQQ, CN pair) carry explicit nulls for fund/earnings/trader
fields; area and regime labels still apply. A missing fund row
(pending name) or any fetch/compute failure writes explicit
nulls, notes errcount, and never breaks the TA run. `squeeze`
is null on CN rows (not computed in CN enrichment).

Reporting: `ta_review.py` log/JSON carry context splits by
`value_verdict` and score tier (`score_na` rows bucket as n/a;
pre-§32 rows excluded) — n, distinct edition dates, absolute
and benchmark-relative hit rates, cells with n < 15 or < 5
distinct dates marked not conclusive. No learning-loop
adjustment reads the splits.

## 33. Card-back TA for all dashboard cards (John, 2026-12-10)

Every dashboard card flip (US+CN; Bottoms/Tops/Watchlist/special
views; desktop popup, mobile cards, compare cards) shows that
stock's CURRENT TA on the back — same data and layout as the
watchlist TA popup. Pros/cons call-outs and card-back news are
scrapped; the news pull is stopped (the watchlist dump schedule is
kept). Card TA is current-only: no 3-edition history and no
changes diff on the card back (the watchlist TA popup keeps its
3-day history).

Backend: `ta_cards.py --region us|cn [--force] [--workers N]`
writes `dashboard_data_ta_cards.json` /
`dashboard_data_cn_ta_cards.json` (feed globals
`__BOLLINGER_TA_CARDS__` / `__BOLLINGER_CN_TA_CARDS__`), shape
`{region, generated_date, as_of, market_regime, macro, stocks:
{TICKER: feed-style record}}` with the same projection keys as a
ta_feed edition stock plus `as_of`/`warning`/`warnings`/`squeeze`.
Universe = union of tickers across all current dashboard dumps for
the region; fundamentals row prefers the watchlist row, else the
main-view row. Reuse first (John, 2026-12-10): watchlist records
are seeded from the current daily TA feed and never recomputed
here; dashboard row fundamentals and the info/options/earnings
caches are reused; existing card records are preserved
incrementally. Only missing outside-watchlist names are analyzed
initially, and stale outside-watchlist records on a scheduled
refresh. A failed refresh keeps the previous good record
(`stale_preserved`); a name with no record gets an explicit
no-data stub. Trader flags display as on the watchlist TA but are
display-only here — no paper trades open for non-watchlist names,
and this script never writes ta_latest/ta_feed, the calls ledger,
the paper-trade ledger, or the wall ledger (wall touches attach
read-only).

Refresh cadence: outside-watchlist TA updates ONLY on existing
scheduled dashboard pulls — the weekly/monthly/intramonth Tops
crons and the last Saturday special scan (cluster) run
`ta_cards.py` before the feed push. No new daily cadence.
Same-day reruns are incremental (missing tickers only), so the
special-scan run fills special-only names without redoing the
universe. CN mirrors US in the same pass per §28 (2H, ¥, bilingual
names/labels).

## 34. Friday watchlist AI opinion (John, 2026-12-10)

Watchlist only (US+CN, §28 sync), plus the index pairs SPY/QQQ
(US) and 000001.SS 上证综指 / 399001.SZ 深证成指 (CN) (John,
2026-12-11): every Friday Strider judges buy/sell/hold for
each watchlist stock from data already on disk — no new network
pulls. US runs Friday after the TA edition and watchlist dump; CN
Friday after the CN TA edition. Pending/no-data names are judged with
their insufficient-data context stated; indices carry no company
fundamentals and are judged on TA/macro only (packet
`data_note`: "index — no company fundamentals").

Backend: `ai_opinion.py --region us|cn --packet-out PATH` builds a
compact packet from `ta_latest[_cn].json` + the watchlist dump +
special-scan dumps (cluster/capitulation/pullback/squeeze) where a
ticker appears: price/as_of, call/vote/biases, trader flag/area/
warnings/turnaround, levels, RSI/KDJ state, CMF/quiet, RS, monthly
trend, alignment, earnings, options walls/max pain (US), score/
value/growth, valuation/FV, fundamentals positives/negatives,
estimate revisions, insider/13F/cluster (CN holders/northbound),
regime/macro. No raw tip/health blobs.

Judgment format (John-approved NVO mock): "Strider opinion · HOLD ·
medium conviction" + a 2–3 sentence reason balancing valuation/
fundamentals vs trend/flow, ending with what would change the
verdict (buy trigger/pullback and sell invalidation levels); main
risk as a short phrase. Hold is allowed when neither buy nor sell
is honest. CN reason/risk are bilingual (`reason_zh`/`risk_zh`
required) and render bilingual — English first, Chinese under it,
for reason and risk alike (John, 2026-12-11; the renderer
previously showed Chinese only). Missing zh shows English only;
missing English shows zh. CN packet instructions state the macro
line's US VIX is S&P implied vol — US/global risk context only,
weighted lightly for A-shares, never primary evidence for a CN
verdict (John, 2026-12-11; same wording in the CN Friday and
material-change cron bodies). US instructions untouched.

Friday headline check (John, 2026-12-11 — US only): at Friday
packet build only, `ai_opinion.py --packet-out PATH --headlines`
checks each ticker for major company-specific headlines from the
past week, reusing the dormant `news.fetch_candidates` (Yahoo via
yfinance, 7-day window, junk pre-filter; no new fetch code). One
line per ticker at most, and only when a tier-0 candidate exists —
the company is named in the TITLE itself and the title carries an
impact keyword (guidance, regulatory action, M&A, ...). The
title-mention bar matters because the packet line shows the title
only; a summary-only mention (e.g. a Heico story naming Boeing)
would present another company's headline as this ticker's. If
nothing qualifies, the packet carries nothing for that ticker — no
padding. Headlines never override TA/fundamentals; they may only
tip a close call or add a risk line to the reason. The check runs
at Friday generation only — never daily, never in the
material-change detector (store/detect rebuild the packet without
headlines, so no network happens outside Friday generation), and a
failed fetch degrades to no line, never a failed packet. CN has no
headline check: Yahoo carries no usable A-share company news
(verified 2026-12-11 — zero candidates across five watchlist
names), so the CN packet is built without `--headlines`. Verified
live 2026-12-11: US packet 41 tickers, 17 with a headline line
(e.g. NVDA export-controls statement, ORCL earnings + target
cut); SPY/QQQ had no qualifying item that week.

Packet audit (John, 2026-12-11): the packet now carries every
judgment-relevant field already on disk — short % of float + days
to cover (TA record first, watchlist row fallback), Health legs
(`health_dots`, the 7 legs in ROIC·Margins·Cash·R40·Growth·
Leverage·Dilution order, g/a/r/null), own-history P/E (`pe15y` /
`pe15y_vs`), last-3-quarter earnings surprises, EBITDA margin +
margin trend, Rule of 40 (+ FCF variant), fair P/E + FV growth,
PEG read, debt/equity, interest coverage, cash runway, 3y share
change, opp/trap counts, analyst count/mean, market cap, put/call
volume ratio, Bollinger band levels + distance to lower band,
latest-day move, buyback flag, insider average bought price +
buy dollars, weekly KDJ + J-extremes, RS direction/state, monthly
MACD, alignment breadth counts, Bollinger bandwidth percentile,
trigger danger, trader note + LT variant, per-ticker macro notes,
major changes, near/confluent Fib 61.8% level, unfilled bullish
FVG below (daily first, else weekly), the options-implied move
(§12), shelf S/R detail (§39: `levels.sr` — kind, zone lo–hi,
next level each side, broken levels, ATH/ATL distance,
monthly-extension marks) and level strength from shelf
evidence (`levels.support_strength` / `resistance_strength` —
score label, touches, weeks in band, test episodes; the
packet instructions tell the judge to weigh it when picking
buy triggers and invalidations — a strong shelf support is a
likelier bounce point and a cleaner invalidation, a weak,
monthly-extended or broken level deserves a wider margin or
the next level). Raw tip/health blobs stay out by design.

Full price action in packet (John, 2026-12-11): `price_action`
{weekly, daily} carries swing structure (+flip), candlestick
kind, chart pattern (kind, neckline — double-pattern
counter-pivot or broken range bound, carried on the engine
record from this date — fresh-break flag), gap (direction,
held/filled, size in ATRs, likewise carried from this date),
RSI divergence, FVG zones both sides incl. virgin zones
and filled %, and break of structure (`bos`: dir/kind/level/
bars_ago/fresh/volume_confirmed, §10 — added 2026-12-11);
`volume_confirmed` mirrors the engine volume
gate (false = light-volume display-only, weigh less). Before
this the packet carried only structure_daily /
divergence_daily / fvg_below, and the 2026-12-11 CELH BUY
cited none of its location evidence (range-top shelf
resistance, extreme call wall overhead, max pain below, FVG
supply above). Packet instructions now require the reason to
name the strongest material evidence AGAINST the verdict —
wall/max pain on the wrong side, buying into shelf
resistance / selling into shelf support, opposing price
action — with conviction reflecting that balance; approved
format unchanged. Annotation/packet-input only.

Market breadth (John, 2026-12-11): packet-level `breadth`
{as_of, pct_above_50d, advancing, declining, unchanged,
universe, with_data} — % of the monitor universe above its 50-day
average plus advance/decline on the latest close, US 530 names
(518 index constituents + 12-name scan watchlist, minus SNDK) /
CN CSI 300, from daily closes via the shared history cache
(2y/1d, chunked like the scans) — the same Yahoo source, no new
source. Friday packet build only (`--breadth`); store/detect
never pay it. A cold session cache downloads the universe (~1
min Friday morning; warm cache ~2s). `as_of` is the most common
last bar date in the data, so if Yahoo's bulk endpoint lags the
latest close the packet labels breadth a session stale rather
than pretending it is current (observed 2026-12-11: US breadth
as_of Dec 9 while the TA edition was Dec 10; CN as_of Dec 10).
Weight it for index calls, lightly for single names. Verified
live 2026-12-11: US 55.9% above 50d (258a/267d), CN 46.3%
(198a/93d).

Short-interest trend (John, 2026-12-11): `short_interest_history
.jsonl`, append-only, one row per ticker per fetch date {date,
ticker, short_pct, days_to_cover}, written by the TA run from
the values it already fetches (fetch_frames — the single writer;
deduped per ticker/date; never raises). The packet carries
`short_pct_change_pp` (change in short % of float vs ~3 months
ago) + `short_pct_base_date` + `short_lookback_days` (the actual
span). Base is the snapshot nearest 90 days before the latest,
or the earliest held when that is at least 14 days back; null
until two snapshots span ≥ 14 days — Yahoo short interest
updates on settlement cycles, so a shorter span is noise, and a
single reading has no trend. Seeded 2026-12-11 from that day's
TA edition (37 rows); the trend first becomes non-null once
history spans 14 days (~Dec 25). SPY/QQQ/GOOG have no short
value in this edition (Yahoo returns none), so their trend stays
null until Yahoo supplies one. Annotation + packet input only.

Store: `ai_opinion.py --region us|cn --input PATH` validates exact
coverage — watchlist + index pair (US 39+SPY/QQQ, CN 13+上证综指/
深证成指; unknown/missing/empty reason rejects the whole
store, prior feed preserved) and atomically writes
`dashboard_data_ai_opinion.json` /
`dashboard_data_cn_ai_opinion.json` (feed globals
`__BOLLINGER_AI_OPINION__` / `__BOLLINGER_CN_AI_OPINION__`), shape
`{region, generated_date, as_of, opinions:{TICKER:{verdict,
conviction, reason, reason_zh, risk, risk_zh, price, as_of}}}`.
Before the first Friday the feed is the empty shape
(`generated_date: null, opinions: {}`) and the display hides.
Each store appends to `ai_opinions.jsonl` (idempotent per
region/generated_date/ticker) for later scoring.

Annotation only: the opinion never changes TA calls, trader flags,
or any rule-based ledger. Display: near the top of the watchlist TA
popup and the watchlist card-back TA only — never Bottoms/Tops/
special cards; index opinions (both regions) render in the TA
popup's Indices section. Index opinions are excluded from scoring
(SPY vs SPY meaningless; 上证/深证 vs the 510300.SS benchmark
near-meaningless for the indices themselves). The Friday opinion
stays visible every day through the week until the next Friday
replaces it; visibility is not tied to the daily TA edition date,
and the generated/Friday date is shown small so its age is clear.
Feed freshness: 10-day threshold, no alert before the first
scheduled Friday (2026-12-11).

Frontend note (2026-12-11, index opinions): both TA popup
renderers show the opinion box in their Indices section (US
SPY/QQQ, CN 上证综指/深证成指); no feed-loading change was needed
(`VIEW_FEEDS` already includes the opinion feed, `opinionEl` reads
the feed global). No card-back surface: indices have no dashboard
cards, so the Indices section is their only opinion surface. CN
opinions render bilingual (English reason first, Chinese under;
same for risk).

## 35. Momentum-icon tracking (John, 2026-12-10)

The displayed 1–5 🏃 strength is now scored, not just shown.
`momentum_strength.py` is the backend copy of the exact frontend
formula (§ price-bar promotion note): Up/Down only, Sideways null;
weekly ×3 / daily ×2 / short TF ×1 (CN 2H under the historical
`4h` key); bias full weight, MACD sign + clamp((K−D)/20) +
clamp((RSI−50)/25) at half weight, normalized by available maximum;
≥0.65→5, ≥0.45→4, ≥0.30→3, >0.15→2, else 1. Fields
`momentum_norm`/`momentum_icons` ride TA records, feed and card
projections and are snapshotted on every new US+CN ledger row.
Existing ledger rows were backfilled from their own snapshots only
(no lookahead, scored fields preserved, idempotent). `ta_review`
and evidence alerts split by icon count and norm bucket with n,
distinct dates, absolute + relative hit rate and mean/median
excess; n<15 or <5 dates is not conclusive. Annotation/scoring
only — no call, vote or display-formula change.

## 36. Insider average bought price / whale fallback (John, 2026-12-10)

US `fetch_insider_dollars` now also saves same-90-day-window
`insider_buy_shares_3m`/`insider_sell_shares_3m` and
`insider_avg_buy_price_3m = buy_dollars/buy_shares` (sell average
symmetric, display buy only); zero buys → null average. Cache kind
is `dollars_v2` so pre-field cached dicts cannot hide the fields.
`insider_dollars_partial` (Yahoo 150-row cap) is preserved. CN
Eastmoney executive disclosures aggregate the same window into
`cn_insider_buy_value_3m`, `cn_insider_sell_value_3m`,
`cn_insider_buy_shares_3m`, `cn_insider_sell_shares_3m`,
`cn_insider_avg_buy_price_3m` (¥; cache entries lacking the field
refetch once). TA/feed/card records normalize both regions to
`insider_avg_buy_price_3m`, `insider_buy_dollars_3m`,
`insider_net_dollars_3m`, `insider_buy_shares_3m`,
`insider_dollars_partial` (CN values are ¥ despite the field
names). Whale display gate: cluster-buying average first;
otherwise insider average only when net insider value > 0 AND buy
value ≥ 1M local currency, labelled 🐋 Bought $X (CN ¥/bilingual).
This supersedes the earlier "no whale without a cluster event"
note. Annotation only.

## 37. Sector relative strength (John, 2026-12-10)

Annotation + ledger label only, no vote/gate. Contract fields
exactly `sector_rs_pct`, `sector_rs_rising`, `sector_benchmark`
on TA records/feed/card projection, snapshotted on new ledger
rows. US: stock 63-trading-bar return minus SPDR sector ETF
return (Technology XLK, Financial Services XLF, Healthcare XLV,
Consumer Cyclical XLY, Consumer Defensive XLP, Energy XLE,
Industrials XLI, Basic Materials XLB, Utilities XLU, Real Estate
XLRE, Communication Services XLC; GICS aliases accepted);
`sector_rs_rising` = stock/ETF RS line above its 50-trading-day
(10-week) average. Exact common dates, truncated at `as_of`;
unknown/missing sector → nulls. Existing rows backfilled
no-lookahead from current dashboard sector + price history.
CN gap (explicit, not fabricated): Yahoo history for CSI sector
indices returns zero/one bar and available A-share sector ETFs are
narrow subsectors, not honest broad-sector benchmarks for the
stored sector field, so CN fields are null until a reliable
benchmark history exists. Review/evidence split leader
(pct>0 + rising) / laggard (pct≤−10 + not rising) / neutral and
by benchmark, not-conclusive below n≥15 + ≥5 dates.

## 38. AI opinion material updates + scoring (John, 2026-12-10)

Friday full refresh (§34) plus material-change updates only; no
daily full refresh. Opinion schema adds optional numeric
`buy_trigger`/`sell_invalidation` (positive/finite when present;
CN bilingual unchanged) and a stored `context` snapshot (TA call,
trader flag, earnings date, estimate-revision pct/state, price,
as_of). Packets include `prior_opinion` per ticker.
`ai_opinion.py --region us|cn --detect-material` compares stored
context vs current packet and outputs affected tickers+reasons;
triggers only: earnings date change or earnings passed, trader
flag change, price crossing stored buy_trigger/sell_invalidation,
estimate-revision state change or |pct change| ≥5 points, TA call
change. The detector generates no opinions.
`--partial-input PATH --tickers A,B [--date] [--reason]` replaces
only affected tickers (exact coverage validated, unknown/missing
rejected, prior feed preserved), preserves the original Friday
`generated_date`, stamps per-opinion `updated_date`/
`update_reason`, and appends ledger rows idempotently per
region/ticker/opinion-date/reason.
Scoring: `ai_opinion.py --score` writes `ai_opinion_scores.json`
+ `ai_opinion_scorecard.md`. Buy/Sell/Hold at 5/20 trading days
vs SPY (US) / 510300.SS (CN), exact entry (`as_of`) and exit bars
for stock and benchmark, no stale substitution. Index opinions
(SPY/QQQ, 000001.SS/399001.SZ) are never scored — SPY vs the SPY
benchmark is meaningless, QQQ vs SPY answers a different question
than the opinion asked, and 上证/深证 vs 510300.SS is
near-meaningless for the indices themselves (John, 2026-12-11). Buy hit excess>0,
Sell hit excess<0, Hold hit |excess|≤1%. Compared with the same
ticker/date rule TA call (Up≈Buy, Down≈Sell, Sideways≈Hold):
agreement, AI-only wins/losses, rule-only wins/losses, by
verdict/conviction/region/horizon. Friday and material updates
are separate point-in-time opinions, deduped by
region/ticker/as_of (latest wins) so same ticker/date never
double-counts. Evidence cells alert only at n≥15 + ≥5 dates.

## 39. Shelf support/resistance — full replacement (John, 2026-12-11)

John: the old 20-bar daily swing S/R is "very inaccurate".
Support/resistance are now the **nearest decently strong weekly
consolidation shelf** each side, everywhere: record
`support`/`resistance` (shelf centers), `sr_near`, buy/sell
areas (§11), downside-warning support leg (§7), squeeze trigger
(§7), trader-flag SELL geometry (§22, shadow-scored), chart
range break (§10), turnaround confirmation (prior edition's
support), Fib/wall confluence targets (§§12/24), major-change
crosses, opinion packet (§34), chat/report level lines, price
bar + Levels boxes (§18), card-back TA (§33). `sell_zone` was
aligned to the shelf resistance band later the same day (§6);
`sell_trigger` is unchanged (tactical daily invalidation). Old 20-bar levels
ride as `support_tactical`/`resistance_tactical` for shadow
scoring only; never displayed. US+CN identical method (§28
sync; ¥, 2H short TF unchanged). Prototype + ground truth:
`sr_shelf_prototype.md` v1–v5 (CELH range bounds ≈27/≈34, VZ
48.88 first + 51.43 band next, NOW broken ≈81 / resistance
≈158 / monthly support zone 69.78–71.19, NVO zones containing
36.13/50.50, QQQ resistance zone containing 702.85, CRM
shelf-first, NEXT support 6.04). Production: `sr_levels.py`,
ported exactly.

Algorithm (literals in `sr_levels.py`, not config):
- Weekly bars Yahoo `period=max`, split-adjusted; shelves from
  the last **156 completed weeks** (3y; in-progress week
  dropped). Fractal pivots 2/2 pooled highs+lows, greedy
  clustered within 2% of running band mean; zone = center ±1%.
- Shelf score = touches×2 + min(weeks closing in zone,24)/3 +
  recency 1 (touched ≤26w) + zone-test episodes (approach and
  ≥3% reversal within 4w, capped +3) + 2 band confluence
  (shelf within 2% of a qualifying band). **Bar 6.0**; nearest
  clearing candidate each side, **no distance cap**; at-price
  shelves (zone contains price) are not S/R. Layered: nearest +
  next distinct level (≥1.5% away) each side.
- Other candidates: unfilled weekly gaps ≥4% (edge nearest
  price is the level, score 5+gap% capped 12; gaps count —
  John confirmed); big-move origins (≥35% from a pivot ≤52w
  ago, no base since — suffix episode <8w; fast ≤10w origins
  run-through-skip shelves between price and origin, slower
  ≤16w origins are layered candidates only); ATH/ATL when
  within 25% of price (score 10); Bollinger bands (weekly/
  monthly 20 upper/lower, mid bands never) **only when the
  middle band is flat+neutral** — flat = |20-SMA change| ≤2%
  over 8 completed weeks / 4 completed months, neutral = %B in
  [0.25,0.75] — and respected ≥3 episodes; the gate also
  applies to the shelf band-confluence bonus.
- **Range override:** ≥26w suffix episode, closes in a ≤45%
  band, start/end within 15%, ≥2 tests of each bound → S/R are
  the bound clusters; interior shelves skipped; next levels
  beyond the bounds from normal candidates.
- **Broken levels:** nearest formed shelf across price with ≥4
  of the last 8 weekly closes on the old side is labeled
  broken support (overhead) / broken resistance (below);
  the next real shelf beyond is the S/R on that side.
- **Monthly extension:** a side with no qualifying weekly
  level switches to monthly bars (last 120 completed months):
  swing clusters (monthly lows/highs, greedy 2%, span cap 4%,
  zone ±1%, touches as episodes ≥2 months apart), unfilled
  monthly gaps ≥4%, monthly big-move origins, ATH/ATL uncapped
  last resort. Score = episodes×2 + min(months in zone,24)/3 +
  test episodes capped +3; **bar 5.0**. Cluster traded >3%
  beyond after last touch is broken/interior, skipped (re-touch
  revalidates). Extended levels marked `monthly` with
  `formed`/`age_years`. In-window weekly levels never
  overridden.
- ATH/ATL from the full weekly series with week-of dates and
  `first_bar` (truncation honesty); `ath_dist_pct`/
  `atl_dist_pct` vs price.
- Record `sr {mode, support, resistance, next_support,
  next_resistance, broken_support, broken_resistance, ath,
  ath_week, ath_dist_pct, atl, atl_week, atl_dist_pct,
  first_bar}`; Level = `{lo, hi, center, kind, score,
  evidence, dist_pct, touches, weeks_in, tests, last_touch,
  monthly, age_years, formed}`. Kinds: shelf / gap / band /
  range lower bound / range upper bound / big-move origin /
  ATH / ATL / ATH / big-move origin / broken support / broken
  resistance. Flows into feed editions + card feeds; stubs and
  pre-2026-12-11 editions carry null/absent `sr` and render as
  before. Unusable long history (<12 weekly bars or fetch
  failure): `sr` null, tactical levels stand in as
  support/resistance so no consumer sees a hole.
- Display (§18): price-bar markers at shelf centers; levels
  beyond ±40% of price are dashed off-scale end labels (far-wall
  rule); broken levels use the broken striped treatment;
  Levels boxes show zone lo–hi, kind tag, monthly mark + age,
  next/broken lines, ATH distance. Tactical levels never shown.
- **Calibration break:** ledger rows keep recorded levels; the
  new definition applies going forward only. Calibration
  splits pre/post 2026-12-11; flag geometry judged live-vs-
  shadow (§22). Impact on the 2026-12-10 editions reproduced
  exactly from the prototype: US buy areas 6→4, sell areas
  +AMD, flags VZ SELL lost / AXP SELL gained; CN buy areas
  0→1, sell areas +688825.SS, 3 of 4 SELLs lost. First values
  land CN Fri 2026-12-11 15:40, US Sat 2026-12-12 06:45;
  card-back outside-watchlist on existing scheduled pulls.

## 40. CLI strictness + rerun idempotency (2026-12-12)

Incident 2026-12-11: `ta_watchlist.py --help` ignored the flag and
ran the full US edition over the previous close, appending 40
duplicate ledger rows (removed by hand) and a duplicate feed
edition that later pushed the real Dec 10 edition out of the
3-edition window (restored from feed-repo history). Root causes:
the entry point only special-cased `--ticker`/`--cn` and fell
through to `main()` on anything else, and every dedupe key used
`run_date` (calendar day) instead of `as_of` (data session).

- **Strict CLI** (`parse_cli`): exactly three forms run anything —
  no args (US edition), `--cn` (China edition), `--ticker TK`
  (lookup, no state writes). `--help`/`-h` prints usage, exit 0.
  Anything else (unknown flag, missing/extra arguments) prints
  usage to stderr and exits 2 without running. Cron bodies use
  only the no-args and `--cn` forms; chat lookup uses `--ticker`.
- **Ledger idempotency**: prediction-ledger rows are keyed
  `(as_of, ticker)` — one call per ticker per session. A re-run
  over the same close, same day or later, refreshes the
  still-unscored row in place (keeping the original edition
  `date`); a scored row is history, never rewritten and never
  duplicated. The run logs refreshed/skipped counts to stderr.
  Chosen over skip-append because a deliberate re-run after a
  code fix should correct the edition; chosen over replace-all
  because scored rows must stay point-in-time.
- **Feed idempotency**: previous-edition selection and edition
  insertion key on `as_of` (`select_prev_editions`,
  `merge_edition`). A same-`as_of` re-run diffs against the
  prior session and replaces its own edition in the 3-edition
  window instead of duplicating it.
- **Paper trades**: opening a flag trade is additionally guarded
  by an existing open trade for the same ticker+side, so a
  cross-day re-run cannot open a duplicate.
- US and CN share the entry point and all guards. Regression
  tests: strict parse, `--help`/unknown subprocess runs touching
  no state files, ledger key, feed merge/prev selection.
