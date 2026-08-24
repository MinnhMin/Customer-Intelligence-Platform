#!/usr/bin/env bash
set -Eeuo pipefail

readonly APP_DIR=/opt/customer-intelligence
readonly COMPOSE_FILE="$APP_DIR/docker-compose.production.yml"
readonly DEPLOYMENT_ENV_FILE="$APP_DIR/.env.deployment"
readonly HEALTH_URL=https://customer-intelligence.duckdns.org/api/health

if [[ ! -f "$DEPLOYMENT_ENV_FILE" ]]; then
    echo "Missing $DEPLOYMENT_ENV_FILE" >&2
    exit 1
fi

set -a
# shellcheck disable=SC1091
. "$DEPLOYMENT_ENV_FILE"
set +a

: "${IMAGE_REF:?IMAGE_REF is required in /opt/customer-intelligence/.env.deployment}"
if [[ ! "$IMAGE_REF" =~ ^ghcr\.io/vuong020304/customer-intelligence:[0-9a-f]{40}$ ]]; then
    echo "IMAGE_REF must be a 40-character commit-SHA GHCR tag" >&2
    exit 1
fi

git -C "$APP_DIR" fetch origin main
git -C "$APP_DIR" reset --hard origin/main

docker compose --file "$COMPOSE_FILE" pull api dashboard
docker compose --file "$COMPOSE_FILE" up --detach --force-recreate api dashboard caddy

curl --fail --silent --show-error \
    --retry 12 \
    --retry-connrefused \
    --retry-delay 5 \
    "$HEALTH_URL"
