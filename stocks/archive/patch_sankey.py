#!/usr/bin/env python3
"""Backfill Money-flow Sankey data into the nine dashboard JSONs +
lookup_data.json + the per-ticker lookup files.

One-off patch (same pattern as patch_fair_value.py): attach the
`sankey` field in place via sankey.add_sankey, so the dashboard cards
can show the Money flow button immediately instead of waiting for the
next dump. Going forward the US dumps, cn_scan.enrich_cn_rows and
lookup_ticker.py call add_sankey natively. Existing sankey fields are
stripped first (add_sankey is authoritative). Nothing else in the
files is touched — in particular mark_new is never called, so NEW
flags are not consumed.
"""
import json
from pathlib import Path

import sankey

BASE = Path("/home/hatch/workspace/stocks")
FILES = [
    BASE / "dashboard_data.json",
    BASE / "dashboard_data_tops.json",
    BASE / "dashboard_data_monthly.json",
    BASE / "dashboard_data_monthly_tops.json",
    BASE / "dashboard_data_watchlist.json",
    BASE / "dashboard_data_cn.json",
    BASE / "dashboard_data_cn_monthly.json",
    BASE / "dashboard_data_cn_tops.json",
    BASE / "dashboard_data_cn_monthly_tops.json",
    BASE / "lookup_data.json",
]


def rows_of(data):
    if isinstance(data, dict):
        return data.get("stocks") or data.get("rows") or []
    return []


def main():
    for path in FILES:
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        rows = rows_of(data)
        sankey.add_sankey(rows)
        n = sum(1 for r in rows if "sankey" in r)
        path.write_text(json.dumps(data, indent=1, default=str))
        print(f"{path.name}: sankey on {n}/{len(rows)} rows", flush=True)
    # Per-ticker lookup files: the file IS the row.
    for path in sorted(BASE.glob("lookup_*.json")):
        if path.name == "lookup_data.json":
            continue
        data = json.loads(path.read_text())
        if not isinstance(data, dict) or "ticker" not in data:
            continue
        sankey.add_sankey([data])
        path.write_text(json.dumps(data, indent=1, default=str))
        print(f"{path.name}: sankey {'yes' if 'sankey' in data else 'no'}",
              flush=True)


if __name__ == "__main__":
    main()
