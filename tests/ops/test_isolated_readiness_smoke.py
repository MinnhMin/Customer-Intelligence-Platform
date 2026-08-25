"""The isolated 409 DATA_NOT_READY smoke procedure, exercised entirely offline.

No Docker, no AWS, no network: `subprocess.run` and the HTTP getter are both injected, so
these tests cover what the tool would do rather than doing it. The properties under test are
the ones that make the procedure safe to hand to an operator -- it refuses an unconfirmed or
production-shaped target, it never puts a secret or a bucket name anywhere readable, and it
removes the container on every exit path.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from customer_intelligence.ops import isolated_readiness_smoke as smoke

pytestmark = pytest.mark.integration_api

# Values that would be real in an operator's shell. None of them may appear in output.
ISOLATED_BUCKET = "isolated-readiness-bucket-for-tests"
ISOLATED_PREFIX = "isolated-readiness-smoke"
PRODUCTION_BUCKET = "production-artifacts-bucket-for-tests"
PRODUCTION_PREFIX = "customer-intelligence"
IMAGE_REF = "ghcr.io/example/customer-intelligence:0000000000000000000000000000000000000000"
API_KEY = "inbound-api-key-not-a-real-secret"
FIXED_NOW = datetime(2026, 8, 26, 9, 30, 0, tzinfo=timezone.utc)


class FakeClock:
    """A monotonic clock that only moves when the code under test sleeps."""

    def __init__(self):
        self.now = 0.0
        self.slept: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds

    def monotonic(self) -> float:
        return self.now


def _run(config, **kwargs):
    """run_smoke with the clock stubbed, so no test ever waits on wall time."""
    clock = kwargs.pop("clock", None) or FakeClock()
    kwargs.setdefault("now", lambda: FIXED_NOW)
    kwargs.setdefault("sleep", clock.sleep)
    kwargs.setdefault("monotonic", clock.monotonic)
    return smoke.run_smoke(config, **kwargs)


class FakeResponse:
    def __init__(self, status_code: int, payload=None):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        if self._payload is None:
            raise ValueError("no json body")
        return self._payload


def _not_ready_payload(request_id: str = "req-1") -> dict:
    return {
        "data": None,
        "meta": {"request_id": request_id, "as_of_date": None, "data_version": None},
        "error": {"code": "DATA_NOT_READY", "message": "Data is not published yet.", "details": None},
    }


class FakeRunner:
    """Stands in for subprocess.run and records the argument vectors it was handed."""

    def __init__(self, fail_on_start: bool = False):
        self.calls: list[list[str]] = []
        self.fail_on_start = fail_on_start

    def __call__(self, argv, **kwargs):
        self.calls.append(list(argv))
        if self.fail_on_start and argv[:2] == ["docker", "run"]:
            raise RuntimeError("docker refused to start the container")
        return None

    @property
    def cleaned_up(self) -> bool:
        return any(call[:3] == ["docker", "rm", "--force"] for call in self.calls)


def _env_file(tmp_path: Path, key: str | None = API_KEY, name: str = ".env.api") -> Path:
    # A distinct name per variant: _config() rewrites the default file, so a "no key" variant
    # sharing that path would be overwritten before the test ran.
    path = tmp_path / name
    lines = ["# runtime environment", "ARTIFACT_PREFIX=customer-intelligence", ""]
    if key is not None:
        lines.insert(1, f"{smoke.API_KEY_VARIABLE}={key}")
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def _config(tmp_path, **overrides) -> smoke.SmokeConfig:
    kwargs = dict(
        isolated_bucket=ISOLATED_BUCKET,
        isolated_prefix=ISOLATED_PREFIX,
        runtime_env_file=_env_file(tmp_path),
        image_ref=IMAGE_REF,
        confirmed_isolated=True,
        production_bucket=PRODUCTION_BUCKET,
        production_prefix=PRODUCTION_PREFIX,
        receipt_dir=tmp_path / "receipt",
        container_name=smoke.new_container_name(),
    )
    kwargs.update(overrides)
    return smoke.SmokeConfig(**kwargs)


def _all_not_ready(url, headers=None):
    if url.endswith(smoke.HEALTH_ROUTE):
        return FakeResponse(200, {"status": "ok"})
    return FakeResponse(409, _not_ready_payload())


# --- refusing to start ------------------------------------------------------------------


def test_it_refuses_to_start_without_the_explicit_confirmation(tmp_path):
    """The opt-in is the whole safety story: without it, nothing runs."""
    runner = FakeRunner()

    with pytest.raises(smoke.SmokeConfigurationError, match="empty bucket"):
        _run(_config(tmp_path, confirmed_isolated=False), run=runner, get=_all_not_ready)

    assert runner.calls == []


@pytest.mark.parametrize(
    ("label", "overrides", "match"),
    [
        ("the target is the production bucket", {"isolated_bucket": PRODUCTION_BUCKET}, "production artifact bucket"),
        ("the target reuses the production prefix", {"isolated_prefix": PRODUCTION_PREFIX}, "production prefix"),
        ("no bucket was named", {"isolated_bucket": "  "}, "isolated bucket"),
        ("no prefix was named", {"isolated_prefix": ""}, "isolated prefix"),
        ("no image was named", {"image_ref": ""}, "image reference"),
    ],
)
def test_it_refuses_a_target_that_could_be_production(tmp_path, label, overrides, match):
    """Every refusal happens before the first docker call, so a mistake costs nothing."""
    runner = FakeRunner()

    with pytest.raises(smoke.SmokeConfigurationError, match=match):
        _run(_config(tmp_path, **overrides), run=runner, get=_all_not_ready)

    assert runner.calls == []


def test_it_refuses_when_the_runtime_env_file_is_missing(tmp_path):
    runner = FakeRunner()
    config = _config(tmp_path, runtime_env_file=tmp_path / "absent.env")

    with pytest.raises(smoke.SmokeConfigurationError, match="environment file"):
        _run(config, run=runner, get=_all_not_ready)

    assert runner.calls == []


def test_it_refuses_when_the_env_file_has_no_inbound_key(tmp_path):
    runner = FakeRunner()
    config = _config(tmp_path, runtime_env_file=_env_file(tmp_path, key=None, name=".env.no-key"))

    with pytest.raises(smoke.SmokeConfigurationError, match=smoke.API_KEY_VARIABLE):
        _run(config, run=runner, get=_all_not_ready)

    assert runner.calls == []


# --- the command it builds --------------------------------------------------------------


def test_the_container_command_overrides_the_store_and_touches_nothing_else(tmp_path):
    argv = smoke.build_container_argv(_config(tmp_path))
    joined = " ".join(argv)

    assert argv[:2] == ["docker", "run"]
    assert "--detach" in argv
    # The three artifact settings are overridden on the command line so they beat the env
    # file, which on a real host is the production API's own.
    assert f"ARTIFACT_BUCKET={ISOLATED_BUCKET}" in argv
    assert f"ARTIFACT_PREFIX={ISOLATED_PREFIX}" in argv
    assert f"ARTIFACT_CACHE_DIR={smoke.CONTAINER_CACHE_DIR}" in argv
    # No volume at all: no Compose cache is mounted, and nothing outlives the container.
    assert "--volume" not in argv and "-v" not in argv
    # Loopback only, on a port of its own.
    assert f"127.0.0.1:{smoke.DEFAULT_HOST_PORT}:{smoke.CONTAINER_PORT}" in argv
    assert "0.0.0.0:" not in joined
    # The key travels in the env file, never in an argument vector that ps can read.
    assert API_KEY not in joined
    assert "--env-file" in argv


def test_the_api_key_is_read_from_the_env_file_and_nothing_else_is(tmp_path):
    env_file = _env_file(tmp_path)

    assert smoke.read_api_key(env_file) == API_KEY


# --- the passing run --------------------------------------------------------------------


def test_a_run_where_every_route_answers_not_ready_passes_and_writes_a_receipt(tmp_path):
    runner = FakeRunner()
    config = _config(tmp_path)

    outcome = _run(config, run=runner, get=_all_not_ready, now=lambda: FIXED_NOW)

    assert outcome.passed
    assert outcome.health_status == 200
    assert [p.route for p in outcome.probes] == list(smoke.PROBED_ROUTES)
    assert all(p.status == 409 and p.error_code == "DATA_NOT_READY" for p in outcome.probes)
    assert runner.cleaned_up
    assert outcome.receipt_path is not None and outcome.receipt_path.is_file()


def test_the_receipt_says_what_it_is_and_what_it_is_not(tmp_path):
    """A file that only recorded "409, PASS" would later be read as more than it is."""
    config = _config(tmp_path)
    outcome = _run(config, run=FakeRunner(), get=_all_not_ready, now=lambda: FIXED_NOW)
    receipt = json.loads(outcome.receipt_path.read_text(encoding="utf-8"))

    assert receipt["type"] == smoke.RECEIPT_TYPE
    assert receipt["result"] == "PASS"
    assert receipt["generated_at"] == "2026-08-26T09:30:00Z"
    joined = " ".join(receipt["is_not"]).lower()
    assert "team c" in joined
    assert "source-read evidence" in joined


def test_the_receipt_is_byte_identical_for_the_same_observations(tmp_path):
    first = _run(
        _config(tmp_path, receipt_dir=tmp_path / "a"), run=FakeRunner(), get=_all_not_ready
    )
    second = _run(
        _config(tmp_path, receipt_dir=tmp_path / "b"), run=FakeRunner(), get=_all_not_ready
    )

    assert first.receipt_path.read_bytes() == second.receipt_path.read_bytes()


# --- what must never leak ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "secret"),
    [
        ("the inbound api key", API_KEY),
        ("the isolated bucket", ISOLATED_BUCKET),
        ("the isolated prefix", ISOLATED_PREFIX),
        ("the production bucket", PRODUCTION_BUCKET),
    ],
)
def test_neither_the_printed_summary_nor_the_receipt_names_infrastructure(tmp_path, label, secret):
    """Both of these get pasted into tickets. Neither may carry a name or a credential."""
    config = _config(tmp_path)
    outcome = _run(config, run=FakeRunner(), get=_all_not_ready, now=lambda: FIXED_NOW)

    printed = "\n".join(smoke.summary_lines(config, outcome))
    receipt = outcome.receipt_path.read_text(encoding="utf-8")

    assert secret not in printed, label
    assert secret not in receipt, label


def test_the_printed_summary_carries_the_facts_it_is_supposed_to(tmp_path):
    config = _config(tmp_path)
    outcome = _run(config, run=FakeRunner(), get=_all_not_ready, now=lambda: FIXED_NOW)

    printed = "\n".join(smoke.summary_lines(config, outcome))

    assert IMAGE_REF in printed
    assert "409" in printed and "DATA_NOT_READY" in printed
    assert "req-1" in printed
    assert "result: PASS" in printed


# --- the failing runs -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "status", "payload"),
    [
        ("the store is unreachable or denied", 500, {"error": {"code": "INTERNAL_ERROR"}}),
        ("the key never arrived", 401, {"error": {"code": "API_KEY_INVALID"}}),
        ("the route is not there", 404, None),
        ("the bucket was not empty after all", 200, {"data": {"customer_id": 1}, "error": None}),
    ],
)
def test_only_409_data_not_ready_passes(tmp_path, label, status, payload):
    runner = FakeRunner()

    def get(url, headers=None):
        if url.endswith(smoke.HEALTH_ROUTE):
            return FakeResponse(200, {"status": "ok"})
        return FakeResponse(status, payload)

    outcome = _run(_config(tmp_path), run=runner, get=get, now=lambda: FIXED_NOW)

    assert not outcome.passed, label
    assert outcome.failures
    assert outcome.receipt_path is None, "a failing run must not leave a receipt behind"
    assert runner.cleaned_up


def test_the_right_error_code_with_the_wrong_status_is_not_a_pass(tmp_path):
    """Status and code are checked independently, because either one alone can be wrong.

    Contrived on purpose: every other failing case here changes the status and the code
    together, so without this one the status check could be deleted and the suite would stay
    green. What it stands for is real -- a handler that emits the right code under the wrong
    status is a contract break a client would feel.
    """

    def get(url, headers=None):
        if url.endswith(smoke.HEALTH_ROUTE):
            return FakeResponse(200, {"status": "ok"})
        return FakeResponse(500, {"error": {"code": "DATA_NOT_READY"}, "meta": {}})

    outcome = _run(_config(tmp_path), run=FakeRunner(), get=get, now=lambda: FIXED_NOW)

    assert not outcome.passed
    assert any("expected 409" in failure for failure in outcome.failures)
    assert outcome.receipt_path is None


def test_a_409_with_the_wrong_error_code_is_not_a_pass(tmp_path):
    """409 SCORE_NOT_READY is the Sprint 2 code; the v1 contract says DATA_NOT_READY."""

    def get(url, headers=None):
        if url.endswith(smoke.HEALTH_ROUTE):
            return FakeResponse(200, {"status": "ok"})
        return FakeResponse(409, {"error": {"code": "SCORE_NOT_READY"}, "meta": {}})

    outcome = _run(_config(tmp_path), run=FakeRunner(), get=get, now=lambda: FIXED_NOW)

    assert not outcome.passed
    assert outcome.receipt_path is None


# --- cleanup on every path --------------------------------------------------------------


def test_the_container_is_removed_when_a_route_answers_the_wrong_status(tmp_path):
    runner = FakeRunner()
    # One config object: each call generates a fresh container name, so the expected cleanup
    # argv has to come from the same config the run actually used.
    config = _config(tmp_path)

    def get(url, headers=None):
        if url.endswith(smoke.HEALTH_ROUTE):
            return FakeResponse(200, {"status": "ok"})
        return FakeResponse(500, {"error": {"code": "INTERNAL_ERROR"}})

    _run(config, run=runner, get=get, now=lambda: FIXED_NOW)

    assert runner.calls[-1] == smoke.build_cleanup_argv(config)
    assert config.container_name.startswith(f"{smoke.CONTAINER_NAME_PREFIX}-")


def test_the_container_is_removed_when_it_never_becomes_healthy(tmp_path):
    """A container that never answers must not be left running on the host."""
    runner = FakeRunner()

    def get(url, headers=None):
        raise ConnectionError("connection refused")

    with pytest.raises(smoke.SmokeFailed, match="did not become healthy"):
        _run(_config(tmp_path), run=runner, get=get)

    assert runner.cleaned_up


def test_a_route_that_stops_answering_is_reported_safely_and_cleaned_up(tmp_path):
    """Health came up, then a route probe failed: no raw exception, no container left behind.

    Only /health had its connection errors absorbed by the wait loop. A reset on one of the
    three routes reached the caller raw, and a raw connection error's text names the host,
    the port and the HTTP client -- printed as a traceback by a tool that promises the
    opposite.
    """
    runner = FakeRunner()

    def get(url, headers=None):
        if url.endswith(smoke.HEALTH_ROUTE):
            return FakeResponse(200, {"status": "ok"})
        raise ConnectionError("connection reset by peer 127.0.0.1:18000 (httpx)")

    with pytest.raises(smoke.SmokeFailed) as raised:
        _run(_config(tmp_path), run=runner, get=get)

    message = str(raised.value)
    for leak in ("127.0.0.1", "18000", "httpx", "reset by peer"):
        assert leak not in message, leak
    assert raised.value.__cause__ is None
    assert runner.cleaned_up


def test_the_cli_reports_a_lost_route_as_a_failure_rather_than_a_traceback(tmp_path, monkeypatch):
    """main() has to own that path too, or the operator sees a stack trace instead of FAIL."""
    printed: list[str] = []

    def fake_run_smoke(config, **kwargs):
        raise smoke.SmokeFailed("a route stopped answering after the container reported healthy")

    monkeypatch.setattr(smoke, "run_smoke", fake_run_smoke)

    exit_code = smoke.main(
        _cli_args(tmp_path) + ["--confirm-isolated-store"], printer=printed.append
    )

    assert exit_code == 1
    assert any("result: FAIL" in line for line in printed)
    printed_text = " ".join(printed)
    for leak in (API_KEY, ISOLATED_BUCKET, ISOLATED_PREFIX, "127.0.0.1", "httpx"):
        assert leak not in printed_text, leak


@pytest.mark.parametrize(
    ("label", "overrides"),
    [
        ("a zero poll interval would spin", {"ready_poll_seconds": 0.0}),
        ("a negative poll interval fails inside sleep", {"ready_poll_seconds": -1.0}),
        ("a zero timeout can never succeed", {"ready_timeout_seconds": 0.0}),
        ("a negative timeout can never succeed", {"ready_timeout_seconds": -5.0}),
        ("polling slower than the timeout never polls", {"ready_poll_seconds": 90.0}),
        # argparse builds these with float(), and float() accepts "nan" and "inf". Every
        # ordinary comparison against NaN is False, so a NaN timeout slips past `<= 0` and
        # then yields a deadline the wait loop can never reach: it polls forever.
        ("a NaN timeout never expires", {"ready_timeout_seconds": float("nan")}),
        ("a NaN poll interval slips past every comparison", {"ready_poll_seconds": float("nan")}),
        ("an infinite timeout waits forever", {"ready_timeout_seconds": float("inf")}),
        ("an infinite poll interval never polls", {"ready_poll_seconds": float("inf")}),
        ("a negative infinite timeout is not a duration", {"ready_timeout_seconds": float("-inf")}),
        ("a negative infinite poll is not a duration", {"ready_poll_seconds": float("-inf")}),
    ],
)
def test_an_unusable_wait_setting_is_refused_before_docker_runs(tmp_path, label, overrides):
    runner = FakeRunner()

    with pytest.raises(smoke.SmokeConfigurationError):
        _run(_config(tmp_path, **overrides), run=runner, get=_all_not_ready)

    assert runner.calls == []


# --- waiting for a detached container to come up ----------------------------------------


def test_it_waits_for_a_container_that_is_still_starting(tmp_path):
    """`docker run --detach` returns before uvicorn binds; the first probes may be refused."""
    clock = FakeClock()
    attempts = {"health": 0}

    def get(url, headers=None):
        if url.endswith(smoke.HEALTH_ROUTE):
            attempts["health"] += 1
            if attempts["health"] == 1:
                raise ConnectionError("connection refused")
            if attempts["health"] == 2:
                return FakeResponse(503, {"status": "starting"})
            return FakeResponse(200, {"status": "ok"})
        return FakeResponse(409, _not_ready_payload())

    outcome = _run(_config(tmp_path), run=FakeRunner(), get=get, clock=clock)

    assert outcome.passed
    assert attempts["health"] == 3
    assert clock.slept == [smoke.DEFAULT_READY_POLL_SECONDS] * 2


def test_it_gives_up_after_the_timeout_instead_of_waiting_forever(tmp_path):
    clock = FakeClock()
    config = _config(tmp_path, ready_timeout_seconds=5.0, ready_poll_seconds=1.0)

    def get(url, headers=None):
        raise ConnectionError("connection refused")

    with pytest.raises(smoke.SmokeFailed, match="within 5s"):
        _run(config, run=FakeRunner(), get=get, clock=clock)

    # Bounded: it stopped at the deadline rather than polling on.
    assert sum(clock.slept) <= 5.0


def test_the_timeout_message_says_nothing_about_the_host_or_the_client(tmp_path):
    """This message is printed and pasted; a connection error's own text names host and port."""
    def get(url, headers=None):
        raise ConnectionError("connection refused to 127.0.0.1:18000 by httpx")

    with pytest.raises(smoke.SmokeFailed) as raised:
        _run(_config(tmp_path, ready_timeout_seconds=2.0), run=FakeRunner(), get=get)

    message = str(raised.value)
    assert "no answer yet" in message
    for leak in ("127.0.0.1", "18000", "httpx", "refused"):
        assert leak not in message, leak


def test_a_container_that_answers_the_wrong_health_status_times_out(tmp_path):
    def get(url, headers=None):
        if url.endswith(smoke.HEALTH_ROUTE):
            return FakeResponse(503, {"status": "down"})
        return FakeResponse(409, _not_ready_payload())

    with pytest.raises(smoke.SmokeFailed, match="status 503"):
        _run(_config(tmp_path, ready_timeout_seconds=3.0), run=FakeRunner(), get=get)


# --- the command line and the wrapper ---------------------------------------------------


def _cli_args(tmp_path, **overrides) -> list[str]:
    args = {
        "--isolated-bucket": ISOLATED_BUCKET,
        "--isolated-prefix": ISOLATED_PREFIX,
        "--runtime-env-file": str(_env_file(tmp_path)),
        "--image-ref": IMAGE_REF,
        "--production-bucket": PRODUCTION_BUCKET,
        "--production-prefix": PRODUCTION_PREFIX,
    }
    args.update(overrides)
    return [part for pair in args.items() for part in pair if part is not None]


@pytest.mark.parametrize(
    ("label", "omitted"),
    [
        ("no production bucket to compare against", "--production-bucket"),
        ("no production prefix to compare against", "--production-prefix"),
    ],
)
def test_the_cli_will_not_run_without_the_production_identifiers(tmp_path, label, omitted):
    """Optional would mean skippable, and skipping them disables the only production guard.

    Refused by the argument parser, so it happens before any configuration is read and long
    before Docker is invoked.
    """
    argv = [part for part in _cli_args(tmp_path) if part not in {omitted, {
        "--production-bucket": PRODUCTION_BUCKET,
        "--production-prefix": PRODUCTION_PREFIX,
    }[omitted]}]

    with pytest.raises(SystemExit) as raised:
        smoke.main(argv, printer=lambda _line: None)

    assert raised.value.code == 2


def test_the_cli_refuses_without_the_confirmation_and_prints_no_secret(tmp_path):
    printed: list[str] = []

    exit_code = smoke.main(_cli_args(tmp_path), printer=printed.append)

    assert exit_code == 2
    assert any("refused" in line for line in printed)
    assert all(API_KEY not in line for line in printed)


def test_the_config_layer_also_refuses_blank_production_identifiers(tmp_path):
    """The parser cannot catch an empty string, so validate_config checks the value too."""
    runner = FakeRunner()

    with pytest.raises(smoke.SmokeConfigurationError, match="production bucket and prefix"):
        _run(_config(tmp_path, production_bucket="   "), run=runner, get=_all_not_ready)

    assert runner.calls == []


def test_the_wrapper_script_removes_only_the_container_it_created():
    """The module cleans up in a finally; the wrapper covers the interpreter being killed."""
    script = (
        Path(__file__).resolve().parents[2] / "scripts" / "isolated-readiness-smoke.sh"
    ).read_text(encoding="utf-8")

    assert "trap cleanup EXIT INT TERM" in script
    assert "docker rm --force" in script
    assert "set -euo pipefail" in script
    # The name is generated per invocation and exported, so the trap and the module clean up
    # the same container -- and neither can remove one this run did not start.
    assert f'export {smoke.CONTAINER_NAME_VARIABLE}' in script
    assert "$(date +%s)-$$" in script
    # No override: an operator-supplied name would desynchronise the two cleanups.
    assert "--container-name" not in script
    # Docker on the EC2 host needs sudo. Plain sudo: the name is generated inside the already
    # elevated script, so -E would only carry the operator's whole environment -- AWS and SSO
    # credentials included -- into root for nothing.
    assert "usage: sudo scripts/isolated-readiness-smoke.sh" in script
    assert "sudo -E scripts/" not in script
    # The wrapper must not create or delete anything in AWS.
    for forbidden in ("aws s3", "aws iam", "s3api", "delete-object", "put-bucket-policy"):
        assert forbidden not in script, forbidden


def test_the_container_name_is_unique_per_run_and_carries_the_shared_prefix():
    first, second = smoke.new_container_name(), smoke.new_container_name()

    assert first != second
    assert first.startswith(f"{smoke.CONTAINER_NAME_PREFIX}-")


def test_a_name_this_run_did_not_generate_is_refused(tmp_path):
    """Cleanup force-removes by name, so the name has to be one this run owns."""
    runner = FakeRunner()

    with pytest.raises(smoke.SmokeConfigurationError, match="container name"):
        _run(_config(tmp_path, container_name="some-other-teams-container"), run=runner,
             get=_all_not_ready)

    assert runner.calls == []


def test_the_cli_takes_the_container_name_from_the_wrapper_when_it_sets_one(tmp_path, monkeypatch):
    """One generator, so the shell trap and the module name the same container."""
    wrapper_name = smoke.new_container_name()
    monkeypatch.setenv(smoke.CONTAINER_NAME_VARIABLE, wrapper_name)
    captured = {}

    def fake_run_smoke(config, **kwargs):
        captured["name"] = config.container_name
        raise smoke.SmokeFailed("stop here")

    monkeypatch.setattr(smoke, "run_smoke", fake_run_smoke)
    smoke.main(_cli_args(tmp_path) + ["--confirm-isolated-store"], printer=lambda _line: None)

    assert captured["name"] == wrapper_name


# --- a failed start ---------------------------------------------------------------------


def test_a_container_that_cannot_start_fails_without_leaking_the_argument_vector(tmp_path):
    """CalledProcessError renders the whole command, and that command names the bucket."""
    class _RefusingRunner(FakeRunner):
        def __call__(self, argv, **kwargs):
            self.calls.append(list(argv))
            if argv[:2] == ["docker", "run"]:
                raise RuntimeError(f"failed to run: {' '.join(argv)}")
            return None

    runner = _RefusingRunner()

    with pytest.raises(smoke.SmokeFailed) as raised:
        _run(_config(tmp_path), run=runner, get=_all_not_ready)

    message = str(raised.value)
    for leak in (ISOLATED_BUCKET, ISOLATED_PREFIX, "docker run", "--env"):
        assert leak not in message, leak
    assert raised.value.__cause__ is None
    # Nothing started, so nothing is removed: a container of this name would be someone else's.
    assert not runner.cleaned_up


# --- receipts are not overwritten -------------------------------------------------------


def test_a_second_passing_run_cannot_replace_the_first_receipt(tmp_path):
    """Evidence is append-safe: a later run must not silently take the earlier one's place."""
    receipt_dir = tmp_path / "evidence"
    first = _run(_config(tmp_path, receipt_dir=receipt_dir), run=FakeRunner(), get=_all_not_ready)
    original = first.receipt_path.read_bytes()

    with pytest.raises(smoke.SmokeConfigurationError, match="already exists"):
        _run(_config(tmp_path, receipt_dir=receipt_dir), run=FakeRunner(), get=_all_not_ready)

    assert first.receipt_path.read_bytes() == original
