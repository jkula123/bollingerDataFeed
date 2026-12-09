#!/usr/bin/env python3
"""Repair pass: recheck market caps for symbols missing from universe.json
(rate-limited during the first build), add newly found >$10B stocks, and scan
them for weekly Bollinger lower-band touches. Updates universe.json and
state.json the same way bollinger_scan.py does."""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bollinger_scan import (HERE, MARKET_CAP_MIN, STATE_FILE, UNIVERSE_FILE,  # noqa: E402
                            fetch_nasdaq_symbols, get_market_cap, load_state,
                            save_state, scan_tickers)


def main():
    cached = json.loads(UNIVERSE_FILE.read_text())
    universe = set(cached["tickers"])
    symbols = fetch_nasdaq_symbols()
    missing = [s for s in symbols if s not in universe]
    print(f"Rechecking {len(missing)} symbols not in universe ({len(universe)} already in)...", flush=True)
    t0 = time.time()
    found = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        for sym, mc in ex.map(get_market_cap, missing):
            if mc and mc >= MARKET_CAP_MIN:
                found.append(sym)
    print(f"Found {len(found)} additional stocks > $10B (took {time.time() - t0:.0f}s)", flush=True)
    if not found:
        print(json.dumps({"added": [], "new_touches": [], "near": []}, indent=1))
        return 0
    universe.update(found)
    UNIVERSE_FILE.write_text(json.dumps(
        {"as_of": date.today().isoformat(), "threshold": MARKET_CAP_MIN,
         "count": len(universe), "tickers": sorted(universe)}, indent=1))
    results = scan_tickers(sorted(found))
    touches = [r for r in results if r["status"] == "touch"]
    near = [r for r in results if r["status"] == "near"]
    state = load_state()
    today = date.today().isoformat()
    new_touches = []
    for r in touches:
        if r["ticker"] not in state["touches"]:
            state["touches"][r["ticker"]] = {"first_week": r["week_of"], "first_seen": today}
            new_touches.append(r)
    save_state(state)
    print(json.dumps({"added": sorted(found), "new_touches": new_touches, "near": near}, indent=1))
    print(f"Done: {len(found)} added, {len(new_touches)} new touches among them.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
