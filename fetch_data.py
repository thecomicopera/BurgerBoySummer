#!/usr/bin/env python3
"""Fetch the raw USDA/FRED inputs for the Burger Boy Summer dashboard.

stdlib only. Cached files live in data/raw and data/.
Usage: python fetch_data.py [--refresh] [--offline]
"""
import argparse
import json
import os
import shutil
import sys
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
RAW = DATA / "raw"
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))

FRED_CSV = CONFIG["sources"]["fred_csv"].replace("&", "%26")
ERS_ZIP = CONFIG["sources"]["ers_machine_readable_zip"]
KEEP = ["heifersenteringherd.csv", "WholesalePrices.csv", "LivestockPrices.csv"]
MAX_AGE_HOURS = 24


def download(url: str, target: Path, force: bool = False) -> bool:
    if target.exists() and not force:
        age_h = (datetime.now(timezone.utc).timestamp() - target.stat().st_mtime) / 3600
        if age_h < MAX_AGE_HOURS:
            print(f"cached   {target.name} ({age_h:.1f}h old)")
            return False
    req = urllib.request.Request(url, headers={"User-Agent": "burger-boy-summer/1.0"})
    with urllib.request.urlopen(req, timeout=90) as resp:
        payload = resp.read()
    target.write_bytes(payload)
    print(f"downloaded {target.name} ({len(payload):,} bytes)")
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="ignore cache and re-download")
    ap.add_argument("--offline", action="store_true", help="never download; use what is on disk")
    args = ap.parse_args()
    DATA.mkdir(exist_ok=True)
    RAW.mkdir(exist_ok=True)

    fred_target = RAW / "ground_beef_price.csv"
    zip_target = RAW / "ers_livestock.zip"
    if not args.offline:
        download(FRED_CSV, fred_target, args.refresh)
        download(ERS_ZIP, zip_target, args.refresh)

    if not fred_target.exists() or not zip_target.exists():
        print("ERROR: missing raw inputs; run without --offline first", file=sys.stderr)
        return 1

    with zipfile.ZipFile(zip_target) as z:
        names = z.namelist()
        for name in names:
            leaf = name.rsplit("/", 1)[-1]
            if leaf in KEEP:
                out = DATA / leaf
                out.write_bytes(z.read(name))
                print(f"extracted {leaf} ({out.stat().st_size:,} bytes)")

    manifest = {
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "price_series": CONFIG["price_series"],
        "files": {p.name: p.stat().st_size for p in [fred_target, zip_target]},
        "sources": CONFIG["sources"],
    }
    (DATA / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("manifest written:", DATA / "manifest.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
