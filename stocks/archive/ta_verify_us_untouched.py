#!/usr/bin/env python3
"""US-untouched proof for the CN TA build (spec §28 proof gate).

A live US engine re-run is NOT a valid zero-diff test mid-session:
yfinance already serves a partial Dec 3 daily bar (US market open),
while the stored 2026-12-03 edition was built after the Dec 2 close —
the engine reads the latest bar as-is, so a re-run now would compare a
partial-bar edition against a closed-bar edition. The daily US cron
runs 06:45 Asia/Shanghai (after the US close) precisely so the latest
bar is complete. This script therefore proves US-untouched directly:

  1. fund_assessment() on every stored US dashboard row + stored call
     reproduces the stored fundamentals exactly (the function changed
     only to add CN legs that fire when the US fields are absent).
  2. regime_conflict_flag() matches the pre-refactor logic on every
     (call, regime) combination (the refactor only generalized the
     SPY/QQQ pair to REGIME_TICKERS, default ("SPY", "QQQ")).
  3. Module defaults: CN_MODE False, RS_BENCH "SPY",
     REGIME_TICKERS ("SPY", "QQQ").
  4. US state-file hashes unchanged since the pre-build snapshot.
"""
import hashlib
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import ta_watchlist as taw

fails = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        fails.append(name)


# 1. fund_assessment equivalence on stored US data
funds = taw.load_fundamentals()
latest = json.load(open(os.path.join(BASE, "ta_latest.json")))
n_checked = 0
for tk, r in latest["stocks"].items():
    if r.get("status") != "ok":
        continue
    fa = taw.fund_assessment(funds.get(tk), r["call"])
    stored = r.get("fundamentals")
    n_checked += 1
    if fa != stored:
        check(f"fund_assessment {tk}",
              False, f"got {fa} stored {stored}")
check(f"fund_assessment identical on {n_checked} stored US records",
      not fails, f"{len(fails)} mismatches")

# 2. regime_conflict_flag vs the old hardcoded logic
def old_flag(call, regime):
    if not regime:
        return False
    spy, qqq = regime.get("SPY"), regime.get("QQQ")
    if call == "Up":
        return spy == "Down" and qqq == "Down"
    if call == "Down":
        return spy == "Up" and qqq == "Up"
    return False

states = ["Up", "Down", "Mixed", None]
bad = 0
for call in ("Up", "Down", "Sideways"):
    for s1 in states:
        for s2 in states:
            reg = {"SPY": s1, "QQQ": s2}
            if taw.regime_conflict_flag(call, reg) != old_flag(call, reg):
                bad += 1
check("regime_conflict_flag == old logic on all 48 combos", bad == 0,
      f"{bad} mismatches")

# 3. defaults
check("CN_MODE defaults False", taw.CN_MODE is False)
check("RS_BENCH defaults SPY", taw.RS_BENCH == "SPY")
check("REGIME_TICKERS defaults SPY/QQQ",
      taw.REGIME_TICKERS == ("SPY", "QQQ"))
check("market_regime iterates REGIME_TICKERS",
      "REGIME_TICKERS" in open(os.path.join(BASE, "ta_watchlist.py")).read().split("def market_regime()")[1].split("def regime_conflict_flag")[0])

# 4. US state-file hashes vs the pre-build snapshot
snap_path = os.path.expanduser(
    "~/workspace/goals/weekly-bollinger-stock-monitor/hidden_files/cn_ta_build/us_state_before.md5")
if os.path.exists(snap_path):
    bad_h = []
    for line in open(snap_path):
        h, name = line.split()
        p = os.path.join(BASE, name)
        cur = hashlib.md5(open(p, "rb").read()).hexdigest()
        if cur != h:
            bad_h.append(name)
    check("US state files byte-identical to pre-build snapshot",
          not bad_h, f"changed: {bad_h}")
else:
    print("SKIP hash check — snapshot missing")

print()
if fails:
    print(f"PROOF FAILED: {len(fails)} check(s)")
    sys.exit(1)
print("US-UNTOUCHED PROOF PASSED")
