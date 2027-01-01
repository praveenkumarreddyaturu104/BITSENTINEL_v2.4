FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

COPY requirements.docker.txt /app/requirements.txt
RUN pip install --upgrade pip \
    && pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu "torch>=2.4.0,<2.15.0" \
    && pip install --no-cache-dir -r /app/requirements.txt

COPY ingestion /app/ingestion
COPY graph_service /app/graph_service
COPY ml_service /app/ml_service
COPY backend /app/backend

# Generate deterministic replay data only if absent & pre-train Elliptic-schema weights inside image
RUN if [ ! -f ingestion/data/replay_mempool.json ]; then python -m ingestion.replay_data_generator; fi \
    && python ml_service/train_models.py

EXPOSE 8000

CMD ["sh", "-c", "exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
