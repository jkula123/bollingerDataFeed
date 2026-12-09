"""Per-ticker news for the Bollinger dashboard card backs.

Uses Yahoo Finance headlines via yfinance (no API key needed). Items carry a
title, a short summary, provider and publish date — enough for a brief
"what happened" line on the card back, without fetching any article.

refresh_news.py is the SOLE writer of the `news` field in the dashboard
JSONs. The dump scripts never fetch news; they only carry the previous
run's `news` lists forward (see carry_forward()) so a data regeneration
does not wipe the card-back news.
"""
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yfinance as yf

MAX_ITEMS = 3          # items shown per stock on the card back
WINDOW_DAYS = 7        # only items from the last 7 days
SUMMARY_LEN = 140      # summary truncated to ~140 chars

# Titles matching one of these rank first — the "critical news that could
# move the stock" filter. Matched case-insensitively on word boundaries, so
# "ban" does not fire on "bank" and "sued" does not fire on "pursued".
IMPACT_KEYWORDS = (
    "earnings", "guidance", "forecast", "beats", "misses", "FDA", "approval",
    "trial", "lawsuit", "sued", "SEC", "DOJ", "investigation", "downgrade",
    "upgrade", "price target", "merger", "acquisition", "buyout", "CEO",
    "CFO", "resigns", "recall", "ban", "tariff", "contract", "dividend",
    "buyback", "split", "bankruptcy", "default", "breach", "hack", "outage",
    "strike",
)
_IMPACT_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(k) for k in IMPACT_KEYWORDS) + r")\b",
    re.IGNORECASE,
)

# Titles matching one of these are dropped before any ranking or judging —
# they are never news about the stock: opinion/advice pieces, ETF flow
# stories, and market-wide roundups. Kept deliberately narrow so real news
# is never dropped; anything ambiguous goes to the AI judge instead.
_JUNK_PATTERNS = (
    re.compile(r"^should (you|i|we)\b", re.IGNORECASE),
    re.compile(r"\b\d+ reasons? (to|for)\b", re.IGNORECASE),
    re.compile(r"\bis\b[^?]{0,40}\ba (buy|sell|hold)\b", re.IGNORECASE),
    re.compile(r"\bbuy,? hold or sell\b", re.IGNORECASE),
    re.compile(r"\blooks (undervalued|overvalued|cheap|expensive)\b", re.IGNORECASE),
    re.compile(r"\b(stock|shares?)( i'?d| i would) buy\b", re.IGNORECASE),
    re.compile(r"\bbest .* stocks? to buy\b", re.IGNORECASE),
    re.compile(r"^(stock market today|dow jones futures|stock market news|futures (rise|fall|mixed|slip|gain))", re.IGNORECASE),
)
_ETF_FLOW_HINTS = ("spdr", "qqq", "invesco", "ishares", "etf", "vanguard",
                   "select sector")


def is_junk(title, provider=""):
    """True if the title is deterministically not news about the stock."""
    if not title:
        return True
    for pat in _JUNK_PATTERNS:
        if pat.search(title):
            return True
    # ETF rebalance flow stories, e.g. GuruFocus "SPDR ... Adds Apple and
    # Microsoft on Nov. 18" — an index-fund holding change, not company news.
    if provider and provider.lower().startswith("gurufocus") and "adds" in title.lower():
        low = title.lower()
        if any(h in low for h in _ETF_FLOW_HINTS):
            return True
    return False


# Words stripped from company names before matching (legal/form words that
# carry no identity, so they must not count as a mention).
_NAME_STOPWORDS = {
    "inc", "corp", "corporation", "ltd", "llc", "co", "company", "holdings",
    "holding", "group", "technologies", "technology", "tech", "international",
    "global", "industries", "industry", "systems", "solutions", "services",
    "partners", "brands", "foods", "platform", "platforms", "digital",
    "communications", "financial", "electric", "general", "the",
}

# Operating names headlines use instead of the legal name.
_NAME_ALIASES = {
    "GOOG": ("google",),
    "GOOGL": ("google",),
    "META": ("facebook",),
}


def _mention_terms(ticker, name):
    """Words that identify the company in a headline: the ticker (2+ chars)
    plus the distinctive words of its name."""
    terms = set()
    if ticker:
        for part in re.findall(r"[A-Za-z]+", ticker.lower()):
            if len(part) >= 2:
                terms.add(part)
    if name:
        for w in re.findall(r"[A-Za-z]+", name.lower()):
            if len(w) >= 4 and w not in _NAME_STOPWORDS:
                terms.add(w)
    for a in _NAME_ALIASES.get((ticker or "").upper(), ()):
        terms.add(a)
    return terms


def _mentions_company(text, terms):
    """True if any mention term appears as a whole word in the text."""
    if not text or not terms:
        return False
    words = set(re.findall(r"[A-Za-z]+", text.lower()))
    return bool(words & terms)


def _extract_url(c):
    """Article URL from a Yahoo news item. In current yfinance the URL
    fields are dicts {'url': ...}; older shapes were plain strings."""
    for k in ("canonicalUrl", "clickThroughUrl"):
        v = c.get(k)
        if isinstance(v, dict):
            u = v.get("url")
            if isinstance(u, str) and u:
                return u
        elif isinstance(v, str) and v:
            return v
    return ""


def _parse_pub_date(content):
    """Publish datetime (aware UTC) from a Yahoo news item, or None."""
    raw = content.get("pubDate")
    if isinstance(raw, str) and raw:
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    epoch = content.get("providerPublishTime")
    if isinstance(epoch, (int, float)) and epoch > 0:
        try:
            return datetime.fromtimestamp(epoch, tz=timezone.utc)
        except (ValueError, OSError, OverflowError):
            pass
    return None


def _clean_summary(text):
    """Collapse whitespace and truncate to ~SUMMARY_LEN chars at a word boundary."""
    if not isinstance(text, str):
        return ""
    text = " ".join(text.split())
    if len(text) <= SUMMARY_LEN:
        return text
    cut = text[:SUMMARY_LEN].rsplit(" ", 1)[0]
    return (cut or text[:SUMMARY_LEN]).rstrip(" ,;:") + "…"


def _fetch_items(ticker, name=None):
    """Raw kept items for one ticker: last-WINDOW_DAYS, non-video, with
    title/summary/provider/pubDate/url/_tier/_pub. Applies the junk
    pre-filter (opinion pieces, ETF flows, market roundups). Returns []
    on any fetch error — never raises, so a caller looping over hundreds
    of tickers cannot be killed by one bad response.
    """
    terms = _mention_terms(ticker, name)
    try:
        items = yf.Ticker(ticker).news
    except Exception:
        return []
    if not items:
        return []
    cutoff = datetime.now(timezone.utc) - timedelta(days=WINDOW_DAYS)
    kept = []
    try:
        for item in items:
            if not isinstance(item, dict):
                continue
            # yfinance nests the payload under 'content' in recent versions.
            c = item.get("content") or item
            if not isinstance(c, dict):
                continue
            if str(c.get("contentType", "")).upper() == "VIDEO":
                continue
            title = c.get("title")
            if not isinstance(title, str) or not title.strip():
                continue
            pub = _parse_pub_date(c)
            if pub is None or pub < cutoff:
                continue
            provider = c.get("provider")
            if isinstance(provider, dict):
                provider = provider.get("displayName") or ""
            provider = provider if isinstance(provider, str) else ""
            if is_junk(title.strip(), provider):
                continue
            summary = _clean_summary(c.get("summary") or c.get("description") or "")
            url = _extract_url(c)
            impact = bool(_IMPACT_RE.search(title))
            mentioned = _mentions_company(title + " " + summary, terms)
            tier = 0 if (mentioned and impact) else 1 if mentioned else 2 if impact else 3
            kept.append({
                "title": title.strip(),
                "summary": summary,
                "provider": provider,
                "pubDate": pub.isoformat(),
                "url": url,
                "_tier": tier,
                "_pub": pub,
            })
    except Exception:
        return []
    return kept


def fetch_news(ticker, name=None):
    """Up to MAX_ITEMS recent Yahoo headlines for one ticker.

    Keeps last-WINDOW_DAYS items only, excludes video items, applies the
    junk pre-filter. Ranks in tiers so a story about another company
    cannot outrank a story about this one:
      0 — mentions the company (title or summary) AND has an impact keyword
      1 — mentions the company, no impact keyword
      2 — impact keyword, but no company mention (sector/market stories)
      3 — neither
    Most recent first within each tier. Each item carries title, summary,
    provider, pubDate and url (canonicalUrl, else clickThroughUrl).
    Returns [] on any fetch error — never raises.

    Used only by refresh_news.py --legacy (emergency fallback). Chat
    lookups and the dashboard refresh both use fetch_candidates + AI
    judging instead (see news_scoring.md).
    """
    kept = _fetch_items(ticker, name)
    kept.sort(key=lambda x: x["_pub"], reverse=True)
    kept.sort(key=lambda x: x["_tier"])
    out = []
    for it in kept[:MAX_ITEMS]:
        out.append({k: it[k] for k in ("title", "summary", "provider", "pubDate", "url")})
    return out


def fetch_candidates(ticker, name=None, max_candidates=6):
    """Candidates for AI judging (see news_scoring.md).

    Tier 0-1 items (company mentioned) are all included; tier 2 items
    (impact keyword, no company mention — sector/market stories) are
    included only when fewer than MAX_ITEMS tier 0-1 items exist, since
    they are usually about another company. Tier 3 items (neither) are
    never included. Capped at max_candidates, tier first then most
    recent. Each item carries title, summary, provider, pubDate, url
    and tier (0-2) for the judge's reference.
    """
    kept = _fetch_items(ticker, name)
    kept.sort(key=lambda x: x["_pub"], reverse=True)
    kept.sort(key=lambda x: x["_tier"])
    core = [it for it in kept if it["_tier"] <= 1]
    extra = [it for it in kept if it["_tier"] == 2]
    chosen = core[:max_candidates]
    if len(chosen) < MAX_ITEMS:
        chosen += extra[:max_candidates - len(chosen)]
    out = []
    for it in chosen:
        row = {k: it[k] for k in ("title", "summary", "provider", "pubDate", "url")}
        row["tier"] = it["_tier"]
        out.append(row)
    return out


def carry_forward(results, out_path):
    """Attach the previous run's `news` lists to freshly generated rows.

    Called by the dump scripts just before they write their JSON: the old
    file's ticker→news map is re-applied so a regeneration keeps the
    card-back news that refresh_news.py wrote. Tickers new to the list
    get [] (their news lands on the next refresh_news.py run).
    """
    prev = {}
    try:
        p = Path(out_path)
        if p.exists():
            data = json.loads(p.read_text())
            prev = {r.get("ticker"): r.get("news") or []
                    for r in data.get("stocks", []) if isinstance(r, dict)}
    except Exception:
        prev = {}
    for r in results:
        r["news"] = prev.get(r.get("ticker"), [])
