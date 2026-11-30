# Burger Boy Summer Predictor

A small, dependency-free dashboard that watches U.S. ground-beef prices and estimates when
the next "Burger Boy Summer" — a month where ground beef sits below its historical average —
might arrive, using cattle-supply signals (calving and culling) as leading indicators.

## What it does

- Downloads the U.S. city average price of 100% ground beef (FRED/BLS series `APU0000703112`, monthly since 1980).
- Downloads USDA ERS machine-readable livestock files (cattle inventory, heifer retention, calf crop,
  commercial cow disappearance, boxed-beef cutout).
- Computes a trailing multi-year baseline and flags historical BBS months.
- Turns calving/culling signals into a transparent **supply-pressure score** and maps it to a
  month-by-month probability for the next 12 months.
- Renders a self-contained `dashboard.html` — no server, no npm, no pip, no CDN.

## Run

```bash
python fetch_data.py          # fetch/cached raw data (24h cache)
python model.py               # compute -> data/dashboard.json
python build_dashboard.py     # render dashboard.html
```

Open `dashboard.html` in a browser. Use the controls to change the baseline window (5/10/15 years)
and the threshold percentage, then click **Recalculate**.

Flags: `python fetch_data.py --refresh` forces a re-download; `--offline` uses cached files only.
Edit `config.json` to change the series, baseline, threshold, horizon, or indicator weights.

![Burger Boy Summer Predictor dashboard](image.png)

## Method

1. **BBS definition.** Price below the trailing N-year average (excluding the current month, so
   there is no look-ahead). Default: 10 years, threshold 0%.
2. **Culling rate.** ERS "total disappearance" is commercial cow slaughter plus ~1% of the
   January 1 cow inventory. Annual rate = disappearance / Jan 1 beef-cow inventory. When only
   the January–June figure is available (current year), it is annualized as H1 × 2.
3. **Calving signals.** Calf crop (Jan–Jun + Jul–Dec) and heifers retained for beef-cow
   replacement, both year-over-year.
4. **Price signal.** Choice boxed-beef cutout (600–900 lb), year-over-year; a falling cutout
   usually precedes weaker retail prices.
5. **Score.** Each indicator's latest YoY is z-scored against its own history, multiplied by a
   weight (culling +, heifer retention −, calf crop +, cutout −), and summed. The probability starts
   at the historical BBS base rate, adds a seasonal adjustment, and adds 10 points × the score
   with a decaying weight over the 12-month horizon.
6. **Seasonality.** Historical BBS frequency by calendar month, shrunk by half toward the base rate.

## Limitations

- This is a heuristic, not a fitted or validated forecasting model. No out-of-sample backtest is
  reported; the weights are priors, not estimated coefficients.
- ERS cattle data is annual; the newest year is partial (H1 only for disappearance), so the cull
  rate for the current year is annualized and can be noisy.
- Retail prices are nominal. A trailing nominal average bakes in inflation — during high-inflation
  periods "below average" is a weaker signal. A real-price option is a sensible next iteration.
- The forward probabilities are conditional on present supply signals and decay toward the base
  rate; they are expressed as a rough ranking of months, not calibrated odds.

## Files

- `config.json` — parameters, series IDs, source URLs
- `fetch_data.py` — download and cache raw data
- `model.py` — compute indicators, score, forecast; write JSON
- `build_dashboard.py` — render the HTML
- `dashboard.template.html` — layout + vanilla-JS charts
- `dashboard.html` — generated artifact (open this)
- `data/` — raw downloads, extracted CSVs, `dashboard.json`
