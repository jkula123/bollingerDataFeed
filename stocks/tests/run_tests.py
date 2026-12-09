#!/usr/bin/env python3
"""Regression tests for the stock monitor (audit item 5, 2026-12-09).

Run:  ~/workspace/.venv-stocks/bin/python ~/workspace/stocks/tests/run_tests.py
No network: fixtures + synthetic rows + mocked pulls only.
Each test encodes current behavior for a bug class that actually
shipped once (NVDA buy+sell area, options bad pull, confirm_note
KeyError, ZH tip drift, weekend download waste).
"""
import copy
import json
import os
import subprocess
import sys
import tempfile
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
STOCKS = os.path.dirname(HERE)
sys.path.insert(0, STOCKS)
FIX = os.path.join(HERE, "fixtures")

PASS, FAIL = [], []


def test(fn):
    try:
        fn()
        PASS.append(fn.__name__)
    except Exception as e:
        FAIL.append((fn.__name__, repr(e)))
    return fn


# ---------------------------------------------------------------- areas
def _area_record(**over):
    r = {
        "status": "ok", "price": 129.86, "turnaround": None,
        "sr_near": {"support": True, "resistance": False},
        "sell_zone": {"low": 131.26, "high": 141.74},
        "hl": {"j_extreme": {"weekly": "os", "daily": "os"},
               "rsi_extreme": {"weekly": None, "daily": None},
               "macd_flip": {"daily": True}, "in_sell_zone": False,
               "fvg": {"weekly": {}, "daily": {}}},
        "timeframes": {
            "weekly": {"kdj_j": 0.0, "rsi": 32.0, "macd_hist": -1.0},
            "daily": {"kdj_j": -1.0, "rsi": 31.0, "macd_hist": -0.5}},
    }
    r.update(over)
    return r


@test
def test_nvda_buy_only_no_sell():
    """NVDA 2026-12-08: near support, KDJ oversold, 1.1% below zone
    low, daily MACD flipped down -> buy area only (flip suppressed)."""
    import ta_watchlist as tw
    res = {"NVDA": _area_record()}
    buy, sell = tw.build_areas(res, {}, [])
    assert [b["ticker"] for b in buy] == ["NVDA"], buy
    assert sell == [], sell
    assert res["NVDA"]["area"]["buy"] and not res["NVDA"]["area"]["sell"]


@test
def test_macd_flip_sell_when_not_oversold():
    """Same shape but not oversold: MACD flip still makes a sell area."""
    import ta_watchlist as tw
    r = _area_record()
    r["hl"]["j_extreme"] = {"weekly": None, "daily": None}
    r["sr_near"] = {"support": False, "resistance": False}
    res = {"TEST": r}
    buy, sell = tw.build_areas(res, {}, [])
    assert buy == [] and [s["ticker"] for s in sell] == ["TEST"], (buy, sell)


@test
def test_stretched_kdj_sell():
    """META-shaped: at resistance, daily KDJ J 96 -> sell area."""
    import ta_watchlist as tw
    r = _area_record(price=660.62)
    r["sr_near"] = {"support": False, "resistance": True}
    r["sell_zone"] = {"low": 686.08, "high": 713.95}
    r["hl"]["j_extreme"] = {"weekly": None, "daily": None}
    r["hl"]["macd_flip"] = {"daily": False}
    r["timeframes"]["daily"]["kdj_j"] = 96.0
    res = {"META": r}
    buy, sell = tw.build_areas(res, {}, [])
    assert [s["ticker"] for s in sell] == ["META"], sell
    assert "KDJ stretched" in sell[0]["reasons"][0]


# ------------------------------------------------------- options guard
def _options_env(prior_totals, pull):
    """Point ta_watchlist's options cache at a temp file with priors."""
    import ta_watchlist as tw
    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, "options_cache.json")
    cache = {}
    for i, total in enumerate(prior_totals):
        cache[f"TEST|2026-12-0{i + 1}"] = {
            "total_oi": total, "window_days": 30,
            "calls": [[110.0, 5000]], "puts": [[90.0, 6000]],
            "max_pain": 100.0, "expiries": ["2026-12-18"], "detail": {}}
    json.dump(cache, open(path, "w"))
    tw.OPTIONS_CACHE = path
    tw._OPTIONS_CACHE_FILE = None
    tw._pull_options = pull
    return tw


_GOOD_PULL = {"total_oi": 100000, "window_days": 30,
              "calls": [[110.0, 5000], [120.0, 3000]],
              "puts": [[90.0, 6000], [80.0, 2000]],
              "max_pain": 100.0, "expiries": ["2026-12-18"], "detail": {}}
_BAD_PULL = {"total_oi": 800, "window_days": 30,
             "calls": [[2280.0, 400]], "puts": [[17.0, 300]],
             "max_pain": 70.0, "expiries": ["2026-12-18"], "detail": {}}


@test
def test_options_collapsed_pull_suppressed():
    """NVDA 2026-12-08: total OI collapse vs median prior -> None,
    even though yesterday's cached pull was itself collapsed."""
    tw = _options_env([4800000, 5643709, 82623], lambda tk: dict(_BAD_PULL))
    assert tw.fetch_options_levels("TEST", 100.0, 90.0, 110.0, 105.0) is None


@test
def test_options_normal_pull_walls():
    tw = _options_env([90000, 100000, 110000], lambda tk: dict(_GOOD_PULL))
    out = tw.fetch_options_levels("TEST", 100.0, 90.0, 110.0, 105.0)
    assert out["put_wall"]["strike"] == 90.0, out
    assert out["call_wall"]["strike"] == 110.0, out


@test
def test_options_retry_recovers():
    pulls = iter([dict(_BAD_PULL), dict(_GOOD_PULL)])
    tw = _options_env([100000, 100000], lambda tk: next(pulls))
    out = tw.fetch_options_levels("TEST", 100.0, 90.0, 110.0, 105.0)
    assert out and out["put_wall"]["strike"] == 90.0, out


# ------------------------------------------------------------ score/value
def _score_row(ticker, **over):
    r = {"ticker": ticker, "sector": "Technology", "margin_trend": 2.0,
         "rule40_fcf": 60.0, "revenue_growth": 30.0, "net_cash": 1e9,
         "debt": 1e8, "cash": 2e9, "buyback": True}
    r.update(over)
    return r


@test
def test_score_strong_company():
    import score_list
    out = score_list.score_row(_score_row("ZZTEST1"))
    assert out["score"] >= 7, out
    assert out["score_tier"] in ("Solid", "Strongest"), out


@test
def test_score_financial_hollow():
    """SOFI-shaped: Financial Services -> most dots hollow, low score,
    growth dot still counts."""
    import score_list
    out = score_list.score_row(_score_row(
        "ZZTEST2", sector="Financial Services", revenue_growth=43.9,
        buyback=False))
    assert out["score"] <= 3, out
    assert out["health_dots"][4] == "g", out["health_dots"]


@test
def test_value_verdict_cheap_and_fair():
    import score_list
    # NVDA-shaped: cheap vs own history + high FCF yield -> cheap.
    rows = [{"ticker": "ZZTEST3", "pe": 20.0, "forward_pe": 18.0,
             "pe_vs_own_pct": -50.0, "fcf_yield": 6.0,
             "fv_growth": 30.0, "sector": "Technology"}]
    score_list.add_value_verdict(rows)
    assert rows[0]["value_verdict"] == "cheap", rows[0]
    # ZETA-shaped: trough trailing P/E, fwd 25.7 -> fair, not expensive.
    rows = [{"ticker": "ZZTEST4", "pe": 222.0, "forward_pe": 25.7,
             "pe_vs_own_pct": 0.0, "fcf_yield": 1.0,
             "revenue_growth": 20.0, "sector": "Technology"}]
    score_list.add_value_verdict(rows)
    assert rows[0]["value_verdict"] == "fair", rows[0]


# ---------------------------------------------------------------- CN ZH
@test
def test_cn_zh_score_tip():
    import cn_scan
    r = {"ticker": "601600.SS", "score": 3, "score_raw": 2.0,
         "score_tier": "Weak",
         "score_tip": "601600.SS scores 3/10 — Weak (company quality).\n"
                      "Health dots: ROIC 28.2%",
         "health_vals": {"roic": 28.2, "r40": 15.0, "rev_growth": 1.7},
         "trap_flag": True, "trap_tip": "missed earnings last quarter"}
    cn_scan.add_score_tip_zh([r])
    tip = r["score_tip"]
    assert "601600.SS 评分 3/10" in tip, tip
    assert "健康 —" in tip, tip
    zh_block = tip.split("601600.SS 评分", 1)[1]
    assert "missed earnings" not in zh_block, zh_block
    # idempotent: second call does not double the block
    cn_scan.add_score_tip_zh([r])
    assert r["score_tip"].count("601600.SS 评分") == 1, r["score_tip"]


# -------------------------------------------------------- message builders
def _run_builder(script, fixture_latest, fixture_wl, extra_args=()):
    """Run a builder against fixtures by rewriting its hardcoded paths
    in a temp copy (builders read /home/hatch/... constants)."""
    src = open(os.path.join(STOCKS, script)).read()
    tmp = tempfile.mkdtemp()
    out_md = os.path.join(tmp, "out.md")
    src = src.replace("/home/hatch/workspace/stocks/ta_latest.json",
                      os.path.join(FIX, fixture_latest))
    src = src.replace("/home/hatch/workspace/stocks/ta_latest_cn.json",
                      os.path.join(FIX, fixture_latest))
    src = src.replace("/home/hatch/workspace/stocks/watchlist_tab.json",
                      os.path.join(FIX, fixture_wl))
    src = src.replace("/home/hatch/workspace/stocks/watchlist_cn.json",
                      os.path.join(FIX, fixture_wl))
    src = src.replace("/home/hatch/workspace/stocks/ta_message_2026-11-30.md",
                      out_md)
    src = src.replace('"/home/hatch/workspace/stocks/"', f'"{tmp}/"')
    path = os.path.join(tmp, script)
    open(path, "w").write(src)
    env = dict(os.environ, PYTHONPATH=STOCKS)
    p = subprocess.run([sys.executable, path, *extra_args],
                       capture_output=True, text=True, env=env, cwd=STOCKS)
    assert p.returncode == 0, (script, p.stderr[-2000:])
    return p.stdout


@test
def test_build_ta_message_us():
    out = _run_builder("build_ta_message.py", "ta_latest.json",
                       "watchlist_tab.json")
    assert "Watchlist TA" in out and "NVDA" in out, out[:500]
    # Trader flags carry the VIX context suffix (spec §22; fixture
    # flags META/NEXT/PLTR/VZ at VIX 21.8 elevated).
    assert "· VIX 21.8 elevated" in out, out[:2000]


@test
def test_build_ta_message_cn():
    out = _run_builder("build_ta_message_cn.py", "ta_latest_cn.json",
                       "watchlist_cn.json")
    assert "评分" in out or "TA" in out, out[:500]


# ------------------------------------------------------------ weekend guard
@test
def test_weekend_guard_no_download():
    import bollinger_scan as bs

    class Sat(date):
        @classmethod
        def today(cls):
            return date(2026, 12, 12)  # Saturday

    def boom(*a, **k):
        raise AssertionError("download attempted on weekend")

    orig_date, orig_dl = bs.date, bs.yf.download
    bs.date, bs.yf.download = Sat, boom
    try:
        assert bs.scan_intraweek(["AAPL"]) == []
        assert bs.scan_intraweek_tops(["AAPL"]) == []
    finally:
        bs.date, bs.yf.download = orig_date, orig_dl


@test
def test_monthly_download_shared():
    import bollinger_scan as bs
    calls = []
    sentinel = object()

    def fake_download(chunk, **k):
        calls.append(tuple(chunk))
        return sentinel

    orig = bs.yf.download
    bs.yf.download = fake_download
    bs._MONTHLY_DOWNLOAD_CACHE.clear()
    try:
        assert bs._download_monthly_5y(["AAPL", "MSFT"]) is sentinel
        assert bs._download_monthly_5y(["AAPL", "MSFT"]) is sentinel
        assert len(calls) == 1, calls
    finally:
        bs.yf.download = orig
        bs._MONTHLY_DOWNLOAD_CACHE.clear()


# ------------------------------------------------------------ state_io
@test
def test_state_io_atomic_and_prune():
    from state_io import DatedCacheFile, load_json, save_json_atomic
    tmp = tempfile.mkdtemp()
    p = os.path.join(tmp, "state.json")
    save_json_atomic(p, {"a": 1}, indent=1)
    assert load_json(p) == {"a": 1}
    assert not [f for f in os.listdir(tmp) if f.startswith(".tmp-")]
    cp = os.path.join(tmp, "cache.json")
    json.dump({"A|2026-11-01": 1, "A|2999-01-01": 2, "bad": 3},
              open(cp, "w"))
    c = DatedCacheFile(cp)
    c.load()
    c.save()
    got = json.load(open(cp))
    assert "A|2026-11-01" not in got and got["bad"] == 3, got


# ------------------------------------------------------------ history cache
def _fake_frame(tickers, last="2026-12-07"):
    import pandas as pd
    idx = pd.date_range(end=last, periods=30, freq="W-MON")
    parts = {}
    for i, tk in enumerate(tickers):
        base = 100.0 + i
        parts[tk] = pd.DataFrame(
            {f: [base + j for j in range(30)] for f in
             ["Open", "High", "Low", "Close", "Adj Close", "Volume"]},
            index=idx)
    data = pd.concat(parts, axis=1).swaplevel(axis=1)
    return data.reindex(columns=pd.MultiIndex.from_product(
        [["Open", "High", "Low", "Close", "Adj Close", "Volume"],
         list(tickers)]))


def _hc_setup():
    import history_cache as hc
    tmp = tempfile.mkdtemp()
    hc.CACHE_DIR = __import__("pathlib").Path(tmp)
    calls = []

    def fake(tickers):
        calls.append(list(tickers))
        return _fake_frame(tickers)

    # Sat 2026-12-12 10:30 CST = Fri 2026-12-11 21:30 ET, market closed
    from datetime import datetime
    from zoneinfo import ZoneInfo
    sat = datetime(2026, 12, 12, 10, 30, tzinfo=ZoneInfo("Asia/Shanghai"))
    return hc, calls, fake, sat


@test
def test_history_cache_hit_and_subset():
    hc, calls, fake, sat = _hc_setup()
    tickers = [f"T{i}" for i in range(10)]
    d1 = hc.cached_download(tickers, "2y", "1wk",
                            download_fn=fake, _now=sat)
    assert len(calls) == 1
    # different chunking / subset: fully served from cache
    d2 = hc.cached_download(tickers[:4], "2y", "1wk",
                            download_fn=fake, _now=sat)
    assert len(calls) == 1, calls
    assert list(d2["Close"].columns) == tickers[:4]
    assert float(d2["Close"]["T0"].iloc[-1]) == \
        float(d1["Close"]["T0"].iloc[-1])
    # one new ticker: only it is downloaded
    hc.cached_download(tickers + ["NEW"], "2y", "1wk",
                       download_fn=fake, _now=sat)
    assert calls[-1] == ["NEW"], calls


@test
def test_history_cache_session_keying_and_open_bypass():
    hc, calls, fake, sat = _hc_setup()
    from datetime import datetime
    from zoneinfo import ZoneInfo
    tickers = ["AAPL", "MSFT"]
    hc.cached_download(tickers, "2y", "1wk", download_fn=fake, _now=sat)
    # Sunday morning CST: same Friday session -> hit
    sun = datetime(2026, 12, 13, 8, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
    hc.cached_download(tickers, "2y", "1wk", download_fn=fake, _now=sun)
    assert len(calls) == 1, calls
    # Wed 06:52 CST = Tue evening ET: new session -> miss
    wed = datetime(2026, 12, 16, 6, 52, tzinfo=ZoneInfo("Asia/Shanghai"))
    hc.cached_download(tickers, "2y", "1wk", download_fn=fake, _now=wed)
    assert len(calls) == 2, calls
    # market open (Tue 11:00 ET): bypass, nothing cached
    tue_open = datetime(2026, 12, 15, 11, 0,
                        tzinfo=ZoneInfo("America/New_York"))
    hc.cached_download(tickers, "2y", "1wk",
                       download_fn=fake, _now=tue_open)
    assert len(calls) == 3, calls


@test
def test_history_cache_gate_and_corruption_fallback():
    hc, calls, fake, sat = _hc_setup()
    tickers = [f"T{i}" for i in range(10)]

    def glitched(t):
        return _fake_frame(t[:2])  # 80% of tickers missing

    out = hc.cached_download(tickers, "2y", "1wk",
                             download_fn=glitched, _now=sat)
    assert out is not None
    assert not list(hc.CACHE_DIR.glob("*.pkl")), "glitch was cached"
    # good pull caches; then corrupt the file -> direct download
    hc.cached_download(tickers, "2y", "1wk", download_fn=fake, _now=sat)
    pkl = list(hc.CACHE_DIR.glob("*.pkl"))[0]
    pkl.write_bytes(b"not a pickle")
    before = len(calls)
    d = hc.cached_download(tickers, "2y", "1wk",
                           download_fn=fake, _now=sat)
    assert len(calls) == before + 1
    assert list(d["Close"].columns) == tickers


@test
def test_history_cache_missing_ticker_nan_column():
    hc, calls, fake, sat = _hc_setup()
    tickers = [f"T{i}" for i in range(10)] + ["GONE"]

    def fake_missing(t):
        return _fake_frame([x for x in t if x != "GONE"])

    d = hc.cached_download(tickers, "2y", "1wk",
                           download_fn=fake_missing, _now=sat)
    # yf.download shape preserved: all-NaN column, fallback can trigger
    assert "GONE" in d["Close"].columns
    assert d["Close"]["GONE"].notna().sum() == 0


# ------------------------------------------------------------ info cache
def _ic_setup():
    import info_cache
    from state_io import DatedCacheFile
    tmp = tempfile.mkdtemp()
    info_cache._INFO_FILE = DatedCacheFile(os.path.join(tmp, "info.json"))
    info_cache._INSIDER_FILE = DatedCacheFile(
        os.path.join(tmp, "insider.json"))
    info_cache._dirty = {"info": 0, "insider": 0}
    return info_cache, tmp


@test
def test_info_cache_hit_miss_and_no_cache_on_empty():
    ic, _ = _ic_setup()
    calls = []

    def produce():
        calls.append(1)
        return {"trailingPE": 20.0, "mostRecentQuarter": 123,
                "bad": float("nan")}
    a = ic._cached(ic._INFO_FILE, "info", "AAA", "info", produce)
    b = ic._cached(ic._INFO_FILE, "info", "AAA", "info", produce)
    assert a == b and len(calls) == 1 and a["bad"] is None
    # empty/None producer results are never cached: retry each time
    empties = []
    for _ in range(2):
        assert ic.cached_insider(
            "BBB", "activity",
            lambda: empties.append(1) or None) is None
    assert len(empties) == 2
    # yesterday's entry does not serve today
    data = ic._INFO_FILE.load()
    data["CCC|2000-01-01"] = {"info": {"trailingPE": 1.0}}
    calls.clear()
    out = ic._cached(ic._INFO_FILE, "info", "CCC", "info", produce)
    assert len(calls) == 1 and out["trailingPE"] == 20.0


@test
def test_info_cache_corrupt_file_falls_back():
    ic, tmp = _ic_setup()
    open(os.path.join(tmp, "info.json"), "w").write("{corrupt")
    out = ic._cached(ic._INFO_FILE, "info", "AAA", "info",
                     lambda: {"sector": "Tech"})
    assert out == {"sector": "Tech"}


# ------------------------------------------------- fundamentals cache (CN)
@test
def test_cn_ticker_uses_fundamentals_cache():
    """Audit item 9: .SS/.SZ no longer bypass; note_info MRQ signal
    drives refresh exactly as for US tickers. Mocked fetch, no network."""
    import fundamentals_cache as fc
    import pandas as pd
    from pathlib import Path
    tmp = tempfile.mkdtemp()
    saved = (fc.CACHE_FILE, fc._file_cache, dict(fc._memo),
             dict(fc._noted_period), fc._fetch_raw)
    calls = []

    def fake_fetch(sym, kind):
        calls.append((sym, kind))
        cols = pd.to_datetime(["2026-09-30", "2026-06-30"])
        return pd.DataFrame([[1.0, 2.0]], index=["Total Revenue"],
                            columns=cols)
    try:
        fc.CACHE_FILE = Path(tmp) / "fundamentals_cache.json"
        fc._file_cache = None
        fc._memo.clear()
        fc._noted_period.clear()
        fc._fetch_raw = fake_fetch
        # 2026-09-30 UTC epoch, as Yahoo info carries it
        fc.note_info("600519.SS", {"mostRecentQuarter": 1790726400})
        df = fc.quarterly_income("600519.SS")
        assert float(df.iloc[0, 0]) == 1.0
        n = len(calls)
        assert n == 3, calls  # statement group fetched together
        # second access: memo, then disk after memo/file reset
        fc.quarterly_income("600519.SS")
        fc.flush()
        fc._memo.clear()
        fc._file_cache = None
        df2 = fc.quarterly_income("600519.SS")
        assert len(calls) == n, calls
        assert float(df2.iloc[0, 0]) == 1.0
        # newer reported quarter signal -> stale -> refetch
        fc.note_info("600519.SS", {"mostRecentQuarter": 1798675200})
        fc.quarterly_income("600519.SS")
        assert len(calls) > n, calls
    finally:
        (fc.CACHE_FILE, fc._file_cache, memo, noted,
         fc._fetch_raw) = saved
        fc._memo.clear(); fc._memo.update(memo)
        fc._noted_period.clear(); fc._noted_period.update(noted)


if __name__ == "__main__":
    for name in PASS:
        print(f"ok   {name}")
    for name, err in FAIL:
        print(f"FAIL {name}: {err}")
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
