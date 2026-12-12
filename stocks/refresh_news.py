#!/usr/bin/env python3
"""Refresh per-ticker news in all five dashboard JSONs and push them live.

The sole writer of the `news` field (see news.py). Runs in two phases so
an AI judge scores the candidates between fetch and publish (rubric:
news_scoring.md):

  1. --fetch-only   Fetch Yahoo headline candidates for every unique
                    ticker across the five dashboard files and write
                    them to news_candidates.json. No dashboard writes.
  2. --apply-picks  Read a picks file ({"TICKER": [candidate indices]})
                    produced by the judge, validate it, write the picked
                    items into the dashboard JSONs as each row's `news`
                    field, and publish via the GitHub push helper.

  --legacy          The old one-shot flow (keyword tier ranking, no AI
                    judging). Emergency fallback only — do not use on
                    the cron.

Run on the Sun/Wed/Fri cron (bollinger-news-refresh). Exit non-zero on
push failure so the cron can report it; news-fetch failures for individual
tickers only yield [] for that ticker and never fail the run. If judging
fails, do NOT run --apply-picks: leave the dashboard files untouched so
the cards keep the last good news.

Usage:
  refresh_news.py --fetch-only [--candidates news_candidates.json]
  refresh_news.py --apply-picks picks.json [--candidates news_candidates.json]
  refresh_news.py --legacy
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from news import fetch_candidates, fetch_news, MAX_ITEMS
from state_io import save_json_atomic

FILES = [
    "dashboard_data.json",
    "dashboard_data_monthly.json",
    "dashboard_data_tops.json",
    "dashboard_data_monthly_tops.json",
    "dashboard_data_watchlist.json",
]
PUSH = "/home/hatch/workspace/custom-connectors/custom.github/bin/push_dashboard_data.py"
DELAY = 0.3  # seconds between Yahoo requests, to stay polite


def load_tickers():
    data = {}
    tickers = set()
    names = {}
    for name in FILES:
        d = json.loads((HERE / name).read_text())
        data[name] = d
        for r in d.get("stocks", []):
            tickers.add(r["ticker"])
            names.setdefault(r["ticker"], r.get("name"))
    return data, sorted(tickers), names


def cmd_fetch_only(candidates_path):
    _, tickers, names = load_tickers()
    print(f"{len(tickers)} unique tickers across {len(FILES)} files")
    out = {}
    total = 0
    with_cands = 0
    for i, t in enumerate(tickers):
        cands = fetch_candidates(t, names.get(t))
        out[t] = {"name": names.get(t), "candidates": cands}
        total += len(cands)
        if cands:
            with_cands += 1
        if (i + 1) % 50 == 0 or i + 1 == len(tickers):
            print(f"  fetched {i + 1}/{len(tickers)} "
                  f"({with_cands} with candidates so far)")
        time.sleep(DELAY)
    Path(candidates_path).write_text(json.dumps(out, indent=1, default=str))
    print(f"candidates: {total} items for {with_cands} tickers, "
          f"{len(tickers) - with_cands} with none — wrote {candidates_path}")
    return 0


def cmd_apply_picks(picks_path, candidates_path):
    cands = json.loads(Path(candidates_path).read_text())
    picks = json.loads(Path(picks_path).read_text())

    # Validate: every ticker present, indices in range, at most MAX_ITEMS.
    errors = []
    news_map = {}
    for t, entry in cands.items():
        chosen = picks.get(t)
        if chosen is None:
            errors.append(f"{t}: missing from picks file")
            continue
        if not isinstance(chosen, list) or len(chosen) > MAX_ITEMS:
            errors.append(f"{t}: picks must be a list of at most {MAX_ITEMS}")
            continue
        items = []
        for idx in chosen:
            if not isinstance(idx, int) or not 0 <= idx < len(entry["candidates"]):
                errors.append(f"{t}: index {idx!r} out of range "
                              f"(0..{len(entry['candidates']) - 1})")
                continue
            c = entry["candidates"][idx]
            items.append({k: c[k] for k in
                          ("title", "summary", "provider", "pubDate", "url")})
        news_map[t] = items
    extra = sorted(set(picks) - set(cands))
    if extra:
        errors.append(f"picks for unknown tickers: {extra}")
    if errors:
        print("picks file INVALID — nothing written:", file=sys.stderr)
        for e in errors[:20]:
            print(f"  {e}", file=sys.stderr)
        return 2

    data, _, _ = load_tickers()
    with_news = 0
    for name, d in data.items():
        for r in d.get("stocks", []):
            # Watchlist-only runs (since 2026-11-29) judge a subset of
            # tickers: rows for unjudged tickers keep their last news
            # instead of being reset to [].
            items = news_map.get(r["ticker"])
            if items is None:
                continue
            r["news"] = items
            if items:
                with_news += 1
        save_json_atomic(HERE / name, d, indent=1, default=str)
    n_tickers = sum(1 for v in news_map.values() if v)
    print(f"news: {n_tickers} tickers with news, "
          f"{len(news_map) - n_tickers} with none (empty list kept)")

    res = subprocess.run([sys.executable, PUSH])
    if res.returncode != 0:
        print("push FAILED — dashboard files updated locally but not published",
              file=sys.stderr)
        return 1
    print("push OK — news live on the next feed check")
    return 0


def cmd_legacy():
    """Old one-shot flow: keyword tier ranking, no AI judging."""
    data, tickers, names = load_tickers()
    print(f"{len(tickers)} unique tickers across {len(FILES)} files (legacy)")
    news_map = {}
    with_news = 0
    for i, t in enumerate(tickers):
        items = fetch_news(t, names.get(t))
        news_map[t] = items
        if items:
            with_news += 1
        if (i + 1) % 50 == 0 or i + 1 == len(tickers):
            print(f"  fetched {i + 1}/{len(tickers)} ({with_news} with news so far)")
        time.sleep(DELAY)
    for name, d in data.items():
        for r in d.get("stocks", []):
            r["news"] = news_map.get(r["ticker"], [])
        save_json_atomic(HERE / name, d, indent=1, default=str)
    print(f"news: {with_news} tickers with news, "
          f"{len(tickers) - with_news} with none (empty list kept)")
    res = subprocess.run([sys.executable, PUSH])
    if res.returncode != 0:
        print("push FAILED — dashboard files updated locally but not published",
              file=sys.stderr)
        return 1
    print("push OK — news live on the next feed check")
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--fetch-only", action="store_true")
    g.add_argument("--apply-picks", metavar="PICKS_JSON")
    g.add_argument("--legacy", action="store_true")
    p.add_argument("--candidates", default=str(HERE / "news_candidates.json"))
    args = p.parse_args()
    if args.fetch_only:
        return cmd_fetch_only(args.candidates)
    if args.apply_picks:
        return cmd_apply_picks(args.apply_picks, args.candidates)
    return cmd_legacy()


if __name__ == "__main__":
    sys.exit(main())
