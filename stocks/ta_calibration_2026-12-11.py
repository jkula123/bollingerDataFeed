#!/usr/bin/env python3
"""TA calibration analysis (John, 2026-12-11). Analysis only.

Slices scored ledger calls (US/CN separate), Sideways deep-dive with
relabeling simulations, trader-flag ledger stats, and a bearish-weekly
oversold-fade backtest on the weekly_param_study frame (a_current
bias + weekly RSI/%B/KDJ-J, production logic via weekly_param_study
helpers). No production parameter/config/spec changes.

Scoring rules verified against ledger rows (200/200 US, 30/30 CN):
  absolute: Up correct iff move_5d > +band; Down iff move < -band;
            Sideways iff |move| <= band. band = max(1%, 0.5*ATR%).
  relative: Up correct iff excess > 0; Down iff excess < 0;
            Sideways iff |excess| <= band. (Asymmetric: directional
            relative needs only sign, absolute needs beyond-band.)

Bucket verdicts: conclusive = n>=15 over >=5 distinct as_of dates;
suggestive = n>=15 over 2-4 dates; thin = otherwise. US scored set
spans exactly 5 dates, CN exactly 2, so CN can have no conclusive
bucket and US buckets are conclusive only if present on all 5 dates.
"""
import json
import os
import statistics as st
import sys
from collections import Counter, defaultdict

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)


def load(f):
    return [json.loads(l) for l in open(os.path.join(BASE, f))]


def vote(r):
    w = {"Bullish": 1, "Bearish": -1, "Neutral": 0}
    b = r["snapshot"]["biases"]
    return (3 * w[b["weekly"]] if "weekly" in b else 0) + \
        2 * w[b["daily"]] + 1 * w[b["4h"]]


def avail_weight(r):
    return 6 if "weekly" in r["snapshot"]["biases"] else 3


def verdict(n, dates):
    if n >= 15 and dates >= 5:
        return "conclusive"
    if n >= 15 and dates >= 2:
        return "suggestive"
    return "thin"


def bucket(rows, keyfn):
    groups = defaultdict(list)
    for r in rows:
        k = keyfn(r)
        groups["None" if k is None else k].append(r)
    out = []
    for k in sorted(groups, key=lambda x: str(x)):
        g = groups[k]
        n = len(g)
        dates = len(set(r["as_of"] for r in g))
        out.append({
            "bucket": str(k), "n": n, "dates": dates,
            "abs": 100 * sum(r["correct"] for r in g) / n,
            "rel": 100 * sum(r["rel_correct"] for r in g) / n,
            "move": st.mean(r["move_5d_pct"] for r in g),
            "exc": st.mean(r["rel_excess_pct"] for r in g),
            "verdict": verdict(n, dates),
        })
    return out


def table(title, rows, keyfn):
    print(f"\n### {title}\n")
    print("| Bucket | n | dates | Abs % | Rel % | Mean move % | "
          "Mean excess % | Verdict |")
    print("|---|---|---|---|---|---|---|---|")
    for b in bucket(rows, keyfn):
        print(f"| {b['bucket']} | {b['n']} | {b['dates']} | "
              f"{b['abs']:.1f} | {b['rel']:.1f} | {b['move']:+.2f} | "
              f"{b['exc']:+.2f} | {b['verdict']} |")


def cmf_state(v):
    if v is None:
        return None
    return "acc" if v > 0.05 else "dist" if v < -0.05 else "neutral"


def rsi_bucket(v):
    if v is None:
        return None
    return ("<30" if v < 30 else "30-40" if v < 40 else
            "40-60" if v < 60 else "60-70" if v < 70 else ">70")


def slices(name, rows):
    print(f"\n## {name} slices (scored n={len(rows)}, "
          f"dates={sorted(set(r['as_of'] for r in rows))})")
    table("By call", rows, lambda r: r["call"])
    table("By as_of date", rows, lambda r: r["as_of"])
    table("By regime (rel_regime)", rows, lambda r: r.get("rel_regime"))
    table("By monthly trend", rows, lambda r: r.get("monthly_trend"))
    table("By monthly MACD up", rows, lambda r: r.get("monthly_macd_up"))
    table("By CMF daily state", rows,
          lambda r: cmf_state(r.get("cmf_daily")))
    table("By CMF weekly state", rows,
          lambda r: cmf_state(r.get("cmf_weekly")))
    table("Quiet accumulating", rows,
          lambda r: r.get("cmf_accumulating"))
    table("Quiet distributing", rows,
          lambda r: r.get("cmf_distributing"))
    table("By momentum icons", rows, lambda r: r.get("momentum_icons"))
    table("By momentum icons grouped", rows,
          lambda r: ("0-1" if (r.get("momentum_icons") or 0) <= 1 else
                     "2-3" if r["momentum_icons"] <= 3 else "4-5"))
    table("By weekly bias", rows,
          lambda r: r["snapshot"]["biases"].get("weekly"))
    table("By daily bias", rows,
          lambda r: r["snapshot"]["biases"]["daily"])
    table("By short-TF bias", rows,
          lambda r: r["snapshot"]["biases"]["4h"])
    table("By weekly structure", rows,
          lambda r: r["snapshot"]["structure"].get("weekly"))
    table("By daily structure", rows,
          lambda r: r["snapshot"]["structure"]["daily"])
    table("By weekly RSI bucket", rows,
          lambda r: rsi_bucket(r["snapshot"]["rsi"].get("weekly")))
    table("By daily RSI bucket", rows,
          lambda r: rsi_bucket(r["snapshot"]["rsi"]["daily"]))
    table("By fund lean", rows,
          lambda r: r["snapshot"].get("fund_lean"))
    table("By fund sharp conflict", rows,
          lambda r: r["snapshot"].get("fund_sharp_conflict"))
    table("By vote", rows, lambda r: vote(r))
    for tf in ("weekly", "daily"):
        for bias in ("Bullish", "Bearish"):
            sub = [r for r in rows
                   if r["snapshot"]["biases"].get(tf) == bias]
            if sub:
                sgn = 1 if bias == "Bullish" else -1
                print(f"{tf} {bias}: n={len(sub)} "
                      f"dates={len(set(r['as_of'] for r in sub))} "
                      f"move-in-dir "
                      f"{100*sum(sgn*r['move_5d_pct']>0 for r in sub)/len(sub):.1f}% "
                      f"excess-in-dir "
                      f"{100*sum(sgn*r['rel_excess_pct']>0 for r in sub)/len(sub):.1f}% "
                      f"mean move {st.mean(r['move_5d_pct'] for r in sub):+.2f}%")
    sub = [r for r in rows if "align_up" in r]
    if sub:
        print(f"\n(alignment labels on {len(sub)} scored rows, "
              f"dates {sorted(set(r['as_of'] for r in sub))})")
        table("By align_up count", sub, lambda r: r["align_up"])
        table("By align_down count", sub, lambda r: r["align_down"])
        table("By alignment net (up-down)", sub,
              lambda r: r["align_up"] - r["align_down"])
    sub = [r for r in rows if r.get("sector_rs_rising") is not None]
    if sub:
        table("By sector RS rising", sub,
              lambda r: r["sector_rs_rising"])
    # call x monthly, call x cmf quiet
    table("Call x monthly trend", rows,
          lambda r: f"{r['call']} / {r.get('monthly_trend')}")
    table("Down call x weekly RSI<40", [r for r in rows
                                        if r["call"] == "Down"],
          lambda r: (r["snapshot"]["rsi"].get("weekly") or 99) < 40)
    table("Up call x weekly RSI>60", [r for r in rows
                                      if r["call"] == "Up"],
          lambda r: (r["snapshot"]["rsi"].get("weekly") or 0) > 60)


def correct_for(call, move, band):
    return (move > band if call == "Up" else
            move < -band if call == "Down" else abs(move) <= band)


def rel_correct_for(call, exc, band):
    return (exc > 0 if call == "Up" else
            exc < 0 if call == "Down" else abs(exc) <= band)


def sideways(name, rows):
    sw = [r for r in rows if r["call"] == "Sideways"]
    print(f"\n## {name} Sideways deep-dive (n={len(sw)})")
    if not sw:
        print("No Sideways calls in scored set.")
        return
    moves = sorted(r["move_5d_pct"] for r in sw)
    print(f"moves %: min {moves[0]:+.2f} med {st.median(moves):+.2f} "
          f"max {moves[-1]:+.2f} mean {st.mean(moves):+.2f}")
    print("abs-correct", sum(r["correct"] for r in sw),
          "rel-correct", sum(r["rel_correct"] for r in sw))
    print("failures broke up (move>band):",
          sum(r["move_5d_pct"] > r["score_band_pct"] for r in sw),
          " broke down:",
          sum(r["move_5d_pct"] < -r["score_band_pct"] for r in sw))
    print("vote dist", Counter(vote(r) for r in sw))
    print("bias combos", Counter(
        (r["snapshot"]["biases"].get("weekly"),
         r["snapshot"]["biases"]["daily"],
         r["snapshot"]["biases"]["4h"]) for r in sw))
    print("weekly structure", Counter(
        r["snapshot"]["structure"].get("weekly") for r in sw))
    print("daily structure", Counter(
        r["snapshot"]["structure"]["daily"] for r in sw))
    for r in sorted(sw, key=lambda x: x["as_of"]):
        print(f"  {r['as_of']} {r['ticker']} vote={vote(r):+d} "
              f"W/D/S={r['snapshot']['biases'].get('weekly')}/"
              f"{r['snapshot']['biases']['daily']}/"
              f"{r['snapshot']['biases']['4h']} "
              f"structW={r['snapshot']['structure'].get('weekly')} "
              f"move={r['move_5d_pct']:+.2f} band={r['score_band_pct']:.2f} "
              f"abs={r['correct']} rel={r['rel_correct']}")
    # simulations on full scored set
    def acc(callfn, subset=rows):
        cs = [callfn(r) for r in subset]
        pairs = [(c, r) for c, r in zip(cs, subset) if c]
        a = sum(correct_for(c, r["move_5d_pct"], r["score_band_pct"])
                for c, r in pairs)
        rl = sum(rel_correct_for(c, r["rel_excess_pct"],
                                 r["score_band_pct"]) for c, r in pairs)
        return (f"n={len(pairs)} abs {100*a/len(pairs):.1f}% "
                f"rel {100*rl/len(pairs):.1f}%")
    print("\nSimulations (full scored set):")
    print(" baseline:", acc(lambda r: r["call"]))
    print(" exclude Sideways (No-edge relabel):",
          acc(lambda r: None if r["call"] == "Sideways" else r["call"]))
    print(" Sideways->direction by vote sign (0 stays):",
          acc(lambda r: ("Up" if vote(r) > 0 else
                         "Down" if vote(r) < 0 else "Sideways")
              if r["call"] == "Sideways" else r["call"]))
    print(" Sideways->direction by vote sign (0 -> Down, regime):",
          acc(lambda r: ("Up" if vote(r) > 0 else "Down")
              if r["call"] == "Sideways" else r["call"]))
    for cutoff in (1, 3):
        print(f" call_cutoff={cutoff}:",
              acc(lambda r, c=cutoff:
                  "Up" if vote(r) >= c * avail_weight(r) / 6 else
                  "Down" if vote(r) <= -c * avail_weight(r) / 6
                  else "Sideways"))
    for mult in (1.5, 2.0):
        a = sum(abs(r["move_5d_pct"]) <= mult * r["score_band_pct"]
                for r in sw)
        print(f" Sideways band x{mult}: abs-correct {a}/{len(sw)} "
              f"= {100*a/len(sw):.1f}%")
    # structure-gated sideways
    def struct_gated(r):
        if r["call"] != "Sideways":
            return r["call"]
        s = r["snapshot"]["structure"].get("weekly")
        return ("Up" if s == "HH/HL" else
                "Down" if s == "LH/LL" else "Sideways")
    print(" Sideways only if weekly structure mixed, else by structure:",
          acc(struct_gated))


def flags(name, f):
    rows = load(f)
    closed = [r for r in rows if r["status"] == "closed"]
    open_ = [r for r in rows if r["status"] == "open"]
    print(f"\n## {name} trader flags: {len(rows)} rows, "
          f"{len(closed)} closed, {len(open_)} open")
    print(" by side", Counter(r["side"] for r in rows),
          "shadow_only", sum(bool(r.get("shadow_only")) for r in rows))
    print(" entry dates", Counter(r["date"] for r in rows))
    if closed:
        rs = [r["r_multiple"] for r in closed]
        print(f" closed R: {rs} sum {sum(rs):+.2f} mean {st.mean(rs):+.3f} "
              f"wins {sum(x > 0 for x in rs)}/{len(rs)}")
        print(" close reasons", Counter(r["close_reason"] for r in closed))
    rr = [r["rr"] for r in rows if r.get("rr") is not None]
    if rr:
        print(f" entry RR: min {min(rr):.2f} med {st.median(rr):.2f} "
              f"max {max(rr):.2f}; RR<1: {sum(x < 1 for x in rr)}/{len(rr)}")


def fade_backtest():
    """Bearish weekly bias oversold-fade on weekly_param_study frame."""
    import weekly_param_study as wps
    import ta_watchlist as tw
    watch, sample = wps.load_universe()
    frames = wps.fetch_frames(watch + sample)
    spy = frames["SPY"]
    spy_close = spy["Close"]
    spy_by_date = {d: float(spy_close.iloc[i])
                   for i, d in enumerate(spy.index)}
    rows = []
    for sym, df in frames.items():
        if len(df) < wps.MIN_BARS:
            continue
        b = wps.series_bundle(df)
        close = b["close"]
        dates = df.index
        for t in range(wps.WARMUP, len(df) - 4):
            pa = wps.pa_legs(df, b, t)
            bias, score, _ = tw.timeframe_bias(
                wps.ind_for(b, t, "a_current", pa), tf="weekly")
            fwd1 = float(close.iloc[t + 1] / close.iloc[t] - 1) * 100
            fwd4 = float(close.iloc[t + 4] / close.iloc[t] - 1) * 100
            s0 = spy_by_date.get(dates[t])
            s1 = spy_by_date.get(dates[t + 1])
            s4 = spy_by_date.get(dates[t + 4])
            exc1 = fwd1 - (s1 / s0 - 1) * 100 if s0 and s1 else None
            exc4 = fwd4 - (s4 / s0 - 1) * 100 if s0 and s4 else None
            def v(s):
                x = s.iloc[t]
                return None if x != x else float(x)
            rows.append({"ticker": sym, "date": dates[t], "bias": bias,
                         "score": score, "rsi": v(b["rsi14"]),
                         "pct_b": v(b["pctb20"]), "kdj_j": v(b["kdj_j"]),
                         "fwd1": fwd1, "fwd4": fwd4,
                         "exc1": exc1, "exc4": exc4,
                         "watch": sym in watch})
    import pickle
    with open("/tmp/calibration_fade_rows.pkl", "wb") as fh:
        pickle.dump(rows, fh)
    print(f"\nfade frame rows {len(rows)} names "
          f"{len(set(r['ticker'] for r in rows))} dates "
          f"{len(set(r['date'] for r in rows))}")

    def stats(sub, label):
        bull = [r for r in sub if r["bias"] == "Bullish"]
        bear = [r for r in sub if r["bias"] == "Bearish"]
        out = [label, f"n={len(sub)} bull={len(bull)} bear={len(bear)}"]
        for h in ("1", "4"):
            bh = 100 * sum(r[f"fwd{h}"] > 0 for r in bull) / max(len(bull), 1)
            sh = 100 * sum(r[f"fwd{h}"] < 0 for r in bear) / max(len(bear), 1)
            da = 100 * (sum(r[f"fwd{h}"] > 0 for r in bull) +
                        sum(r[f"fwd{h}"] < 0 for r in bear)) / \
                max(len(bull) + len(bear), 1)
            out.append(f"{h}w bull {bh:.1f} bear {sh:.1f} dir {da:.1f}")
        print(" | ".join(out))

    def variant(name, fn):
        sub = []
        for r in rows:
            r2 = dict(r)
            r2["bias"] = fn(r)
            sub.append(r2)
        stats(sub, name)

    stats(rows, "baseline a_current")
    for thr in (30, 35, 40):
        variant(f"bearish&rsi<{thr}->Neutral",
                lambda r, t=thr: "Neutral" if r["bias"] == "Bearish"
                and r["rsi"] is not None and r["rsi"] < t else r["bias"])
        variant(f"bearish&rsi<{thr}->Bullish (contrarian)",
                lambda r, t=thr: "Bullish" if r["bias"] == "Bearish"
                and r["rsi"] is not None and r["rsi"] < t else r["bias"])
        aff = [r for r in rows if r["bias"] == "Bearish"
               and r["rsi"] is not None and r["rsi"] < thr]
        if aff:
            print(f"  affected bearish&rsi<{thr}: n={len(aff)} "
                  f"dates={len(set(r['date'] for r in aff))} "
                  f"fwd1 mean {st.mean(r['fwd1'] for r in aff):+.2f} "
                  f"hit-down {100*sum(r['fwd1']<0 for r in aff)/len(aff):.1f}% "
                  f"fwd4 mean {st.mean(r['fwd4'] for r in aff):+.2f} "
                  f"hit-down {100*sum(r['fwd4']<0 for r in aff)/len(aff):.1f}% "
                  f"exc4 mean {st.mean(r['exc4'] for r in aff if r['exc4'] is not None):+.2f}")
    variant("bearish&pct_b<0->Neutral",
            lambda r: "Neutral" if r["bias"] == "Bearish"
            and r["pct_b"] is not None and r["pct_b"] < 0 else r["bias"])
    variant("bearish&kdj_j<=0->Neutral",
            lambda r: "Neutral" if r["bias"] == "Bearish"
            and r["kdj_j"] is not None and r["kdj_j"] <= 0 else r["bias"])
    variant("bullish&rsi>70->Neutral (symmetric)",
            lambda r: "Neutral" if r["bias"] == "Bullish"
            and r["rsi"] is not None and r["rsi"] > 70 else r["bias"])
    # bearish by rsi bucket
    bear = [r for r in rows if r["bias"] == "Bearish"]
    for lo, hi in ((0, 30), (30, 40), (40, 50), (50, 100)):
        sub = [r for r in bear if r["rsi"] is not None
               and lo <= r["rsi"] < hi]
        if sub:
            print(f"bearish rsi {lo}-{hi}: n={len(sub)} "
                  f"hit1 {100*sum(r['fwd1']<0 for r in sub)/len(sub):.1f} "
                  f"hit4 {100*sum(r['fwd4']<0 for r in sub)/len(sub):.1f} "
                  f"fwd4 mean {st.mean(r['fwd4'] for r in sub):+.2f}")
    bull = [r for r in rows if r["bias"] == "Bullish"]
    for lo, hi in ((0, 50), (50, 60), (60, 70), (70, 100)):
        sub = [r for r in bull if r["rsi"] is not None
               and lo <= r["rsi"] < hi]
        if sub:
            print(f"bullish rsi {lo}-{hi}: n={len(sub)} "
                  f"hit1 {100*sum(r['fwd1']>0 for r in sub)/len(sub):.1f} "
                  f"hit4 {100*sum(r['fwd4']>0 for r in sub)/len(sub):.1f} "
                  f"fwd4 mean {st.mean(r['fwd4'] for r in sub):+.2f}")


if __name__ == "__main__":
    us = [r for r in load("ta_calls.jsonl") if r["scored"]]
    cn = [r for r in load("ta_calls_cn.jsonl") if r["scored"]]
    slices("US", us)
    slices("CN", cn)
    sideways("US", us)
    sideways("CN", cn)
    flags("US", "ta_trades.jsonl")
    flags("CN", "ta_trades_cn.jsonl")
    if "--fade" in sys.argv:
        fade_backtest()
