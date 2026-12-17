---
title: Pokemon TCG Price Forecaster API
emoji: ⚡
colorFrom: yellow
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
---

# Pokémon TCG Price Forecaster API (FastAPI + LightGBM)

Backend API for forecasting Pokémon TCG card prices (1 week up to 5 years) in USD & THB, supporting:
- **TCGCSV Live Daily Price Sync** (`POST /api/tcgcsv/sync`)
- **PriceCharting Multi-Year & PSA 9 / PSA 10 Upload** (`POST /api/pricecharting/upload`)
- **Excel / CSV Portfolio Valuation** (`POST /api/predict-csv`)
- **Interactive Swagger API Docs:** `/docs`
