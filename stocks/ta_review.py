#!/usr/bin/env python3
"""Weekly learning review for the watchlist TA system.

Runs on Saturdays (week complete) from the watchlist-ta-daily cron.
Buckets every matured, scored call in ta_calls.jsonl by the signal
snapshot stored with the call, computes win rates per bucket, and may
make BOUNDED adjustments to ta_config.json:

  - a bucket needs >= 15 matured calls AND a win rate at least 25
    points away from the overall win rate;
  - clustered evidence (John, 2026-12-09): pooled rows are not
    independent — one edition date is ~40 tickers sharing one
    market move — so a bucket ALSO needs >= 5 distinct edition
    dates (MIN_BUCKET_DATES) before it can move a parameter, and
    every review reports per-date accuracy;
  - each adjustment is one small step (weight +/-1, RSI cutoff +/-3,
    %B threshold +/-0.05), parameters stay inside fixed bounds;
  - at most 2 adjustments per review;
  - ambiguous evidence = no change; never adjust on a single miss.

Every review — change or deliberate no-change — is appended to
ta_learning_log.md with the bucket evidence. Prints a JSON summary;
`changes` lines are written for the daily update to quote.
"""
import json
import os
import statistics
import sys
from datetime import date

import ta_relative

BASE = os.path.dirname(os.path.abspath(__file__))
LEDGER = os.path.join(BASE, "ta_calls.jsonl")
CONFIG_JSON = os.path.join(BASE, "ta_config.json")
LOG = os.path.join(BASE, "ta_learning_log.md")

# China edition (John, 2026-12-03; spec §28): the Friday CN run
# reviews the CN calls ledger. The config stays shared with the US
# edition (one ta_config.json); the log is CN-only.
if "--cn" in sys.argv:
    LEDGER = os.path.join(BASE, "ta_calls_cn.jsonl")
    LOG = os.path.join(BASE, "ta_learning_log_cn.md")

MIN_BUCKET = 15
MIN_BUCKET_DATES = 5  # distinct edition dates (clustered evidence)
MIN_GAP = 25.0
MAX_CHANGES = 2
BOUNDS = {  # parameter -> (min, max, step)
    "weights.weekly": (1, 6, 1),
    "rsi_strong": (55, 70, 3),
    "rsi_weak": (35, 45, 3),
    "pct_b_threshold": (0.30, 0.70, 0.05),
}

CALL_SIGN = {"Up": 1, "Down": -1, "Sideways": 0}
BIAS_SIGN = {"Bullish": 1, "Bearish": -1, "Neutral": 0}


def get_param(cfg, path):
    cur = cfg
    for part in path.split("."):
        cur = cur[part]
    return cur


def set_param(cfg, path, value):
    parts = path.split(".")
    cur = cfg
    for part in parts[:-1]:
        cur = cur[part]
    cur[parts[-1]] = value


def bucket_of(row):
    """Feature buckets a scored call belongs to (from its snapshot)."""
    snap = row.get("snapshot")
    if not snap:
        return []
    call = row["call"]
    cs = CALL_SIGN[call]
    biases = snap.get("biases", {})
    rsi_d = (snap.get("rsi") or {}).get("daily")
    pctb_d = (snap.get("pct_b") or {}).get("daily")
    out = []
    wb = BIAS_SIGN.get(biases.get("weekly"), 0)
    if cs != 0 and wb != 0:
        out.append("with_weekly" if wb == cs else "against_weekly")
    if cs != 0 and all(BIAS_SIGN.get(biases.get(tf), 0) == cs
                       for tf in ("weekly", "daily", "4h")):
        out.append("aligned_all3")
    if (cs != 0 and wb == 0 and BIAS_SIGN.get(biases.get("daily"), 0) == 0
            and BIAS_SIGN.get(biases.get("4h"), 0) == cs):
        out.append("driven_by_4h")
    if rsi_d is not None:
        zone = ("rsi_lt30" if rsi_d < 30 else "rsi_30_45" if rsi_d < 45
                else "rsi_45_55" if rsi_d < 55 else "rsi_55_70" if rsi_d < 70
                else "rsi_gt70")
        out.append(zone)
    if call == "Up" and rsi_d is not None and rsi_d >= 60:
        out.append("high_rsi_up")
    if call == "Down" and rsi_d is not None and rsi_d <= 40:
        out.append("low_rsi_down")
    if pctb_d is not None and (pctb_d > 1 or pctb_d < 0):
        out.append("pctb_extreme")
    lean = snap.get("fund_lean")
    if lean == "confirm":
        out.append("fund_confirm")
    elif lean == "conflict":
        out.append("fund_conflict")
    return out


# Evidence -> parameter adjustment. Direction: a badly underperforming
# bucket tightens its own signal (harder to trigger); an outperforming
# bucket loosens it. Weekly-alignment evidence moves the weekly weight.
CANDIDATES = [
    # (bucket, param, direction when bucket UNDERperforms, when OVERperforms)
    ("against_weekly", "weights.weekly", +1, -1),
    ("high_rsi_up", "rsi_strong", +3, -3),
    ("low_rsi_down", "rsi_weak", -3, +3),
    ("pctb_extreme", "pct_b_threshold", +0.05, -0.05),
]


def _row_date(r):
    return r.get("date") or r.get("as_of") or "?"


def _split_stats(rows):
    """One context-split cell: absolute + benchmark-relative hit
    rates with clustered-date honesty (spec §32)."""
    hits = sum(1 for r in rows if r["correct"])
    dates = {_row_date(r) for r in rows}
    rel = [r for r in rows if r.get("rel_correct") is not None]
    rel_hits = sum(1 for r in rel if r["rel_correct"])
    excess = [r["rel_excess_pct"] for r in rows
              if r.get("rel_excess_pct") is not None]
    return {
        "n": len(rows), "hits": hits,
        "win_pct": round(hits / len(rows) * 100.0, 1) if rows else None,
        "distinct_dates": len(dates),
        "rel_n": len(rel), "rel_hits": rel_hits,
        "rel_win_pct": (round(rel_hits / len(rel) * 100.0, 1)
                        if rel else None),
        "mean_excess_pct": (round(statistics.mean(excess), 2)
                            if excess else None),
        "median_excess_pct": (round(statistics.median(excess), 2)
                              if excess else None),
        "conclusive": (len(rows) >= MIN_BUCKET
                       and len(dates) >= MIN_BUCKET_DATES),
    }


def context_splits(matured):
    """Matured-call splits by ledger context labels (spec §32):
    value_verdict and score tier (score_na rows bucket as n/a).
    Rows predating the labels are excluded, not bucketed as
    unknown. Reporting only — no adjustment reads these."""
    out = {"value_verdict": {}, "score_tier": {},
           "momentum_icons": {}, "momentum_norm": {},
           "sector_rs_state": {}, "sector_benchmark": {}}
    by_value, by_tier, by_icons, by_norm = {}, {}, {}, {}
    by_sector_state, by_sector_bench = {}, {}
    for r in matured:
        if "value_verdict" in r:
            by_value.setdefault(r.get("value_verdict") or "unknown",
                                []).append(r)
        if "score_tier" in r or "score_na" in r:
            key = ("n/a" if r.get("score_na")
                   else r.get("score_tier") or "unknown")
            by_tier.setdefault(key, []).append(r)
        if r.get("momentum_icons") is not None:
            by_icons.setdefault(str(r["momentum_icons"]), []).append(r)
        if r.get("momentum_norm") is not None:
            n = r["momentum_norm"]
            bucket = ("ge_0.65" if n >= 0.65 else
                      "0.45_0.65" if n >= 0.45 else
                      "0.30_0.45" if n >= 0.30 else
                      "0.15_0.30" if n > 0.15 else "le_0.15")
            by_norm.setdefault(bucket, []).append(r)
        if r.get("sector_rs_pct") is not None:
            import sector_rs as _srs
            _state = _srs.state_of(r.get("sector_rs_pct"),
                                   r.get("sector_rs_rising"))
            if _state:
                by_sector_state.setdefault(_state, []).append(r)
            if r.get("sector_benchmark"):
                by_sector_bench.setdefault(
                    r["sector_benchmark"], []).append(r)
    for name, groups in (("value_verdict", by_value),
                         ("score_tier", by_tier),
                         ("momentum_icons", by_icons),
                         ("momentum_norm", by_norm),
                         ("sector_rs_state", by_sector_state),
                         ("sector_benchmark", by_sector_bench)):
        for key in sorted(groups):
            out[name][key] = _split_stats(groups[key])
    return out


def _clustered(rows):
    """Per-edition-date accuracy (clustered view): pooled rows share
    edition dates and are not independent observations."""
    by_date = {}
    for r in rows:
        slot = by_date.setdefault(_row_date(r),
                                 {"date": _row_date(r), "n": 0,
                                  "correct": 0})
        slot["n"] += 1
        slot["correct"] += 1 if r["correct"] else 0
    out = []
    for d in sorted(by_date):
        s = by_date[d]
        s["pct"] = round(s["correct"] / s["n"] * 100.0, 1)
        out.append(s)
    return out


def main():
    rows = []
    if os.path.exists(LEDGER):
        with open(LEDGER) as f:
            rows = [json.loads(l) for l in f if l.strip()]
    matured = [r for r in rows if r.get("scored")]
    today = date.today().isoformat()

    with open(CONFIG_JSON) as f:
        cfg = json.load(f)

    stats = {}
    overall = None
    if matured:
        hits = sum(1 for r in matured if r["correct"])
        by_date = _clustered(matured)
        overall = {"n": len(matured), "hits": hits,
                   "win_pct": round(hits / len(matured) * 100.0, 1),
                   "distinct_dates": len(by_date),
                   "by_date": by_date,
                   # Benchmark-relative read (spec §31): calibration
                   # context only; no adjustment reads it.
                   "relative": ta_relative.relative_summary(rows),
                   # Context-label splits (spec §32): reporting
                   # only; no adjustment reads them.
                   "context_splits": context_splits(matured)}
        buckets = {}
        for r in matured:
            for b in bucket_of(r):
                buckets.setdefault(b, []).append(r)
        for name, rs in sorted(buckets.items()):
            h = sum(1 for r in rs if r["correct"])
            stats[name] = {"n": len(rs), "hits": h,
                           "win_pct": round(h / len(rs) * 100.0, 1),
                           "distinct_dates":
                               len({_row_date(r) for r in rs})}

    changes = []
    if overall:
        cands = []
        for bucket, param, under_step, over_step in CANDIDATES:
            s = stats.get(bucket)
            if not s or s["n"] < MIN_BUCKET:
                continue
            if s.get("distinct_dates", 0) < MIN_BUCKET_DATES:
                continue  # clustered: too few edition dates
            gap = s["win_pct"] - overall["win_pct"]
            if abs(gap) < MIN_GAP:
                continue
            step = under_step if gap < 0 else over_step
            cands.append((abs(gap), bucket, param, step, s))
        cands.sort(reverse=True)
        used_params = set()
        for _, bucket, param, step, s in cands:
            if len(changes) >= MAX_CHANGES or param in used_params:
                continue
            lo, hi, _ = BOUNDS[param]
            old = get_param(cfg, param)
            new = round(old + step, 2)
            if new < lo or new > hi or new == old:
                continue
            set_param(cfg, param, new)
            used_params.add(param)
            changes.append({
                "param": param, "old": old, "new": new, "bucket": bucket,
                "bucket_n": s["n"], "bucket_win_pct": s["win_pct"],
                "overall_win_pct": overall["win_pct"],
                "line": (f"{bucket} calls won {s['hits']}/{s['n']} "
                         f"({s['win_pct']}%) vs {overall['win_pct']}% overall "
                         f"— {param} {old}→{new}"),
            })
        if changes:
            with open(CONFIG_JSON, "w") as f:
                json.dump(cfg, f, indent=1, sort_keys=True)

    # ---- append the audit entry
    lines = [f"\n## Review — {today}"]
    if overall:
        lines.append(f"Matured calls: {overall['n']} · overall win rate "
                     f"{overall['win_pct']}% ({overall['hits']}/{overall['n']})"
                     f" over {overall['distinct_dates']} edition date(s)")
        lines.append("By date: " + " · ".join(
            f"{s['date']} {s['correct']}/{s['n']} ({s['pct']}%)"
            for s in overall["by_date"]))
        lines.extend(ta_relative.format_relative_lines(
            overall.get("relative")))
        splits = overall.get("context_splits") or {}
        if any(splits.values()):
            lines.append("Context splits (annotation only; "
                         "n · win% · rel win% · distinct dates):")
            for name in ("value_verdict", "score_tier",
                         "momentum_icons", "momentum_norm"):
                for key, s in (splits.get(name) or {}).items():
                    rel = (f"{s['rel_win_pct']}%"
                           if s["rel_win_pct"] is not None else "n/a")
                    verdict = ("" if s["conclusive"]
                               else " (not conclusive)")
                    lines.append(
                        f"- {name}={key}: {s['n']} · {s['win_pct']}%"
                        f" · rel {rel} · {s['distinct_dates']} dates"
                        f"{verdict}")
        if stats:
            lines.append("Buckets (n · win% · distinct dates):")
            for name, s in stats.items():
                lines.append(f"- {name}: {s['n']} · {s['win_pct']}% · "
                             f"{s['distinct_dates']} dates")
        else:
            lines.append("No snapshot buckets yet (early calls predate snapshots).")
    else:
        lines.append("No matured calls yet — nothing to learn from.")
    if changes:
        lines.append("Adjustments made:")
        for c in changes:
            lines.append(f"- {c['line']}")
    else:
        lines.append("Decision: no change — no bucket met the evidence bar "
                     f"(≥{MIN_BUCKET} matured calls over "
                     f"≥{MIN_BUCKET_DATES} distinct edition dates and "
                     f"≥{MIN_GAP:.0f} points "
                     "from the overall win rate), or evidence was ambiguous.")
    with open(LOG, "a") as f:
        f.write("\n".join(lines) + "\n")

    print(json.dumps({"date": today, "overall": overall, "buckets": stats,
                      "changes": changes}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
