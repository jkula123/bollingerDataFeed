#!/usr/bin/env python3
"""Money-flow Sankey data for dashboard rows (added 2026-11-27, John's
request — see the Money flow section of popup_card1_spec.md).

For each ticker: build a BALANCED revenue -> net income flow from
yfinance's latest fiscal-year annual income statement, and store it on
the row as `sankey` = {fy_end, ccy, nodes, links} with values in
billions (3dp). Construction works in integer millions and uses
residuals, so every intermediate node's inflow equals its outflow
exactly:

  standard: Revenue -> Cost of revenue (residual Revenue - Gross
    profit, validated against the reported line) / Gross profit;
    Gross profit -> R&D, SG&A, Other operating costs (residual, own
    node only when > 1% of revenue, else folded into Operating
    income), Operating income; Operating income -> Pre-tax, with the
    Pre-tax - Operating income gap as an "Interest & other income"
    inflow node when positive, an "Interest & other expense" outflow
    node when negative, folded away within +/-0.5% of revenue;
    Pre-tax -> Tax (reported), Net income (Pre-tax - Tax residual —
    the consolidated figure incl. minority interests, which is what
    makes CN statements balance).
  banks/financials (no Cost Of Revenue / Gross Profit / Operating
    Income lines — true for US and CN banks): Revenue splits into
    Operating expenses (residual Revenue - Pre-tax, a sink) and
    Pre-tax; Pre-tax -> Tax / Net.

Each node also carries `yoy` when computable: the same balanced
construction run on the prior-year column, nodes matched by id,
yoy = (cur - prior) / prior x 100 (1dp), set only when the node
exists in both years and the prior-year value is > 0.

No `sankey` field when revenue is missing/<=0, operating income /
pre-tax / net income is negative, the tax line is a benefit > 1% of
revenue, or the statement cannot balance within tolerance. Results
are cached 30 days (sankey_cache.json); failures retry in 7 days,
the same backoff shape pe_history uses. Cache entries carry a
"ver" marker (SANKEY_VERSION); entries without the current marker
are treated as stale so a structure change recomputes every row.

Usage:
  sankey.py TICKER [TICKER ...]   # print the built sankey as JSON
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import yfinance as yf

import fundamentals_cache

HERE = Path(__file__).resolve().parent
CACHE = HERE / "sankey_cache.json"
CACHE_TTL_DAYS = 30
SANKEY_VERSION = 2  # v2: nodes carry `yoy` (v1 entries are stale)

LABELS = {
    "rev":    ("Revenue", "营业收入"),
    "cogs":   ("Cost of revenue", "营业成本"),
    "gp":     ("Gross profit", "毛利润"),
    "rnd":    ("R&D", "研发"),
    "sga":    ("SG&A", "销售及管理"),
    "othop":  ("Other operating costs", "其他运营成本"),
    "opinc":  ("Operating income", "营业利润"),
    "oth":    ("Interest & other income", "利息及其他收入"),
    "othexp": ("Interest & other expense", "利息及其他支出"),
    "opex":   ("Operating expenses", "运营支出"),
    "pre":    ("Pre-tax income", "税前利润"),
    "tax":    ("Tax", "所得税"),
    "net":    ("Net income", "净利润"),
}
# Render order (the renderer assigns columns by id — see the spec).
NODE_ORDER = ["rev", "cogs", "gp", "rnd", "sga", "othop", "opinc",
              "oth", "othexp", "opex", "pre", "tax", "net"]


def _m(x):
    """Float currency -> integer millions (the balancing unit)."""
    return int(round(float(x) / 1e6))


def _col_get(inc, col, *names):
    """First present, non-NaN value among `names` in one FY column,
    in integer millions; None when none of the lines exist."""
    for n in names:
        if n in inc.index:
            try:
                v = inc.loc[n, col]
            except Exception:
                continue
            if v is None:
                continue
            try:
                f = float(v)
            except (TypeError, ValueError):
                continue
            if f == f:  # not NaN
                return _m(f)
    return None


def _build_column(inc, col):
    """Balanced link list [(from, to, millions)] for one fiscal-year
    column, or None when this column cannot produce an honest flow."""
    rev = _col_get(inc, col, "Total Revenue")
    if not rev or rev <= 0:
        return None
    pre = _col_get(inc, col, "Pretax Income")
    if pre is None or pre <= 0:
        return None
    net_rep = _col_get(inc, col, "Net Income Continuous Operations",
                       "Net Income Including Noncontrolling Interests",
                       "Net Income")
    tax_raw = _col_get(inc, col, "Tax Provision")
    if tax_raw is None and net_rep is not None:
        # Yahoo drops the Tax Provision line for a few names (AMZN):
        # derive it as the Pre-tax - Net residual — still reported
        # figures only, balance stays exact.
        tax_raw = pre - net_rep
    if tax_raw is None:
        tax_raw = 0
    # Net income check: the consolidated Pre-tax - Tax figure must sit
    # near a reported net income line when one exists.
    net_true = pre - tax_raw
    if net_true <= 0:
        return None
    if net_rep is not None and abs(net_true - net_rep) > 0.05 * pre:
        return None
    if tax_raw < 0:
        # A tax benefit: only a small one may be folded away (the Tax
        # node disappears and Net income takes the whole Pre-tax flow).
        if abs(tax_raw) > 0.01 * rev:
            return None
        tax = 0
        net = pre
    else:
        tax = tax_raw
        net = net_true
    if net <= 0:
        return None

    cogs_rep = _col_get(inc, col, "Cost Of Revenue")
    gp_rep = _col_get(inc, col, "Gross Profit")
    opinc = _col_get(inc, col, "Operating Income",
                     "Total Operating Income As Reported", "EBIT")

    links = []
    if cogs_rep is not None and gp_rep is not None and opinc is not None \
            and abs(rev - cogs_rep - gp_rep) <= 0.01 * rev:
        # ---- standard shape ----
        if opinc <= 0:
            return None
        cogs = rev - gp_rep
        if abs(cogs - cogs_rep) > 0.02 * rev or cogs <= 0 or gp_rep <= 0:
            return None
        rnd = _col_get(inc, col, "Research And Development") or 0
        sga = _col_get(inc, col, "Selling General And Administration") or 0
        rnd = max(rnd, 0)
        sga = max(sga, 0)
        resid = gp_rep - rnd - sga - opinc
        if resid < -0.01 * rev:
            return None
        links.append(("rev", "cogs", cogs))
        links.append(("rev", "gp", gp_rep))
        if rnd > 0:
            links.append(("gp", "rnd", rnd))
        if sga > 0:
            links.append(("gp", "sga", sga))
        if resid > 0.01 * rev:
            links.append(("gp", "othop", resid))
            opinc_flow = opinc
        else:
            opinc_flow = gp_rep - rnd - sga  # residual folded in
        links.append(("gp", "opinc", opinc_flow))
        gap = pre - opinc_flow
        if gap > 0.005 * rev:
            links.append(("opinc", "pre", opinc_flow))
            links.append(("oth", "pre", gap))
        elif gap < -0.005 * rev:
            links.append(("opinc", "pre", pre))
            links.append(("opinc", "othexp", -gap))
        else:
            # Folded away: the single band carries the operating flow;
            # the Pre-tax node keeps its reported value (its in/out
            # stacks differ by at most this 0.5%-of-revenue gap).
            links.append(("opinc", "pre", opinc_flow))
    else:
        # ---- bank / financial shape: expenses are a sink branch off
        # Revenue; the remainder flows on to Pre-tax ----
        opex = rev - pre
        if opex <= 0:
            return None
        links.append(("rev", "opex", opex))
        links.append(("rev", "pre", pre))
    if tax > 0:
        links.append(("pre", "tax", tax))
    links.append(("pre", "net", net))
    return links


def _node_values(links_m):
    """{node id: value in millions} — the larger of each node's in/out
    sums (equal for every intermediate by construction; sources and
    sinks take their single sum)."""
    in_sum, out_sum = {}, {}
    for s, t, v in links_m:
        out_sum[s] = out_sum.get(s, 0) + v
        in_sum[t] = in_sum.get(t, 0) + v
    return {n: max(in_sum.get(n, 0), out_sum.get(n, 0))
            for n in set(in_sum) | set(out_sum)}


def build_sankey(ticker):
    """The `sankey` row field for one ticker, or None.

    Tries the statement's fiscal years newest first and uses the first
    year that builds (fy_end records which one it was). The column
    immediately after the chosen one is the prior fiscal year: the
    same construction runs on it and each node present in both years
    (with a positive prior value) gains a `yoy` %."""
    try:
        inc = fundamentals_cache.annual_income(ticker)
    except Exception:
        return None
    if inc is None or inc.empty:
        return None
    ccy = "CNY" if ticker.endswith((".SS", ".SZ")) else "USD"
    cols = list(inc.columns)
    for i, col in enumerate(cols):
        try:
            links_m = _build_column(inc, col)
        except Exception:
            links_m = None
        if not links_m:
            continue
        try:
            fy_end = col.date().isoformat()
        except Exception:
            fy_end = str(col)[:10]
        cur_vals = _node_values(links_m)
        prior_vals = {}
        if i + 1 < len(cols):
            try:
                prior_links = _build_column(inc, cols[i + 1])
            except Exception:
                prior_links = None
            if prior_links:
                prior_vals = _node_values(prior_links)
        nodes = []
        for nid in NODE_ORDER:
            if nid not in cur_vals:
                continue
            en, zh = LABELS[nid]
            node = {"id": nid, "label": en, "label_zh": zh,
                    "value": round(cur_vals[nid] / 1000.0, 3)}
            pv = prior_vals.get(nid)
            if pv is not None and pv > 0:
                node["yoy"] = round(
                    (cur_vals[nid] - pv) / pv * 100, 1)
            nodes.append(node)
        links = [{"from": s, "to": t, "value": round(v / 1000.0, 3)}
                 for s, t, v in links_m]
        return {"fy_end": fy_end, "ccy": ccy, "nodes": nodes,
                "links": links}
    return None


def add_sankey(results, max_workers=8):
    """Attach `sankey` to each row (in place; authoritative — a stale
    field is dropped when the flow is no longer computable). Uses the
    30-day cache; only missing or stale tickers are fetched."""
    for r in results:
        r.pop("sankey", None)
    cached = {}
    if CACHE.exists():
        try:
            cached = json.loads(CACHE.read_text())
        except Exception:
            cached = {}
    today = date.today()
    built = {}
    todo = []
    seen = set()
    for r in results:
        t = r["ticker"]
        if t in seen:
            continue
        seen.add(t)
        c = cached.get(t)
        if (c and c.get("ver") == SANKEY_VERSION
                and (today - date.fromisoformat(
                    c.get("as_of", "2000-01-01"))).days < CACHE_TTL_DAYS):
            if c.get("sankey") is not None:
                built[t] = c["sankey"]
        else:
            todo.append(t)
    if todo:
        def _one(t):
            try:
                return t, build_sankey(t)
            except Exception:
                return t, None

        with ThreadPoolExecutor(max_workers=max_workers) as ex:
            for t, res in ex.map(_one, todo):
                if res:
                    cached[t] = {"as_of": today.isoformat(),
                                 "ver": SANKEY_VERSION, "sankey": res}
                    built[t] = res
                else:
                    # remember failures briefly (retry in 7 days)
                    cached[t] = {"as_of": (today - timedelta(
                        days=CACHE_TTL_DAYS - 7)).isoformat(),
                        "ver": SANKEY_VERSION, "sankey": None}
        CACHE.write_text(json.dumps(cached, indent=1, sort_keys=True))
    for r in results:
        s = built.get(r["ticker"])
        if s is not None:
            r["sankey"] = s
    return results


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: sankey.py TICKER [TICKER ...]", file=sys.stderr)
        sys.exit(2)
    out = {}
    for t in sys.argv[1:]:
        out[t] = build_sankey(t)
    print(json.dumps(out, indent=1, ensure_ascii=False))
