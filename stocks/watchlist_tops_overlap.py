#!/usr/bin/env python3
"""Watchlist × Bollinger Tops overlap check (John's request, 2026-11-28).

Reads the dashboard watchlist (watchlist_tab.json) and the two US Tops data
files (weekly + monthly), computes which watchlist tickers are currently on
each Tops list, and diffs against watchlist_tops_overlap_state.json so only
NEW overlaps are reported. State is then updated to the current overlap.

Prints JSON:
  {"weekly":  {"overlap": [...], "new": [...]},
   "monthly": {"overlap": [...], "new": [...]}}

Tickers are sorted alphabetically in both lists. A ticker that leaves the
overlap and later returns counts as new again (state holds only the current
overlap). Missing/corrupt inputs degrade to an empty overlap for that period
rather than crashing the calling cron job.
"""
import json
import os

BASE = os.path.expanduser("~/workspace/stocks")

PERIOD_FILES = {
    "weekly": "dashboard_data_tops.json",
    "monthly": "dashboard_data_monthly_tops.json",
}
STATE_PATH = os.path.join(BASE, "watchlist_tops_overlap_state.json")


def load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def tops_tickers(path):
    d = load_json(path, {})
    stocks = d.get("stocks") if isinstance(d, dict) else None
    if not isinstance(stocks, list):
        return set()
    return {r.get("ticker") for r in stocks if isinstance(r, dict) and r.get("ticker")}


def main():
    watchlist = load_json(os.path.join(BASE, "watchlist_tab.json"), {})
    wl = set(watchlist.get("tickers") or [])

    state = load_json(STATE_PATH, {})
    if not isinstance(state, dict):
        state = {}

    out = {}
    new_state = {}
    for period, fname in PERIOD_FILES.items():
        overlap = sorted(wl & tops_tickers(os.path.join(BASE, fname)))
        prev = set(state.get(period) or [])
        out[period] = {"overlap": overlap,
                       "new": [t for t in overlap if t not in prev]}
        new_state[period] = overlap

    with open(STATE_PATH, "w") as f:
        json.dump(new_state, f, indent=2)

    print(json.dumps(out))


if __name__ == "__main__":
    main()
