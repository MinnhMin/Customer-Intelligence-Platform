"""The hosted serving smoke, exercised entirely offline.

No network, no Docker, no AWS, no Team A: the HTTP getter and the environment are injected.
The properties under test are the ones that decide whether this is safe to run against a live
deployment and safe to file afterwards -- it refuses an unsafe target, it checks the published
envelope without pinning any snapshot's values, and neither its output nor its receipt can
carry a credential, a payload or an infrastructure identifier.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from customer_intelligence.ops import hosted_serving_smoke as hosted
from customer_intelligence.ops.evidence import API_KEY_VARIABLE

pytestmark = pytest.mark.integration_api

# Stand-ins for values that would be real in an operator's shell.
BASE_URL = "https://hosted-smoke.example.invalid"
API_KEY = "inbound-api-key-not-a-real-secret"
CUSTOMER_ID = 1001
IMAGE_REF = "ghcr.io/example/customer-intelligence:0000000000000000000000000000000000000000"
FIXED_NOW = datetime(2026, 8, 26, 11, 0, 0, tzinfo=timezone.utc)


class _Marker:
    """Stands in for /.dockerenv without needing a container to run the tests in."""

    def __init__(self, present: bool):
        self._present = present

    def exists(self) -> bool:
        return self._present


_MARKER_PRESENT = _Marker(True)
_MARKER_ABSENT = _Marker(False)

# What a real body carries and a receipt must never repeat.
PII_NAME = "Yuki Tanaka"
PII_EMAIL = "user1001@seed.invalid"
INTERNAL_BUCKET = "internal-artifacts-bucket"
# Deliberately not the real default prefix ("customer-intelligence"): that string also
# appears inside the image reference, which the receipt records on purpose, so using it
# here would test the fixture rather than the redaction.
INTERNAL_PREFIX = "artifacts-prefix-that-must-never-be-recorded"


class FakeResponse:
    def __init__(self, status_code: int, payload=None):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        if self._payload is None:
            raise ValueError("no json body")
        return self._payload


def _meta(request_id: str = "req-hosted-1") -> dict:
    return {
        "as_of_date": "2026-08-24",
        "data_version": "sprint1",
        "rule_version": "1.0",
        "request_id": request_id,
    }


def _data_for(template: str) -> dict:
    # Values are deliberately realistic, PII included, so the redaction assertions have
    # something real to catch.
    base = {key: None for key in hosted.DATA_KEYS_BY_ROUTE[template]}
    base["customer_id"] = CUSTOMER_ID
    if "display_name" in base:
        base["display_name"] = PII_NAME
    if "profile" in base:
        base["profile"] = {"display_name": PII_NAME, "contact": PII_EMAIL}
    if "recommendations" in base:
        base["recommendations"] = [{"code": "LUXURY_PACKAGE", "title": "Luxury Resort Package"}]
    return base


def _ok_body(template: str, request_id: str = "req-hosted-1") -> dict:
    return {"data": _data_for(template), "meta": _meta(request_id), "error": None}


def _ok_payload(template: str, request_id: str = "req-hosted-1") -> FakeResponse:
    return FakeResponse(200, _ok_body(template, request_id))


def _config(tmp_path, **overrides) -> hosted.HostedSmokeConfig:
    kwargs = dict(
        base_url=BASE_URL,
        customer_id=CUSTOMER_ID,
        confirmed=True,
        receipt_dir=tmp_path / "receipt",
    )
    kwargs.update(overrides)
    return hosted.HostedSmokeConfig(**kwargs)


def _healthy_getter(payload_for=None, health_status: int = 200):
    payload_for = payload_for or _ok_payload

    def get(url, headers=None, timeout=None):
        if url.endswith(hosted.DEFAULT_HEALTH_PATH):
            return FakeResponse(health_status, {"status": "ok"})
        for template in hosted.ROUTE_TEMPLATES:
            if url.endswith(hosted.route_path(template, CUSTOMER_ID)):
                return payload_for(template)
        raise AssertionError(f"unexpected url: {url}")

    return get


def _run(config, *, in_container=True, monkeypatch=None, **kwargs):
    """run_smoke with the container marker faked, so provenance is exercised, not declared."""
    kwargs.setdefault("get", _healthy_getter())
    kwargs.setdefault("environ", {API_KEY_VARIABLE: API_KEY, hosted.IMAGE_REF_VARIABLE: IMAGE_REF})
    kwargs.setdefault("now", lambda: FIXED_NOW)
    marker = _MARKER_PRESENT if in_container else _MARKER_ABSENT
    original = hosted.CONTAINER_MARKER
    hosted.CONTAINER_MARKER = marker
    try:
        return hosted.run_smoke(config, **kwargs)
    finally:
        hosted.CONTAINER_MARKER = original


# --- refusing to start ------------------------------------------------------------------


def test_it_refuses_without_the_explicit_confirmation(tmp_path):
    with pytest.raises(hosted.ConfigurationRefused, match="confirm explicitly"):
        _run(_config(tmp_path, confirmed=False))


@pytest.mark.parametrize(
    ("label", "url", "match"),
    [
        ("plaintext would put the key on the wire", "http://x.example.invalid", "https"),
        ("credentials belong in a header", "https://user:pw@x.example.invalid", "userinfo"),
        ("a query can be logged by a proxy", "https://x.example.invalid/?debug=1", "query"),
        ("a fragment is not part of a request", "https://x.example.invalid/#f", "query"),
        ("the paths are this tool's to choose", "https://x.example.invalid/api", "origin only"),
        ("no host at all", "https://", "host"),
        ("nothing given", "   ", "must be given"),
    ],
)
def test_it_refuses_a_base_url_that_is_not_a_plain_https_origin(tmp_path, label, url, match):
    with pytest.raises(hosted.ConfigurationRefused, match=match):
        _run(_config(tmp_path, base_url=url))


@pytest.mark.parametrize("customer_id", [0, -1])
def test_it_refuses_a_customer_id_that_is_not_positive(tmp_path, customer_id):
    with pytest.raises(hosted.ConfigurationRefused, match="customer id"):
        _run(_config(tmp_path, customer_id=customer_id))


@pytest.mark.parametrize(
    "health_path", ["api/health", "/api//health", "/api/health?x=1", "https://elsewhere/health"]
)
def test_it_refuses_an_unsafe_health_path(tmp_path, health_path):
    with pytest.raises(hosted.ConfigurationRefused, match="health path"):
        _run(_config(tmp_path, health_path=health_path))


def test_it_refuses_when_no_api_key_can_be_found(tmp_path):
    """The key comes from the container's environment or a runtime env file, never a flag."""
    with pytest.raises(hosted.ConfigurationRefused, match=API_KEY_VARIABLE):
        _run(_config(tmp_path), environ={})


def test_it_reads_the_key_from_a_runtime_env_file_when_the_environment_has_none(tmp_path):
    env_file = tmp_path / ".env.api"
    env_file.write_text(f"{API_KEY_VARIABLE}={API_KEY}\n", encoding="utf-8")

    outcome = _run(
        _config(tmp_path, runtime_env_file=env_file, receipt_dir=None), environ={}
    )

    assert outcome.passed
    # A key read from a file is not the container's own environment, so this run cannot
    # claim the API-container provenance and would be refused a receipt.
    assert outcome.caller_context == hosted.CALLER_CONTEXT_UNVERIFIED


# --- the passing run --------------------------------------------------------------------


def test_health_and_all_three_routes_answering_200_is_a_pass(tmp_path):
    outcome = _run(_config(tmp_path))

    assert outcome.passed
    assert outcome.health_status == 200
    assert [p.route_template for p in outcome.probes] == list(hosted.ROUTE_TEMPLATES)
    assert all(p.status == 200 and p.request_id for p in outcome.probes)
    assert outcome.receipt_path is not None and outcome.receipt_path.is_file()


def test_the_authenticated_routes_carry_the_key_and_health_does_not(tmp_path):
    """Health is public through the proxy; the v1 routes are not."""
    seen: dict[str, dict | None] = {}

    def get(url, headers=None, timeout=None):
        seen[url] = headers
        return _healthy_getter()(url, headers=headers, timeout=timeout)

    _run(_config(tmp_path), get=get)

    health_url = f"{BASE_URL}{hosted.DEFAULT_HEALTH_PATH}"
    assert seen[health_url] is None
    for template in hosted.ROUTE_TEMPLATES:
        url = f"{BASE_URL}{hosted.route_path(template, CUSTOMER_ID)}"
        assert seen[url] == {"X-API-Key": API_KEY}


def test_the_default_health_path_is_the_proxy_prefixed_one(tmp_path):
    """Bare /health on the public hostname reaches the Dashboard, not the API.

    The proxy sends /v1/* to the API and everything unmatched to the Dashboard, so a smoke
    probing /health could report a healthy service while the API itself was down.
    """
    assert hosted.DEFAULT_HEALTH_PATH == "/api/health"


# --- what a failure looks like ----------------------------------------------------------


@pytest.mark.parametrize("status", [401, 403, 404, 409, 500, 503])
def test_any_route_status_other_than_200_fails(tmp_path, status):
    def payload_for(template):
        if template == hosted.ROUTE_TEMPLATES[1]:
            return FakeResponse(status, {"data": None, "meta": _meta(), "error": {"code": "X"}})
        return _ok_payload(template)

    outcome = _run(_config(tmp_path), get=_healthy_getter(payload_for))

    assert not outcome.passed
    assert outcome.receipt_path is None


def test_an_unhealthy_deployment_fails(tmp_path):
    outcome = _run(_config(tmp_path), get=_healthy_getter(health_status=503))

    assert not outcome.passed
    assert outcome.receipt_path is None


@pytest.mark.parametrize(
    ("label", "mangle"),
    [
        ("no meta at all", lambda body: {**body, "meta": None}),
        ("meta missing a contract field", lambda body: {**body, "meta": {"request_id": "r"}}),
        ("an error object under a 200", lambda body: {**body, "error": {"code": "INTERNAL_ERROR"}}),
        ("no data", lambda body: {**body, "data": None}),
        ("data missing a contract field", lambda body: {**body, "data": {"customer_id": 1}}),
        ("not an object at all", lambda body: ["not", "an", "envelope"]),
        ("envelope key missing", lambda body: {"meta": body["meta"], "error": None}),
    ],
)
def test_an_envelope_that_does_not_match_the_contract_fails(tmp_path, label, mangle):
    def payload_for(template):
        return FakeResponse(200, mangle(_ok_body(template)))

    outcome = _run(_config(tmp_path), get=_healthy_getter(payload_for))

    assert not outcome.passed, label
    assert outcome.receipt_path is None


@pytest.mark.parametrize("request_id", ["", "   ", None, 12345])
def test_an_empty_request_id_fails(tmp_path, request_id):
    def payload_for(template):
        body = _ok_body(template)
        body["meta"]["request_id"] = request_id
        return FakeResponse(200, body)

    outcome = _run(_config(tmp_path), get=_healthy_getter(payload_for))

    assert not outcome.passed
    assert outcome.receipt_path is None


def test_a_connection_failure_after_health_is_reported_safely(tmp_path):
    """A client's own error text names the host, the port and itself."""
    def get(url, headers=None, timeout=None):
        if url.endswith(hosted.DEFAULT_HEALTH_PATH):
            return FakeResponse(200, {"status": "ok"})
        raise ConnectionError(f"connection reset to {BASE_URL}:443 by httpx")

    with pytest.raises(hosted.SmokeFailed) as raised:
        _run(_config(tmp_path), get=get)

    message = str(raised.value)
    for leak in ("hosted-smoke.example.invalid", "443", "httpx", "reset"):
        assert leak not in message, leak
    assert raised.value.__cause__ is None


def test_the_cli_turns_a_connection_failure_into_a_fail_not_a_traceback(tmp_path, monkeypatch):
    printed: list[str] = []

    def fake_run_smoke(config, **kwargs):
        raise hosted.SmokeFailed("/v1/customer/1/summary could not be reached")

    monkeypatch.setattr(hosted, "run_smoke", fake_run_smoke)

    exit_code = hosted.main(
        [
            "--base-url", BASE_URL,
            "--customer-id", str(CUSTOMER_ID),
            "--confirm-hosted-serving-smoke",
        ],
        printer=printed.append,
    )

    assert exit_code == 1
    assert any("result: FAIL" in line for line in printed)
    assert all(API_KEY not in line for line in printed)


# --- the receipt ------------------------------------------------------------------------


def test_the_receipt_carries_the_limitation_sentence_verbatim(tmp_path):
    """Three 200s is exactly the kind of result somebody files as proof of an integration."""
    outcome = _run(_config(tmp_path))
    receipt = json.loads(outcome.receipt_path.read_text(encoding="utf-8"))

    assert receipt["limitation"] == hosted.LIMITATION_SENTENCE
    assert "không chứng minh một consumer bên ngoài như Team C đã gọi API" in receipt["limitation"]
    assert receipt["type"] == hosted.RECEIPT_TYPE
    assert receipt["result"] == "PASS"
    assert receipt["caller_context"] == hosted.CALLER_CONTEXT_DESCRIPTIONS[
        hosted.CALLER_CONTEXT_API_CONTAINER
    ]
    assert "not Team C acceptance evidence" in receipt["is_not"]


def test_the_receipt_records_only_the_allowlisted_fields(tmp_path):
    outcome = _run(_config(tmp_path))
    receipt = json.loads(outcome.receipt_path.read_text(encoding="utf-8"))

    assert set(receipt) == set(hosted.HostedSmokeReceipt.model_fields)
    for route in receipt["routes"]:
        assert set(route) == set(hosted.ReceiptRoute.model_fields)


def test_a_receipt_with_an_extra_field_is_refused_rather_than_written(tmp_path):
    """The strict schema is checked again on the way out, not only on the way in."""
    outcome = _run(_config(tmp_path, receipt_dir=tmp_path / "first"))
    receipt = json.loads(outcome.receipt_path.read_text(encoding="utf-8"))
    receipt["response_body"] = {"display_name": PII_NAME}

    with pytest.raises(hosted.ConfigurationRefused, match="schema"):
        hosted.write_receipt(receipt, tmp_path / "second")

    assert not (tmp_path / "second" / hosted.RECEIPT_FILENAME).exists()


def test_a_second_run_cannot_replace_the_first_receipt(tmp_path):
    receipt_dir = tmp_path / "evidence"
    first = _run(_config(tmp_path, receipt_dir=receipt_dir))
    original = first.receipt_path.read_bytes()

    with pytest.raises(hosted.ConfigurationRefused, match="already exists"):
        _run(_config(tmp_path, receipt_dir=receipt_dir))

    assert first.receipt_path.read_bytes() == original


@pytest.mark.parametrize(
    ("label", "secret"),
    [
        ("the inbound api key", API_KEY),
        ("a customer name", PII_NAME),
        ("a contact detail", PII_EMAIL),
        ("the credential header name", "X-API-Key"),
        ("the public hostname", "hosted-smoke.example.invalid"),
        ("an artifact bucket", INTERNAL_BUCKET),
        ("an artifact prefix", INTERNAL_PREFIX),
        ("a recommendation code from the body", "LUXURY_PACKAGE"),
    ],
)
def test_neither_the_receipt_nor_the_printed_summary_carries_it(tmp_path, label, secret):
    config = _config(tmp_path)
    outcome = _run(config)

    receipt = outcome.receipt_path.read_text(encoding="utf-8")
    printed = "\n".join(hosted.summary_lines(config, outcome))

    assert secret not in receipt, label
    assert secret not in printed, label


def test_the_printed_summary_still_says_what_happened(tmp_path):
    config = _config(tmp_path)
    outcome = _run(config)

    printed = "\n".join(hosted.summary_lines(config, outcome))

    assert "result: PASS" in printed
    assert "req-hosted-1" in printed
    assert hosted.LIMITATION_SENTENCE in printed
    for template in hosted.ROUTE_TEMPLATES:
        assert template in printed


def test_the_receipt_records_the_snapshot_but_no_business_value(tmp_path):
    """Which snapshot answered is contract metadata; what it said about a customer is not.

    Recording as_of_date, data_version and rule_version is the point: a receipt claiming the
    runtime served from the live run has to say which version it served. Recording a score,
    a segment or a recommendation code would be different -- those change on every republish
    and belong to a customer, not to the deployment.
    """
    outcome = _run(_config(tmp_path))
    receipt = json.loads(outcome.receipt_path.read_text(encoding="utf-8"))
    rendered = json.dumps(receipt)

    assert receipt["snapshot"] == {
        "as_of_date": "2026-08-24",
        "data_version": "sprint1",
        "rule_version": "1.0",
    }
    for business_value in ("LUXURY_PACKAGE", "Luxury Resort Package", PII_NAME, str(CUSTOMER_ID)):
        assert business_value not in rendered, business_value


# --- provenance is stated, not assumed --------------------------------------------------


def test_a_run_from_outside_a_container_cannot_earn_a_receipt(tmp_path):
    """The mandated limitation sentence says the request came from the API container.

    Provenance is detected, not declared: there is no flag that makes this run claim it.
    """
    with pytest.raises(hosted.ConfigurationRefused, match="api-container-exec"):
        _run(_config(tmp_path), in_container=False)

    assert not (tmp_path / "receipt" / hosted.RECEIPT_FILENAME).exists()


def test_a_run_from_outside_a_container_still_checks_the_deployment(tmp_path):
    """Checking is useful from anywhere; only the evidence is restricted."""
    outcome = _run(_config(tmp_path, receipt_dir=None), in_container=False)

    assert outcome.passed
    assert outcome.caller_context == hosted.CALLER_CONTEXT_UNVERIFIED
    assert outcome.receipt_path is None


def test_the_cli_offers_no_way_to_claim_the_api_container_context(tmp_path):
    """A flag would put provenance in the hands of whoever typed the command."""
    options = set(hosted.build_parser()._option_string_actions)

    assert "--caller-context" not in options
    assert "--image-ref" not in options


def test_the_cli_running_outside_a_container_reports_unverified_and_writes_nothing(
    tmp_path, monkeypatch
):
    printed: list[str] = []
    monkeypatch.setattr(hosted, "CONTAINER_MARKER", _MARKER_ABSENT)
    monkeypatch.setenv(API_KEY_VARIABLE, API_KEY)
    monkeypatch.setattr(hosted, "run_smoke", lambda config, **kwargs: hosted.HostedSmokeOutcome(
        health_status=200, caller_context=hosted.CALLER_CONTEXT_UNVERIFIED
    ))

    hosted.main(
        [
            "--base-url", BASE_URL,
            "--customer-id", str(CUSTOMER_ID),
            "--confirm-hosted-serving-smoke",
        ],
        printer=printed.append,
    )

    joined = " ".join(printed)
    assert hosted.CALLER_CONTEXT_DESCRIPTIONS[hosted.CALLER_CONTEXT_UNVERIFIED] in joined
    assert "receipt:" not in joined


@pytest.mark.parametrize(
    ("label", "in_container", "environ"),
    [
        ("not in a container at all", False, {API_KEY_VARIABLE: API_KEY}),
        ("in a container without the API's own key", True, {}),
    ],
)
def test_both_signals_are_needed_to_claim_the_api_container(tmp_path, label, in_container, environ):
    marker = _MARKER_PRESENT if in_container else _MARKER_ABSENT

    assert hosted.detect_caller_context(environ, marker=marker) == (
        hosted.CALLER_CONTEXT_UNVERIFIED
    ), label


def test_the_image_ref_comes_from_the_environment_the_wrapper_sets(tmp_path):
    """`docker inspect` decides what image is recorded, not the person running the command."""
    outcome = _run(_config(tmp_path))
    receipt = json.loads(outcome.receipt_path.read_text(encoding="utf-8"))

    assert receipt["image_ref"] == IMAGE_REF


def test_a_receipt_is_refused_when_no_image_ref_was_supplied(tmp_path):
    """Detecting the container is enough to reach the receipt without the wrapper.

    That path has to be closed: a Gate 4 receipt with no image is a record of a deployment
    nobody can identify later. Only the wrapper supplies the image, from `docker inspect`.
    """
    with pytest.raises(hosted.ConfigurationRefused, match=hosted.IMAGE_REF_VARIABLE):
        _run(_config(tmp_path), environ={API_KEY_VARIABLE: API_KEY})

    assert not (tmp_path / "receipt" / hosted.RECEIPT_FILENAME).exists()


def test_running_without_a_receipt_still_works_without_an_image_ref(tmp_path):
    """Checking the deployment does not need the image; only filing evidence does."""
    outcome = _run(
        _config(tmp_path, receipt_dir=None), environ={API_KEY_VARIABLE: API_KEY}
    )

    assert outcome.passed


# --- snapshot provenance ----------------------------------------------------------------


@pytest.mark.parametrize("key", hosted.SNAPSHOT_KEYS)
def test_a_snapshot_field_that_is_empty_fails(tmp_path, key):
    """A served snapshot has to identify itself, or the receipt cannot say what was served."""
    def payload_for(template):
        body = _ok_body(template)
        body["meta"][key] = None
        return FakeResponse(200, body)

    outcome = _run(_config(tmp_path), get=_healthy_getter(payload_for))

    assert not outcome.passed
    assert any(key in failure for failure in outcome.failures)
    assert outcome.receipt_path is None


def test_routes_reporting_different_snapshots_fail(tmp_path):
    """Three routes read one published snapshot; disagreement means a mid-run swap."""
    def payload_for(template):
        body = _ok_body(template)
        if template == hosted.ROUTE_TEMPLATES[2]:
            body["meta"]["data_version"] = "a-different-version"
        return FakeResponse(200, body)

    outcome = _run(_config(tmp_path), get=_healthy_getter(payload_for))

    assert not outcome.passed
    assert any("same snapshot metadata" in failure for failure in outcome.failures)
    assert outcome.receipt_path is None


# --- unusable timeouts ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "timeout"),
    [
        ("zero is not a timeout", 0.0),
        ("negative is not a timeout", -1.0),
        ("NaN slips past every comparison", float("nan")),
        ("infinity waits forever", float("inf")),
        ("negative infinity is not a duration", float("-inf")),
    ],
)
def test_an_unusable_timeout_is_refused_before_any_request(tmp_path, label, timeout):
    """argparse builds this with float(), and float() accepts "nan" and "inf"."""
    calls: list[str] = []

    def get(url, headers=None, timeout=None):  # pragma: no cover - must never run
        calls.append(url)
        raise AssertionError("a live request was made despite an unusable timeout")

    with pytest.raises(hosted.ConfigurationRefused, match="timeout"):
        _run(_config(tmp_path, timeout_seconds=timeout), get=get)

    assert calls == []


def test_a_base_url_with_an_unparseable_port_is_refused_not_raised(tmp_path):
    """urlsplit parses the port lazily, so a bad one raises later than the other checks."""
    with pytest.raises(hosted.ConfigurationRefused, match="port"):
        _run(_config(tmp_path, base_url="https://host.example.invalid:not-a-port"))


# --- the wrapper ------------------------------------------------------------------------


# --- the snapshot date is a contract format, not just a non-empty string ----------------


@pytest.mark.parametrize(
    ("label", "value"),
    [
        ("the basic ISO form is not format: date", "20260824"),
        ("an unpadded month is not format: date", "2026-8-24"),
        ("a month that does not exist", "2026-13-01"),
        ("free text", "yesterday"),
        ("a timestamp is not a date", "2026-08-24T00:00:00Z"),
    ],
)
def test_an_as_of_date_that_is_not_the_contract_format_fails(tmp_path, label, value):
    """The receipt keeps this for as long as it exists; "20260824" is provenance nobody can
    line up against another record."""
    def payload_for(template):
        body = _ok_body(template)
        body["meta"]["as_of_date"] = value
        return FakeResponse(200, body)

    outcome = _run(_config(tmp_path), get=_healthy_getter(payload_for))

    assert not outcome.passed, label
    assert any("as_of_date" in failure for failure in outcome.failures)
    assert outcome.receipt_path is None


def test_a_valid_date_is_canonicalised_before_it_is_recorded(tmp_path):
    def payload_for(template):
        body = _ok_body(template)
        body["meta"]["as_of_date"] = "  2026-08-24  "
        return FakeResponse(200, body)

    outcome = _run(_config(tmp_path), get=_healthy_getter(payload_for))
    receipt = json.loads(outcome.receipt_path.read_text(encoding="utf-8"))

    assert receipt["snapshot"]["as_of_date"] == "2026-08-24"


def _wrapper_script() -> str:
    return (
        Path(__file__).resolve().parents[2] / "scripts" / "hosted-serving-smoke.sh"
    ).read_text(encoding="utf-8")


def test_the_wrapper_runs_inside_the_api_container():
    """The only supported way to produce a receipt, because it is the only honest one."""
    script = _wrapper_script()

    assert "set -euo pipefail" in script
    assert "docker exec" in script
    assert "--confirm-hosted-serving-smoke" in script
    # No hostname and no credential may be baked in.
    assert "duckdns" not in script
    assert "--api-key" not in script


def test_the_wrapper_reads_the_image_from_the_running_container():
    """A receipt naming an image the operator typed would be their claim, not a measurement."""
    script = _wrapper_script()

    assert "docker inspect --format '{{.Config.Image}}'" in script
    assert f"--env \"{hosted.IMAGE_REF_VARIABLE}=" in script


@pytest.mark.parametrize("flag", ["--image-ref", "--receipt-dir"])
def test_the_wrapper_refuses_the_flags_it_owns(flag):
    """Passing either would let a receipt name an unverified image, or land where nobody looks."""
    script = _wrapper_script()

    assert flag in script
    assert "refused: $1 is set by this script and cannot be passed in" in script


def test_the_wrapper_copies_the_receipt_out_to_the_host():
    """The API container mounts only /data, so a receipt written inside it is not on the host.

    Written to a throwaway path inside the container, copied out, and refused up front if the
    host destination already holds one -- the module's no-overwrite rule has to hold at the
    place the file actually ends up.
    """
    script = _wrapper_script()

    assert "--host-receipt-dir" in script
    # An executed line, not a mention: a commented-out copy would satisfy a substring check
    # while leaving the receipt stranded inside the container.
    copy_lines = [
        line.strip()
        for line in script.splitlines()
        if line.strip().startswith("docker cp")
    ]
    assert len(copy_lines) == 1, copy_lines
    assert "${CONTAINER_RECEIPT_DIR}" in copy_lines[0]
    assert "${HOST_RECEIPT_PATH}" in copy_lines[0]
    # Created atomically rather than checked then created: `mkdir` without -p fails if the
    # directory exists, so two concurrent runs cannot both pass a check and then have the
    # second copy overwrite the first one's evidence.
    assert 'if ! mkdir "${HOST_RECEIPT_DIR}"' in script
    assert "mkdir -p" not in script
    assert "already exists; name a new directory" in script
    # The in-container directory is cleaned up on every exit path, and the host directory is
    # removed only while it is still empty.
    assert "trap cleanup EXIT INT TERM" in script
    assert 'rm -rf "${CONTAINER_RECEIPT_DIR}"' in script
    assert 'rmdir "${HOST_RECEIPT_DIR}"' in script


def test_the_in_container_temp_directory_is_unique_per_run():
    """A shared temp path would let one run's cleanup delete another's uncopied receipt."""
    script = _wrapper_script()

    assert 'CONTAINER_RECEIPT_DIR="/tmp/hosted-serving-smoke-receipt-$$"' in script
