#!/usr/bin/env python3
"""Write AI-judged news picks back into a lookup row.

Usage: judge_lookup_news.py TICKER [i,j,k]

The chat agent judges the row's `news_candidates` (written by
lookup_ticker.py from news.fetch_candidates) in-chat per
news_scoring.md — the same rubric as the dashboard refresh — then
calls this with the picked candidate indices (comma-separated, at
most 3; omit the argument or pass "none" for an honest empty result).
The picks, with the `tier` field stripped, replace `news` in
lookup_<TICKER>.json and in the matching lookup_data.json entry.

Validation mirrors refresh_news.py --apply-picks: indices must be in
range and unique; on any error nothing is written.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOOKUP_FILE = HERE / "lookup_data.json"
FIELDS = ("title", "summary", "provider", "pubDate", "url")


def main(argv):
    if len(argv) not in (2, 3) or not argv[1].strip():
        print("usage: judge_lookup_news.py TICKER [i,j,k]", file=sys.stderr)
        return 2
    sym = argv[1].strip().upper()
    single = HERE / f"lookup_{sym}.json"
    if not single.exists():
        print(f"error: {single.name} not found — run lookup_ticker.py {sym} first",
              file=sys.stderr)
        return 1
    row = json.loads(single.read_text())
    cands = row.get("news_candidates")
    if cands is None:
        print("error: row has no news_candidates (stale lookup?) — "
              "re-run lookup_ticker.py", file=sys.stderr)
        return 1
    raw = argv[2].strip() if len(argv) == 3 else ""
    if raw in ("", "none"):
        idxs = []
    else:
        try:
            idxs = [int(x) for x in raw.split(",")]
        except ValueError:
            print(f"error: bad indices {raw!r}", file=sys.stderr)
            return 2
    if (len(idxs) > 3 or len(set(idxs)) != len(idxs)
            or any(i < 0 or i >= len(cands) for i in idxs)):
        print(f"error: indices {idxs} invalid for {len(cands)} candidates",
              file=sys.stderr)
        return 2
    picks = [{k: cands[i][k] for k in FIELDS} for i in idxs]
    row["news"] = picks
    single.write_text(json.dumps(row, indent=1, default=str))
    if LOOKUP_FILE.exists():
        data = json.loads(LOOKUP_FILE.read_text())
        for r in data.get("stocks", []):
            if r.get("ticker") == sym:
                r["news"] = picks
                r["news_candidates"] = row["news_candidates"]
        LOOKUP_FILE.write_text(json.dumps(data, indent=1, default=str))
    print(f"{sym}: {len(picks)} judged pick(s) written")
    for p in picks:
        print(f"  - {p['title']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
