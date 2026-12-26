# syntax=docker/dockerfile:1.7
FROM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.30.6-alpine AS final
USER root
# Refresh Alpine packages and nginx to the patched 1.30.9-r0. Optional nginx modules
# pinned to the older 1.30.6 ABI are removed because the console only needs core
# static file serving and reverse proxy modules.
RUN apk update \
    && apk upgrade --no-cache \
    && apk del nginx-module-geoip nginx-module-image-filter nginx-module-njs nginx-module-xslt \
    && apk add --no-cache "nginx=1.30.9-r0"
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
USER 101
EXPOSE 8080
