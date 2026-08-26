"""Prove a serving container answers 409 DATA_NOT_READY against an empty artifact store.

What this checks: that a real API image, pointed at a private S3 bucket that has never had a
pointer written to it, answers `409 DATA_NOT_READY` on the three v1 customer routes while
`/health` keeps answering `200`. The offline suite already proves that against a fake client;
this exists because the fake cannot prove that a real bucket's `NoSuchKey`, a real IAM grant
and a real image behave the same way.

What this is **not**: it is not Team C evidence, and it is not source-read evidence. It says
nothing about published data, because there is deliberately no published data involved. It is
one readiness status, observed once, against a store that is empty on purpose.

Why an isolated bucket, and never the production one: the alternative ways of producing "no
pointer" all attack the live system -- deleting `published/current.json`, renaming the prefix,
or removing the runtime's read permission. Each one takes production down to test it, and
deleting the pointer is both forbidden by the bucket policy and an outage while it lasts:
with versioning on, an authorised operator can restore it, but that is an incident to work
through rather than a step in a test. An empty bucket reaches the same state with nothing at
stake.

Nothing here creates or deletes AWS resources. The bucket and the IAM grant are prerequisites
an operator sets up beforehand; this module only reads.
"""

import json
import math
import os
import subprocess
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from customer_intelligence.ops.evidence import (
    API_KEY_VARIABLE,
    ConfigurationRefused,
    SmokeFailed,
    read_api_key,
    read_env_value,
    write_receipt_exclusively,
)

RECEIPT_SCHEMA_VERSION = "1.0"
RECEIPT_TYPE = "isolated_not_published_readiness_smoke"
# Said out loud in the receipt, because a file that only recorded "409, PASS" would be read
# later as though it proved something about the production snapshot.
RECEIPT_CLAIM = "readiness_status_against_an_empty_isolated_store_only"
RECEIPT_IS_NOT = (
    "not Team C acceptance evidence",
    "not source-read evidence",
    "not proof that any published snapshot is correct or servable",
    "not a check of the production bucket, pointer or runtime identity",
)
RECEIPT_FILENAME = "isolated_not_published_readiness_smoke.json"

# The three v1 customer routes. Customer id 1 is arbitrary: with no pointer the runtime never
# reaches a customer lookup, so the id only has to be well formed.
PROBED_ROUTES = (
    "/v1/customer/1/summary",
    "/v1/customer/1/recommendation",
    "/v1/customer/1/insight",
)
HEALTH_ROUTE = "/health"
EXPECTED_STATUS = 409
EXPECTED_ERROR_CODE = "DATA_NOT_READY"
EXPECTED_HEALTH_STATUS = 200

# Inside the temporary container only, and never mounted: the cache dies with the container,
# so this run cannot leave anything behind for the next one to read.
CONTAINER_CACHE_DIR = "/tmp/isolated-readiness-cache"
CONTAINER_NAME_PREFIX = "customer-intelligence-isolated-readiness-smoke"
# The wrapper script generates the name and passes it in, so its trap and this module's
# cleanup name the same container. Run directly, this module generates its own.
CONTAINER_NAME_VARIABLE = "SMOKE_CONTAINER_NAME"
# Set by the host wrapper from `docker inspect` on the running API container. Not a flag:
# an image reference somebody typed is their claim about the deployment, not a reading of
# it, and the receipt outlives the run.
IMAGE_REF_VARIABLE = "SMOKE_IMAGE_REF"
# The production values are read out of the runtime env file rather than accepted as
# arguments. Comparing the isolated target against what the deployment is actually
# configured with beats comparing it against what the operator remembered to type.
PRODUCTION_BUCKET_VARIABLE = "ARTIFACT_BUCKET"
PRODUCTION_PREFIX_VARIABLE = "ARTIFACT_PREFIX"
DEFAULT_HOST_PORT = 18000
CONTAINER_PORT = 8000
# A detached container is not serving the moment `docker run` returns: the image has to
# start, import the application and bind the port. Probing immediately turns a normal
# startup delay into a connection error, so the run waits for /health first.
DEFAULT_READY_TIMEOUT_SECONDS = 60.0
DEFAULT_READY_POLL_SECONDS = 1.0


def new_container_name() -> str:
    """A name this invocation alone can own.

    A fixed name is the problem: if `docker run` fails because a container of that name is
    already there -- a previous run that outlived its cleanup, or somebody else's -- then
    removing it on the way out destroys a container this run never created. A unique suffix
    makes cleanup unambiguous, and makes two runs on one host harmless to each other.
    """
    return f"{CONTAINER_NAME_PREFIX}-{uuid.uuid4().hex[:12]}"


# This module's historical name for the shared refusal error. Kept because it is what the
# module's callers and tests already reach for; the behaviour lives in evidence.py.
SmokeConfigurationError = ConfigurationRefused


@dataclass(frozen=True)
class SmokeConfig:
    """Everything the run needs, all of it passed in explicitly.

    No value here is read from ambient configuration. A smoke test that picked up
    `ARTIFACT_BUCKET` from the environment would be one shell export away from pointing at
    production, which is the single thing this procedure must never do.
    """

    isolated_bucket: str
    isolated_prefix: str
    runtime_env_file: Path
    image_ref: str
    production_bucket: str
    production_prefix: str
    confirmed_isolated: bool = False
    host_port: int = DEFAULT_HOST_PORT
    container_name: str = ""
    receipt_dir: Path | None = None
    ready_timeout_seconds: float = DEFAULT_READY_TIMEOUT_SECONDS
    ready_poll_seconds: float = DEFAULT_READY_POLL_SECONDS


@dataclass(frozen=True)
class RouteProbe:
    route: str
    status: int
    error_code: str | None
    request_id: str | None


@dataclass
class SmokeOutcome:
    health_status: int | None = None
    probes: list[RouteProbe] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    cleaned_up: bool = False
    receipt_path: Path | None = None

    @property
    def passed(self) -> bool:
        return not self.failures


def validate_config(config: SmokeConfig) -> None:
    """Refuse anything that could point this run at the production store.

    Every check here is about blast radius rather than correctness: the run is cheap to
    repeat and expensive to get wrong, so it stops rather than guessing.
    """
    if not config.confirmed_isolated:
        raise SmokeConfigurationError(
            "Refusing to start: confirm explicitly that the target bucket is a separate, "
            "empty bucket with no published pointer."
        )
    if not config.isolated_bucket.strip():
        raise SmokeConfigurationError("An isolated bucket must be named explicitly.")
    if not config.isolated_prefix.strip():
        raise SmokeConfigurationError("An isolated prefix must be named explicitly.")

    # The operator passes the production values in so this can refuse to reuse them. Required
    # rather than optional: if they could be left out, the two comparisons below would simply
    # not run, and omitting them is exactly what someone in a hurry would do. Compared here
    # rather than read from the environment, so an exported ARTIFACT_BUCKET cannot quietly
    # become the target.
    if not config.production_bucket.strip() or not config.production_prefix.strip():
        raise SmokeConfigurationError(
            "The production bucket and prefix must both be given, so this run can refuse to "
            "target them. Leaving them out would disable the only check that keeps the live "
            "store out of reach."
        )
    if config.isolated_bucket == config.production_bucket:
        raise SmokeConfigurationError(
            "Refusing to run against the production artifact bucket. This procedure needs a "
            "separate empty bucket; it must never remove or hide a live pointer."
        )
    if config.isolated_prefix == config.production_prefix:
        # Harmless on its own -- a different bucket makes the prefix unambiguous -- but a run
        # whose output names the same prefix as production is one careless read away from
        # being filed as a production check.
        raise SmokeConfigurationError(
            "Refusing to reuse the production prefix; give the isolated store a prefix of "
            "its own so the two can never be confused in a report."
        )
    if not config.runtime_env_file.is_file():
        raise SmokeConfigurationError(
            "The runtime environment file was not found; the container needs it for the "
            "inbound API key."
        )
    if not config.image_ref.strip():
        raise SmokeConfigurationError(
            f"{IMAGE_REF_VARIABLE} is not set, so the image under test cannot be recorded. "
            "Run this through scripts/isolated-readiness-smoke.sh."
        )
    if not all(
        math.isfinite(seconds) and seconds > 0
        for seconds in (config.ready_timeout_seconds, config.ready_poll_seconds)
    ):
        # Finite as well as positive, because argparse takes float() and float() takes "nan"
        # and "inf". Every ordinary comparison against NaN is False, so a NaN timeout passes
        # `<= 0`, passes the poll-versus-timeout check below, and then produces a NaN
        # deadline that `monotonic() >= deadline` can never reach: the wait runs forever
        # against a container nobody is watching. An infinite timeout does the same thing
        # more honestly. Zero polls spin, and negatives fail inside time.sleep long after
        # the container is up.
        raise SmokeConfigurationError(
            "The readiness timeout and poll interval must both be finite and greater than "
            "zero."
        )
    if config.ready_poll_seconds > config.ready_timeout_seconds:
        raise SmokeConfigurationError(
            "The poll interval cannot be longer than the timeout it is polling within."
        )
    if not config.container_name.startswith(f"{CONTAINER_NAME_PREFIX}-"):
        raise SmokeConfigurationError(
            "The container name must be one this run generated, so cleanup can never "
            "remove a container this invocation did not create."
        )


def build_container_argv(config: SmokeConfig) -> list[str]:
    """The exact `docker run` for the temporary container.

    Three properties matter and are all visible here: the artifact settings are overridden on
    the command line so they win over the env file the production API uses; there is no
    volume, so no Compose cache is touched and nothing survives the container; and the port is
    bound to loopback on a port of its own, so nothing is exposed and the running API and
    Dashboard are left alone.
    """
    return [
        "docker",
        "run",
        "--detach",
        "--name",
        config.container_name,
        "--env-file",
        str(config.runtime_env_file),
        "--env",
        f"ARTIFACT_BUCKET={config.isolated_bucket}",
        "--env",
        f"ARTIFACT_PREFIX={config.isolated_prefix}",
        "--env",
        f"ARTIFACT_CACHE_DIR={CONTAINER_CACHE_DIR}",
        "--env",
        "ARTIFACT_ENDPOINT_URL=",
        "--publish",
        f"127.0.0.1:{config.host_port}:{CONTAINER_PORT}",
        config.image_ref,
        "uvicorn",
        "customer_intelligence.api.app:app",
        "--host",
        "0.0.0.0",
        "--port",
        str(CONTAINER_PORT),
    ]


def build_cleanup_argv(config: SmokeConfig) -> list[str]:
    return ["docker", "rm", "--force", config.container_name]


def base_url(config: SmokeConfig) -> str:
    return f"http://127.0.0.1:{config.host_port}"


def _error_code(payload: Any) -> str | None:
    if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
        code = payload["error"].get("code")
        return code if isinstance(code, str) else None
    return None


def _request_id(payload: Any) -> str | None:
    if isinstance(payload, dict) and isinstance(payload.get("meta"), dict):
        request_id = payload["meta"].get("request_id")
        return request_id if isinstance(request_id, str) else None
    return None


def evaluate_probe(probe: RouteProbe) -> str | None:
    """One sentence naming what was wrong, or None when the route answered correctly.

    Only 409 DATA_NOT_READY passes. A 500 means the store is unreachable or the identity
    cannot read it, a 401 means the key never arrived, and a 200 means the bucket was not
    empty after all -- each is a different setup mistake, and none of them is the property
    under test.
    """
    if probe.status != EXPECTED_STATUS:
        return f"{probe.route}: expected {EXPECTED_STATUS}, got {probe.status}"
    if probe.error_code != EXPECTED_ERROR_CODE:
        return f"{probe.route}: expected error code {EXPECTED_ERROR_CODE}, got {probe.error_code}"
    return None


def wait_until_healthy(
    config: SmokeConfig,
    get: Callable[..., Any],
    *,
    sleep: Callable[[float], None],
    monotonic: Callable[[], float],
) -> int:
    """Poll /health until it answers 200, or give up after the configured timeout.

    A detached container is not serving when `docker run` returns, so the first request can
    legitimately be refused. Retrying turns that into a wait; not retrying turns it into a
    traceback that looks like a failed assertion.

    The last failure is reported as a status when there was one and as "no answer yet" when
    there was not. A connection error's own text names the host, the port and the client
    library, and this run's output is meant to be safe to paste.
    """
    deadline = monotonic() + config.ready_timeout_seconds
    last_seen = "no answer yet"
    while True:
        try:
            response = get(f"{base_url(config)}{HEALTH_ROUTE}")
        except Exception:  # noqa: BLE001 - the client's exception types are not this contract
            last_seen = "no answer yet"
        else:
            if response.status_code == EXPECTED_HEALTH_STATUS:
                return response.status_code
            last_seen = f"status {response.status_code}"
        if monotonic() >= deadline:
            raise SmokeFailed(
                f"the container did not become healthy within "
                f"{config.ready_timeout_seconds:.0f}s (last seen: {last_seen})"
            )
        sleep(config.ready_poll_seconds)


def probe_routes(config: SmokeConfig, api_key: str, get: Callable[..., Any]) -> list[RouteProbe]:
    probes = []
    for route in PROBED_ROUTES:
        response = get(
            f"{base_url(config)}{route}",
            headers={"X-API-Key": api_key},
        )
        try:
            payload = response.json()
        except ValueError:
            payload = None
        probes.append(
            RouteProbe(
                route=route,
                status=response.status_code,
                error_code=_error_code(payload),
                request_id=_request_id(payload),
            )
        )
    return probes


def build_receipt(config: SmokeConfig, outcome: SmokeOutcome, generated_at: datetime) -> dict:
    """The record of one passing run. Deterministic given the same observations.

    The bucket, the prefix and the endpoint are deliberately absent. Naming them would put
    infrastructure identifiers into a file that gets committed and pasted into tickets, and
    the receipt does not need them: what it attests is a status, not a location.
    """
    return {
        "schema_version": RECEIPT_SCHEMA_VERSION,
        "type": RECEIPT_TYPE,
        "claim": RECEIPT_CLAIM,
        "is_not": list(RECEIPT_IS_NOT),
        "generated_at": generated_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "image_ref": config.image_ref,
        "isolated_store": (
            "a separate private bucket with no published pointer; its name and prefix are "
            "deliberately not recorded here"
        ),
        "health": {"route": HEALTH_ROUTE, "status": outcome.health_status},
        "routes": [
            {
                "route": probe.route,
                "status": probe.status,
                "error_code": probe.error_code,
                "request_id": probe.request_id,
            }
            for probe in outcome.probes
        ],
        "expected": {"status": EXPECTED_STATUS, "error_code": EXPECTED_ERROR_CODE},
        "result": "PASS",
    }


def write_receipt(receipt: dict, receipt_dir: Path) -> Path:
    """Serialise the receipt and hand it to the shared exclusive writer."""
    return write_receipt_exclusively(
        json.dumps(receipt, indent=2, ensure_ascii=False) + "\n",
        receipt_dir,
        RECEIPT_FILENAME,
    )


def summary_lines(config: SmokeConfig, outcome: SmokeOutcome) -> list[str]:
    """What the operator sees. Statuses, codes and request ids -- nothing else.

    No bucket, no prefix, no endpoint, no key, and no response body: a smoke run's output is
    the thing most likely to be pasted somewhere public.
    """
    lines = [
        f"image: {config.image_ref}",
        f"{HEALTH_ROUTE}: {outcome.health_status}",
    ]
    for probe in outcome.probes:
        request_id = f" request_id={probe.request_id}" if probe.request_id else ""
        lines.append(f"{probe.route}: {probe.status} {probe.error_code or '-'}{request_id}")
    lines.append("result: PASS" if outcome.passed else "result: FAIL")
    lines.extend(f"  {failure}" for failure in outcome.failures)
    return lines


def run_smoke(
    config: SmokeConfig,
    *,
    run: Callable[..., Any] = subprocess.run,
    get: Callable[..., Any] | None = None,
    now: Callable[[], datetime] | None = None,
    sleep: Callable[[float], None] | None = None,
    monotonic: Callable[[], float] | None = None,
) -> SmokeOutcome:
    """Start the container, wait for it, probe it, always remove it, receipt only on success.

    Cleanup lives in a `finally` so a wrong status, a container that never came up and an
    interrupted run all leave the same way: with the container gone. The shell wrapper adds a
    `trap` on top of this for the case where the interpreter itself is killed.
    """
    validate_config(config)
    api_key = read_api_key(config.runtime_env_file)
    outcome = SmokeOutcome()

    if get is None:
        import httpx

        get = httpx.get
    if sleep is None or monotonic is None:
        import time

        sleep = sleep or time.sleep
        monotonic = monotonic or time.monotonic
    now = now or (lambda: datetime.now(timezone.utc))

    try:
        run(build_container_argv(config), check=True, capture_output=True)
    except Exception:  # noqa: BLE001 - the runner's exception types are not this contract
        # `from None` on purpose: CalledProcessError renders the whole argument vector, and
        # that vector carries the isolated bucket and prefix. Nothing was started, so there
        # is nothing to remove -- and removing a container of this name would mean removing
        # one this run did not create.
        raise SmokeFailed(
            "the smoke container could not be started; check the image and the Docker daemon"
        ) from None

    try:
        outcome.health_status = wait_until_healthy(
            config, get, sleep=sleep, monotonic=monotonic
        )
        try:
            outcome.probes = probe_routes(config, api_key, get)
        except Exception:  # noqa: BLE001 - the client's exception types are not this contract
            # Health answered, so the container is up; a route probe failing now is a reset,
            # a timeout or a crash mid-request. `from None` for the same reason as everywhere
            # else here: the client's own message names the host, the port and itself.
            raise SmokeFailed(
                "a route stopped answering after the container reported healthy"
            ) from None
        outcome.failures.extend(
            failure for failure in (evaluate_probe(p) for p in outcome.probes) if failure
        )
    finally:
        run(build_cleanup_argv(config), check=False, capture_output=True)
        outcome.cleaned_up = True

    if outcome.passed and config.receipt_dir is not None:
        outcome.receipt_path = write_receipt(
            build_receipt(config, outcome, now()), config.receipt_dir
        )
    return outcome


def build_parser():
    import argparse

    parser = argparse.ArgumentParser(
        prog="isolated-readiness-smoke",
        description=(
            "Verify that a serving container answers 409 DATA_NOT_READY against an empty, "
            "isolated artifact store. Creates no AWS resources and modifies none."
        ),
    )
    parser.add_argument("--isolated-bucket", required=True, help="a separate, empty, private bucket")
    parser.add_argument("--isolated-prefix", required=True, help="prefix inside that bucket")
    parser.add_argument(
        "--runtime-env-file",
        required=True,
        type=Path,
        help=f"env file holding {API_KEY_VARIABLE}; it is passed to the container, never printed",
    )
    parser.add_argument("--host-port", type=int, default=DEFAULT_HOST_PORT)
    parser.add_argument("--receipt-dir", type=Path, default=None)
    parser.add_argument(
        "--ready-timeout-seconds", type=float, default=DEFAULT_READY_TIMEOUT_SECONDS
    )
    parser.add_argument(
        "--ready-poll-seconds", type=float, default=DEFAULT_READY_POLL_SECONDS
    )
    parser.add_argument(
        "--confirm-isolated-store",
        action="store_true",
        help="required: confirms the target bucket is separate, empty and has no pointer",
    )
    return parser


def production_store_from(env_file: Path) -> tuple[str, str]:
    """Read the live bucket and prefix out of the runtime env file.

    Not flags. Two reasons: an operator cannot forget to pass what they never type, and the
    comparison then runs against what the deployment is actually configured with rather than
    against what somebody remembered. If the file does not name them, this run has nothing to
    compare the isolated target against and must not proceed.
    """
    bucket = read_env_value(env_file, PRODUCTION_BUCKET_VARIABLE)
    prefix = read_env_value(env_file, PRODUCTION_PREFIX_VARIABLE)
    if not bucket or not prefix:
        raise SmokeConfigurationError(
            f"The runtime environment file does not set {PRODUCTION_BUCKET_VARIABLE} and "
            f"{PRODUCTION_PREFIX_VARIABLE}, so there is nothing to check the isolated target "
            "against."
        )
    return bucket, prefix


def main(argv: list[str] | None = None, *, printer: Callable[[str], None] = print) -> int:
    args = build_parser().parse_args(argv)
    try:
        production_bucket, production_prefix = production_store_from(args.runtime_env_file)
    except (OSError, SmokeConfigurationError) as exc:
        printer(f"refused: {exc if isinstance(exc, SmokeConfigurationError) else 'the runtime environment file could not be read'}")
        return 2
    config = SmokeConfig(
        isolated_bucket=args.isolated_bucket,
        isolated_prefix=args.isolated_prefix,
        runtime_env_file=args.runtime_env_file,
        # From `docker inspect` on the running API container, by way of the wrapper. A
        # flag here would let a receipt name an image nobody verified.
        image_ref=os.environ.get(IMAGE_REF_VARIABLE, ""),
        confirmed_isolated=args.confirm_isolated_store,
        host_port=args.host_port,
        # Not a command-line flag: an operator-supplied name could differ from the one
        # the wrapper's trap knows, leaving each cleanup pointed at the wrong container.
        container_name=os.environ.get(CONTAINER_NAME_VARIABLE) or new_container_name(),
        receipt_dir=args.receipt_dir,
        production_bucket=production_bucket,
        production_prefix=production_prefix,
        ready_timeout_seconds=args.ready_timeout_seconds,
        ready_poll_seconds=args.ready_poll_seconds,
    )
    try:
        outcome = run_smoke(config)
    except SmokeConfigurationError as exc:
        printer(f"refused: {exc}")
        return 2
    except SmokeFailed as exc:
        # Already sanitised at the raise site: a status or "no answer yet", never the host,
        # the port or the client library's own wording.
        printer(f"failed: {exc}")
        printer("result: FAIL")
        return 1

    for line in summary_lines(config, outcome):
        printer(line)
    if outcome.receipt_path is not None:
        printer(f"receipt: {outcome.receipt_path}")
    return 0 if outcome.passed else 1


if __name__ == "__main__":  # pragma: no cover - module entry point
    raise SystemExit(main())
