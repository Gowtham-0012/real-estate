FROM node:24-bookworm-slim AS build
WORKDIR /site
COPY frontend/package*.json ./
RUN npm ci
COPY frontend ./
RUN npm run build
FROM caddy:2-alpine
COPY --from=build /site/dist /srv
COPY frontend/Caddyfile /etc/caddy/Caddyfile

