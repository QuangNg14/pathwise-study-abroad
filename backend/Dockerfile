# ── Backend production Dockerfile ──────────────────────────────────────────
# Build: docker build -t pathwise-study-abroad-backend .
# Run:   docker run -p 8000:8000 --env-file .env pathwise-study-abroad-backend
#
# Uses gunicorn + uvicorn workers for production.
# For development, override CMD with: uvicorn app.main:app --reload

FROM python:3.12-slim

# ── System dependencies ────────────────────────────────────────────────────
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

# ── Install uv ─────────────────────────────────────────────────────────────
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

# ── Dependencies (layer cached) ────────────────────────────────────────────
COPY pyproject.toml uv.lock* ./
RUN uv sync --no-dev --frozen

# ── Application source ─────────────────────────────────────────────────────
COPY . .

# ── Non-root user ──────────────────────────────────────────────────────────
RUN useradd --create-home --shell /bin/bash app \
    && chown -R app:app /app
USER app

# ── Expose port ────────────────────────────────────────────────────────────
EXPOSE 8000

# ── Health check ───────────────────────────────────────────────────────────
HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD curl -sf http://localhost:8000/health || exit 1

# ── Production entrypoint (gunicorn + uvicorn workers) ─────────────────────
# Workers = 4, timeout = 120s (for AI calls), graceful_timeout = 30s
# Override WORKERS via env var, default to 4
CMD ["sh", "-c", "uv run gunicorn app.main:app \
    --workers ${WORKERS:-4} \
    --worker-class uvicorn.workers.UvicornWorker \
    --bind 0.0.0.0:8000 \
    --timeout 120 \
    --graceful-timeout 30 \
    --access-logfile - \
    --error-logfile -"]
