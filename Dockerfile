# Colisée : une image, l'API et l'interface. Données dans /data.
#   Linux :  docker run -d --network host -v colisee:/data colisee     → http://127.0.0.1:8098
#   Mac/Win: docker run -d -p 8098:8098 -v colisee:/data colisee       (Ollama de l'hôte trouvé seul)
FROM node:24-alpine AS web
WORKDIR /w
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    COLISEE_DATA_DIR=/data COLISEE_WEB_DIR=/app/web COLISEE_PACKS_DIR=/app/packs \
    COLISEE_HOST=0.0.0.0 COLISEE_PORT=8098 COLISEE_SANDBOX=local COLISEE_SITE_DIR=/app/site
RUN useradd --create-home --uid 1000 colisee && mkdir /data && chown colisee /data
WORKDIR /app
COPY engine/ engine/
RUN pip install ./engine && rm -rf engine
COPY packs/ packs/
COPY site/ site/
COPY --from=web /w/dist web/
USER colisee
VOLUME /data
EXPOSE 8098
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s CMD python -c "import os,urllib.request;h=os.environ['COLISEE_HOST'];h='127.0.0.1' if h=='0.0.0.0' else h;urllib.request.urlopen(f'http://{h}:{os.environ[\"COLISEE_PORT\"]}/healthz',timeout=3)"
CMD ["colisee", "serve"]
