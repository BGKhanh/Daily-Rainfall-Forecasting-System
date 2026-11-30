# Minimal non-root Python 3.12 runtime image for Open-Meteo v2.0 FastAPI serving
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install curl only for Docker HEALTHCHECK and purge apt cache cleanly
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install minimal pinned runtime dependencies (includes prebuilt libsql wheel)
COPY requirements-serving.txt .
RUN pip install --no-cache-dir -r requirements-serving.txt && \
    python -c "import fastapi, uvicorn, libsql"

# Create non-root runtime user and persistent directory for Turso embedded replica
RUN groupadd --gid 10001 appuser && \
    useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin appuser && \
    mkdir -p /app/replica_data && \
    chown appuser:appuser /app/replica_data

# Copy strictly src/v2/ and create an empty src/__init__.py (zero v1.0/ML code or artifacts)
RUN mkdir -p /app/src && touch /app/src/__init__.py && chown appuser:appuser /app/src/__init__.py
COPY --chown=appuser:appuser src/v2/ /app/src/v2/

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -f http://localhost:8000/api/v2/health || exit 1

CMD ["uvicorn", "src.v2.app:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
