# Organic Intelligence — image de production (API FastAPI + frontend statique, un seul conteneur)
# syntax=docker/dockerfile:1
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    OI_ROOT=/app DATA_DIR=/app/data LOG_DIR=/app/logs LIVE_DIR=/app/artifacts/live \
    CATALOG_PATH=/app/catalog/catalog_m2sie.json WEB_CONCURRENCY=4

WORKDIR /app
COPY requirements.txt .
# CA facultative (proxy d'entreprise) : docker build --secret id=pipca,src=/chemin/ca.crt … — jamais copiée dans l'image
RUN --mount=type=secret,id=pipca,required=false \
    if [ -f /run/secrets/pipca ]; then export PIP_CERT=/run/secrets/pipca; fi; \
    pip install --no-cache-dir -r requirements.txt

COPY backend ./backend
COPY frontend ./frontend
COPY artifacts ./artifacts
COPY data/catalog_m2sie.json ./catalog/catalog_m2sie.json
COPY ml ./ml
COPY scripts ./scripts

RUN useradd --create-home --uid 10001 organic \
 && mkdir -p /app/data /app/logs /app/artifacts/live \
 && chown -R organic:organic /app/data /app/logs /app/artifacts
USER organic

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=4).status==200 else 1)"

WORKDIR /app/backend
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers ${WEB_CONCURRENCY:-4} --proxy-headers --forwarded-allow-ips='*'"]
