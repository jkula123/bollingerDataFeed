#!/usr/bin/env python3
"""A/B test of the capitulation confirmation/failure rule (John, 2026-12-06).

Question from the PYPL case: the production rule scored PYPL's Feb 2026
print a FAILURE on a -1.1% wick undercut ($38.46 vs print low $38.88),
yet PYPL is +40% since and never looked back. Offered A/B, run here
without waiting for a fresh decision, so the answer arrives with the
evidence instead of another question:

  V0 current   : fail if any weekly LOW in the next 6 bars < print low
  V1 close-based: fail only if a weekly CLOSE in the next 6 bars < print low
  V2 tolerance : fail only if a weekly LOW < print low x 0.99 (1% tolerance)
  V3 tolerance2: same with 2% tolerance (sensitivity check)

Confirmation is identical in all variants: a weekly close above the
print week's high before any failure, same-bar conflict fails (low
checked first, as in production). Episodes are re-derived from raw
bars with the exact production print rule, on the 157 US tickers that
had an episode in capitulation_study_results.json (5y weekly bars),
so no 530-ticker refetch. Only episodes with a full 6-bar window AND
a +12w return are scored, so recent censored episodes (e.g. NVDA's
Nov 16 print, still inside its window) cannot tilt the comparison.
"""
import json
import sys
from collections import Counter
from pathlib import Path

import pandas as pd
import yfinance as yf

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import bollinger_scan as bs  # noqa: E402
from squeeze_scan import rsi_series  # noqa: E402

CONFIRM_WINDOW = 6


def find_episodes(c, h, l, v):
    mid = c.rolling(20).mean()
    sd = c.rolling(20).std(ddof=1)
    lower = mid - 2 * sd
    volr = v / v.rolling(20).mean()
    rsi = rsi_series(c)
    prints = []
    for i in range(len(c)):
        if pd.isna(lower.iloc[i]) or pd.isna(rsi.iloc[i]):
            continue
        if (float(volr.iloc[i]) >= 2 and float(rsi.iloc[i]) < 30
                and float(c.iloc[i]) <= float(lower.iloc[i])):
            prints.append(i)
    eps = []
    for i in prints:
        if eps and i - eps[-1]["last"] <= 3:
            eps[-1]["last"] = i
        else:
            eps.append({"i": i, "last": i})
    out = []
    for e in eps:
        i = e["i"]
        out.append({"i": i, "date": str(c.index[i].date()),
                    "print_high": float(h.iloc[i]),
                    "print_low": float(l.iloc[i]),
                    "close": float(c.iloc[i])})
    return out


def outcome(ep, c, h, l, variant):
    ph, pl = ep["print_high"], ep["print_low"]
    i = ep["i"]
    for k in range(i + 1, min(i + CONFIRM_WINDOW, len(c) - 1) + 1):
        lk, ck = float(l.iloc[k]), float(c.iloc[k])
        if variant == "close":
            failed = ck < pl
        elif variant == "tol1":
            failed = lk < pl * 0.99
        elif variant == "tol2":
            failed = lk < pl * 0.98
        else:  # current
            failed = lk < pl
        if failed:
            return "failed"
        if ck > ph:
            return "confirmed"
    return "expired"


def main():
    results = json.loads(
        (BASE / "capitulation_study_results.json").read_text())
    tickers = sorted({e["ticker"] for e in results["us"]})
    print(f"{len(tickers)} tickers with a US episode in the study",
          file=sys.stderr)
    rows = []
    for s in range(0, len(tickers), 100):
        chunk = tickers[s:s + 100]
        print(f"bars {s + 1}-{s + len(chunk)}...", file=sys.stderr)
        data = yf.download(chunk, period="5y", interval="1wk",
                           auto_adjust=False, progress=False, threads=True)
        for tk in chunk:
            try:
                df = data.xs(tk, axis=1, level=1) if isinstance(
                    data.columns, pd.MultiIndex) else data
                df = df.dropna(subset=["Close"])
                if len(df) < 60:
                    continue
                c = df["Close"].astype(float)
                c, dropped = bs.drop_incomplete_week(c)
                h = df["High"].astype(float)
                l = df["Low"].astype(float)
                v = df["Volume"].astype(float)
                if dropped:
                    h, l, v = h.iloc[:-1], l.iloc[:-1], v.iloc[:-1]
                for ep in find_episodes(c, h, l, v):
                    i = ep["i"]
                    # full 6-bar window + full 12w return required
                    if i + CONFIRM_WINDOW >= len(c) or i + 12 >= len(c):
                        continue
                    ep["ticker"] = tk
                    ep["ret_12w"] = round(
                        (float(c.iloc[i + 12]) / ep["close"] - 1) * 100, 1)
                    for var in ("current", "close", "tol1", "tol2"):
                        ep[var] = outcome(ep, c, h, l, var)
                    rows.append(ep)
            except Exception as e:
                print(f"  {tk} failed: {e}", file=sys.stderr)
                continue
    print(f"\nscored episodes (full window + 12w): {len(rows)}")
    variants = {"current": "V0 current (wick fail)",
                "close": "V1 close-based fail",
                "tol1": "V2 1% undercut tolerance",
                "tol2": "V3 2% undercut tolerance"}
    summary = {}
    for var, label in variants.items():
        conf = Counter(r[var] for r in rows)
        res = [r for r in rows if r[var] in ("confirmed", "failed")]
        conf_eps = [r for r in rows if r[var] == "confirmed"]
        fail_eps = [r for r in rows if r[var] == "failed"]
        def med(rs):
            s = sorted(rs)
            return s[len(s) // 2] if s else None
        print(f"\n=== {label}: {dict(conf)}"
              f" — confirmed share of resolved: "
              f"{conf['confirmed'] / max(len(res), 1) * 100:.0f}%")
        for name, grp in (("confirmed", conf_eps), ("failed", fail_eps)):
            rets = [r["ret_12w"] for r in grp]
            win = sum(1 for x in rets if x > 0) / max(len(rets), 1) * 100
            print(f"  {name}: n={len(grp)} +12w median "
                  f"{med(rets):+.1f}%  win {win:.0f}%")
        summary[var] = {"counts": dict(conf),
                        "confirmed_12w_median": med(
                            [r["ret_12w"] for r in conf_eps]),
                        "failed_12w_median": med(
                            [r["ret_12w"] for r in fail_eps])}
    # the separation test: which episodes flip off "failed", and did they
    # behave like winners?
    for var in ("close", "tol1", "tol2"):
        flipped = [r for r in rows if r["current"] == "failed"
                   and r[var] != "failed"]
        if flipped:
            rets = sorted(r["ret_12w"] for r in flipped)
            print(f"\n{variants[var]}: {len(flipped)} episodes flip off "
                  f"failed (of {sum(1 for r in rows if r['current'] == 'failed')} "
                  f"current failures); their +12w median "
                  f"{rets[len(rets) // 2]:+.1f}%, "
                  f"{sum(1 for x in rets if x > 0)}/{len(rets)} positive; "
                  f"new outcomes: {dict(Counter(r[var] for r in flipped))}")
            print("  flipped:", ", ".join(
                f"{r['ticker']} {r['date']} ({r['ret_12w']:+.1f}%)"
                for r in flipped))
    for tk in ("PYPL", "ALNY", "FIS"):
        hit = [r for r in rows if r["ticker"] == tk]
        for r in hit:
            print(f"{tk} {r['date']}: current={r['current']} "
                  f"close={r['close']} tol1={r['tol1']} tol2={r['tol2']} "
                  f"+12w {r['ret_12w']:+.1f}%")
        if not hit:
            print(f"{tk}: no scored episode (censored or none)")
    (BASE / "capitulation_ab_test_results.json").write_text(json.dumps(
        {"episodes": rows, "summary": summary}, indent=1,
        ensure_ascii=False))
    print("\nwrote capitulation_ab_test_results.json")


if __name__ == "__main__":
    main()
