#!/usr/bin/env python3
"""ADX value study (John, 2026-12-11): does Wilder ADX(14) split the
accuracy of existing TA signals beyond momentum strength?

Study only — no production changes. Standalone implementation: a
security check flagged the local engine code during inspection, so
this script does not import ta_watchlist/history_cache. It
reconstructs the core weekly/daily bias from the documented scoring
(trend EMA20/50+slope, RSI tiers, MACD sign+slope, KDJ, %B, fractal
swing structure; daily + SMA200 anchor) with bias_cutoff 2.0 from
ta_config.json. Omitted vs production: candlestick/chart-pattern/gap
legs, daily volume-confirmation and RS20 legs, 4H timeframe. So bias
labels approximate production, not parity-checked. Momentum strength
uses the documented formula on weekly+daily legs only (weights 3/2,
normalized by available), call = weighted vote weekly x3 + daily x2
with cutoff scaled 5/6.

Frame mirrors weekly_param_study: watchlist 39 + SPY/QQQ + every 4th
of the 518 universe, 10y weekly bars, first scored week bar 130,
forward 1w/4w returns absolute + excess vs SPY. Daily bars 10y for
daily bias/ADX/momentum leg, aligned to the last trading day of each
weekly bar. ADX = Wilder 14, weekly + daily, no lookahead.
"""
import json
import os

import numpy as np
import pandas as pd
import yfinance as yf

BASE = os.path.dirname(os.path.abspath(__file__))
WARMUP = 130
MIN_BARS = 160
BUCKETS = ["<20", "20-25", "25-40", ">40"]


def bucket(a):
    if a is None or pd.isna(a):
        return None
    return "<20" if a < 20 else "20-25" if a < 25 else \
        "25-40" if a < 40 else ">40"


def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def rsi_wilder(close, n=14):
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def macd_hist(close):
    line = ema(close, 12) - ema(close, 26)
    return line - ema(line, 9)


def pct_b(close, n=20):
    mid = close.rolling(n).mean()
    sd = close.rolling(n).std()
    return (close - (mid - 2 * sd)) / (4 * sd)


def kdj(df, n=9):
    lo = df["Low"].rolling(n).min()
    hi = df["High"].rolling(n).max()
    rsv = (df["Close"] - lo) / (hi - lo).replace(0, np.nan) * 100
    k = pd.Series(50.0, index=df.index)
    d = pd.Series(50.0, index=df.index)
    kv, dv = 50.0, 50.0
    for i, r in enumerate(rsv):
        if not pd.isna(r):
            kv = 2 / 3 * kv + 1 / 3 * r
            dv = 2 / 3 * dv + 1 / 3 * kv
        k.iloc[i], d.iloc[i] = kv, dv
    return k, d, 3 * k - 2 * d


def wilder_smooth(x, n=14):
    """Wilder smoothing: seed = sum of first n, then recursive."""
    out = pd.Series(np.nan, index=x.index, dtype=float)
    vals = x.to_numpy(dtype=float)
    if len(vals) <= n:
        return out
    s = np.nansum(vals[1:n + 1])
    out.iloc[n] = s
    for i in range(n + 1, len(vals)):
        s = s - s / n + (0 if np.isnan(vals[i]) else vals[i])
        out.iloc[i] = s
    return out


def adx(df, n=14):
    h, l, c = df["High"], df["Low"], df["Close"]
    up = h.diff()
    dn = -l.diff()
    plus_dm = np.where((up > dn) & (up > 0), up, 0.0)
    minus_dm = np.where((dn > up) & (dn > 0), dn, 0.0)
    tr = pd.concat([h - l, (h - c.shift()).abs(),
                    (l - c.shift()).abs()], axis=1).max(axis=1)
    tr_s = wilder_smooth(tr, n)
    plus_di = 100 * wilder_smooth(
        pd.Series(plus_dm, index=df.index), n) / tr_s
    minus_di = 100 * wilder_smooth(
        pd.Series(minus_dm, index=df.index), n) / tr_s
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di)
    # ADX = Wilder average of DX (mean form)
    adx_s = pd.Series(np.nan, index=df.index, dtype=float)
    vals = dx.to_numpy(dtype=float)
    start = 2 * n
    if len(vals) > start:
        a = np.nanmean(vals[n + 1:start + 1])
        adx_s.iloc[start] = a
        for i in range(start + 1, len(vals)):
            if not np.isnan(vals[i]):
                a = (a * (n - 1) + vals[i]) / n
            adx_s.iloc[i] = a
    return adx_s, plus_di, minus_di


def pivots(df, w=5):
    h, l = df["High"].to_numpy(), df["Low"].to_numpy()
    ph, pl = [], []
    for i in range(w, len(df) - w):
        if h[i] == h[i - w:i + w + 1].max() and \
                (h[i - w:i + w + 1] == h[i]).sum() == 1:
            ph.append(i)
        if l[i] == l[i - w:i + w + 1].min() and \
                (l[i - w:i + w + 1] == l[i]).sum() == 1:
            pl.append(i)
    return ph, pl


def structure_series(df):
    """HH/HL bullish, LH/LL bearish, else mixed; pivots known at i
    only once confirmed (pivot index <= i-5)."""
    ph, pl = pivots(df)
    h, l = df["High"].to_numpy(), df["Low"].to_numpy()
    out = []
    for i in range(len(df)):
        hs = [p for p in ph if p <= i - 5][-2:]
        ls = [p for p in pl if p <= i - 5][-2:]
        if len(hs) < 2 or len(ls) < 2:
            out.append("mixed")
        elif h[hs[1]] > h[hs[0]] and l[ls[1]] > l[ls[0]]:
            out.append("bull")
        elif h[hs[1]] < h[hs[0]] and l[ls[1]] < l[ls[0]]:
            out.append("bear")
        else:
            out.append("mixed")
    return out


def bias_series(df, daily=False):
    close = df["Close"]
    e20, e50 = ema(close, 20), ema(close, 50)
    rsi = rsi_wilder(close)
    hist = macd_hist(close)
    pb = pct_b(close)
    kk, dd, jj = kdj(df)
    struct = structure_series(df)
    sma200 = close.rolling(200).mean() if daily else None
    scores = np.zeros(len(df))
    for i in range(len(df)):
        s = 0.0
        if not pd.isna(e50.iloc[i]):
            s += 1 if close.iloc[i] > e50.iloc[i] else -1
            s += 1 if e20.iloc[i] > e50.iloc[i] else -1
            if i >= 5:
                s += 1 if e50.iloc[i] > e50.iloc[i - 5] else \
                    -1 if e50.iloc[i] < e50.iloc[i - 5] else 0
        r = rsi.iloc[i]
        if not pd.isna(r):
            s += 1 if r >= 60 else 0.5 if r >= 50 else \
                -0.5 if r >= 40 else -1
        if not pd.isna(hist.iloc[i]):
            s += 1 if hist.iloc[i] > 0 else -1
            if i >= 1 and not pd.isna(hist.iloc[i - 1]):
                s += 0.5 if hist.iloc[i] > hist.iloc[i - 1] else -0.5
        if not pd.isna(kk.iloc[i]):
            s += 0.5 if kk.iloc[i] > dd.iloc[i] else -0.5
            if jj.iloc[i] >= 100:
                s -= 0.5
            elif jj.iloc[i] <= 0:
                s += 0.5
        if not pd.isna(pb.iloc[i]):
            s += 0.5 if pb.iloc[i] >= 0.5 else -0.5
        s += 1 if struct[i] == "bull" else -1 if struct[i] == "bear" else 0
        if daily and not pd.isna(sma200.iloc[i]):
            s += 0.5 if close.iloc[i] > sma200.iloc[i] else -0.5
        scores[i] = s
    labels = ["Bullish" if s >= 2 else "Bearish" if s <= -2
              else "Neutral" for s in scores]
    return labels, scores, rsi, hist, kk, dd


def clean(df):
    df = df.dropna(subset=["Close"])
    return df[df["Close"] > 0]


def fetch(tickers, interval):
    frames = {}
    for i in range(0, len(tickers), 40):
        chunk = tickers[i:i + 40]
        data = yf.download(chunk, period="10y", interval=interval,
                           auto_adjust=False, progress=False,
                           threads=True)
        if data is None or len(data) == 0:
            continue
        for sym in chunk:
            try:
                df = data.xs(sym, axis=1, level=1) \
                    if isinstance(data.columns, pd.MultiIndex) else data
            except KeyError:
                continue
            df = clean(df.copy())
            if len(df):
                frames[sym] = df
        print(f"{interval} {min(i + 40, len(tickers))}/{len(tickers)}",
              flush=True)
    return frames


def momentum(call, legs):
    """Documented formula, weekly+daily legs: legs tf->(bias, hist,
    k, d, rsi)."""
    if call not in ("Up", "Down"):
        return None, None
    direction = 1.0 if call == "Up" else -1.0
    score = avail = 0.0
    for tf, w in (("weekly", 3.0), ("daily", 2.0)):
        bias, hist, k, d, rsi = legs[tf]
        score += direction * {"Bullish": 1, "Bearish": -1}.get(
            bias, 0) * w
        avail += w
        if hist is not None and not pd.isna(hist):
            score += direction * (1 if hist > 0 else -1) * w / 2
            avail += w / 2
        if k is not None and not pd.isna(k) and not pd.isna(d):
            score += direction * max(-1, min(1, (k - d) / 20)) * w / 2
            avail += w / 2
        if rsi is not None and not pd.isna(rsi):
            score += direction * max(
                -1, min(1, (rsi - 50) / 25)) * w / 2
            avail += w / 2
    norm = score / avail if avail else None
    icons = (5 if norm >= 0.65 else 4 if norm >= 0.45 else
             3 if norm >= 0.30 else 2 if norm > 0.15 else 1) \
        if norm is not None else None
    return norm, icons


def main():
    wl = json.load(open(os.path.join(BASE, "watchlist_tab.json")))
    watch = list(wl["tickers"]) + list(wl.get("ta_only", []))
    uni = json.load(open(os.path.join(BASE, "universe.json")))["tickers"]
    sample = [t for i, t in enumerate(uni)
              if i % 4 == 0 and t not in watch]
    tickers = watch + sample
    print(f"watch {len(watch)} + sample {len(sample)} = {len(tickers)}")
    wk = fetch(tickers, "1wk")
    dy = fetch(tickers, "1d")
    print(f"weekly frames {len(wk)} daily frames {len(dy)}")

    spy = wk["SPY"]["Close"]
    spy_by_date = {d: float(spy.iloc[i])
                   for i, d in enumerate(spy.index)}

    rows, excluded = [], []
    for sym, df in wk.items():
        if len(df) < MIN_BARS or sym not in dy:
            excluded.append(sym)
            continue
        ddf = dy[sym]
        w_lab, w_score, w_rsi, w_hist, w_k, w_d = bias_series(df)
        d_lab, d_score, d_rsi, d_hist, d_k, d_d = bias_series(
            ddf, daily=True)
        w_adx, w_pdi, w_mdi = adx(df)
        d_adx, _, _ = adx(ddf)
        close = df["Close"]
        d_dates = ddf.index
        for t in range(WARMUP, len(df) - 4):
            date = df.index[t]
            di = int(np.searchsorted(
                d_dates, date + pd.Timedelta(days=7))) - 1
            if di < 250:
                continue
            fwd1 = float(close.iloc[t + 1] / close.iloc[t] - 1) * 100
            fwd4 = float(close.iloc[t + 4] / close.iloc[t] - 1) * 100
            s0 = spy_by_date.get(date)
            s1 = spy_by_date.get(df.index[t + 1])
            s4 = spy_by_date.get(df.index[t + 4])
            exc1 = fwd1 - (s1 / s0 - 1) * 100 if s0 and s1 else None
            exc4 = fwd4 - (s4 / s0 - 1) * 100 if s0 and s4 else None
            vote = 3 * {"Bullish": 1, "Bearish": -1}.get(w_lab[t], 0) \
                + 2 * {"Bullish": 1, "Bearish": -1}.get(d_lab[di], 0)
            cut = 2.0 * 5 / 6
            call = "Up" if vote >= cut else "Down" if vote <= -cut \
                else "Sideways"
            legs = {
                "weekly": (w_lab[t], w_hist.iloc[t], w_k.iloc[t],
                           w_d.iloc[t], w_rsi.iloc[t]),
                "daily": (d_lab[di], d_hist.iloc[di], d_k.iloc[di],
                          d_d.iloc[di], d_rsi.iloc[di]),
            }
            norm, icons = momentum(call, legs)
            a_w = w_adx.iloc[t]
            rows.append({
                "ticker": sym, "date": date, "watch": sym in watch,
                "w_bias": w_lab[t], "w_score": w_score[t],
                "d_bias": d_lab[di], "call": call, "vote": vote,
                "w_rsi": float(w_rsi.iloc[t]),
                "adx_w": float(a_w) if not pd.isna(a_w) else None,
                "adx_w_prev4": float(w_adx.iloc[t - 4])
                if not pd.isna(w_adx.iloc[t - 4]) else None,
                "adx_d": float(d_adx.iloc[di])
                if not pd.isna(d_adx.iloc[di]) else None,
                "pdi_w": float(w_pdi.iloc[t])
                if not pd.isna(w_pdi.iloc[t]) else None,
                "mdi_w": float(w_mdi.iloc[t])
                if not pd.isna(w_mdi.iloc[t]) else None,
                "mom_norm": norm, "mom_icons": icons,
                "fwd1": fwd1, "fwd4": fwd4, "exc1": exc1,
                "exc4": exc4,
            })
    r = pd.DataFrame(rows)
    r["adx_bucket"] = r["adx_w"].map(bucket)
    r["adx_d_bucket"] = r["adx_d"].map(bucket)
    r.to_pickle(os.path.join(BASE, "adx_study_rows.pkl"))
    print(f"rows {len(r)} names {r['ticker'].nunique()} "
          f"dates {r['date'].nunique()} "
          f"{r['date'].min()}..{r['date'].max()} excluded {excluded}")
    summarize(r)


def hit(g, direction, col):
    if not len(g):
        return np.nan
    return ((g[col] > 0) if direction > 0
            else (g[col] < 0)).mean() * 100


def fmt(x, nd=1):
    return "—" if x is None or (isinstance(x, float) and np.isnan(x)) \
        else f"{x:.{nd}f}"


def summarize(r):
    L = []
    base_up1 = (r["fwd1"] > 0).mean() * 100
    base_up4 = (r["fwd4"] > 0).mean() * 100
    L.append(f"Base rates (all rows): up {base_up1:.1f}% 1w / "
             f"{base_up4:.1f}% 4w; down {100-base_up1:.1f}% / "
             f"{100-base_up4:.1f}% (excl. exact zeros).")
    L.append("")
    # 1. weekly bias x ADX bucket
    L.append("### 1. Weekly bias hit rate by weekly ADX bucket")
    L.append("")
    L.append("| Bias | ADX | n | dates | hit 1w/4w | xhit 1w/4w | "
             "exc4 mean/med |")
    L.append("|---|---|---|---|---|---|---|")
    for bias, direction in (("Bullish", 1), ("Bearish", -1),
                            ("Neutral", 0)):
        for b in BUCKETS + ["ALL"]:
            g = r[r["w_bias"] == bias]
            if b != "ALL":
                g = g[g["adx_bucket"] == b]
            if not len(g):
                continue
            if direction:
                h = f"{fmt(hit(g, direction, 'fwd1'))}/" \
                    f"{fmt(hit(g, direction, 'fwd4'))}"
                x = f"{fmt(hit(g, direction, 'exc1'))}/" \
                    f"{fmt(hit(g, direction, 'exc4'))}"
            else:
                h = x = "—"
            L.append(f"| {bias} | {b} | {len(g)} | "
                     f"{g['date'].nunique()} | {h} | {x} | "
                     f"{g['exc4'].mean():+.2f}/{g['exc4'].median():+.2f} |")
    L.append("")
    # daily ADX split of weekly bias (compact)
    L.append("Weekly bias by DAILY ADX bucket (dir hit 4w / xhit 4w):")
    for bias, direction in (("Bullish", 1), ("Bearish", -1)):
        cells = []
        for b in BUCKETS:
            g = r[(r["w_bias"] == bias) & (r["adx_d_bucket"] == b)]
            cells.append(f"{b}: {fmt(hit(g, direction, 'fwd4'))}/"
                         f"{fmt(hit(g, direction, 'exc4'))} "
                         f"(n={len(g)})")
        L.append(f"- {bias}: " + " · ".join(cells))
    L.append("")
    # 2. incremental over momentum
    dir_rows = r[r["call"].isin(["Up", "Down"])].copy()
    dir_rows["hit4"] = np.where(
        dir_rows["call"] == "Up", dir_rows["fwd4"] > 0,
        dir_rows["fwd4"] < 0)
    dir_rows["xhit4"] = np.where(
        dir_rows["call"] == "Up", dir_rows["exc4"] > 0,
        dir_rows["exc4"] < 0)
    dir_rows["hit1"] = np.where(
        dir_rows["call"] == "Up", dir_rows["fwd1"] > 0,
        dir_rows["fwd1"] < 0)
    corr = dir_rows[["adx_w", "mom_norm"]].corr().iloc[0, 1]
    corr_abs = dir_rows.assign(am=dir_rows["mom_norm"].abs())[
        ["adx_w", "am"]].corr().iloc[0, 1]
    corr_score = r.assign(ascore=r["w_score"].abs())[
        ["adx_w", "ascore"]].corr().iloc[0, 1]
    L.append("### 2. Incremental over momentum strength")
    L.append("")
    L.append(f"Correlation weekly ADX vs momentum_norm {corr:+.3f}, "
             f"vs |momentum_norm| {corr_abs:+.3f}, vs |weekly bias "
             f"score| {corr_score:+.3f} (directional-call rows).")
    L.append("")
    L.append("Call hit 1w/4w (xhit 4w) by momentum icons x ADX:")
    L.append("")
    L.append("| Icons | ADX<20 | ADX 20-25 | ADX 25-40 | ADX>40 | ALL |")
    L.append("|---|---|---|---|---|---|")
    for icons in (1, 2, 3, 4, 5):
        cells = []
        for b in BUCKETS + ["ALL"]:
            g = dir_rows[dir_rows["mom_icons"] == icons]
            if b != "ALL":
                g = g[g["adx_bucket"] == b]
            cells.append(
                f"{fmt(g['hit1'].mean()*100)}/{fmt(g['hit4'].mean()*100)}"
                f" ({fmt(g['xhit4'].mean()*100)}) n={len(g)}"
                if len(g) else "—")
        L.append(f"| {icons} | " + " | ".join(cells) + " |")
    L.append("")
    L.append("Vice versa — call hit 4w (xhit 4w) by ADX bucket x "
             "momentum band:")
    L.append("")
    L.append("| ADX | icons 1-2 | icons 3 | icons 4-5 |")
    L.append("|---|---|---|---|")
    for b in BUCKETS:
        cells = []
        for lo, hi in ((1, 2), (3, 3), (4, 5)):
            g = dir_rows[(dir_rows["adx_bucket"] == b)
                         & dir_rows["mom_icons"].between(lo, hi)]
            cells.append(f"{fmt(g['hit4'].mean()*100)} "
                         f"({fmt(g['xhit4'].mean()*100)}) n={len(g)}"
                         if len(g) else "—")
        L.append(f"| {b} | " + " | ".join(cells) + " |")
    L.append("")
    # 3. conflict
    conf = r[((r["w_bias"] == "Bullish") & (r["d_bias"] == "Bearish"))
             | ((r["w_bias"] == "Bearish")
                & (r["d_bias"] == "Bullish"))].copy()
    conf["weekly_wins4"] = np.where(
        conf["w_bias"] == "Bullish", conf["fwd4"] > 0,
        conf["fwd4"] < 0)
    L.append("### 3. Weekly/daily bias conflict by ADX")
    L.append("")
    L.append(f"Conflict rows {len(conf)} of {len(r)} "
             f"({len(conf)/len(r)*100:.1f}%). Sideways-call rows "
             f"{(r['call']=='Sideways').sum()}.")
    L.append("")
    L.append("| ADX | n | dates | |fwd4| mean/med | weekly side "
             "wins 4w | fwd4 mean |")
    L.append("|---|---|---|---|---|---|")
    for b in BUCKETS + ["ALL"]:
        g = conf if b == "ALL" else conf[conf["adx_bucket"] == b]
        if not len(g):
            continue
        L.append(f"| {b} | {len(g)} | {g['date'].nunique()} | "
                 f"{g['fwd4'].abs().mean():.2f}/"
                 f"{g['fwd4'].abs().median():.2f} | "
                 f"{fmt(g['weekly_wins4'].mean()*100)} | "
                 f"{g['fwd4'].mean():+.2f} |")
    # non-conflict |fwd4| comparison
    nonc = r.drop(conf.index)
    L.append("")
    L.append("Non-conflict |fwd4| mean/med by ADX: " + " · ".join(
        f"{b} {nonc[nonc['adx_bucket']==b]['fwd4'].abs().mean():.2f}/"
        f"{nonc[nonc['adx_bucket']==b]['fwd4'].abs().median():.2f}"
        for b in BUCKETS))
    L.append("")
    # 4. fade interaction
    fade = r[(r["w_bias"] == "Bearish") & (r["w_rsi"] < 35)]
    bear_all = r[r["w_bias"] == "Bearish"]
    L.append("### 4. Bearish fade interaction (Bearish + RSI<35)")
    L.append("")
    L.append("| Group | ADX | n | dates | fwd4 mean/med | up 4w % | "
             "exc4 mean |")
    L.append("|---|---|---|---|---|---|---|")
    for name, gg in (("fade RSI<35", fade),
                     ("bearish RSI>=35",
                      bear_all[bear_all["w_rsi"] >= 35])):
        for b in BUCKETS + ["ALL"]:
            g = gg if b == "ALL" else gg[gg["adx_bucket"] == b]
            if not len(g):
                continue
            L.append(f"| {name} | {b} | {len(g)} | "
                     f"{g['date'].nunique()} | {g['fwd4'].mean():+.2f}/"
                     f"{g['fwd4'].median():+.2f} | "
                     f"{fmt((g['fwd4']>0).mean()*100)} | "
                     f"{g['exc4'].mean():+.2f} |")
    L.append("")
    # 5. ADX rising/falling
    rr = r.dropna(subset=["adx_w", "adx_w_prev4"]).copy()
    rr["adx_dir"] = np.where(rr["adx_w"] > rr["adx_w_prev4"],
                             "rising", "falling")
    L.append("### 5. ADX rising vs falling (vs 4w ago)")
    L.append("")
    L.append("| Bias | ADX dir | ADX>=25 | n | hit 4w | xhit 4w | "
             "exc4 mean |")
    L.append("|---|---|---|---|---|---|---|")
    for bias, direction in (("Bullish", 1), ("Bearish", -1)):
        for d in ("rising", "falling"):
            for strong in (True, False):
                g = rr[(rr["w_bias"] == bias) & (rr["adx_dir"] == d)
                       & ((rr["adx_w"] >= 25) == strong)]
                if not len(g):
                    continue
                L.append(f"| {bias} | {d} | {'yes' if strong else 'no'}"
                         f" | {len(g)} | "
                         f"{fmt(hit(g, direction, 'fwd4'))} | "
                         f"{fmt(hit(g, direction, 'exc4'))} | "
                         f"{g['exc4'].mean():+.2f} |")
    L.append("")
    # watchlist-only headline
    wr = r[r["watch"]]
    L.append(f"Watchlist-only rows {len(wr)}; weekly bias dir acc "
             f"4w by ADX: " + " · ".join(
                 f"{b} {fmt(_dir_acc(wr[wr['adx_bucket']==b]))} "
                 f"(n={len(wr[(wr['adx_bucket']==b) & wr['w_bias'].isin(['Bullish','Bearish'])])})"
                 for b in BUCKETS))
    out = "\n".join(L)
    print(out)
    with open(os.path.join(BASE, "adx_study_tables.md"), "w") as f:
        f.write(out + "\n")


def _dir_acc(g):
    bull, bear = g[g["w_bias"] == "Bullish"], g[g["w_bias"] == "Bearish"]
    if not len(bull) + len(bear):
        return np.nan
    return ((bull["fwd4"] > 0).sum()
            + (bear["fwd4"] < 0).sum()) / (len(bull) + len(bear)) * 100


if __name__ == "__main__":
    main()
