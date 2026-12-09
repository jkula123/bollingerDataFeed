#!/usr/bin/env python3
"""Minimal Sankey layout -> self-contained SVG (no external libs)."""
import json

# NVDA FY2026 (ended 2026-01-31), $B — from yfinance income_stmt, balanced.
NODES = [
    # (id, label, value, color, column)
    ("rev",  "Revenue",            215.9, "#64748b", 0),
    ("cogs", "Cost of revenue",     62.5, "#e11d48", 1),
    ("gp",   "Gross profit",       153.5, "#0d9488", 1),
    ("rnd",  "R&D",                 18.5, "#f43f5e", 2),
    ("sga",  "SG&A",                 4.6, "#fb7185", 2),
    ("opinc","Operating income",   130.4, "#059669", 2),
    ("oth",  "Interest & other income", 11.1, "#38bdf8", 2),
    ("pre",  "Pre-tax income",     141.5, "#0284c7", 3),
    ("tax",  "Tax",                 21.4, "#f59e0b", 4),
    ("net",  "Net income",         120.1, "#16a34a", 4),
]
LINKS = [
    ("rev", "cogs", 62.5), ("rev", "gp", 153.5),
    ("gp", "rnd", 18.5), ("gp", "sga", 4.6), ("gp", "opinc", 130.4),
    ("opinc", "pre", 130.4), ("oth", "pre", 11.1),
    ("pre", "tax", 21.4), ("pre", "net", 120.1),
]

W, H, PAD = 900, 430, 14
NODE_W = 14
LABEL_SPACE = 168  # room for labels right of the last column
cols = {}
for n in NODES:
    cols.setdefault(n[4], []).append(n)
max_col_sum = max(sum(n[2] for n in c) for c in cols.values())
scale = (H - PAD * 2 - 10 * (max(len(c) for c in cols.values()) - 1)) / max_col_sum
ncol = max(cols) + 1
xstep = (W - PAD * 2 - LABEL_SPACE - NODE_W) / (ncol - 1)

pos = {}   # id -> (x, y, h)
for ci, members in cols.items():
    total = sum(n[2] for n in members) * scale
    gap = (H - PAD * 2 - total) / (len(members) + 1)
    y = PAD + gap
    x = PAD + ci * xstep
    for n in members:
        h = n[2] * scale
        pos[n[0]] = (x, y, h)
        y += h + gap

src_off = {n[0]: 0.0 for n in NODES}
tgt_off = {n[0]: 0.0 for n in NODES}
color = {n[0]: n[3] for n in NODES}
paths = []
for s, t, v in LINKS:
    sx, sy, _ = pos[s]; tx, ty, _ = pos[t]
    w = v * scale
    y0 = sy + src_off[s]; y1 = ty + tgt_off[t]
    src_off[s] += w; tgt_off[t] += w
    mx = (sx + NODE_W + tx) / 2
    d = (f"M{sx+NODE_W:.1f},{y0:.1f} C{mx:.1f},{y0:.1f} {mx:.1f},{y1:.1f} "
         f"{tx:.1f},{y1:.1f} L{tx:.1f},{y1+w:.1f} C{mx:.1f},{y1+w:.1f} "
         f"{mx:.1f},{y0+w:.1f} {sx+NODE_W:.1f},{y0+w:.1f} Z")
    paths.append(f'<path d="{d}" fill="{color[s]}" fill-opacity="0.38">'
                 f'<title>{s} → {t}: ${v}B</title></path>')

rects, labels = [], []
for nid, label, val, c, ci in NODES:
    x, y, h = pos[nid]
    rects.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{NODE_W}" height="{h:.1f}" '
                 f'rx="2" fill="{c}"><title>{label}: ${val}B</title></rect>')
    pct = f' · {val/215.9*100:.1f}% of revenue' if nid != "rev" else ""
    anchor, lx = ("start", x + NODE_W + 6)
    labels.append(
        f'<text x="{lx:.1f}" y="{y + h/2 - 2:.1f}" text-anchor="{anchor}" '
        f'font-size="12.5" font-weight="600" fill="var(--hatch-widget-text)">{label}</text>'
        f'<text x="{lx:.1f}" y="{y + h/2 + 13:.1f}" text-anchor="{anchor}" '
        f'font-size="11.5" fill="var(--hatch-widget-muted)">${val}B{pct}</text>')

# rightmost column labels would clip on the left-anchored side; instead put
# last-column labels to the right by shifting viewBox: simplest is to place
# them left of the bar (anchor end) — handled above.
svg = (f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" '
       f'aria-label="NVDA FY2026 Sankey">{"".join(paths)}{"".join(rects)}{"".join(labels)}</svg>')
html = ('<div style="box-sizing:border-box;font-family:inherit;padding:4px 2px;">'
        '<div style="font-size:14px;font-weight:700;color:var(--hatch-widget-text);'
        'margin-bottom:2px;">NVDA — where the money went, FY2026</div>'
        '<div style="font-size:12px;color:var(--hatch-widget-muted);margin-bottom:6px;">'
        'Fiscal year ended Jan 31, 2026 · $ billions · hover a band for the flow</div>'
        + svg + '</div>')
open("/tmp/sankey_nvda.html", "w").write(html)
print(json.dumps({"bytes": len(html)}))
