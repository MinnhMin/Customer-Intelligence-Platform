"""Prove the deployed API serves v1 over the public HTTPS hostname, through the proxy.

What this checks: that a request leaving the API container, going out to the public HTTPS
hostname, through the reverse proxy and back into the deployed API, gets `200` on the three
v1 customer routes with an envelope that matches the published contract. It exercises the
deployment, the proxy routing and the serving runtime against whatever snapshot the artifact
store currently publishes.

What it does **not** establish is who called. The request originates inside the deployment, so
it says nothing about an external consumer having reached the API. Every receipt carries that
limitation as a sentence rather than a footnote, because a file recording "three 200s" is
otherwise exactly what someone would cite as proof of an external integration.

Two details of this deployment's routing matter and are easy to get wrong:

* the proxy sends `/v1/*` to the API but everything unmatched to the Dashboard, so probing
  `/health` on the public hostname reaches the *Dashboard* and can return 200 while the API
  is down. The API's own health route is published under the proxy's stripped `/api` prefix;
* nothing here may hard-code the hostname. It is supplied per run, and never recorded.

Nothing here calls Team A, touches the artifact store, or changes any contract.
"""

import json
import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, ValidationError

from customer_intelligence.ops.evidence import (
    API_KEY_VARIABLE,
    ConfigurationRefused,
    SmokeFailed,
    read_api_key,
    write_receipt_exclusively,
)

RECEIPT_SCHEMA_VERSION = "1.0"
RECEIPT_TYPE = "hosted_serving_smoke"
RECEIPT_CLAIM = "deployment_reverse_proxy_and_serving_runtime_reachable_over_public_https"
RECEIPT_FILENAME = "hosted_serving_smoke.json"

# Written into every receipt verbatim. The whole point of this tool is a result that is easy
# to over-read, so the limitation travels with it rather than living in a document nobody
# opens next to the file.
LIMITATION_SENTENCE = (
    "Request xuất phát từ API container nhưng đi qua hostname HTTPS/Caddy công khai. "
    "Kết quả chứng minh deployment, reverse proxy và serving runtime đang hoạt động với "
    "artifact S3/live run. Nó không chứng minh một consumer bên ngoài như Team C đã gọi API."
)
RECEIPT_IS_NOT = (
    "not Team C acceptance evidence",
    "not proof that any external consumer called the API",
    "not source-read evidence",
    "not a check of the artifact store, its bucket or its pointer",
)

# Detected, never declared. A flag would leave provenance up to whoever ran the command, and
# the mandated limitation sentence in every receipt states where the request came from. Only
# the first value earns a receipt; the second runs and reports, but writing that sentence for
# it would be recording something untrue.
#
# What is actually checked: the process is inside a container, and the API's own inbound key
# is in that container's environment rather than read from a file someone pointed at. Neither
# is proof against a determined operator with root -- nothing available in-process is -- but
# together they cannot be satisfied by running the module from a shell on the host, which is
# the mistake this is here to prevent.
CONTAINER_MARKER = Path("/.dockerenv")
IMAGE_REF_VARIABLE = "SMOKE_IMAGE_REF"
CALLER_CONTEXT_API_CONTAINER = "api-container-exec"
CALLER_CONTEXT_UNVERIFIED = "unverified"
CALLER_CONTEXTS = (CALLER_CONTEXT_API_CONTAINER, CALLER_CONTEXT_UNVERIFIED)
CALLER_CONTEXT_DESCRIPTIONS = {
    CALLER_CONTEXT_API_CONTAINER: (
        "request issued from inside the deployment: a container carrying the API's own "
        "inbound key in its environment"
    ),
    CALLER_CONTEXT_UNVERIFIED: "caller location not verified",
}
TRANSPORT = "public HTTPS hostname through the reverse proxy"
# Recorded instead of the hostname. A receipt can end up committed, and the host belongs to
# the operator's environment rather than to this repository.
ENTRYPOINT = "public HTTPS origin supplied at run time; deliberately not recorded"

ROUTE_TEMPLATES = (
    "/v1/customer/{id}/summary",
    "/v1/customer/{id}/recommendation",
    "/v1/customer/{id}/insight",
)
# The proxy strips this prefix before forwarding, so it is the API's /health. Bare /health on
# the public hostname falls through to the Dashboard, which would answer 200 for the wrong
# service entirely.
DEFAULT_HEALTH_PATH = "/api/health"
EXPECTED_STATUS = 200
EXPECTED_HEALTH_STATUS = 200

# Envelope keys the published contract requires. Presence only: this tool must not pin a
# score, a segment, a recommendation code or any other value that belongs to one snapshot.
ENVELOPE_KEYS = ("data", "meta", "error")
META_KEYS = ("as_of_date", "data_version", "rule_version", "request_id")
# The subset that identifies the snapshot the runtime answered from.
SNAPSHOT_KEYS = ("as_of_date", "data_version", "rule_version")
DATA_KEYS_BY_ROUTE = {
    "/v1/customer/{id}/summary": (
        "customer_id",
        "display_name",
        "segment",
        "score",
        "favorite_hotel",
        "last_booking_date",
        "primary_recommendation",
    ),
    "/v1/customer/{id}/recommendation": (
        "customer_id",
        "recommendations",
        "as_of_date",
        "data_version",
        "rule_version",
    ),
    "/v1/customer/{id}/insight": (
        "customer_id",
        "profile",
        "features",
        "segment",
        "score",
        "as_of_date",
        "data_version",
        "rule_version",
    ),
}

_SAFE_PATH = re.compile(r"^/[A-Za-z0-9._~\-/]*$")


@dataclass(frozen=True)
class HostedSmokeConfig:
    base_url: str
    customer_id: int
    confirmed: bool = False
    health_path: str = DEFAULT_HEALTH_PATH
    runtime_env_file: Path | None = None
    receipt_dir: Path | None = None
    timeout_seconds: float = 15.0


@dataclass(frozen=True)
class RouteProbe:
    route_template: str
    status: int
    request_id: str | None
    meta_keys_present: bool
    data_keys_present: bool
    as_of_date: str | None = None
    data_version: str | None = None
    rule_version: str | None = None

    @property
    def snapshot_metadata(self) -> tuple[str | None, str | None, str | None]:
        return (self.as_of_date, self.data_version, self.rule_version)


@dataclass
class HostedSmokeOutcome:
    health_status: int | None = None
    probes: list[RouteProbe] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    receipt_path: Path | None = None
    caller_context: str = CALLER_CONTEXT_UNVERIFIED

    @property
    def passed(self) -> bool:
        return not self.failures

    @property
    def snapshot_metadata(self) -> tuple[str | None, str | None, str | None]:
        """The metadata the routes agreed on, or Nones when there is nothing to agree on."""
        return self.probes[0].snapshot_metadata if self.probes else (None, None, None)


class ReceiptSnapshot(BaseModel):
    """Which published snapshot answered. Contract metadata only, no business values."""

    model_config = ConfigDict(extra="forbid", strict=True)

    as_of_date: str
    data_version: str
    rule_version: str


class ReceiptRoute(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    route_template: str
    status: int
    request_id: str
    meta_keys_present: bool
    data_keys_present: bool


class ReceiptHealth(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    path: str
    status: int


class HostedSmokeReceipt(BaseModel):
    """The only shape a receipt may take.

    Strict and closed on purpose: a receipt is written by code that has just held a response
    body and an API key, and `extra="forbid"` means a field cannot be added to it without
    someone editing this class and being asked why.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: str
    type: str
    claim: str
    limitation: str
    is_not: list[str]
    generated_at: str
    caller_context: str
    transport: str
    entrypoint: str
    image_ref: str
    health: ReceiptHealth
    snapshot: ReceiptSnapshot
    routes: list[ReceiptRoute]
    result: str


def detect_caller_context(environ: dict, *, marker=None) -> str:
    """Work out where this run is issued from, from evidence rather than from a flag.

    The marker is looked up at call time rather than bound as a default, so the module-level
    constant is the single source of truth for what counts as "inside a container".
    """
    marker = marker if marker is not None else CONTAINER_MARKER
    in_container = marker.exists()
    key_from_container_environment = bool((environ.get(API_KEY_VARIABLE) or "").strip())
    if in_container and key_from_container_environment:
        return CALLER_CONTEXT_API_CONTAINER
    return CALLER_CONTEXT_UNVERIFIED


def canonical_as_of_date(value: str) -> str:
    """Return the contract's `format: date`, or refuse it.

    The receipt keeps this for as long as the receipt exists, and a snapshot identified as
    "20260824" is a provenance nobody can compare against anything. Parsed and re-rendered
    rather than pattern-matched, so only a real calendar date survives.
    """
    candidate = value.strip() if isinstance(value, str) else ""
    try:
        parsed = date.fromisoformat(candidate)
    except ValueError:
        raise SmokeFailed(
            "meta.as_of_date is not an ISO calendar date as the contract declares"
        ) from None
    if parsed.isoformat() != candidate:
        # date.fromisoformat also accepts the basic form ("20260824"). The contract declares
        # `format: date`, which is the extended form, and a receipt that accepted both would
        # store two spellings of the same day.
        raise SmokeFailed(
            "meta.as_of_date is not in the contract's YYYY-MM-DD form"
        ) from None
    return parsed.isoformat()


def safe_https_origin(raw: str) -> str:
    """Accept an HTTPS origin and nothing more.

    Refuses anything that could send the request, or the API key with it, somewhere other
    than the host the operator named: a plaintext scheme, credentials in the URL, a query or
    fragment that a proxy might log, and a path, because the paths are this tool's to choose.
    """
    candidate = (raw or "").strip()
    if not candidate:
        raise ConfigurationRefused("A public HTTPS base URL must be given explicitly.")
    parts = urlsplit(candidate)
    if parts.scheme != "https":
        raise ConfigurationRefused(
            "The base URL must be https. This request carries an API key, and plaintext "
            "would put it on the wire."
        )
    if not parts.hostname:
        raise ConfigurationRefused("The base URL must name a host.")
    if parts.username or parts.password:
        raise ConfigurationRefused(
            "The base URL must not carry userinfo; credentials belong in a header, not a URL."
        )
    if parts.query or parts.fragment:
        raise ConfigurationRefused("The base URL must not carry a query or a fragment.")
    if parts.path not in ("", "/"):
        raise ConfigurationRefused(
            "The base URL must be an origin only; this tool appends the contract's own paths."
        )
    try:
        parsed_port = parts.port
    except ValueError:
        # urlsplit only parses the port lazily, so a non-numeric one raises here rather than
        # above. Neutral wording, and a refusal like every other bad URL: no traceback, and
        # nothing goes out on the wire.
        raise ConfigurationRefused("The base URL does not carry a valid port.") from None
    port = f":{parsed_port}" if parsed_port else ""
    return f"https://{parts.hostname}{port}"


def validate_config(config: HostedSmokeConfig) -> None:
    if not config.confirmed:
        raise ConfigurationRefused(
            "Refusing to start: confirm explicitly that a hosted serving smoke against a "
            "live deployment is intended."
        )
    safe_https_origin(config.base_url)
    if not isinstance(config.customer_id, int) or config.customer_id < 1:
        raise ConfigurationRefused("The customer id must be a positive integer.")
    if not _SAFE_PATH.match(config.health_path) or "//" in config.health_path:
        raise ConfigurationRefused("The health path must be a safe root-relative path.")
    if not math.isfinite(config.timeout_seconds) or config.timeout_seconds <= 0:
        # Finite as well as positive: argparse builds this with float(), and float() accepts
        # "nan" and "inf". Every ordinary comparison against NaN is False, so a NaN timeout
        # slips past `<= 0` and reaches the HTTP client, where it becomes an unpredictable
        # wait or a late error -- after the live request has already gone out.
        raise ConfigurationRefused(
            "The request timeout must be finite and greater than zero."
        )


def resolve_api_key(config: HostedSmokeConfig, environ: dict) -> str:
    """Prefer the API container's own environment, then a runtime env file.

    Either way the key stays in this process. It is never an argument, so it cannot be read
    out of the process table, and it never reaches the receipt or the printed summary.
    """
    from_environment = (environ.get(API_KEY_VARIABLE) or "").strip()
    if from_environment:
        return from_environment
    if config.runtime_env_file is not None:
        return read_api_key(config.runtime_env_file)
    raise ConfigurationRefused(
        f"{API_KEY_VARIABLE} is not set in this environment, and no runtime env file was "
        "given to read it from."
    )


def _json_or_none(response: Any) -> Any:
    try:
        return response.json()
    except Exception:  # noqa: BLE001 - a non-JSON body is a failure, not an exception to raise
        return None


def check_envelope(route_template: str, payload: Any) -> tuple[list[str], RouteProbe | None]:
    """Check the published envelope shape, and never a business value.

    Presence of the contract's required keys, a non-empty request id, and no error object.
    Deliberately not: the score, the segment, the recommendation code, the dates. Those
    belong to whichever snapshot happens to be published, and pinning them here would turn
    an ordinary republish into a failing smoke.
    """
    failures: list[str] = []
    if not isinstance(payload, dict):
        return [f"{route_template}: the response body is not a JSON object"], None

    missing_envelope = [key for key in ENVELOPE_KEYS if key not in payload]
    if missing_envelope:
        failures.append(f"{route_template}: envelope is missing {', '.join(missing_envelope)}")
    if payload.get("error") is not None:
        failures.append(f"{route_template}: a 200 response carried an error object")

    meta = payload.get("meta")
    meta_keys_present = isinstance(meta, dict) and all(key in meta for key in META_KEYS)
    if not meta_keys_present:
        failures.append(f"{route_template}: meta is missing required contract fields")

    request_id = meta.get("request_id") if isinstance(meta, dict) else None
    if not isinstance(request_id, str) or not request_id.strip():
        failures.append(f"{route_template}: meta.request_id is empty")
        request_id = None

    data = payload.get("data")
    expected = DATA_KEYS_BY_ROUTE[route_template]
    data_keys_present = isinstance(data, dict) and all(key in data for key in expected)
    if not data_keys_present:
        failures.append(f"{route_template}: data is missing required contract fields")

    # Contract fields, not business values: they name which published snapshot answered.
    # A receipt that says "serving from the S3 live run" without recording which run is an
    # assertion nobody can check later.
    snapshot = {key: (meta.get(key) if isinstance(meta, dict) else None) for key in SNAPSHOT_KEYS}
    for key, value in snapshot.items():
        if not isinstance(value, str) or not value.strip():
            failures.append(f"{route_template}: meta.{key} is empty")
            snapshot[key] = None
    if snapshot["as_of_date"] is not None:
        # The contract declares this `format: date`. Canonicalised rather than trusted,
        # because it becomes permanent provenance and "20260824" is not a date anyone can
        # line up against another record.
        try:
            snapshot["as_of_date"] = canonical_as_of_date(snapshot["as_of_date"])
        except SmokeFailed as exc:
            failures.append(f"{route_template}: {exc}")
            snapshot["as_of_date"] = None

    probe = RouteProbe(
        route_template=route_template,
        status=EXPECTED_STATUS,
        request_id=request_id,
        meta_keys_present=meta_keys_present,
        data_keys_present=data_keys_present,
        **snapshot,
    )
    return failures, probe


def route_path(route_template: str, customer_id: int) -> str:
    return route_template.replace("{id}", str(customer_id))


def build_receipt(
    config: HostedSmokeConfig,
    outcome: HostedSmokeOutcome,
    generated_at: datetime,
    caller_context: str,
    image_ref: str,
) -> dict:
    receipt = HostedSmokeReceipt(
        schema_version=RECEIPT_SCHEMA_VERSION,
        type=RECEIPT_TYPE,
        claim=RECEIPT_CLAIM,
        limitation=LIMITATION_SENTENCE,
        is_not=list(RECEIPT_IS_NOT),
        generated_at=generated_at.astimezone(timezone.utc)
        .isoformat()
        .replace("+00:00", "Z"),
        caller_context=CALLER_CONTEXT_DESCRIPTIONS[caller_context],
        transport=TRANSPORT,
        entrypoint=ENTRYPOINT,
        image_ref=image_ref,
        health=ReceiptHealth(path=config.health_path, status=outcome.health_status or 0),
        snapshot=ReceiptSnapshot(**dict(zip(SNAPSHOT_KEYS, outcome.snapshot_metadata))),
        routes=[
            ReceiptRoute(
                route_template=probe.route_template,
                status=probe.status,
                request_id=probe.request_id or "",
                meta_keys_present=probe.meta_keys_present,
                data_keys_present=probe.data_keys_present,
            )
            for probe in outcome.probes
        ],
        result="PASS",
    )
    return receipt.model_dump()


def write_receipt(receipt: dict, receipt_dir: Path) -> Path:
    try:
        HostedSmokeReceipt.model_validate(receipt)
    except ValidationError:
        # Re-validated on the way out as well as on the way in: the receipt is the artefact
        # that outlives the run, and a field added by a careless edit must not reach disk.
        raise ConfigurationRefused(
            "The receipt does not match its schema and was not written."
        ) from None
    return write_receipt_exclusively(
        json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", receipt_dir, RECEIPT_FILENAME
    )


def summary_lines(
    config: HostedSmokeConfig,
    outcome: HostedSmokeOutcome,
    caller_context: str = CALLER_CONTEXT_UNVERIFIED,
) -> list[str]:
    """Statuses, request ids and route templates. No host, no key, no response body."""
    lines = [
        f"caller: {CALLER_CONTEXT_DESCRIPTIONS[caller_context]}",
        f"transport: {TRANSPORT}",
        f"{config.health_path}: {outcome.health_status}",
    ]
    for probe in outcome.probes:
        request_id = f" request_id={probe.request_id}" if probe.request_id else ""
        lines.append(f"{probe.route_template}: {probe.status}{request_id}")
    lines.append("result: PASS" if outcome.passed else "result: FAIL")
    lines.extend(f"  {failure}" for failure in outcome.failures)
    lines.append(f"limitation: {LIMITATION_SENTENCE}")
    return lines


def run_smoke(
    config: HostedSmokeConfig,
    *,
    get: Callable[..., Any] | None = None,
    environ: dict | None = None,
    now: Callable[[], datetime] | None = None,
) -> HostedSmokeOutcome:
    validate_config(config)
    import os

    resolved_environ = environ if environ is not None else dict(os.environ)
    origin = safe_https_origin(config.base_url)
    api_key = resolve_api_key(config, resolved_environ)
    caller_context = detect_caller_context(resolved_environ)
    # The image is reported by the wrapper from `docker inspect`, not by whoever typed the
    # command: a receipt naming an image the operator chose would be a claim about the
    # deployment made by its reader.
    image_ref = (resolved_environ.get(IMAGE_REF_VARIABLE) or "").strip() or None
    outcome = HostedSmokeOutcome(caller_context=caller_context)

    if get is None:
        import httpx

        get = httpx.get
    now = now or (lambda: datetime.now(timezone.utc))

    def fetch(path: str, *, authenticated: bool) -> Any:
        headers = {"X-API-Key": api_key} if authenticated else None
        try:
            return get(f"{origin}{path}", headers=headers, timeout=config.timeout_seconds)
        except Exception:  # noqa: BLE001 - the client's exception types are not this contract
            # `from None`: a client's error text names the host, the port and itself, and
            # this tool's output is meant to be safe to paste anywhere.
            raise SmokeFailed(f"{path} could not be reached over the public hostname") from None

    health = fetch(config.health_path, authenticated=False)
    outcome.health_status = health.status_code
    if health.status_code != EXPECTED_HEALTH_STATUS:
        outcome.failures.append(
            f"{config.health_path}: expected {EXPECTED_HEALTH_STATUS}, got {health.status_code}"
        )

    for template in ROUTE_TEMPLATES:
        response = fetch(route_path(template, config.customer_id), authenticated=True)
        if response.status_code != EXPECTED_STATUS:
            outcome.failures.append(
                f"{template}: expected {EXPECTED_STATUS}, got {response.status_code}"
            )
            continue
        failures, probe = check_envelope(template, _json_or_none(response))
        outcome.failures.extend(failures)
        if probe is not None:
            outcome.probes.append(probe)

    # Three routes read the same published snapshot. If they disagree, the runtime swapped
    # snapshots mid-run or is serving from more than one, and a receipt naming any single
    # version would be recording something that was never true of the whole run.
    distinct = {probe.snapshot_metadata for probe in outcome.probes}
    if len(distinct) > 1:
        outcome.failures.append(
            "the three routes did not report the same snapshot metadata"
        )

    if outcome.passed and config.receipt_dir is not None:
        if not image_ref:
            # Detecting the container is enough to reach this point without the wrapper, and
            # a Gate 4 receipt with no image is a record of a deployment nobody can identify
            # afterwards. The wrapper reads it from `docker inspect`; nothing else supplies
            # it, so its absence means this did not go through the supported path.
            raise ConfigurationRefused(
                f"{IMAGE_REF_VARIABLE} is not set, so the image under test cannot be "
                "recorded. Run this through scripts/hosted-serving-smoke.sh."
            )
        if caller_context != CALLER_CONTEXT_API_CONTAINER:
            # The mandated limitation sentence states the request came from the API
            # container. Writing it for a run that did not would put a false provenance into
            # permanent evidence, so this reports the result and stops.
            raise ConfigurationRefused(
                "A receipt is only written for a run whose caller context is "
                f"{CALLER_CONTEXT_API_CONTAINER}; this run was detected as "
                f"{caller_context}. Run it through scripts/hosted-serving-smoke.sh."
            )
        outcome.receipt_path = write_receipt(
            build_receipt(config, outcome, now(), caller_context, image_ref),
            config.receipt_dir,
        )
    return outcome


def build_parser():
    import argparse

    parser = argparse.ArgumentParser(
        prog="hosted-serving-smoke",
        description=(
            "Verify the deployed API answers the three v1 customer routes over the public "
            "HTTPS hostname. Proves deployment, proxy and serving runtime -- not who called."
        ),
    )
    parser.add_argument("--base-url", required=True, help="public HTTPS origin, no path")
    parser.add_argument("--customer-id", required=True, type=int)
    parser.add_argument("--health-path", default=DEFAULT_HEALTH_PATH)
    parser.add_argument(
        "--runtime-env-file",
        type=Path,
        default=None,
        help=f"read {API_KEY_VARIABLE} from here when it is not already in the environment",
    )
    parser.add_argument("--receipt-dir", type=Path, default=None)
    parser.add_argument("--timeout-seconds", type=float, default=15.0)
    parser.add_argument("--confirm-hosted-serving-smoke", action="store_true")
    return parser


def main(argv: list[str] | None = None, *, printer: Callable[[str], None] = print) -> int:
    args = build_parser().parse_args(argv)
    config = HostedSmokeConfig(
        base_url=args.base_url,
        customer_id=args.customer_id,
        confirmed=args.confirm_hosted_serving_smoke,
        health_path=args.health_path,
        runtime_env_file=args.runtime_env_file,
        receipt_dir=args.receipt_dir,
        timeout_seconds=args.timeout_seconds,
    )
    try:
        outcome = run_smoke(config)
    except ConfigurationRefused as exc:
        printer(f"refused: {exc}")
        return 2
    except SmokeFailed as exc:
        printer(f"failed: {exc}")
        printer("result: FAIL")
        return 1

    for line in summary_lines(config, outcome, outcome.caller_context):
        printer(line)
    if outcome.receipt_path is not None:
        printer(f"receipt: {outcome.receipt_path}")
    return 0 if outcome.passed else 1


if __name__ == "__main__":  # pragma: no cover - module entry point
    raise SystemExit(main())
