FROM node:22-bookworm-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY tsconfig.json vite.pages.config.ts ./
COPY app ./app
COPY components ./components
COPY hooks ./hooks
COPY lib ./lib
COPY pages ./pages
COPY public ./public
RUN npm run build:pages

FROM nginx:stable-alpine
COPY deploy/local.nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist-pages /usr/share/nginx/html
