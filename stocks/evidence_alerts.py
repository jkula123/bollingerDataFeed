#!/usr/bin/env python3
"""Evidence-threshold alerts (John approved 2026-12-10).

Surface each evidence cell ONCE, the first time it becomes
decision-grade: n >= 15 AND >= 5 distinct dates (clustered dates
are not independent observations; ta_spec §16, signal_scorecard.md).
Silent otherwise. No rule, display or dashboard change — this only
reports that a cell crossed the bar; acting on it stays a human
calibration decision.

Cells checked:
- Signal scorecard: signal x region x horizon (5/20/60), from
  signal_scorecard.summarize() over stored episode horizons.
- TA calibration (US + CN): absolute overall / by call / snapshot
  buckets (ta_review.bucket_of) / context splits (value verdict,
  score tier) / ledger-label splits (monthly trend, CMF state,
  CMF accumulating/distributing, alignment net sign,
  estimate-revision state),
  plus benchmark-relative primary overall / by call / by regime
  (ta_relative.relative_summary; secondary benchmark excluded so
  the same evidence does not alert twice).

State: evidence_alerts_state.json (gitignored via *_state.json),
flock + atomic replace via state_io. Records alerted cell keys
with first-crossing date + stats. Idempotent: a rerun emits
nothing new, and a cell that later drops below the bar never
re-alerts. A corrupt state file raises rather than re-alerting
everything.

CLI: prints one human line per newly conclusive cell, nothing
when none (exit 0). --json prints {"newly_conclusive": [...]}
always. --dry-run reports without marking state. --score-signals
first syncs legacy ledgers and scores matured scorecard horizons
(downloads); default reads stored horizons only, so the Saturday
cron should run signal_scorecard.py before this.
"""
import argparse
import json
import os
import sys
from datetime import date

import signal_scorecard
import ta_relative
import ta_review
from state_io import file_lock, save_json_atomic

BASE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(BASE, "evidence_alerts_state.json")
MIN_N = 15
MIN_DATES = 5
TA_LEDGERS = {"us": os.path.join(BASE, "ta_calls.jsonl"),
              "cn": os.path.join(BASE, "ta_calls_cn.jsonl")}


def _cell(source, region, name, n, dates, hit_rate=None,
          mean_excess_pct=None, median_excess_pct=None, **extra):
    out = {"source": source, "region": region, "cell": name,
           "key": f"{source}:{region}:{name}",
           "n": n, "dates": dates, "distinct_dates": dates,
           "hit_rate": hit_rate,
           "mean_excess_pct": mean_excess_pct,
           "median_excess_pct": median_excess_pct,
           "conclusive": n >= MIN_N and dates >= MIN_DATES}
    out.update(extra)
    return out


def signal_cells(rows=None):
    if rows is None:
        rows = signal_scorecard.load_episodes()
    return [_cell("signal", s["region"],
                  f"{s['signal']}:{s['horizon']}d",
                  s["n_matured"], s["distinct_dates"],
                  hit_rate=s["hit_rate"],
                  mean_excess_pct=s["mean_excess_pct"],
                  median_excess_pct=s["median_excess_pct"])
            for s in signal_scorecard.summarize(rows)]


def _abs_cell(region, name, stats):
    return _cell("ta", region, f"absolute:{name}", stats["n"],
                 stats["distinct_dates"],
                 hit_rate=stats.get("win_pct"),
                 mean_excess_pct=stats.get("mean_excess_pct"),
                 median_excess_pct=stats.get("median_excess_pct"),
                 rel_hit_rate=stats.get("rel_win_pct"))


def _label_splits(matured):
    """Ledger-label split cells (monthly/CMF/alignment/est-rev).
    Rows predating a label, or with a null label, are excluded."""
    def align_key(r):
        up, down = r.get("align_up"), r.get("align_down")
        if up is None or down is None:
            return None
        return ("positive" if up > down else
                "negative" if down > up else "zero")

    specs = [("monthly_trend", lambda r: r.get("monthly_trend")),
             ("cmf_state", lambda r: r.get("cmf_state")),
             ("cmf_accumulating",
              lambda r: (None if r.get("cmf_accumulating") is None
                         else str(r["cmf_accumulating"]).lower())),
             ("cmf_distributing",
              lambda r: (None if r.get("cmf_distributing") is None
                         else str(r["cmf_distributing"]).lower())),
             ("alignment_net", align_key),
             ("momentum_icons",
              lambda r: (None if r.get("momentum_icons") is None
                         else str(r["momentum_icons"]))),
             ("sector_rs_state",
              lambda r: __import__("sector_rs").state_of(
                  r.get("sector_rs_pct"), r.get("sector_rs_rising"))),
             ("est_rev_state", lambda r: r.get("est_rev_state"))]
    out = {}
    for name, keyfn in specs:
        groups = {}
        for r in matured:
            k = keyfn(r)
            if k is not None:
                groups.setdefault(str(k), []).append(r)
        for k in sorted(groups):
            out[f"{name}={k}"] = ta_review._split_stats(groups[k])
    return out


def ta_cells(region, rows):
    matured = [r for r in rows if r.get("scored")]
    cells = []
    if matured:
        cells.append(_abs_cell(region, "overall",
                               ta_review._split_stats(matured)))
        for call in ("Up", "Down", "Sideways"):
            sub = [r for r in matured if r.get("call") == call]
            if sub:
                cells.append(_abs_cell(
                    region, f"by_call={call}",
                    ta_review._split_stats(sub)))
        buckets = {}
        for r in matured:
            for b in ta_review.bucket_of(r):
                buckets.setdefault(b, []).append(r)
        for name in sorted(buckets):
            cells.append(_abs_cell(
                region, f"bucket={name}",
                ta_review._split_stats(buckets[name])))
        splits = ta_review.context_splits(matured)
        for split_name in ("value_verdict", "score_tier",
                           "momentum_icons", "momentum_norm",
                           "sector_rs_state", "sector_benchmark"):
            for key in sorted(splits.get(split_name) or {}):
                cells.append(_abs_cell(
                    region, f"{split_name}={key}",
                    splits[split_name][key]))
        for name, stats in _label_splits(matured).items():
            cells.append(_abs_cell(region, name, stats))
    rel = ta_relative.relative_summary(rows)
    if rel:
        def rel_cell(name, s):
            return _cell("ta", region, f"relative:{name}", s["n"],
                         s["distinct_dates"], hit_rate=s["hit_pct"],
                         mean_excess_pct=s["mean_excess_pct"],
                         median_excess_pct=s["median_excess_pct"],
                         benchmark=rel.get("benchmark"))
        cells.append(rel_cell("overall", rel["overall"]))
        for call in sorted(rel.get("by_call") or {}):
            cells.append(rel_cell(f"by_call={call}",
                                  rel["by_call"][call]))
        for regime in sorted(rel.get("by_regime") or {}):
            cells.append(rel_cell(f"by_regime={regime}",
                                  rel["by_regime"][regime]))
    return cells


def ai_opinion_cells(base=BASE):
    """Cells from stored ai_opinion_scores.json (written by
    ai_opinion.py --score); no download here."""
    path = os.path.join(base, "ai_opinion_scores.json")
    if not os.path.exists(path):
        return []
    try:
        summary = json.load(open(path)).get("summary") or []
    except Exception:
        return []
    cells = []
    for s in summary:
        group = s.get("group") or "overall"
        region = "cn" if "region=cn" in group else "us"
        cells.append(_cell(
            "ai_opinion", region, f"{group}:{s['horizon']}d",
            s["n"], s["distinct_dates"], hit_rate=s.get("hit_rate"),
            mean_excess_pct=s.get("mean_excess_pct"),
            median_excess_pct=s.get("median_excess_pct")))
    return cells


def collect_cells(signal_rows=None, ta_rows_by_region=None):
    cells = signal_cells(signal_rows) + ai_opinion_cells()
    if ta_rows_by_region is None:
        ta_rows_by_region = {}
        for region, path in TA_LEDGERS.items():
            rows = []
            if os.path.exists(path):
                with open(path) as f:
                    rows = [json.loads(l) for l in f if l.strip()]
            ta_rows_by_region[region] = rows
    for region in ("us", "cn"):
        cells.extend(ta_cells(region,
                              ta_rows_by_region.get(region) or []))
    return cells


def _load_state(path):
    if not os.path.exists(path):
        return {"alerted": {}}
    with open(path) as f:
        state = json.load(f)  # corrupt state must raise, not reset
    if not isinstance(state, dict) or \
            not isinstance(state.get("alerted"), dict):
        raise ValueError(f"bad evidence alert state: {path}")
    return state


def check(cells, state_path=STATE, today=None, dry_run=False):
    """Newly conclusive cells; marks them alerted unless dry_run.
    Read-modify-write under one lock so overlapping runs cannot
    double-alert."""
    today = today or date.today().isoformat()
    with file_lock(state_path):
        state = _load_state(state_path)
        newly = [c for c in cells if c["conclusive"]
                 and c["key"] not in state["alerted"]]
        if newly and not dry_run:
            for c in newly:
                state["alerted"][c["key"]] = {
                    "first_seen": today,
                    "n": c["n"], "dates": c["dates"],
                    "hit_rate": c["hit_rate"],
                    "mean_excess_pct": c["mean_excess_pct"],
                    "median_excess_pct": c["median_excess_pct"],
                }
            save_json_atomic(state_path, state, indent=1,
                             sort_keys=True)
    return newly


def format_line(c):
    parts = [f"Evidence conclusive: {c['source']} {c['region']} "
             f"{c['cell']} — n={c['n']} over {c['dates']} dates"]
    if c.get("hit_rate") is not None:
        parts.append(f"hit {c['hit_rate']:.1f}%")
    if c.get("mean_excess_pct") is not None:
        parts.append(f"mean excess {c['mean_excess_pct']:+.2f}%")
    if c.get("median_excess_pct") is not None:
        parts.append(f"median {c['median_excess_pct']:+.2f}%")
    return ", ".join(parts)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--json", action="store_true",
                   help="machine-readable output (always prints)")
    p.add_argument("--dry-run", action="store_true",
                   help="report crossings without marking state")
    p.add_argument("--score-signals", action="store_true",
                   help="sync + score scorecard horizons first "
                        "(downloads); default stored horizons only")
    p.add_argument("--state", default=STATE,
                   help="state file path (tests)")
    args = p.parse_args(argv)
    signal_rows = None
    if args.score_signals:
        signal_scorecard.sync_legacy_ledgers()
        signal_rows = signal_scorecard.score_all()
    newly = check(collect_cells(signal_rows=signal_rows),
                  state_path=args.state, dry_run=args.dry_run)
    if args.json:
        print(json.dumps({"newly_conclusive": newly}, indent=1))
    else:
        for c in newly:
            print(format_line(c))
    return 0


if __name__ == "__main__":
    sys.exit(main())
