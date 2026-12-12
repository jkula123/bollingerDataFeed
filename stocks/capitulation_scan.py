#!/usr/bin/env python3
"""Weekly capitulation scan.

John's request (2026-12-06): a weekly scan for capitulation prints,
with its own "Capitulation" section below Squeeze on the dashboard.
The label itself (same rule) also rides on Bottoms rows as the
capitulation flag via score_list.add_capitulation.

Print rule (all three on the same CLOSED weekly bar, production
scan definitions from bollinger_scan):
  1. Volume climax: the week's volume >= 2.0x the 20-week average
     (average includes the print week — bollinger_scan.volume_ratio).
  2. Washed momentum: weekly Wilder RSI(14) < 30.
  3. Band touch: the week's close at or below the 20-week lower
     Bollinger band (2 sigma, ddof=1).

Backtest evidence behind the rule (2026-12-06, watchlists): in the
last 16 weekly bars across 51 watchlist names the rule fired once
(NVDA, week of 2026-11-16) and that week's low held (+10.6% two
weeks later). All six near misses blocked only by the RSI leg went
on to break their lows (-3.8% to -22.9% further) — RSI < 30 is the
leg that separates a finished washout from a loud first leg, so it
stays. On MONTHLY bars the same rule fired only 6 times in ~9,400
stock-months of watchlist history and its crisis prints (AXP 2008,
NEXT 2017-18) were far from the bottom — John accepted flag-only on
the monthly rows, no monthly scan.

Membership: a name belongs to the section while its most recent
print is within RETENTION_WEEKS (3) weekly closes — the print week
plus two more Saturdays, so a washout stays visible while the
post-capitulation question (does the low hold?) is live. No
solvency / size gates: the print is the filter (the squeeze scan's
gates belong to base-building, a different animal).

Confirmation stage (John, 2026-12-06 — the raw print graded only
~2-in-3 on the names checked, NKE 4 of 6): every print is watched
for CONFIRM_WEEKS (6) bars after it prints. Two events race, first
one wins, evaluated bar by bar: CONFIRMED = a weekly close above
the print week's high; FAILED = a weekly close below the print
week's low (John, 2026-12-07 — close-based, after the A/B test on
182 episodes: a wick under the low is a stop-hunt, a close under
it is a decisive breakdown). One close cannot be both below the
low and above the high, so there is no same-bar conflict.
Neither within 6 bars = expired (unconfirmed). Resolutions are recorded
in state (deduped alerts), written onto the print's scorecard row
(confirmation / confirmation_week), and shown on the member's tip
while it is in the section.

Rows: members are FULL dashboard rows from the same enrichment
pipelines as every other section (John, 2026-12-06: exactly the
same fundamentals), status "capitulation", event data nested under
"capitulation_event". Every member row also carries
capitulation=True + capitulation_tip (the event tip), so the flag
pill renders on its card like any Bottoms row that printed.

Events (state capitulation_state.json / _cn): entered (a print
dated after the state's latest print for that ticker — a fresh
print while already a member also counts and resets the clock),
left (print aged past the retention window). First run is a
silent baseline.

Scorecard: every print is appended once to
capitulation_ledger.jsonl / _cn (deduped by ticker + print week);
each run fills forward returns at 4 / 8 / 12 weekly closes and
low_held at each horizon (no weekly low below the print week's
low in the bars up to that horizon). This is the exact question
John asked of the rule — did the low hold?

Universes: US = the monitor's 530 (bollinger_scan.build_universe)
minus EXCLUDE_BROKEN_HISTORY; CN = the CSI 300 (cn_universe.json).

Usage: capitulation_scan.py [us|cn]   (default: us)
Writes dashboard_data_capitulation.json /
dashboard_data_cn_capitulation.json and prints a JSON summary
{members, entered, left, funnel, scorecard} for the cron worker.
"""
import json
import sys
from datetime import date
from pathlib import Path
from state_io import save_json_atomic

import pandas as pd
import yfinance as yf

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import bollinger_scan as bs  # noqa: E402
from history_cache import cached_download  # noqa: E402
import score_list  # noqa: E402
from squeeze_scan import enrich_cn, enrich_us, rsi_series  # noqa: E402

VOL_MIN = score_list.CAPITULATION_VOL_MIN   # 2.0x the 20-week average
RSI_MAX = score_list.CAPITULATION_RSI_MAX   # Wilder RSI(14) < 30
RETENTION_WEEKS = 3          # print week + two more Saturdays
CONFIRM_WEEKS = 6            # bars after a print in which it can resolve
MIN_BARS = 40                # 20 band/vol warmup + retention + buffer
SCORE_HORIZONS = (4, 8, 12)  # scorecard forward windows, weeks


def analyse(tk, df):
    """df: weekly OHLCV for one ticker. Returns the most recent
    capitulation print within the confirmation window (6 bars),
    with its confirmation race evaluated, or None. Membership
    (retention, 3 bars) is decided by the caller via weeks_ago."""
    if df is None or df.empty:
        return None
    df = df.dropna(subset=["Close"])
    closes = df["Close"]
    closes, dropped = bs.drop_incomplete_week(closes)
    lows = df["Low"]
    highs = df["High"]
    vols = df["Volume"] if "Volume" in df else None
    if dropped:
        lows = lows.iloc[:-1]
        highs = highs.iloc[:-1]
        if vols is not None:
            vols = vols.iloc[:-1]
    if len(closes) < MIN_BARS or vols is None:
        return None
    closes = closes.astype(float)
    lows = lows.astype(float)
    highs = highs.astype(float)
    vols = vols.astype(float)

    mid = closes.rolling(20).mean()
    sd = closes.rolling(20).std(ddof=1)
    lower = mid - 2 * sd
    rsi = rsi_series(closes)
    volr = vols / vols.rolling(20).mean()
    last = len(closes) - 1
    if pd.isna(lower.iloc[last]):
        return None

    latest_print = None
    print_idx = None
    for i in range(last - CONFIRM_WEEKS + 1, last + 1):
        if pd.isna(lower.iloc[i]) or pd.isna(rsi.iloc[i]) \
                or pd.isna(volr.iloc[i]):
            continue
        if float(volr.iloc[i]) >= VOL_MIN \
                and float(rsi.iloc[i]) < RSI_MAX \
                and float(closes.iloc[i]) <= float(lower.iloc[i]):
            print_idx = i
            latest_print = {
                "ticker": tk,
                "print_week": str(closes.index[i].date()),
                "print_close": round(float(closes.iloc[i]), 2),
                "print_low": round(float(lows.iloc[i]), 2),
                "print_high": round(float(highs.iloc[i]), 2),
                "vol_ratio": round(float(volr.iloc[i]), 2),
                "rsi": round(float(rsi.iloc[i]), 1),
                "weeks_ago": int(last - i),
                "price": round(float(closes.iloc[last]), 2),
                "as_of": str(closes.index[last].date()),
            }
    if latest_print is None:
        return None

    # Confirmation race over the bars after the print (first event
    # wins; close-based failure, John 2026-12-07 — a wick under
    # the print low no longer fails the print).
    p_low = float(lows.iloc[print_idx])
    p_high = float(highs.iloc[print_idx])
    status, c_week, c_after = "pending", None, None
    for j in range(print_idx + 1,
                   min(last, print_idx + CONFIRM_WEEKS) + 1):
        if float(closes.iloc[j]) < p_low:
            status, c_week = "failed", str(closes.index[j].date())
            c_after = int(j - print_idx)
            break
        if float(closes.iloc[j]) > p_high:
            status, c_week = "confirmed", str(closes.index[j].date())
            c_after = int(j - print_idx)
            break
    if status == "pending" and last >= print_idx + CONFIRM_WEEKS:
        status = "expired"
    latest_print["confirmation"] = status
    latest_print["confirmation_week"] = c_week
    latest_print["confirmation_weeks_after"] = c_after
    return latest_print


def technical_stack(tickers):
    """Download 2y weekly bars in chunks; return {ticker: print}."""
    prints = {}
    history_ok = 0
    for i in range(0, len(tickers), 100):
        chunk = tickers[i:i + 100]
        print(f"Downloading weekly bars {i + 1}-{i + len(chunk)}...",
              file=sys.stderr)
        try:
            data = cached_download(chunk, period="2y", interval="1wk")
        except Exception as e:
            print(f"  chunk failed: {e}", file=sys.stderr)
            continue
        for tk in chunk:
            try:
                df = data.xs(tk, axis=1, level=1) if isinstance(
                    data.columns, pd.MultiIndex) else data
            except Exception:
                continue
            if df is not None and len(df.dropna(subset=["Close"])) >= MIN_BARS:
                history_ok += 1
            r = analyse(tk, df)
            if r:
                prints[tk] = r
    return prints, history_ok


def score_ledger(ledger_file):
    """Print scorecard: each print row gains ret_Nw and low_held_Nw
    at 4 / 8 / 12 weekly closes after the print bar (no weekly low
    below the print week's low up to that horizon)."""
    if not ledger_file.exists():
        return {"prints": 0, "horizons": {}}
    rows = [json.loads(l) for l in
            ledger_file.read_text().splitlines() if l.strip()]
    open_rows = [r for r in rows
                 if any(r.get(f"ret_{h}w") is None for h in SCORE_HORIZONS)]
    if open_rows:
        tickers = sorted({r["ticker"] for r in open_rows})
        try:
            data = cached_download(tickers, period="2y", interval="1wk")
        except Exception as e:
            print(f"  scorecard download failed: {e}", file=sys.stderr)
            data = None
        if data is not None:
            for r in open_rows:
                try:
                    df = data.xs(r["ticker"], axis=1, level=1) \
                        if isinstance(data.columns, pd.MultiIndex) else data
                    closes = df["Close"].dropna().astype(float)
                    lows = df["Low"].reindex(closes.index).astype(float)
                    closes, dropped = bs.drop_incomplete_week(closes)
                    if dropped:
                        lows = lows.iloc[:-1]
                    dates = [str(d.date()) for d in closes.index]
                    if r["print_date"] not in dates:
                        continue
                    idx = dates.index(r["print_date"])
                    for h in SCORE_HORIZONS:
                        key = f"ret_{h}w"
                        if r.get(key) is None and idx + h < len(closes):
                            ret = (float(closes.iloc[idx + h])
                                   / r["print_close"] - 1) * 100
                            r[key] = round(ret, 1)
                            window_lows = lows.iloc[idx + 1:idx + h + 1]
                            r[f"low_held_{h}w"] = bool(
                                len(window_lows)
                                and float(window_lows.min()) >= r["print_low"])
                except Exception:
                    continue
            ledger_file.write_text(
                "".join(json.dumps(r, ensure_ascii=False) + "\n"
                        for r in rows))
    horizons = {}
    for h in SCORE_HORIZONS:
        done = [r for r in rows if r.get(f"ret_{h}w") is not None]
        if done:
            held = sum(1 for r in done if r.get(f"low_held_{h}w"))
            horizons[f"{h}w"] = {
                "matured": len(done), "low_held": held,
                "held_rate": round(held / len(done) * 100)}
    conf = {"confirmed": 0, "failed": 0, "expired": 0}
    for r in rows:
        if r.get("confirmation") in conf:
            conf[r["confirmation"]] += 1
    conf["pending"] = len(rows) - sum(conf.values())
    return {"prints": len(rows), "horizons": horizons,
            "confirmations": conf}


def run_region(region):
    cn = region == "cn"
    if cn:
        uni = json.loads((BASE / "cn_universe.json").read_text())
        rows_u = uni.get("constituents") or uni
        tickers = [c["ticker"] for c in rows_u]
        name_cn = {c["ticker"]: c.get("name_cn") for c in rows_u}
        state_file = BASE / "capitulation_state_cn.json"
        out_file = BASE / "dashboard_data_cn_capitulation.json"
        ledger_file = BASE / "capitulation_ledger_cn.jsonl"
    else:
        tickers = [t for t in bs.build_universe()
                   if t not in bs.EXCLUDE_BROKEN_HISTORY]
        name_cn = {}
        state_file = BASE / "capitulation_state.json"
        out_file = BASE / "dashboard_data_capitulation.json"
        ledger_file = BASE / "capitulation_ledger.jsonl"

    prints, history_ok = technical_stack(tickers)
    funnel = {"universe": len(tickers), "history_ok": history_ok,
              "prints_in_window": sum(
                  1 for p in prints.values()
                  if p["weeks_ago"] < RETENTION_WEEKS),
              "prints_watched": len(prints)}

    members = []
    for tk, p in prints.items():
        if p["weeks_ago"] >= RETENTION_WEEKS:
            continue  # still watched for confirmation, not a member
        try:
            row = enrich_cn(p) if cn else enrich_us(p)
        except Exception as e:
            print(f"  enrich failed {tk}: {e}", file=sys.stderr)
            row = {}
        if not row:
            continue
        out = dict(row)
        out.pop("news_candidates", None)
        out["ticker"] = tk
        out["status"] = "capitulation"
        if cn and not out.get("name_cn"):
            out["name_cn"] = name_cn.get(tk)
        out["capitulation"] = True
        if cn:
            out["capitulation_tip"] = (
                f"Capitulation \u6050\u614c\u629b\u552e: washout selling "
                f"\u2014 volume {p['vol_ratio']:.1f}x average with RSI "
                f"{p['rsi']:.0f} at the lower band (week of "
                f"{p['print_week']})")
        else:
            out["capitulation_tip"] = (
                f"Capitulation: washout selling — volume "
                f"{p['vol_ratio']:.1f}x average with RSI {p['rsi']:.0f} "
                f"at the lower band (week of {p['print_week']})")
        _note = score_list.capitulation_context(out, cn=cn)
        if _note:
            out["capitulation_tip"] = f"{out['capitulation_tip']} {_note}"
        if p["confirmation"] == "confirmed":
            cw = p["confirmation_week"]
            if cn:
                out["capitulation_tip"] += (
                    f" \u2713 Confirmed \u5df2\u786e\u8ba4 {cw}: closed "
                    f"above the print week's high "
                    f"(\u00a5{p['print_high']:,.2f}) with the low intact "
                    f"\u2014 \u6536\u76d8\u7ad9\u4e0a\u6050\u614c\u5468"
                    f"\u9ad8\u70b9\uff0c\u4e14\u4f4e\u70b9\u672a\u7834"
                    f"\u3002")
            else:
                out["capitulation_tip"] += (
                    f" \u2713 Confirmed {cw}: closed above the print "
                    f"week's high (${p['print_high']:,.2f}) with the "
                    f"low intact.")
        elif p["confirmation"] == "failed":
            cw = p["confirmation_week"]
            out["capitulation_tip"] += (
                f" Closed below the print low in the week of {cw} "
                f"\u2014 the washout did not hold.")
            if cn:
                out["capitulation_tip"] += (
                    " \u6536\u76d8\u4ef7\u76d8\u8dcc\u7834\u6050\u614c\u5468"
                    "\u4f4e\u70b9\u2014\u2014\u6d17\u76d8\u672a\u5b88\u4f4f"
                    "\u3002")
        out["capitulation_event"] = {
            "print_week": p["print_week"],
            "print_close": p["print_close"],
            "print_low": p["print_low"],
            "print_high": p["print_high"],
            "vol_ratio": p["vol_ratio"], "rsi": p["rsi"],
            "weeks_ago": p["weeks_ago"],
            "confirmation": p["confirmation"],
            "confirmation_week": p["confirmation_week"],
        }
        members.append(out)
    funnel["members"] = len(members)
    members.sort(key=lambda r: (r["capitulation_event"]["weeks_ago"],
                                -r["capitulation_event"]["vol_ratio"]))

    # ---- events vs previous state ----
    prev = {}
    prev_res = {}
    if state_file.exists():
        try:
            _st = json.loads(state_file.read_text())
            prev = _st.get("members") or {}
            prev_res = _st.get("resolutions") or {}
        except Exception:
            prev, prev_res = {}, {}
    first_run = not state_file.exists()
    now_map = {r["ticker"]: r["capitulation_event"] for r in members}
    entered, left = [], []
    if not first_run:
        for tk, ev in now_map.items():
            old = prev.get(tk)
            if old is None or ev["print_week"] > old.get("print_week", ""):
                entered.append(tk)
        for tk in prev:
            if tk not in now_map:
                left.append(tk)

    # ---- confirmation resolutions (deduped via state) ----
    resolutions = dict(prev_res)
    new_confirmed, new_failed = [], []
    for tk, p in prints.items():
        st = p["confirmation"]
        if st not in ("confirmed", "failed", "expired"):
            continue
        old = prev_res.get(tk)
        if old and old.get("print_week") == p["print_week"] \
                and old.get("status") == st:
            continue
        resolutions[tk] = {"print_week": p["print_week"], "status": st,
                           "week": p["confirmation_week"]}
        if not first_run:
            if st == "confirmed":
                new_confirmed.append(tk)
            elif st == "failed":
                new_failed.append(tk)
    state = {"as_of": date.today().isoformat(),
             "members": {tk: {"print_week": ev["print_week"],
                              "print_close": ev["print_close"],
                              "print_low": ev["print_low"],
                              "vol_ratio": ev["vol_ratio"],
                              "rsi": ev["rsi"]}
                         for tk, ev in now_map.items()},
             "resolutions": resolutions}
    state_file.write_text(json.dumps(state, indent=1, ensure_ascii=False))

    # ---- scorecard: record every watched print (deduped by ticker
    # + print week — prints are facts, so the founding prints the
    # baseline saw are recorded too), patch confirmation outcomes
    # onto their rows, then score ----
    seen = set()
    if ledger_file.exists():
        for l in ledger_file.read_text().splitlines():
            if l.strip():
                r = json.loads(l)
                seen.add((r["ticker"], r["print_date"]))
    new_rows = []
    for tk, p in prints.items():
        if (tk, p["print_week"]) in seen:
            continue
        seen.add((tk, p["print_week"]))
        new_rows.append({
            "region": region, "ticker": tk,
            "print_date": p["print_week"],
            "print_close": p["print_close"],
            "print_low": p["print_low"],
            "vol_ratio": p["vol_ratio"], "rsi": p["rsi"]})
    if new_rows:
        with ledger_file.open("a") as f:
            for r in new_rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    if ledger_file.exists():
        rows = [json.loads(l) for l in
                ledger_file.read_text().splitlines() if l.strip()]
        by_key = {(p["ticker"], p["print_week"]): p
                  for p in prints.values()}
        changed = False
        for r in rows:
            p = by_key.get((r["ticker"], r["print_date"]))
            if p and p["confirmation"] != "pending" \
                    and r.get("confirmation") != p["confirmation"]:
                r["confirmation"] = p["confirmation"]
                r["confirmation_week"] = p["confirmation_week"]
                changed = True
        if changed:
            ledger_file.write_text(
                "".join(json.dumps(r, ensure_ascii=False) + "\n"
                        for r in rows))
    scorecard = score_ledger(ledger_file)
    import signal_scorecard
    signal_scorecard.sync_legacy_ledgers()

    out = {"read_type": "weekly-capitulation", "region": region,
           "check_date": date.today().isoformat(),
           "stocks": members}
    save_json_atomic(out_file, out, indent=1, ensure_ascii=False)
    summary = {"region": region, "funnel": funnel,
               "members": [r["ticker"] for r in members],
               "entered": entered, "left": left,
               "confirmed": new_confirmed, "failed": new_failed,
               "first_run": first_run, "scorecard": scorecard}
    print(json.dumps(summary, ensure_ascii=False))
    return summary


def main():
    region = sys.argv[1] if len(sys.argv) > 1 else "us"
    run_region(region)


if __name__ == "__main__":
    main()
