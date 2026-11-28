FROM node:22-alpine AS web
# build (real BFF) | build:mock (MSW in the bundle, for staging/phone tests)
ARG WEB_BUILD=build
WORKDIR /repo
COPY . .
RUN corepack enable && pnpm install --frozen-lockfile && pnpm --filter web $WEB_BUILD

FROM caddy:2-alpine
COPY infra/caddy/Caddyfile /etc/caddy/Caddyfile
COPY --from=web /repo/apps/web/dist /srv/web
