# Signal outcome scorecard (approved 2026-12-10)

Purpose: know whether existing signals predict forward excess
returns, instead of assuming. Signals: Trap, Opportunity, Screaming
Buy, Cluster Buying, Capitulation, Pullback (US-only trial),
Estimate Revisions up/down.

## Ledger

`signal_episodes.jsonl` — one shared point-in-time episode ledger,
`region` field per row (US/CN in one file so the report is one pass;
benchmark stored per row: SPY US, 510300.SS CSI 300 ETF CN
(Yahoo 000300.SS index history returns 1 bar, verified 2026-12-10)). Row:
`episode_id, signal, ticker, region, signal_date` (market date),
`entry_close, benchmark, source, context` (score / value verdict /
est-rev snapshot where already present), `horizons` (5/20/60 status,
filled by scoring). Writes are flock + atomic replace
(`state_io.file_lock`).

## Capture

- Flag-type signals (trap / opportunity / screaming buy /
  est_rev_up / est_rev_down) are captured at dump generation points
  (`signal_scorecard.capture_rows` in the US weekly/tops/monthly/
  monthly-tops/watchlist dumps and `cn_scan.enrich_cn_rows` for CN
  dumps + CN watchlist). Capture failure never breaks a dump.
- Dedupe: 28-calendar-day cooldown per (signal, region, ticker).
  Partial lists (watchlist vs universe vs tops) make absence
  unreliable, so cooldown — not absence — is the re-entry rule.
  Reruns are idempotent.
- Capitulation / cluster / pullback keep their existing episode
  ledgers as the authoritative record; `sync_legacy_ledgers()`
  imports them idempotently (exact signal+ticker+date dedupe, their
  own episode semantics already dedupe). Capitulation `print_date`
  is the weekly bar's Monday; the imported market date is that
  week's Friday (the print close is the week close).
- Backfill only from those point-in-time ledgers. Historical flags
  are never reconstructed from current fundamentals.

## Scoring and report

`signal_scorecard.py` CLI: syncs legacy ledgers, scores matured
horizons (daily closes via `history_cache`, 2y), prints per
signal × region × horizon: episodes, n matured, distinct signal
dates, hit rate, mean/median excess return. `--json` for machine
output, `--no-download` to report from stored horizons.

- Horizons 5/20/60 trading days from entry close; excess = stock
  return − benchmark return over the same span. Hit = excess > 0
  for positive signals, excess < 0 for trap / est_rev_down.
- Incomplete horizons stay pending; no lookahead.
- n < 15 or < 5 distinct signal dates = "not conclusive"
  (clustered dates are not independent observations; same honesty
  rule as TA calibration, ta_spec §16). No rule changes off
  inconclusive cells.

## Evidence-threshold alerts (approved 2026-12-10)

`evidence_alerts.py` surfaces each cell once, the first time it
crosses n ≥ 15 over ≥ 5 distinct dates — scorecard cells
(signal × region × horizon) and TA calibration cells (ta_spec
§16). State in `evidence_alerts_state.json` (gitignored, flock +
atomic); reruns are silent, a cell never re-alerts. Human lines
by default, `--json` for machine output, `--dry-run` to preview
without marking. Default reads stored horizons only — run
`signal_scorecard.py` first (or pass `--score-signals`). Alerting
changes no rule; acting on a conclusive cell stays a calibration
decision.
