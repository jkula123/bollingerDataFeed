# Dashboard v1.4 — card-flip TA + shelf S/R + Friday opinions + calibration (snapshot, tagged 2026-12-12)

This directory is the rollback point for the Bollinger Watchlist Dashboard,
tagged "v1.4" at John's request (approved 2026-12-11, cut after Saturday
2026-12-12's scan sequence so the snapshot carries fresh scan data). The
platform keeps only the newest 10 versions, so the tagged build cannot be
relied on to stay restorable via `artifact.restore` — this snapshot is the
durable copy. Supersedes the v1.3 snapshot
(`~/workspace/stocks/dashboard_v1.3/`, tag `1.3`).

## What is tagged

- Platform version: exact version number not recorded; the live build was
  v339 earlier on 2026-12-12 and further builds were published on John's
  Update taps that morning (mobile TA crash fix + back-to-top, intraweek
  developing touches, screaming buy/sell cards), so the tagged HTML is a
  post-v339 build. HTML export SHA-256
  4b3c82eaf4f234fc0116b24064980b6d9f8051fda50c04c0415728d244994783,
  3,695,607 bytes.
- Stocks repo HEAD: `28ec7a7cbbe9495ac728471ea7c40383d7fadeec`
  (the commit adding `dashboard_v1.4/` to `.gitignore`; engine content is
  `7269587` plus that ignore line). The tag tree carries the **full engine
  tree** under `stocks/` — all 119 git-tracked files from the stocks repo
  at that HEAD (engine `.py` incl. `tests/` and `archive/`, specs
  `ta_spec.md` / `popup_card1_spec.md`, configs `ta_config.json` /
  `watchlist_tab.json` / `watchlist_cn.json` / `universe_mode.json` etc.;
  tracked files only, so state, caches, data outputs and secrets are
  excluded by `.gitignore`). Two working-tree modifications were NOT in
  HEAD and are not in this snapshot: `ai_opinion_scorecard.md` and
  `ta_learning_log.md` (Saturday 12:30 scorecard output, uncommitted).
- What changed since v1.3 (2026-12-09): card-flip TA on every dashboard
  card (current TA only, pros/cons + card-back news scrapped); shelf-based
  support/resistance replacing the 20-day swing extreme, with sell-zone
  alignment to the shelf band; BOS/CHoCH break-of-structure and Fib 61.8%
  ledger tracking (annotation only); max-pain magnet marker with expiry on
  the price bar; two-decimal price labels for current price and
  support/resistance; Friday US/CN AI opinions incl. SPY/QQQ and
  上证综指/深证成指 index opinions and bilingual CN rendering; US VIX
  labeling on CN surfaces; push-helper live-feed verification; TA
  calibration (bearish weekly vote neutral at RSI <35, Sideways displayed
  as Conflict/no edge, monthly-trend conviction on Down calls). Also
  2026-12-12: intraweek developing touches merged into the weekly lists
  with NEW/developing tags, mobile TA popup crash fix + back-to-top
  button, screaming buy/sell cards with tap-to-jump anchors.
- Saturday scan verification: the 2026-12-12 sequence ran — no scan
  failure found. Data as of: US weekly Bottoms (51 rows) / Tops (22) and
  China weekly Bottoms (17) / Tops (26) — checked 2026-12-12, as of
  2026-12-11 close; US squeeze/capitulation/pullback/cluster and China
  squeeze/capitulation/cluster sections — checked 2026-12-12; US/China
  monthly Bottoms/Tops — Dec 2026 in progress, checked 2026-12-10;
  Watchlist — 2026-12-10 close (38 rows, checked 2026-12-11, its normal
  Friday-morning cadence); China watchlist — 2026-12-11 close (12 rows);
  TA feeds — latest edition 2026-12-11 (US 41 names, CN 15; editions
  2026-12-11/10/09); card-back TA — generated 2026-12-12 as of 2026-12-11
  (US 183, CN 81); AI opinions — generated/as of 2026-12-11 (US + CN).

## Files

- `bollinger-watchlist-dashboard.html` — self-contained export of the page.
- `dashboard_data.json` — US weekly Bottoms tab data.
- `dashboard_data_monthly.json` — US monthly Bottoms tab data.
- `dashboard_data_tops.json` — US weekly Tops tab data.
- `dashboard_data_monthly_tops.json` — US monthly Tops tab data.
- `dashboard_data_watchlist.json` — Watchlist tab data.
- `dashboard_data_squeeze.json` / `dashboard_data_capitulation.json` /
  `dashboard_data_pullback.json` / `dashboard_data_cluster.json` — US
  Weekly Bottoms section data.
- `dashboard_data_cn.json` — China weekly Bottoms tab data.
- `dashboard_data_cn_monthly.json` — China monthly Bottoms tab data.
- `dashboard_data_cn_tops.json` — China weekly Tops tab data.
- `dashboard_data_cn_monthly_tops.json` — China monthly Tops tab data.
- `dashboard_data_cn_watchlist.json` — China watchlist tab data.
- `dashboard_data_cn_squeeze.json` / `dashboard_data_cn_capitulation.json` /
  `dashboard_data_cn_cluster.json` — China Weekly Bottoms section data.
- `dashboard_data_ai_opinion.json` / `dashboard_data_cn_ai_opinion.json` —
  Friday AI opinions (US / CN, incl. index opinions).
- `dashboard_data_ta_cards.json` / `dashboard_data_cn_ta_cards.json` —
  card-back TA (US / CN).
- `ta_feed.json` / `ta_feed_cn.json` — TA popup editions (US / CN).
- `stocks/` — full engine tree: all 119 git-tracked files from
  `~/workspace/stocks` at commit `28ec7a7`.

## Git tag

Tag `1.4` on the `develop` branch of `jkula123/bollingerDataFeed` is a
lightweight tag pointing at the 2026-12-12 snapshot commit on develop,
whose tree holds the dashboard snapshot at root (HTML + the twenty-one
dashboard JSONs + the two TA feeds + this README — the same 25 files as
this directory) plus the full engine tree under `stocks/` (119 tracked
files at stocks-repo commit `28ec7a7`), blob SHAs verified against the
local files via the GitHub API.
The previous tag `1.3` points at commit
`8f4940ed0f5993ff5a169816416baf825da1c3c7`.

## How to roll back

If John says "roll back to 1.4":
1. Check `artifact.status` for slug `bollinger-watchlist-dashboard`. If
   the tagged build (post-v339, published 2026-12-12) is still in the
   newest-10 window, restore it directly with `artifact.restore`.
2. If it has been pruned, rebuild from this snapshot: create a new static
   web artifact from the HTML here (or edit the live artifact to match),
   using the JSONs as the data source, then re-share the public link.
   Backend state at the tag is stocks-repo commit `28ec7a7`.
