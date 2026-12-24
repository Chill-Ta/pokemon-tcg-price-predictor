# Pokémon TCG Price Tracker & Forecaster (Thai • Japanese • English)

A web application and machine learning pipeline for browsing Pokémon TCG card prices, estimating future price ranges in **Thai Baht (THB)** and **US Dollars (USD)**, calculating **PSA vs. CGC grading costs** from Thailand, and tracking a **custom multi-market portfolio**.

Built with **Next.js (TypeScript + Tailwind CSS + Recharts)** on the frontend and **FastAPI + LightGBM / scikit-learn** on the backend.

---

## What Is Included

### 1. Three Market Catalogs (15,000 Single Cards)
Cards in each market are ranked by **market price, chase rarity, and Pokémon/Trainer popularity** first and filled to 5,000 single cards per language (sealed boxes/packs are excluded):
- **Thai Market (`5,000` cards across 73 sets, 2019–2026):** Selected from `10,251` CardStreet Thailand cards (snapshot Dec 2026). Displays THB and USD prices, estimated fair value, Japanese counterpart reference when available, and a 20-point historical curve anchored to Japanese parity or the market index.
- **Japanese Market (`5,000` cards across 100 sets, 2016–2026):** Combines 68 weeks of TCGCSV Japanese weekly data (Jan 2025 – Apr 2026) with Sun & Moon (e.g. Tag All Stars, Dream League, GX Ultra Shiny) and Mega Evolution sets. Stores up to 24 weekly price points per card.
- **English Market (`5,000` cards across 140 sets, 1999–2025):** Combines TCGplayer 2024 weekly history and TCGCSV 2025–2026 single-card data (Base Set through Prismatic Evolutions, Surging Sparks, Paldean Fates, and Mega Evolution). Stores up to 24 weekly price points per card.

### 2. Forecasting & Scenario View
- **Forecast Horizon:** Selectable from **1 day up to 5 years** (`1D`, `1W`, `1M`, `3M`, `6M`, `1Y`, `2Y`, `3Y`, `4Y`, `5Y`, plus a week slider).
- **Condition / Grade Estimates:** Toggle between **Raw (Ungraded)**, **PSA 9**, and **PSA 10** estimates.
- **50/50 History & Forecast Chart:** Shows historical prices on the left half and projected P10 / P50 / P90 ranges on the right half, with a THB / USD currency toggle.
- **1–5 Year Scenario Table:** Shows Bear, Base, and Bull paths derived from the 4-week model drift and volatility.

### 3. Thailand Grading Cost Calculator (PSA vs. CGC)
Available on all three market tabs. Estimates net profit in THB using:
- **Costs:** Raw card price + Thai middleman grading fee (with value-tier upcharges) + round-trip shipping/insurance + a 15% customs/VAT risk assumption.
- **Net Sale Proceeds:** Expected graded sale price minus channel fees (Facebook/Local ~1%, Shopee/Lazada ~9.5%, eBay ~14.25% + FX spread).
- **Output:** Estimated net profit and the minimum Grade-10 probability needed to break even.

### 4. Custom Portfolio Builder & Interface
- **My Portfolio:** Search and add cards from Thai, Japanese, or English catalogs, adjust grade (`Raw`, `PSA 9`, `PSA 10`) and quantity inline, project total portfolio value from 1 day to 5 years, and export to CSV. Saved locally in browser `localStorage`.
- **UI Controls:** English / Thai interface switcher, Light / Dark mode, and click-to-zoom card preview.

---

## How the Models Work

- **Primary Regression Method:** **Quantile Regression** predicting 4-week log-returns at three quantiles (**P10** lower bound, **P50** median, **P90** upper bound), calibrated with **Conformalized Quantile Regression (CQR)** to target ~80% interval coverage.
  - **Thai Market:** 2-stage LightGBM Quantile Regression (global EN+JP+TH stage followed by Thai residual stage) + CQR, plus a separate LightGBM Quantile model for Thai Fair Value estimation using Japanese anchor price, set release lag, and rarity.
  - **Japanese Market:** Hybrid Quantile Regression blending **LightGBM (65%) + Ridge Linear Regression (35%)** + CQR.
  - **English Market:** LightGBM Quantile Regression + CQR.
- **Direction Probability:** A separate **LightGBM Binary Classifier** per market estimates the probability that a card's price rises by more than 5%.
- **Validation:** Chronological walk-forward backtesting across 3 separate 8-week test windows with a 4-week gap (embargo) between training and test periods to prevent future data leakage.

### Limitations & Disclaimer
- The models are trained for **4-week horizons** on weekly historical snapshots. Longer horizons (3 months to 5 years) are statistical extrapolations from historical drift and volatility, not separate multi-year ML models.
- Long-term weekly archives for Thai cards are not publicly available, so Thai historical charts and 4-week backtests rely in part on Japanese/English price movements and the market index.
- Real collectible prices can move sharply due to reprints, rotation, or sudden demand changes. This project is for **educational and analytical purposes only — not financial advice**.

---

## Data Sources & Coverage Years

| Market / Data | Source | Coverage |
| :--- | :--- | :--- |
| **Thai Cards (THB)** | CardStreet Thailand | 2019–2026 sets (snapshot Dec 2026) |
| **Japanese Cards (JPY/THB)** | [TCGCSV](https://tcgcsv.com/) (Category 85) | 2016–2026 sets (price data Jan 2025 – Apr 2026) |
| **English Cards (USD/THB)** | [Quantitative_Portfolio_Pokemon_Card](https://github.com/nayelsdk/Quantitative_Portfolio_Pokemon_Card) & [TCGCSV](https://tcgcsv.com/) (Category 3) | 1999–2025 sets (price data Dec 2023 – Apr 2026) |
| **Exchange Rates (THB/USD, THB/JPY)** | [Frankfurter ECB API](https://api.frankfurter.dev/) | 2023–2026 (1,454 daily points) |
| **Pokémon Market Index** | TickerMint Pokémon 100 Index | 2024–2026 (1,024 daily points) |

---

## Project Structure

```text
pokemon-tcg-price-predictor/
├── model/                          # Data scripts, EDA, and per-market ML training
│   ├── en_market/                  # English market training (train_en.py) & price sync
│   ├── jp_market/                  # Japanese market training (train_jp.py)
│   ├── thai_market/                # Thai data fetchers, features, grading ROI & training
│   ├── evaluate_all_models.py      # Side-by-side evaluation across EN / JP / TH
│   ├── export_api_catalogs.py      # Base catalog exporter for FastAPI
│   ├── expand_catalogs_5k.py       # Ranks & builds TH / JP / EN catalogs (5,000 cards each)
│   ├── data/                       # Historical CSVs, snapshots & daily FX rates
│   └── artifacts/                  # Saved models separated by en_market / jp_market / thai_market
├── api/                            # FastAPI Backend (local development)
│   ├── main.py                     # REST endpoints for TH / JP / EN search, forecast & grading ROI
│   └── artifacts/                  # Pre-computed JSON catalogs & model bundles
├── vercel-api/                     # Lightweight FastAPI Serverless Backend for Vercel (~3.1 MB gzip catalogs)
│   ├── api/index.py                # Serves all 15,000 cards directly from bundled .json.gz files
│   ├── requirements.txt            # Minimal runtime dependencies (fastapi)
│   └── vercel.json                 # Vercel Python routing config
└── web/                            # Next.js 15 + Tailwind CSS + Recharts Frontend
    ├── app/                        # Layout, theme & 3-market navigation
    ├── components/                 # ThaiMarketTab, JapanMarketTab, CardForecasterTab, BatchCsvTab, ModelInsightsTab, GradingRoiCard, CardZoomModal
    └── lib/                        # API client, i18n (EN/TH), official set names & shared analytics
```

---

## Run Locally

### 1. Start FastAPI Backend (Terminal 1)
```powershell
cd api
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```
API documentation: `http://localhost:8000/docs`

### 2. Start Next.js Frontend (Terminal 2)
```powershell
cd web
npm install
npm run dev
```
Open `http://localhost:3000` in your browser.

### 3. Production Deployment (Vercel Free)
- **Web App:** https://pokemon-tcg-web-nine.vercel.app (Root Directory: `web`, Env: `NEXT_PUBLIC_API_URL`)
- **Serverless API:** https://pokemon-tcg-api-psi.vercel.app (Root Directory: `vercel-api`, serves 15,000 cards from `api/data/*.json.gz`)

### 4. Optional: Retrain Models & Rebuild Catalogs
```powershell
python model/en_market/train_en.py
python model/jp_market/train_jp.py
python model/thai_market/train_thai.py
python model/expand_catalogs_5k.py
```
