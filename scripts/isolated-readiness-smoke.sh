#!/usr/bin/env bash
#
# Gate 5: verify a serving container answers 409 DATA_NOT_READY against an empty, isolated
# artifact store.
#
# The EC2 host runs containers and nothing else. It has no Python, no pip and no application
# dependencies, and it is not going to get them: asking an operator to install a language
# runtime on a Docker-only host to run one smoke test is how hosts drift. So the orchestration
# runs in a short-lived ops runner container, and this script only speaks Docker.
#
#   host (this script)
#     -> ops runner container  (--rm, Docker CLI + the orchestration)
#          -> target API container  (--rm'd by the runner, binds 127.0.0.1:18000)
#
# ---------------------------------------------------------------------------------------
# The Docker socket is the sensitive part. Read this before running.
#
# The runner needs /var/run/docker.sock because its job is to create and remove the target
# container. Mounting that socket into a container is equivalent to giving it root on this
# host: anything that can talk to the Engine can start a privileged container. That is why
# the socket is mounted ONLY here, ONLY into a container that exists for the length of one
# opt-in smoke run, and NEVER into the API, Dashboard or Pipeline containers that run all
# the time.
# ---------------------------------------------------------------------------------------
#
# --network host is needed on Linux because the target container publishes on the host's
# 127.0.0.1:18000, and a bridged runner cannot reach the host loopback.
#
# Creates no AWS resources and modifies none. The isolated bucket, its prefix and the IAM
# grant are prerequisites; see docs/ops/isolated-readiness-smoke.md.

set -euo pipefail

API_CONTAINER="${API_CONTAINER:-customer-intelligence-api-1}"
OPS_IMAGE="${OPS_IMAGE:-customer-intelligence-ops:local}"
RUNTIME_ENV_FILE="${RUNTIME_ENV_FILE:-/opt/customer-intelligence/.env.api}"

# Fixed paths inside the runner. Not overridable: the module reads the API key from the first
# and writes the receipt into the second, and an operator-supplied path could point either at
# something else.
RUNNER_ENV_FILE="/run/smoke/env.api"
RUNNER_RECEIPT_DIR="/run/smoke/receipt"

# Unique per invocation, generated here so this shell and the runner agree on it. Deliberately
# not overridable: a name this run did not create must never be what cleanup removes.
SMOKE_CONTAINER_NAME="customer-intelligence-isolated-readiness-smoke-$(date +%s)-$$"
RUNNER_NAME="customer-intelligence-isolated-readiness-runner-$(date +%s)-$$"

usage() {
  cat <<'USAGE'
usage: sudo scripts/isolated-readiness-smoke.sh \
    --isolated-bucket <BUCKET> \
    --isolated-prefix <PREFIX> \
    --host-receipt-dir <DIR_THAT_DOES_NOT_EXIST_YET> \
    --confirm-isolated-store \
    [--host-port 18000] [--ready-timeout-seconds 60] [--ready-poll-seconds 1]

Runs the orchestration in a short-lived ops runner container, so this host needs Docker and
nothing else. The runner mounts the Docker socket for the length of the run only; that is
equivalent to root on this host, so it is never mounted into a long-running container.

Read from the deployment, not from you:
  * the image under test, via `docker inspect` on the running API container;
  * the production bucket and prefix, from the runtime env file, so the isolated target is
    compared against what the deployment is actually configured with.

Environment overrides for a non-standard host: API_CONTAINER, OPS_IMAGE, RUNTIME_ENV_FILE.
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
    --image-ref|--production-bucket|--production-prefix|--receipt-dir|--runtime-env-file)
      # Each of these is read from the deployment or fixed by this script. Accepting one from
      # input would let a receipt name an unverified image, disable the production guard, or
      # send the receipt somewhere it will not survive.
      echo "refused: $1 is determined by this script and cannot be passed in" >&2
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

# Absolute before it is used for anything. Docker Engine 23 and later do accept a relative
# host path for --volume, so this is not a correctness fix; it is a legibility one. The same
# string ends up in a bind mount, in an exclusive mkdir and in the line this script prints,
# and a path that means different things depending on the caller's working directory is the
# kind of thing nobody can audit afterwards. Resolved here rather than demanded of the
# operator, because the earlier steps in this runbook use repo-relative paths.
case "${HOST_RECEIPT_DIR}" in
  /*) ;;
  *) HOST_RECEIPT_DIR="$(pwd)/${HOST_RECEIPT_DIR}" ;;
esac

# `mkdir` without -p is the exclusive create: it fails if the directory exists, atomically.
# Checking with -e and creating later would leave a window for two runs to both pass the check.
if ! mkdir "${HOST_RECEIPT_DIR}" 2>/dev/null; then
  echo "refused: ${HOST_RECEIPT_DIR} already exists; name a new directory" >&2
  exit 2
fi

cleanup() {
  # Both containers, on every exit path, including a failed assertion and an interrupt. The
  # runner removes the target itself in a `finally`; this is the layer that still runs if the
  # runner is killed outright. Both names are unique to this invocation, so neither command
  # can remove a container this run did not create.
  docker rm --force "${SMOKE_CONTAINER_NAME}" >/dev/null 2>&1 || true
  docker rm --force "${RUNNER_NAME}" >/dev/null 2>&1 || true
  # Only while still empty: a failed smoke writes no receipt, and an empty directory left
  # behind would make the next run refuse for no reason.
  rmdir "${HOST_RECEIPT_DIR}" >/dev/null 2>&1 || true
}
trap cleanup EXIT INT TERM

IMAGE_REF="$(docker inspect --format '{{.Config.Image}}' "${API_CONTAINER}")"

docker run --rm \
  --name "${RUNNER_NAME}" \
  --network host \
  --volume /var/run/docker.sock:/var/run/docker.sock \
  --volume "${RUNTIME_ENV_FILE}:${RUNNER_ENV_FILE}:ro" \
  --volume "${HOST_RECEIPT_DIR}:${RUNNER_RECEIPT_DIR}" \
  --env "SMOKE_CONTAINER_NAME=${SMOKE_CONTAINER_NAME}" \
  --env "SMOKE_IMAGE_REF=${IMAGE_REF}" \
  "${OPS_IMAGE}" \
  python -m customer_intelligence.ops.isolated_readiness_smoke \
  --runtime-env-file "${RUNNER_ENV_FILE}" \
  --receipt-dir "${RUNNER_RECEIPT_DIR}" \
  "${ARGS[@]}"
