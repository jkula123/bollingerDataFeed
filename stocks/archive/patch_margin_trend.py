"""One-off backfill: add margin_trend (YoY change in quarterly EBITDA
margin, in pp) to the dashboard JSONs, for the R40 cell's trend line.
Display-only field — it does not feed scoring, so no re-score runs.
Same pattern as patch_share_flags.py: patches in place, preserving
is_new flags and everything else.
"""
import json
import sys

sys.path.insert(0, "/home/hatch/workspace/stocks")
import bollinger_scan as bs

for path in ("/home/hatch/workspace/stocks/dashboard_data.json",
             "/home/hatch/workspace/stocks/dashboard_data_monthly.json"):
    with open(path) as f:
        d = json.load(f)
    rows = d["stocks"]
    bs.add_margin_trend(rows)
    with open(path, "w") as f:
        json.dump(d, f)
    have = sorted(r["ticker"] for r in rows if r.get("margin_trend") is not None)
    missing = sorted(r["ticker"] for r in rows if r.get("margin_trend") is None)
    print(path.split("/")[-1], "coverage:",
          len(have), "/", len(rows))
    print("  null:", ", ".join(missing) if missing else "none")
