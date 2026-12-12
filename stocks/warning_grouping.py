#!/usr/bin/env python3
"""Display-only grouping of TA warning reasons by family.

John approved the mock 2026-12-10: repeated warning reasons render
grouped by family with detail compressed, e.g.
  "Trend down · weekly bearish; daily EMA50 rolling over"
  "Fundamental risk · 🪤 TRAP flag; ⚠️ high debt"
Earnings/event warnings stay standalone exception lines.

Grouping never drops a reason: every original why-part appears
verbatim inside exactly one grouped line (known families) or as its
own standalone line (unknown / event parts pass through untouched).
Detection, votes, calls, flags and the ledger are untouched — this
module only formats the `why` text build_highlights already produced.
"""
# Family order = render order. Labels are the grouped-line prefixes;
# CN bilingual forms live in ta_i18n_cn.
FAMILIES = [
    "Trend down",
    "Structure down",
    "Momentum down",
    "Overbought",
    "Extension",
    "Volume",
    "Fundamental risk",
    "Momentum divergence",
    "Regime",
    "Options",
]

_RULES = [
    # (family, predicate on the lowercased why-part)
    ("Event", lambda p: "earnings" in p),
    ("Momentum divergence", lambda p: "divergence" in p),
    ("Regime", lambda p: "regime change" in p or "macd just flipped" in p),
    ("Fundamental risk", lambda p: any(
        s in p for s in ("trap", "high debt", "insiders net sold",
                         "burning cash"))),
    ("Overbought", lambda p: "overbought" in p),
    ("Extension", lambda p: "extended" in p and "atr" in p),
    ("Volume", lambda p: "volume climax" in p or "volume-backed" in p),
    ("Structure down", lambda p: "broke below" in p or "support" in p
     or "lh/ll" in p),
    ("Momentum down", lambda p: "rsi fell" in p or "macd" in p
     or "rsi below" in p or "rsi weak" in p),
    ("Trend down", lambda p: "bearish" in p or "ema50 rolling" in p
     or "downtrend" in p),
    ("Options", lambda p: "call wall" in p or "put wall" in p
     or "options" in p),
]


def split_why(why):
    """Split a warning `why` into its reason parts ('; '-joined)."""
    return [p.strip() for p in str(why or "").split(";") if p.strip()]


def classify(part):
    """Family label for one why-part, or None = standalone."""
    p = part.lower()
    for family, pred in _RULES:
        if pred(p):
            return None if family == "Event" else family
    return None


def grouped_lines(warning):
    """Grouped display lines for one warning dict (kind/why).

    Known-family parts merge under their family label in FAMILIES
    order, detail verbatim; event/unknown parts stay standalone in
    their original relative position after the grouped lines.
    """
    parts = split_why((warning or {}).get("why"))
    if not parts:
        return []
    buckets, standalone = {}, []
    for part in parts:
        family = classify(part)
        if family is None:
            standalone.append(part)
        else:
            buckets.setdefault(family, []).append(part)
    lines = [f"{fam} · " + "; ".join(buckets[fam])
             for fam in FAMILIES if fam in buckets]
    lines.extend(standalone)
    return lines


def grouped_why(warning):
    """One-line grouped form: grouped lines joined with ' | '."""
    return " | ".join(grouped_lines(warning))


def stamp(warnings):
    """Attach grouped_lines/grouped_why to each warning in place."""
    for w in warnings or []:
        if isinstance(w, dict):
            w["grouped_lines"] = grouped_lines(w)
            w["grouped_why"] = grouped_why(w)
    return warnings


def display_why(warning):
    """Grouped why with fallback for pre-grouping stored warnings."""
    w = warning or {}
    return w.get("grouped_why") or grouped_why(w) or str(w.get("why") or "")


def display_lines(warning):
    w = warning or {}
    return w.get("grouped_lines") or grouped_lines(w)
