# ---- stage 1: build the React dashboard ------------------------------------
FROM node:20-alpine AS frontend
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- stage 2: Python runtime (API, Celery worker, Celery beat) ---------------
FROM python:3.15-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    DRI_DATA_DIR=/data DRI_FRONTEND_DIST=/app/frontend/dist
WORKDIR /app/backend
COPY backend/requirements.txt backend/requirements.lock ./
# exact versions for reproducible builds (requirements.txt is the loose spec the lock was generated from)
RUN pip install --no-deps -r requirements.lock && pip check
COPY backend/ ./
COPY --from=frontend /src/dist /app/frontend/dist
RUN useradd --create-home --uid 10001 dri && mkdir -p /data && chown dri:dri /data
USER dri
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health').status==200 else 1)"
CMD ["python", "-m", "dri", "--host", "0.0.0.0", "--port", "8000"]
