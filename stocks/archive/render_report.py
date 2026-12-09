#!/usr/bin/env python3
"""Render the weekly Bollinger report markdown from a scan JSON output.

Usage:
  render_report.py <scan_output.txt> <report.md>

The scan output file contains log lines plus one JSON object with
`touches` and `near` (as printed by `bollinger_scan.py scan`).
Reproduces the format of scan_2026-11-12_index.md, with an Insider
column (net insider shares bought/sold over the last 6 months).
"""
import json
import sys
from datetime import date, timedelta


def parse_scan_output(path):
    text = open(path).read()
    start = text.index("{")
    end = text.rindex("}") + 1
    return json.loads(text[start:end])


def fmt_shares(n):
    """Compact share count: 15805 -> 15.8k, 1200000 -> 1.2M (sign kept)."""
    sign = "-" if n < 0 else ""
    a = abs(n)
    if a >= 1_000_000:
        return f"{sign}{a / 1_000_000:.1f}M"
    if a >= 1_000:
        return f"{sign}{a / 1_000:.1f}k"
    return f"{sign}{a}"


def insider_cell(r):
    if not r.get("insider_data"):
        return "n/a"
    net = r.get("insider_net_shares_6m", 0)
    b = r.get("insider_buy_trans_6m", 0)
    s = r.get("insider_sell_trans_6m", 0)
    if net > 0:
        return f"\U0001f7e2 +{fmt_shares(net)} ({b}B/{s}S)"
    if net < 0:
        return f"\U0001f534 {fmt_shares(net)} ({b}B/{s}S)"
    if b == 0 and s == 0:
        return "\u2014"
    return f"\u00b10 ({b}B/{s}S)"


def num(v, decimals=1, suffix=""):
    if v is None:
        return "n/a"
    return f"{v:.{decimals}f}{suffix}"


def row(r):
    return (
        f"| {r['ticker']} | {r['close']:.2f} | "
        f"{num(r.get('pe'))} | {num(r.get('forward_pe'))} | {num(r.get('ps'), 2)} | "
        f"{num(r.get('debt_to_equity'), 2)} | {r.get('sector') or 'n/a'} | "
        f"{num(r.get('short_pct'), 1, '%')} | {num(r.get('days_to_cover'))} | "
        f"{insider_cell(r)} | "
        f"{'\u26a0\ufe0f HIGH DEBT' if r.get('high_debt') else ''} | "
        f"{'\U0001f48e UNDERVALUED' if r.get('undervalued') else ''} |"
    )


def table(rows):
    header = (
        "| Ticker | Price | P/E | Fwd P/E | P/S | D/E | "
        "Sector | Short % | DTC | Insider | Debt | Value |"
    )
    sep = "|" + "---|" * 12
    return "\n".join([header, sep] + [row(r) for r in rows])


def main():
    src, dst = sys.argv[1], sys.argv[2]
    data = parse_scan_output(src)
    touches = data["touches"]
    near = data["near"]
    week_of = date.fromisoformat(touches[0]["week_of"]) if touches else date.today()
    friday = week_of + timedelta(days=4)
    today = date.today()
    deepest = sorted(touches, key=lambda r: r["dist_to_lower_pct"])[:3]
    deepest_s = ", ".join(
        f"{r['ticker']} \u2212{abs(r['dist_to_lower_pct']):.1f}%" for r in deepest
    )

    out = []
    out.append("# Weekly Bollinger Lower-Band Touches \u2014 Index Universe (enriched)")
    out.append("")
    out.append(
        f"**As of {friday:%A %Y-%m-%d} close** (last closed week). "
        f"Universe: S&P 500 + Nasdaq-100 + DJIA = **{data['universe']} stocks**."
    )
    out.append(
        f"Bands: 20-week, 2 standard deviations. {len(touches)} stocks at or below "
        f"the lower band, {len(near)} near (within 2% above it)."
    )
    out.append("")
    out.append(
        "Fundamentals from Yahoo Finance (trailing P/E, forward P/E, P/S, "
        "debt-to-equity, sector, short interest). Lists are sorted by trailing P/E, "
        "lowest first; stocks with no trailing P/E (loss-making) sit at the end. "
        "\u26a0\ufe0f HIGH DEBT = debt-to-equity above 2x (or negative equity) or net debt "
        "above 50% of market cap. \U0001f48e UNDERVALUED = trailing P/E below 12 and "
        "forward P/E below 15, without the high-debt flag. DTC = days to cover "
        "(shares short / average daily volume). "
        "Insider = net insider shares bought (+) or sold (\u2212) over the last 6 months, "
        "with purchase/sale transaction counts (B/S); \U0001f7e2 net buying, "
        "\U0001f534 net selling. Fundamentals and insider data as of "
        f"{today:%a %Y-%m-%d}."
    )
    out.append("")
    out.append(f"## Touches ({len(touches)})")
    out.append("")
    out.append(table(touches))
    out.append("")
    out.append(f"## Near the band ({len(near)})")
    out.append("")
    out.append(table(near))
    out.append("")
    out.append("## Notes")
    out.append("")
    out.append("- Six touches surfaced only after switching to the index universe: CSCO, ETN, FFIV, IBKR, ROK, CRWV.")
    out.append(f"- Deepest below the band: {deepest_s}.")
    out.append(
        f"- All {len(touches)} touches are recorded in state.json; future Saturday "
        "scans report only new touches."
    )
    out.append("")
    open(dst, "w").write("\n".join(out))
    print(f"Wrote {dst}: {len(touches)} touches, {len(near)} near.")


if __name__ == "__main__":
    main()
