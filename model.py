#!/usr/bin/env python3
"""Build the Burger Boy Summer dataset from cached USDA/FRED files.

stdlib only. Writes data/dashboard.json and prints a short summary.
Usage: python model.py
"""
import csv
import json
import math
import statistics
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
W = CFG["weights"]
BASE_YEARS = int(CFG["baseline_years"])
THRESHOLD = float(CFG["threshold_pct"]) / 100.0
HORIZON = int(CFG["lookahead_months"])


def rows(path, encoding="utf-8-sig"):
    with open(path, newline="", encoding=encoding) as fh:
        return list(csv.DictReader(fh))


def num(value):
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def load_prices():
    sid = CFG["price_series"]
    out = []
    for r in rows(DATA / "raw" / "ground_beef_price.csv", "utf-8"):
        date_s = r.get("observation_date", "")
        raw = r.get(sid)
        if not date_s or raw in (None, "", "."):
            continue
        v = num(raw)
        if v is not None and len(date_s) >= 7:
            out.append({"d": date_s[:7], "p": v})
    out.sort(key=lambda x: x["d"])
    return out


def load_herd():
    rs = rows(DATA / "heifersenteringherd.csv")
    beef = [r for r in rs if r.get("commodity_desc") == "Cattle"]
    yearly = {}

    def put(year, key, value):
        yearly.setdefault(year, {})[key] = value

    for r in beef:
        year = int(r["year_id"])
        attr = r["attribute_desc"].strip()
        unit = r["unit_desc"].strip()
        val = num(r["amount"])
        if val is None or unit not in ("1,000 head", "Percent"):
            continue
        if attr == "Jan 1 cow inventory":
            put(year, "cows", val)
        elif attr == "Total disappearance Jan–June":
            put(year, "disp_h1", val)
        elif attr == "Total disappearance July–Dec":
            put(year, "disp_h2", val)
        elif attr == "Intended herd replacements Jan 1":
            put(year, "replacements", val)
        elif attr == "Calf crop: Jan-June":
            put(year, "calf_h1", val)
        elif attr == "Calf crop: July-Dec":
            put(year, "calf_h2", val)

    for year, d in yearly.items():
        cows = d.get("cows")
        if not cows:
            continue
        h1 = d.get("disp_h1")
        h2 = d.get("disp_h2")
        if h1 is not None and h2 is not None:
            d["cull_rate"] = (h1 + h2) / cows * 100
            d["cull_partial"] = False
        elif h1 is not None:
            d["cull_rate"] = h1 * 2 / cows * 100
            d["cull_partial"] = True
        d["calf_crop"] = (d.get("calf_h1") or 0) + (d.get("calf_h2") or 0) or None
    return yearly


def load_cutout():
    rs = rows(DATA / "WholesalePrices.csv")
    out = {}
    target = "Boxed beef cutout Choice 1-3, 600 - 900 pounds"
    for r in rs:
        if r["commodity_desc"] == "Beef" and r["attribute_desc"].strip() == target:
            y, m = int(r["year_id"]), int(r["month_id"])
            v = num(r["amount"])
            if v is not None:
                out[f"{y:04d}-{m:02d}"] = v
    annual = {}
    for key, v in out.items():
        annual.setdefault(int(key[:4]), []).append(v)
    return out, {y: statistics.fmean(vs) for y, vs in annual.items()}


def rolling_baselines(prices):
    """Trailing N-year mean, excluding the current month (no look-ahead)."""
    window = BASE_YEARS * 12
    for i, row in enumerate(prices):
        prev = [x["p"] for x in prices[max(0, i - window):i]]
        row["base"] = statistics.fmean(prev) if len(prev) >= window * 0.8 else None
        row["bbs"] = bool(row["base"] and row["p"] < row["base"] * (1 + THRESHOLD))
    return prices


def yoy(series):
    out = {}
    for y in sorted(series):
        v = series[y]
        if v is None or (y - 1) not in series:
            continue
        prev = series[y - 1]
        if prev:
            out[y] = (v / prev - 1) * 100
    return out


def zscore(latest, history):
    vals = [v for v in history.values() if v is not None]
    if len(vals) < 3:
        return 0.0
    mu = statistics.fmean(vals)
    sd = statistics.pstdev(vals) or 1.0
    return max(-3.0, min(3.0, (latest - mu) / sd))


def main():
    prices = rolling_baselines(load_prices())
    if len(prices) < BASE_YEARS * 12:
        raise SystemExit("not enough price history for the configured baseline")
    herd = load_herd()
    cutout_monthly, cutout_annual = load_cutout()

    series = {
        "cull_rate_yoy": {
            "raw": {y: d["cull_rate"] for y, d in herd.items() if d.get("cull_rate")},
            "yoy": yoy({y: d["cull_rate"] for y, d in herd.items() if d.get("cull_rate")}),
        },
        "heifer_retention_yoy": {
            "raw": {y: d["replacements"] for y, d in herd.items() if d.get("replacements")},
            "yoy": yoy({y: d["replacements"] for y, d in herd.items() if d.get("replacements")}),
        },
        "calf_crop_yoy": {
            "raw": {y: d["calf_crop"] for y, d in herd.items() if d.get("calf_crop")},
            "yoy": yoy({y: d["calf_crop"] for y, d in herd.items() if d.get("calf_crop")}),
        },
        "choice_cutout_yoy": {
            "raw": cutout_annual,
            "yoy": yoy(cutout_annual),
        },
    }

    latest_year = max(herd)
    score = 0.0
    details = []
    for name, weight in W.items():
        ys = series[name]["yoy"]
        if latest_year in ys:
            z = zscore(ys[latest_year], ys)
            contrib = weight * z
            score += contrib
            details.append({
                "name": name,
                "year": latest_year,
                "yoy_pct": round(ys[latest_year], 2),
                "z": round(z, 2),
                "weight": weight,
                "contribution": round(contrib, 3),
            })

    eligible = [r for r in prices if r.get("base") is not None]
    base_rate = statistics.fmean(1.0 if r["bbs"] else 0.0 for r in eligible)
    month_freq = {}
    for m in range(1, 13):
        in_month = [r for r in eligible if int(r["d"][5:7]) == m]
        month_freq[m] = statistics.fmean(1.0 if r["bbs"] else 0.0 for r in in_month) if in_month else base_rate

    last = prices[-1]
    status = "BBS NOW" if last["bbs"] else "WAITING"
    gap = (last["p"] / last["base"] - 1) * 100 if last.get("base") else None

    def add_months(ym, n):
        y, m = int(ym[:4]), int(ym[5:7])
        idx = y * 12 + (m - 1) + n
        return f"{idx // 12:04d}-{idx % 12 + 1:02d}"

    forecast = []
    for i in range(1, HORIZON + 1):
        ym = add_months(last["d"], i)
        m = int(ym[5:7])
        seasonal = 0.5 * (month_freq[m] - base_rate)
        decay = 1.0 - 0.6 * (i - 1) / max(1, HORIZON - 1)
        p = base_rate + seasonal + 0.10 * score * decay - THRESHOLD / 2
        forecast.append({
            "month": ym,
            "prob": round(max(0.02, min(0.95, p)), 3),
            "seasonal": round(seasonal, 3),
        })
    window = [f["month"] for f in sorted(forecast, key=lambda x: -x["prob"])[:3]]

    payload = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "baseline_years": BASE_YEARS,
            "threshold_pct": CFG["threshold_pct"],
            "price_label": CFG["price_series_label"],
            "score": round(score, 3),
            "base_rate": round(base_rate, 3),
            "cull_rate_latest": round(herd[latest_year].get("cull_rate", 0), 2),
            "cull_partial": bool(herd[latest_year].get("cull_partial")),
            "sources": CFG["sources"],
        },
        "summary": {
            "latest_month": last["d"],
            "price": round(last["p"], 3),
            "baseline": round(last["base"], 3),
            "gap_pct": round(gap, 2) if gap is not None else None,
            "status": status,
            "score": round(score, 3),
            "window": window,
            "top_prob": max(f["prob"] for f in forecast),
        },
        "prices": prices,
        "indicators": details,
        "forecast": forecast,
        "month_freq": {str(k): round(v, 3) for k, v in month_freq.items()},
        "cutout_latest": {"month": max(cutout_monthly), "price": round(cutout_monthly[max(cutout_monthly)], 2)},
    }
    out = DATA / "dashboard.json"
    out.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")

    print(f"latest: {last['d']}  ${last['p']:.3f}/lb vs trailing {BASE_YEARS}y avg ${last['base']:.3f} ({gap:+.1f}%) -> {status}")
    print(f"historical BBS base rate: {base_rate:.1%}; supply-pressure score: {score:+.2f}")
    for d in details:
        print(f"  {d['name']:<24} {d['yoy_pct']:+6.2f}%  z={d['z']:+.2f}  contribution={d['contribution']:+.3f}")
    print("top 3 months next 12:", ", ".join(window), f"(max {max(f['prob'] for f in forecast):.0%})")
    print("wrote", out)


if __name__ == "__main__":
    main()
