"""One-off backfill: add ebitda_margin + r40_driver to the dashboard JSONs.

rule40 = revenue_growth + ebitda_margin (both in %), so the margin is
derived as rule40 - revenue_growth from the stored (rounded) values.
Driver: 'growth' when growth contributes more than half of a positive
R40 score, else 'margin'; None when there is no positive R40 (banks,
ETFs, negative scores). Same rule as bollinger_scan.fetch_fundamentals.
"""
import json

for path in ("/home/hatch/workspace/stocks/dashboard_data.json",
             "/home/hatch/workspace/stocks/dashboard_data_monthly.json"):
    with open(path) as f:
        d = json.load(f)
    counts = {"growth": 0, "margin": 0, "none": 0}
    for r in d["stocks"]:
        r40 = r.get("rule40")
        g = r.get("revenue_growth")
        if isinstance(r40, (int, float)) and isinstance(g, (int, float)):
            em = round(r40 - g, 1)
            r["ebitda_margin"] = em
            if r40 > 0:
                r["r40_driver"] = "growth" if g > em else "margin"
                counts[r["r40_driver"]] += 1
            else:
                r.pop("r40_driver", None)
                counts["none"] += 1
        else:
            r.pop("r40_driver", None)
            counts["none"] += 1
    with open(path, "w") as f:
        json.dump(d, f)
    print(path.split("/")[-1], counts)
    # spot checks
    by_t = {r["ticker"]: r for r in d["stocks"]}
    for t in ("NVDA", "MU", "DDOG", "CSCO", "NFLX"):
        if t in by_t:
            r = by_t[t]
            print(f"  {t}: growth {r.get('revenue_growth')} margin "
                  f"{r.get('ebitda_margin')} r40 {r.get('rule40')} "
                  f"-> {r.get('r40_driver')}")
