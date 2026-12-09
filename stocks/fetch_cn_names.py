#!/usr/bin/env python3
"""Merge Chinese short names (name_cn) into cn_universe.json.

Source: the same official CSIndex CSI 300 close-weight file used by
build_cn_universe.py (000300closeweight.xls) — its 成份券名称 column
carries the Chinese short name for every constituent (Yahoo has no
Chinese names). build_cn_universe.py now captures name_cn on a full
rebuild; this script refreshes just the names in the existing file
without re-fetching Yahoo sectors, e.g. after a constituent change.

Usage:
  fetch_cn_names.py [--file PATH]   (default: download the xls fresh)
"""
import argparse
import io
import json
import sys
from pathlib import Path

import pandas as pd
import requests

HERE = Path(__file__).resolve().parent
UNIVERSE = HERE / "cn_universe.json"
XLS_URL = ("https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/"
           "file/autofile/closeweight/000300closeweight.xls")
UA_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                            "AppleWebKit/537.36 Chrome/120 Safari/537.36"}
CODE_COL = "成份券代码Constituent Code"
NAME_CN_COL = "成份券名称Constituent Name"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", help="use a local copy of the csindex xls")
    args = ap.parse_args()
    if args.file:
        raw = Path(args.file).read_bytes()
    else:
        r = requests.get(XLS_URL, headers=UA_HEADERS, timeout=60)
        r.raise_for_status()
        raw = r.content
    df = pd.read_excel(io.BytesIO(raw), engine="calamine")
    names = {}
    for _, row in df.iterrows():
        code = str(row[CODE_COL]).strip().zfill(6)
        name_cn = str(row[NAME_CN_COL]).strip()
        if name_cn and name_cn != "nan":
            names[code] = name_cn
    print(f"{len(names)} Chinese names from csindex file")
    data = json.loads(UNIVERSE.read_text())
    missing = []
    for c in data.get("constituents", []):
        name_cn = names.get(c["code"])
        if name_cn:
            c["name_cn"] = name_cn
        else:
            missing.append(c["ticker"])
    UNIVERSE.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    total = len(data.get("constituents", []))
    print(f"wrote {UNIVERSE} — name_cn on {total - len(missing)}/{total}"
          + (f"; missing: {', '.join(missing)}" if missing else ""))
    return 0 if not missing else 1


if __name__ == "__main__":
    sys.exit(main())
