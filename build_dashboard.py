#!/usr/bin/env python3
"""Render a self-contained dashboard.html from data/dashboard.json."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
payload = json.loads((DATA / "dashboard.json").read_text(encoding="utf-8"))
template = (ROOT / "dashboard.template.html").read_text(encoding="utf-8")
html = template.replace("__DATA__", json.dumps(payload, separators=(",", ":")))
out = ROOT / "dashboard.html"
out.write_text(html, encoding="utf-8")
print("wrote", out, f"({out.stat().st_size:,} bytes)")
