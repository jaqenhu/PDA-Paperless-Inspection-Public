# Build the web console once and share the runtime between verification and release.
FROM node:24-bookworm-slim AS web
WORKDIR /build
COPY package*.json ./
RUN npm ci --no-audit --no-fund
COPY tsconfig.json vite.config.ts index.html ./
COPY web/ web/
RUN VITE_RELEASE=1 npm run build && cp node_modules/@fontsource/source-serif-4/LICENSE dist/Source-Serif-LICENSE.txt

FROM python:3.13-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 INSPECTION_ENV=production
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt && useradd --create-home -u 10001 inspection
COPY alembic.ini local.py ./
COPY migrations migrations
COPY backend backend
COPY --from=web /build/dist dist
USER inspection
EXPOSE 8000
CMD ["python","-m","uvicorn","backend.api:app","--host","0.0.0.0","--port","8000","--no-access-log"]

FROM runtime AS verification
COPY verify_container.py .
CMD ["sh","-ec","alembic upgrade head && exec python -m uvicorn backend.api:app --host 0.0.0.0 --port 8000 --no-access-log"]

FROM runtime AS release
