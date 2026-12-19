# Pokémon TCG Price Forecaster & Portfolio Valuation (1W–5Y | USD & THB)

A full-stack Quantitative ML web application that forecasts **Pokémon TCG card prices from 1 week up to 5 years ahead** in both **USD ($)** and **THB (฿)**, supports **Raw (TCGCSV Live)**, **PSA 9**, and **PSA 10** tiers, computes **80% Price Ranges (P10–P90)**, runs **1–5 Year Market Scenario Simulations**, and evaluates uploaded **Excel (`.xlsx`/`.xls`) or CSV Card Portfolios** — built with **Next.js (Vercel)** and **Python FastAPI + LightGBM (`joblib`)**.

---

## Key Features

- **Flexible Forecast Horizon (1 Week – 5 Years):** Default 1-year outlook with quick presets (`1M`, `3M`, `6M`, `1Y`, `2Y`, `3Y`, `4Y`, `5Y`) and a fine-grained weekly slider up to 260 weeks.
- **TCGCSV Live Daily Price Sync:** Fetches real-time daily market prices from `tcgcsv.com` (Pokémon Category 3) via `POST /api/tcgcsv/sync` or `python ml/fetch_tcgcsv.py` (1,090 / 1,200 catalog cards matched across 114 sets).
- **PriceCharting Multi-Year & PSA 9 / PSA 10 Support:** Switch between **Raw**, **PSA 9**, and **PSA 10** grades, and upload PriceCharting Historic Data (`.csv` / `.xlsx` / `.xls`) directly from the UI or via `python ml/ingest_pricecharting.py`.
- **Universal Excel & CSV Portfolio Valuation:** Upload `.xlsx`, `.xls`, or `.csv` files with **any column names (Thai or English)** — auto-detects card names, prices (auto-converts `฿`/THB → USD), quantities, enriches missing metadata/prices from the catalog, and preserves all custom columns in the exported report.
- **User-Friendly Thai UI & Dark Mode:** Plain, easy-to-understand Thai labels for general collectors with a persistent **Light / Dark Theme** toggle and dark-adapted Recharts visualizations.
- **Long-Term Scenario Simulation & What-If Simulator:** 1,000-path Monte Carlo fan charts (Bear / Base / Bull scenarios) and an interactive custom card simulator.

---

## Data Sources & Attribution

- **Baseline Weekly Price & Sales Volume Dataset:** [Quantitative_Portfolio_Pokemon_Card](https://github.com/nayelsdk/Quantitative_Portfolio_Pokemon_Card) (compiled from **TCGplayer** weekly sold prices & volume + **Pokémon TCG API**, 182,109 weekly observations across 3,590 card variants, Dec 2023 – Dec 2024).
- **Live Daily Market Prices:** [TCGCSV](https://tcgcsv.com/) (TCGplayer Category 3 daily mirror).
- **Multi-Year & Graded (PSA 9 / PSA 10) Data:** Optional user-supplied CSV/Excel imports from [PriceCharting](https://www.pricecharting.com/) / Kaggle historic dumps.
- **Card Images:** Official high-resolution images served via [Pokémon TCG API](https://pokemontcg.io/).
- **Disclaimer:** Built for educational & Quantitative ML demonstration purposes only — **not financial advice**.

---

## Purged Chronological Holdout Benchmarks (28,636 Future Observations)

| Model | Log-Return RMSE | USD RMSE | MAPE (%) |
|---|---:|---:|---:|
| **LightGBM — 4-Week Return Forecast (Quant)** | **0.1023** | **$5.45** | **5.33%** |
| Baseline: Naive Random Walk ($P_{t+4} = P_t$) | 0.1051 | $5.46 | 5.35% |
| Ridge Regression (Linear Momentum) | 0.1054 | $5.79 | 5.59% |

- **80% Risk Band (P10–P90) Coverage:** `76.4%` on unseen future holdout weeks (target ~80%)
- **Bullish (+5%) Classifier:** `ROC-AUC = 0.7229` | `PR-AUC = 0.4494`

---

## Project Structure

```text
pokemon-tcg-price-predictor/
├── api/                        # Standalone FastAPI backend
│   ├── main.py                 # REST API endpoints (forecast, montecarlo, sync, upload, portfolio)
│   ├── services/               # Bundled TCGCSV sync & PriceCharting ingester
│   ├── artifacts/              # LightGBM model bundle, metadata, catalog & live TCGCSV cache
│   ├── Dockerfile              # Docker container config
│   └── requirements.txt
├── web/                        # Next.js 15 + Tailwind CSS + Recharts frontend
│   ├── app/                    # Layout, Dark Mode init, global styles & main page
│   ├── components/             # CardForecasterTab, BatchCsvTab, ModelInsightsTab
│   └── lib/                    # Typed API client & TypeScript interfaces
└── ml/                         # Training & data ingestion scripts
    ├── train.py                # End-to-end LightGBM training & artifact export pipeline
    ├── fetch_tcgcsv.py         # CLI daily live price sync from TCGCSV
    └── ingest_pricecharting.py # CLI PriceCharting multi-year & PSA 9/10 CSV/Excel ingester
```

---

## Run Locally

### 1. Start FastAPI Backend (Terminal 1)
```powershell
cd api
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```
Swagger API Docs: `http://localhost:8000/docs`

### 2. Start Next.js Frontend (Terminal 2)
```powershell
cd web
npm install
npm run dev
```
Open `http://localhost:3000`.

### 3. Optional CLI Data Refresh
```powershell
# Refresh live daily prices from TCGCSV
python ml/fetch_tcgcsv.py

# Ingest PriceCharting Historic Data CSV/Excel files placed in ml/data/pricecharting/
python ml/ingest_pricecharting.py
```
