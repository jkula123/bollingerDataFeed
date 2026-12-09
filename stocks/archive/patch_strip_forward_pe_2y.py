#!/usr/bin/env python3
"""Strip the dead `forward_pe_2y` field from all nine dashboard JSONs
plus lookup_data.json and the per-ticker lookup files (audit fix #7,
2026-11-28).

The field was a PEG-implied 2-year forward P/E projection computed in
bollinger_scan.fetch_fundamentals / cn_scan.fetch_fundamentals_cn and
stored in every row, but no page code ever read it. Both fetchers no
longer emit it, so future dumps and lookups come without it; this
patch removes it from the stored files. Verified per row: the row
after stripping equals the row before with only that key removed —
no other field changes.
"""
import copy
import json
from pathlib import Path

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
KEY = "forward_pe_2y"


def _strip_rows(rows):
    n = 0
    for r in rows:
        if KEY in r:
            before = copy.deepcopy(r)
            del r[KEY]
            before.pop(KEY)
            assert r == before, f"row changed beyond {KEY}: {r.get('ticker')}"
            n += 1
    return n


def main():
    total = 0
    for path in FILES:
        data = json.loads(path.read_text())
        n = _strip_rows(data["stocks"])
        path.write_text(json.dumps(data, indent=1, default=str))
        total += n
        print(f"{path.name}: stripped {KEY} from {n}/{len(data['stocks'])} rows")
    # Per-ticker lookup files: the file IS the row.
    for path in sorted(BASE.glob("lookup_*.json")):
        if path.name == "lookup_data.json":
            continue
        data = json.loads(path.read_text())
        if not isinstance(data, dict) or "ticker" not in data:
            continue
        n = _strip_rows([data])
        path.write_text(json.dumps(data, indent=1, default=str))
        total += n
        print(f"{path.name}: stripped {KEY} from {n}/1 rows")
    print(f"TOTAL: {total} rows stripped")


if __name__ == "__main__":
    main()
