# Dashboard v1.3 — post-audit backend (snapshot, tagged 2026-12-09)

This directory is the rollback point for the Bollinger Watchlist Dashboard,
tagged "v1.3" at John's request. The platform keeps only the newest 10
versions, so the tagged build cannot be relied on to stay restorable via
`artifact.restore` — this snapshot is the durable copy. Supersedes the
v1.2 snapshot (`~/workspace/stocks/dashboard_v1.2/`, tag `1.2`).

## What is tagged

- Platform version: **v280** — the same build as the v1.2 tag after its
  2026-12-08 roll-forward (margin-debt strip, mobile tab-bar auto-hide,
  Health dots, quality score + Value pill, compressed score stack, Value
  guardrail/PEG reads, RS 3-month popup line). No dashboard code changed
  between 1.2 and 1.3; the HTML here is byte-identical to the v1.2
  snapshot's (SHA-256
  edeed842c805582149545c6983bfb15222396ffb1b241d7a2cefa88ebc34b3db,
  3,362,585 bytes).
- 1.3 marks the **post-audit backend state** of 2026-12-09 (stocks repo
  engine commits up to `e5b2de2`): options bad-pull guard (walls
  suppressed when chain OI collapses vs median prior pull), sell-area
  MACD-flip leg suppressed when KDJ/RSI oversold, and audit items 1–5,
  7, 9 (weekend download guard, dead-code archive, cache pruning +
  atomic state writes, shared session-keyed price-history cache,
  regression test suite, same-day info/insider cache, CN statements
  into the fundamentals cache). At John's request the tag tree also
  carries the **full engine tree** under `stocks/` — all 93 git-tracked
  files from the stocks repo at `e5b2de2` (engine `.py` incl. `tests/`
  and `archive/`, specs `ta_spec.md` / `popup_card1_spec.md`, configs
  `ta_config.json` / `watchlist_tab.json` / `watchlist_cn.json` /
  `universe_mode.json` etc.; tracked files only, so state, caches, data
  outputs and secrets are excluded by `.gitignore`).
- Data as of: US weekly Bottoms/Tops and China weekly Bottoms/Tops —
  2026-12-04 close (checked 2026-12-05/06); US/China monthly Bottoms —
  Dec 2026 in progress; US/China monthly Tops — Nov 2026 close;
  Watchlist — 2026-12-08 close (38 rows); China watchlist — 2026-12-08
  close (12 rows); squeeze/capitulation/pullback/cluster sections —
  checked 2026-12-05/06; TA feeds — latest edition 2026-12-08 (US + CN).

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
- `ta_feed.json` / `ta_feed_cn.json` — TA popup editions (US / CN).
- `stocks/` (tag tree only) — full engine tree: all 93 git-tracked files
  from `~/workspace/stocks` at commit `e5b2de2`.

## Git tag

Tag `1.3` on the `develop` branch of `jkula123/bollingerDataFeed` is a
lightweight tag pointing at the 2026-12-09 snapshot commit on develop,
whose tree holds the dashboard snapshot at root (platform v280 HTML + the
seventeen dashboard JSONs + the two TA feeds + this README — the same 21
files as this directory) plus the full engine tree under `stocks/` (93
tracked files at stocks-repo commit `e5b2de2`), blob SHAs verified
against the local files via the GitHub API. The previous tag `1.2`
points at commit `13ca70360194bc9d0427facd17bbce170011b853`.

## How to roll back

If John says "roll back to 1.3":
1. Check `artifact.status` for slug `bollinger-watchlist-dashboard`. If
   v280 is still in the newest-10 window, restore it directly with
   `artifact.restore` (slug + version v280).
2. If v280 has been pruned, rebuild from this snapshot: create a new static
   web artifact from the HTML here (or edit the live artifact to match),
   using the JSONs as the data source, then re-share the public link.
   Backend state at the tag is stocks-repo commit `e5b2de2`.
