#!/usr/bin/env python3
"""Shelf support/resistance (John, 2026-12-11) — production module.

Support/resistance = nearest decently strong weekly consolidation
shelf over the last 156 completed weeks, NOT the old 20-bar daily
swing extreme ("very inaccurate" — John). Candidates: consolidation
shelves (fractal pivots clustered into bands; score = touches,
weeks closing in band, zone-test episodes, recency, band confluence),
unfilled weekly gaps >=4%, big-move origins, ATH/ATL, and Bollinger
bands ONLY when the middle band (20 SMA) is flat and neutral.
Range bounds override interior shelves; broken levels are labeled
broken with the next real shelf beyond; layered nearest + next each
side; no distance cap. A side with no qualifying weekly level
extends to monthly-chart shelves (120 completed months), marked
monthly with formation dates/age. US+CN identical method.

Ported exactly from sr_shelf_prototype.py v4+v5 (ground truth:
CELH range bounds, VZ, NOW broken/monthly, NVO, QQQ, CRM, NEXT).
Spec: ta_spec.md S/R section.
"""
from datetime import date, timedelta

import yfinance as yf

CLUSTER_TOL_PCT = 2.0
BAND_HALF_PCT = 1.0
GAP_MIN_PCT = 4.0
V3_LOOKBACK = 156
V3_FRACTAL = 2
V3_BAR = 6.0
MONTHLY_LOOKBACK = 120
MONTHLY_BAR = 5.0


def pivot_points(df, left=5, right=5):
    """Fractal swing pivots with bar positions (same extremum rule
    as ta_watchlist.pivot_points; duplicated to avoid an import
    cycle — ta_watchlist imports this module)."""
    highs = df["High"].to_numpy(dtype=float)
    lows = df["Low"].to_numpy(dtype=float)
    ph, pl = [], []
    for i in range(left, len(df) - right):
        seg_h = highs[i - left:i + right + 1]
        seg_l = lows[i - left:i + right + 1]
        if highs[i] >= seg_h.max() and (seg_h == highs[i]).sum() == 1:
            ph.append((i, float(highs[i])))
        if lows[i] <= seg_l.min() and (seg_l == lows[i]).sum() == 1:
            pl.append((i, float(lows[i])))
    return ph, pl


def _clean(df):
    if df is None or len(df) == 0:
        return None
    df = df.dropna(subset=["Close"])
    return df if len(df) else None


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


def shelves_v3(weekly):
    win = weekly.tail(V3_LOOKBACK)
    ph, pl = pivot_points(win, left=V3_FRACTAL, right=V3_FRACTAL)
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


def band_levels(monthly_df, win, as_of):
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
    mdf = monthly_df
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
    ph, pl = pivot_points(win, left=V3_FRACTAL, right=V3_FRACTAL)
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


def _band_states(monthly_df, win, as_of, price):
    states = {"weekly": mid_band_state(win["Close"], price, 8)}
    mdf = monthly_df
    if mdf is not None and len(mdf):
        mdf = mdf[mdf.index < as_of[:8] + "01"]
        states["monthly"] = mid_band_state(mdf["Close"], price, 4) \
            if len(mdf) else None
    else:
        states["monthly"] = None
    return states

def _analyze_weekly(weekly_df, monthly_df, price, as_of):
    df = weekly_df
    done = completed_weeks(df, as_of)
    shelf_list, win = shelves_v3(done)
    aa = ath_atl(df)
    ep = suffix_episode_v3(win)
    origin = origin_v3(win, price)
    bands = band_levels(monthly_df, win, as_of)
    states = _band_states(monthly_df, win, as_of, price)

    def band_ok(label):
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
            "win_start": win.index[0].date().isoformat(),
            "win_end": win.index[-1].date().isoformat()}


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
    ph, pl = pivot_points(win, left=V3_FRACTAL, right=V3_FRACTAL)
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


def _monthly_extension(monthly_df, price, as_of, side, aa):
    """Nearest decently strong monthly level on one side.
    Returns (chosen, skipped[(cand, reason)])."""
    mdf = monthly_df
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


# ------------------------------------------------------------- public API
_WEEKLY_CACHE = {}
_MONTHLY_CACHE = {}


def _fetch(tk, interval, cache):
    if tk not in cache:
        try:
            cache[tk] = _clean(yf.Ticker(tk).history(
                period="max", interval=interval, auto_adjust=False))
        except Exception:
            cache[tk] = None
    return cache[tk]


def _level_out(c, price):
    """JSON-safe level dict for the TA record / feed / packet."""
    if c is None:
        return None
    kind = c.get("kind") or "shelf"
    monthly = kind.endswith(" [monthly]")
    if monthly:
        kind = kind[: -len(" [monthly]")]
    shelf = c.get("shelf") or {}
    out = {
        "lo": round(float(c["lo"]), 4), "hi": round(float(c["hi"]), 4),
        "center": round(float(c["center"]), 4), "kind": kind,
        "score": (float(c.get("eff_score", c.get("score")))
                  if c.get("eff_score", c.get("score")) is not None
                  else None),
        "evidence": c.get("evidence"),
        "dist_pct": (round((float(c["center"]) / price - 1.0) * 100.0, 1)
                     if price else None),
        "touches": shelf.get("touches", c.get("touches")),
        "weeks_in": shelf.get("weeks_in", c.get("months_in")),
        "tests": c.get("tests", c.get("test_eps")),
        "last_touch": shelf.get("last_touch", c.get("last_touch")),
        "monthly": bool(monthly),
        "age_years": c.get("age_years"),
        "formed": c.get("formed"),
    }
    return out


def compute(weekly_df, monthly_df, price, as_of,
            monthly_extension=True):
    """Shelf S/R for one ticker. weekly_df/monthly_df are the full
    Yahoo series (period=max, auto_adjust=False); price/as_of are
    the edition's. Returns the record `sr` dict, or None when the
    weekly series is unusable (caller falls back to tactical)."""
    if weekly_df is None or len(weekly_df) < 12 or not price:
        return None
    r = _analyze_weekly(weekly_df, monthly_df, price, as_of)
    if monthly_extension and monthly_df is not None:
        for side in ("support", "resistance"):
            if r[side] is None:
                chosen, _skipped = _monthly_extension(
                    monthly_df, price, as_of, side, r["aa"])
                r[side] = chosen
    aa = r["aa"]
    return {
        "mode": r["mode"],
        "support": _level_out(r["support"], price),
        "resistance": _level_out(r["resistance"], price),
        "next_support": _level_out(r["next_support"], price),
        "next_resistance": _level_out(r["next_resistance"], price),
        "broken_support": _level_out(r["broken_sup"], price),
        "broken_resistance": _level_out(r["broken_res"], price),
        "ath": aa["ath"], "ath_week": aa["ath_week"],
        "ath_dist_pct": round((price / aa["ath"] - 1.0) * 100.0, 1),
        "atl": aa["atl"], "atl_week": aa["atl_week"],
        "atl_dist_pct": round((price / aa["atl"] - 1.0) * 100.0, 1)
        if aa["atl"] else None,
        "first_bar": aa["first_bar"],
    }


def fetch_levels(tk, price, as_of):
    """compute() with per-process cached Yahoo pulls (weekly max
    for ATH/ATL + shelves, monthly max for bands/extension).
    Never raises; None on unusable data."""
    try:
        return compute(_fetch(tk, "1wk", _WEEKLY_CACHE),
                       _fetch(tk, "1mo", _MONTHLY_CACHE),
                       price, as_of)
    except Exception:
        return None
