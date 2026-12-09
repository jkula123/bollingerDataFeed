"""One-off backfill: attach Burning Cash flag fields to the live dashboard
JSONs and refresh score_tip (which gains the flag line), without
regenerating anything else — preserves is_new flags and all other data."""
import json
import sys

sys.path.insert(0, "/home/hatch/workspace/stocks")
import score_list

FILES = [
    "/home/hatch/workspace/stocks/dashboard_data.json",
    "/home/hatch/workspace/stocks/dashboard_data_monthly.json",
]

for path in FILES:
    with open(path) as f:
        d = json.load(f)
    rows = d["stocks"]
    score_list.add_burning_cash(rows)
    score_list.add_scores(rows)
    flagged = [r["ticker"] for r in rows if r.get("burning_cash")]
    print(f"{path}: {len(rows)} rows, burning cash: {flagged}")
    for r in rows:
        if r.get("burning_cash"):
            print(f"  {r['ticker']}: cover {r.get('int_coverage')}x, "
                  f"runway {r.get('runway_years')}y")
            print(f"    tip: {r['burning_cash_tip']}")
            assert "💸" in r["score_tip"], f"{r['ticker']} score_tip missing flag line"
    with open(path, "w") as f:
        json.dump(d, f)
    print("  saved.")
print("Done.")
