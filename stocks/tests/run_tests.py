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
    tw = _options_env([4800000, 5643709, 82623],
                      lambda tk, price=None: dict(_BAD_PULL))
    assert tw.fetch_options_levels("TEST", 100.0, 90.0, 110.0, 105.0) is None


@test
def test_options_normal_pull_walls():
    tw = _options_env([90000, 100000, 110000],
                      lambda tk, price=None: dict(_GOOD_PULL))
    out = tw.fetch_options_levels("TEST", 100.0, 90.0, 110.0, 105.0)
    assert out["put_wall"]["strike"] == 90.0, out
    assert out["call_wall"]["strike"] == 110.0, out


@test
def test_options_retry_recovers():
    pulls = iter([dict(_BAD_PULL), dict(_GOOD_PULL)])
    tw = _options_env([100000, 100000], lambda tk, price=None: next(pulls))
    out = tw.fetch_options_levels("TEST", 100.0, 90.0, 110.0, 105.0)
    assert out and out["put_wall"]["strike"] == 90.0, out


@test
def test_max_pain_expiry_carried():
    """John, 2026-12-11: max pain's expiry rides into the record;
    a same-day cache entry from before the field existed refetches
    once instead of rendering without the date; an expiry is never
    paired with a missing max pain value."""
    pull = dict(_GOOD_PULL, max_pain_expiry="2026-12-18")
    tw = _options_env([100000], lambda tk, price=None: dict(pull))
    out = tw.fetch_options_levels("TEST", 100.0, 90.0, 110.0, 105.0)
    assert out["max_pain"] == 100.0, out
    assert out["max_pain_expiry"] == "2026-12-18", out
    # Old-shape same-day cache (max_pain, no expiry key) -> refetch.
    calls = []

    def counting_pull(tk, price=None):
        calls.append(tk)
        return dict(pull)

    tw = _options_env([100000], counting_pull)
    cache = json.load(open(tw.OPTIONS_CACHE))
    cache[f"TEST|{date.today().isoformat()}"] = dict(_GOOD_PULL)
    json.dump(cache, open(tw.OPTIONS_CACHE, "w"))
    tw._OPTIONS_CACHE_FILE = None
    out = tw.fetch_options_levels("TEST", 100.0, 90.0, 110.0, 105.0)
    assert calls == ["TEST"], calls
    assert out["max_pain_expiry"] == "2026-12-18", out
    # No max pain value -> no expiry shown, even if data carries one.
    tw = _options_env([100000], lambda tk, price=None: dict(
        pull, max_pain=None))
    out = tw.fetch_options_levels("TEST", 100.0, 90.0, 110.0, 105.0)
    assert out["max_pain"] is None, out
    assert out["max_pain_expiry"] is None, out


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


@test
def test_value_verdict_shrinking():
    import score_list
    base = {"ticker": "ZZTEST5", "pe": 10.0, "forward_pe": 9.0,
            "pe_vs_own_pct": -50.0, "fcf_yield": 6.0,
            "sector": "Technology"}
    # cheap reads + shrinking revenue -> shrinking, tip explains.
    rows = [dict(base, revenue_growth=-14.2)]
    score_list.add_value_verdict(rows)
    assert rows[0]["value_verdict"] == "shrinking", rows[0]
    assert "Revenue shrinking (-14.2%)" in rows[0]["value_tip"], rows[0]
    assert "would read Cheap" in rows[0]["value_tip"], rows[0]
    # boundary: exactly -2 (growth pill Flat band edge), fair reads
    # -> stays fair; -0.3 mild decline stays fair too.
    for rg in (-2.0, -0.3):
        rows = [dict(base, pe_vs_own_pct=0.0, fcf_yield=3.0,
                     revenue_growth=rg)]
        score_list.add_value_verdict(rows)
        assert rows[0]["value_verdict"] == "fair", rows[0]
    # just below the band: -2.1 fair reads -> shrinking.
    rows = [dict(base, pe_vs_own_pct=0.0, fcf_yield=3.0,
                 revenue_growth=-2.1)]
    score_list.add_value_verdict(rows)
    assert rows[0]["value_verdict"] == "shrinking", rows[0]
    assert "would read Fair" in rows[0]["value_tip"], rows[0]
    # expensive + shrinking stays expensive.
    rows = [dict(base, pe_vs_own_pct=50.0, fcf_yield=1.0,
                 revenue_growth=-14.2)]
    score_list.add_value_verdict(rows)
    assert rows[0]["value_verdict"] == "expensive", rows[0]
    # positive growth unchanged.
    rows = [dict(base, revenue_growth=5.0)]
    score_list.add_value_verdict(rows)
    assert rows[0]["value_verdict"] == "cheap", rows[0]
    # CN tip carries the shrinking line in Chinese.
    import cn_scan
    rows = [dict(base, ticker="600000.SS", revenue_growth=-14.2)]
    score_list.add_value_verdict(rows)
    cn_scan.add_value_tip_zh(rows)
    assert "营收萎缩 (-14.2%)" in rows[0]["value_tip"], rows[0]
    assert "无 PEG 读数" in rows[0]["value_tip"], rows[0]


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


@test
def test_cn_vix_labeled_us_vix():
    # John, 2026-12-11: VIX is S&P implied vol — CN surfaces label
    # it "US VIX 美国恐慌指数" (global risk context); US unchanged.
    import ta_watchlist as tw
    from ta_i18n_cn import translate
    cn = {"variant": "cn", "cn10y": "Falling", "cn10y_value": 1.52,
          "vix": "Up", "vix_level": 26.2, "vix_band": "elevated"}
    line = tw.macro_line_cn(cn)
    assert "US VIX Up 26.2 elevated" in line, line
    assert "US VIX 美国恐慌指数 Up 上涨 26.2 elevated 偏高" \
        in translate(line), translate(line)
    us = tw.macro_line({"vix": "Up", "vix_level": 26.2,
                        "vix_band": "elevated"})
    assert us == "Macro: VIX Up 26.2 elevated", us
    # Trader-flag VIX bit follows the edition variant.
    rec = {"status": "ok", "price": 53.4, "support": 50.21,
           "sell_zone": {"low": 54.59, "high": 55.14},
           "sell_trigger": 51.0, "area": {"buy": False, "sell": True},
           "hl": {}, "turnaround": None, "fundamentals": {}}
    flags = tw.build_trader_flags({"601888.SS": dict(rec)}, {}, [],
                                  macro=cn)
    assert flags and "US VIX 26.2 elevated" in flags[0]["note"], flags
    flags = tw.build_trader_flags({"VZ": dict(rec)}, {}, [],
                                  macro={"vix_level": 26.2,
                                         "vix_band": "elevated"})
    assert flags and "· VIX 26.2 elevated" in flags[0]["note"], flags
    assert "US VIX" not in flags[0]["note"], flags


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

    # Patch cached_download (the seam _download_monthly_5y calls),
    # not yf.download: a warm history cache would otherwise serve
    # real bars and the fake would never run.
    orig = bs.cached_download
    bs.cached_download = fake_download
    bs._MONTHLY_DOWNLOAD_CACHE.clear()
    try:
        assert bs._download_monthly_5y(["AAPL", "MSFT"]) is sentinel
        assert bs._download_monthly_5y(["AAPL", "MSFT"]) is sentinel
        assert len(calls) == 1, calls
    finally:
        bs.cached_download = orig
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
    info_cache._EST_REV_FILE = DatedCacheFile(
        os.path.join(tmp, "est_rev.json"))
    info_cache._dirty = {"info": 0, "insider": 0, "est_rev": 0}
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


@test
def test_cache_save_merges_concurrent_writers():
    """Audit item 1: two processes load same cache, each adds a
    different entry, both save — neither entry is lost."""
    from state_io import DatedCacheFile
    tmp = tempfile.mkdtemp()
    p = os.path.join(tmp, "cache.json")
    today = date.today().isoformat()
    a, b = DatedCacheFile(p), DatedCacheFile(p)
    a.load()[f"AAA|{today}"] = {"info": {"x": 1}}
    b.load()[f"BBB|{today}"] = {"info": {"y": 2}}
    a.save()
    b.save()  # b's in-memory copy predates a's save
    got = json.load(open(p))
    assert got[f"AAA|{today}"] == {"info": {"x": 1}}, got
    assert got[f"BBB|{today}"] == {"info": {"y": 2}}, got
    # same key, different sub-kinds merge one level deep
    a.load()[f"CCC|{today}"] = {"activity": {"n": 1}}
    b.load()[f"CCC|{today}"] = {"dollars": {"n": 2}}
    a.save()
    b.save()
    got = json.load(open(p))
    assert got[f"CCC|{today}"] == {"activity": {"n": 1},
                                   "dollars": {"n": 2}}, got


@test
def test_errcount_summary():
    import errcount
    errcount.reset()
    assert errcount.summary_line() == "swallowed errors: 0"
    errcount.note("options")
    errcount.note("options")
    errcount.note("info")
    assert errcount.summary_line() == \
        "swallowed errors: 3 (options:2, info:1)"
    errcount.reset()


@test
def test_feed_freshness_staleness():
    import feed_freshness as ff
    tmp = tempfile.mkdtemp()
    json.dump({"check_date": "2026-12-06"},
              open(os.path.join(tmp, "dashboard_data.json"), "w"))
    json.dump({"editions": [{"date": "2026-12-08"}]},
              open(os.path.join(tmp, "ta_feed.json"), "w"))
    exp = [("dashboard_data.json", 8, "check_date"),
           ("ta_feed.json", 3, "edition"),
           ("missing.json", 8, "check_date")]
    # Wed 2026-12-09: weekly 3d old ok, TA 1d ok, missing stale
    stale = ff.check(today=date(2026, 12, 9), base=tmp, expected=exp)
    assert len(stale) == 1 and "missing.json" in stale[0], stale
    # Mon 2026-12-14: weekly exactly 8d ok, TA 6d stale
    stale = ff.check(today=date(2026, 12, 14), base=tmp, expected=exp)
    assert any("ta_feed" in s for s in stale), stale
    assert not any("dashboard_data" in s for s in stale), stale
    # Tue 2026-12-15: weekly 9d stale too
    stale = ff.check(today=date(2026, 12, 15), base=tmp, expected=exp)
    assert any("dashboard_data" in s for s in stale), stale


@test
def test_format_fv_pct_cap():
    """FV display cap (John, 2026-12-09): >+300% renders ">+300%",
    raw value untouched; negative side bounded by -100, uncapped."""
    from pe_history import format_fv_pct
    assert format_fv_pct(300.0) == "+300.0%"
    assert format_fv_pct(301) == ">+300%"
    assert format_fv_pct(2696.7) == ">+300%"
    assert format_fv_pct(-36.0) == "-36.0%"
    assert format_fv_pct(-99.9) == "-99.9%"
    assert format_fv_pct(None) == ""
    # TA fundamentals phrase form (whole %, no leading +)
    assert format_fv_pct(2696.7, 0, signed=False) == ">300%"
    assert format_fv_pct(45.2, 0, signed=False) == "45%"
    # CN translation pattern must carry the cap marker through
    import ta_i18n_cn
    out = ta_i18n_cn.translate("price >300% above fair value")
    assert ">300%" in out and "公允价值" in out, out


@test
def test_accuracy_clustered_by_date():
    """Item 1 (2026-12-09): pooled rows are not independent — the
    summary carries distinct edition dates + per-date accuracy."""
    import ta_watchlist as tw
    rows = ([{"date": "2026-11-28", "scored": True, "correct": i < 19}
             for i in range(40)]
            + [{"date": "2026-11-30", "scored": True, "correct": i < 24}
               for i in range(40)]
            + [{"date": "2026-12-01", "scored": True, "correct": i < 24}
               for i in range(40)]
            + [{"date": "2026-12-02", "scored": False}])
    acc = tw.accuracy_summary(rows)
    assert acc["total_matured"] == 120 and acc["total_correct"] == 67, acc
    assert acc["distinct_dates"] == 3, acc
    assert [s["date"] for s in acc["by_date"]] == \
        ["2026-11-28", "2026-11-30", "2026-12-01"], acc
    assert acc["by_date"][0]["pct"] == 47.5, acc
    assert acc["matured"] == 20, acc  # headline stays last-20
    assert tw.accuracy_summary([]) is None
    # review gate: buckets need distinct dates, not just pooled n
    import ta_review
    assert ta_review.MIN_BUCKET_DATES >= 5
    cl = ta_review._clustered(rows[:80])
    assert len(cl) == 2 and cl[1]["correct"] == 24, cl


@test
def test_score_na_boundary():
    """Item 2 (2026-12-09): >=4 hollow dots -> score_na (missing
    data is not a Weak verdict); 3 hollow still scores."""
    import score_list
    three = score_list.score_row(_score_row("ZZTEST6", buyback=False))
    assert three["score_missing"] == 3 and not three["score_na"], three
    four = score_list.score_row(_score_row(
        "ZZTEST7", buyback=False, margin_trend=None))
    assert four["score_missing"] == 4 and four["score_na"], four
    assert "Insufficient comparable data (4/7" in four["score_tip"], four
    # numeric score retained for sorting/history
    assert isinstance(four["score"], int), four
    # financial-shaped: 6 hollow -> n/a, CN tip carries the line
    fin = score_list.score_row(_score_row(
        "600000.SS", sector="Financial Services", revenue_growth=43.9,
        buyback=False))
    assert fin["score_na"] and fin["score_missing"] >= 4, fin
    import cn_scan
    row = dict(fin, ticker="600000.SS")
    cn_scan.add_score_tip_zh([row])
    assert "可比数据不足" in row["score_tip"], row["score_tip"]
    assert "评分无意义" in row["score_tip"], row["score_tip"]


@test
def test_estimate_revision_fields():
    """Estimate revisions (2026-12-09): 0y EPS consensus 90d change,
    ±2% flat band, sign-flip / zero-base / absurd-% guards -> null."""
    import bollinger_scan as bs
    f = bs.estimate_revision_fields
    up = f(9.65059, 9.30695, 43, 1)          # NVDA probe values
    assert up == {"est_rev_pct": 3.7, "est_rev_up": 43,
                  "est_rev_down": 1, "est_rev_state": "up"}, up
    assert f(9.0, 10.0, 1, 9)["est_rev_state"] == "down"
    assert f(10.1, 10.0, 2, 2)["est_rev_state"] == "flat"
    assert f(10.2, 10.0, 2, 2)["est_rev_pct"] == 2.0
    assert f(10.2, 10.0, 2, 2)["est_rev_state"] == "flat"  # >2 is up
    assert f(10.3, 10.0, 2, 2)["est_rev_state"] == "up"
    # guards: zero-filled history (000725.SZ), negative base, sign
    # flip, near-zero base absurd %, missing/NaN
    for cur, ago in [(0.18, 0.0), (1.0, -0.5), (-0.2, 0.5),
                     (3.0, 0.01), (None, 1.0), (1.0, None),
                     (float("nan"), 1.0)]:
        r = f(cur, ago, 0, 0)
        assert r["est_rev_pct"] is None and r["est_rev_state"] is None, (cur, ago, r)
    # counts: NaN/missing -> null, floats -> int
    r = f(0.75272, 0.74558, 1.0, float("nan"))
    assert r["est_rev_up"] == 1 and r["est_rev_down"] is None, r
    assert r["est_rev_state"] == "flat", r


@test
def test_signal_scorecard_dedupe_cooldown_reentry():
    """Scorecard (2026-12-10): repeated flag presence within the
    28-day cooldown is one episode; re-entry after cooldown is a
    new episode; reruns idempotent."""
    import signal_scorecard as sc
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "signal_episodes.jsonl")
        rows = [{"ticker": "AAA", "close": 100.0, "trap_flag": True,
                 "score": 3, "value_verdict": "cheap"}]
        assert sc.capture_rows(rows, "us", "2026-12-01", "us_weekly",
                               path=path) == 1
        # same signal a week later (another source) -> cooldown skip
        assert sc.capture_rows(rows, "us", "2026-12-08", "us_watchlist",
                               path=path) == 0
        # idempotent rerun of the first capture
        assert sc.capture_rows(rows, "us", "2026-12-01", "us_weekly",
                               path=path) == 0
        # re-entry after cooldown -> new episode
        assert sc.capture_rows(rows, "us", "2026-12-30", "us_weekly",
                               path=path) == 1
        eps = sc.load_episodes(path)
        assert len(eps) == 2 and eps[0]["benchmark"] == "SPY", eps
        assert eps[0]["context"]["score"] == 3, eps


@test
def test_signal_scorecard_horizon_math_and_negative_hit():
    """5/20/60 trading-day excess vs benchmark; trap hits on
    negative excess; incomplete horizons stay pending."""
    import signal_scorecard as sc
    from datetime import date as _d, timedelta as _td
    days = [(_d(2026, 11, 2) + _td(days=i)).isoformat()
            for i in range(70)]
    # stock: 100 -> 90 at +5 (trap works), bench flat 200
    stock = [(d, 100.0) for d in days]
    stock[5] = (days[5], 90.0)
    bench = [(d, 200.0) for d in days]
    ep = sc.make_episode("trap", "AAA", "us", days[0], 100.0, "test")
    assert sc.score_episode(ep, {"AAA": stock, "SPY": bench})
    h5 = ep["horizons"]["5"]
    assert h5["status"] == "scored" and h5["excess_pct"] == -10.0, h5
    assert h5["hit"] is True, h5
    assert ep["horizons"]["60"]["status"] == "scored"
    # positive signal, stock beats bench -> hit; short series pending
    ep2 = sc.make_episode("opportunity", "AAA", "us", days[0], 100.0,
                          "test")
    stock2 = [(d, 100.0) for d in days[:10]]
    stock2[5] = (days[5], 110.0)
    sc.score_episode(ep2, {"AAA": stock2, "SPY": bench})
    assert ep2["horizons"]["5"]["hit"] is True
    assert ep2["horizons"]["20"]["status"] == "pending"


@test
def test_est_rev_snapshot_ledger_labels():
    """TA ledger est-rev labels (2026-12-10): fields carried,
    missing/failure -> explicit nulls, never raises."""
    import ta_watchlist as tw
    got = tw.est_rev_snapshot(
        ["NVDA", "SPY"],
        fetcher=lambda tks: {"NVDA": {"est_rev_pct": 3.7,
                                      "est_rev_up": 43,
                                      "est_rev_down": 1,
                                      "est_rev_state": "up"}})
    assert got["NVDA"]["est_rev_state"] == "up", got
    assert got["SPY"] == tw.EST_REV_NULL, got

    def boom(tks):
        raise RuntimeError("yahoo down")
    got = tw.est_rev_snapshot(["NVDA"], fetcher=boom)
    assert got["NVDA"] == tw.EST_REV_NULL, got


@test
def test_ledger_context_labels():
    """Context-complete ledger (2026-12-10, spec §32): fund/area/
    earnings labels carried, trader+regime finalize later, index
    nulls, CN shape, failure -> nulls never raises."""
    import ta_watchlist as tw
    meta = {"context_as_of": "2026-12-09",
            "context_data_as_of": "2026-12-08 close (Tue)"}
    fund = {"score": 10, "score_na": False,
            "score_tier": "Strongest", "value_verdict": "cheap",
            "revenue_growth": 103.2, "trap_count": 1,
            "opp_count": 4, "trap_flag": False, "opp_flag": True,
            "fv_pct": -46.2, "undervalued": False,
            "high_debt": False, "squeeze": False,
            "burning_cash": False, "diluting": False}
    res = {"status": "ok", "as_of": "2026-12-09",
           "area": {"buy": True, "sell": False},
           "earnings_in_days": None}
    ctx = tw.ledger_context(
        "NVDA", res, fund, meta,
        earnings_fetcher=lambda tk, as_of: "2026-12-29")
    assert ctx["score"] == 10 and ctx["score_tier"] == "Strongest"
    assert ctx["value_verdict"] == "cheap"
    assert ctx["growth_state"] == "growing"
    assert ctx["trap_count"] == 1 and ctx["opp_count"] == 4
    assert ctx["buy_area"] is True and ctx["sell_area"] is False
    assert ctx["earnings_in_days"] == 20, ctx  # full distance
    assert ctx["fv_pct"] == -46.2 and ctx["squeeze"] is False
    assert ctx["context_as_of"] == "2026-12-09"
    assert ctx["context_data_as_of"] == "2026-12-08 close (Tue)"
    assert ctx["trader_flag"] is None  # not finalized yet
    # est-rev labels (§30) coexist on the same row
    row = {**tw.EST_REV_NULL, **ctx}
    assert set(tw.EST_REV_NULL) <= set(row)
    # finalize: buy_lt + regime + conflict
    res.update({"trader_flag": "buy", "trader_lt": True,
                "regime_conflict": True})
    tw.finalize_ledger_context(
        {"NVDA": row}, {"NVDA": res}, {"SPY": "Down", "QQQ": "Down"})
    assert row["trader_flag"] == "buy_lt" and row["trader_lt"]
    assert row["regime"] == {"SPY": "Down", "QQQ": "Down"}
    assert row["regime_conflict"] is True
    # evaluated no-flag stock -> "none", not null
    res2 = {"status": "ok", "as_of": "2026-12-09",
            "area": {"buy": False, "sell": True},
            "trader_flag": None, "trader_lt": False,
            "regime_conflict": False}
    ctx2 = tw.ledger_context("SHOP", res2, fund, meta,
                             earnings_fetcher=lambda tk, a: None)
    assert ctx2["trader_flag"] == "none" and ctx2["sell_area"]
    assert ctx2["earnings_in_days"] is None
    # index: fund/earnings/trader explicit nulls, area+regime kept
    idx = {"status": "ok", "index": True, "as_of": "2026-12-09",
           "area": {"buy": False, "sell": False}}
    ictx = tw.ledger_context(
        "SPY", idx, None, meta,
        earnings_fetcher=lambda tk, a: (_ for _ in ()).throw(
            AssertionError("index must not fetch earnings")))
    assert ictx["score"] is None and ictx["value_verdict"] is None
    assert ictx["earnings_in_days"] is None
    assert ictx["trader_flag"] is None and ictx["context_as_of"] is None
    assert ictx["buy_area"] is False
    tw.finalize_ledger_context(
        {"SPY": ictx}, {"SPY": idx}, {"SPY": "Down", "QQQ": "Down"})
    assert ictx["regime"]["SPY"] == "Down"
    assert ictx["trader_flag"] is None and ictx["trader_lt"] is None
    # CN shape: shrinking, no fv/squeeze in CN enrichment -> nulls
    cn_fund = {"score": 1, "score_na": False, "score_tier": "Weak",
               "value_verdict": "shrinking", "revenue_growth": -4.7,
               "trap_count": 2, "opp_count": 3, "trap_flag": False,
               "opp_flag": False, "undervalued": False,
               "high_debt": False, "squeeze": None,
               "burning_cash": False, "diluting": False}
    cn_res = {"status": "ok", "as_of": "2026-12-09",
              "area": {"buy": False, "sell": False},
              "earnings_in_days": 3}
    cctx = tw.ledger_context("601888.SS", cn_res, cn_fund, meta)
    assert cctx["growth_state"] == "shrinking"
    assert cctx["value_verdict"] == "shrinking"
    assert cctx["fv_pct"] is None and cctx["squeeze"] is None
    assert cctx["earnings_in_days"] == 3
    # failure paths: malformed fund row + earnings boom -> nulls
    def boom(tk, as_of):
        raise RuntimeError("yahoo down")
    fctx = tw.ledger_context("NVDA", res, "not-a-row", meta,
                             earnings_fetcher=boom)
    assert fctx["score"] is None and fctx["earnings_in_days"] is None
    assert fctx["buy_area"] is True  # TA-side labels survive
    # missing fund row (pending name): nulls, provenance kept
    mctx = tw.ledger_context("688825.SS", cn_res, None, meta)
    assert mctx["score"] is None
    assert mctx["context_as_of"] == "2026-12-09"


@test
def test_context_splits_review():
    """ta_review context splits (§32): value/tier cells with
    absolute+relative rates, score_na bucket, old rows excluded."""
    import ta_review as trv
    rows = [
        {"date": "2026-12-01", "as_of": "2026-11-30", "correct": True,
         "rel_correct": True, "value_verdict": "cheap",
         "score_tier": "Strongest", "score_na": False},
        {"date": "2026-12-02", "as_of": "2026-12-01", "correct": False,
         "rel_correct": True, "value_verdict": "cheap",
         "score_tier": "Weak", "score_na": True},
        {"date": "2026-12-02", "as_of": "2026-12-01", "correct": True,
         "rel_correct": None, "value_verdict": "expensive",
         "score_tier": "Solid", "score_na": False},
        {"date": "2026-12-02", "as_of": "2026-12-01",
         "correct": True},  # pre-§32 row: excluded
    ]
    splits = trv.context_splits(rows)
    cheap = splits["value_verdict"]["cheap"]
    assert cheap["n"] == 2 and cheap["win_pct"] == 50.0, cheap
    assert cheap["rel_n"] == 2 and cheap["rel_win_pct"] == 100.0
    assert cheap["distinct_dates"] == 2
    assert not cheap["conclusive"]
    assert splits["score_tier"]["n/a"]["n"] == 1, splits
    assert splits["score_tier"]["Strongest"]["win_pct"] == 100.0
    assert "unknown" not in splits["value_verdict"]


@test
def test_evidence_threshold_alerts():
    """Evidence alerts (2026-12-10): first crossing of n>=15 over
    >=5 dates surfaces once; below-bar silence; idempotent rerun;
    state persists; drop below bar never re-alerts."""
    import evidence_alerts as ea
    with tempfile.TemporaryDirectory() as td:
        state = os.path.join(td, "evidence_alerts_state.json")
        below = [ea._cell("signal", "us", "trap:20d", 20, 4,
                          hit_rate=70.0),
                 ea._cell("ta", "us", "absolute:overall", 14, 6,
                          hit_rate=60.0)]
        assert ea.check(below, state_path=state,
                        today="2026-12-10") == []
        assert not os.path.exists(state)  # silence writes nothing
        crossed = [ea._cell("signal", "us", "trap:20d", 20, 5,
                            hit_rate=70.0, mean_excess_pct=-2.5,
                            median_excess_pct=-1.0),
                   below[1]]
        newly = ea.check(crossed, state_path=state,
                         today="2026-12-12")
        assert [c["key"] for c in newly] == \
            ["signal:us:trap:20d"], newly
        assert newly[0]["dates"] == 5 and newly[0]["n"] == 20
        # idempotent rerun + later drop below bar: still silent
        assert ea.check(crossed, state_path=state,
                        today="2026-12-19") == []
        assert ea.check(below, state_path=state,
                        today="2026-12-26") == []
        assert ea.check(crossed, state_path=state,
                        today="2027-01-02") == []
        saved = json.load(open(state))
        rec = saved["alerted"]["signal:us:trap:20d"]
        assert rec["first_seen"] == "2026-12-12", rec
        assert rec["hit_rate"] == 70.0
        # dry-run reports a new crossing without marking it
        other = [ea._cell("ta", "cn", "relative:overall", 15, 5,
                          hit_rate=66.7)]
        assert len(ea.check(other, state_path=state,
                            dry_run=True)) == 1
        assert "ta:cn:relative:overall" not in \
            json.load(open(state))["alerted"]
        # collector shapes: signal + TA cells carry n/dates/conclusive
        cells = ea.collect_cells(signal_rows=[],
                                 ta_rows_by_region={"us": [], "cn": []})
        assert cells == []
        line = ea.format_line(newly[0])
        assert "trap:20d" in line and "hit 70.0%" in line, line


@test
def test_benchmark_relative_scoring():
    """Relative scoring (2026-12-10): same 5-day window as absolute,
    Up excess>0 / Down excess<0 / Sideways within stored band,
    benchmark failure -> nulls, SPY self excluded from summary."""
    import ta_relative as tr
    from datetime import date as _d, timedelta as _td
    days = [(_d(2026, 9, 1) + _td(days=i)).isoformat()
            for i in range(80)]
    # entry at days[70], exit days[75]; bench -4% over window
    bench = [(d, 200.0) for d in days]
    bench[75] = (days[75], 192.0)
    qqq = [(d, 100.0) for d in days]
    qqq[75] = (days[75], 95.0)

    def series(exit_close):
        s = [(d, 100.0) for d in days]
        s[75] = (days[75], exit_close)
        return s

    def row(tk, call, move, band=1.5):
        return {"date": days[71], "as_of": days[70], "ticker": tk,
                "call": call, "scored": True, "correct": True,
                "move_5d_pct": move, "score_band_pct": band}

    rows = [row("AAA", "Down", -2.0),    # excess +2 -> rel miss
            row("BBB", "Down", -6.0),    # excess -2 -> rel hit
            row("CCC", "Up", -1.0),      # excess +3 -> rel hit
            row("DDD", "Sideways", -3.0),  # excess +1 <= band hit
            row("EEE", "Sideways", 0.0),   # excess +4 > band miss
            row("SPY", "Down", -4.0)]    # self, excluded
    series_map = {"AAA": series(98.0), "BBB": series(94.0),
                  "CCC": series(99.0), "DDD": series(97.0),
                  "EEE": series(100.0), "SPY": bench, "QQQ": qqq}
    assert tr.score_relative_calls(rows, series_map, "us")
    assert [r["rel_correct"] for r in rows] == \
        [False, True, True, True, False, False], rows
    assert rows[0]["rel_excess_pct"] == 2.0, rows[0]
    assert rows[0]["rel_entry_date"] == days[70]
    assert rows[0]["rel_exit_date"] == days[75]
    assert rows[0]["rel_regime"] in ("Up", "Down", "Mixed")
    # idempotent: already-scored relative rows untouched
    assert not tr.score_relative_calls(rows, series_map, "us")
    summ = tr.relative_summary(rows)
    assert summ["overall"]["n"] == 5, summ  # SPY excluded
    assert summ["overall"]["hits"] == 3, summ
    assert summ["by_call"]["Down"]["n"] == 2, summ
    assert summ["secondary"]["benchmark"] == "QQQ", summ
    assert not summ["overall"]["conclusive"], summ
    # maturity alignment: exit bar missing -> no relative score
    young = [row("AAA", "Up", 1.0)]
    young[0]["as_of"] = days[76]
    tr.score_relative_calls(
        young, {"AAA": series(101.0), "SPY": bench, "QQQ": qqq},
        "us")
    assert young[0]["rel_excess_pct"] is None, young
    # benchmark failure -> explicit nulls, no raise
    fail = [row("AAA", "Up", 1.0)]
    tr.score_relative_calls(fail, {"AAA": series(101.0)}, "us")
    assert fail[0]["rel_benchmark"] == "SPY", fail
    assert fail[0]["rel_excess_pct"] is None, fail
    assert fail[0]["rel_correct"] is None, fail
    # sideways legacy band fallback
    assert tr.relative_hit("Sideways", 0.9, None) is True
    assert tr.relative_hit("Sideways", 1.1, None) is False


@test
def test_warning_grouping_coverage():
    """Grouped warning display (John, 2026-12-10): every original
    why-part survives verbatim in a grouped or standalone line;
    earnings/unknown parts stay standalone; CN labels bilingual."""
    import warning_grouping as wg
    fixtures = [
        {"kind": "downside", "why": "weekly bearish; broke below swing "
         "support $10.01; daily EMA50 rolling over; weekly RSI fell "
         "through 50 (47); 🪤 TRAP flag; ⚠️ high debt; insiders net "
         "sold $39M (3mo); 💸 burning cash"},
        {"kind": "top", "why": "extended 3.1× ATR above daily EMA50; "
         "overbought cluster (RSI 74 W, J 112 D); volume climax 2.4× "
         "on a down close (rejection day)"},
        {"kind": "regime", "why": "Weekly MACD just flipped down — "
         "regime change against the call."},
        {"kind": "divergence", "why": "Bearish RSI divergence (W+D) — "
         "price made a higher high but RSI didn't confirm"},
        {"kind": "downside", "why": "weekly bearish; earnings in 5 "
         "days; some unknown reason"},
        {"kind": "downside", "why": "broad downtrend alignment"},
        {"kind": "downside", "why": ""},
    ]
    for w in fixtures:
        lines = wg.grouped_lines(w)
        joined = " | ".join(lines)
        for part in wg.split_why(w["why"]):
            assert part in joined, (w, lines)
    first = wg.grouped_lines(fixtures[0])
    assert first[0].startswith("Trend down · "), first
    assert any(ln.startswith("Fundamental risk · ") for ln in first), first
    assert "earnings in 5 days" in wg.grouped_lines(fixtures[4])
    assert "some unknown reason" in wg.grouped_lines(fixtures[4])
    # stamp + fallback display helpers
    wg.stamp(fixtures)
    assert fixtures[0]["grouped_why"] == wg.grouped_why(fixtures[0])
    assert wg.display_why({"why": "weekly bearish"}) == \
        "Trend down · weekly bearish"
    # CN bilingual family labels
    from ta_i18n_cn import translate
    cn = translate(fixtures[0]["grouped_why"])
    assert "Trend down 趋势向下" in cn, cn
    assert "Fundamental risk 基本面风险" in cn, cn


# ------------------------------------------------------------ card TA
@test
def test_ta_cards_universe_union_and_preference():
    import ta_cards
    tmp = tempfile.mkdtemp()
    json.dump({"stocks": [{"ticker": "AAA", "src": "watch"}]},
              open(os.path.join(tmp, "dashboard_data_watchlist.json"), "w"))
    json.dump({"stocks": [{"ticker": "AAA", "src": "tops"},
                          {"ticker": "BBB", "src": "tops"}]},
              open(os.path.join(tmp, "dashboard_data_tops.json"), "w"))
    json.dump({"rows": [{"ticker": "CCC"}]},
              open(os.path.join(tmp, "dashboard_data_cluster.json"), "w"))
    tickers, funds = ta_cards.load_universe("us", base=tmp)
    assert tickers == ["AAA", "BBB", "CCC"], tickers
    assert funds["AAA"]["src"] == "watch", funds["AAA"]


@test
def test_ta_cards_projection_stub_shape():
    import ta_cards
    rec = ta_cards.project({"ticker": "ZZZ", "status": "no_data"})
    for key in ("ticker", "tf_short", "as_of", "price", "call", "biases",
                "rsi_w", "macd_sign", "support", "resistance", "hl",
                "options", "trader_flag", "warning", "warnings",
                "squeeze", "changes", "fundamentals_note"):
        assert key in rec, key
    assert rec["call"] is None and rec["changes"] == []


@test
def test_ta_cards_incremental_and_preserve():
    import hashlib
    import ta_cards
    tmp = tempfile.mkdtemp()
    json.dump({"stocks": [{"ticker": "AAA"}, {"ticker": "BBB"}]},
              open(os.path.join(tmp, "dashboard_data_tops.json"), "w"))
    good = {"ticker": "AAA", "call": "Up", "as_of": "2026-12-09"}
    json.dump({"region": "us", "generated_date": "2026-12-10",
               "as_of": "2026-12-09", "market_regime": {"SPY": "Down"},
               "macro": {}, "stocks": {"AAA": good}},
              open(os.path.join(
                  tmp, "dashboard_data_ta_cards.json"), "w"))
    calls = []
    orig_post = ta_cards.post_process
    ta_cards.post_process = lambda *a, **k: ([], [])
    ledgers = ["ta_calls.jsonl", "ta_trades.jsonl", "wall_ledger.json",
               "ta_latest.json", "ta_feed.json"]
    def hashes():
        out = {}
        for name in ledgers:
            path = os.path.join(STOCKS, name)
            out[name] = (hashlib.sha256(open(path, "rb").read()).hexdigest()
                         if os.path.exists(path) else None)
        return out
    before = hashes()
    try:
        def analyzer(tk):
            calls.append(tk)
            return {"ticker": tk, "status": "no_data",
                    "as_of": "2026-12-10"}
        # Same-day incremental: only missing BBB analyzed.
        out = ta_cards.run("us", today="2026-12-10", base=tmp,
                           analyzer=analyzer)
        assert calls == ["BBB"], calls
        assert out["tickers"] == 2 and out["analyzed"] == 1, out
        data = json.load(open(os.path.join(
            tmp, "dashboard_data_ta_cards.json")))
        assert set(data["stocks"]) == {"AAA", "BBB"}
        assert data["stocks"]["AAA"]["call"] == "Up"
        # Force refresh failing for AAA preserves the good record.
        calls.clear()
        out = ta_cards.run("us", force=True, today="2026-12-10",
                           base=tmp, analyzer=analyzer)
        assert sorted(calls) == ["AAA", "BBB"], calls
        data = json.load(open(os.path.join(
            tmp, "dashboard_data_ta_cards.json")))
        assert data["stocks"]["AAA"]["call"] == "Up"
        assert data["stocks"]["AAA"]["stale_preserved"] is True
    finally:
        ta_cards.post_process = orig_post
    assert hashes() == before, "card TA must not touch TA state/ledgers"


# ------------------------------------------------------- AI opinion
def _ai_opinion_fixture():
    tmp = tempfile.mkdtemp()
    json.dump({"tickers": ["AAA", "BBB"], "ta_only": ["SPY", "QQQ"]},
              open(os.path.join(tmp, "watchlist_tab.json"), "w"))
    json.dump({"as_of": "2026-12-10", "run_date": "2026-12-10",
               "market_regime": {"SPY": "Down", "QQQ": "Down"},
               "macro": {"line": "Macro: test"},
               "warnings": [{"ticker": "AAA", "why": "weekly bearish"}],
               "stocks": {
                   "AAA": {"ticker": "AAA", "status": "ok", "price": 10,
                           "as_of": "2026-12-10", "call": "Down",
                           "vote": -4, "support": 9, "resistance": 12,
                           "sell_trigger": 9.5,
                           "fundamentals": {"lean": "mixed",
                                            "positives": ["cheap"],
                                            "negatives": ["weak trend"]}},
                   "BBB": {"ticker": "BBB", "status": "no_data",
                           "price": 5, "as_of": "2026-12-10"},
                   "SPY": {"ticker": "SPY", "status": "ok",
                           "price": 703.5, "as_of": "2026-12-10",
                           "call": "Down", "vote": -6,
                           "support": 686.75, "resistance": 763.04,
                           "sell_trigger": 686.75,
                           "fundamentals": {}},
                   "QQQ": {"ticker": "QQQ", "status": "ok",
                           "price": 632.6, "as_of": "2026-12-10",
                           "call": "Down", "vote": -6,
                           "support": 606.23, "resistance": 695.57,
                           "sell_trigger": 610.15,
                           "fundamentals": {}}}},
              open(os.path.join(tmp, "ta_latest.json"), "w"))
    json.dump({"as_of": "2026-12-10 close", "stocks": [
        {"ticker": "AAA", "name": "A Co", "close": 10, "score": 8,
         "score_tier": "Solid", "value_verdict": "cheap",
         "score_tip": "HUGE BLOB", "health_tip": "HUGE BLOB"}]},
        open(os.path.join(tmp, "dashboard_data_watchlist.json"), "w"))
    return tmp


@test
def test_ai_opinion_packet_includes_us_indices_compact():
    import ai_opinion
    tmp = _ai_opinion_fixture()
    packet = ai_opinion.build_packet("us", base=tmp)
    assert packet["tickers"] == ["AAA", "BBB", "SPY", "QQQ"], \
        packet["tickers"]
    assert "HUGE BLOB" not in json.dumps(packet)
    aaa, bbb, spy, qqq = packet["stocks"]
    assert aaa["ta"]["call"] == "Down"
    assert aaa["ta"]["warning"] == "weekly bearish"
    assert aaa["fundamentals"]["score"] == 8
    assert "insufficient" in bbb["data_note"]
    assert spy["ta"]["call"] == "Down"
    assert spy["price"] == 703.5
    assert "no company fundamentals" in spy["data_note"]
    assert qqq["ta"]["call"] == "Down"
    assert "what would change the verdict" in packet["instructions"]


@test
def test_ai_opinion_packet_carries_full_price_action():
    # John, 2026-12-11: weekly+daily structure/candle/chart/gap/
    # divergence/FVG both sides in the packet, and instructions
    # requiring the strongest opposing evidence be named.
    import ai_opinion
    tmp = _ai_opinion_fixture()
    path = os.path.join(tmp, "ta_latest.json")
    ta = json.load(open(path))
    ta["stocks"]["AAA"]["timeframes"] = {
        "weekly": {
            "structure": "HH/HL", "structure_flip": True,
            "candle_pattern": {"kind": "shooting_star", "dir": -1,
                               "vol_ratio": 1.4, "scored": True},
            "chart_pattern": {"kind": "double_top",
                              "neckline": 11.5, "fresh_break": False,
                              "scored": False},
            "gap": {"dir": "up", "held": True, "size_atr": 0.8,
                    "scored": True},
            "divergence": "bearish",
            "fvg": {"below": {"low": 8.0, "high": 8.6,
                              "partial": False, "filled_pct": 0,
                              "bars_ago": 3},
                    "above": {"low": 12.4, "high": 13.1,
                              "partial": True, "filled_pct": 31,
                              "bars_ago": 9},
                    "below_virgin": None,
                    "above_virgin": {"low": 15.0, "high": 16.0,
                                     "partial": False,
                                     "filled_pct": 0,
                                     "bars_ago": 40}}},
        "daily": {
            "structure": "LH/LL",
            "candle_pattern": {"kind": "bearish_engulfing",
                               "dir": -1, "vol_ratio": 0.82,
                               "scored": False},
            "chart_pattern": None, "gap": None,
            "divergence": None,
            "fvg": {"below": None, "above": None,
                    "below_virgin": None, "above_virgin": None}}}
    json.dump(ta, open(path, "w"))
    packet = ai_opinion.build_packet("us", base=tmp)
    pa = packet["stocks"][0]["price_action"]
    w, d = pa["weekly"], pa["daily"]
    assert w["structure"] == "HH/HL" and w["structure_flip"] is True
    assert w["candle"] == {"kind": "shooting_star",
                           "volume_confirmed": True}, w["candle"]
    assert w["chart_pattern"]["kind"] == "double_top"
    assert w["chart_pattern"]["neckline"] == 11.5
    assert w["chart_pattern"]["fresh_break"] is False
    assert w["gap"] == {"dir": "up", "held": True, "size_atr": 0.8,
                        "volume_confirmed": True}, w["gap"]
    assert w["divergence"] == "bearish"
    assert w["fvg"]["below"]["virgin"] is True
    assert w["fvg"]["above"]["filled_pct"] == 31
    assert "virgin" not in w["fvg"]["above"]
    assert w["fvg"]["above_virgin"]["low"] == 15.0
    assert d["structure"] == "LH/LL"
    assert d["candle"]["volume_confirmed"] is False
    assert "chart_pattern" not in d and "fvg" not in d
    # No-data name: no price_action block invented.
    assert "price_action" not in packet["stocks"][1]
    assert "strongest evidence AGAINST" in packet["instructions"]


@test
def test_ai_opinion_store_validation_and_ledger_dedupe():
    import ai_opinion
    tmp = _ai_opinion_fixture()
    good = {"opinions": {
        "AAA": {"verdict": "hold", "conviction": "medium",
                "reason": "Cheap but downtrend. Buy above 12, "
                          "sell below 9.5.", "risk": "trend"},
        "BBB": {"verdict": "hold", "reason": "No data yet."},
        "SPY": {"verdict": "sell", "conviction": "medium",
                "reason": "All timeframes bearish. "
                          "Sell below 686.75.", "risk": "washout"},
        "QQQ": {"verdict": "sell", "conviction": "medium",
                "reason": "All timeframes bearish. "
                          "Sell below 610.15.", "risk": "washout"}}}
    feed = ai_opinion.store("us", good, base=tmp,
                            generated_date="2026-12-11")
    assert feed["opinions"]["AAA"]["price"] == 10
    assert feed["as_of"] == "2026-12-10"
    # Re-store same date: ledger replaces, never duplicates.
    ai_opinion.store("us", good, base=tmp, generated_date="2026-12-11")
    lines = open(os.path.join(tmp, "ai_opinions.jsonl")).readlines()
    assert len(lines) == 4, lines
    # Missing / unknown / empty reason reject, prior feed preserved.
    before = open(os.path.join(
        tmp, "dashboard_data_ai_opinion.json")).read()
    for bad in ({"opinions": {"AAA": good["opinions"]["AAA"]}},
                {"opinions": {**good["opinions"],
                              "ZZZ": {"verdict": "buy",
                                      "reason": "x"}}},
                {"opinions": {"AAA": {"verdict": "buy", "reason": " "},
                              "BBB": good["opinions"]["BBB"]}},
                {"opinions": {"AAA": {"verdict": "maybe",
                                      "reason": "x"},
                              "BBB": good["opinions"]["BBB"]}}):
        try:
            ai_opinion.store("us", bad, base=tmp,
                             generated_date="2026-12-18")
            raise AssertionError(f"accepted bad input {bad}")
        except ValueError:
            pass
    assert open(os.path.join(
        tmp, "dashboard_data_ai_opinion.json")).read() == before


@test
def test_ai_opinion_empty_feed_and_freshness_grace():
    import ai_opinion
    import feed_freshness as ff
    tmp = tempfile.mkdtemp()
    assert ai_opinion.ensure_empty("cn", base=tmp) is True
    assert ai_opinion.ensure_empty("cn", base=tmp) is False
    feed = json.load(open(os.path.join(
        tmp, "dashboard_data_cn_ai_opinion.json")))
    assert feed == {"region": "cn", "generated_date": None,
                    "as_of": None, "opinions": {}}
    exp = [("dashboard_data_cn_ai_opinion.json", 10,
            "generated_date", "2026-12-11")]
    # Before first Friday: no false alert. After: stale.
    assert ff.check(today=date(2026, 12, 10), base=tmp,
                    expected=exp) == []
    assert ff.check(today=date(2026, 12, 12), base=tmp,
                    expected=exp)


# ------------------------------------------------- CMF quiet tells
@test
def test_cmf_quiet_distribution_boundaries():
    """§25 exact mirror: distributing iff CMF < 0 and ret20 >= 0;
    accumulating iff CMF > 0 and ret20 <= 0 (flat counts for both
    signs, never both at once)."""
    import ta_watchlist as tw
    assert tw.cmf_quiet_flags(-0.01, 0.0) == (False, True)
    assert tw.cmf_quiet_flags(-0.01, 2.5) == (False, True)
    assert tw.cmf_quiet_flags(-0.01, -0.1) == (False, False)
    assert tw.cmf_quiet_flags(0.0, 2.5) == (False, False)
    assert tw.cmf_quiet_flags(0.01, 2.5) == (False, False)
    assert tw.cmf_quiet_flags(0.01, 0.0) == (True, False)
    assert tw.cmf_quiet_flags(None, 2.5) == (False, False)
    assert tw.cmf_quiet_flags(-0.01, None) == (False, False)


@test
def test_cmf_distribution_backfill_no_lookahead_idempotent():
    """Backfill truncates at as_of (future bars cannot flip the
    label), preserves scored fields, and re-running is a no-op."""
    import cmf_distribution_backfill as bf
    import pandas as pd
    idx = pd.bdate_range("2026-11-02", periods=30)
    # 21 flat bars closing at lows (CMF -1, ret20 0 -> distributing),
    # then a crash after as_of that must not change the label.
    closes = [100.0] * 21 + [50.0] * 9
    df = pd.DataFrame(
        {"Open": closes, "High": [c + 1 for c in closes],
         "Low": closes, "Close": closes,
         "Volume": [1000.0] * 30}, index=idx)
    as_of = idx[20].date().isoformat()
    rows = [{"ticker": "AAA", "as_of": as_of, "scored": True,
             "move_5d_pct": -2.0, "correct": True},
            {"ticker": "BBB", "as_of": as_of, "scored": False}]
    counts = bf.apply_to_records(rows, {"AAA": df})
    assert rows[0]["cmf_distributing"] is True, rows
    assert rows[1]["cmf_distributing"] is None, rows
    assert rows[0]["move_5d_pct"] == -2.0
    assert rows[0]["correct"] is True
    snapshot = copy.deepcopy(rows)
    bf.apply_to_records(rows, {"AAA": df})
    assert rows == snapshot
    assert counts["True"] == 1 and counts["None"] == 1


# -------------------------------------- momentum/sector/insider/AI score
@test
def test_momentum_formula_boundaries_sideways_backfill():
    import momentum_strength as ms
    # Boundary norms via bias-only weekly + opposing daily bias mixes
    # are awkward; assert thresholds through direct norm cases by
    # constructing score/available from one timeframe inputs.
    assert ms.momentum_strength("Sideways", {}) == (None, None)
    tf = {"weekly": {"bias": "Bullish", "macd_hist": 1,
                     "kdj_k": 70, "kdj_d": 50, "rsi": 75}}
    assert ms.from_timeframes("Up", tf) == (1.0, 5)
    assert ms.from_timeframes(
        "Down", {"daily": {"bias": "Bearish"}}) == (1.0, 5)
    # Norm exactly .65/.45/.30/.15 from RSI-only weekly:
    # clamp((rsi-50)/25)=norm.
    for norm, icons in ((0.65, 5), (0.45, 4), (0.30, 3),
                        (0.16, 2), (0.15, 1)):
        got = ms.momentum_strength(
            "Up", rsi={"weekly": 50 + 25 * norm})
        assert got == (round(norm, 4), icons), got
    rows = [{"ticker": "AAA", "call": "Up", "scored": True,
             "correct": True,
             "snapshot": {"biases": {"weekly": "Bullish"},
                          "macd_hist_sign": {"weekly": 1},
                          "kdj": {"weekly": {"k": 70, "d": 50}},
                          "rsi": {"weekly": 75}}},
            {"ticker": "BBB", "call": "Sideways", "scored": False,
             "snapshot": {}}]
    for r in rows:
        ms.apply_to_record(r, source="snapshot")
    assert rows[0]["momentum_icons"] == 5 and rows[0]["correct"]
    assert rows[1]["momentum_icons"] is None
    snap = copy.deepcopy(rows)
    for r in rows:
        ms.apply_to_record(r, source="snapshot")
    assert rows == snap

@test
def test_sector_rs_mapping_math_cn_null():
    import sector_rs
    assert sector_rs.benchmark_for_sector("Technology") == "XLK"
    assert sector_rs.benchmark_for_sector("Financial Services") == "XLF"
    assert sector_rs.benchmark_for_sector("Unknown") is None
    assert sector_rs.benchmark_for_sector("Technology", "cn") is None
    dates = [f"2026-01-{i + 1:02d}" for i in range(28)] + \
            [f"2026-02-{i + 1:02d}" for i in range(28)] + \
            [f"2026-03-{i + 1:02d}" for i in range(20)]
    stock = [(d, 100.0) for d in dates[:-1]] + [(dates[-1], 110.0)]
    bench = [(d, 100.0) for d in dates]
    pct, rising = sector_rs.compute_sector_rs(stock, bench)
    assert pct == 10.0 and rising is True
    # No-lookahead truncation before the jump.
    pct2, _ = sector_rs.compute_sector_rs(
        stock, bench, as_of=dates[-2])
    assert pct2 == 0.0
    rec = {}
    sector_rs.attach_sector_rs(rec, {"sector": "Technology"},
                               stock, bench, region="cn")
    assert rec == {"sector_benchmark": None, "sector_rs_pct": None,
                   "sector_rs_rising": None}
    assert sector_rs.state_of(1, True) == "leader"
    assert sector_rs.state_of(-10, False) == "laggard"


@test
def test_insider_avg_math_zero_and_cache_version():
    import bollinger_scan as bs
    import pandas as pd
    # Cache kind versioned so old dicts cannot hide new fields.
    src = open(os.path.join(STOCKS, "bollinger_scan.py")).read()
    assert '"dollars_v2"' in src
    orig = bs.yf.Ticker
    class Fake:
        insider_transactions = pd.DataFrame([
            {"Start Date": date.today(), "Text": "Purchase at price",
             "Shares": 100, "Value": 1000},
            {"Start Date": date.today(), "Text": "Purchase at price",
             "Shares": 300, "Value": 6000},
            {"Start Date": date.today(), "Text": "Sale at price",
             "Shares": 50, "Value": 1000}])
    bs.yf.Ticker = lambda sym: Fake()
    try:
        out = bs._fetch_insider_dollars_live("AAA")
    finally:
        bs.yf.Ticker = orig
    assert out["insider_buy_shares_3m"] == 400
    assert out["insider_avg_buy_price_3m"] == 17.5
    assert out["insider_avg_sell_price_3m"] == 20.0
    class Empty:
        insider_transactions = pd.DataFrame([
            {"Start Date": date(2020, 1, 1), "Text": "Purchase",
             "Shares": 1, "Value": 1}])
    bs.yf.Ticker = lambda sym: Empty()
    try:
        out = bs._fetch_insider_dollars_live("AAA")
    finally:
        bs.yf.Ticker = orig
    assert out["insider_avg_buy_price_3m"] is None
    assert out["insider_buy_shares_3m"] == 0


@test
def test_ai_material_detector_partial_and_triggers():
    import ai_opinion
    tmp = _ai_opinion_fixture()
    good = {"opinions": {
        "AAA": {"verdict": "hold", "conviction": "medium",
                "reason": "Cheap but down. Buy above 12.",
                "buy_trigger": 12, "sell_invalidation": 9.5},
        "BBB": {"verdict": "hold", "reason": "No data."},
        "SPY": {"verdict": "sell", "conviction": "medium",
                "reason": "All timeframes bearish.",
                "buy_trigger": 763.04, "sell_invalidation": 763.04},
        "QQQ": {"verdict": "sell", "conviction": "medium",
                "reason": "All timeframes bearish.",
                "buy_trigger": 695.57, "sell_invalidation": 695.57}}}
    ai_opinion.store("us", good, base=tmp, generated_date="2026-12-11")
    packet = ai_opinion.build_packet("us", base=tmp)
    assert packet["stocks"][0]["prior_opinion"]["buy_trigger"] == 12
    # Move price through trigger + flip TA call in current packet.
    packet["stocks"][0]["price"] = 12.5
    packet["stocks"][0]["ta"]["call"] = "Up"
    det = ai_opinion.detect_material("us", base=tmp, packet=packet)
    assert det["tickers"] == ["AAA"], det
    assert any("price_crossed_buy_trigger" in r
               for r in det["affected"][0]["reasons"])
    assert any("ta_call_changed" in r
               for r in det["affected"][0]["reasons"])
    feed = ai_opinion.store_partial(
        "us", {"opinions": {"AAA": {
            "verdict": "buy", "reason": "Trigger crossed.",
            "buy_trigger": 13}}}, ["AAA"], base=tmp,
        updated_date="2026-12-14", reason="material_change")
    assert feed["generated_date"] == "2026-12-11"
    assert feed["opinions"]["AAA"]["updated_date"] == "2026-12-14"
    assert feed["opinions"]["BBB"]["verdict"] == "hold"
    rows = [json.loads(l) for l in
            open(os.path.join(tmp, "ai_opinions.jsonl"))]
    assert len(rows) == 5
    # Exact affected coverage + positive finite triggers.
    for bad, tickers in (
            ({"opinions": {}}, ["AAA"]),
            ({"opinions": {"AAA": {"verdict": "buy", "reason": "x",
                                   "buy_trigger": 0}}}, ["AAA"]),
            ({"opinions": {"ZZZ": {"verdict": "buy",
                                   "reason": "x"}}}, ["ZZZ"])):
        try:
            ai_opinion.store_partial("us", bad, tickers, base=tmp)
            raise AssertionError("accepted bad partial")
        except ValueError:
            pass


@test
def test_ai_opinion_indices_detector_and_scoring_exclusion():
    import ai_opinion
    tmp = _ai_opinion_fixture()
    good = {"opinions": {
        "AAA": {"verdict": "hold", "reason": "Cheap but down."},
        "BBB": {"verdict": "hold", "reason": "No data."},
        "SPY": {"verdict": "sell", "conviction": "medium",
                "reason": "All timeframes bearish.",
                "buy_trigger": 763.04, "sell_invalidation": 763.04},
        "QQQ": {"verdict": "sell", "conviction": "medium",
                "reason": "All timeframes bearish.",
                "buy_trigger": 695.57, "sell_invalidation": 695.57}}}
    ai_opinion.store("us", good, base=tmp, generated_date="2026-12-11")
    # Unchanged packet: indices carry no trader flag / no earnings /
    # no estimate revisions, and must not trip the detector.
    det = ai_opinion.detect_material("us", base=tmp)
    assert det["tickers"] == [], det
    # Flip SPY's TA call: detector flags SPY only.
    packet = ai_opinion.build_packet("us", base=tmp)
    for s in packet["stocks"]:
        if s["ticker"] == "SPY":
            s["ta"]["call"] = "Up"
    det = ai_opinion.detect_material("us", base=tmp, packet=packet)
    assert det["tickers"] == ["SPY"], det
    assert any("ta_call_changed" in r
               for r in det["affected"][0]["reasons"])
    # Scoring excludes index opinions entirely (SPY vs SPY is
    # meaningless), even when price series exist.
    series = {"SPY": [("2026-12-10", 703.5),
                      ("2026-12-11", 700.0)],
              "QQQ": [("2026-12-10", 632.6),
                      ("2026-12-11", 630.0)]}
    result = ai_opinion.score_all(base=tmp, series=series)
    assert [o["ticker"] for o in result["opinions"]] == ["AAA", "BBB"], \
        result["opinions"]


@test
def test_ai_opinion_cn_indices_packet_store_and_partial_add():
    # John, 2026-12-11: CN index pair judged like SPY/QQQ.
    import ai_opinion
    tmp = tempfile.mkdtemp()
    json.dump({"tickers": ["600000.SS"]},
              open(os.path.join(tmp, "watchlist_cn.json"), "w"))
    stocks = {}
    for tk, price in (("600000.SS", 10.0), ("000001.SS", 3800.0),
                      ("399001.SZ", 12000.0)):
        stocks[tk] = {"ticker": tk, "status": "ok", "price": price,
                      "as_of": "2026-12-11", "call": "Down",
                      "vote": -6, "support": price * 0.95,
                      "resistance": price * 1.05,
                      "sell_trigger": price * 0.97,
                      "fundamentals": {}}
    json.dump({"as_of": "2026-12-11", "run_date": "2026-12-11",
               "market_regime": {"000001.SS": "Down",
                                 "399001.SZ": "Down"},
               "macro": {"line": "Macro: test"}, "warnings": [],
               "stocks": stocks},
              open(os.path.join(tmp, "ta_latest_cn.json"), "w"))
    json.dump({"as_of": "2026-12-11 close", "stocks": [
        {"ticker": "600000.SS", "name": "Bank", "close": 10}]},
        open(os.path.join(tmp, "dashboard_data_cn_watchlist.json"),
             "w"))
    packet = ai_opinion.build_packet("cn", base=tmp)
    assert packet["tickers"] == ["600000.SS", "000001.SS",
                                 "399001.SZ"], packet["tickers"]
    idx = packet["stocks"][1]
    assert "no company fundamentals" in idx["data_note"]
    assert "reason_zh" in packet["instructions"]
    op = lambda r, z: {"verdict": "sell", "conviction": "medium",
                       "reason": r, "reason_zh": z,
                       "risk": "bounce", "risk_zh": "反弹"}
    # Friday store before indices existed: watchlist only, via a
    # feed written directly, then partial-add the two indices —
    # generated_date and the watchlist opinion must survive.
    feed = {"region": "cn", "generated_date": "2026-12-11",
            "as_of": "2026-12-11",
            "opinions": {"600000.SS": {
                "verdict": "hold", "reason": "Cheap but down.",
                "reason_zh": "便宜但下跌。", "price": 10.0,
                "as_of": "2026-12-11",
                "updated_date": "2026-12-11",
                "update_reason": "friday_refresh",
                "context": {"ta_call": "Down", "price": 10.0}}}}
    json.dump(feed, open(os.path.join(
        tmp, "dashboard_data_cn_ai_opinion.json"), "w"))
    out = ai_opinion.store_partial(
        "cn", {"opinions": {
            "000001.SS": op("Down regime.", "下跌趋势。"),
            "399001.SZ": op("Down regime.", "下跌趋势。")}},
        ["000001.SS", "399001.SZ"], base=tmp,
        updated_date="2026-12-11", reason="index_opinions_added")
    assert out["generated_date"] == "2026-12-11"
    assert set(out["opinions"]) == {"600000.SS", "000001.SS",
                                    "399001.SZ"}
    assert out["opinions"]["600000.SS"]["verdict"] == "hold"
    # Full store now demands all three; missing index rejects.
    try:
        ai_opinion.store("cn", {"opinions": {
            "600000.SS": op("Down.", "下跌。")}}, base=tmp)
        raise AssertionError("accepted missing CN indices")
    except ValueError:
        pass
    # Scoring excludes CN index opinions (vs 510300.SS benchmark).
    ai_opinion.append_ledger(
        "cn", "2026-12-11", "2026-12-11",
        {"600000.SS": dict(feed["opinions"]["600000.SS"])}, base=tmp)
    series = {"600000.SS": [("2026-12-11", 10.0),
                            ("2026-12-14", 9.5)]}
    result = ai_opinion.score_all(base=tmp, series=series)
    assert [o["ticker"] for o in result["opinions"]] == \
        ["600000.SS"], result["opinions"]


@test
def test_ai_headline_line_tier0_only_and_never_raises():
    import ai_opinion
    cands = [
        {"title": "AAA cuts guidance, old story", "provider": "Reuters",
         "pubDate": "2026-12-08T10:00:00+00:00", "tier": 0},
        {"title": "AAA cuts guidance, new story", "provider": "Reuters",
         "pubDate": "2026-12-10T10:00:00+00:00", "tier": 0},
        {"title": "AAA mentioned, no impact", "provider": "X",
         "pubDate": "2026-12-10T11:00:00+00:00", "tier": 1},
        # Tier-0 but the title names another company (summary-only
        # mention, e.g. a Heico story naming Boeing): not a headline
        # about this ticker, since the packet shows the title only.
        {"title": "ZZZ cuts guidance sharply", "provider": "Reuters",
         "pubDate": "2026-12-10T12:00:00+00:00", "tier": 0},
    ]
    # Most recent tier-0 wins; tier-1 never qualifies.
    line = ai_opinion.headline_line(
        "AAA", "A Co", fetch_fn=lambda t, n: cands)
    assert line == "Dec 10 · Reuters: AAA cuts guidance, new story", line
    assert ai_opinion.headline_line(
        "AAA", "A Co",
        fetch_fn=lambda t, n: cands[2:]) is None
    assert ai_opinion.headline_line(
        "AAA", "A Co", fetch_fn=lambda t, n: []) is None
    def boom(t, n):
        raise RuntimeError("yahoo down")
    assert ai_opinion.headline_line("AAA", "A Co", fetch_fn=boom) is None


@test
def test_ai_headline_packet_flag_only_and_off_by_default():
    import ai_opinion
    tmp = _ai_opinion_fixture()

    def stub(t, n):
        if t == "AAA":
            return [{"title": "AAA cuts guidance", "provider": "Reuters",
                     "pubDate": "2026-12-10T10:00:00+00:00", "tier": 0}]
        return []
    packet = ai_opinion.build_packet("us", base=tmp, headlines=True,
                                     headline_fetch=stub)
    assert packet.get("headlines_checked") is True
    by_tk = {s["ticker"]: s for s in packet["stocks"]}
    assert by_tk["AAA"]["headline"] == \
        "Dec 10 · Reuters: AAA cuts guidance"
    assert "headline" not in by_tk["BBB"]
    assert "headline" not in by_tk["SPY"]
    assert "never overrides TA/fundamentals" in packet["instructions"]
    # Default build: no fetch, no headline keys, no flag.
    plain = ai_opinion.build_packet("us", base=tmp)
    assert plain.get("headlines_checked") is None
    assert '"headline":' not in json.dumps(plain)
    assert "never overrides" not in plain["instructions"]


@test
def test_ai_packet_audit_fields_carried():
    """Packet audit (John, 2026-12-11): every judgment-relevant
    on-disk field the packet used to drop is now carried — short
    level, health legs, own-history P/E, earnings surprises,
    margins/R40, FV inputs, leverage/coverage, opp/trap counts,
    analyst breadth, market cap, put/call, band levels, weekly
    KDJ, RS direction/state, monthly MACD, alignment breadth,
    bandwidth rank, trigger danger, trader note, macro notes,
    major changes, near/confluent Fib, FVG below, buyback flag,
    insider average bought price, implied move. Tip blobs stay out.
    """
    import ai_opinion
    tmp = _ai_opinion_fixture()
    ta_path = os.path.join(tmp, "ta_latest.json")
    ta = json.load(open(ta_path))
    ta["major_changes"] = [{"ticker": "AAA",
                            "changes": ["Call Up → Down"]}]
    aaa = ta["stocks"]["AAA"]
    aaa.update({
        "short_pct": 5.5, "days_to_cover": 3.2,
        "trader_note": "SELL setup: reward 1.3x",
        "monthly_macd_up": True,
        "align_breadth_up": 2, "align_breadth_down": 0,
        "bw_pct_rank_1y": 88.8, "rs_dir": "rising",
        "rs_state": "leader", "macro_notes": ["Rates tailwind"],
        "timeframes": {
            "daily": {"kdj_k": 30, "kdj_d": 35, "kdj_j": 20},
            "weekly": {"kdj_k": 20, "kdj_d": 25, "kdj_j": 10}},
        "hl": {"trigger_danger": True,
               "j_extreme": {"weekly": "os", "daily": None},
               "fvg": {"daily": {"below": {"low": 8.0, "high": 8.5}},
                       "weekly": {"below": None}}},
        "fib": {"daily": {"level": 11.0, "kind": "resistance",
                          "near": True, "confluent": False},
                "weekly": {"level": 12.0, "kind": "resistance",
                           "near": False, "confluent": False}},
        "options": {"put_wall": {"strike": 9.0, "oi_share": 0.02,
                                 "oi_extreme": False},
                    "call_wall": {"strike": 12.0, "oi_share": 0.03,
                                  "oi_extreme": False},
                    "max_pain": 10.0, "thin": False,
                    "implied_move": {"pct": 6.5,
                                     "expiry": "2026-12-18",
                                     "strike": 10.0, "straddle": 0.65}},
    })
    json.dump(ta, open(ta_path, "w"))
    wl_path = os.path.join(tmp, "dashboard_data_watchlist.json")
    wl = json.load(open(wl_path))
    wl["stocks"][0].update({
        "health_dots": ["g", "a", "r", "g", None, "g", "r"],
        "pe15y": 20.0, "pe15y_vs": -15,
        "earn_surprise": [5.0, -2.0, 8.0],
        "ebitda_margin": 30.0, "margin_trend": 2.5,
        "rule40": 45.0, "rule40_fcf": 40.0,
        "fair_pe": 18.0, "fv_growth": 12.0, "peg_read": 1.2,
        "debt_to_equity": 0.5, "int_coverage": 8.0,
        "runway_years": 3.5, "shares_3y": -1.5,
        "opp_count": 2, "trap_count": 0,
        "analyst_count": 25, "analyst_mean": 2.0,
        "market_cap": 50000000000, "put_call": 1.25,
        "lower": 8.5, "upper": 14.0, "dist_to_lower_pct": -5.0,
        "day_change_pct": -1.2, "buyback": True,
        "insider_avg_buy_price_3m": 9.5,
        "insider_buy_dollars_3m": 2000000,
        "short_pct": 5.4, "days_to_cover": 3.0})
    json.dump(wl, open(wl_path, "w"))
    with open(os.path.join(tmp, "short_interest_history.jsonl"),
              "w") as f:
        for d, sp in (("2026-09-15", 4.0), ("2026-10-15", 4.5),
                      ("2026-12-10", 5.5)):
            f.write(json.dumps({"date": d, "ticker": "AAA",
                                "short_pct": sp}) + "\n")
    packet = ai_opinion.build_packet("us", base=tmp)
    by_tk = {s["ticker"]: s for s in packet["stocks"]}
    a = by_tk["AAA"]
    assert "HUGE BLOB" not in json.dumps(packet)
    assert a["day_change_pct"] == -1.2
    assert a["ta"]["trader_note"] == "SELL setup: reward 1.3x"
    assert a["ta"]["monthly_macd_up"] is True
    assert a["ta"]["align_breadth_up"] == 2
    assert a["ta"]["align_breadth_down"] == 0
    assert a["ta"]["bw_pct_rank_1y"] == 88.8
    assert a["ta"]["trigger_danger"] is True
    assert a["ta"]["macro_notes"] == ["Rates tailwind"]
    assert a["ta"]["changes"] == ["Call Up → Down"]
    assert a["levels"]["fib_61_8"] == {"level": 11.0,
                                       "kind": "resistance"}
    assert a["levels"]["fvg_below"] == {"low": 8.0, "high": 8.5}
    assert a["levels"]["bollinger_lower"] == 8.5
    assert a["levels"]["bollinger_upper"] == 14.0
    assert a["levels"]["dist_to_lower_pct"] == -5.0
    assert a["momentum"]["kdj_weekly_k"] == 20
    assert a["momentum"]["kdj_weekly_j"] == 10
    assert a["momentum"]["j_extreme"] == {"weekly": "os"}
    assert a["flow"]["rs_dir"] == "rising"
    assert a["flow"]["rs_state"] == "leader"
    assert a["options"]["implied_move_pct"] == 6.5
    assert a["options"]["implied_move_expiry"] == "2026-12-18"
    assert a["options"]["implied_move_strike"] == 10.0
    fu = a["fundamentals"]
    assert fu["health_dots"] == ["g", "a", "r", "g", None, "g", "r"]
    assert fu["pe15y"] == 20.0 and fu["pe15y_vs"] == -15
    assert fu["earn_surprise"] == [5.0, -2.0, 8.0]
    assert fu["ebitda_margin"] == 30.0 and fu["rule40"] == 45.0
    assert fu["fair_pe"] == 18.0 and fu["peg_read"] == 1.2
    assert fu["debt_to_equity"] == 0.5 and fu["int_coverage"] == 8.0
    assert fu["runway_years"] == 3.5 and fu["shares_3y_pct"] == -1.5
    assert fu["opp_count"] == 2 and fu["trap_count"] == 0
    assert fu["analyst_count"] == 25 and fu["analyst_mean"] == 2.0
    assert fu["market_cap_b"] == 50.0 and fu["put_call_ratio"] == 1.25
    assert "buyback" in fu["flags"]
    ho = a["holders"]
    assert ho["short_pct"] == 5.5  # TA record wins over row 5.4
    assert ho["days_to_cover"] == 3.2
    assert ho["short_pct_change_pp"] == 1.5
    assert ho["short_pct_base_date"] == "2026-09-15"
    assert ho["short_lookback_days"] == 86
    assert ho["insider_avg_buy_price_3m"] == 9.5
    assert ho["insider_buy_m_3m"] == 2.0
    # Index record: no row, no short data, no implied move — the
    # whole holders block drops out (as before this change).
    assert "short_pct" not in (by_tk["SPY"].get("holders") or {})
    assert "implied_move_pct" not in (by_tk["SPY"].get("options")
                                      or {})
    assert "health_dots" in packet["instructions"]


@test
def test_ai_short_interest_trend_rules():
    import ai_opinion
    assert ai_opinion.short_interest_trend("AAA", {}) is None
    one = {"AAA": [("2026-12-10", 5.5)]}
    assert ai_opinion.short_interest_trend("AAA", one) is None
    # Two snapshots 5 days apart: span < 14d is noise, not a trend.
    short = {"AAA": [("2026-12-05", 5.0), ("2026-12-10", 5.5)]}
    assert ai_opinion.short_interest_trend("AAA", short) is None
    # ~90d base: nearest to 90 days before the latest.
    hist = {"AAA": [("2026-09-15", 4.0), ("2026-10-15", 4.5),
                    ("2026-12-10", 5.5)]}
    tr = ai_opinion.short_interest_trend("AAA", hist)
    assert tr == {"change_pp": 1.5, "base_pct": 4.0,
                  "base_date": "2026-09-15", "lookback_days": 86}, tr
    # Earliest held is only 20 days back: use it, state the span.
    hist2 = {"AAA": [("2026-11-20", 3.0), ("2026-12-10", 5.0)]}
    tr2 = ai_opinion.short_interest_trend("AAA", hist2)
    assert tr2 == {"change_pp": 2.0, "base_pct": 3.0,
                   "base_date": "2026-11-20", "lookback_days": 20}, tr2
    assert ai_opinion.short_interest_trend("AAA", {"AAA": [
        ("not-a-date", 1.0), ("2026-12-10", 2.0)]}) is None


@test
def test_ai_market_breadth_from_synthetic_frames():
    import ai_opinion
    import pandas as pd
    tmp = tempfile.mkdtemp()
    json.dump({"tickers": ["A", "B", "C", "D"]},
              open(os.path.join(tmp, "universe.json"), "w"))
    json.dump({"tickers": []},
              open(os.path.join(tmp, "watchlist.json"), "w"))
    idx = pd.date_range("2026-10-01", periods=60, freq="B")
    closes = {
        "A": [100.0] * 59 + [101.0],   # above 50d, up
        "B": [100.0] * 59 + [99.0],    # below 50d, down
        "C": [100.0] * 60,             # on its 50d, flat
        # D: only 10 closes — counts in advance/decline, not in 50d
        "D": [float("nan")] * 50 + [50.0] * 9 + [51.0],
    }
    cols = pd.MultiIndex.from_product([["Close"], ["A", "B", "C", "D"]],
                                      names=["Price", "Ticker"])
    frame = pd.DataFrame(index=idx, columns=cols, dtype=float)
    for tk, cs in closes.items():
        frame[("Close", tk)] = cs

    def stub(chunk):
        return frame
    br = ai_opinion.market_breadth("us", base=tmp, download_fn=stub)
    assert br is not None, br
    assert br["pct_above_50d"] == 33.3, br
    assert (br["advancing"], br["declining"], br["unchanged"]) == \
        (2, 1, 1), br
    assert br["universe"] == 4 and br["with_data"] == 4
    assert br["as_of"] == str(idx[-1].date()), br
    # Coverage under half the universe: no breadth, not a crash.
    def thin(chunk):
        return frame[[("Close", "A")]]
    assert ai_opinion.market_breadth("us", base=tmp,
                                     download_fn=thin) is None
    # Packet: off by default, on with the seam.
    packet = ai_opinion.build_packet("us", base=tmp)
    assert packet.get("breadth") is None
    assert "breadth is the %" not in packet["instructions"]
    packet2 = ai_opinion.build_packet("us", base=tmp, breadth=True,
                                      breadth_fn=stub)
    assert packet2["breadth"]["pct_above_50d"] == 33.3
    assert "breadth is the %" in packet2["instructions"]


@test
def test_ta_atm_straddle_picks_nearest_priced_strike():
    import ta_watchlist as tw
    import pandas as pd
    # ATM 100: call mid 2.0 + put mid 1.5 = 3.5 (3.5% of 100).
    calls = pd.DataFrame([
        {"strike": 95, "bid": 5.0, "ask": 5.4, "lastPrice": 5.2},
        {"strike": 100, "bid": 1.9, "ask": 2.1, "lastPrice": 2.0},
        {"strike": 105, "bid": 0.4, "ask": 0.6, "lastPrice": 0.5}])
    puts = pd.DataFrame([
        {"strike": 95, "bid": 0.3, "ask": 0.5, "lastPrice": 0.4},
        {"strike": 100, "bid": 1.4, "ask": 1.6, "lastPrice": 1.5},
        {"strike": 105, "bid": 3.9, "ask": 4.1, "lastPrice": 4.0}])
    st = tw._atm_straddle(calls, puts, 100.0)
    assert st == {"strike": 100.0, "straddle": 3.5,
                  "move_pct": 3.5}, st
    # Wide spread at the ATM strike (>50% of mid): skip to the
    # next nearest priced strike (95).
    puts_wide = puts.copy()
    puts_wide.loc[puts_wide["strike"] == 100, ["bid", "ask"]] = \
        [0.1, 3.1]
    st = tw._atm_straddle(calls, puts_wide, 100.0)
    assert st["strike"] == 95.0, st
    # No live bid/ask: lastPrice fallback still prices the straddle.
    calls_np = calls.copy()
    calls_np[["bid", "ask"]] = 0.0
    st = tw._atm_straddle(calls_np, puts, 100.0)
    assert st == {"strike": 100.0, "straddle": 3.5,
                  "move_pct": 3.5}, st
    # No common strike, or no price: None, never a crash.
    assert tw._atm_straddle(
        calls, puts.assign(strike=puts["strike"] + 0.5),
        100.0) is None
    assert tw._atm_straddle(calls, puts, None) is None


@test
def test_ta_implied_move_expiry_selection():
    """Implied move (John, 2026-12-11): first pulled expiry at/after
    earnings, else nearest expiry; null when earnings is beyond the
    pulled window or the cached straddles are stale. Seeded cache —
    no network."""
    import ta_watchlist as tw
    from state_io import DatedCacheFile
    tmp = tempfile.mkdtemp()
    old_cache = tw._OPTIONS_CACHE_FILE
    try:
        cache = DatedCacheFile(os.path.join(tmp, "options_cache.json"))
        tw._OPTIONS_CACHE_FILE = cache
        key = f"AAA|{date.today().isoformat()}"
        payload = {
            "calls": [[105.0, 800.0], [110.0, 400.0]],
            "puts": [[90.0, 1000.0], [95.0, 500.0]],
            "max_pain": 100.0, "max_pain_expiry": "2026-12-11",
            "expiries": ["2026-12-11", "2026-12-18", "2026-12-24"],
            "total_oi": 2700,
            "window_days": tw.CONFIG.get("opt_window_days", 30),
            "detail": {"calls": {}, "puts": {}},
            "straddles": [
                {"expiry": "2026-12-11", "strike": 100.0,
                 "straddle": 3.0, "move_pct": 3.0},
                {"expiry": "2026-12-18", "strike": 100.0,
                 "straddle": 4.0, "move_pct": 4.0},
                {"expiry": "2026-12-24", "strike": 100.0,
                 "straddle": 5.0, "move_pct": 5.0}],
            "straddle_price": 100.0,
        }
        cache.load()[key] = payload
        # Earnings Dec 14: first expiry at/after it is Dec 18.
        out = tw.fetch_options_levels(
            "AAA", 100.0, 90.0, 110.0, 105.0,
            earnings_next="2026-12-14")
        assert out["implied_move"] == {
            "pct": 4.0, "expiry": "2026-12-18", "strike": 100.0,
            "straddle": 4.0}, out.get("implied_move")
        assert out["put_wall"]["strike"] == 90.0
        assert out["call_wall"]["strike"] == 105.0
        # No earnings date: nearest pulled expiry (Dec 11).
        out = tw.fetch_options_levels("AAA", 100.0, 90.0, 110.0, 105.0)
        assert out["implied_move"]["expiry"] == "2026-12-11"
        assert out["implied_move"]["pct"] == 3.0
        # Earnings beyond the pulled window: honest null.
        out = tw.fetch_options_levels(
            "AAA", 100.0, 90.0, 110.0, 105.0,
            earnings_next="2026-12-30")
        assert "implied_move" not in out, out
        # Same-day cache reuse at a moved price (>2%): stale, null.
        out = tw.fetch_options_levels("AAA", 105.0, 90.0, 110.0, 105.0)
        assert "implied_move" not in out, out
    finally:
        tw._OPTIONS_CACHE_FILE = old_cache


@test
def test_ta_short_snapshot_dedupes_per_ticker_date():
    import ta_watchlist as tw
    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, "short_interest_history.jsonl")
    old_path, old_keys = tw.SHORT_HISTORY, tw._SHORT_HISTORY_KEYS
    try:
        tw.SHORT_HISTORY = path
        tw._SHORT_HISTORY_KEYS = None
        assert tw.snapshot_short_interest(
            "AAA", {"short_pct": 5.5, "days_to_cover": 3.2},
            when=date(2026, 12, 11)) is True
        # Same ticker + date: deduped, no second row.
        assert tw.snapshot_short_interest(
            "AAA", {"short_pct": 5.6, "days_to_cover": 3.3},
            when=date(2026, 12, 11)) is False
        assert tw.snapshot_short_interest(
            "BBB", {"short_pct": 1.0, "days_to_cover": 1.0},
            when=date(2026, 12, 11)) is True
        assert tw.snapshot_short_interest(
            "AAA", {"short_pct": 5.7, "days_to_cover": 3.4},
            when=date(2026, 12, 12)) is True
        assert tw.snapshot_short_interest(
            "CCC", {"short_pct": None, "days_to_cover": None},
            when=date(2026, 12, 11)) is False
        lines = open(path).read().strip().split("\n")
        assert len(lines) == 3, lines
        assert json.loads(lines[0]) == {
            "date": "2026-12-11", "ticker": "AAA",
            "short_pct": 5.5, "days_to_cover": 3.2}
    finally:
        tw.SHORT_HISTORY, tw._SHORT_HISTORY_KEYS = old_path, old_keys


@test
def test_ai_scoring_definitions_exact_bars_no_double_count():
    import ai_opinion
    tmp = tempfile.mkdtemp()
    dates = [f"2026-12-{i + 1:02d}" for i in range(25)]
    series = {"AAA": [(d, 100.0) for d in dates],
              "SPY": [(d, 100.0) for d in dates]}
    series["AAA"][5] = (dates[5], 102.0)   # +2% excess at 5d
    series["AAA"][20] = (dates[20], 100.5)  # hold band at 20d
    rows = [
        {"region": "us", "ticker": "AAA", "as_of": dates[0],
         "generated_date": "2026-12-11", "verdict": "hold",
         "conviction": "low", "update_reason": "friday_refresh"},
        {"region": "us", "ticker": "AAA", "as_of": dates[0],
         "generated_date": "2026-12-11", "verdict": "buy",
         "conviction": "high", "update_reason": "material_change"}]
    with open(os.path.join(tmp, "ai_opinions.jsonl"), "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    with open(os.path.join(tmp, "ta_calls.jsonl"), "w") as f:
        f.write(json.dumps({"ticker": "AAA", "date": dates[0],
                            "call": "Down"}) + "\n")
    result = ai_opinion.score_all(base=tmp, series=series)
    assert len(result["opinions"]) == 1  # same ticker/date deduped
    op = result["opinions"][0]
    assert op["verdict"] == "buy"
    assert op["scores"]["5"]["hit"] is True
    assert op["scores"]["5"]["rule_hit"] is False
    assert op["scores"]["20"]["excess_pct"] == 0.5
    # Missing exact benchmark exit bar -> pending, no stale fill.
    broken = {"AAA": series["AAA"],
              "SPY": [x for x in series["SPY"] if x[0] != dates[5]]}
    scored = ai_opinion.score_opinion(op, broken)
    assert scored["5"] is None
    assert ai_opinion._hit("sell", -0.1)
    assert ai_opinion._hit("hold", 1.0)
    assert not ai_opinion._hit("hold", 1.01)



# ------------------------------------------------------- level strength
def _level_frame(rows):
    """Daily OHLC frame from (high, low, close) rows."""
    import pandas as pd
    idx = pd.bdate_range("2026-01-05", periods=len(rows))
    return pd.DataFrame(
        {"Open": [c for _h, _l, c in rows],
         "High": [h for h, _l, _c in rows],
         "Low": [l for _h, l, _c in rows],
         "Close": [c for _h, _l, c in rows],
         "Volume": [1000] * len(rows)}, index=idx)


def _weekly_frame(closes, start="2023-01-02", spread=0.01):
    import pandas as pd
    idx = pd.date_range(start, periods=len(closes), freq="W-MON")
    opens = [closes[0]] + list(closes[:-1])
    return pd.DataFrame(
        {"Open": opens,
         "High": [c * (1 + spread) for c in closes],
         "Low": [c * (1 - spread) for c in closes],
         "Close": closes, "Volume": [1000] * len(closes)},
        index=idx)


@test
def test_shelf_range_bounds():
    """Shelf S/R (John, 2026-12-11): a wide current consolidation
    reads as range bounds, interior shelves are not S/R."""
    import sr_levels
    closes = [65 + i * 0.25 for i in range(60)]           # to ~80
    closes += [80, 74, 68, 62, 60, 64, 70, 76] * 8        # 64w range
    closes = closes[:182] + [70.0]
    price = closes[-1]
    wk = _weekly_frame(closes)
    as_of = (wk.index[-1] + __import__("pandas").Timedelta(days=7)
             ).date().isoformat()
    sr = sr_levels.compute(wk, None, price, as_of)
    assert sr is not None and sr["mode"] == "range", sr
    assert sr["support"]["kind"] == "range lower bound", sr
    assert sr["resistance"]["kind"] == "range upper bound", sr
    assert sr["support"]["center"] < 66, sr["support"]
    assert sr["resistance"]["center"] > 74, sr["resistance"]


@test
def test_shelf_gap_resistance_and_broken():
    """Unfilled weekly gap overhead is resistance (gap edge);
    a support shelf price closed through is labeled broken."""
    import sr_levels
    closes = [100.0] * 150
    wk = _weekly_frame(closes)
    # gap down week: open 92 after 100 close, then decline to 80
    import pandas as pd
    tail = pd.DataFrame(
        {"Open": [92.0, 92.0, 88.0, 84.0, 80.0, 80.5],
         "High": [93.0, 89.0, 85.0, 81.0, 81.0, 82.0],
         "Low": [91.0, 87.0, 83.0, 79.0, 79.0, 80.0],
         "Close": [92.0, 88.0, 84.0, 80.0, 80.5, 81.0],
         "Volume": [1000] * 6},
        index=pd.date_range(wk.index[-1] + pd.Timedelta(days=7),
                            periods=6, freq="W-MON"))
    wk = pd.concat([wk, tail])
    as_of = (wk.index[-1] + pd.Timedelta(days=7)).date().isoformat()
    sr = sr_levels.compute(wk, None, 81.0, as_of)
    assert sr["resistance"] is not None, sr
    assert sr["resistance"]["kind"] == "gap", sr["resistance"]
    assert abs(sr["resistance"]["center"] - 92.0) < 1.0, sr


@test
def test_shelf_band_gate():
    """Bands are S/R only when the middle band is flat+neutral."""
    import pandas as pd
    import sr_levels
    flat = pd.Series([100.0 + (i % 5) for i in range(60)])
    st = sr_levels.mid_band_state(flat, 102.0, 8)
    assert st["qualifies"], st
    trend = pd.Series([100.0 + i * 2 for i in range(60)])
    st = sr_levels.mid_band_state(trend, float(trend.iloc[-1]), 8)
    assert not st["qualifies"], st


@test
def test_shelf_monthly_extension():
    """Side with no qualifying weekly level extends to monthly
    shelves, marked monthly with age (NOW double-bottom shape)."""
    import pandas as pd
    import sr_levels
    # Weekly: shelf ~120, long decline to 75, bounce to 110.
    # No decent weekly support below (single low pivot, ATL too
    # far to be a candidate).
    closes = [120.0, 122.0, 118.0, 121.0] * 10
    closes += [118 - i * 0.8 for i in range(80)]         # to ~55
    closes += [56 + i * 1.35 for i in range(41)]         # to ~110
    wk = _weekly_frame(closes, start="2022-09-26")
    price = closes[-1]
    as_of = (wk.index[-1] + pd.Timedelta(days=7)).date().isoformat()
    # Monthly: double bottom lows ~60 Nov-2022/Jan-2023.
    midx = pd.date_range("2018-01-01", periods=107, freq="MS")
    mclose = [120.0] * len(midx)
    mlow = [115.0] * len(midx)
    for i, ts in enumerate(midx):
        ym = ts.strftime("%Y-%m")
        if ym in ("2022-11", "2023-01"):
            mlow[i] = 60.0
            mclose[i] = 60.5
        elif ym == "2023-02":
            mlow[i] = 62.0
            mclose[i] = 60.2
        elif ts.year == 2022 and ts.month <= 10:
            mlow[i] = 68.0
            mclose[i] = 72.0
        elif ts.year == 2023 and ts.month <= 6:
            mlow[i] = 78.0 + ts.month * 4.0
            mclose[i] = 85.0 + ts.month * 4.0
    mopen = [mclose[0]] + mclose[:-1]
    mdf = pd.DataFrame(
        {"Open": mopen, "High": [c * 1.02 for c in mclose],
         "Low": mlow, "Close": mclose,
         "Volume": [1000] * len(midx)}, index=midx)
    sr = sr_levels.compute(wk, mdf, price, as_of)
    sup = sr["support"]
    assert sup is not None and sup["monthly"], sr
    assert 58 < sup["center"] < 64, sup
    assert sup["age_years"] and sup["age_years"] > 2.5, sup
    assert sr["resistance"] is not None
    assert not sr["resistance"]["monthly"], sr
    # Extension off: no monthly level appears.
    sr2 = sr_levels.compute(wk, mdf, price, as_of,
                            monthly_extension=False)
    assert not (sr2["support"] or {}).get("monthly"), sr2


@test
def test_shelf_level_strength_labels():
    import ta_watchlist as tw
    sr = {"support": {"score": 12.0, "kind": "shelf",
                      "monthly": False, "touches": 4,
                      "weeks_in": 9, "tests": 3,
                      "last_touch": "2026-10-01",
                      "dist_pct": -5.0, "evidence": "t4"},
          "resistance": {"score": 6.2, "kind": "gap",
                         "monthly": True, "touches": None,
                         "weeks_in": None, "tests": 0,
                         "last_touch": None, "dist_pct": 9.0,
                         "evidence": "gap"}}
    out = tw.shelf_level_strength(sr)
    assert out["support"]["label"] == "strong", out
    assert out["resistance"]["label"] == "weak", out
    assert out["resistance"]["monthly"] is True
    assert tw.shelf_level_strength(None) is None


@test
def test_sell_zone_is_shelf_resistance_band():
    """Sell zone = shelf resistance band lo/hi (John, 2026-12-11);
    extension fallback when no shelf resistance; trigger unchanged."""
    import pandas as pd
    import ta_watchlist as tw
    daily = pd.DataFrame({"Low": [90.0] * 30, "High": [110.0] * 30,
                          "Close": [100.0] * 30})
    ind_w, ind_d = {"atr": 4.0}, {"atr": 2.0, "support": 95.0}
    # Shelf band, price inside it (range top): zone = band as-is.
    sr = {"resistance": {"lo": 98.0, "hi": 104.0, "center": 101.0,
                         "kind": "range upper bound"}}
    zone, trig = tw.sell_levels(None, ind_w, daily, ind_d, 100.0, sr=sr)
    assert zone == {"low": 98.0, "high": 104.0,
                    "extension": False}, zone
    assert trig == 95.0, trig
    # Zero-width ATH level: lo == hi == center.
    sr = {"resistance": {"lo": 120.0, "hi": 120.0, "center": 120.0,
                         "kind": "ATH"}}
    zone, _ = tw.sell_levels(None, ind_w, daily, ind_d, 100.0, sr=sr)
    assert zone == {"low": 120.0, "high": 120.0,
                    "extension": False}, zone
    # No shelf resistance: extension fallback price+1x..+1.5x watr.
    for sr in ({"resistance": None}, None):
        zone, _ = tw.sell_levels(None, ind_w, daily, ind_d, 100.0,
                                 sr=sr)
        assert zone == {"low": 104.0, "high": 106.0,
                        "extension": True}, zone
    # No resistance and no weekly ATR: zone None, trigger still set.
    zone, trig = tw.sell_levels(None, {}, daily, ind_d, 100.0, sr=None)
    assert zone is None and trig == 95.0, (zone, trig)


@test
def test_trader_shadow_geometry():
    """SELL flag geometry uses shelf support; old tactical
    geometry is shadow-scored (would_flag) but never drives."""
    import ta_watchlist as tw
    base = {"status": "ok", "index": False, "price": 100.0,
            "call": "Down", "fundamentals": {}, "hl": {},
            "area": {"sell": True}, "turnaround": {},
            "sell_zone": {"low": 104.0, "high": 106.0},
            "sell_trigger": 95.0, "earn_suffix": "",
            "regime_conflict": False}
    # Shelf support near (RR 0.33): no live flag; tactical far
    # (RR 2.5): shadow would flag.
    r = dict(base, support=98.0, support_tactical=85.0)
    flags = tw.build_trader_flags({"AAA": r}, {}, [])
    assert flags == [] and r["trader_flag"] is None, flags
    assert r["trader_shadow"]["would_flag"] is True, r
    assert r["trader_shadow"]["target"] == 85.0
    # Shelf far (RR 2.5): live flag; shadow recorded alongside.
    r = dict(base, support=85.0, support_tactical=98.0)
    flags = tw.build_trader_flags({"AAA": r}, {}, [])
    assert len(flags) == 1 and flags[0]["target"] == 85.0, flags
    assert flags[0]["shadow_target"] == 98.0, flags
    assert r["trader_shadow"]["would_flag"] is False, r


@test
def test_shadow_ledger_scoring():
    """Shadow-only SELL opens a shadow row and closes on the old
    target; live row shadow outcome scored independently."""
    import pandas as pd
    import ta_watchlist as tw
    tmp = tempfile.mkdtemp()
    old = tw.TRADES_LEDGER
    tw.TRADES_LEDGER = os.path.join(tmp, "trades.jsonl")
    try:
        rec = {"status": "ok", "index": False, "price": 100.0,
               "trader_flag": None,
               "sell_zone": {"low": 104.0, "high": 106.0},
               "support": 98.0,
               "trader_shadow": {"target": 85.0, "rr": 2.5,
                                 "would_flag": True}}
        idx = pd.bdate_range("2026-12-11", periods=5)
        daily = pd.DataFrame(
            {"Close": [99.0, 95.0, 90.0, 84.0, 84.0]}, index=idx)
        opened, _ = tw.update_trades_ledger(
            {"AAA": rec}, None, "2026-12-10", {"AAA": daily})
        rows = tw.load_trades()
        assert opened == 1 and len(rows) == 1, rows
        assert rows[0]["shadow_only"] is True
        # second run closes it at the shadow target
        prev = {"stocks": [{"ticker": "AAA",
                            "trader_shadow": {"would_flag": True}}]}
        tw.update_trades_ledger({"AAA": rec}, prev, "2026-12-11",
                                {"AAA": daily})
        rows = tw.load_trades()
        assert rows[0]["status"] == "closed", rows
        assert rows[0]["close_reason"] == "target", rows
        assert rows[0]["shadow_status"] == "closed", rows
        rep = tw.flag_geometry_report(rows)
        assert rep["shadow_sell"]["closed"] == 1, rep
        assert rep["live_sell"]["closed"] == 0, rep
    finally:
        tw.TRADES_LEDGER = old


@test
def test_ai_packet_carries_shelf_levels():
    """Opinion packet carries sr (kind/next/broken/ATH) and
    shelf-evidence strength; absent sr drops cleanly."""
    import ai_opinion
    tmp = _ai_opinion_fixture()
    ta_path = os.path.join(tmp, "ta_latest.json")
    ta = json.load(open(ta_path))
    ta["stocks"]["AAA"]["level_strength"] = {
        "support": {"label": "strong", "score": 12.0,
                    "kind": "shelf", "touches": 4, "weeks_in": 9,
                    "tests": 3, "monthly": False},
        "resistance": {"label": "weak", "score": 6.2,
                       "kind": "gap", "monthly": True}}
    ta["stocks"]["AAA"]["sr"] = {
        "mode": "nearest-strong",
        "support": {"lo": 8.9, "hi": 9.1, "center": 9.0,
                    "kind": "shelf", "score": 12.0,
                    "monthly": False},
        "resistance": {"lo": 12.0, "hi": 12.0, "center": 12.0,
                       "kind": "gap", "score": 6.2,
                       "monthly": True, "age_years": 3.9},
        "next_support": {"center": 7.5, "kind": "shelf"},
        "broken_support": {"center": 10.5,
                           "kind": "broken support"},
        "ath": 20.0, "ath_dist_pct": -50.0}
    json.dump(ta, open(ta_path, "w"))
    packet = ai_opinion.build_packet("us", base=tmp)
    by_tk = {s["ticker"]: s for s in packet["stocks"]}
    lv = by_tk["AAA"]["levels"]
    assert lv["support_strength"]["label"] == "strong"
    assert lv["sr"]["support"]["kind"] == "shelf"
    assert lv["sr"]["next_support"]["center"] == 7.5
    assert lv["sr"]["broken_support"]["center"] == 10.5
    assert lv["sr"]["ath_dist_pct"] == -50.0
    assert "sr" not in by_tk["SPY"]["levels"] or \
        not by_tk["SPY"]["levels"].get("sr")
    assert "shelf" in packet["instructions"]


def _bos_frame(closes, break_vol=None):
    import pandas as pd
    n = len(closes)
    vol = [1000.0] * n
    if break_vol is not None:
        vol[-1] = break_vol
    return pd.DataFrame({
        "Open": closes,
        "High": [c + 0.05 for c in closes],
        "Low": [c - 0.05 for c in closes],
        "Close": closes, "Volume": vol})


def _zigzag(waypoints):
    """Linear closes through (bar, price) waypoints."""
    closes = []
    for (b0, p0), (b1, p1) in zip(waypoints, waypoints[1:]):
        for b in range(b0, b1):
            closes.append(p0 + (p1 - p0) * (b - b0) / (b1 - b0))
    closes.append(waypoints[-1][1])
    return closes


@test
def test_bos_up_choch_down_null_unconfirmed_volume():
    # John, 2026-12-11: explicit break of structure, annotation +
    # ledger label only.
    import ta_watchlist as tw

    def bos_of(closes, vol=None):
        df = _bos_frame(closes, vol)
        ph, pl = tw.pivot_points(df)
        return tw._bos(df, ph, pl, "daily")

    # HH/HL zigzag, final close through the 105.05 swing high.
    up = _zigzag([(0, 95), (5, 90), (11, 100), (17, 95), (23, 105),
                  (29, 100), (35, 106)])
    ev = bos_of(up, vol=3000.0)
    assert ev and ev["dir"] == "up" and ev["kind"] == "bos", ev
    assert ev["level"] == 105.05 and ev["bars_ago"] == 0, ev
    assert ev["fresh"] is True and ev["volume_confirmed"] is True, ev
    assert ev["dist_pct"] > 0
    # Same break on light volume: gate flag false.
    ev = bos_of(up, vol=500.0)
    assert ev and ev["volume_confirmed"] is False, ev
    # HH/HL, then a close through the 100.45 swing low before any
    # lower-high pivot confirms -> CHoCH down.
    down = _zigzag([(0, 95), (5, 90), (11, 100), (17, 95),
                    (23, 105), (29, 100.5), (32, 102.3), (37, 102.5),
                    (39, 99)])
    ev = bos_of(down)
    assert ev and ev["dir"] == "down" and ev["kind"] == "choch", ev
    assert ev["level"] == 100.45, ev
    # Range oscillation that never closes beyond a pivot -> null.
    flat = _zigzag([(0, 97), (6, 100), (12, 95), (18, 100),
                    (24, 95), (30, 100), (36, 95), (42, 97)])
    assert bos_of(flat) is None
    # Close through a would-be swing high inside its 5-bar right
    # window: the pivot never confirms, so no break counts.
    early = _zigzag([(0, 94.9), (5, 95.4), (11, 105), (14, 101),
                     (15, 106), (30, 106.5)])
    assert bos_of(early) is None, bos_of(early)
    # Ledger labels: fresh only; display text plain.
    r = {"bos": {"weekly": None,
                 "daily": {"dir": "up", "kind": "bos", "level": 105.05,
                           "bars_ago": 2, "fresh": True}}}
    lab = tw.bos_ledger_labels(r)
    assert lab == {"bos_weekly": None, "bos_weekly_bars_ago": None,
                   "bos_daily": "bos_up", "bos_daily_bars_ago": 2}, lab
    assert tw.bos_text(r["bos"]["daily"], "Daily") == \
        "Daily BOS up through $105.05 · 2 bars ago"
    assert tw.bos_text({"fresh": False}, "Daily") is None


@test
def test_fib_ledger_labels():
    """Fib ledger snapshot (John, 2026-12-11): near/confluent pass
    through; signed dist + kind from the NEAREST level; nulls when
    no level exists."""
    import ta_watchlist as tw
    r = {"price": 101.0, "fib_near": True, "fib_confluent": False,
         "fib": {"weekly": {"level": 100.0, "kind": "support"},
                 "daily": {"level": 110.0, "kind": "resistance"}}}
    lab = tw.fib_ledger_labels(r)
    assert lab == {"fib_near": True, "fib_confluent": False,
                   "fib_dist_pct": 1.0, "fib_kind": "support"}, lab
    # Price below the nearest (resistance) level -> negative dist.
    r = {"price": 99.0, "fib_near": True, "fib_confluent": True,
         "fib": {"weekly": None,
                 "daily": {"level": 100.0, "kind": "resistance"}}}
    lab = tw.fib_ledger_labels(r)
    assert lab["fib_dist_pct"] == -1.0, lab
    assert lab["fib_kind"] == "resistance", lab
    # No levels -> null dist/kind, flags pass through untouched.
    r = {"price": 50.0, "fib_near": False, "fib_confluent": False,
         "fib": {"weekly": None, "daily": None}}
    lab = tw.fib_ledger_labels(r)
    assert lab == {"fib_near": False, "fib_confluent": False,
                   "fib_dist_pct": None, "fib_kind": None}, lab
    assert tw.fib_ledger_labels({})["fib_dist_pct"] is None

@test
def test_calibration_fade_conflict_conviction():
    """Calibration changes (John, 2026-12-11): bearish weekly fade
    at RSI<35, Sideways displays as Conflict, headline accuracy
    excludes Conflict, monthly-conviction annotation on Down."""
    import ta_watchlist as tw
    biases = {"weekly": "Bearish", "daily": "Bearish", "4h": "Neutral"}
    assert tw.bearish_fade_active(biases, 34.9)
    assert not tw.bearish_fade_active(biases, 35.0)
    assert not tw.bearish_fade_active(biases, None)
    assert not tw.bearish_fade_active(
        {"weekly": "Bullish"}, 20.0)
    # Unfaded: -3-2 = Down. Faded: weekly neutralized, -2 = Down
    # still at cutoff; with daily Neutral the fade flips Down->Sideways.
    assert tw.overall_call(biases)[0] == "Down"
    b2 = {"weekly": "Bearish", "daily": "Neutral", "4h": "Neutral"}
    assert tw.overall_call(b2)[0] == "Down"
    assert tw.overall_call(b2, fade_weekly=True) == ("Sideways", 0)
    # Label: internal Sideways, display Conflict.
    assert tw.call_display_label("Sideways") == "Conflict"
    assert tw.call_display_label("Up") == "Up"
    # Monthly conviction annotation.
    assert tw.monthly_conviction("Down", "down") == "high"
    assert tw.monthly_conviction("Down", "mixed") == "high"
    assert tw.monthly_conviction("Down", "up") == "against"
    assert tw.monthly_conviction("Up", "down") is None
    assert tw.monthly_conviction("Down", None) is None
    # Headline accuracy excludes Conflict, reported separately.
    rows = ([{"date": "2026-12-01", "scored": True, "call": "Down",
              "correct": True} for _ in range(20)]
            + [{"date": "2026-12-01", "scored": True,
                "call": "Sideways", "correct": False}
               for _ in range(5)])
    acc = tw.accuracy_summary(rows)
    assert acc["matured"] == 20 and acc["pct"] == 100.0, acc
    assert acc["conflict"] == {"n": 5, "correct": 0, "pct": 0.0}, acc
    assert acc["total_matured"] == 25, acc


@test
def test_cli_strict_parse():
    """2026-12-11 incident: `--help` fell through to a full edition.
    Known forms parse; anything else raises (caller exits 2, runs
    nothing)."""
    import ta_watchlist as tw
    assert tw.parse_cli([]) == ("run", False)
    assert tw.parse_cli(["--cn"]) == ("run", True)
    assert tw.parse_cli(["--ticker", "MSFT"]) == ("ticker", "MSFT")
    assert tw.parse_cli(["--ticker", "000725.SZ"]) == \
        ("ticker", "000725.SZ")
    assert tw.parse_cli(["--help"]) == ("help", None)
    assert tw.parse_cli(["-h"]) == ("help", None)
    for bad in (["--bogus"], ["--ticker"], ["--ticker", ""],
                ["--ticker", "MSFT", "extra"], ["--cn", "--ticker", "X"],
                ["MSFT"], ["--help", "--cn"], ["--cn", "extra"]):
        try:
            tw.parse_cli(bad)
        except ValueError:
            continue
        raise AssertionError(f"parse_cli accepted {bad}")


@test
def test_cli_help_and_unknown_run_nothing():
    """Subprocess: --help exits 0 with usage; unknown flag exits
    nonzero with usage. Neither touches ledger/feed mtimes."""
    script = os.path.join(STOCKS, "ta_watchlist.py")
    watched = [os.path.join(STOCKS, f) for f in
               ("ta_calls.jsonl", "ta_feed.json", "ta_latest.json")]
    before = {p: os.path.getmtime(p) for p in watched
              if os.path.exists(p)}
    r = subprocess.run([sys.executable, script, "--help"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "Usage:" in r.stdout, r
    r = subprocess.run([sys.executable, script, "--bogus"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 2 and "Usage:" in r.stderr, r
    after = {p: os.path.getmtime(p) for p in watched
             if os.path.exists(p)}
    assert before == after, (before, after)


@test
def test_ledger_idempotency_key_as_of():
    """One row per (as_of, ticker): a re-run on a later calendar day
    over the same close keys identically; a new session differs."""
    import ta_watchlist as tw
    a = {"date": "2026-12-10", "as_of": "2026-12-10",
         "ticker": "NVDA"}
    b = {"date": "2026-12-11", "as_of": "2026-12-10",
         "ticker": "NVDA"}
    c = {"date": "2026-12-11", "as_of": "2026-12-11",
         "ticker": "NVDA"}
    assert tw.ledger_row_key(a) == tw.ledger_row_key(b)
    assert tw.ledger_row_key(a) != tw.ledger_row_key(c)


@test
def test_feed_edition_merge_no_duplicate_as_of():
    """Re-run over the same close replaces its edition; prev
    selection skips the same-as_of copy and diffs vs prior session."""
    import ta_watchlist as tw
    eds = [{"date": "2026-12-11", "as_of": "2026-12-10"},
           {"date": "2026-12-10", "as_of": "2026-12-09"},
           {"date": "2026-12-09", "as_of": "2026-12-08"}]
    prev, prevprev = tw.select_prev_editions(eds, "2026-12-10")
    assert prev["as_of"] == "2026-12-09", prev
    assert prevprev["as_of"] == "2026-12-08", prevprev
    merged = tw.merge_edition(
        eds, {"date": "2026-12-12", "as_of": "2026-12-10"})
    assert [e["as_of"] for e in merged] == \
        ["2026-12-10", "2026-12-09", "2026-12-08"], merged
    assert merged[0]["date"] == "2026-12-12"
    merged = tw.merge_edition(
        eds, {"date": "2026-12-12", "as_of": "2026-12-11"})
    assert [e["as_of"] for e in merged] == \
        ["2026-12-11", "2026-12-10", "2026-12-09"], merged


@test
def test_intraweek_developing_merge_new_and_removal():
    """Developing touches merge over the confirmed base with NEW on
    first appearance only; near names never added; confirmed wins;
    a name that stops touching is removed on the next merge."""
    import intraweek_dashboard as iw
    from datetime import date

    def enrich(rows):
        for r in rows:
            r["pe"] = 10.0
            r["name"] = r["ticker"] + " Inc"
        return rows

    base = {"stocks": [
        {"ticker": "AAA", "status": "touch", "pe": 8.0},
        {"ticker": "BBB", "status": "near", "pe": 9.0}],
        "screaming_buys": [], "undervalued": [], "oversold": []}
    intra = [
        {"ticker": "AAA", "status": "touch", "latest": 10.0},
        {"ticker": "CCC", "status": "touch", "latest": 20.0,
         "undervalued": True, "oversold": True, "rsi": 25},
        {"ticker": "DDD", "status": "near", "latest": 30.0}]
    merged, s = iw.merge_developing(base, intra, enrich,
                                    today=date(2026, 12, 16))
    by = {r["ticker"]: r for r in merged["stocks"]}
    assert set(by) == {"AAA", "BBB", "CCC"}, by  # DDD near excluded
    assert by["CCC"]["developing"] is True and by["CCC"]["is_new"] is True
    assert "developing" not in by["AAA"]  # confirmed wins, no dup
    assert merged["developing_count"] == 1
    assert merged["developing_as_of"] == "2026-12-16"
    assert merged["screaming_buys"] == ["CCC"]
    assert s["new"] == ["CCC"] and s["removed"] == []

    # Second intraweek run: CCC still touching (NEW clears, one-refresh
    # semantics), EEE newly touching (NEW), then CCC recovers -> removed.
    intra2 = [{"ticker": "CCC", "status": "touch", "latest": 19.0},
              {"ticker": "EEE", "status": "touch", "latest": 5.0}]
    merged2, s2 = iw.merge_developing(merged, intra2, enrich,
                                      today=date(2026, 12, 18))
    by2 = {r["ticker"]: r for r in merged2["stocks"]}
    assert "is_new" not in by2["CCC"] and by2["CCC"]["developing"] is True
    assert by2["EEE"]["is_new"] is True
    merged3, s3 = iw.merge_developing(
        merged2, [{"ticker": "EEE", "status": "touch", "latest": 5.0}],
        enrich, today=date(2026, 12, 18))
    assert "CCC" not in {r["ticker"] for r in merged3["stocks"]}
    assert s3["removed"] == ["CCC"]


@test
def test_intraweek_developing_tops_and_saturday_clean():
    """Tops merge sorts P/E descending and recomputes tops lists;
    Saturday's dump file (no developing rows) merges to a clean base —
    and mark_new vs a Friday file with developing rows gives no second
    NEW on confirmation."""
    import intraweek_dashboard as iw
    import bollinger_scan as bs
    import json as _json
    import tempfile
    from datetime import date

    def enrich(rows):
        for r in rows:
            r.setdefault("pe", 50.0)
        return rows

    base = {"stocks": [{"ticker": "AAA", "status": "touch", "pe": 30.0}]}
    intra = [{"ticker": "ZZZ", "status": "touch", "latest": 9.0,
              "pe": 80.0, "overvalued": True, "overbought": True,
              "rsi": 75}]
    merged, s = iw.merge_developing(base, intra, enrich, tops=True,
                                    today=date(2026, 12, 16))
    assert [r["ticker"] for r in merged["stocks"]] == ["ZZZ", "AAA"]
    assert merged["screaming_sells"] == ["ZZZ"]
    assert merged["stocks"][0]["is_new"] is True

    # Saturday: confirmed dump diffs against Friday file containing the
    # developing row -> ZZZ confirms without a second NEW; a name first
    # seen Saturday (YYY) gets NEW.
    with tempfile.NamedTemporaryFile("w", suffix=".json",
                                     delete=False) as f:
        _json.dump(merged, f)
        path = f.name
    sat = [{"ticker": "AAA"}, {"ticker": "ZZZ"}, {"ticker": "YYY"}]
    bs.mark_new(sat, path)
    flags = {r["ticker"]: bool(r.get("is_new")) for r in sat}
    assert flags == {"AAA": False, "ZZZ": False, "YYY": True}, flags


if __name__ == "__main__":
    for name in PASS:
        print(f"ok   {name}")
    for name, err in FAIL:
        print(f"FAIL {name}: {err}")
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
