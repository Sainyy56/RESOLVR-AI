FROM node:24-bookworm-slim

ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright \
    PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates gosu python3 python3-venv tini \
    && rm -rf /var/lib/apt/lists/* \
    && python3 -m venv /opt/venv

WORKDIR /app
COPY backend/package*.json backend/
COPY scanner/package*.json scanner/
RUN npm --prefix backend ci --omit=dev --no-audit --no-fund \
    && npm --prefix scanner ci --no-audit --no-fund

COPY scanner/tsconfig.json scanner/
COPY scanner/src scanner/src
RUN npm --prefix scanner run build \
    && cd scanner && npx --no-install playwright install --with-deps --only-shell chromium \
    && npm prune --omit=dev --no-audit --no-fund \
    && rm -rf /var/lib/apt/lists/*

COPY investigator investigator
COPY remediation remediation
RUN pip install './investigator[gemini]' ./remediation 'uvicorn>=0.30,<1'

COPY backend/*.js backend/investigate_scan.py backend/
COPY frontend frontend
COPY demo-website demo-website
COPY deploy/start.sh deploy/start.sh

ENV NODE_ENV=production PORT=10000
EXPOSE 10000
ENTRYPOINT ["/usr/bin/tini", "--", "/bin/bash", "/app/deploy/start.sh"]
