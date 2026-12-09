#!/usr/bin/env python3
"""Probe the Bollinger dashboard mobile card1 rebuild + desktop popup flip-back fonts.

Usage: probe_mobile_card1.py <preview_url>
Writes a PASS/FAIL report to stdout and screenshots to /tmp/probe_shots/.
"""
import json
import os
import re
import sys
import time

from playwright.sync_api import sync_playwright

URL = sys.argv[1]
SHOTS = "/tmp/probe_shots"
os.makedirs(SHOTS, exist_ok=True)

results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + ((" — " + detail) if detail else ""))


def has_text(el, s):
    try:
        return s in (el.inner_text() or "")
    except Exception:
        return False


def find_card(page, ticker):
    """Find the mobile card element for a ticker: an element whose own text starts
    with the ticker as a standalone token and which contains a score pill."""
    return page.evaluate(
        """(ticker) => {
      const els = Array.from(document.querySelectorAll('div, article, section'));
      // candidate: smallest element containing ticker text and 'Why this score'
      const cands = els.filter(e => {
        const t = e.innerText || '';
        return t.includes('Why this score') && new RegExp('(^|\\\\n)\\\\s*' + ticker + '\\\\b').test(t);
      });
      cands.sort((a, b) => (a.innerText.length - b.innerText.length));
      if (!cands.length) return null;
      const el = cands[0];
      el.setAttribute('data-probe-card', ticker);
      return {tag: el.tagName, cls: el.className, len: el.innerText.length};
    }""",
        ticker,
    )


def card_text(page, ticker):
    el = page.locator(f"[data-probe-card='{ticker}']").first
    try:
        return el.inner_text()
    except Exception:
        return ""


def card_visible_text(page, ticker):
    """Text of the card's front face only (excludes flipped back if hidden)."""
    return page.evaluate(
        """(ticker) => {
      const el = document.querySelector("[data-probe-card='" + ticker + "']");
      if (!el) return '';
      return el.innerText || '';
    }""",
        ticker,
    )


def overflow_check(page, name):
    m = page.evaluate(
        "() => ({sw: document.documentElement.scrollWidth, iw: window.innerWidth,"
        " bw: document.body.scrollWidth})"
    )
    check(
        name,
        m["sw"] <= m["iw"] and m["bw"] <= m["iw"],
        f"scrollWidth={m['sw']} bodyScroll={m['bw']} innerWidth={m['iw']}",
    )
    return m


def x_scan(page, container_sel):
    """Scan the header row of a container and return where a painted × is hit,
    as % of container width from the left. Uses elementFromPoint, so only the
    actually visible (front-facing) × is found — a backface-hidden × is not
    hit-testable. Returns {'width': px, 'hits': [%...]} or None."""
    return page.evaluate(
        """(sel) => {
      const c = document.querySelector(sel);
      if (!c) return null;
      const r = c.getBoundingClientRect();
      const hits = [];
      for (let dy = 14; dy <= 34; dy += 5) {
        const y = r.top + dy;
        for (let x = r.left + 4; x < r.right - 2; x += 4) {
          const el = document.elementFromPoint(x, y);
          if (el && (el.textContent || '').trim() === '×') {
            hits.push(Math.round(((x - r.left) / r.width) * 100));
          }
        }
        if (hits.length) break;
      }
      return {width: Math.round(r.width), hits: hits};
    }""",
        container_sel,
    )


def color_kind(bg):
    """Classify a computed background color: green/red/other/none."""
    m = re.match(r"rgba?\((\d+),\s*(\d+),\s*(\d+)", bg or "")
    if not m:
        return "none"
    r, g, b = map(int, m.groups())
    if g > r + 10 and g >= b:
        return "green"
    if r > g + 10 and r >= b:
        return "red"
    return "other"


def pill_info(page, container_sel, pattern):
    """Find the leaf element matching `pattern` inside a container, walk up to
    3 levels for a non-transparent background, and return the pill's computed
    style (or {'found': False} when the value is plain text)."""
    return page.evaluate(
        """([sel, pattern]) => {
      const c = document.querySelector(sel);
      if (!c) return {error: 'no container ' + sel};
      const re = new RegExp(pattern);
      const leaves = Array.from(c.querySelectorAll('*')).filter(
        e => e.children.length === 0 && re.test((e.textContent || '').trim()));
      if (!leaves.length) return {error: 'no match for /' + pattern + '/'};
      const el = leaves[0];
      let node = el;
      for (let i = 0; i < 3 && node && node !== c; i++) {
        const cs = getComputedStyle(node);
        const bg = cs.backgroundColor;
        if (bg && bg !== 'rgba(0, 0, 0, 0)' && bg !== 'transparent') {
          return {found: true, bg: bg, color: cs.color, padding: cs.padding,
                  borderRadius: cs.borderRadius, text: el.textContent.trim().slice(0, 30),
                  tag: node.tagName};
        }
        node = node.parentElement;
      }
      return {found: false, text: el.textContent.trim().slice(0, 30)};
    }""",
        [container_sel, pattern],
    )


def check_pill(page, name, container_sel, pattern, expect):
    """expect: 'green' | 'red' | 'plain'."""
    info = pill_info(page, container_sel, pattern)
    if "error" in info:
        check(name, False, str(info))
        return info
    if expect == "plain":
        ok = (not info.get("found")) or color_kind(info.get("bg")) in ("none", "other")
        check(name, ok, str(info))
    else:
        ok = info.get("found") and color_kind(info.get("bg")) == expect
        check(name, ok, str(info))
    return info


def wait_for_cards(page, timeout=30000):
    page.wait_for_function(
        "() => document.body.innerText.includes('Why this score') || "
        "document.body.innerText.includes('NVDA')",
        timeout=timeout,
    )
    time.sleep(1.5)  # let live feed settle


def probe_mobile(page, width, label):
    print(f"\n===== MOBILE {label} ({width}px) =====")
    page.set_viewport_size({"width": width, "height": 844})
    page.goto(URL, wait_until="domcontentloaded")
    wait_for_cards(page)
    page.screenshot(path=f"{SHOTS}/mobile-{width}-top.png", full_page=False)

    overflow_check(page, f"[{label}] no horizontal overflow on load")

    # ---- NVDA card ----
    info = find_card(page, "NVDA")
    check(f"[{label}] NVDA mobile card found", info is not None, str(info))
    if info:
        t = card_text(page, "NVDA")
        # header / score
        check(f"[{label}] NVDA header ticker+name", "NVDA" in t and "NVIDIA" in t)
        check(f"[{label}] NVDA score pill 6/10", "6/10" in t)
        check(f"[{label}] NVDA RSI line", "RSI 32.5" in t)
        check(f"[{label}] NVDA flag OPPORTUNITY", "OPPORTUNITY" in t)
        check(f"[{label}] NVDA price $145.98", "$145.98" in t)
        check(f"[{label}] NVDA Vol line", "Vol" in t and "3.4" in t)
        check(f"[{label}] NVDA vs TTM high line", "vs TTM high" in t and "$243.37" in t)
        # valuation
        check(f"[{label}] NVDA P/E 15.7 + at-high", "15.7" in t and "26.2 at high" in t)
        check(f"[{label}] NVDA Avg P/E 10y/15y", "50.9" in t and "43.5" in t)
        check(f"[{label}] NVDA Fwd P/E 8.8", "8.8" in t)
        check(f"[{label}] NVDA P/S 9.74", "9.74" in t)
        check(f"[{label}] NVDA Revenue YoY +103.2%", "+103.2%" in t)
        check(f"[{label}] NVDA Earnings +8.4%", "+8.4%" in t)
        # health
        check(f"[{label}] NVDA R40 170.4 / 130.6", "170.4" in t and "130.6" in t)
        check(f"[{label}] NVDA Driver Growth", "Growth" in t)
        check(f"[{label}] NVDA Margin Trend +7.4pp", "Margin Trend" in t and "+7.4pp" in t)
        check(f"[{label}] NVDA FCF $127.0B + YoY", "$127.0B" in t and "+58.9% YoY" in t)
        check(f"[{label}] NVDA Cash $97.7B / Debt $38.1B", "$97.7B" in t and "$38.1B" in t)
        check(f"[{label}] NVDA Cover 547", "547" in t)
        # sentiment
        check(f"[{label}] NVDA Insiders sold $960M (0B/5S)", "960M" in t and "0B/5S" in t)
        check(f"[{label}] NVDA Short 1.2% / 1.8d", "1.2%" in t and "1.8d" in t)
        check(f"[{label}] NVDA Analysts 55 Buy", "55" in t and "Buy" in t)
        check(f"[{label}] NVDA Target $246.67 +69%", "$246.67" in t and "+69%" in t)
        check(f"[{label}] NVDA put/call 0.34", "0.34" in t)
        # 13F
        check(f"[{label}] NVDA 13F Net +$958M", "Net +$958M" in t or "Net +$957.8M" in t)
        check(f"[{label}] NVDA 13F moves (4)", all(x in t for x in ["Third Point", "Cohen", "Tiger", "Tepper"]))
        # no R40 header badges
        check(f"[{label}] NVDA no R40 header badges", "R40 FCF" not in t.split("HEALTH")[0] if "HEALTH" in t else True)
        check(f"[{label}] NVDA Analysis toggle present", "Why this score" in t)

        # score pill font: 14px / weight 800
        pill = page.evaluate(
            """() => {
          const card = document.querySelector("[data-probe-card='NVDA']");
          const els = Array.from(card.querySelectorAll('*')).filter(e => (e.textContent||'').trim() === '6/10');
          if (!els.length) return null;
          const cs = getComputedStyle(els[0]);
          return {fontSize: cs.fontSize, fontWeight: cs.fontWeight};
        }"""
        )
        check(
            f"[{label}] NVDA score pill 14px/800",
            pill and pill["fontSize"] == "14px" and pill["fontWeight"] in ("800", "bold"),
            str(pill),
        )

        # Vol yellow highlight
        volhl = page.evaluate(
            """() => {
          const card = document.querySelector("[data-probe-card='NVDA']");
          const els = Array.from(card.querySelectorAll('*')).filter(e => (e.textContent||'').includes('3.4'));
          for (const e of els) {
            const cs = getComputedStyle(e);
            if (cs.backgroundColor && cs.backgroundColor !== 'rgba(0, 0, 0, 0)' && cs.backgroundColor !== 'transparent') {
              return {bg: cs.backgroundColor, fontWeight: cs.fontWeight, text: e.textContent.trim().slice(0,20)};
            }
          }
          return null;
        }"""
        )
        check(f"[{label}] NVDA Vol 3.4x highlighted", volhl is not None, str(volhl))

        # pill highlights (mirror the table)
        check_pill(page, f"[{label}] NVDA mobile R40 170.4 green pill",
                   "[data-probe-card='NVDA']", "170\\.4", "green")
        check_pill(page, f"[{label}] NVDA mobile R40 FCF 130.6 green pill",
                   "[data-probe-card='NVDA']", "130\\.6", "green")
        check_pill(page, f"[{label}] NVDA mobile Insiders sold $960M red pill",
                   "[data-probe-card='NVDA']", "960M", "red")
        check_pill(page, f"[{label}] NVDA mobile 13F Net +$958M green pill",
                   "[data-probe-card='NVDA']", "Net \\+\\$958M", "green")
        # section labels: bold + high-contrast
        for lbl in ["VALUATION", "HEALTH", "SENTIMENT"]:
            check_label(page, f"[{label}] NVDA mobile {lbl} label bold + high-contrast",
                        "[data-probe-card='NVDA']", f"^{lbl}$")

        # ---- flip ----
        page.locator(f"[data-probe-card='NVDA']").first.scroll_into_view_if_needed()
        page.locator(f"[data-probe-card='NVDA']").first.click(position={"x": 20, "y": 20})
        time.sleep(0.8)
        back = page.evaluate(
            """() => {
          const card = document.querySelector("[data-probe-card='NVDA']");
          return card ? (card.innerText || '') : '';
        }"""
        )
        check(f"[{label}] NVDA back shows 'What stands out'", "What stands out" in back)
        for s in ["13F", "$958M", "R40 170.4", "(EBITDA)", "+103.2%", "Insiders", "$960M", "3.4"]:
            check(f"[{label}] NVDA back contains {s!r}", s in back)
        check(f"[{label}] NVDA back has PROS and CONS", "PROS" in back and "CONS" in back)
        check_label(page, f"[{label}] NVDA mobile back PROS label bold + green",
                    "[data-probe-card='NVDA']", "^PROS$", "green")
        check_label(page, f"[{label}] NVDA mobile back CONS label bold + red",
                    "[data-probe-card='NVDA']", "^CONS$", "red")
        # if the mobile back has a ×, it must be top-right, never top-left
        xs = x_scan(page, f"[data-probe-card='NVDA']")
        if xs and xs["hits"]:
            check(
                f"[{label}] NVDA mobile back × is top-right",
                all(h >= 80 for h in xs["hits"]),
                f"× hit at {xs['hits']}% of width {xs['width']}px",
            )
        else:
            print(f"INFO [{label}] NVDA mobile back has no × (ok if none by design)")
        page.screenshot(path=f"{SHOTS}/mobile-{width}-nvda-back.png")
        # flip back
        page.locator(f"[data-probe-card='NVDA']").first.click(position={"x": 20, "y": 20})
        time.sleep(0.8)
        front_again = card_text(page, "NVDA")
        check(f"[{label}] NVDA flips back to front", "$145.98" in front_again and "VALUATION" in front_again)

        # ---- Analysis toggle must not flip ----
        page.evaluate(
            """() => {
          const card = document.querySelector("[data-probe-card='NVDA']");
          const els = Array.from(card.querySelectorAll('*')).filter(e => (e.textContent||'').includes('Why this score'));
          if (els.length) els[els.length-1].click();
        }"""
        )
        time.sleep(0.5)
        after = card_text(page, "NVDA")
        check(
            f"[{label}] NVDA Analysis opens without flipping",
            "Value (1/2)" in after or "Value" in after and "$145.98" in after,
        )
        page.screenshot(path=f"{SHOTS}/mobile-{width}-nvda-analysis.png")
        overflow_check(page, f"[{label}] no horizontal overflow with Analysis open")

    # ---- ONDS card ----
    info = find_card(page, "ONDS")
    check(f"[{label}] ONDS mobile card found", info is not None, str(info))
    if info:
        t = card_text(page, "ONDS")
        for flag in ["SQUEEZE", "TRAP", "DILUTING", "NEW"]:
            check(f"[{label}] ONDS flag {flag}", flag in t)
        check(f"[{label}] ONDS P/E dash present", "—" in t)
        check(f"[{label}] ONDS 13F No moves", "No moves" in t)
        check(f"[{label}] ONDS Driver Growth 1,558.6%", "1,558.6%" in t)
        check(f"[{label}] ONDS earnings -6.9%", "-6.9%" in t or "−6.9%" in t)
        # P/E yellow highlight on the dash
        pehl = page.evaluate(
            """() => {
          const card = document.querySelector("[data-probe-card='ONDS']");
          const rows = Array.from(card.querySelectorAll('*')).filter(e => (e.textContent||'').trim() === '—');
          for (const e of rows) {
            const cs = getComputedStyle(e);
            if (cs.backgroundColor && cs.backgroundColor !== 'rgba(0, 0, 0, 0)' && cs.backgroundColor !== 'transparent') {
              return {bg: cs.backgroundColor};
            }
          }
          return null;
        }"""
        )
        check(f"[{label}] ONDS P/E dash highlighted yellow", pehl is not None, str(pehl))
        # pill highlights (mirror the table)
        check_pill(page, f"[{label}] ONDS mobile R40 1,470.8 green pill",
                   "[data-probe-card='ONDS']", "1,470\\.8", "green")
        check_pill(page, f"[{label}] ONDS mobile R40 FCF 1,513.3 green pill",
                   "[data-probe-card='ONDS']", "1,513\\.3", "green")
        check_pill(page, f"[{label}] ONDS mobile Insiders $38K plain (no pill)",
                   "[data-probe-card='ONDS']", "38K", "plain")
        # flip ONDS
        page.locator(f"[data-probe-card='ONDS']").first.scroll_into_view_if_needed()
        page.locator(f"[data-probe-card='ONDS']").first.click(position={"x": 20, "y": 20})
        time.sleep(0.8)
        back = page.evaluate(
            """() => {
          const card = document.querySelector("[data-probe-card='ONDS']");
          return card ? (card.innerText || '') : '';
        }"""
        )
        for s in ["R40", "1,470.8", "+1,558.6%", "Margin", "+41.2pp", "Short", "41.9%", "Shares", "+425"]:
            check(f"[{label}] ONDS back contains {s!r}", s in back)
        check(f"[{label}] ONDS back has NO Vol line", "Vol" not in back)
        page.locator(f"[data-probe-card='ONDS']").first.click(position={"x": 20, "y": 20})
        time.sleep(0.8)

    # ---- MU card (pill highlights are the point: R40 green pill like the table) ----
    info = find_card(page, "MU")
    check(f"[{label}] MU mobile card found", info is not None, str(info))
    if info:
        t = card_text(page, "MU")
        check(f"[{label}] MU score pill 7/10", "7/10" in t)
        check(f"[{label}] MU R40 values present", "461.0" in t and "401.2" in t)
        check_pill(page, f"[{label}] MU mobile R40 461.0 green pill",
                   "[data-probe-card='MU']", "461\\.0", "green")
        check_pill(page, f"[{label}] MU mobile R40 FCF 401.2 green pill",
                   "[data-probe-card='MU']", "401\\.2", "green")
        check_pill(page, f"[{label}] MU mobile Insiders sold $25.7M red pill",
                   "[data-probe-card='MU']", "25\\.7M", "red")
        check_pill(page, f"[{label}] MU mobile 13F Net +$269M green pill",
                   "[data-probe-card='MU']", "Net \\+\\$269M", "green")
        page.screenshot(path=f"{SHOTS}/mobile-{width}-mu.png")

    overflow_check(page, f"[{label}] no horizontal overflow at end")


def probe_tops_monthly(page):
    print("\n===== MOBILE TOPS + MONTHLY (390px) =====")
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(URL, wait_until="domcontentloaded")
    wait_for_cards(page)

    # Switch to Tops group
    tops_btn = page.locator("text=Tops").first
    if tops_btn.count():
        tops_btn.click()
        time.sleep(1.5)
        overflow_check(page, "[Tops] no horizontal overflow")
        # a Tops card: REGN was probed before; try REGN then any screaming sell
        for tick in ["REGN", "COST", "KO"]:
            info = find_card(page, tick)
            if info:
                t = card_text(page, tick)
                check(f"[Tops] {tick} card found with score", bool(re.search(r"\d+/10", t)))
                check(f"[Tops] {tick} has OVERVALUED or NEAR SCREAMING SELL or flags", ("OVERVALUED" in t) or ("NEAR SCREAMING SELL" in t) or ("SQUEEZE" in t) or ("HIGH DEBT" in t))
                check(f"[Tops] {tick} has Valuation/Health sections", "VALUATION" in t and "HEALTH" in t)
                check(f"[Tops] {tick} has 13F row", "13F" in t)
                page.screenshot(path=f"{SHOTS}/mobile-tops-{tick}.png")
                break
        else:
            check("[Tops] any Tops card found", False, "no REGN/COST/KO card")
    else:
        check("[Tops] Tops toggle found", False)

    # Switch to Monthly tab (Bottoms monthly: ALNY)
    page.goto(URL, wait_until="domcontentloaded")
    wait_for_cards(page)
    mon_btn = page.locator("text=Monthly").first
    if mon_btn.count():
        mon_btn.click()
        time.sleep(1.5)
        overflow_check(page, "[Monthly] no horizontal overflow")
        info = find_card(page, "ALNY")
        check("[Monthly] ALNY card found", info is not None, str(info))
        if info:
            t = card_text(page, "ALNY")
            check("[Monthly] ALNY months-touching", "Months touching" in t or "month" in t.lower())
            check("[Monthly] ALNY has Valuation/Health", "VALUATION" in t and "HEALTH" in t)
            page.screenshot(path=f"{SHOTS}/mobile-monthly-alny.png")
    else:
        check("[Monthly] Monthly toggle found", False)


def open_popup(page, ticker):
    """Click the desktop table row for `ticker` and tag the popup. Returns True
    if the popup opened."""
    found = page.evaluate(
        """(ticker) => {
      const rows = Array.from(document.querySelectorAll('tr'));
      const re = new RegExp('\\\\b' + ticker + '\\\\b');
      const row = rows.find(r => {
        const cells = r.querySelectorAll('td');
        if (!cells.length) return false;
        return re.test((cells[0].textContent || ''));
      });
      if (!row) return false;
      row.setAttribute('data-probe-row', ticker);
      return true;
    }""",
        ticker,
    )
    if not found:
        return False
    page.locator(f"[data-probe-row='{ticker}']").first.click()
    time.sleep(1.0)
    return page.evaluate(
        """(ticker) => {
      const els = Array.from(document.querySelectorAll('div')).filter(
        e => (e.innerText || '').includes('Why this score') &&
             new RegExp('(^|\\\\n)\\\\s*' + ticker + '\\\\b').test(e.innerText || ''));
      els.sort((a, b) => a.innerText.length - b.innerText.length);
      if (!els.length) return false;
      els[0].setAttribute('data-probe-popup', '1');
      return true;
    }""",
        ticker,
    )


def probe_desktop_pills(page):
    print("\n===== DESKTOP POPUP PILL HIGHLIGHTS (1440px) =====")
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(URL, wait_until="domcontentloaded")
    wait_for_cards(page)

    # MU table-row R40 pill (ground truth from the table)
    page.evaluate(
        """() => {
      const rows = Array.from(document.querySelectorAll('tr'));
      const row = rows.find(r => {
        const cells = r.querySelectorAll('td');
        return cells.length && /\\bMU\\b/.test(cells[0].textContent || '');
      });
      if (row) row.setAttribute('data-probe-row', 'MU');
    }"""
    )
    table_pill = pill_info(page, "[data-probe-row='MU']", "461\\.0")
    check(
        "[Desktop] MU table row R40 461.0 has green pill",
        table_pill.get("found") and color_kind(table_pill.get("bg")) == "green",
        str(table_pill),
    )

    # MU popup
    ok = open_popup(page, "MU")
    check("[Desktop] MU popup opened", ok)
    if ok:
        pop_pill = check_pill(page, "[Desktop] MU popup R40 461.0 green pill",
                              "[data-probe-popup='1']", "461\\.0", "green")
        if table_pill.get("found") and pop_pill.get("found"):
            check(
                "[Desktop] MU popup R40 pill bg matches table pill bg exactly",
                pop_pill.get("bg") == table_pill.get("bg"),
                f"popup={pop_pill.get('bg')} table={table_pill.get('bg')}",
            )
            check(
                "[Desktop] MU popup R40 pill padding/radius match table",
                pop_pill.get("padding") == table_pill.get("padding")
                and pop_pill.get("borderRadius") == table_pill.get("borderRadius"),
                f"popup pad={pop_pill.get('padding')} radius={pop_pill.get('borderRadius')} "
                f"table pad={table_pill.get('padding')} radius={table_pill.get('borderRadius')}",
            )
        check_pill(page, "[Desktop] MU popup R40 FCF 401.2 green pill",
                   "[data-probe-popup='1']", "401\\.2", "green")
        check_pill(page, "[Desktop] MU popup Insiders sold $25.7M red pill",
                   "[data-probe-popup='1']", "25\\.7M", "red")
        check_pill(page, "[Desktop] MU popup 13F Net +$269M green pill",
                   "[data-probe-popup='1']", "Net \\+\\$269M", "green")
        page.screenshot(path=f"{SHOTS}/desktop-mu-popup.png")
        page.keyboard.press("Escape")
        time.sleep(0.5)

    # NVDA popup
    ok = open_popup(page, "NVDA")
    check("[Desktop] NVDA popup opened (pills)", ok)
    if ok:
        check_pill(page, "[Desktop] NVDA popup R40 170.4 green pill",
                   "[data-probe-popup='1']", "170\\.4", "green")
        check_pill(page, "[Desktop] NVDA popup Insiders sold $960M red pill",
                   "[data-probe-popup='1']", "960M", "red")
        check_pill(page, "[Desktop] NVDA popup 13F Net +$958M green pill",
                   "[data-probe-popup='1']", "Net \\+\\$958M", "green")
        page.keyboard.press("Escape")
        time.sleep(0.5)

    # ONDS popup
    ok = open_popup(page, "ONDS")
    check("[Desktop] ONDS popup opened (pills)", ok)
    if ok:
        check_pill(page, "[Desktop] ONDS popup R40 1,470.8 green pill",
                   "[data-probe-popup='1']", "1,470\\.8", "green")
        check_pill(page, "[Desktop] ONDS popup Insiders $38K plain (no pill)",
                   "[data-probe-popup='1']", "38K", "plain")
        t = page.locator("[data-probe-popup='1']").first.inner_text()
        check("[Desktop] ONDS popup 13F No moves", "No moves" in t)
        page.keyboard.press("Escape")
        time.sleep(0.5)


def font_size_of(page, container_sel, pattern):
    """Computed font-size of the smallest element inside a container whose
    trimmed text matches `pattern` (regex). Returns e.g. '13.5px' or None."""
    return page.evaluate(
        """([sel, pattern]) => {
      const c = document.querySelector(sel);
      if (!c) return null;
      const re = new RegExp(pattern);
      const els = Array.from(c.querySelectorAll('*')).filter(
        e => re.test((e.textContent || '').trim()));
      if (!els.length) return null;
      els.sort((a, b) => (a.textContent.length - b.textContent.length));
      return getComputedStyle(els[0]).fontSize;
    }""",
        [container_sel, pattern],
    )


def check_font(page, name, container_sel, pattern, expect):
    got = font_size_of(page, container_sel, pattern)
    check(name, got == expect, f"got {got}, expected {expect}")


def label_style(page, container_sel, pattern):
    """Computed style of the smallest element matching `pattern`: font weight,
    text color, effective background (first non-transparent ancestor bg), and
    the WCAG contrast ratio between them."""
    return page.evaluate(
        """([sel, pattern]) => {
      const c = document.querySelector(sel);
      if (!c) return {error: 'no container ' + sel};
      const re = new RegExp(pattern);
      const els = Array.from(c.querySelectorAll('*')).filter(
        e => re.test((e.textContent || '').trim()));
      if (!els.length) return {error: 'no match for /' + pattern + '/'};
      els.sort((a, b) => a.textContent.length - b.textContent.length);
      const el = els[0];
      const cs = getComputedStyle(el);
      let bg = null, node = el;
      while (node && node !== document.documentElement) {
        const b = getComputedStyle(node).backgroundColor;
        if (b && b !== 'rgba(0, 0, 0, 0)' && b !== 'transparent') { bg = b; break; }
        node = node.parentElement;
      }
      if (!bg) bg = getComputedStyle(document.body).backgroundColor || 'rgb(255, 255, 255)';
      function parse(s){ const m = (s||'').match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)/); return m ? [+m[1], +m[2], +m[3]] : [0,0,0]; }
      function lum(rgb){ const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126*f(rgb[0]) + 0.7152*f(rgb[1]) + 0.0722*f(rgb[2]); }
      const L1 = lum(parse(cs.color)), L2 = lum(parse(bg));
      const ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05);
      return {weight: cs.fontWeight, color: cs.color, bg: bg,
              contrast: Math.round(ratio * 10) / 10, text: el.textContent.trim().slice(0, 20)};
    }""",
        [container_sel, pattern],
    )


def check_label(page, name, container_sel, pattern, expect_kind=None, min_contrast=4.5):
    """Bold + high-contrast check. expect_kind: None (any color, e.g. section
    labels) | 'green' | 'red' (PROS/CONS keep their meaning colors)."""
    info = label_style(page, container_sel, pattern)
    if "error" in info:
        check(name, False, str(info))
        return info
    try:
        w = int(info.get("weight") or 0)
    except ValueError:
        w = 700 if info.get("weight") == "bold" else 400
    ok = w >= 700 and (info.get("contrast") or 0) >= min_contrast
    if expect_kind:
        ok = ok and color_kind(info.get("color")) == expect_kind
    check(name, ok, str(info))
    return info


def probe_desktop_front(page):
    """Desktop popup FRONT font sizes (post-bump) + no-inner-scroll fit check.
    NVDA popup at 1440x900. The old popup was rejected partly for its inner
    scroll, so the whole front must fit in the viewport with no modal scroll."""
    print("\n===== DESKTOP POPUP FRONT FONTS + FIT (1440x900) =====")
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(URL, wait_until="domcontentloaded")
    wait_for_cards(page)
    ok = open_popup(page, "NVDA")
    check("[Desktop-front] NVDA popup opened", ok)
    if not ok:
        return
    sel = "[data-probe-popup='1']"
    # header unchanged
    check_font(page, "[Desktop-front] ticker 19px (unchanged)", sel, "^NVDA$", "19px")
    check_font(page, "[Desktop-front] score pill 14px (unchanged)", sel, "^6/10$", "14px")
    # bumped sizes
    check_font(page, "[Desktop-front] field row value 13.5px", sel, "^15\\.7$", "13.5px")
    check_font(page, "[Desktop-front] field row label 13.5px", sel, "^Fwd P/E$", "13.5px")
    check_font(page, "[Desktop-front] P/E second line 12px", sel, "26\\.2 at high", "12px")
    check_font(page, "[Desktop-front] FCF second line 12px", sel, "58\\.9% YoY", "12px")
    check_font(page, "[Desktop-front] insider counts second line 12px", sel, "0B/5S", "12px")
    check_font(page, "[Desktop-front] short days second line 12px", sel, "^1\\.8d$", "12px")
    check_font(page, "[Desktop-front] target % second line 12px", sel, "^\\+69%$", "12px")
    check_font(page, "[Desktop-front] section label 11px", sel, "^VALUATION$", "11px")
    check_font(page, "[Desktop-front] flag pill 11px", sel, "OPPORTUNITY", "11px")
    check_font(page, "[Desktop-front] RSI line 13px", sel, "RSI 32\\.5", "13px")
    check_font(page, "[Desktop-front] Vol line 13px", sel, "Vol", "13px")
    check_font(page, "[Desktop-front] vs-TTM line 13px", sel, "vs TTM high", "13px")
    check_font(page, "[Desktop-front] price 17px", sel, "^\\$145\\.98$", "17px")
    check_font(page, "[Desktop-front] day change 13px", sel, "3\\.3% today", "13px")
    check_font(page, "[Desktop-front] 13F move row 13px", sel, "^Third Point$", "13px")
    check_font(page, "[Desktop-front] Analysis toggle 14px", sel, "Why this score", "14px")
    check_font(page, "[Desktop-front] flip hint 12px", sel, "Click card to flip", "12px")
    # section labels: bold + high-contrast (theme-aware primary text color)
    for lbl in ["VALUATION", "HEALTH", "SENTIMENT"]:
        check_label(page, f"[Desktop-front] {lbl} label bold + high-contrast",
                    sel, f"^{lbl}$")

    # fit: whole front visible in the 900px viewport with no inner scroll
    fit = page.evaluate(
        """() => {
      const pop = document.querySelector("[data-probe-popup='1']");
      const out = {};
      const hint = Array.from(pop.querySelectorAll('*')).find(
        e => (e.textContent || '').includes('Click card to flip'));
      if (hint) {
        const r = hint.getBoundingClientRect();
        out.hintBottom = Math.round(r.bottom);
        out.viewportH = window.innerHeight;
      }
      // walk up from the popup looking for an inner scroller (not body/html)
      let node = pop, scrollers = [];
      while (node && node !== document.body) {
        const cs = getComputedStyle(node);
        if ((cs.overflowY === 'auto' || cs.overflowY === 'scroll') &&
            node.scrollHeight > node.clientHeight + 1) {
          scrollers.push({tag: node.tagName, sh: node.scrollHeight, ch: node.clientHeight});
        }
        node = node.parentElement;
      }
      out.innerScrollers = scrollers;
      out.popScroll = {sh: pop.scrollHeight, ch: pop.clientHeight};
      return out;
    }"""
    )
    check(
        "[Desktop-front] whole front fits in viewport (hint visible)",
        fit.get("hintBottom") is not None and fit["hintBottom"] <= fit["viewportH"],
        str(fit),
    )
    check(
        "[Desktop-front] no inner scroller on the modal",
        not fit.get("innerScrollers"),
        str(fit.get("innerScrollers")),
    )
    page.screenshot(path=f"{SHOTS}/desktop-nvda-popup-front.png")

    # Analysis body font (open the toggle; must not flip)
    page.evaluate(
        """() => {
      const pop = document.querySelector("[data-probe-popup='1']");
      const els = Array.from(pop.querySelectorAll('*')).filter(
        e => (e.textContent || '').includes('Why this score'));
      if (els.length) els[els.length - 1].click();
    }"""
    )
    time.sleep(0.5)
    check_font(page, "[Desktop-front] Analysis body 13.5px", sel, "Value \\(1/2\\)", "13.5px")
    page.keyboard.press("Escape")
    time.sleep(0.5)


def probe_desktop_fonts(page):
    print("\n===== DESKTOP POPUP FLIP-BACK FONTS (1440px) =====")
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(URL, wait_until="domcontentloaded")
    wait_for_cards(page)
    # click NVDA row in the table
    row = page.locator("tr", has_text="NVDA").first
    if not row.count():
        # fallback: any element with NVDA text in table area
        row = page.locator("text=NVDA").first
    check("[Desktop] NVDA row found", row.count() > 0)
    if row.count():
        row.click()
        time.sleep(1.0)
        popup = page.evaluate(
            """() => {
          const els = Array.from(document.querySelectorAll('div')).filter(e => (e.innerText||'').includes('Why this score') && (e.innerText||'').includes('NVDA'));
          els.sort((a,b) => a.innerText.length - b.innerText.length);
          if (!els.length) return null;
          els[0].setAttribute('data-probe-popup', '1');
          return true;
        }"""
        )
        check("[Desktop] NVDA popup opened", popup is True)
        if popup:
            page.screenshot(path=f"{SHOTS}/desktop-nvda-popup.png")
            # control: front × must be top-right
            xs_front = x_scan(page, "[data-probe-popup='1']")
            check(
                "[Desktop] popup FRONT × is top-right",
                xs_front and xs_front["hits"] and all(h >= 80 for h in xs_front["hits"]),
                str(xs_front),
            )
            # click the card to flip
            page.locator("[data-probe-popup='1']").first.click(position={"x": 30, "y": 30})
            time.sleep(0.8)
            # BUG CHECK (John, 2026-11-20): back × was top-LEFT on the live build.
            # Must be top-right, like the front.
            xs_back = x_scan(page, "[data-probe-popup='1']")
            check(
                "[Desktop] popup BACK × is top-right (not top-left)",
                xs_back and xs_back["hits"] and all(h >= 80 for h in xs_back["hits"]),
                str(xs_back),
            )
            fonts = page.evaluate(
                """() => {
              const pop = document.querySelector("[data-probe-popup='1']");
              const out = {backText: (pop.innerText||'').slice(0, 400)};
              const all = Array.from(pop.querySelectorAll('*'));
              // call-out line: element containing '13F' and '$958M' or 'bought $958M'
              const co = all.filter(e => /bought \\$958M/.test(e.textContent||'') && (e.children.length <= 3));
              if (co.length) {
                const cs = getComputedStyle(co[0]);
                out.callout = {fontSize: cs.fontSize, text: co[0].textContent.trim().slice(0,40)};
              }
              const pros = all.filter(e => (e.textContent||'').trim() === 'PROS');
              if (pros.length) {
                const cs = getComputedStyle(pros[0]);
                out.prosLabel = {fontSize: cs.fontSize};
              }
              const cons = all.filter(e => (e.textContent||'').trim() === 'CONS');
              if (cons.length) {
                const cs = getComputedStyle(cons[0]);
                out.consLabel = {fontSize: cs.fontSize};
              }
              return out;
            }"""
            )
            check("[Desktop] popup back shows call-outs", "What stands out" in (fonts.get("backText") or ""))
            co = fonts.get("callout") or {}
            check("[Desktop] back call-out lines are 15px", co.get("fontSize") == "15px", str(co))
            pl = fonts.get("prosLabel") or {}
            check("[Desktop] PROS label is 11px", pl.get("fontSize") == "11px", str(pl))
            cl = fonts.get("consLabel") or {}
            check("[Desktop] CONS label is 11px", cl.get("fontSize") == "11px", str(cl))
            # PROS/CONS labels: bold, keep green/red meaning colors, high-contrast
            check_label(page, "[Desktop] back PROS label bold + green + high-contrast",
                        "[data-probe-popup='1']", "^PROS$", "green")
            check_label(page, "[Desktop] back CONS label bold + red + high-contrast",
                        "[data-probe-popup='1']", "^CONS$", "red")
            if page.evaluate(
                """() => {
              const pop = document.querySelector("[data-probe-popup='1']");
              return pop ? (pop.innerText || '').includes('RECENT NEWS') : false;
            }"""
            ):
                check_label(page, "[Desktop] back RECENT NEWS label bold + high-contrast",
                            "[data-probe-popup='1']", "^RECENT NEWS$")
            else:
                print("INFO [Desktop] no RECENT NEWS section on the popup back")
            page.screenshot(path=f"{SHOTS}/desktop-nvda-popup-back.png")
            # close with Esc
            page.keyboard.press("Escape")
            time.sleep(0.5)


def probe_dark_labels(page):
    """Dark-theme check: section labels must be bold + near-white on the dark
    card (literal white in dark mode, near-black in light mode)."""
    print("\n===== DARK THEME LABELS (1440x900, color_scheme=dark) =====")
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(URL, wait_until="domcontentloaded")
    wait_for_cards(page)
    ok = open_popup(page, "NVDA")
    check("[Dark] NVDA popup opened", ok)
    if not ok:
        return
    sel = "[data-probe-popup='1']"
    info = label_style(page, sel, "^VALUATION$")
    if "error" in info:
        check("[Dark] VALUATION label found", False, str(info))
        return
    # near-white text: all channels high
    m = re.match(r"rgba?\((\d+),\s*(\d+),\s*(\d+)", info.get("color") or "")
    light = bool(m and all(int(v) >= 200 for v in m.groups()))
    try:
        w = int(info.get("weight") or 0)
    except ValueError:
        w = 700 if info.get("weight") == "bold" else 400
    check("[Dark] VALUATION label bold", w >= 700, str(info))
    check("[Dark] VALUATION label near-white text", light, str(info))
    check("[Dark] VALUATION label high-contrast vs dark card",
          (info.get("contrast") or 0) >= 4.5, str(info))
    page.keyboard.press("Escape")
    time.sleep(0.5)


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(has_touch=True, is_mobile=True, device_scale_factor=2)
        page = ctx.new_page()
        try:
            probe_mobile(page, 390, "390")
        except Exception as e:
            check("390 mobile probe crashed", False, repr(e)[:300])
        try:
            probe_mobile(page, 360, "360")
        except Exception as e:
            check("360 mobile probe crashed", False, repr(e)[:300])
        try:
            probe_tops_monthly(page)
        except Exception as e:
            check("tops/monthly probe crashed", False, repr(e)[:300])
        ctx2 = browser.new_context()
        page2 = ctx2.new_page()
        try:
            probe_desktop_fonts(page2)
        except Exception as e:
            check("desktop fonts probe crashed", False, repr(e)[:300])
        try:
            probe_desktop_pills(page2)
        except Exception as e:
            check("desktop pills probe crashed", False, repr(e)[:300])
        try:
            probe_desktop_front(page2)
        except Exception as e:
            check("desktop front probe crashed", False, repr(e)[:300])
        ctx3 = browser.new_context(color_scheme="dark")
        page3 = ctx3.new_page()
        try:
            probe_dark_labels(page3)
        except Exception as e:
            check("dark labels probe crashed", False, repr(e)[:300])
        browser.close()

    passed = sum(1 for _, ok, _ in results if ok)
    failed = [r for r in results if not r[1]]
    print(f"\n===== SUMMARY: {passed}/{len(results)} passed, {len(failed)} failed =====")
    for name, _, detail in failed:
        print("FAILED: " + name + ((" — " + detail) if detail else ""))
    with open("/tmp/probe_results.json", "w") as f:
        json.dump(
            [{"name": n, "ok": o, "detail": d} for n, o, d in results], f, indent=1
        )


if __name__ == "__main__":
    main()
