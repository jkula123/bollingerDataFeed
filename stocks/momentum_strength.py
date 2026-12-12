#!/usr/bin/env python3
"""Shared 1-5 momentum-icon formula (John, 2026-12-10).

This is the backend copy of the dashboard price-bar formula so the
displayed strength can be snapshotted and scored. Annotation only:
it never changes a TA call, bias, vote, warning, or trader flag.

Up/Down calls only (Sideways -> nulls). Per timeframe (weekly
weight 3, daily 2, short timeframe 1), alignment with the call
direction is bias at full weight plus MACD sign, KDJ K-D (clamped
after /20), and RSI-50 (clamped after /25) at half weight each.
The score is normalized by the maximum available from inputs
actually present. Icons: >=0.65 -> 5, >=0.45 -> 4, >=0.30 -> 3,
>0.15 -> 2, otherwise 1.
"""
import json
import os
import tempfile

BASE = os.path.dirname(os.path.abspath(__file__))
WEIGHTS = {"weekly": 3.0, "daily": 2.0, "4h": 1.0}
BIAS_SIGN = {"Bullish": 1.0, "Bearish": -1.0}


def _num(v):
    return float(v) if isinstance(v, (int, float)) and v == v else None


def _clamp(v):
    return max(-1.0, min(1.0, v))


def momentum_strength(call, biases=None, macd_sign=None, kdj=None,
                      rsi=None):
    """Return (momentum_norm, momentum_icons).

    Inputs are per-timeframe dicts keyed weekly/daily/4h (CN 2H is
    stored under the historical 4h key). Missing inputs reduce the
    available maximum instead of counting as neutral evidence.
    """
    if call not in ("Up", "Down"):
        return None, None
    direction = 1.0 if call == "Up" else -1.0
    biases = biases or {}
    macd_sign = macd_sign or {}
    kdj = kdj or {}
    rsi = rsi or {}
    score = 0.0
    available = 0.0
    for tf, weight in WEIGHTS.items():
        if tf in biases and biases.get(tf) is not None:
            score += direction * BIAS_SIGN.get(biases[tf], 0.0) * weight
            available += weight
        macd = _num(macd_sign.get(tf))
        if macd is not None:
            score += direction * _clamp(macd) * weight / 2.0
            available += weight / 2.0
        pair = kdj.get(tf) or {}
        k, d = _num(pair.get("k")), _num(pair.get("d"))
        if k is not None and d is not None:
            score += direction * _clamp((k - d) / 20.0) * weight / 2.0
            available += weight / 2.0
        r = _num(rsi.get(tf))
        if r is not None:
            score += direction * _clamp((r - 50.0) / 25.0) * weight / 2.0
            available += weight / 2.0
    if not available:
        return None, None
    norm = score / available
    icons = (5 if norm >= 0.65 else 4 if norm >= 0.45 else
             3 if norm >= 0.30 else 2 if norm > 0.15 else 1)
    return round(norm, 4), icons


def from_timeframes(call, timeframes):
    """Momentum from ta_watchlist analyze_ticker timeframe dicts."""
    timeframes = timeframes or {}
    biases = {tf: ind.get("bias") for tf, ind in timeframes.items()}
    macd = {}
    kdj = {}
    rsi = {}
    for tf, ind in timeframes.items():
        hist = _num(ind.get("macd_hist"))
        macd[tf] = ((1 if hist > 0 else -1 if hist < 0 else 0)
                    if hist is not None else None)
        kdj[tf] = {"k": ind.get("kdj_k"), "d": ind.get("kdj_d")}
        rsi[tf] = ind.get("rsi")
    return momentum_strength(call, biases, macd, kdj, rsi)


def from_snapshot(call, snapshot):
    """Momentum from a ta_calls ledger snapshot, or nulls."""
    snap = snapshot or {}
    return momentum_strength(
        call, snap.get("biases"), snap.get("macd_hist_sign"),
        snap.get("kdj"), snap.get("rsi"))


def from_feed_record(rec):
    """Momentum from a feed/card projection record."""
    rec = rec or {}
    rsi = {"weekly": rec.get("rsi_w"), "daily": rec.get("rsi_d"),
           "4h": rec.get("rsi_4h")}
    return momentum_strength(rec.get("call"), rec.get("biases"),
                             rec.get("macd_sign"), rec.get("kdj"), rsi)


def apply_to_record(rec, source="feed"):
    if source == "snapshot":
        norm, icons = from_snapshot(rec.get("call"),
                                    rec.get("snapshot"))
    elif source == "timeframes":
        norm, icons = from_timeframes(rec.get("call"),
                                      rec.get("timeframes"))
    else:
        norm, icons = from_feed_record(rec)
    rec["momentum_norm"] = norm
    rec["momentum_icons"] = icons
    return norm, icons


def _atomic_write(path, text):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path),
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def backfill_ledger(path):
    """Stamp momentum fields from stored snapshots. Idempotent and
    no-lookahead: only the row's own snapshot is read; scored and
    all other fields are preserved."""
    if not os.path.exists(path):
        return {"rows": 0, "filled": 0, "null": 0}
    rows = []
    filled = null = 0
    with open(path) as f:
        for line in f:
            if not line.strip():
                continue
            row = json.loads(line)
            norm, icons = from_snapshot(row.get("call"),
                                        row.get("snapshot"))
            row["momentum_norm"] = norm
            row["momentum_icons"] = icons
            filled += icons is not None
            null += icons is None
            rows.append(row)
    _atomic_write(path, "".join(
        json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n"
        for r in rows))
    return {"rows": len(rows), "filled": filled, "null": null}


def backfill_json_records(path, kind):
    """Stamp current latest/feed/card JSON records in place."""
    if not os.path.exists(path):
        return {"records": 0, "filled": 0, "null": 0}
    with open(path) as f:
        data = json.load(f)
    records = []
    if kind == "latest":
        records = list((data.get("stocks") or {}).values())
        source = "timeframes"
    elif kind == "feed":
        for edition in data.get("editions") or []:
            records.extend(edition.get("stocks") or [])
        source = "feed"
    elif kind == "cards":
        records = list((data.get("stocks") or {}).values())
        source = "feed"
    else:
        raise ValueError(kind)
    filled = null = 0
    for rec in records:
        _norm, icons = apply_to_record(rec, source=source)
        filled += icons is not None
        null += icons is None
    _atomic_write(path, json.dumps(data, ensure_ascii=False,
                                   separators=(",", ":")))
    return {"records": len(records), "filled": filled, "null": null}


def backfill_all(base=BASE):
    out = {}
    for name in ("ta_calls.jsonl", "ta_calls_cn.jsonl"):
        out[name] = backfill_ledger(os.path.join(base, name))
    for name, kind in (("ta_latest.json", "latest"),
                       ("ta_latest_cn.json", "latest"),
                       ("ta_feed.json", "feed"),
                       ("ta_feed_cn.json", "feed"),
                       ("dashboard_data_ta_cards.json", "cards"),
                       ("dashboard_data_cn_ta_cards.json", "cards")):
        out[name] = backfill_json_records(os.path.join(base, name), kind)
    return out


if __name__ == "__main__":
    print(json.dumps(backfill_all(), indent=1, sort_keys=True))
