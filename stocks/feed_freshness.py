#!/usr/bin/env python3
"""Feed-freshness monitor (fresh-eyes audit item 5, 2026-12-09).

If a Saturday dump fails silently, the dashboard serves last week's
data with only the small Live/Snapshot indicator differing. This
checks each feed file's check_date (TA: newest edition date)
against its refresh cadence and prints STALE lines + exits 1 when
anything is overdue; otherwise one OK line, exit 0.

Cadences (Asia/Shanghai): weekly family Sat dumps -> max age 8d;
monthly dumps 1st + intra-month 10/20/28 -> 13d; watchlists
Sun/Wed/Fri -> 3d; TA editions Tue-Sat (US) / Mon-Fri (CN), edition
date is the market close date, so the weekend gap needs 3d.

Intended cron: daily 09:00 Asia/Shanghai, silent when fresh,
message John with the STALE lines when exit != 0.
"""
import json
import os
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

BASE = os.path.dirname(os.path.abspath(__file__))

# (file, max age days, date field: "check_date" or "edition")
EXPECTED = [
    ("dashboard_data.json", 8, "check_date"),
    ("dashboard_data_tops.json", 8, "check_date"),
    ("dashboard_data_cn.json", 8, "check_date"),
    ("dashboard_data_cn_tops.json", 8, "check_date"),
    ("dashboard_data_squeeze.json", 8, "check_date"),
    ("dashboard_data_cn_squeeze.json", 8, "check_date"),
    ("dashboard_data_capitulation.json", 8, "check_date"),
    ("dashboard_data_cn_capitulation.json", 8, "check_date"),
    ("dashboard_data_cluster.json", 8, "check_date"),
    ("dashboard_data_cn_cluster.json", 8, "check_date"),
    ("dashboard_data_pullback.json", 8, "check_date"),
    ("dashboard_data_monthly.json", 13, "check_date"),
    ("dashboard_data_monthly_tops.json", 13, "check_date"),
    ("dashboard_data_cn_monthly.json", 13, "check_date"),
    ("dashboard_data_cn_monthly_tops.json", 13, "check_date"),
    ("dashboard_data_watchlist.json", 3, "check_date"),
    ("dashboard_data_cn_watchlist.json", 3, "check_date"),
    ("ta_feed.json", 3, "edition"),
    ("ta_feed_cn.json", 3, "edition"),
    # Card-back TA refreshes only on scheduled dashboard pulls
    # (weekly/monthly/intramonth), never daily (John, 2026-12-10).
    ("dashboard_data_ta_cards.json", 13, "generated_date"),
    ("dashboard_data_cn_ta_cards.json", 13, "generated_date"),
    # Friday watchlist AI opinion (spec §34): weekly, 10d max age.
    # 4th element = first scheduled Friday; the empty-shape feed
    # (generated_date null) must not false-alert before then.
    ("dashboard_data_ai_opinion.json", 10, "generated_date",
     "2026-12-11"),
    ("dashboard_data_cn_ai_opinion.json", 10, "generated_date",
     "2026-12-11"),
]


def feed_date(data, field):
    """Date stamped in a feed payload, or None."""
    try:
        if field == "edition":
            raw = data["editions"][0]["date"]
        else:
            raw = data[field]
        return date.fromisoformat(str(raw)[:10])
    except Exception:
        return None


def check(today=None, base=BASE, expected=EXPECTED):
    """List of STALE lines (empty = all fresh)."""
    today = today or datetime.now(ZoneInfo("Asia/Shanghai")).date()
    stale = []
    for entry in expected:
        name, max_age, field = entry[:3]
        not_before = (date.fromisoformat(entry[3])
                      if len(entry) > 3 else None)
        try:
            with open(os.path.join(base, name)) as f:
                stamped = feed_date(json.load(f), field)
        except Exception:
            stamped = None
        if stamped is None and not_before and today < not_before:
            continue  # not yet first scheduled run; empty feed is OK
        if stamped is None:
            stale.append(f"STALE {name}: missing/corrupt/no date")
        elif (today - stamped).days > max_age:
            stale.append(
                f"STALE {name}: check_date {stamped} is "
                f"{(today - stamped).days}d old (max {max_age}d)")
    return stale


def main():
    stale = check()
    for line in stale:
        print(line)
    if stale:
        return 1
    print("feed freshness OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
