FROM node:22-bookworm-slim AS frontend
WORKDIR /build
COPY package*.json ./
RUN npm ci --no-fund --no-audit
COPY web ./web
COPY tsconfig.json ./
RUN npm run build

FROM python:3.12-slim-bookworm AS base
WORKDIR /srv
COPY requirements.lock ./
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.lock && pip check
COPY --from=frontend /build/dist ./dist
COPY backend ./backend

FROM base AS verify
COPY tests ./tests
RUN python -m unittest discover -s tests -v && touch /tmp/verified

FROM base
COPY --from=verify /tmp/verified /srv/verified
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 GOV_MODE=managed GOV_DB=/data/permits.sqlite
RUN mkdir /data && chown 10001:10001 /data
USER 10001:10001
EXPOSE 8000
CMD ["python","-m","uvicorn","backend.app:app","--host","0.0.0.0","--port","8000","--no-access-log"]
