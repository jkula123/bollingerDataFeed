#!/usr/bin/env python3
"""Recompute trap/opportunity for the existing rows in the four CN
dashboard JSONs with the CN fifth sign wired in (audit fix #1,
2026-11-28).

score_list.trap_reasons / opp_reasons read insider_net_dollars_3m /
f13_net_dollars for the fifth sign (insider/fund flow); CN rows never
carry those fields, so the sign could never fire for China and CN
opportunity silently needed 4 of the remaining 4 signs instead of
4 of 5. cn_scan.add_trap_opportunity_cn now computes that sign from
cn_insider_net (trap < -¥25M, opportunity > +¥5M, trailing 90d) and
cn_inst_net_value (beyond ±0.1% of market cap QoQ) — the CN Backing
leg's bars. Future CN dumps produce this natively via
enrich_cn_rows; this patch brings the stored rows up to date.

Only trap/opp fields change: trap_count, opp_count, trap_flag,
opp_flag, trap_tip, opp_tip, plus the flag line inside score_tip
(describe_score embeds it; it is replaced / inserted / removed to
match the new flag, nothing else in the tip is touched). is_new and
every other field are verified unchanged. mark_new is never called.
"""
import copy
import json
from collections import Counter
from pathlib import Path

import cn_scan

BASE = Path("/home/hatch/workspace/stocks")
FILES = [
    BASE / "dashboard_data_cn.json",
    BASE / "dashboard_data_cn_monthly.json",
    BASE / "dashboard_data_cn_tops.json",
    BASE / "dashboard_data_cn_monthly_tops.json",
]
ALLOWED = {"trap_count", "opp_count", "trap_flag", "opp_flag",
           "trap_tip", "opp_tip", "score_tip"}


def _flag_line(r):
    if r.get("trap_flag") and r.get("trap_tip"):
        return f"\U0001faa4 {r['trap_tip']}"
    if r.get("opp_flag") and r.get("opp_tip"):
        return f"\U0001f3af {r['opp_tip']}"
    return None


def _fix_score_tip(row, old_row, warnings):
    """Swap the trap/opp flag line embedded in score_tip for the new
    one (describe_score appends it right after the Sentiment line,
    before any burning-cash / share-flag / overvalued lines and the
    CN scaling note)."""
    old_line, new_line = _flag_line(old_row), _flag_line(row)
    if old_line == new_line:
        return
    tip = row.get("score_tip") or ""
    if old_line and ("\n" + old_line) in tip:
        tip = tip.replace("\n" + old_line,
                          ("\n" + new_line) if new_line else "", 1)
    elif new_line:
        if old_line:
            warnings.append(f"{row['ticker']}: old flag line not found "
                            f"in score_tip; inserting the new one")
        lines = tip.split("\n")
        for i, ln in enumerate(lines):
            if ln.startswith("Sentiment ("):
                lines.insert(i + 1, new_line)
                break
        else:
            lines.append(new_line)
        tip = "\n".join(lines)
    elif old_line:
        warnings.append(f"{row['ticker']}: lost its flag but the old "
                        f"line was not found in score_tip")
    row["score_tip"] = tip
    if new_line and new_line not in row["score_tip"]:
        warnings.append(f"{row['ticker']}: new flag line missing from "
                        f"score_tip after fix")


def main():
    union = {}
    for path in FILES:
        data = json.loads(path.read_text())
        rows = data["stocks"]
        before = copy.deepcopy(rows)
        cn_scan.add_trap_opportunity_cn(rows)
        warnings = []
        for old, new in zip(before, rows):
            _fix_score_tip(new, old, warnings)
        # Verification: nothing outside the allowed fields may change.
        for old, new in zip(before, rows):
            assert old["ticker"] == new["ticker"]
            assert set(new.keys()) == set(old.keys()), (
                path.name, new["ticker"], "key set changed")
            changed = {k for k in old if old[k] != new[k]}
            assert changed <= ALLOWED, (path.name, new["ticker"], changed)
            assert old.get("is_new") == new.get("is_new")
        gained_t = [n["ticker"] for o, n in zip(before, rows)
                    if n.get("trap_flag") and not o.get("trap_flag")]
        lost_t = [n["ticker"] for o, n in zip(before, rows)
                  if o.get("trap_flag") and not n.get("trap_flag")]
        gained_o = [n["ticker"] for o, n in zip(before, rows)
                    if n.get("opp_flag") and not o.get("opp_flag")]
        lost_o = [n["ticker"] for o, n in zip(before, rows)
                  if o.get("opp_flag") and not n.get("opp_flag")]
        dist_b = Counter(r.get("opp_count") for r in before)
        dist_a = Counter(r.get("opp_count") for r in rows)
        tdist_a = Counter(r.get("trap_count") for r in rows)
        n_changed = sum(1 for o, n in zip(before, rows) if o != n)
        for r in rows:
            union.setdefault(r["ticker"], r)
        path.write_text(json.dumps(data, indent=1, default=str))
        print(f"{path.name}: {len(rows)} rows, {n_changed} changed")
        print(f"  opp_count before {dict(sorted(dist_b.items()))}")
        print(f"  opp_count after  {dict(sorted(dist_a.items()))}")
        print(f"  trap_count after {dict(sorted(tdist_a.items()))}")
        print(f"  TRAP gained {gained_t} lost {lost_t}")
        print(f"  OPP  gained {gained_o} lost {lost_o}")
        for w in warnings:
            print(f"  WARNING: {w}")
    dist_u = Counter(r.get("opp_count") for r in union.values())
    print(f"UNION: {len(union)} unique CN tickers, "
          f"opp_count {dict(sorted(dist_u.items()))}")
    print(f"UNION flags: TRAP "
          f"{sorted(t for t, r in union.items() if r.get('trap_flag'))}, "
          f"OPP {sorted(t for t, r in union.items() if r.get('opp_flag'))}")


if __name__ == "__main__":
    main()
