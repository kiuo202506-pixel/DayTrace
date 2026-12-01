# Stage 1: Build Frontend SPA
FROM node:22-alpine AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm install
COPY frontend/ ./
RUN npm run build

# Stage 2: Lightweight Python Runtime + FFmpeg
FROM python:3.11-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    PORT=8320

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./backend/
COPY examples/ ./examples/
COPY plugins/ ./plugins/
COPY scripts/ ./scripts/
COPY cli.py config.example.json mcp.example.json LICENSE README.md CHANGELOG.md ./
COPY --from=frontend-builder /build/frontend/dist ./frontend/dist

RUN useradd -m -u 10001 daytrace && mkdir -p /app/data && chown -R daytrace:daytrace /app
USER daytrace

EXPOSE 8320
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8320/api/health || exit 1

CMD ["python", "cli.py", "serve", "--host", "0.0.0.0", "--port", "8320"]
