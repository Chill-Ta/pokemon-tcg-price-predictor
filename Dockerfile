# Root Dockerfile for Hugging Face Spaces (Docker SDK, port 7860)
# Uses the same FastAPI + LightGBM + Supabase backend as api/Dockerfile
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=7860

WORKDIR /app

# libgomp1 is required by LightGBM on Linux
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY api/requirements.txt ./api/requirements.txt
RUN pip install --no-cache-dir -r ./api/requirements.txt

COPY api ./api
COPY model/thai_market/__init__.py ./model/thai_market/__init__.py
COPY model/thai_market/grading_roi.py ./model/thai_market/grading_roi.py
RUN touch ./model/__init__.py

# Hugging Face Spaces requires UID 1000
RUN useradd -m -u 1000 --shell /bin/bash user \
    && chown -R user:user /app
USER user

EXPOSE 7860

CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
