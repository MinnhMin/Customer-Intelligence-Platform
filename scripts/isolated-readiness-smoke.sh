#!/usr/bin/env bash
#
# Gate 5: verify a serving container answers 409 DATA_NOT_READY against an empty,
# isolated artifact store.
#
# This wrapper owns one thing the Python module cannot guarantee on its own: the container is
# removed even if the interpreter is killed outright. The module already removes it in a
# `finally`, so the trap below is the second of two independent cleanups.
#
# The container name is generated here, once, and handed to the module through the
# environment. Both cleanups therefore name the same container, and because the name is
# unique to this invocation neither one can remove a container it did not create -- a fixed
# name would let a failed start (name already taken) turn the trap into a destructive act
# against somebody else's container.
#
# Creates no AWS resources and modifies none. The isolated bucket, its prefix and the IAM
# grant are prerequisites; see docs/ops/isolated-readiness-smoke.md.
#
# Docker on this EC2 host requires sudo, so run this script with sudo. Plain sudo, not
# sudo -E: the container name is generated below, inside the already-elevated script, and the
# python child inherits it from this shell either way. -E would additionally carry the
# operator's whole environment into root -- AWS or SSO credentials included -- for no gain.
#
# Never pass a secret as an argument: the API key reaches the container through
# --runtime-env-file and this script's HTTP probes in process memory only.

set -euo pipefail

# Unique per invocation, generated here so this shell and the python child agree on it with
# no help from sudo. Deliberately not overridable: an operator-supplied name could differ from
# the one the module cleans up, leaving each cleanup pointed at the wrong container.
SMOKE_CONTAINER_NAME="customer-intelligence-isolated-readiness-smoke-$(date +%s)-$$"
export SMOKE_CONTAINER_NAME

cleanup() {
  # Always, on every exit path, including a failed assertion and an interrupt. Safe because
  # this name cannot belong to any container except the one this run started.
  docker rm --force "${SMOKE_CONTAINER_NAME}" >/dev/null 2>&1 || true
}
trap cleanup EXIT INT TERM

if [ "$#" -eq 0 ]; then
  cat <<'USAGE'
usage: sudo scripts/isolated-readiness-smoke.sh \
    --isolated-bucket <BUCKET> \
    --isolated-prefix <PREFIX> \
    --runtime-env-file <PATH> \
    --image-ref <IMAGE> \
    --production-bucket <BUCKET> \
    --production-prefix <PREFIX> \
    --confirm-isolated-store \
    [--receipt-dir <NEW_DIR>] [--host-port 18000] \
    [--ready-timeout-seconds 60] [--ready-poll-seconds 1]

Docker on this host needs sudo. Plain sudo: the container name is generated inside
this script, so the python child inherits it without -E.
The target must be a separate, private, empty bucket with no published/current.json.
Never point this at the production bucket, and never delete a production pointer to
create the "not published" state.
USAGE
  exit 2
fi

python -m customer_intelligence.ops.isolated_readiness_smoke "$@"
