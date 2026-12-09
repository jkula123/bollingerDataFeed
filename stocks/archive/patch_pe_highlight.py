#!/usr/bin/env python3
"""One-time backfill: add the P/E highlight fields (pe_vs_own_pct,
pe_vs_sector_pct, pe_highlight) to the four dashboard JSONs, using the
same score_list.add_pe_highlight the dumps now run.

Patch-only: touches nothing else (no NEW flags, no alert state, no news).
Run once after the pipeline change; afterwards the dumps maintain the
fields on every refresh.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import score_list

BASE = Path(__file__).resolve().parent
FILES = [
    "dashboard_data.json",
    "dashboard_data_monthly.json",
    "dashboard_data_tops.json",
    "dashboard_data_monthly_tops.json",
]


def main():
    total = {"green": 0, "red": 0, None: 0}
    for name in FILES:
        path = BASE / name
        data = json.loads(path.read_text())
        rows = data["stocks"]
        score_list.add_pe_highlight(rows)
        for r in rows:
            total[r["pe_highlight"]] += 1
        path.write_text(json.dumps(data, indent=1, default=str))
        n_green = sum(1 for r in rows if r["pe_highlight"] == "green")
        n_red = sum(1 for r in rows if r["pe_highlight"] == "red")
        print(f"{name}: {len(rows)} rows, {n_green} green, {n_red} red")
    print(f"total: {total['green']} green, {total['red']} red, "
          f"{total[None]} plain/no P/E")


if __name__ == "__main__":
    main()
