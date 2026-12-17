FROM python:3.11-slim

# Hugging Face Spaces runs containers as non-root user (uid 1000)
RUN useradd -m -u 1000 user

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=user:user main.py .
COPY --chown=user:user services/ ./services/
COPY --chown=user:user artifacts/ ./artifacts/

RUN mkdir -p /app/data/pricecharting /app/data/tcgcsv_snapshots && chown -R user:user /app

USER user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    PORT=7860

EXPOSE 7860
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-7860}"]
