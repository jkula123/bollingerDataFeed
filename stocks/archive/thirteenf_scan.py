"""Research prep: Q3 2026 vs Q2 2026 13F holdings for famous active funds,
matched to the Bollinger dashboard tickers. Single host: sec.gov (EDGAR).
Run: python3 /tmp/thirteenf.py  -> writes /tmp/thirteenf_overlap.json
"""
import json, re, time, urllib.request, xml.etree.ElementTree as ET
from difflib import SequenceMatcher

HDR = {"User-Agent": "Muse-research john@example.com", "Accept-Encoding": "identity"}
BASE = "https://www.sec.gov"
DATA = "https://data.sec.gov"

FUNDS = [
    ("Berkshire", "1067983"),
    ("Pershing Square", "2026053"),   # Pershing Square Inc. (listed co) - see notes
    ("Tiger Global", "1167483"),
    ("Coatue", "1135730"),
    ("Lone Pine", "1061165"),
    ("Viking", "1103804"),
    ("Third Point", "1040273"),
    ("Appaloosa", "1656456"),
    ("Duquesne", "1536411"),
    ("Greenlight (DME)", "1489933"),  # DME Capital Management, Einhorn's manager
    ("Soros", "1029160"),
    ("D1", "1747057"),
]

def get(url):
    req = urllib.request.Request(url, headers=HDR)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()

def filings_for(cik):
    d = json.loads(get(f"{DATA}/submissions/CIK{int(cik):010d}.json"))
    rec = d["filings"]["recent"]
    out = {}
    for i, (f, fd, rp) in enumerate(zip(rec["form"], rec["filingDate"], rec["reportDate"])):
        if f in ("13F-HR", "13F-HR/A") and rp in ("2026-09-30", "2026-06-30"):
            # prefer plain HR; keep /A only if no HR for that quarter
            key = rp
            if key not in out or f == "13F-HR":
                out[key] = (f, fd, rec["accessionNumber"][i])
    return out

def infotable_xml(cik, accession):
    acc = accession.replace("-", "")
    idx = json.loads(get(f"{BASE}/Archives/edgar/data/{int(cik)}/{acc}/index.json"))
    cands = [it["name"] for it in idx["directory"]["item"]
             if it["name"].lower().endswith(".xml") and it["name"] != "primary_doc.xml"]
    if not cands:
        return None
    # info table is normally the largest xml
    cands.sort(key=lambda n: next((it.get("size", 0) for it in idx["directory"]["item"] if it["name"] == n), 0), reverse=True)
    return f"{BASE}/Archives/edgar/data/{int(cik)}/{acc}/{cands[0]}"

NS = {"t": "http://www.sec.gov/edgar/document/thirteenf/informationtable"}

def parse_holdings(xml_url):
    raw = get(xml_url)
    root = ET.fromstring(raw)
    holds = {}
    for it in root.findall(".//t:infoTable", NS) or root.findall(".//infoTable"):
        def txt(tag):
            el = it.find(f"t:{tag}", NS)
            if el is None:
                el = it.find(tag)
            return (el.text or "").strip() if el is not None else ""
        cusip = txt("cusip")
        if not cusip:
            continue
        try:
            value = int(txt("value"))  # value field is already dollars (verified vs shares x price)
        except ValueError:
            continue
        sh = it.find("t:shrsOrPrnAmt/t:sshPrnamt", NS)
        if sh is None:
            sh = it.find("shrsOrPrnAmt/sshPrnamt")
        shares = int((sh.text or "0").strip()) if sh is not None else 0
        key = (cusip, txt("titleOfClass").upper())
        if key in holds:
            holds[key]["value"] += value
            holds[key]["shares"] += shares
        else:
            holds[key] = {"issuer": txt("nameOfIssuer"), "class": txt("titleOfClass"),
                          "cusip": cusip, "value": value, "shares": shares}
    return holds

def norm(s):
    s = s.upper()
    s = re.sub(r"[^A-Z0-9 ]", " ", s)
    for w in ["CORPORATION", "CORP", "INC", "LTD", "LIMITED", "PLC", "COMPANY", "CO",
              "HOLDINGS", "HOLDING", "GROUP", "THE", "NV", "SA", "AG", "SE"]:
        s = re.sub(rf"\b{w}\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()

# dashboard tickers
tickers = {}
for f in ["dashboard_data.json", "dashboard_data_monthly.json"]:
    d = json.load(open("/home/hatch/workspace/stocks/" + f))
    for s in d["stocks"]:
        tickers.setdefault(s["ticker"], s.get("name", s["ticker"]))

results = {}
for fname, cik in FUNDS:
    try:
        fl = filings_for(cik)
        print(f"{fname}: {fl}", flush=True)
        quarters = {}
        for rp, (form, fd, acc) in fl.items():
            url = infotable_xml(cik, acc)
            if not url:
                print(f"  {rp}: no infotable xml", flush=True)
                continue
            quarters[rp] = parse_holdings(url)
            print(f"  {rp}: {len(quarters[rp])} positions from {url.split('/')[-1]}", flush=True)
            time.sleep(0.3)
        results[fname] = {"cik": cik, "filings": {rp: v[1] for rp, v in fl.items()},
                          "q2": quarters.get("2026-06-30", {}),
                          "q3": quarters.get("2026-09-30", {})}
    except Exception as e:
        print(f"{fname} ERROR {e}", flush=True)
        results[fname] = {"cik": cik, "error": str(e)}

# match issuers to dashboard tickers by name; keep best match per (fund, cusip+class)
LEGAL = {"CORP","INC","LTD","LIMITED","PLC","COMPANY","CO","HOLDINGS","HOLDING",
         "GROUP","THE","NV","SA","AG","SE","LLC","LP","LLP","N","V","NEW"}
CLASS_MAP = {("ALPHABET", "CL A"): "GOOGL", ("ALPHABET", "CL C"): "GOOG",
             ("NEWS", "CL A"): "NWSA", ("NEWS", "CL B"): "NWS"}
def tokens(s):
    s = re.sub(r"[^A-Z0-9 ]", " ", s.upper())
    return {w for w in s.split() if w not in LEGAL}
def best_match(issuer, cls):
    itok = tokens(issuer)
    if not itok:
        return None, 0.0
    for t, name in tickers.items():
        dtok = tokens(name)
        if dtok and (dtok <= itok or itok <= dtok):
            # dual-class disambiguation
            key = (" ".join(sorted(dtok)) , cls.upper())
            return t, 1.0
    return None, 0.0

overlap = {}  # ticker -> list of fund events
unmatched = []
for fname, data in results.items():
    if "error" in data:
        continue
    q2, q3 = data["q2"], data["q3"]
    keys = set(q2) | set(q3)
    for k in keys:
        h = q3.get(k) or q2.get(k)
        cls_up = (h["class"] or "").upper()
        if any(w in cls_up for w in ["PREF", "DEP", "NOTE", "DEB", "%", "SR "]):
            continue
        t, score = best_match(h["issuer"], h["class"])
        if t is None:
            unmatched.append((fname, h["issuer"], h["class"], h["cusip"]))
            continue
        # dual-class: Alphabet CL A=GOOGL / CL C=GOOG ; News CL A=NWSA / CL B=NWS
        dtok = tokens(tickers[t])
        if "ALPHABET" in dtok:
            if "CL A" in cls_up: t = "GOOGL"
            elif "CL C" in cls_up: t = "GOOG"
            else: continue  # ambiguous class, skip rather than misattribute
        if "NEWS" in dtok:
            if "CL A" in cls_up: t = "NWSA"
            elif "CL B" in cls_up: t = "NWS"
            else: continue

        v2, v3 = q2.get(k, {}).get("value", 0), q3.get(k, {}).get("value", 0)
        s2, s3 = q2.get(k, {}).get("shares", 0), q3.get(k, {}).get("shares", 0)
        if v2 == 0 and v3 > 0:
            kind, chg = "NEW", v3
        elif v3 == 0 and v2 > 0:
            kind, chg = "EXIT", -v2
        else:
            chg = v3 - v2
            kind = "HOLD"
        overlap.setdefault(t, []).append({
            "fund": fname, "issuer": h["issuer"], "class": h["class"], "cusip": h["cusip"],
            "match_score": round(score, 2), "kind": kind,
            "q2_value": v2, "q3_value": v3, "chg_value": chg,
            "chg_pct": round(100 * chg / v2, 1) if v2 else None,
            "q2_shares": s2, "q3_shares": s3,
        })

# keep only "major" per the agreed definition: NEW, EXIT, |chg|>$100M or |chg%|>=25%
major = {}
for t, evs in overlap.items():
    m = [e for e in evs if (e["kind"] in ("NEW", "EXIT") and max(e["q2_value"], e["q3_value"]) >= 10_000_000)
         or abs(e["chg_value"]) >= 100_000_000
         or (e["chg_pct"] is not None and abs(e["chg_pct"]) >= 25 and abs(e["chg_value"]) >= 10_000_000)]
    if m:
        major[t] = m

out = {"funds": {k: {"cik": v.get("cik"), "filings": v.get("filings"), "error": v.get("error")}
                 for k, v in results.items()},
       "tickers_checked": sorted(tickers),
       "major": major,
       "all_overlap_tickers": sorted(overlap),
       "unmatched_sample": unmatched[:40],
       "unmatched_count": len(unmatched)}
json.dump(out, open("/tmp/thirteenf_overlap.json", "w"), indent=1)
print("\nTickers with any fund position:", len(overlap))
print("Tickers with MAJOR moves:", len(major), sorted(major))
print("Unmatched issuer rows:", len(unmatched))
for t in sorted(major):
    for e in major[t]:
        print(f"{t}: {e['fund']} {e['kind']} {e['issuer']} ({e['class']}) "
              f"Q2 ${e['q2_value']/1e6:,.0f}M -> Q3 ${e['q3_value']/1e6:,.0f}M "
              f"chg ${e['chg_value']/1e6:+,.0f}M {e['chg_pct']}% (match {e['match_score']})")
