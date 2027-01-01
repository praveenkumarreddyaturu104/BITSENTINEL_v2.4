# Multi-stage single-container build for Render and unified Docker deployments.
# Stage 1 compiles the React/Vite dashboard; Stage 2 serves both the FastAPI
# API/WebSocket backend and the built SPA from a single origin (seamless HttpOnly cookies).

FROM node:22-alpine AS frontend-build

WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci || npm install

COPY frontend/ ./
# Leave VITE_API_BASE_URL and VITE_WS_URL empty so the dashboard uses same-origin /api paths
ENV VITE_API_BASE_URL="" \
    VITE_WS_URL=""
RUN npm run build


FROM python:3.11-slim AS runtime

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=10000 \
    SERVE_FRONTEND=true \
    FRONTEND_DIST_DIR=/app/frontend/dist \
    KAFKA_ENABLED=false \
    NEO4J_ENABLED=false \
    MEMPOOL_MODE=replay \
    REPLAY_INTERVAL_SECONDS=2.2 \
    READ_ONLY_TELEMETRY=true \
    AUTH_DB_PATH=/app/backend/data/auth.db \
    AUTH_SECURE_COOKIE=true

# Install CPU-only PyTorch first to keep the image small and Render Free-tier friendly
COPY requirements.docker.txt /app/requirements.txt
RUN pip install --upgrade pip \
    && pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu "torch>=2.4.0,<2.15.0" \
    && pip install --no-cache-dir -r /app/requirements.txt

COPY ingestion /app/ingestion
COPY graph_service /app/graph_service
COPY ml_service /app/ml_service
COPY backend /app/backend
COPY --from=frontend-build /frontend/dist /app/frontend/dist

RUN mkdir -p /app/backend/data \
    && if [ ! -f ingestion/data/replay_mempool.json ]; then python -m ingestion.replay_data_generator; fi \
    && python ml_service/train_models.py

EXPOSE 10000

HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
    CMD python -c "import os, urllib.request; port = os.getenv('PORT', '10000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health', timeout=4)"

# Single worker ensures shared in-memory event bus, embedded NetworkX graph, and WebSocketHub
CMD ["sh", "-c", "exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
