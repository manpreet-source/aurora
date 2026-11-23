# syntax=docker/dockerfile:1
# Build context: ./apps (NOT ./apps/admin): the admin app imports the shared API client from ../web/lib/api
# via tsconfig paths. Build with:  docker build -f apps/admin/Dockerfile apps
# Not built locally: Docker is not installed on the dev machine.
FROM node:24-slim AS deps
WORKDIR /apps/admin
COPY admin/package.json admin/package-lock.json ./
RUN npm ci

FROM node:24-slim AS build
WORKDIR /apps/admin
COPY --from=deps /apps/admin/node_modules ./node_modules
COPY web/lib/api /apps/web/lib/api
COPY admin/ ./
ARG AURORA_API_ORIGIN=http://api:8000
ENV AURORA_API_ORIGIN=${AURORA_API_ORIGIN} NEXT_TELEMETRY_DISABLED=1
RUN npm run build && npm prune --omit=dev

FROM node:24-slim AS run
WORKDIR /apps/admin
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1
COPY --from=build --chown=node:node /apps/admin/package.json /apps/admin/package-lock.json ./
COPY --from=build --chown=node:node /apps/admin/node_modules ./node_modules
COPY --from=build --chown=node:node /apps/admin/.next ./.next
COPY --from=build --chown=node:node /apps/admin/next.config.ts ./
COPY --from=build --chown=node:node /apps/web/lib/api /apps/web/lib/api
RUN mkdir -p public && chown node:node public
USER node
EXPOSE 3001
HEALTHCHECK --interval=15s --timeout=3s --start-period=30s --retries=5 \
  CMD node -e "fetch('http://127.0.0.1:3001/').then(r=>process.exit(r.status<500?0:1)).catch(()=>process.exit(1))"
CMD ["npm", "run", "start"]
