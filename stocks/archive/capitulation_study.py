#!/usr/bin/env python3
"""Study: does the weekly capitulation rule work on China stocks
vs the US? (John, 2026-12-06.)

Identical machinery on both universes — CSI 300 (today's
constituents) and the US 530 — over the same 5-year window of
closed weekly bars, production definitions (bollinger_scan
volume_ratio / wilder_rsi, 20-period lower band):

  print = volume >= 2x its 20-bar average AND RSI(14) < 30 AND
          close at/below the lower band, same bar.

Prints are clustered into episodes (a new episode starts when
the previous print was more than 3 bars ago; graded from the
cluster's first print — mirrors the dashboard section's 3-week
retention). Each episode is graded:
  - forward returns at +4 / +8 / +12 / +26 weekly closes
  - low_held at each horizon (no weekly low below the print
    week's low inside the horizon)
  - the production confirmation outcome within 6 bars (weekly
    close above the print week's high before any weekly low
    breaks the print week's low = confirmed; low breaks first =
    failed; neither = expired)

Survivorship note: both universes are TODAY's constituents run
back over history — the bias applies to both sides equally, so
the comparison is fair even if the absolute levels are flattered.
"""
import json
import sys
from pathlib import Path

import pandas as pd
import yfinance as yf

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import bollinger_scan as bs  # noqa: E402
from squeeze_scan import rsi_series  # noqa: E402

HORIZONS = (4, 8, 12, 26)
CONFIRM_WINDOW = 6


def episodes_for(c, h, l, v):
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
        ep = {"date": str(c.index[i].date()),
              "print_high": float(h.iloc[i]),
              "print_low": float(l.iloc[i]),
              "close": float(c.iloc[i])}
        for hz in HORIZONS:
            if i + hz < len(c):
                ep[f"ret_{hz}w"] = round(
                    (float(c.iloc[i + hz]) / ep["close"] - 1) * 100, 1)
                window = l.iloc[i + 1:i + hz + 1]
                ep[f"low_held_{hz}w"] = bool(
                    len(window) and float(window.min()) > ep["print_low"])
        outcome = "expired"
        for k in range(i + 1, min(i + CONFIRM_WINDOW, len(c) - 1) + 1):
            if float(l.iloc[k]) < ep["print_low"]:
                outcome = "failed"
                break
            if float(c.iloc[k]) > ep["print_high"]:
                outcome = "confirmed"
                break
        ep["confirm"] = outcome
        out.append(ep)
    return out


def run_universe(tickers, label):
    all_eps = []
    covered = 0
    for i in range(0, len(tickers), 100):
        chunk = tickers[i:i + 100]
        print(f"{label}: bars {i + 1}-{i + len(chunk)}...",
              file=sys.stderr)
        try:
            data = yf.download(chunk, period="5y", interval="1wk",
                               auto_adjust=False, progress=False,
                               threads=True)
        except Exception as e:
            print(f"  chunk failed: {e}", file=sys.stderr)
            continue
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
                eps = episodes_for(c, h, l, v)
                for e in eps:
                    e["ticker"] = tk
                all_eps.extend(eps)
                covered += 1
            except Exception:
                continue
    return all_eps, covered


def summarize(eps, covered, label):
    print(f"\n=== {label}: {len(eps)} episodes across {covered} stocks "
          f"(~{len(eps) / max(covered, 1) / 5:.2f} per stock-year)")
    from collections import Counter
    conf = Counter(e["confirm"] for e in eps)
    res = [e for e in eps if e["confirm"] in ("confirmed", "failed")]
    print(f"  confirmation: {dict(conf)}"
          + (f" — confirmed share of resolved: "
             f"{conf['confirmed'] / max(len(res), 1) * 100:.0f}%"
             if res else ""))
    for hz in HORIZONS:
        done = [e for e in eps if f"ret_{hz}w" in e]
        if not done:
            continue
        rets = sorted(e[f"ret_{hz}w"] for e in done)
        med = rets[len(rets) // 2]
        held = sum(1 for e in done if e[f"low_held_{hz}w"])
        win = sum(1 for e in done if e[f"ret_{hz}w"] > 0)
        print(f"  +{hz}w: n={len(done)} median {med:+.1f}%  "
              f"win {win / len(done) * 100:.0f}%  "
              f"low held {held / len(done) * 100:.0f}%")
    conf_eps = [e for e in eps if e["confirm"] == "confirmed"]
    if conf_eps:
        done = [e for e in conf_eps if "ret_12w" in e]
        if done:
            rets = sorted(e["ret_12w"] for e in done)
            print(f"  CONFIRMED only, +12w: n={len(done)} "
                  f"median {rets[len(rets) // 2]:+.1f}%")
    return {"episodes": len(eps), "covered": covered,
            "confirm": dict(conf)}


def main():
    cn = json.loads((BASE / "cn_universe.json").read_text())
    cn_tickers = list(cn["tickers"])
    us_tickers = [t for t in bs.build_universe()
                  if t not in bs.EXCLUDE_BROKEN_HISTORY]
    cn_eps, cn_cov = run_universe(cn_tickers, "CN")
    us_eps, us_cov = run_universe(us_tickers, "US")
    summarize(cn_eps, cn_cov, "CHINA (CSI 300)")
    summarize(us_eps, us_cov, "US (530)")
    (BASE / "capitulation_study_results.json").write_text(json.dumps(
        {"cn": cn_eps, "us": us_eps}, indent=1, ensure_ascii=False))
    print("\nwrote capitulation_study_results.json")


if __name__ == "__main__":
    main()
