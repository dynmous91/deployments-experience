# syntax=docker/dockerfile:1
# One image for both roles of vehicle analytics: `server` and `worker`. Build it with scripts/deploy.sh.
# The context is the code folder, ../../vehicle-analytics.
FROM node:22-bookworm-slim AS page
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM rust:1.89-slim-bookworm AS program
WORKDIR /src
# The program embeds the schema, the accounts and the health rules at build time.
COPY app/ app/
COPY database/ database/
COPY rules/ rules/
# Downloaded crates and compiled dependencies stay in BuildKit caches between builds, so a code change
# recompiles only the program, not every dependency. The binary is copied out of the cache.
RUN --mount=type=cache,target=/usr/local/cargo/registry \
    --mount=type=cache,target=/src/app/target \
    cargo build --release --locked --manifest-path app/Cargo.toml \
 && cp app/target/release/vehicle-analytics /usr/local/bin/vehicle-analytics

FROM debian:bookworm-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl tzdata \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --system --uid 10001 --home-dir /app app \
 && install -d -o app -g app /app/data /app/data/logs
WORKDIR /app
COPY --from=program /usr/local/bin/vehicle-analytics /usr/local/bin/
COPY --from=page /web/dist /app/web
COPY catalog/ /app/catalog/
# A container listens on all of its own addresses; compose.yaml lets only this machine reach them.
ENV DATA_DIR=/app/data WEB_DIR=/app/web LOG_DIR=/app/data/logs \
    PUBLIC_ADDR=0.0.0.0:8100 INPUT_ADDR=0.0.0.0:8101 \
    SERVER_OPERATION_ADDR=0.0.0.0:8102 WORKER_OPERATION_ADDR=0.0.0.0:8103 \
    ALLOW_OTHER_MACHINES=yes
# Last, because it changes with every commit. Shown in vehicle_build_info and in every log line.
ARG GIT_REVISION=unknown
ENV GIT_REVISION=$GIT_REVISION
LABEL org.opencontainers.image.revision=$GIT_REVISION \
      org.opencontainers.image.title=vehicle-analytics
USER app
# Incoming and outgoing files, day files, and 14 days of logs. Keep it on a persistent volume.
VOLUME /app/data
EXPOSE 8100 8101 8102 8103
ENTRYPOINT ["vehicle-analytics"]
CMD ["server"]
