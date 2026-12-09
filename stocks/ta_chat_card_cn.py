#!/usr/bin/env python3
"""Render the bilingual CN chat TA card for one ticker (spec §28).

    python3 ta_chat_card_cn.py TICKER [--record-file PATH]

Reads the record from ta_latest_cn.json ("stocks" dict; falls back to
ta_lookup_<TICKER>.json when the edition has no row for the ticker),
adapts it the way ta_watchlist.analyze_lookup does for the US card
(convenience fields rsi_w/d/4h, macd_sign, kdj, structure, fvg,
vol_ratio, atr_pct, plus per-stock warnings/squeeze, which live at
the edition's top level), renders it through ta_chat_card.render(),
then translates the finished HTML bilingual via ta_i18n_cn.

The <style> block is split off before translating and reattached
verbatim — the CSS contains class names like tac-call-up that the
word rules would corrupt. Prices render in ¥ (translate() maps $).

CN specifics that fall out of the shared renderer: tf_short "2H" on
the record drives every short-timeframe label/tooltip; options is
null so no walls row renders; the RS chip's "vs SPY" is translated
to "vs 上证综指" (the CN benchmark).
"""
import json
import os
import sys

import ta_chat_card
from ta_i18n_cn import translate

BASE = os.path.dirname(os.path.abspath(__file__))
LATEST_CN = os.path.join(BASE, "ta_latest_cn.json")


def adapt(record, edition):
    """Attach the convenience fields ta_chat_card.render() reads,
    mirroring analyze_lookup in ta_watchlist.py."""
    r = dict(record)
    tfs = r.get("timeframes") or {}
    _sign = lambda v: (1 if v > 0 else -1) if v is not None else 0
    r["ok"] = r.get("status") == "ok"
    r["rsi_w"] = r.get("rsi_weekly")
    r["rsi_d"] = r.get("rsi_daily")
    r["rsi_4h"] = (tfs.get("4h") or {}).get("rsi")
    r["macd_sign"] = {tf: _sign(ind.get("macd_hist"))
                      for tf, ind in tfs.items()}
    r["kdj"] = {tf: {"k": ind.get("kdj_k"), "d": ind.get("kdj_d"),
                     "j": ind.get("kdj_j")}
                for tf, ind in tfs.items()}
    r["structure"] = {tf: ind.get("structure") for tf, ind in tfs.items()}
    r["fvg"] = {tf: ind.get("fvg") for tf, ind in tfs.items()}
    r["vol_ratio"] = (tfs.get("daily") or {}).get("vol_ratio")
    r["atr_pct"] = (tfs.get("daily") or {}).get("atr_pct")
    # Per-stock warnings / squeeze live at the edition's top level.
    tk = r.get("ticker")
    ws = [w for w in (edition.get("warnings") or [])
          if w.get("ticker") == tk]
    r["warnings"] = ws
    r["warning"] = ws[0] if ws else None
    sq = [e for e in (edition.get("squeeze_up") or [])
          if e.get("ticker") == tk]
    r["squeeze"] = sq[0] if sq else None
    return r


def load_record(ticker, record_file=None):
    """Return (record, edition-or-{})."""
    if record_file:
        with open(record_file) as f:
            rec = json.load(f)
        return rec, {}
    if os.path.exists(LATEST_CN):
        with open(LATEST_CN) as f:
            edition = json.load(f)
        rec = (edition.get("stocks") or {}).get(ticker)
        if rec is not None:
            return rec, edition
    src = os.path.join(BASE, f"ta_lookup_{ticker}.json")
    if os.path.exists(src):
        with open(src) as f:
            return json.load(f), {}
    raise FileNotFoundError(
        f"no CN TA record for {ticker} in {LATEST_CN} or {src}")


def main(argv):
    if len(argv) < 2 or not argv[1].strip():
        print("usage: ta_chat_card_cn.py TICKER [--record-file PATH]",
              file=sys.stderr)
        return 2
    tk = argv[1].strip().upper()
    record_file = None
    if "--record-file" in argv:
        record_file = argv[argv.index("--record-file") + 1]
    try:
        rec, edition = load_record(tk, record_file)
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    s = adapt(rec, edition)
    html_out = ta_chat_card.render(s)
    # Split the <style> block off: the CSS must not be translated.
    head, sep, body = html_out.partition("</style>")
    if sep:
        body_html = translate(body)
        html_out = head + sep + body_html
    else:
        html_out = translate(html_out)
    out_path = os.path.join(BASE, f"ta_chat_{tk}.html")
    with open(out_path, "w") as f:
        f.write(html_out)
    print(json.dumps({"ticker": tk, "ok": bool(s.get("ok")),
                      "call": s.get("call"), "file": out_path}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
