#!/usr/bin/env python3
"""Restore the frozen 2026-11-27 news on the four Bottoms/Tops files.

Context: the 2026-11-29 07:30 news-refresh cron ran with the pre-change body
(full-scope judging) after John cut the scope at 07:32/07:34 to
Watchlist-only, freezing Bottoms/Tops card-back news at the 2026-11-27
picks. This run's --apply-picks overwrote that frozen news; this script
restores each row's `news` field from the pre-apply commit on GitHub
(the parent of today's apply commit for each file), then the caller
re-pushes with push_dashboard_data.py. The watchlist file is untouched.

Usage: restore_frozen_news.py [--write]   (default: inspect only)
"""
import base64
import json
import sys
import urllib.request

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request, read_json_response

API = "https://api.github.com"
REPO = "jkula123/bollingerDataFeed"
CONNECTION = "custom.github"
HOSTS = ["api.github.com"]
STOCKS = "/home/hatch/workspace/stocks"

FILES = [
    "dashboard_data.json",
    "dashboard_data_monthly.json",
    "dashboard_data_tops.json",
    "dashboard_data_monthly_tops.json",
]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused, verify the endpoint")


def request(method, path, body=None):
    req = urllib.request.Request(API + path, method=method)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    req.add_header("User-Agent", "muse-dashboard-restore")
    add_surrogate_to_request(req, CONNECTION, allowed_hosts=HOSTS)
    data = json.dumps(body).encode() if body is not None else None
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, data=data, timeout=60) as resp:
            return resp.status, read_json_response(resp)
    except urllib.error.HTTPError as e:
        try:
            detail = read_json_response(e)
        except Exception:
            detail = {"message": e.read().decode(errors="replace")[:500]}
        return e.code, detail


def main():
    write = "--write" in sys.argv
    for name in FILES:
        status, commits = request("GET", f"/repos/{REPO}/commits?path={name}&per_page=3")
        if status != 200:
            print(f"{name}: commit history failed HTTP {status}: {commits}")
            return 1
        latest, prev = commits[0], commits[1]
        print(f"{name}: latest {latest['sha'][:7]} "
              f"({latest['commit']['committer']['date']}) :: "
              f"prev {prev['sha'][:7]} ({prev['commit']['committer']['date']})")
        status, blob = request("GET", f"/repos/{REPO}/contents/{name}?ref={prev['sha']}")
        if status != 200:
            print(f"{name}: content fetch at prev failed HTTP {status}: {blob}")
            return 1
        old = json.loads(base64.b64decode(blob["content"]))
        old_news = {r["ticker"]: r.get("news", []) for r in old.get("stocks", [])}
        n_with = sum(1 for v in old_news.values() if v)
        latest_pub = max(
            (it["pubDate"] for v in old_news.values() for it in v),
            default="(none)",
        )
        print(f"  prev: {len(old_news)} tickers, {n_with} with news, "
              f"latest pubDate {latest_pub}")
        if not write:
            continue
        with open(f"{STOCKS}/{name}") as f:
            cur = json.load(f)
        missing = [r["ticker"] for r in cur.get("stocks", []) if r["ticker"] not in old_news]
        extra = sorted(set(old_news) - {r["ticker"] for r in cur.get("stocks", [])})
        if missing or extra:
            print(f"  TICKER MISMATCH missing={missing} extra={extra} — aborting {name}")
            return 1
        for r in cur["stocks"]:
            r["news"] = old_news[r["ticker"]]
        with open(f"{STOCKS}/{name}", "w") as f:
            f.write(json.dumps(cur, indent=1, default=str))
        n_with_now = sum(1 for r in cur["stocks"] if r.get("news"))
        print(f"  restored: {n_with_now} tickers with news in local {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
