FROM node:24-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SECURE_COOKIES=true DATABASE_URL=sqlite:////tmp/twiggy.db
WORKDIR /srv/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backend/data ./data
COPY --from=web /web/dist /srv/frontend/dist
RUN useradd --system twiggy
USER twiggy
EXPOSE 8000
# The host's proxy reuses idle connections. If we closed them first, a visitor could get a 502.
# The proxy also sets X-Forwarded-For, which the rate limits need to tell visitors apart.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*' --timeout-keep-alive 120 --no-access-log"]
