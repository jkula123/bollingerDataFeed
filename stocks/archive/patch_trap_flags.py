#!/usr/bin/env python3
"""Patch the current dashboard JSONs with trap/opportunity flags and refresh
the score tips (which now append the flag line for flagged rows). No other
fields change. The dump scripts compute these natively from now on."""
import json
import os
import sys

sys.path.insert(0, os.path.expanduser("~/workspace/stocks"))
import score_list

FILES = ["~/workspace/stocks/dashboard_data.json",
         "~/workspace/stocks/dashboard_data_monthly.json"]

for path in FILES:
    p = os.path.expanduser(path)
    with open(p) as f:
        d = json.load(f)
    score_list.add_trap_opportunity(d["stocks"])
    score_list.add_scores(d["stocks"])  # refresh score_tip with flag lines
    with open(p, "w") as f:
        json.dump(d, f)
    traps = [r["ticker"] for r in d["stocks"] if r.get("trap_flag")]
    opps = [r["ticker"] for r in d["stocks"] if r.get("opp_flag")]
    print(f"{os.path.basename(p)}: {len(d['stocks'])} rows, "
          f"TRAP {len(traps)} {traps}, OPP {len(opps)} {opps}")

by_ticker = {}
for path in FILES:
    with open(os.path.expanduser(path)) as f:
        for r in json.load(f)["stocks"]:
            by_ticker.setdefault(r["ticker"], r)
for t in ["BA", "MU", "NVDA", "LITE", "NBIS", "INTC"]:
    r = by_ticker.get(t, {})
    print(f"  {t}: trap={r.get('trap_flag')} ({r.get('trap_count')}) "
          f"opp={r.get('opp_flag')} ({r.get('opp_count')})")
print("  BA tip:", by_ticker["BA"].get("trap_tip"))
print("  MU tip:", by_ticker["MU"].get("opp_tip"))
print("  BA score_tip ends with flag line:",
      "🪤" in by_ticker["BA"].get("score_tip", ""))
print("  MU score_tip ends with flag line:",
      "🎯" in by_ticker["MU"].get("score_tip", ""))
print("  LITE flags (expect neither):",
      by_ticker["LITE"].get("trap_flag"), by_ticker["LITE"].get("opp_flag"))
