FROM node:22-bookworm-slim AS frontend
WORKDIR /src
COPY package*.json ./
COPY apps/web/package.json apps/web/package.json
RUN npm ci --no-audit --no-fund
COPY apps/web apps/web
RUN npm run build

FROM nginx:stable-alpine AS web
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=frontend /src/apps/web/dist /usr/share/nginx/html

FROM ghcr.io/astral-sh/uv:0.12.9 AS uv
FROM python:3.12-slim-bookworm AS api
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /srv/app
ENV PYTHONUNBUFFERED=1 PATH="/srv/app/.venv/bin:${PATH}"
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY apps/api apps/api
COPY contracts contracts
COPY content content
COPY tools/import_seed.py tools/material_library.py tools/
COPY alembic.ini ./
USER 65534:65534
CMD ["uvicorn", "apps.api.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
