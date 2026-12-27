# syntax=docker/dockerfile:1.7
FROM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.30.6-alpine AS final
USER root
ENV AGENT_API_UPSTREAM=http://agent-api:8080
# Refresh Alpine packages and nginx to the patched 1.30.9-r0. Optional nginx modules
# pinned to the older 1.30.6 ABI are removed because the console only needs core
# static file serving and reverse proxy modules.
RUN apk update \
    && apk upgrade --no-cache \
    && apk del nginx-module-geoip nginx-module-image-filter nginx-module-njs nginx-module-xslt \
    && apk add --no-cache "nginx=1.30.9-r0" \
    && mkdir -p /etc/nginx/templates \
    && chown -R 101:101 /etc/nginx/conf.d /etc/nginx/templates
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
USER 101
EXPOSE 8080
