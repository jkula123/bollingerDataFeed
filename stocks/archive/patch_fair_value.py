#!/usr/bin/env python3
"""Backfill FAST Graphs-style fair value into the five US dashboard
JSONs + lookup_data.json.

One-off patch (same pattern as patch_beta.py): add fv_growth /
fv_window / fair_pe / fair_value / fv_pct / fv_eps / fv_eps_src in
place via pe_history.add_fair_value, so the dashboard can show fair value
immediately instead of waiting for the next dump. Going forward the
four US dumps and lookup_ticker.py call add_fair_value natively.
Existing FV fields are stripped first, so the patch is authoritative:
rows whose EPS growth is no longer computable under the current
method (too few positive-EPS years in either window, too little
EDGAR history, no CIK) or with no usable EPS anchor end up without
the fields rather than keeping stale ones. Nothing else in the files
is touched — in particular mark_new is never called, so NEW flags
are not consumed.
"""
import json
from pathlib import Path

import pe_history

BASE = Path("/home/hatch/workspace/stocks")
FILES = [
    BASE / "dashboard_data.json",
    BASE / "dashboard_data_tops.json",
    BASE / "dashboard_data_monthly.json",
    BASE / "dashboard_data_monthly_tops.json",
    BASE / "dashboard_data_watchlist.json",
    BASE / "lookup_data.json",
]


def rows_of(data):
    if isinstance(data, dict):
        return data.get("stocks") or data.get("rows") or []
    return []


FV_KEYS = ("fv_growth", "fv_window", "fair_pe", "fair_value", "fv_pct",
           "fv_eps", "fv_eps_src")


def main():
    for path in FILES:
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        rows = rows_of(data)
        for r in rows:
            for k in FV_KEYS:
                r.pop(k, None)
        pe_history.add_fair_value(rows)
        n = sum(1 for r in rows if "fair_value" in r)
        path.write_text(json.dumps(data, indent=1, default=str))
        print(f"{path.name}: fair value on {n}/{len(rows)} rows")


if __name__ == "__main__":
    main()
