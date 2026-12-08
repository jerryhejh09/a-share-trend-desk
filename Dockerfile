# Stage 1: Build React + Vite frontend
FROM node:22-alpine AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Python FastAPI runtime serving both API and built SPA
FROM python:3.11-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TREND_DESK_DB_PATH=/app/data/trend_desk.db \
    TREND_DESK_STATIC_DIR=/app/static

RUN pip install --no-cache-dir uv

COPY backend/pyproject.toml backend/uv.lock ./backend/
COPY backend/src ./backend/src
RUN uv sync --frozen --no-dev --directory /app/backend

COPY --from=frontend-builder /build/frontend/dist /app/static
RUN mkdir -p /app/data

EXPOSE 8010

CMD ["/app/backend/.venv/bin/uvicorn", "trend_desk.api:app", "--host", "0.0.0.0", "--port", "8010"]
