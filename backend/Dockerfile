FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /srv
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Unprivileged user. /data is created and owned by it BEFORE the VOLUME instruction,
# so a new named volume mounted at /data inherits this ownership and stays writable.
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --home-dir /srv --shell /usr/sbin/nologin app \
 && mkdir -p /data \
 && chown app:app /data

# Application code stays root-owned and read-only for the app user.
COPY backend/ ./backend/
COPY samples/ ./samples/

WORKDIR /srv/backend
ENV DATA_DIR=/data
VOLUME /data
USER app
EXPOSE 8000

# python:3.12-slim has no curl; use the stdlib. Exits non-zero on connection error or HTTP >= 400.
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"]

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
