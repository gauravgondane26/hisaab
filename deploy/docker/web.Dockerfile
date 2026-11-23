# syntax=docker/dockerfile:1
# Review UI: a static Vite build served by unprivileged nginx (uid 101, port 8080), which also
# proxies /api to the API so the browser calls it same-origin, as the Vite dev proxy does.
FROM node:22.14.0-alpine AS build
RUN npm install -g pnpm@9.15.0
WORKDIR /web
COPY apps/web/package.json apps/web/pnpm-lock.yaml ./
RUN --mount=type=cache,target=/root/.local/share/pnpm/store \
    pnpm install --frozen-lockfile
COPY apps/web ./
RUN pnpm build

FROM nginxinc/nginx-unprivileged:1.28.0-alpine
# The image renders /etc/nginx/templates/*.template into conf.d with envsubst at start.
ENV API_UPSTREAM=http://api:8000
COPY deploy/docker/web.nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 8080
