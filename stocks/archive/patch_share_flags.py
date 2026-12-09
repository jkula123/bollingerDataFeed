"""One-off backfill: add shares_3y + dilution/buyback flags to the
dashboard JSONs, then re-run scoring so score_tip carries the flag lines.
Same pattern as patch_burning_cash.py: patches in place, preserving
is_new flags and everything else.
"""
import json
import sys

sys.path.insert(0, "/home/hatch/workspace/stocks")
import bollinger_scan as bs
import score_list

for path in ("/home/hatch/workspace/stocks/dashboard_data.json",
             "/home/hatch/workspace/stocks/dashboard_data_monthly.json"):
    with open(path) as f:
        d = json.load(f)
    rows = d["stocks"]
    sc = bs.fetch_share_change([r["ticker"] for r in rows])
    for r in rows:
        if r["ticker"] in sc:
            r.update(sc[r["ticker"]])
    score_list.add_share_flags(rows)
    score_list.add_scores(rows)
    with open(path, "w") as f:
        json.dump(d, f)
    dil = sorted(r["ticker"] for r in rows if r.get("diluting"))
    buy = sorted(r["ticker"] for r in rows if r.get("buyback"))
    print(path.split("/")[-1], "coverage:",
          sum(1 for r in rows if "shares_3y" in r), "/", len(rows),
          "| diluting:", len(dil), "| buyback:", len(buy))
    print("  diluting:", ", ".join(dil))
    print("  buyback:", ", ".join(buy))
    # verify flag lines landed in score_tip
    for r in rows:
        if r.get("diluting"):
            assert "💧" in r["score_tip"], r["ticker"]
        if r.get("buyback"):
            assert "✂️" in r["score_tip"], r["ticker"]
    print("  score_tip flag lines verified")
