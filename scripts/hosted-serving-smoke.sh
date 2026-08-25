#!/usr/bin/env bash
#
# Gate 4: verify the deployed API answers the three v1 customer routes over the public HTTPS
# hostname, through the reverse proxy.
#
# This wrapper is the only supported way to produce a receipt, and it owns three things the
# module cannot do for itself:
#
#   1. running inside the API container, which is what makes the receipt's provenance true.
#      The module detects that it is in a container holding the API's own key; it does not
#      accept a flag saying so, because a flag would be the operator's word for it;
#   2. reporting the image under test from `docker inspect`, not from whatever the person
#      running the command typed;
#   3. getting the receipt out of the container and onto the host. The API container mounts
#      only /data, so a path like docs/ops/evidence written inside it lands in the image's
#      filesystem and disappears the next time the container is recreated.
#
# Docker on this host needs sudo. The API key is read inside the container from its own
# environment and never appears as an argument. No hostname is baked in.
#
# Nothing here touches AWS, Team A, the artifact store or any contract.

set -euo pipefail

API_CONTAINER="${API_CONTAINER:-customer-intelligence-api-1}"
# Inside the container, on a path that exists in every image and is thrown away with it.
# Unique per invocation: with a fixed name, two concurrent runs would share one temporary
# receipt, and the cleanup of whichever failed first would delete the file the other had not
# copied out yet. This way each run only ever removes its own.
CONTAINER_RECEIPT_DIR="/tmp/hosted-serving-smoke-receipt-$$"
RECEIPT_FILENAME="hosted_serving_smoke.json"

usage() {
  cat <<'USAGE'
usage: sudo scripts/hosted-serving-smoke.sh \
    --host-receipt-dir <DIR_THAT_DOES_NOT_EXIST_YET> \
    --base-url https://<PUBLIC_HOSTNAME> \
    --customer-id <ID> \
    [--health-path /api/health] [--timeout-seconds 15]

Runs inside the API container so the receipt can record where the request came from, then
copies the receipt out to --host-receipt-dir on this host.

The image under test is read from `docker inspect`; do not pass it. The caller context is
detected, not declared. The base URL must be a plain HTTPS origin: no userinfo, no query,
no fragment, no path.

Set API_CONTAINER if the container is not named customer-intelligence-api-1.
USAGE
}

if [ "$#" -eq 0 ]; then
  usage
  exit 2
fi

HOST_RECEIPT_DIR=""
ARGS=()
while [ "$#" -gt 0 ]; do
  case "$1" in
    --host-receipt-dir)
      HOST_RECEIPT_DIR="${2:-}"
      shift 2
      ;;
    --image-ref|--receipt-dir)
      # Both are the wrapper's to decide: one is read from the running container, the other
      # has to be a path that exists inside it. Accepting either from input would let a
      # receipt name an image nobody verified, or be written where nobody will find it.
      echo "refused: $1 is set by this script and cannot be passed in" >&2
      exit 2
      ;;
    *)
      ARGS+=("$1")
      shift
      ;;
  esac
done

if [ -z "${HOST_RECEIPT_DIR}" ]; then
  echo "refused: --host-receipt-dir is required" >&2
  exit 2
fi

HOST_RECEIPT_PATH="${HOST_RECEIPT_DIR}/${RECEIPT_FILENAME}"

# `mkdir` without -p is the exclusive create: it fails if the directory exists, and it does so
# atomically. Testing with -e first and creating later would leave a window in which two runs
# both pass the test and the second `docker cp` overwrites the first run's evidence.
if ! mkdir "${HOST_RECEIPT_DIR}" 2>/dev/null; then
  echo "refused: ${HOST_RECEIPT_DIR} already exists; name a new directory" >&2
  exit 2
fi

cleanup() {
  docker exec "${API_CONTAINER}" rm -rf "${CONTAINER_RECEIPT_DIR}" >/dev/null 2>&1 || true
  # Only if still empty: a failed smoke leaves no receipt, and an empty directory left behind
  # would make the next run refuse for no reason. rmdir never removes a directory with a
  # receipt in it.
  rmdir "${HOST_RECEIPT_DIR}" >/dev/null 2>&1 || true
}
trap cleanup EXIT INT TERM

IMAGE_REF="$(docker inspect --format '{{.Config.Image}}' "${API_CONTAINER}")"

docker exec --env "SMOKE_IMAGE_REF=${IMAGE_REF}" "${API_CONTAINER}" \
  python -m customer_intelligence.ops.hosted_serving_smoke \
  --receipt-dir "${CONTAINER_RECEIPT_DIR}" \
  --confirm-hosted-serving-smoke \
  "${ARGS[@]}"

docker cp "${API_CONTAINER}:${CONTAINER_RECEIPT_DIR}/${RECEIPT_FILENAME}" "${HOST_RECEIPT_PATH}"
echo "receipt: ${HOST_RECEIPT_PATH}"
