FROM mcr.microsoft.com/playwright:v1.65.2-noble
WORKDIR /demo
COPY scanner ./scanner
COPY demo-website ./demo-website
WORKDIR /demo/scanner
RUN npm ci --no-audit --no-fund && npm run build
USER pwuser
