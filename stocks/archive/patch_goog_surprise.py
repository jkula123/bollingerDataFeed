"""One-off fix: GOOG's earn_surprise used Yahoo's GOOG table, which strips
out Alphabet's equity-securities marks (Q3 2026: $2.67 ex-stakes) instead
of GAAP EPS ($2.12, matching TradingView and the SEC filing). Copy GOOGL's
surprises onto the GOOG row, then refresh flags + scores (GOOG's O1 flips:
2 beats in the last 3 quarters under GAAP)."""
import json
import sys

sys.path.insert(0, "/home/hatch/workspace/stocks")
import score_list

PATH = "/home/hatch/workspace/stocks/dashboard_data.json"

with open(PATH) as f:
    d = json.load(f)
rows = d["stocks"]
by_ticker = {r["ticker"]: r for r in rows}

googl = by_ticker["GOOGL"]["earn_surprise"]
goog = by_ticker["GOOG"]
print(f"GOOG before: {goog.get('earn_surprise')}")
print(f"GOOGL:       {googl}")
goog["earn_surprise"] = list(googl)
print(f"GOOG after:  {goog['earn_surprise']}")

score_list.add_trap_opportunity(rows)
score_list.add_burning_cash(rows)
score_list.add_scores(rows)
print(f"GOOG trap {goog['trap_count']} vs opp {goog['opp_count']}, "
      f"trap_flag={goog['trap_flag']}, opp_flag={goog['opp_flag']}, "
      f"burning_cash={goog['burning_cash']}, score={goog['score']}")
print(f"GOOGL trap {by_ticker['GOOGL']['trap_count']} vs opp "
      f"{by_ticker['GOOGL']['opp_count']}, score={by_ticker['GOOGL']['score']}")

with open(PATH, "w") as f:
    json.dump(d, f)
print("saved.")
