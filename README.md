# Pokémon TCG Price Tracker & Forecaster (Thai • Japanese • English)

A full-stack web application for checking live Pokémon TCG prices, forecasting upcoming price ranges in **Thai Baht (THB)** and **US Dollars (USD)**, comparing **PSA vs. CGC grading profitability** for Thai collectors, and valuing uploaded **Excel / CSV card portfolios** — separated clearly into **3 markets (Thai, Japanese, and English)** and built with **Next.js** and **Python FastAPI + LightGBM / PyTorch**.

---

## Key Features by Market

### 1. 🇹🇭 Thai Pokémon Cards (THB)
- **Real Thai Card Catalog:** Covers **10,251 quality-filtered Thai cards across 73 sets**, from Sun & Moon (`AS1a`–`AS6b`), Sword & Shield (`S5`–`S12a`), and Scarlet & Violet (`SV1`–`SV11s`, `SV8a`) through Mega Evolution (`MA1`–`MA7`).
- **Japanese Price Comparison:** Matches **6,868 Thai cards** directly to their Japanese counterparts so collectors can immediately see how local Thai pricing compares to Japan.
- **3-Level Price Ranges (Conservative / Base / Optimistic):** Forecasts 1-month price ranges and estimates Fair Market Value based on rarity, card age, and Japanese anchor pricing.
- **PSA vs. CGC Grading Calculator (in THB):** Estimates net grading profit after all real local costs:
  - Total Cost = Raw Card Price + Thai Middleman Grading Fee (including value-tier upcharges) + Round-Trip Shipping & Insurance + Estimated Import Customs/VAT Risk
  - Net Proceeds = Expected Graded Sale Price minus Platform Fees (Facebook/Local ~1%, Shopee/Lazada ~9.5%, eBay ~14.25% + currency spread)
  - Automatically shows the minimum Grade-10 chance needed to break even.

### 2. 🇯🇵 Japanese Pokémon Cards (JP)
- **68 Weeks of Real Price History:** Trained and charted on real weekly Japanese prices (2025–2026) across 53 sets (`SV8a`, `SV2a 151`, `S6a`, `M2a`, `M3`, and more).
- **1-Month Hybrid Forecast:** Combines LightGBM and Ridge regression with daily JPY/THB & USD/THB exchange rates and the broader Pokémon market index.

### 3. 🇺🇸 English Pokémon Cards (EN)
- **Short- to Long-Term Outlook (1 Week – 5 Years):** Supports Raw, PSA 9, and PSA 10 tiers with 3-scenario simulations (Bear / Base / Bull).
- **Live Daily Price Sync & Historic Import:** Pulls daily market prices from TCGCSV and supports uploading multi-year PriceCharting CSV/Excel files.

### 4. 📊 Portfolio Valuation (Excel / CSV)
- Upload any `.xlsx`, `.xls`, or `.csv` file (English or Thai column headers) to automatically detect card names, prices (auto-converting THB ↔ USD), and quantities.

---

## How the Price Forecast Works (Plain English)

1. **Predicts % Price Change Instead of Raw Baht:** Predicting percentage moves lets ฿50 cards and ฿20,000 chase cards learn shared patterns without distortion, then converts back to THB.
2. **Uses Japan as a Leading Signal for Thailand:** Thai sets typically release 1–5 weeks after Japan, so Japanese price momentum and THB/JPY exchange rates help anticipate Thai market moves.
3. **Shows a Price Range Instead of a Single Number:** Because local collectible markets have wide buy/sell spreads, the app displays Conservative, Base, and Optimistic estimates so collectors can plan for downside risk.
4. **Strict Chronological Backtesting:** Models are evaluated on unseen future weeks with a time buffer between training and testing windows so future prices never leak into training.

---

## Data Sources

- **Thai Card Prices (THB):** CardStreet (73 quality-filtered Thai sets)
- **Japanese & English Daily/Weekly Prices:** [TCGCSV](https://tcgcsv.com/) (Category 85 Japan & Category 3 English) and [Quantitative_Portfolio_Pokemon_Card](https://github.com/nayelsdk/Quantitative_Portfolio_Pokemon_Card)
- **Market Index & Grading Gem Rates:** TickerMint Pokémon 100 Index & CardHunt PSA Grading Report (Hugging Face)
- **Daily Exchange Rates (THB/JPY, THB/USD):** [Frankfurter ECB API](https://api.frankfurter.dev/)
- **Disclaimer:** Built for educational and data-analysis purposes only — **not financial advice**.

---

## Project Structure

```text
pokemon-tcg-price-predictor/
├── model/                          # Data collectors, EDA, and per-market ML training
│   ├── en_market/                  # English market training pipeline (train_en.py)
│   ├── jp_market/                  # Japanese market training pipeline (train_jp.py)
│   ├── thai_market/                # Thai data fetchers, features, grading ROI & training
│   ├── evaluate_all_models.py      # Side-by-side evaluation across EN / JP / TH
│   ├── export_api_catalogs.py      # Exports compact TH & JP catalogs for FastAPI
│   ├── data/                       # Price history, snapshots & daily FX data
│   └── artifacts/                  # Saved models separated by en_market / jp_market / thai_market
├── api/                            # FastAPI Backend
│   ├── main.py                     # REST API for TH / JP / EN search, forecast, grading ROI & portfolio
│   └── artifacts/                  # Pre-computed catalogs & model bundles ready for serving
└── web/                            # Next.js + Tailwind CSS + Recharts Frontend
    ├── app/                        # Main layout & 3-market navigation (Thai / Japanese / English)
    ├── components/                 # ThaiMarketTab, JapanMarketTab, CardForecasterTab, BatchCsvTab
    └── lib/                        # Typed API client & TypeScript interfaces
```

---

## Run Locally

### 1. Start FastAPI Backend (Terminal 1)
```powershell
cd api
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```
Interactive API Docs: `http://localhost:8000/docs`

### 2. Start Next.js Frontend (Terminal 2)
```powershell
cd web
npm install
npm run dev
```
Open `http://localhost:3000` in your browser.

### 3. Refresh Data & Retrain Models (Optional)
```powershell
# Fetch latest Thai prices, Japanese anchors & daily FX rates
python model/thai_market/fetch_thai_prices.py

# Train each market independently
python model/en_market/train_en.py
python model/jp_market/train_jp.py
python model/thai_market/train_thai.py

# Export updated Thai & Japanese catalogs to api/artifacts/
python model/export_api_catalogs.py
```
