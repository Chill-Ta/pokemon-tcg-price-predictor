# Pokémon TCG 4-Week Price Forecaster & Portfolio Valuation (USD & THB)

A full-stack Quantitative ML web application that forecasts **4-week future Pokémon TCG card prices in both USD ($) and THB (฿)**, computes **80% Risk Intervals (P10–P90)**, generates **Bullish (+5%) Signals**, and evaluates uploaded **Card Portfolio CSVs** — built with **Next.js (Vercel)** and **Python FastAPI + LightGBM (`joblib`)**.

## Data Source & Open-Source Attribution

- **Weekly Price & Sales Volume Dataset:** [Quantitative_Portfolio_Pokemon_Card](https://github.com/nayelsdk/Quantitative_Portfolio_Pokemon_Card) (compiled from **TCGplayer** weekly sold prices & volume + **Pokémon TCG API**, 182,109 weekly observations across 3,590 card variants, Dec 2023 – Dec 2024).
- **Card Images:** Official high-resolution images served via [Pokémon TCG API](https://pokemontcg.io/).
- **Disclaimer:** Built for educational & Quantitative ML demonstration purposes only — not financial advice.

## Purged Chronological Holdout Benchmarks (28,636 Future Observations)

| Model | Log-Return RMSE | USD RMSE | MAPE (%) |
|---|---:|---:|---:|
| **LightGBM — 4-Week Return Forecast (Quant)** | **0.1023** | **$5.45** | **5.33%** |
| Baseline: Naive Random Walk ($P_{t+4} = P_t$) | 0.1051 | $5.46 | 5.35% |
| Ridge Regression (Linear Momentum) | 0.1054 | $5.79 | 5.59% |

- **P10–P90 Risk Band Coverage:** `76.4%` on unseen future holdout weeks (target ~80%)
- **Bullish (+5% in 4W) Classifier:** `ROC-AUC = 0.7229` | `PR-AUC = 0.4494`

## Run Locally & Deploy

### 1. Start FastAPI Backend
```bash
cd api
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```
Swagger API Docs: `http://localhost:8000/docs`

### 2. Start Next.js Frontend
```bash
cd web
npm install
npm run dev
```
Open `http://localhost:3000`.

### 3. Deploy to Production
1. Deploy `api/` with its `Dockerfile` on **Render** or **Hugging Face Spaces (Docker)**.
2. Import `web/` on **Vercel** (Root Directory: `web`) and set `NEXT_PUBLIC_API_URL` to your FastAPI URL.
