#!/usr/bin/env python3
"""S/R redefinition PROTOTYPE (John, 2026-12-11) — weekly
consolidation shelves + ATH/ATL. Standalone: reads the current
TA editions for price/old levels, fetches weekly bars from
Yahoo, prints a comparison table and writes
sr_shelf_prototype.md. Changes NO live definition, rule, flag
or surface; phase two (wiring) waits for John's approval.

Algorithm (prototype v1):
- Weekly bars, period="max" from Yahoo (auto_adjust=False:
  split-adjusted, not dividend-adjusted — the engine's basis).
  Shelves use the last 260 completed weekly bars (~5 years);
  the in-progress week is dropped. ATH/ATL use the full series
  Yahoo returns, with first-bar date stated (truncation honesty).
- Fractal swing highs/lows on weekly bars (pivot_points 3/3;
  the engine's 5/5 fractal is too sparse on weekly bars —
  trending names produced only single-pivot bands), highs and
  lows pooled: a price band where price consolidated acts as
  support below price and resistance above it.
- Clustering: greedy, pivots sorted by price, a pivot joins the
  open band while within 2% of the band's running mean. Band
  range = center ±1% (the consolidation zone weeks-in-band and
  volume share are measured against).
- Shelf evidence: touches (pivots in band), weeks closing
  inside the band range (time spent), volume share (weekly
  volume on closes-in-band / total volume in lookback),
  last touch (most recent pivot week in band).
- Score (stated, simple): touches*2 + min(weeks_in_band, 20)/4
  + 1 if last touch within 26 weeks. A shelf is "strong" at
  score >= 6 (e.g. 3 touches, or 2 touches + 8 weeks in band).
- Per side: nearest strong shelf and strongest shelf (by
  score); when no shelf on a side is strong, the nearest shelf
  of any strength is shown and marked weak.
"""
import json
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ta_watchlist as tw
import yfinance as yf

BASE = os.path.dirname(os.path.abspath(__file__))
LOOKBACK_WEEKS = 260
CLUSTER_TOL_PCT = 2.0
BAND_HALF_PCT = 1.0
FRACTAL = 3
STRONG_SCORE = 6.0

US_SAMPLE = ["NVDA", "SPY", "QQQ", "CRM", "NOW", "VZ", "CELH",
             "NEXT", "ASML", "NVO"]
CN_SAMPLE = ["601888.SS", "300450.SZ", "000725.SZ"]


_WEEKLY_CACHE = {}
_MONTHLY_CACHE = {}


def weekly_max(tk):
    if tk not in _WEEKLY_CACHE:
        _WEEKLY_CACHE[tk] = tw.clean(yf.Ticker(tk).history(
            period="max", interval="1wk", auto_adjust=False))
    return _WEEKLY_CACHE[tk]


def monthly_max(tk):
    if tk not in _MONTHLY_CACHE:
        _MONTHLY_CACHE[tk] = tw.clean(yf.Ticker(tk).history(
            period="max", interval="1mo", auto_adjust=False))
    return _MONTHLY_CACHE[tk]


def completed_weeks(df, as_of):
    """Weekly bars whose week has ended by as_of (bar index is
    the week's first trading day; require start + 4 days <=
    as_of, which drops the in-progress week)."""
    if df is None:
        return None
    cutoff = date.fromisoformat(as_of)
    keep = [ts.date() + timedelta(days=4) <= cutoff
            for ts in df.index]
    return df[keep]


def shelves(weekly):
    """Cluster pooled weekly fractal pivots into price bands and
    score each band. Returns list of shelf dicts sorted by
    center price."""
    win = weekly.tail(LOOKBACK_WEEKS)
    ph, pl = tw.pivot_points(win, left=FRACTAL, right=FRACTAL)
    pivots = sorted([(p, win.index[i], "high") for i, p in ph]
                    + [(p, win.index[i], "low") for i, p in pl])
    if not pivots:
        return [], win
    bands = []
    cur = [pivots[0]]
    for piv in pivots[1:]:
        mean = sum(p for p, _d, _k in cur) / len(cur)
        if abs(piv[0] - mean) / mean * 100.0 <= CLUSTER_TOL_PCT:
            cur.append(piv)
        else:
            bands.append(cur)
            cur = [piv]
    bands.append(cur)
    closes = win["Close"].to_numpy(dtype=float)
    vols = (win["Volume"].to_numpy(dtype=float)
            if "Volume" in win else None)
    total_vol = float(vols.sum()) if vols is not None else 0.0
    last_week = win.index[-1]
    out = []
    for band in bands:
        prices = [p for p, _d, _k in band]
        center = sum(prices) / len(prices)
        lo = center * (1.0 - BAND_HALF_PCT / 100.0)
        hi = center * (1.0 + BAND_HALF_PCT / 100.0)
        in_band = (closes >= lo) & (closes <= hi)
        weeks_in = int(in_band.sum())
        vol_share = (float(vols[in_band].sum()) / total_vol * 100.0
                     if total_vol else None)
        last_touch = max(d for _p, d, _k in band)
        weeks_ago = int((last_week - last_touch).days // 7)
        score = (len(band) * 2.0 + min(weeks_in, 20) / 4.0
                 + (1.0 if weeks_ago <= 26 else 0.0))
        out.append({
            "lo": lo, "hi": hi, "center": center,
            "touches": len(band),
            "highs": sum(1 for _p, _d, k in band if k == "high"),
            "lows": sum(1 for _p, _d, k in band if k == "low"),
            "weeks_in": weeks_in,
            "vol_share": vol_share,
            "last_touch": last_touch.date().isoformat(),
            "weeks_ago": weeks_ago,
            "score": round(score, 1),
            "strong": score >= STRONG_SCORE,
        })
    return out, win


def pick(shelf_list, price, side):
    """(nearest strong, strongest, nearest any) on one side."""
    if side == "support":
        cands = [s for s in shelf_list if s["center"] < price]
        cands.sort(key=lambda s: -s["center"])
    else:
        cands = [s for s in shelf_list if s["center"] > price]
        cands.sort(key=lambda s: s["center"])
    if not cands:
        return None, None, None
    nearest_any = cands[0]
    nearest_strong = next((s for s in cands if s["strong"]), None)
    strongest = max(cands, key=lambda s: s["score"])
    return nearest_strong, strongest, nearest_any


def ath_atl(df):
    """ATH/ATL from the full weekly series Yahoo returns:
    (price, week-of date) each, plus first bar date."""
    hi_i = df["High"].idxmax()
    lo_i = df["Low"].idxmin()
    return {
        "ath": float(df["High"].max()),
        "ath_week": hi_i.date().isoformat(),
        "atl": float(df["Low"].min()),
        "atl_week": lo_i.date().isoformat(),
        "first_bar": df.index[0].date().isoformat(),
        "bars": int(len(df)),
    }


def fmt_shelf(s, price, cur):
    if s is None:
        return "none"
    dist = (s["center"] / price - 1.0) * 100.0
    vol = (f", vol {s['vol_share']:.0f}%"
           if s["vol_share"] is not None else "")
    return (f"{cur}{s['lo']:,.2f}–{s['hi']:,.2f} "
            f"(ctr {cur}{s['center']:,.2f}, {dist:+.1f}%) "
            f"t{s['touches']} (H{s['highs']}/L{s['lows']}) "
            f"w{s['weeks_in']}{vol} last {s['last_touch']} "
            f"score {s['score']}"
            + ("" if s["strong"] else " [weak]"))


def run():
    editions = {}
    for region, fname in (("us", "ta_latest.json"),
                          ("cn", "ta_latest_cn.json")):
        with open(os.path.join(BASE, fname)) as f:
            editions[region] = json.load(f)
    lines = []
    lines.append("# S/R redefinition prototype — weekly "
                 "consolidation shelves + ATH/ATL")
    lines.append("")
    lines.append("Prototype only (John, 2026-12-11): the live "
                 "20-bar daily S/R is unchanged. Prices/old "
                 "levels from the current TA editions "
                 "(as_of 2026-12-10); shelves from completed "
                 "weekly bars only.")
    lines.append("")
    lines.append("Algorithm: weekly bars (Yahoo `period=max`, "
                 "split-adjusted, not dividend-adjusted); "
                 "shelves from the last 260 completed weeks "
                 "(~5y); fractal swing highs+lows pooled "
                 "(pivot 3/3), greedy-clustered within 2% "
                 "of the band mean, band = center ±1%; "
                 "evidence = touches "
                 "(pivots in band), weeks closing inside the "
                 "band, volume share, last touch; score = "
                 "touches×2 + min(weeks-in-band,20)/4 + 1 if "
                 "touched within 26 weeks; strong = score "
                 "≥ 6. ATH/ATL from the full weekly series "
                 "Yahoo returns (first-bar date stated — a "
                 "truncated series is not a true all-time "
                 "record).")
    lines.append("")
    for region, sample, cur in (("us", US_SAMPLE, "$"),
                                ("cn", CN_SAMPLE, "¥")):
        ed = editions[region]
        lines.append(f"## {'US' if region == 'us' else 'CN'}")
        lines.append("")
        for tk in sample:
            rec = ed["stocks"][tk]
            price, as_of = rec["price"], rec["as_of"]
            name = rec.get("name_cn") or ""
            df = weekly_max(tk)
            done = completed_weeks(df, as_of)
            shelf_list, win = shelves(done)
            aa = ath_atl(df)
            ns_sup, st_sup, na_sup = pick(shelf_list, price,
                                          "support")
            ns_res, st_res, na_res = pick(shelf_list, price,
                                          "resistance")
            lines.append(
                f"### {tk} {name} — {cur}{price:,.2f} "
                f"(as of {as_of})")
            lines.append(
                f"- Old (20-bar daily): support "
                f"{cur}{rec['support']:,.2f} · resistance "
                f"{cur}{rec['resistance']:,.2f}")
            lines.append(
                f"- Shelf support, nearest strong: "
                f"{fmt_shelf(ns_sup or na_sup, price, cur)}"
                + ("" if ns_sup else "  ← no strong shelf; "
                   "nearest shown"))
            if st_sup is not (ns_sup or na_sup):
                lines.append(
                    f"- Shelf support, strongest: "
                    f"{fmt_shelf(st_sup, price, cur)}")
            lines.append(
                f"- Shelf resistance, nearest strong: "
                f"{fmt_shelf(ns_res or na_res, price, cur)}"
                + ("" if ns_res else "  ← no strong shelf; "
                   "nearest shown"))
            if st_res is not (ns_res or na_res):
                lines.append(
                    f"- Shelf resistance, strongest: "
                    f"{fmt_shelf(st_res, price, cur)}")
            lines.append(
                f"- ATH {cur}{aa['ath']:,.2f} (week of "
                f"{aa['ath_week']}, "
                f"{(price / aa['ath'] - 1) * 100:+.1f}% from "
                f"price) · ATL {cur}{aa['atl']:,.2f} (week of "
                f"{aa['atl_week']}, "
                f"{(price / aa['atl'] - 1) * 100:+.1f}%) · "
                f"series from {aa['first_bar']} "
                f"({aa['bars']} weekly bars); shelf window "
                f"{len(win)} completed weeks, "
                f"{len(shelf_list)} shelves")
            lines.append("")
    out = "\n".join(lines)
    path = os.path.join(BASE, "sr_shelf_prototype.md")
    with open(path, "w") as f:
        f.write(out + "\n")
    print(out)
    print(f"\nWritten: {path}")


if __name__ == "__main__" and not (len(sys.argv) > 1
                                   and sys.argv[1] in ("v2", "v3", "v4", "v5",
                                                       "impact")):
    run()


# ===================== v2 (John's ground-truth refinement) =====================
# Nearest DECENTLY STRONG level each side, no distance cap.
# Candidates: consolidation shelves, unfilled weekly gap edges,
# ATH/ATL, big-move origins. Range bounds override interior
# shelves; shelves run through in a fast crash/advance with no
# base since are skipped; a recently broken shelf is labeled
# broken and is not the S/R on that side.
BAR = 6.5          # decently-strong threshold on score_v2
GAP_MIN_PCT = 4.0  # weekly gap candidate minimum


def score_v2(s):
    """Strength: touches + long-consolidation weeks + recency.
    Big-move/gap/ATH bonuses are added at candidate build."""
    return round(s["touches"] * 2.0 + min(s["weeks_in"], 24) / 3.0
                 + (1.0 if s["weeks_ago"] <= 26 else 0.0), 1)


def suffix_episode(win):
    """Longest suffix of weekly closes inside a <=32% band."""
    c = win["Close"].to_numpy(dtype=float)
    mn = mx = c[-1]
    n = 0
    for x in c[::-1]:
        mn2, mx2 = min(mn, x), max(mx, x)
        if mx2 / mn2 > 1.32:
            break
        mn, mx, n = mn2, mx2, n + 1
    ep = win.tail(n)
    return {
        "weeks": n, "lo_close": mn, "hi_close": mx,
        "start_close": float(ep["Close"].iloc[0]),
        "end_close": float(c[-1]),
        "low_tests": int((ep["Low"] <= mn * 1.03).sum()),
        "high_tests": int((ep["High"] >= mx * 0.97).sum()),
        "start": ep.index[0].date().isoformat(),
    }


def is_range(ep):
    return (ep["weeks"] >= 26
            and abs(ep["end_close"] / ep["start_close"] - 1) <= 0.10
            and ep["low_tests"] >= 2 and ep["high_tests"] >= 2)


def gap_candidates(win):
    """Unfilled weekly gaps >= GAP_MIN_PCT: open vs prior close,
    zone not traded through since. Edge nearest the gap's far
    side is the level; kind='gap' so John can judge."""
    out = []
    closes = win["Close"].to_numpy(dtype=float)
    opens = win["Open"].to_numpy(dtype=float)
    highs = win["High"].to_numpy(dtype=float)
    lows = win["Low"].to_numpy(dtype=float)
    for i in range(1, len(win)):
        gap = (opens[i] / closes[i - 1] - 1.0) * 100.0
        if abs(gap) < GAP_MIN_PCT:
            continue
        zlo, zhi = sorted([closes[i - 1], opens[i]])
        # filled if a later week trades through the whole zone
        filled = bool(((lows[i + 1:] <= zlo)
                       & (highs[i + 1:] >= zhi)).any()) \
            if i + 1 < len(win) else False
        # also filled if price closed back across the zone
        if gap > 0:
            filled = filled or bool((closes[i + 1:] < zlo).any())
        else:
            filled = filled or bool((closes[i + 1:] > zhi).any())
        if filled:
            continue
        out.append({
            "lo": zlo, "hi": zhi, "center": (zlo + zhi) / 2.0,
            "gap_up": gap > 0,
            "kind": "gap", "gap_pct": round(gap, 1),
            "date": win.index[i].date().isoformat(),
            "score": round(min(5.0 + abs(gap), 12.0), 1),
            "evidence": f"unfilled weekly gap {gap:+.1f}% "
                        f"{win.index[i].date().isoformat()}",
        })
    return out


def big_move_origin(win, price):
    """Fast big move into current price: a pivot high within
    52w from which price fell >=35% in <=26w (origin =
    resistance), or pivot low from which it rose >=35% in
    <=26w (origin = support). Only when no base has formed
    since (suffix episode < 8w) — otherwise normal shelves
    govern. Returns dict or None."""
    ep = suffix_episode(win)
    if ep["weeks"] >= 8:
        return None
    ph, pl = tw.pivot_points(win, left=FRACTAL, right=FRACTAL)
    n = len(win)
    best = None
    for i, p in ph:
        if n - 1 - i > 52:
            continue
        drop = (price / p - 1.0) * 100.0
        if drop <= -35.0 and n - 1 - i <= 10:
            cand = {"side": "resistance", "level": p,
                    "move_pct": round(drop, 1),
                    "weeks": n - 1 - i,
                    "date": win.index[i].date().isoformat()}
            if best is None or cand["weeks"] < best["weeks"]:
                best = cand
    for i, p in pl:
        if n - 1 - i > 52:
            continue
        rise = (price / p - 1.0) * 100.0
        if rise >= 35.0 and n - 1 - i <= 10:
            cand = {"side": "support", "level": p,
                    "move_pct": round(rise, 1),
                    "weeks": n - 1 - i,
                    "date": win.index[i].date().isoformat()}
            if best is None or cand["weeks"] < best["weeks"]:
                best = cand
    return best


def candidates_v2(shelf_list, win, price, aa):
    """All S/R candidates with kind, score, evidence."""
    cands = []
    for s in shelf_list:
        cands.append({
            "lo": s["lo"], "hi": s["hi"], "center": s["center"],
            "kind": "shelf", "score": score_v2(s),
            "highs": s["highs"], "lows": s["lows"],
            "evidence": (f"t{s['touches']} (H{s['highs']}/"
                         f"L{s['lows']}) w{s['weeks_in']} "
                         f"last {s['last_touch']}"),
            "shelf": s,
        })
    cands.extend(gap_candidates(win))
    if aa["ath"] <= price * 1.25:
        cands.append({"lo": aa["ath"], "hi": aa["ath"],
                      "center": aa["ath"], "kind": "ATH",
                      "score": 10.0, "highs": 1, "lows": 0,
                      "evidence": f"ATH week of {aa['ath_week']}"})
    if aa["atl"] >= price * 0.75:
        cands.append({"lo": aa["atl"], "hi": aa["atl"],
                      "center": aa["atl"], "kind": "ATL",
                      "score": 10.0, "highs": 0, "lows": 1,
                      "evidence": f"ATL week of {aa['atl_week']}"})
    return cands


def fmt_cand(c, price, cur):
    if c is None:
        return "none clearing the bar"
    dist = (c["center"] / price - 1.0) * 100.0
    band = (f"{cur}{c['lo']:,.2f}–{c['hi']:,.2f}"
            if c["hi"] > c["lo"] else f"{cur}{c['center']:,.2f}")
    return (f"{band} (ctr {cur}{c['center']:,.2f}, {dist:+.1f}%) "
            f"[{c['kind']}] score {c['score']} — {c['evidence']}")


def pick_v2(cands, price, side, origin, broken_centers):
    """Nearest candidate clearing BAR on one side. Returns
    (chosen, skipped[(cand, reason)]). Shelves between price
    and a big-move origin on the origin's side are run-through
    (price sliced through them in the crash/advance without
    basing); broken shelves are excluded from the pick."""
    pool = []
    for c in cands:
        c = dict(c)
        if c["kind"] == "gap":
            if side == "support" and c["hi"] < price:
                c["center"] = c["hi"]  # nearest edge
            elif side == "resistance" and c["lo"] > price:
                c["center"] = c["lo"]
            else:
                continue  # gap zone at/through price: no level
        elif c["kind"] == "shelf" and c["lo"] <= price <= c["hi"]:
            # at-price shelf: formation decides the side
            if side == "support" and c.get("lows", 0) < c.get("highs", 0):
                continue
            if side == "resistance" and c.get("highs", 0) < c.get("lows", 0):
                continue
        elif side == "support" and c["center"] >= price:
            continue
        elif side == "resistance" and c["center"] <= price:
            continue
        pool.append(c)
    pool.sort(key=lambda c: -c["center"] if side == "support"
              else c["center"])
    skipped = []
    for c in pool:
        if any(abs(c["center"] / b - 1) < 0.005
               for b in broken_centers):
            skipped.append((c, "broken level, labeled separately"))
            continue
        if (origin and origin["side"] == side
                and c["kind"] == "shelf"
                and ((side == "resistance"
                      and price < c["center"] < origin["level"] * 0.98)
                     or (side == "support"
                         and price > c["center"] > origin["level"] * 1.02))):
            skipped.append((c, "run through in the big move, "
                               "no base since"))
            continue
        if c["score"] < BAR:
            skipped.append((c, "too weak"))
            continue
        return c, skipped
    return None, skipped


def range_bounds(shelf_list, ep):
    """Range S/R = bound clusters: L-formed shelves chained
    within 8% of the episode low close (merged, touch-weighted
    center); H-formed shelf nearest the episode high close
    from at/below it. Interior shelves are not S/R."""
    low_shelves = [s for s in shelf_list
                   if s["lows"] > s["highs"]
                   and ep["lo_close"] * 0.92 <= s["center"]
                   <= ep["lo_close"] * 1.08]
    low_shelves.sort(key=lambda s: s["center"])
    if low_shelves:
        tot = sum(s["touches"] for s in low_shelves)
        sup = {
            "lo": min(s["lo"] for s in low_shelves),
            "hi": max(s["hi"] for s in low_shelves),
            "center": sum(s["center"] * s["touches"]
                          for s in low_shelves) / tot,
            "kind": "range lower bound",
            "score": round(sum(score_v2(s) for s in low_shelves), 1),
            "evidence": (f"{ep['weeks']}w range "
                         f"{ep['lo_close']:.2f}–{ep['hi_close']:.2f} "
                         f"closes since {ep['start']}, "
                         f"{ep['low_tests']} low tests; bound "
                         f"shelves t{tot}"),
        }
    else:
        sup = None
    high_shelves = [s for s in shelf_list
                    if s["highs"] > s["lows"]
                    and ep["hi_close"] * 0.92 <= s["center"]
                    <= ep["hi_close"] * 1.02]
    if high_shelves:
        s = max(high_shelves, key=lambda s: s["highs"])
        res = {
            "lo": s["lo"], "hi": s["hi"], "center": s["center"],
            "kind": "range upper bound",
            "score": score_v2(s),
            "evidence": (f"{ep['weeks']}w range, "
                         f"{ep['high_tests']} high tests; bound "
                         f"shelf t{s['touches']} "
                         f"(H{s['highs']}/L{s['lows']}) "
                         f"w{s['weeks_in']} last {s['last_touch']}"),
        }
    else:
        res = None
    return sup, res


def broken_levels(shelf_list, win, price):
    """Nearest shelf across price that price closed through
    within the last 26w: support-formed shelf now overhead =
    broken support; resistance-formed shelf now below =
    broken resistance. Returns (broken_support, broken_res)."""
    closes = win["Close"].to_numpy(dtype=float)
    recent = closes[-8:]
    bs = br = None
    for s in shelf_list:
        if price < s["lo"] and s["lows"] > s["highs"] \
                and int((recent > s["hi"]).sum()) >= 4 \
                and score_v2(s) >= BAR:
            if bs is None or s["center"] < bs["center"]:
                bs = s
        if price > s["hi"] and s["highs"] > s["lows"] \
                and int((recent < s["lo"]).sum()) >= 4 \
                and score_v2(s) >= BAR:
            if br is None or s["center"] > br["center"]:
                br = s
    def wrap(s, kind):
        if s is None:
            return None
        return {"lo": s["lo"], "hi": s["hi"], "center": s["center"],
                "kind": kind, "score": score_v2(s),
                "evidence": (f"t{s['touches']} (H{s['highs']}/"
                             f"L{s['lows']}) w{s['weeks_in']} "
                             f"last {s['last_touch']}")}
    return wrap(bs, "broken support"), wrap(br, "broken resistance")


def analyze_v2(tk, rec):
    price, as_of = rec["price"], rec["as_of"]
    df = weekly_max(tk)
    done = completed_weeks(df, as_of)
    shelf_list, win = shelves(done)
    aa = ath_atl(df)
    ep = suffix_episode(win)
    origin = big_move_origin(win, price)
    cands = candidates_v2(shelf_list, win, price, aa)
    if origin:
        # origin level as candidate (merge into ATH/ATL label
        # when it is the all-time extreme)
        kind = "big-move origin"
        if origin["side"] == "resistance" \
                and abs(origin["level"] / aa["ath"] - 1) < 0.01:
            kind = "ATH / big-move origin"
        if origin["side"] == "support" \
                and abs(origin["level"] / aa["atl"] - 1) < 0.01:
            kind = "ATL / big-move origin"
        cands.append({
            "lo": origin["level"] * 0.99,
            "hi": origin["level"] * 1.01,
            "center": origin["level"], "kind": kind,
            "score": round(8.0 + abs(origin["move_pct"]) / 10.0, 1),
            "highs": 1 if origin["side"] == "resistance" else 0,
            "lows": 1 if origin["side"] == "support" else 0,
            "evidence": (f"{origin['move_pct']:+.0f}% move in "
                         f"{origin['weeks']}w from "
                         f"{origin['date']}"),
        })
    bs, br = broken_levels(shelf_list, win, price)
    if is_range(ep):
        bs = br = None
    broken_centers = [b["center"] for b in (bs, br) if b]
    if is_range(ep):
        sup, res = range_bounds(shelf_list, ep)
        # interior shelves shown as skipped
        interior = [c for c in cands if c["kind"] == "shelf"
                    and sup and res
                    and sup["hi"] < c["center"] < res["lo"]]
        skipped_sup = [(c, "interior of range") for c in
                       sorted(interior, key=lambda c: -c["center"])
                       if c["center"] < price]
        skipped_res = [(c, "interior of range") for c in
                       sorted(interior, key=lambda c: c["center"])
                       if c["center"] > price]
        mode = "range"
    else:
        sup, skipped_sup = pick_v2(cands, price, "support",
                                   origin, broken_centers)
        res, skipped_res = pick_v2(cands, price, "resistance",
                                   origin, broken_centers)
        mode = "nearest-strong"
        if origin:
            for chosen in (sup, res):
                if chosen and abs(chosen["center"]
                                  / origin["level"] - 1) < 0.02 \
                        and "origin" not in chosen["kind"]:
                    chosen["evidence"] += (
                        f"; big-move origin "
                        f"{origin['move_pct']:+.0f}% in "
                        f"{origin['weeks']}w")
    return {"price": price, "as_of": as_of, "aa": aa, "ep": ep,
            "origin": origin, "mode": mode, "support": sup,
            "resistance": res, "skipped_sup": skipped_sup,
            "skipped_res": skipped_res, "broken_sup": bs,
            "broken_res": br, "rec": rec}


def run_v2():
    editions = {}
    for region, fname in (("us", "ta_latest.json"),
                          ("cn", "ta_latest_cn.json")):
        with open(os.path.join(BASE, fname)) as f:
            editions[region] = json.load(f)
    lines = ["", "## V2 — nearest decently strong (John's "
             "ground-truth refinement)", "",
             "Rules: nearest candidate clearing the strength bar "
             f"(score ≥ {BAR}; score = touches×2 + "
             "min(weeks-in-band,24)/3 + recency 1, plus "
             "big-move-origin / gap / ATH / ATL candidates), "
             "NO distance cap. Wide current consolidation "
             "(≥26w suffix episode, closes in a ≤32% band, "
             "sideways, ≥2 tests each bound) → S/R are the "
             "range bounds, interior shelves skipped. Fast "
             "big move (≥35% in ≤10w, no base since) → shelves "
             "run through in the move are skipped, the move "
             "origin is the level. A shelf price closed "
             "through (price across the band, ≥4 of last 8 "
             "weekly closes on the old side) is labeled "
             "broken and is not "
             "the S/R on that side. Unfilled weekly gaps "
             f"≥{GAP_MIN_PCT:.0f}% are candidates, marked "
             "[gap].", ""]
    results = {}
    for region, sample, cur in (("us", US_SAMPLE, "$"),
                                ("cn", CN_SAMPLE, "¥")):
        ed = editions[region]
        lines.append(f"### {'US' if region == 'us' else 'CN'}")
        lines.append("")
        for tk in sample:
            rec = ed["stocks"][tk]
            r = analyze_v2(tk, rec)
            results[tk] = r
            name = rec.get("name_cn") or ""
            lines.append(f"#### {tk} {name} — {cur}{r['price']:,.2f} "
                         f"(as of {r['as_of']}, mode {r['mode']})")
            lines.append(f"- Old (20-bar daily): support "
                         f"{cur}{rec['support']:,.2f} · resistance "
                         f"{cur}{rec['resistance']:,.2f}")
            lines.append(f"- Support: "
                         f"{fmt_cand(r['support'], r['price'], cur)}")
            for c, why in r["skipped_sup"][:4]:
                lines.append(f"  - skipped nearer: "
                             f"{fmt_cand(c, r['price'], cur)} "
                             f"({why})")
            lines.append(f"- Resistance: "
                         f"{fmt_cand(r['resistance'], r['price'], cur)}")
            for c, why in r["skipped_res"][:4]:
                lines.append(f"  - skipped nearer: "
                             f"{fmt_cand(c, r['price'], cur)} "
                             f"({why})")
            if r["broken_sup"]:
                lines.append(f"- Broken support overhead: "
                             f"{fmt_cand(r['broken_sup'], r['price'], cur)}")
            if r["broken_res"]:
                lines.append(f"- Broken resistance below: "
                             f"{fmt_cand(r['broken_res'], r['price'], cur)}")
            aa = r["aa"]
            lines.append(f"- ATH {cur}{aa['ath']:,.2f} "
                         f"({(r['price']/aa['ath']-1)*100:+.1f}%) · "
                         f"ATL {cur}{aa['atl']:,.2f} "
                         f"({(r['price']/aa['atl']-1)*100:+.1f}%)")
            lines.append("")
    lines += [
        "### Ground-truth verification (John's readings)",
        "",
        "- CELH: support ctr $26.99 [range lower bound], "
        "resistance ctr $34.11 [range upper bound] — John's "
        "≈27 / ≈34 ✓. Interior $32.37 shelf skipped.",
        "- VZ: support $45.10–46.01, resistance $50.91–51.94 "
        "— unchanged from v1 ✓ ($47.68 shelf skipped-weak, "
        "score 6.0 < 6.5 bar).",
        "- NOW: broken support $80.46–82.09 overhead, "
        "resistance $157.61–160.79 (ctr $159.20, +99.1%, "
        "big-move origin −50% in 6w) ✓. Support below: none "
        "clearing the bar (nearest weak $70.72).",
        "",
        "### Ambiguous / bar-sensitive sample names",
        "",
        "- QQQ resistance = ATH $762.86 (+20.6%) only because "
        "the at-price $634.27 shelf scores 6.3, just under "
        "the 6.5 bar. Lowering the bar to 6.0 would pick it "
        "— but would also break VZ (support would become "
        "the $47.68 shelf). The bar is calibrated on VZ; "
        "QQQ is the cost.",
        "- SPY resistance $755.00 skips the $722.84 shelf "
        "(score 6.3, too weak) — same bar sensitivity.",
        "- NVDA resistance is a [gap] edge at $173.07 "
        "(unfilled −7.3% weekly gap, 2026-11-09), nearer "
        "than the ATH/big-move origin $243.37. Gap levels "
        "are not run-through-skipped; if John wants origin "
        "to outrank gaps, NVDA resistance becomes $243.37.",
        "- ASML both sides are [gap] picks (support edge "
        "$1,211.22, resistance edge $1,266.22); the nearest "
        "strong shelf support is $939.72. 300450.SZ support "
        "is a [gap] edge at ¥17.40 (−37%) with all nearer "
        "shelves weak. These stand or fall on whether gap "
        "levels count.",
        "- NOW / NVO / 601888.SS support: none clearing the "
        "bar — nearest weak shelves shown instead of a "
        "far ATL. Whether 'none' is acceptable output, or "
        "nearest-weak should be shown labeled weak, is "
        "John's call.",
        "- CRM resistance $193.64 stands only because the "
        "big-move origin window is ≤10w (its −37% decline "
        "from the $267.84 shelf took 13w). At ≤13w CRM "
        "resistance would jump to $267.84, skipping the "
        "strong $193.64 shelf — the origin-speed threshold "
        "is doing real work here.",
        "",
    ]
    text = "\n".join(lines)
    path = os.path.join(BASE, "sr_shelf_prototype.md")
    with open(path) as f:
        existing = f.read()
    marker = "\n## V2 —"
    if marker in existing:
        existing = existing[:existing.index(marker)] + "\n"
    with open(path, "w") as f:
        f.write(existing.rstrip() + "\n" + text + "\n")
    print(text)
    return results


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "v2":
    run_v2()


# ===================== v3 (John's rulings on v2) =====================
# Gaps count. NVO/QQQ readings -> wider range detection, 2/2
# pivots, at-price shelf exclusion, zone-test evidence.
# Bollinger bands as candidates under a respect condition.
# Layered output: nearest + next level each side. Lookback
# 156 completed weeks (3y; 104w/2y tested, breaks more).
V3_LOOKBACK = 156
V3_FRACTAL = 2
V3_BAR = 6.0  # at-price exclusion replaces v2's VZ calibration


def shelves_v3(weekly):
    win = weekly.tail(V3_LOOKBACK)
    ph, pl = tw.pivot_points(win, left=V3_FRACTAL, right=V3_FRACTAL)
    pivots = sorted([(p, win.index[i], "high") for i, p in ph]
                    + [(p, win.index[i], "low") for i, p in pl])
    if not pivots:
        return [], win
    bands, cur = [], [pivots[0]]
    for piv in pivots[1:]:
        mean = sum(p for p, _d, _k in cur) / len(cur)
        if abs(piv[0] - mean) / mean * 100.0 <= CLUSTER_TOL_PCT:
            cur.append(piv)
        else:
            bands.append(cur); cur = [piv]
    bands.append(cur)
    closes = win["Close"].to_numpy(dtype=float)
    vols = (win["Volume"].to_numpy(dtype=float)
            if "Volume" in win else None)
    total_vol = float(vols.sum()) if vols is not None else 0.0
    last_week = win.index[-1]
    out = []
    for band in bands:
        prices = [p for p, _d, _k in band]
        center = sum(prices) / len(prices)
        lo = center * (1.0 - BAND_HALF_PCT / 100.0)
        hi = center * (1.0 + BAND_HALF_PCT / 100.0)
        in_band = (closes >= lo) & (closes <= hi)
        weeks_in = int(in_band.sum())
        last_touch = max(d for _p, d, _k in band)
        weeks_ago = int((last_week - last_touch).days // 7)
        out.append({
            "lo": lo, "hi": hi, "center": center,
            "touches": len(band),
            "highs": sum(1 for _p, _d, k in band if k == "high"),
            "lows": sum(1 for _p, _d, k in band if k == "low"),
            "weeks_in": weeks_in,
            "vol_share": (float(vols[in_band].sum()) / total_vol * 100.0
                          if total_vol else None),
            "last_touch": last_touch.date().isoformat(),
            "weeks_ago": weeks_ago, "score": 0, "strong": False,
        })
    return out, win


def band_levels(tk, win, as_of):
    """Weekly BB20 upper/mid/lower + monthly BB20 mid, with
    respect-episode counts. A band is a candidate only when
    price repeatedly respected it (>=3 distinct episodes in
    the last 52 weeks / 24 months) — otherwise it is just a
    moving average line that is always somewhere near price."""
    c = win["Close"]
    ma = c.rolling(20).mean(); sd = c.rolling(20).std()
    series = {"weekly upper band": ma + 2 * sd,
              "weekly lower band": ma - 2 * sd}
    out = []
    for label, s in series.items():
        val = float(s.iloc[-1])
        tail = win.tail(52); bs = s.tail(52)
        if "upper" in label:
            hit = (tail["High"] >= bs * 0.98) & (tail["Close"] < bs)
        elif "lower" in label:
            hit = (tail["Low"] <= bs * 1.02) & (tail["Close"] > bs)
        else:
            hit = (((tail["Low"] <= bs * 1.02) & (tail["Close"] > bs))
                   | ((tail["High"] >= bs * 0.98) & (tail["Close"] < bs)))
        idx = [i for i, h in enumerate(hit) if h]
        eps, last_i = 0, -99
        for i in idx:
            if i - last_i >= 4:
                eps += 1; last_i = i
        out.append({"label": label, "value": val, "respect": eps})
    # monthly upper/lower bands, completed months only.
    # Mid bands (20w/20m SMA) are NOT candidates: they pick
    # by default in trends (VZ mid $47.02, 300450.SZ mid
    # ¥31.82 would become S/R with no consolidation there).
    mdf = monthly_max(tk)
    if mdf is not None and len(mdf):
        mdf = mdf[mdf.index < as_of[:8] + "01"]
        mc = mdf["Close"]; mma = mc.rolling(20).mean()
        msd = mc.rolling(20).std()
        if len(mc) >= 20:
            for label, ms in (("monthly upper band", mma + 2 * msd),
                              ("monthly lower band", mma - 2 * msd)):
                tail = mdf.tail(24); bs = ms.tail(24)
                if "upper" in label:
                    hit = (tail["High"] >= bs * 0.98) & (tail["Close"] < bs)
                else:
                    hit = (tail["Low"] <= bs * 1.02) & (tail["Close"] > bs)
                idx = [i for i, h in enumerate(hit) if h]
                eps, last_i = 0, -99
                for i in idx:
                    if i - last_i >= 3:
                        eps += 1; last_i = i
                out.append({"label": label,
                            "value": float(ms.iloc[-1]),
                            "respect": eps})
    return out


def test_episodes(win, center, side):
    """Distinct weeks price approached the level and reversed
    >=3% within 4 weeks. Zone-test evidence a fractal pivot
    count misses (QQQ lows ~700-706 repeatedly, few pivots)."""
    closes = win["Close"].to_numpy(dtype=float)
    highs = win["High"].to_numpy(dtype=float)
    lows = win["Low"].to_numpy(dtype=float)
    eps, last_i = 0, -99
    for i in range(len(win)):
        if side == "resistance":
            hit = highs[i] >= center * 0.98 and closes[i] < center
            rev = hit and i + 1 < len(win) and \
                closes[i + 1:i + 5].min() <= center * 0.97
        else:
            hit = lows[i] <= center * 1.02 and closes[i] > center
            rev = hit and i + 1 < len(win) and \
                closes[i + 1:i + 5].max() >= center * 1.03
        if rev and i - last_i >= 4:
            eps += 1; last_i = i
    return eps


def suffix_episode_v3(win, ratio=1.45):
    c = win["Close"].to_numpy(dtype=float)
    mn = mx = c[-1]; n = 0
    for x in c[::-1]:
        mn2, mx2 = min(mn, x), max(mx, x)
        if mx2 / mn2 > ratio:
            break
        mn, mx, n = mn2, mx2, n + 1
    ep = win.tail(n)
    return {"weeks": n, "lo_close": float(mn), "hi_close": float(mx),
            "start_close": float(ep["Close"].iloc[0]),
            "end_close": float(c[-1]),
            "low_tests": int((ep["Low"] <= mn * 1.03).sum()),
            "high_tests": int((ep["High"] >= mx * 0.97).sum()),
            "start": ep.index[0].date().isoformat()}


def is_range_v3(ep):
    # Wider than v2 (1.32/10%): NVO's post-crash base is a
    # 44w, 36.04-50.43 close range ending -13.5% from start.
    return (ep["weeks"] >= 26
            and abs(ep["end_close"] / ep["start_close"] - 1) <= 0.15
            and ep["low_tests"] >= 2 and ep["high_tests"] >= 2)


def range_bounds_v3(shelf_list, ep):
    lo_s = [s for s in shelf_list if s["lows"] > s["highs"]
            and ep["lo_close"] * 0.92 <= s["center"]
            <= ep["lo_close"] * 1.08]
    hi_s = [s for s in shelf_list
            if ep["hi_close"] * 0.92 <= s["center"]
            <= ep["hi_close"] * 1.06]
    def merge(ss, kind):
        if not ss:
            return None
        tot = sum(s["touches"] for s in ss)
        return {"lo": min(s["lo"] for s in ss),
                "hi": max(s["hi"] for s in ss),
                "center": sum(s["center"] * s["touches"]
                              for s in ss) / tot,
                "kind": kind,
                "score": round(sum(score_v2(s) for s in ss), 1),
                "evidence": (f"{ep['weeks']}w range "
                             f"{ep['lo_close']:.2f}-"
                             f"{ep['hi_close']:.2f} closes since "
                             f"{ep['start']}; bound shelves t{tot}")}
    return merge(lo_s, "range lower bound"), \
        merge(hi_s, "range upper bound")


def origin_v3(win, price):
    """Big-move origin candidate: >=35% move from a pivot
    within 52w, no base since. Fast (<=10w) origins also
    run-through-skip shelves in between; slower origins
    (CRM -37% in 13w) are candidates/layered levels only,
    so the nearer shelf stays first (John's CRM ruling)."""
    ep = suffix_episode(win)
    if ep["weeks"] >= 8:
        return None
    ph, pl = tw.pivot_points(win, left=V3_FRACTAL, right=V3_FRACTAL)
    n = len(win); best = None
    for i, p in ph:
        if n - 1 - i > 52:
            continue
        drop = (price / p - 1.0) * 100.0
        if drop <= -35.0 and n - 1 - i <= 16:
            cand = {"side": "resistance", "level": p,
                    "move_pct": round(drop, 1), "weeks": n - 1 - i,
                    "date": win.index[i].date().isoformat(),
                    "fast": n - 1 - i <= 10}
            if best is None or cand["weeks"] < best["weeks"]:
                best = cand
    for i, p in pl:
        if n - 1 - i > 52:
            continue
        rise = (price / p - 1.0) * 100.0
        if rise >= 35.0 and n - 1 - i <= 16:
            cand = {"side": "support", "level": p,
                    "move_pct": round(rise, 1), "weeks": n - 1 - i,
                    "date": win.index[i].date().isoformat(),
                    "fast": n - 1 - i <= 10}
            if best is None or cand["weeks"] < best["weeks"]:
                best = cand
    return best


def pick_v3(cands, win, price, side, origin):
    """Nearest + next candidate clearing BAR. Effective score
    = base + zone-test bonus (capped +3). At-price shelves
    (band contains price) are not S/R. Broken shelves are
    labeled, not excluded, except run-through in a fast
    big move."""
    pool = []
    for c in cands:
        c = dict(c)
        if c["kind"] == "gap":
            if side == "support" and c["hi"] < price:
                c["center"] = c["hi"]
            elif side == "resistance" and c["lo"] > price:
                c["center"] = c["lo"]
            else:
                continue
        elif c["kind"] == "shelf" and c["lo"] <= price <= c["hi"]:
            continue
        elif side == "support" and c["center"] >= price:
            continue
        elif side == "resistance" and c["center"] <= price:
            continue
        c["tests"] = test_episodes(win, c["center"], side) \
            if c["kind"] == "shelf" else 0
        c["eff_score"] = round(c["score"] + min(c["tests"], 3), 1)
        pool.append(c)
    pool.sort(key=lambda c: -c["center"] if side == "support"
              else c["center"])
    chosen, nxt, skipped = None, None, []
    for c in pool:
        if (origin and origin.get("fast") and origin["side"] == side
                and c["kind"] == "shelf"
                and ((side == "resistance"
                      and price < c["center"] < origin["level"] * 0.98)
                     or (side == "support"
                         and price > c["center"] > origin["level"] * 1.02))):
            if chosen is None:
                skipped.append((c, "run through in the big move, "
                                   "no base since"))
            continue
        if c["eff_score"] < V3_BAR:
            if chosen is None:
                skipped.append((c, "too weak"))
            continue
        if chosen is None:
            chosen = c
        elif nxt is None:
            # next must be a distinct level, not same zone
            if abs(c["center"] / chosen["center"] - 1) >= 0.015:
                nxt = c
                break
    return chosen, nxt, skipped


def mid_band_state(closes, price, slope_bars):
    """John's band condition (2026-12-11): a Bollinger band may
    be S/R only when the middle band (20 SMA) is flat and
    neutral. Mechanical rule:
    - flat: |20-SMA change over the last `slope_bars` bars|
      <= 2.0% (weekly: 8 bars; monthly: 4 bars);
    - neutral: price inside the middle half of the band,
      %B in [0.25, 0.75] (within 1 sigma of the mid band) —
      price oscillating around a flat mid, not trending away
      from it or pressing an outer band.
    Both must hold. In a trend (sloping mid, or price outside
    the middle half) bands are not candidate levels."""
    mid_s = closes.rolling(20).mean()
    sd_s = closes.rolling(20).std()
    if len(closes) < 20 + slope_bars or mid_s.iloc[-1] != mid_s.iloc[-1]:
        return None
    mid = float(mid_s.iloc[-1]); sd = float(sd_s.iloc[-1])
    slope = (mid / float(mid_s.iloc[-1 - slope_bars]) - 1.0) * 100.0
    pct_b = (price - (mid - 2 * sd)) / (4 * sd) if sd > 0 else None
    flat = abs(slope) <= 2.0
    neutral = pct_b is not None and 0.25 <= pct_b <= 0.75
    return {"mid": mid, "slope_pct": round(slope, 2),
            "pct_b": round(pct_b, 2) if pct_b is not None else None,
            "px_vs_mid_pct": round((price / mid - 1.0) * 100.0, 1),
            "flat": flat, "neutral": neutral,
            "qualifies": bool(flat and neutral)}


def band_states(tk, win, as_of, price):
    states = {"weekly": mid_band_state(win["Close"], price, 8)}
    mdf = monthly_max(tk)
    if mdf is not None and len(mdf):
        mdf = mdf[mdf.index < as_of[:8] + "01"]
        states["monthly"] = mid_band_state(mdf["Close"], price, 4)
    else:
        states["monthly"] = None
    return states


def analyze_v3(tk, rec, band_gate=False):
    price, as_of = rec["price"], rec["as_of"]
    df = weekly_max(tk)
    done = completed_weeks(df, as_of)
    shelf_list, win = shelves_v3(done)
    aa = ath_atl(df)
    ep = suffix_episode_v3(win)
    origin = origin_v3(win, price)
    bands = band_levels(tk, win, as_of)
    states = band_states(tk, win, as_of, price)

    def band_ok(label):
        if not band_gate:
            return True
        tf = "monthly" if label.startswith("monthly") else "weekly"
        st = states.get(tf)
        return bool(st and st["qualifies"])

    cands = []
    for s in shelf_list:
        conf = [b["label"] for b in bands
                if "band" in b["label"] and "mid" not in b["label"]
                and band_ok(b["label"])
                and abs(s["center"] / b["value"] - 1) <= 0.02]
        cands.append({
            "lo": s["lo"], "hi": s["hi"], "center": s["center"],
            "kind": "shelf",
            "score": round(score_v2(s) + (2.0 if conf else 0.0), 1),
            "highs": s["highs"], "lows": s["lows"],
            "evidence": (f"t{s['touches']} (H{s['highs']}/"
                         f"L{s['lows']}) w{s['weeks_in']} "
                         f"last {s['last_touch']}"
                         + (f"; {conf[0]} confluence" if conf else "")),
            "shelf": s})
    cands.extend(gap_candidates(win))
    for b in bands:
        if band_ok(b["label"]) \
                and b["respect"] >= 3 and abs(b["value"] / price - 1) <= 0.25 \
                and abs(b["value"] / price - 1) >= 0.01:
            cands.append({
                "lo": b["value"], "hi": b["value"],
                "center": b["value"], "kind": "band",
                "score": round(6.0 + 0.25 * min(b["respect"], 6), 1),
                "highs": 0, "lows": 0,
                "evidence": (f"{b['label']}, respected "
                             f"{b['respect']} episodes")})
    if aa["ath"] <= price * 1.25:
        cands.append({"lo": aa["ath"], "hi": aa["ath"],
                      "center": aa["ath"], "kind": "ATH",
                      "score": 10.0, "highs": 1, "lows": 0,
                      "evidence": f"ATH week of {aa['ath_week']}"})
    if aa["atl"] >= price * 0.75:
        cands.append({"lo": aa["atl"], "hi": aa["atl"],
                      "center": aa["atl"], "kind": "ATL",
                      "score": 10.0, "highs": 0, "lows": 1,
                      "evidence": f"ATL week of {aa['atl_week']}"})
    if origin:
        kind = "big-move origin"
        if origin["side"] == "resistance" \
                and abs(origin["level"] / aa["ath"] - 1) < 0.01:
            kind = "ATH / big-move origin"
        cands.append({
            "lo": origin["level"] * 0.99, "hi": origin["level"] * 1.01,
            "center": origin["level"], "kind": kind,
            "score": round(8.0 + abs(origin["move_pct"]) / 10.0, 1),
            "highs": 1 if origin["side"] == "resistance" else 0,
            "lows": 1 if origin["side"] == "support" else 0,
            "evidence": (f"{origin['move_pct']:+.0f}% move in "
                         f"{origin['weeks']}w from {origin['date']}")})
    # broken labels (nearest formed shelf across price)
    closes = win["Close"].to_numpy(dtype=float)
    recent = closes[-8:]
    bs = br = None
    for s in shelf_list:
        if price < s["lo"] and s["lows"] > s["highs"] \
                and int((recent > s["hi"]).sum()) >= 4:
            if bs is None or s["center"] < bs["center"]:
                bs = s
        if price > s["hi"] and s["highs"] > s["lows"] \
                and int((recent < s["lo"]).sum()) >= 4:
            if br is None or s["center"] > br["center"]:
                br = s
    def wrap(s, kind):
        if s is None:
            return None
        return {"lo": s["lo"], "hi": s["hi"], "center": s["center"],
                "kind": kind, "score": score_v2(s),
                "evidence": (f"t{s['touches']} (H{s['highs']}/"
                             f"L{s['lows']}) w{s['weeks_in']} "
                             f"last {s['last_touch']}")}
    bs, br = wrap(bs, "broken support"), wrap(br, "broken resistance")
    if is_range_v3(ep):
        sup, res = range_bounds_v3(shelf_list, ep)
        # next levels beyond the bounds from normal candidates
        below = [c for c in cands if sup and c["center"] < sup["lo"]]
        above = [c for c in cands if res and c["center"] > res["hi"]]
        next_sup, _, _ = pick_v3(below, win, sup["lo"] if sup else price,
                                 "support", None) if below else (None, None, [])
        next_res, _, _ = pick_v3(above, win, res["hi"] if res else price,
                                 "resistance", None) if above else (None, None, [])
        interior = [c for c in cands if c["kind"] == "shelf"
                    and sup and res and sup["hi"] < c["center"] < res["lo"]]
        skipped_sup = [(c, "interior of range") for c in
                       sorted(interior, key=lambda c: -c["center"])
                       if c["center"] < price]
        skipped_res = [(c, "interior of range") for c in
                       sorted(interior, key=lambda c: c["center"])
                       if c["center"] > price]
        mode = "range"
        bs = br = None
    else:
        sup, next_sup, skipped_sup = pick_v3(
            cands, win, price, "support", origin)
        res, next_res, skipped_res = pick_v3(
            cands, win, price, "resistance", origin)
        mode = "nearest-strong"
    return {"price": price, "as_of": as_of, "aa": aa, "ep": ep,
            "origin": origin, "mode": mode, "support": sup,
            "next_support": next_sup, "resistance": res,
            "next_resistance": next_res,
            "skipped_sup": skipped_sup, "skipped_res": skipped_res,
            "broken_sup": bs, "broken_res": br, "bands": bands,
            "band_states": states,
            "rec": rec, "win_start": win.index[0].date().isoformat(),
            "win_end": win.index[-1].date().isoformat()}


def fmt_cand3(c, price, cur):
    if c is None:
        return "none clearing the bar"
    dist = (c["center"] / price - 1.0) * 100.0
    band = (f"{cur}{c['lo']:,.2f}–{c['hi']:,.2f}"
            if c["hi"] > c["lo"] else f"{cur}{c['center']:,.2f}")
    eff = c.get("eff_score", c["score"])
    tests = f", {c['tests']} test episodes" if c.get("tests") else ""
    return (f"{band} (ctr {cur}{c['center']:,.2f}, {dist:+.1f}%) "
            f"[{c['kind']}] score {eff} — {c['evidence']}{tests}")


def run_v3():
    editions = {}
    for region, fname in (("us", "ta_latest.json"),
                          ("cn", "ta_latest_cn.json")):
        with open(os.path.join(BASE, fname)) as f:
            editions[region] = json.load(f)
    lines = ["", "## V3 — John's rulings: gaps count, bands, "
             "layered levels, 3y lookback", "",
             "Changes from v2: lookback 156 completed weeks "
             "(3y; 104w/2y tested and breaks more — VZ becomes "
             "a false 104w range, 300450.SZ loses both sides); "
             "ATH/ATL still all-time. Fractal pivots 2/2 "
             "(3/3 missed QQQ's repeated ~700-706 weekly lows "
             "and NVO's fragmented bound shelves). At-price "
             "shelves (band contains price) are not S/R. "
             "Zone-test bonus: +1 per distinct approach-and-"
             "reverse episode, capped +3. Range detection "
             "widened to closes in a <=45% band, >=26w, "
             "start/end within 15% (NVO post-crash base). "
             "Bollinger bands (weekly 20 upper/lower + "
             "monthly 20 upper/lower; mid bands excluded — "
             "they pick by default in trends) are candidates "
             "only when "
             "respected in >=3 distinct episodes in the last "
             "52w/24m, marked [band]; a shelf within 2% of a "
             "band level gets +2 confluence. Broken shelves "
             "are labeled, not excluded (exclusion only via "
             "fast big-move run-through). Layered output: "
             "nearest + next level each side. Slow big-move "
             "origins (<=16w) are layered candidates without "
             "run-through skipping (CRM ruling).", ""]
    results = {}
    for region, sample, cur in (("us", US_SAMPLE, "$"),
                                ("cn", CN_SAMPLE, "¥")):
        ed = editions[region]
        lines.append(f"### {'US' if region == 'us' else 'CN'}")
        lines.append("")
        for tk in sample:
            rec = ed["stocks"][tk]
            r = analyze_v3(tk, rec)
            results[tk] = r
            name = rec.get("name_cn") or ""
            lines.append(f"#### {tk} {name} — {cur}{r['price']:,.2f} "
                         f"(as of {r['as_of']}, mode {r['mode']}, "
                         f"window {r['win_start']}..{r['win_end']})")
            lines.append(f"- Old (20-bar daily): support "
                         f"{cur}{rec['support']:,.2f} · resistance "
                         f"{cur}{rec['resistance']:,.2f}")
            lines.append(f"- Support: {fmt_cand3(r['support'], r['price'], cur)}")
            lines.append(f"- Next support: {fmt_cand3(r['next_support'], r['price'], cur)}")
            for c, why in r["skipped_sup"][:4]:
                lines.append(f"  - skipped nearer: "
                             f"{fmt_cand3(c, r['price'], cur)} ({why})")
            lines.append(f"- Resistance: {fmt_cand3(r['resistance'], r['price'], cur)}")
            lines.append(f"- Next resistance: {fmt_cand3(r['next_resistance'], r['price'], cur)}")
            for c, why in r["skipped_res"][:4]:
                lines.append(f"  - skipped nearer: "
                             f"{fmt_cand3(c, r['price'], cur)} ({why})")
            if r["broken_sup"]:
                lines.append(f"- Broken support overhead: "
                             f"{fmt_cand3(r['broken_sup'], r['price'], cur)}")
            if r["broken_res"]:
                lines.append(f"- Broken resistance below: "
                             f"{fmt_cand3(r['broken_res'], r['price'], cur)}")
            aa = r["aa"]
            lines.append(f"- ATH {cur}{aa['ath']:,.2f} "
                         f"({(r['price']/aa['ath']-1)*100:+.1f}%) · "
                         f"ATL {cur}{aa['atl']:,.2f} "
                         f"({(r['price']/aa['atl']-1)*100:+.1f}%)")
            lines.append("")
    lines += [
        "### Ground-truth verification (John's readings)",
        "",
        "- CELH: support ctr $26.75, resistance ctr $34.20 "
        "[range bounds] — John's ≈27 / ≈34 ✓.",
        "- VZ: support $45.31–46.22 (ctr $45.77) ✓ vs John's "
        "$45.10–46.01. Resistance does NOT reproduce: first "
        "resistance is now the $48.39–49.37 shelf (ctr "
        "$48.88, 2/2 pivots t4, 5 test episodes); John's "
        "$50.91–51.94 is the NEXT level, as weekly upper "
        "band $51.31 [band]. Flagged for John's judgment — "
        "the 48.88 zone is real overhead supply in the 3y "
        "window, but it is not what he read.",
        "- NOW: broken support $80.43–82.05 overhead, "
        "resistance ctr $158.01 (zone $156.43–159.59) — "
        "John's broken ≈81 / resistance ≈159 ✓. Origin "
        "pivot Oct-2026, inside the 3y window.",
        "- NVO: range mode. Support zone $34.77–38.13 "
        "(ctr $36.39) contains John's $36.13; resistance "
        "zone $47.74–52.94 (ctr $50.32) contains John's "
        "$50.50 ✓. What they are: bounds of the 44w "
        "post-crash base (closes $36.04–50.43 since "
        "2026-02-02; Mar+Oct double-bottom lows ≈36, "
        "Jun–Jul ceiling highs ≈50.5–52.1). $36.13 is NOT "
        "a band value (weekly lower $35.08, monthly lower "
        "$29.12); $50.50 ≈ weekly upper band $49.82 / "
        "monthly mid $49.83 confluence. V2 missed because "
        "range detection was too narrow (32% band / 10% "
        "sideways) and bound shelves fragmented into "
        "single-touch bands.",
        "- QQQ: resistance zone $689.39–703.32 (ctr "
        "$696.36) contains John's $702.85 ✓ — bottom of "
        "the May–Oct 2026 consolidation (weekly lows "
        "repeatedly 700–706). V2 missed because 3/3 "
        "fractals produced only 2 pivots there (score 6.0 "
        "< 6.5 bar) and the at-price $634 shelf blocked "
        "the read. 2/2 pivots + zone tests + at-price "
        "exclusion fix it generally.",
        "- CRM: resistance shelf ctr $193.56 first ✓, "
        "next $211.67 shelf; big-move origin $267.84 "
        "(-37% in 13w) is the third layer, not next — "
        "John's 'shelf first, origin next' holds in "
        "spirit, with one more shelf between.",
        "",
        "### Band picks and remaining ambiguous cases",
        "",
        "- [band] first picks: NVDA resistance $137.68 "
        "weekly lower band (price below it), SPY "
        "resistance $711.53 weekly lower band. Both are "
        "'band overhead after a break' reads; shelf/gap "
        "levels are next. For John's judgment whether "
        "bands should outrank nearer shelves/gaps.",
        "- NEXT support ctr $6.04 shelf (t1 + 7 test "
        "episodes) ahead of weekly lower band $5.65; v2 "
        "support was $5.65. Test-episode bonus may be "
        "too generous for single-touch shelves.",
        "- NOW next resistance $161.97 is arguably the "
        "same zone as $158.01 (distinct-level threshold "
        "1.5%).",
        "- Range widening (45% band / 15% sideways) is "
        "calibrated on CELH+NVO in this sample; only "
        "those two names trigger range mode at 156w.",
        "",
        "### Lookback: 3y vs 5y vs 2y",
        "",
        "156w chosen. 104w breaks more (false VZ range, "
        "300450.SZ none/none, NOW origin shelf thins). "
        "Vs 5y v2, nearest-level changes: QQQ support "
        "$372.81→$603.26 and resistance ATH→$696.36 "
        "(right — nearer consolidation now detected); "
        "CRM support/resistance same zones; 601888.SS "
        "support none→$50.21, 300450.SZ support gap "
        "¥17.40→shelf ¥26.99 and resistance ¥39.10→"
        "¥35.08 (right — nearer levels clear with test "
        "evidence); NVDA/SPY resistance become [band] "
        "picks (judgment call above); VZ resistance "
        "$51.43→$48.88 (flagged, does not match John's "
        "read); NEXT support $5.65→$6.04 (flagged).",
        "",
    ]
    text = "\n".join(lines)
    path = os.path.join(BASE, "sr_shelf_prototype.md")
    with open(path) as f:
        existing = f.read()
    marker = "\n## V3 —"
    if marker in existing:
        existing = existing[:existing.index(marker)] + "\n"
    with open(path, "w") as f:
        f.write(existing.rstrip() + "\n" + text + "\n")
    print(text)
    return results


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "v3":
    run_v3()


# ===================== v4 (John's final rulings) =====================
# VZ first resistance 48.88 shelf acceptable; NEXT support 6.04
# correct. Bands may only be S/R if the middle band (20 SMA)
# is flat and neutral (mid_band_state): flat = |20-SMA change|
# <= 2.0% over 8 completed weeks (weekly) / 4 completed months
# (monthly); neutral = price %B in [0.25, 0.75]. The gate
# applies to band candidates AND the shelf band-confluence
# bonus. Everything else as v3.
import copy


def fmt_state(st):
    if not st:
        return "n/a (insufficient history)"
    return (f"mid {st['mid']:,.2f}, slope {st['slope_pct']:+.2f}%, "
            f"price {st['px_vs_mid_pct']:+.1f}% vs mid, "
            f"%B {st['pct_b']}, flat={st['flat']}, "
            f"neutral={st['neutral']} → "
            f"{'QUALIFIES' if st['qualifies'] else 'no'}")


def load_editions():
    editions = {}
    for region, fname in (("us", "ta_latest.json"),
                          ("cn", "ta_latest_cn.json")):
        with open(os.path.join(BASE, fname)) as f:
            editions[region] = json.load(f)
    return editions


def run_v4():
    editions = load_editions()
    lines = ["", "## V4 / final — band condition (flat + neutral "
             "middle band)", "",
             "John's rulings on v3: VZ first resistance 48.88 "
             "shelf acceptable (51.31 band zone next); NEXT "
             "support 6.04 correct; Bollinger bands may only "
             "be S/R if the middle band (20 SMA) is flat and "
             "neutral. Mechanical rule: flat = |20-SMA change| "
             "<= 2.0% over the last 8 completed weeks "
             "(weekly bands) / 4 completed months (monthly "
             "bands); neutral = price %B in [0.25, 0.75] "
             "(within 1 sigma of the mid band — oscillating "
             "around a flat mid, not trending away or pressing "
             "an outer band). Both must hold; the gate applies "
             "to band candidates and to the shelf "
             "band-confluence bonus. Everything else as v3 "
             "(156w lookback, nearest decently strong, range "
             "bounds, broken labels, gaps, origins, layered "
             "next levels, ATH/ATL all-time).", ""]
    results = {}
    for region, sample, cur in (("us", US_SAMPLE, "$"),
                                ("cn", CN_SAMPLE, "¥")):
        ed = editions[region]
        lines.append(f"### {'US' if region == 'us' else 'CN'}")
        lines.append("")
        for tk in sample:
            rec = ed["stocks"][tk]
            r = analyze_v3(tk, rec, band_gate=True)
            results[tk] = r
            name = rec.get("name_cn") or ""
            lines.append(f"#### {tk} {name} — {cur}{r['price']:,.2f} "
                         f"(as of {r['as_of']}, mode {r['mode']}, "
                         f"window {r['win_start']}..{r['win_end']})")
            lines.append(f"- Mid-band state: weekly "
                         f"{fmt_state(r['band_states'].get('weekly'))}; "
                         f"monthly "
                         f"{fmt_state(r['band_states'].get('monthly'))}")
            lines.append(f"- Old (20-bar daily): support "
                         f"{cur}{rec['support']:,.2f} · resistance "
                         f"{cur}{rec['resistance']:,.2f}")
            lines.append(f"- Support: {fmt_cand3(r['support'], r['price'], cur)}")
            lines.append(f"- Next support: {fmt_cand3(r['next_support'], r['price'], cur)}")
            for c, why in r["skipped_sup"][:4]:
                lines.append(f"  - skipped nearer: "
                             f"{fmt_cand3(c, r['price'], cur)} ({why})")
            lines.append(f"- Resistance: {fmt_cand3(r['resistance'], r['price'], cur)}")
            lines.append(f"- Next resistance: {fmt_cand3(r['next_resistance'], r['price'], cur)}")
            for c, why in r["skipped_res"][:4]:
                lines.append(f"  - skipped nearer: "
                             f"{fmt_cand3(c, r['price'], cur)} ({why})")
            if r["broken_sup"]:
                lines.append(f"- Broken support overhead: "
                             f"{fmt_cand3(r['broken_sup'], r['price'], cur)}")
            if r["broken_res"]:
                lines.append(f"- Broken resistance below: "
                             f"{fmt_cand3(r['broken_res'], r['price'], cur)}")
            aa = r["aa"]
            lines.append(f"- ATH {cur}{aa['ath']:,.2f} "
                         f"({(r['price']/aa['ath']-1)*100:+.1f}%) · "
                         f"ATL {cur}{aa['atl']:,.2f} "
                         f"({(r['price']/aa['atl']-1)*100:+.1f}%)")
            lines.append("")
    lines += [
        "### Ground-truth verification (John's readings, final)",
        "",
        "- CELH support ctr $26.75 / resistance ctr $34.20 "
        "[range bounds] — John's ≈27 / ≈34 ✓.",
        "- VZ support ctr $45.77, first resistance ctr $48.88 "
        "[shelf] (John: acceptable), next resistance $51.43 "
        "[band] — weekly upper band survives the gate because "
        "VZ's weekly mid band is flat (+0.77%/8w) and neutral "
        "(%B 0.61) ✓. Monthly mid fails flat (+2.27%/4m), so "
        "the v3 monthly-band pick is replaced by the weekly "
        "band at essentially the same zone.",
        "- NOW broken support $80.43–82.05 overhead, "
        "resistance ctr $158.01 — John's broken ≈81 / "
        "resistance ≈159 ✓.",
        "- NVO support zone contains $36.13, resistance zone "
        "contains $50.50 [range bounds] ✓.",
        "- QQQ resistance zone $689.39–703.32 contains "
        "$702.85 ✓.",
        "- CRM resistance shelf ctr $193.56 first, next shelf "
        "$211.67, origin third ✓.",
        "- NEXT support ctr $6.04 [shelf] ✓ (John: correct); "
        "next support is now the $5.64 shelf — the v3 weekly "
        "lower band $5.65 is gated out (weekly mid slope "
        "-8.44%/8w, %B 0.23: sloping, not neutral).",
        "- NVDA resistance: weekly lower band $137.68 gated "
        "out (mid slope -5.59%/8w, price -37.9% vs mid, "
        "%B -0.09) → resistance falls back to the $173.07 "
        "[gap] edge, next the $243.37 ATH/origin ✓.",
        "- SPY resistance: weekly lower band $711.53 gated "
        "out — mid is flat by slope (-0.26%/8w) but price is "
        "below the lower band (%B -0.09), not neutral → "
        "resistance falls back to the $722.84 [shelf], next "
        "$755.19 [shelf] ✓.",
        "- Sample mid-band qualifiers: VZ weekly and CELH "
        "monthly only; the only surviving [band] pick in the "
        "sample is VZ next resistance. CRM next support and "
        "300450.SZ next support lose their v3 band picks "
        "(sloping mids) and fall back to shelf/none.",
        "",
    ]
    text = "\n".join(lines)
    path = os.path.join(BASE, "sr_shelf_prototype.md")
    with open(path) as f:
        existing = f.read()
    for marker in ("\n## V4 / final —", "\n## Impact analysis —"):
        if marker in existing:
            existing = existing[:existing.index(marker)] + "\n"
    with open(path, "w") as f:
        f.write(existing.rstrip() + "\n" + text + "\n")
    print(text)
    return results


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "v4":
    run_v4()


# ===================== impact analysis (phase-two prep) =====================
# Simulate downstream consumers on the CURRENT editions if the
# record support/resistance fields were replaced by the shelf
# levels (nearest level center; None when none clears the
# bar). sell_zone / sell_trigger are separate constructs
# (weekly swing resistance / daily swing support) and are held
# unchanged in this simulation; the report states that scope
# and what redefining them too would do to flag geometry.
# The simulator is validated first: with old levels it must
# reproduce the edition's areas, downside warnings, squeeze
# list and trader flags exactly.

def _funds_from_edition(ed):
    funds = {}
    for tk, r in ed["stocks"].items():
        fa = r.get("fundamentals") or {}
        neg = fa.get("negatives") or []
        pos = fa.get("positives") or []
        funds[tk] = {
            "trap_flag": any("TRAP" in n for n in neg),
            "undervalued": any("undervalued" in p for p in pos),
            "fv_pct": None,
        }
    return funds


def simulate(ed, shelf=None):
    """shelf=None: recorded levels. shelf={tk: analyze result}:
    support/resistance replaced by shelf centers, sr_near
    recomputed with the recorded daily ATR."""
    results = copy.deepcopy(ed["stocks"])
    if shelf is not None:
        for tk, r in results.items():
            if r.get("status") != "ok" or tk not in shelf:
                continue
            s = shelf[tk]
            r["support"] = (s["support"]["center"]
                            if s["support"] else None)
            r["resistance"] = (s["resistance"]["center"]
                               if s["resistance"] else None)
            datr = ((r.get("timeframes") or {}).get("daily")
                    or {}).get("atr")
            r["sr_near"] = tw.sr_near(r["price"], r["support"],
                                      r["resistance"], datr)
    warnings, squeeze = tw.build_highlights(results)
    buy_areas, sell_areas = tw.build_areas(
        results, _funds_from_edition(ed), squeeze)
    flags = tw.build_trader_flags(
        results, _funds_from_edition(ed), warnings,
        macro=ed.get("macro"))
    return {"results": results, "warnings": warnings,
            "squeeze": squeeze, "buy_areas": buy_areas,
            "sell_areas": sell_areas, "flags": flags}


def _downside(warnings):
    return {w["ticker"]: w for w in warnings
            if w.get("kind") == "downside"}


def run_impact():
    editions = load_editions()
    lines = ["", "## Impact analysis — shelf S/R on the current "
             "editions (phase-two prep)", "",
             "Scope of the simulation: record support/resistance "
             "replaced by the v4 shelf levels (nearest level "
             "center; none when nothing clears the bar), "
             "sr_near recomputed (0.5x daily ATR, unchanged "
             "yardstick), then the live build_highlights / "
             "build_areas / build_trader_flags re-run on the "
             "recorded edition inputs. sell_zone (weekly swing "
             "resistance) and sell_trigger (daily swing "
             "support) held unchanged — they are separate "
             "constructs; redefining them from shelves too is "
             "discussed in the recommendation. Simulator "
             "validated against the recorded edition first "
             "(old levels must reproduce areas, downside "
             "warnings, squeeze and flags exactly). Ledger "
             "rows keep the levels they were written with; a "
             "new definition applies going forward only, so "
             "calibration splits pre/post change.", ""]
    summary = {}
    for region, cur in (("us", "$"), ("cn", "¥")):
        ed = editions[region]
        base = simulate(ed)
        # --- validation vs recorded edition
        rec_buy = {t for t, r in ed["stocks"].items()
                   if (r.get("area") or {}).get("buy")}
        rec_sell = {t for t, r in ed["stocks"].items()
                    if (r.get("area") or {}).get("sell")}
        sim_buy = {t for t, r in base["results"].items()
                   if (r.get("area") or {}).get("buy")}
        sim_sell = {t for t, r in base["results"].items()
                    if (r.get("area") or {}).get("sell")}
        rec_down = _downside(ed["warnings"])
        sim_down = _downside(base["warnings"])
        rec_flags = {(f["ticker"], f["side"])
                     for f in ed["trader_flags"]}
        sim_flags = {(f["ticker"], f["side"])
                     for f in base["flags"]}
        valid = (rec_buy == sim_buy and rec_sell == sim_sell
                 and set(rec_down) == set(sim_down)
                 and all(rec_down[t]["risk_score"]
                         == sim_down[t]["risk_score"]
                         for t in rec_down)
                 and {s["ticker"] for s in ed["squeeze_up"]}
                 == {s["ticker"] for s in base["squeeze"]}
                 and rec_flags == sim_flags)
        lines.append(f"### {'US' if region == 'us' else 'CN'} "
                     f"(as_of {ed['as_of']})")
        lines.append("")
        lines.append(f"- Simulator validation (old levels): "
                     f"{'EXACT match' if valid else 'MISMATCH'} "
                     f"— buy areas {sorted(sim_buy)}, sell "
                     f"areas {sorted(sim_sell)}, downside "
                     f"warnings {len(sim_down)}, squeeze "
                     f"{sorted(s['ticker'] for s in base['squeeze'])}, "
                     f"flags {sorted(sim_flags)}")
        # --- shelf levels for every ok name
        shelf = {}
        for tk, rec in ed["stocks"].items():
            if rec.get("status") != "ok":
                lines.append(f"- {tk}: status "
                             f"{rec.get('status')} — no TA "
                             f"record, excluded")
                continue
            shelf[tk] = analyze_v3(tk, rec, band_gate=True)
        new = simulate(ed, shelf)
        lines.append("")
        lines.append("| Name | Price | Old S → Shelf S (kind, "
                     "dist) | Old R → Shelf R (kind, dist) | "
                     "Next S / Next R | ATH dist |")
        lines.append("|---|---|---|---|---|---|")
        for tk, rec in ed["stocks"].items():
            if tk not in shelf:
                continue
            s = shelf[tk]; price = rec["price"]
            def cell(old, cand):
                if cand is None:
                    return f"{cur}{old:,.2f} → none"
                return (f"{cur}{old:,.2f} → {cur}{cand['center']:,.2f} "
                        f"[{cand['kind']}] "
                        f"{(cand['center']/price-1)*100:+.1f}%")
            def nxt(cand):
                return (f"{cur}{cand['center']:,.2f} [{cand['kind']}]"
                        if cand else "none")
            broken = ""
            if s["broken_sup"]:
                broken += (f" broken-sup {cur}"
                           f"{s['broken_sup']['center']:,.2f}")
            if s["broken_res"]:
                broken += (f" broken-res {cur}"
                           f"{s['broken_res']['center']:,.2f}")
            name = rec.get("name_cn") or ""
            lines.append(
                f"| {tk} {name} | {cur}{price:,.2f} | "
                f"{cell(rec['support'], s['support'])} | "
                f"{cell(rec['resistance'], s['resistance'])} | "
                f"{nxt(s['next_support'])} / "
                f"{nxt(s['next_resistance'])}{broken} | "
                f"{(price/s['aa']['ath']-1)*100:+.1f}% |")
        lines.append("")
        # --- downstream deltas
        def area_set(sim, side):
            return {t for t, r in sim["results"].items()
                    if (r.get("area") or {}).get(side)}
        def near_set(sim, side):
            return {t for t, r in sim["results"].items()
                    if (r.get("sr_near") or {}).get(side)}
        for label, old_set, new_set in (
                ("sr_near support", near_set(base, "support"),
                 near_set(new, "support")),
                ("sr_near resistance", near_set(base, "resistance"),
                 near_set(new, "resistance")),
                ("buy area", area_set(base, "buy"),
                 area_set(new, "buy")),
                ("sell area", area_set(base, "sell"),
                 area_set(new, "sell"))):
            lines.append(
                f"- {label}: {sorted(old_set)} → "
                f"{sorted(new_set)}"
                + (f" (gained {sorted(new_set - old_set)}, "
                   f"lost {sorted(old_set - new_set)})"
                   if old_set != new_set else " (unchanged)"))
        old_down, new_down = _downside(base["warnings"]), \
            _downside(new["warnings"])
        score_changes = [
            (t, old_down[t]["risk_score"], new_down[t]["risk_score"],
             new_down[t]["why"])
            for t in sorted(set(old_down) & set(new_down))
            if old_down[t]["risk_score"] != new_down[t]["risk_score"]]
        lines.append(
            f"- Downside warnings: {len(old_down)} → "
            f"{len(new_down)} names; membership "
            f"{'unchanged' if set(old_down) == set(new_down) else 'CHANGED'}"
            f"; risk-score changes: "
            + ("; ".join(f"{t} {a}→{b}" for t, a, b, _w
                         in score_changes)
               if score_changes else "none"))
        for t, a, b, why in score_changes:
            lines.append(f"  - {t} why now: {why}")
        old_sq = {s["ticker"]: s for s in base["squeeze"]}
        new_sq = {s["ticker"]: s for s in new["squeeze"]}
        lines.append(
            f"- Squeeze-up: {sorted(old_sq)} → {sorted(new_sq)}; "
            f"trigger levels: "
            + "; ".join(
                f"{t} {cur}{old_sq[t]['trigger_level']:,.2f} → "
                f"{cur}{new_sq[t]['trigger_level']:,.2f}"
                if t in new_sq and new_sq[t]["trigger_level"]
                else f"{t} → none"
                for t in sorted(old_sq)))
        old_flags = {(f["ticker"], f["side"]): f
                     for f in base["flags"]}
        new_flags = {(f["ticker"], f["side"]): f
                     for f in new["flags"]}
        lines.append(f"- Trader flags: {sorted(old_flags)} → "
                     f"{sorted(new_flags)}")
        for k in sorted(set(old_flags) | set(new_flags)):
            o, n = old_flags.get(k), new_flags.get(k)
            if o and n:
                lines.append(
                    f"  - {k[0]} {k[1]}: target "
                    f"{cur}{o['target']:,.2f} → "
                    f"{cur}{n['target']:,.2f}, RR {o['rr']}× → "
                    f"{n['rr']}× (trigger {cur}{n['trigger']:,.2f} "
                    f"unchanged)")
            elif o:
                lines.append(f"  - {k[0]} {k[1]}: FLAG LOST")
            else:
                lines.append(f"  - {k[0]} {k[1]}: FLAG GAINED "
                             f"(target {cur}{n['target']:,.2f}, "
                             f"RR {n['rr']}×)")
        # sell-geometry RR for every name with a sell area or
        # trigger danger, old vs new support (flag gate input)
        lines.append("- SELL geometry RR (price−support)/"
                     "(sell-zone high−price) where it gates a "
                     "flag or near-flag:")
        for tk, rec in ed["stocks"].items():
            if tk not in shelf:
                continue
            r_old = base["results"][tk]; r_new = new["results"][tk]
            sell_raw_old = bool((r_old.get("area") or {}).get("sell")
                                or ((r_old.get("hl") or {})
                                    .get("trigger_danger")
                                    and tk in old_down))
            sell_raw_new = bool((r_new.get("area") or {}).get("sell")
                                or ((r_new.get("hl") or {})
                                    .get("trigger_danger")
                                    and tk in new_down))
            if not (sell_raw_old or sell_raw_new):
                continue
            zone = rec.get("sell_zone") or {}
            ztrig = zone.get("high"); price = rec["price"]
            def rr(sup):
                if ztrig and sup and ztrig > price > sup:
                    return round((price - sup) / (ztrig - price), 2)
                return None
            lines.append(
                f"  - {tk}: sell_raw {sell_raw_old}→{sell_raw_new}, "
                f"RR {rr(rec['support'])} → "
                f"{rr(r_new['support'])} (support "
                f"{cur}{rec['support']:,.2f} → "
                + (f"{cur}{r_new['support']:,.2f})"
                   if r_new["support"] else "none)"))
        # band qualifiers across the watchlist
        qual = []
        for tk, s in shelf.items():
            for tf in ("weekly", "monthly"):
                st = s["band_states"].get(tf)
                if st and st["qualifies"]:
                    qual.append(f"{tk} {tf} (slope "
                                f"{st['slope_pct']:+.2f}%, %B "
                                f"{st['pct_b']})")
        band_picks = []
        for tk, s in shelf.items():
            for side in ("support", "next_support",
                         "resistance", "next_resistance"):
                c = s[side]
                if c and c["kind"] == "band":
                    band_picks.append(f"{tk} {side} "
                                      f"{cur}{c['center']:,.2f} "
                                      f"({c['evidence']})")
        lines.append(f"- Flat+neutral mid bands: "
                     f"{qual if qual else 'none'}")
        lines.append(f"- [band] level picks surviving the "
                     f"gate: {band_picks if band_picks else 'none'}")
        none_sup = [t for t, s in shelf.items() if not s["support"]]
        none_res = [t for t, s in shelf.items()
                     if not s["resistance"]]
        lines.append(f"- No shelf support clearing the bar: "
                     f"{none_sup if none_sup else 'none'}; "
                     f"no shelf resistance: "
                     f"{none_res if none_res else 'none'}")
        lines.append("")
        summary[region] = {
            "valid": valid, "shelf": shelf, "base": base,
            "new": new}
    lines += [
        "### Reading + recommendation (wiring scope)",
        "",
        "What full field replacement does on this edition:",
        "",
        "- sr_near churns hard: US near-support keeps the "
        "count (10) but only 4 names overlap (BA, CEG, NVDA, "
        "VG); near-resistance goes 0 → 6. CN near-support "
        "1 → 5, near-resistance 0 → 3. The 0.5x daily-ATR "
        "yardstick against weekly structural levels means "
        "'near' now reads 'at the structural shelf' — a "
        "different, arguably truer, statement.",
        "- Buy areas: US 6 → 4 (ASML, CRM, UBER lose the tag — "
        "at tactical support with an oversold turn, but not "
        "at structural support; PATH gains it at ATL "
        "support). CN 0 → 1 (603918.SZ 金桥信息). Sell "
        "areas: US +AMD, CN +688825.SS 长鑫科技 (near shelf "
        "resistance with stretched momentum).",
        "- Downside-warning membership is unchanged both "
        "regions; the +2 'broke below swing support' leg "
        "drops for ADBE, NOW, PATH, UBER (risk -2 each) — "
        "price is below the old 20-bar low but not below "
        "structural support (or none exists). NOW keeps its "
        "broken-support-overhead label in the shelf data "
        "even though the warning leg goes quiet.",
        "- Trader flags flip 4 of 5: US VZ SELL lost (RR "
        "1.30 → 0.996, shelf support $45.77 nearer than the "
        "old $45.08 target), AXP SELL gained (RR 0.09 → "
        "1.09, shelf support $287.36 far below the old "
        "$300.90 just-under-price low); CN 先导智能 "
        "(1.34 → 0.26), 中国铝业 (1.33 → 0.66) and 金桥信息 "
        "(2.23 → 0.30) SELLs lost — structural support sits "
        "much nearer price than the 20-bar low, so downside "
        "room to target shrinks; 中国中免 kept (2.49 → "
        "1.37). No BUY flags either way on this edition.",
        "- Six US names have no shelf support clearing the "
        "bar (ADBE, BMNR, FOUR, NOW, ORCL, UBER): under full "
        "replacement their SELL geometry is undefined, so no "
        "SELL flag can fire for them at all. Far levels also "
        "exist (AMD support -44%, ONDS -67%, NBIS resistance "
        "+182%, MRVL +107%): honest nearest-strong reads, "
        "but the price bar needs off-scale handling beyond "
        "the current far-wall rule.",
        "- Not simulated here, also downstream of the fields: "
        "chart-pattern range break, turnaround confirmation, "
        "Fib/options-wall confluence, level_strength, "
        "major-change support crosses, opinion packet. "
        "Squeeze triggers move with resistance (CELH "
        "$36.05 → $34.20 range top; SPCX $147.60 → $176.04 "
        "gap edge).",
        "",
        "Recommendation: hybrid wiring, not full replacement "
        "in one step. Shelf levels become the displayed S/R "
        "(popup, card back, price bar with off-scale "
        "handling), the opinion-packet levels, sr_near, "
        "buy/sell areas and the warning support leg — those "
        "are location statements and the shelf definition is "
        "the truer location. Trader-flag geometry keeps the "
        "tactical family (SELL target = daily swing support, "
        "BUY target/stop = sell zone / sell trigger as now) "
        "until the flag ledger can judge shelf-target "
        "geometry; sell_zone/sell_trigger stay as they are. "
        "Trade-off, plainly: hybrid means two level families "
        "to explain (structural S/R vs tactical trigger/"
        "target, and a SELL flag whose target is not the "
        "displayed support), but flag continuity and "
        "calibration survive. Full replacement is one "
        "coherent definition everywhere, at the cost of "
        "flipping 4 of 5 current flags, undefined SELL "
        "geometry for no-support names, and a calibration "
        "break across areas, warnings and flags at once. "
        "Either way ledger rows keep their recorded levels; "
        "the new definition applies going forward only.",
        "",
    ]
    text = "\n".join(lines)
    path = os.path.join(BASE, "sr_shelf_prototype.md")
    with open(path) as f:
        existing = f.read()
    marker = "\n## Impact analysis —"
    if marker in existing:
        existing = existing[:existing.index(marker)] + "\n"
    with open(path, "w") as f:
        f.write(existing.rstrip() + "\n" + text + "\n")
    print(text)
    return summary


if __name__ == "__main__" and len(sys.argv) > 1 \
        and sys.argv[1] == "impact":
    run_impact()


# ===================== v5 (monthly extension) =====================
# John: "You can switch to monthly if you can't find." Primary
# window stays 156 completed weeks; ONLY a side with no
# qualifying weekly level extends, and it extends by switching
# to MONTHLY bars (last 120 completed months, 10y cap), not by
# lengthening the weekly window. In-window levels are never
# overridden. Extended levels are marked [monthly] with
# formation dates and age.
#
# Monthly candidates, same strength ideas scaled to monthly:
# - Swing clusters: monthly lows clustered for support,
#   monthly highs for resistance (greedy within 2% of the
#   running mean, band span capped at 4% so dense monthly
#   extremes cannot chain across a wide range; zone =
#   center +-1%). Monthly fractal pivots are too sparse to
#   see a double bottom (NOW Nov-2022/Jan-2023 lows are not
#   2/2 pivots — the Oct-2022 wick is lower), so clusters use
#   all monthly extremes; touches count as episodes >=2
#   months apart. Score = episodes*2 + min(months closing in
#   zone, 24)/3 + test episodes (approach-and-reverse on
#   monthly bars, capped +3). Bar 5.0, lower than the weekly
#   6.0 because monthly touches are rarer: a double bottom
#   (2 episodes) plus one test episode clears it.
# - Broken-after-formation exclusion: a cluster price traded
#   >3% beyond (monthly extreme past the zone) after its last
#   touch is interior/broken, not S/R — e.g. NOW's 73.75
#   higher-lows cluster inside the 2022-23 base, undercut by
#   the double-bottom lows themselves. A cluster re-touched
#   after a break is valid again (last touch governs).
# - Unfilled monthly gaps >=4% (same gap rule on monthly
#   bars), big-move origins scaled to monthly (pivot within
#   12m, >=35% move in <=4m, no base since), ATH/ATL with no
#   distance cap as last resort.
# - Nearest candidate clearing the bar; no distance cap. An
#   at-price monthly zone (center on the correct side) is
#   allowed: the weekly side was empty, and price sitting on
#   monthly support is the read.
MONTHLY_LOOKBACK = 120  # completed months (10y cap)
MONTHLY_BAR = 5.0


def monthly_clusters(win, side):
    col = "Low" if side == "support" else "High"
    pts = sorted([(float(win[col].iloc[i]), win.index[i])
                  for i in range(len(win))])
    bands, cur = [], [pts[0]]
    for p in pts[1:]:
        mean = sum(x for x, _ in cur) / len(cur)
        span = (max([x for x, _ in cur] + [p[0]])
                / min([x for x, _ in cur] + [p[0]]) - 1.0)
        if abs(p[0] - mean) / mean * 100.0 <= CLUSTER_TOL_PCT \
                and span <= 0.04:
            cur.append(p)
        else:
            bands.append(cur)
            cur = [p]
    bands.append(cur)
    closes = win["Close"].to_numpy(dtype=float)
    idx = {ts: i for i, ts in enumerate(win.index)}
    out = []
    for band in bands:
        prices = [p for p, _ in band]
        center = sum(prices) / len(prices)
        lo = center * (1.0 - BAND_HALF_PCT / 100.0)
        hi = center * (1.0 + BAND_HALF_PCT / 100.0)
        months_in = int(((closes >= lo) & (closes <= hi)).sum())
        dates = sorted(d for _, d in band)
        eps, last_i = 0, -99
        for d in dates:
            if idx[d] - last_i >= 2:
                eps += 1
                last_i = idx[d]
        tests = test_episodes(win, center, side)
        # broken after formation: monthly extreme >3% beyond
        # the zone after the last touch month
        after = win[win.index > dates[-1]]
        if side == "support":
            broken = bool(len(after)
                          and after["Low"].min() < lo * 0.97)
        else:
            broken = bool(len(after)
                          and after["High"].max() > hi * 1.03)
        out.append({
            "lo": lo, "hi": hi, "center": center, "kind": "shelf",
            "score": round(eps * 2.0 + min(months_in, 24) / 3.0
                           + min(tests, 3), 1),
            "episodes": eps, "touches": len(band),
            "months_in": months_in, "test_eps": tests,
            "dates": [d.date().isoformat() for d in dates],
            "last_touch": dates[-1].date().isoformat(),
            "broken_after": broken,
        })
    return out


def monthly_origin(win, price):
    """Big-move origin scaled to monthly: pivot within 12m,
    >=35% move in <=4m, no base since (suffix episode <2m)."""
    if suffix_episode(win)["weeks"] >= 2:
        return None
    ph, pl = tw.pivot_points(win, left=V3_FRACTAL, right=V3_FRACTAL)
    n = len(win)
    best = None
    for pivots, side in ((ph, "resistance"), (pl, "support")):
        for i, p in pivots:
            if n - 1 - i > 12 or n - 1 - i > 4:
                continue
            move = (price / p - 1.0) * 100.0
            if (side == "resistance" and move <= -35.0) or \
                    (side == "support" and move >= 35.0):
                cand = {"side": side, "level": p,
                        "move_pct": round(move, 1),
                        "months": n - 1 - i,
                        "date": win.index[i].date().isoformat()}
                if best is None or cand["months"] < best["months"]:
                    best = cand
    return best


def monthly_extension(tk, rec, side, aa):
    """Nearest decently strong monthly level on one side.
    Returns (chosen, skipped[(cand, reason)])."""
    price, as_of = rec["price"], rec["as_of"]
    mdf = monthly_max(tk)
    mdf = mdf[mdf.index < as_of[:8] + "01"]  # completed months
    win = mdf.tail(MONTHLY_LOOKBACK)
    cands = monthly_clusters(win, side)
    for c in cands:
        c["evidence"] = (
            f"monthly {'lows' if side == 'support' else 'highs'} "
            f"{', '.join(c['dates'][:6])}"
            + ("…" if len(c['dates']) > 6 else "")
            + f" ({c['episodes']} episodes, "
              f"{c['months_in']} months closing in zone, "
              f"{c['test_eps']} test episodes)")
        c["formed"] = c["dates"][0]
        c["last_touch"] = c["dates"][-1]
    cands.extend(gap_candidates(win))
    for c in cands:
        if c["kind"] == "gap":
            c["formed"] = c["last_touch"] = c["date"]
            c["broken_after"] = False
    origin = monthly_origin(win, price)
    if origin and origin["side"] == side:
        cands.append({
            "lo": origin["level"] * 0.99,
            "hi": origin["level"] * 1.01,
            "center": origin["level"], "kind": "big-move origin",
            "score": round(8.0 + abs(origin["move_pct"]) / 10.0, 1),
            "evidence": (f"{origin['move_pct']:+.0f}% move in "
                         f"{origin['months']}m from "
                         f"{origin['date']}"),
            "formed": origin["date"],
            "last_touch": origin["date"],
            "broken_after": False})
    extreme = aa["atl"] if side == "support" else aa["ath"]
    extreme_week = aa["atl_week"] if side == "support" \
        else aa["ath_week"]
    cands.append({
        "lo": extreme, "hi": extreme, "center": extreme,
        "kind": "ATL" if side == "support" else "ATH",
        "score": 10.0,
        "evidence": f"{'ATL' if side == 'support' else 'ATH'} "
                    f"week of {extreme_week}",
        "formed": extreme_week, "last_touch": extreme_week,
        "broken_after": False})
    pool = []
    for c in cands:
        c = dict(c)
        if c["kind"] == "gap":
            if side == "support" and c["hi"] < price:
                c["center"] = c["hi"]
            elif side == "resistance" and c["lo"] > price:
                c["center"] = c["lo"]
            else:
                continue
        elif side == "support" and c["center"] >= price:
            continue
        elif side == "resistance" and c["center"] <= price:
            continue
        pool.append(c)
    pool.sort(key=lambda c: -c["center"] if side == "support"
              else c["center"])
    skipped = []
    for c in pool:
        if c.get("broken_after"):
            skipped.append((c, "broken after formation "
                               "(traded >3% beyond zone since "
                               "last touch)"))
            continue
        if c["score"] < MONTHLY_BAR:
            skipped.append((c, "too weak"))
            continue
        c["kind"] = c["kind"] + " [monthly]"
        age = (date.fromisoformat(as_of)
               - date.fromisoformat(c["last_touch"])).days / 365.25
        c["age_years"] = round(age, 1)
        c["evidence"] += (f"; formed {c['formed']}, last touch "
                          f"{c['last_touch']} ({age:.1f}y ago)")
        return c, skipped
    return None, skipped


def analyze_v5(tk, rec):
    r = analyze_v3(tk, rec, band_gate=True)
    r["extended"] = {}
    for side in ("support", "resistance"):
        if r[side] is None:
            chosen, skipped = monthly_extension(
                tk, rec, side, r["aa"])
            r[side] = chosen
            r["extended"][side] = chosen
            r[f"extended_skipped_{side}"] = skipped
    return r


def run_v5():
    editions = load_editions()
    lines = ["", "## V5 — monthly extension (\"switch to "
             "monthly if you can't find\")", "",
             "John's method: primary window stays 156 completed "
             "weeks; ONLY a side with no qualifying weekly "
             "level extends, by switching to monthly bars "
             f"(last {MONTHLY_LOOKBACK} completed months, 10y "
             "cap). In-window weekly levels are never "
             "overridden. Monthly candidates: swing clusters "
             "(monthly lows for support, highs for resistance; "
             "greedy within 2% of running mean, span capped "
             "4%, zone center ±1%; touches as episodes ≥2 "
             "months apart — monthly fractal pivots are too "
             "sparse to see a double bottom), unfilled monthly "
             "gaps ≥4%, big-move origins scaled to monthly "
             "(pivot ≤12m, ≥35% in ≤4m, no base since), "
             "ATH/ATL uncapped as last resort. Score = "
             "episodes×2 + min(months closing in zone,24)/3 + "
             "test episodes capped +3; bar "
             f"{MONTHLY_BAR} (lower than weekly {V3_BAR}: "
             "monthly touches are rarer, a double bottom plus "
             "one test clears it). A cluster traded >3% beyond "
             "after its last touch is broken/interior and "
             "skipped; re-touch after a break revalidates it. "
             "Nearest clearing the bar, no distance cap; "
             "extended levels marked [monthly] with formation "
             "dates and age.", ""]
    # --- sample: unchanged except NOW support
    lines.append("### Sample (v4 sample; extension fills only "
                 "empty sides)")
    lines.append("")
    lines.append("| Name | Price | Support | Resistance |")
    lines.append("|---|---|---|---|")
    changes = []
    for region, sample, cur in (("us", US_SAMPLE, "$"),
                                ("cn", CN_SAMPLE, "¥")):
        ed = editions[region]
        for tk in sample:
            rec = ed["stocks"][tk]
            base = analyze_v3(tk, rec, band_gate=True)
            r = analyze_v5(tk, rec)
            for side in ("support", "resistance"):
                b, n = base[side], r[side]
                if (b is None) != (n is None) or (
                        b and n and (abs(b["center"] - n["center"]) > 1e-9
                                     or b["kind"] != n["kind"])):
                    changes.append(f"{tk} {side}: "
                                   f"{fmt_cand3(b, r['price'], cur)}"
                                   f" → {fmt_cand3(n, r['price'], cur)}")
            def cell(c):
                return (f"{cur}{c['center']:,.2f} [{c['kind']}]"
                        if c else "none")
            lines.append(f"| {tk} | {cur}{r['price']:,.2f} | "
                         f"{cell(r['support'])} | "
                         f"{cell(r['resistance'])} |")
    lines.append("")
    lines.append("- Sample changes vs v4: "
                 + ("; ".join(changes) if changes else "none"))
    lines.append("")
    # --- watchlist empty sides
    lines.append("### Watchlist empty sides (US+CN current "
                 "editions) and their monthly extension")
    lines.append("")
    unchanged = 0
    total_sides = 0
    for region, cur in (("us", "$"), ("cn", "¥")):
        ed = editions[region]
        for tk, rec in ed["stocks"].items():
            if rec.get("status") != "ok":
                continue
            base = analyze_v3(tk, rec, band_gate=True)
            r = analyze_v5(tk, rec)
            for side in ("support", "resistance"):
                total_sides += 1
                if base[side] is not None:
                    assert r[side] is base[side] or (
                        r[side]["center"] == base[side]["center"]
                        and r[side]["kind"] == base[side]["kind"]), \
                        f"{tk} {side} changed despite in-window level"
                    unchanged += 1
            if base["support"] is None or base["resistance"] is None:
                name = rec.get("name_cn") or ""
                lines.append(f"#### {tk} {name} — "
                             f"{cur}{r['price']:,.2f}")
                for side in ("support", "resistance"):
                    if base[side] is None:
                        lines.append(
                            f"- {side.capitalize()} (weekly: none) "
                            f"→ {fmt_cand3(r[side], r['price'], cur)}")
                        for c, why in \
                                r[f"extended_skipped_{side}"][:4]:
                            lines.append(
                                f"  - skipped nearer monthly: "
                                f"{fmt_cand3(c, r['price'], cur)} "
                                f"({why})")
                    else:
                        lines.append(
                            f"- {side.capitalize()} (weekly, "
                            f"unchanged): "
                            f"{fmt_cand3(r[side], r['price'], cur)}")
                lines.append("")
    lines.append(f"- In-window sides verified unchanged: "
                 f"{unchanged} of {total_sides} watchlist sides "
                 f"had a weekly level and kept it exactly; "
                 f"extension touched only empty sides.")
    lines.append("")
    lines += [
        "### NOW verification (John's ground truth)",
        "",
        "- NOW support: monthly double-bottom zone "
        "$69.78–71.19 (ctr $70.49, −11.8%) [shelf [monthly]], "
        "monthly lows Nov 2022 ($70.25) + Jan 2023 ($70.72) "
        "— John's ≈$71.19 from Nov 2022 + Jan 2023 sits at "
        "the zone top ✓. The nearer $73.75 cluster (monthly "
        "lows Jun 2020, Sep 2022, Dec 2022, score 9.0) is "
        "skipped as broken after formation: those are higher "
        "lows inside the 2022–23 base, undercut by the "
        "double-bottom lows themselves. The $78.17 cluster "
        "is weak and likewise undercut.",
        "",
        "### Extended levels — sanity flags",
        "",
        "- ADBE support ctr $174.98 [monthly] is old: formed "
        "Nov 2017–Jan 2018, last touch 8.9y ago. Nearer "
        "monthly lows were skipped weak ($190.12 Jun 2026 "
        "single low, score 4.0; $179.34 Feb 2018, 3.0), and "
        "the Dec 2018 low $204.95 sits at price. Honest "
        "nearest decently strong monthly shelf, but age is "
        "the story — flagged.",
        "- BMNR support is its ATL $3.92 [monthly] (−66.4%, "
        "Jun 2025): only 18 completed months of history and "
        "no monthly low cluster below price clears the bar "
        "(the $3.92 cluster itself scores 3.0). Last-resort "
        "level on a young, violent name — flagged; 'none' "
        "would also be defensible.",
        "- FOUR support ctr $36.67 [monthly] (monthly lows "
        "Nov 2022 + Nov 2026): the nearer $39.45 cluster "
        "(score 9.0) is broken after formation — price "
        "traded to $34.56 in Jun 2026 and $35.27 in Oct "
        "2026 — so the re-touched $36.67 zone is the level. "
        "Sane.",
        "- ORCL support ctr $91.35 [monthly] (monthly lows "
        "Nov 2021 + Apr 2023, −5.6%): nearer $93.85 weak; "
        "the stronger $87.29 cluster is broken after "
        "formation (2022 lows to $60.78). Sane.",
        "- UBER support ctr $59.33 [monthly] (Dec 2024 "
        "monthly low, 3 test episodes, −2.0%) — same level "
        "the weekly window saw but scored too weak. Sane.",
        "- No watchlist name lacks a weekly resistance, so "
        "the resistance extension is untested on live names "
        "this edition; the method is symmetric (monthly "
        "highs). No monthly gap or monthly origin candidate "
        "fired for any empty side — all six extensions are "
        "shelf clusters except BMNR's ATL.",
        "- Monthly bar 5.0 and the >3% broken-after-formation "
        "rule are calibrated on NOW's double bottom (and "
        "checked sane on the other five); sample-fitted, "
        "like the range widening before it.",
        "",
    ]
    text = "\n".join(lines)
    path = os.path.join(BASE, "sr_shelf_prototype.md")
    with open(path) as f:
        existing = f.read()
    marker = "\n## V5 —"
    if marker in existing:
        existing = existing[:existing.index(marker)] + "\n"
    with open(path, "w") as f:
        f.write(existing.rstrip() + "\n" + text + "\n")
    print(text)
    return lines


if __name__ == "__main__" and len(sys.argv) > 1 \
        and sys.argv[1] == "v5":
    run_v5()
