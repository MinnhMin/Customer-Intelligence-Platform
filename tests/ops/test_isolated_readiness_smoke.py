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
    lines = [
        "# runtime environment",
        f"{smoke.PRODUCTION_BUCKET_VARIABLE}={PRODUCTION_BUCKET}",
        f"{smoke.PRODUCTION_PREFIX_VARIABLE}={PRODUCTION_PREFIX}",
        "",
    ]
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
        ("no image was recorded", {"image_ref": ""}, smoke.IMAGE_REF_VARIABLE),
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
    }
    args.update(overrides)
    return [part for pair in args.items() for part in pair if part is not None]


@pytest.mark.parametrize("variable", ["ARTIFACT_BUCKET", "ARTIFACT_PREFIX"])
def test_the_cli_refuses_when_the_env_file_does_not_name_the_production_store(tmp_path, variable):
    """The production values are read from the deployment, so a file that omits them stops it.

    They used to be flags, which meant they could be left out -- and leaving them out is what
    someone in a hurry does. Reading them from the runtime env file means the comparison runs
    against what the deployment is actually configured with, and cannot be skipped.
    """
    printed: list[str] = []
    env_file = tmp_path / ".env.partial"
    lines = [f"{smoke.API_KEY_VARIABLE}={API_KEY}"]
    for name, value in (("ARTIFACT_BUCKET", PRODUCTION_BUCKET), ("ARTIFACT_PREFIX", PRODUCTION_PREFIX)):
        if name != variable:
            lines.append(f"{name}={value}")
    env_file.write_text("\n".join(lines), encoding="utf-8")

    exit_code = smoke.main(
        [
            "--isolated-bucket", ISOLATED_BUCKET,
            "--isolated-prefix", ISOLATED_PREFIX,
            "--runtime-env-file", str(env_file),
            "--confirm-isolated-store",
        ],
        printer=printed.append,
    )

    assert exit_code == 2
    assert any("nothing to check the isolated target against" in line for line in printed)


def test_the_cli_offers_no_flag_for_the_values_read_from_the_deployment(tmp_path):
    """Each of these is a measurement, not an input; a flag would make it a claim."""
    options = set(smoke.build_parser()._option_string_actions)

    for flag in ("--image-ref", "--production-bucket", "--production-prefix"):
        assert flag not in options, flag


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


def _wrapper_script() -> str:
    return (
        Path(__file__).resolve().parents[2] / "scripts" / "isolated-readiness-smoke.sh"
    ).read_text(encoding="utf-8")


def test_the_host_wrapper_needs_no_python_on_the_host():
    """The EC2 host runs containers and nothing else.

    The orchestration used to be invoked as `python -m ...` on the host, which fails there
    with "python: command not found" -- correctly, because that host is not meant to carry a
    language runtime. Everything the wrapper does now goes through docker.
    """
    script = _wrapper_script()

    # A command starts a statement; a continuation line is part of the command above it. The
    # only `python` here is the one handed to `docker run`, on a continuation line.
    previous = ""
    host_commands = []
    for raw in script.splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and not previous.endswith("\\"):
            host_commands.append(line)
        previous = line

    assert not any(command.startswith("python") for command in host_commands)
    assert not any("pip install" in command for command in host_commands)
    assert "docker run --rm" in script
    # The python that does run is the one inside the runner image, on the docker command line.
    assert "python -m customer_intelligence.ops.isolated_readiness_smoke" in script


def test_the_runner_is_ephemeral_and_uniquely_named():
    """It exists for one smoke run. Nothing it does may outlive that."""
    script = _wrapper_script()

    assert "docker run --rm" in script
    assert 'RUNNER_NAME="customer-intelligence-isolated-readiness-runner-$(date +%s)-$$"' in script
    assert 'docker rm --force "${RUNNER_NAME}"' in script
    assert "trap cleanup EXIT INT TERM" in script


def test_the_runner_mounts_the_docker_socket_and_says_what_that_means():
    """Mounting the socket is root on the host, so the reason has to be written down."""
    script = _wrapper_script()

    assert "--volume /var/run/docker.sock:/var/run/docker.sock" in script
    assert "equivalent to giving it root on this" in script
    # Only into the short-lived runner: the serving stack never gets it.
    socket_lines = [line for line in script.splitlines() if "/var/run/docker.sock" in line]
    assert len(socket_lines) == 2, socket_lines  # the explanation, and one mount
    assert sum(1 for line in socket_lines if line.strip().startswith("--volume")) == 1
    compose = (
        Path(__file__).resolve().parents[2] / "docker-compose.production.yml"
    ).read_text(encoding="utf-8")
    assert "docker.sock" not in compose


def test_the_runner_gets_host_networking_because_the_target_binds_loopback():
    script = _wrapper_script()

    # An argument line, not the sentence in the header that explains it: a substring check
    # would stay green with the flag deleted and only the comment left behind.
    argument_lines = [
        line.strip()
        for line in script.splitlines()
        if line.strip().startswith("--network")
    ]
    assert argument_lines == ["--network host \\"], argument_lines
    assert "127.0.0.1:18000" in script


def test_the_env_file_is_mounted_read_only_at_a_fixed_path():
    """The key reaches the runner as a file, never as an argument."""
    script = _wrapper_script()

    assert 'RUNNER_ENV_FILE="/run/smoke/env.api"' in script
    assert '--volume "${RUNTIME_ENV_FILE}:${RUNNER_ENV_FILE}:ro"' in script
    # No credential on any command line, and no whole-repo mount.
    assert "--env CUSTOMER_INTELLIGENCE_API_KEY" not in script
    assert "--volume /opt/customer-intelligence:" not in script


def test_the_receipt_directory_is_the_only_writable_data_mount():
    """The only writable *data* mount. The Docker socket is read-write too, by necessity."""
    script = _wrapper_script()

    writable = [
        line.strip()
        for line in script.splitlines()
        if line.strip().startswith("--volume") and not line.strip().endswith(":ro\\")
    ]
    assert any("${HOST_RECEIPT_DIR}:${RUNNER_RECEIPT_DIR}" in line for line in writable)
    assert 'if ! mkdir "${HOST_RECEIPT_DIR}" 2>/dev/null; then' in script
    assert "mkdir -p" not in script


def test_the_host_receipt_directory_is_made_absolute_before_it_is_used():
    """Not a correctness fix -- Engine 23+ accepts relative host paths -- but a legibility one.

    The same string reaches a bind mount, an exclusive mkdir and the line the script prints.
    A path that means different things depending on the caller's working directory is what
    nobody can audit afterwards, so it is resolved once, before any of those uses.
    """
    script = _wrapper_script()
    lines = [line.strip() for line in script.splitlines()]

    absolutise = next(i for i, line in enumerate(lines) if line.startswith('case "${HOST_RECEIPT_DIR}"'))
    assert '*) HOST_RECEIPT_DIR="$(pwd)/${HOST_RECEIPT_DIR}" ;;' in lines

    # Before both uses: the exclusive create, and the bind mount.
    created = next(i for i, line in enumerate(lines) if line.startswith('if ! mkdir "${HOST_RECEIPT_DIR}"'))
    mounted = next(i for i, line in enumerate(lines) if line.startswith('--volume "${HOST_RECEIPT_DIR}'))
    assert absolutise < created < mounted


def test_the_wrapper_reads_the_image_from_the_running_api_container():
    script = _wrapper_script()

    assert "docker inspect --format '{{.Config.Image}}'" in script
    assert '--env "SMOKE_IMAGE_REF=${IMAGE_REF}"' in script


@pytest.mark.parametrize(
    "flag",
    ["--image-ref", "--production-bucket", "--production-prefix", "--receipt-dir", "--runtime-env-file"],
)
def test_the_wrapper_refuses_the_inputs_it_determines_itself(flag):
    script = _wrapper_script()

    assert flag in script
    assert "refused: $1 is determined by this script and cannot be passed in" in script


def test_the_wrapper_removes_both_containers_on_every_exit_path():
    script = _wrapper_script()

    assert 'docker rm --force "${SMOKE_CONTAINER_NAME}"' in script
    assert 'docker rm --force "${RUNNER_NAME}"' in script
    assert "trap cleanup EXIT INT TERM" in script
    # The host receipt directory is only removed while still empty.
    assert 'rmdir "${HOST_RECEIPT_DIR}"' in script
    assert 'rm -rf "${HOST_RECEIPT_DIR}"' not in script


def test_the_wrapper_creates_no_aws_resources():
    script = _wrapper_script()

    for forbidden in ("aws s3", "aws iam", "s3api", "delete-object", "put-bucket-policy"):
        assert forbidden not in script, forbidden


def test_the_ops_image_is_built_from_the_app_image_and_installs_only_the_docker_cli():
    """One commit's code orchestrating itself, plus the client it uses -- and no daemon.

    The runner talks to the host's Engine through the mounted socket, so it needs the CLI
    and nothing more. Installing a package that also carries daemon binaries would put code
    in the image that has no reason to be there.
    """
    dockerfile = (
        Path(__file__).resolve().parents[2] / "Dockerfile.ops"
    ).read_text(encoding="utf-8")

    assert "ARG BASE_IMAGE" in dockerfile
    assert "FROM ${BASE_IMAGE}" in dockerfile
    installed = [
        line.strip()
        for line in dockerfile.splitlines()
        if "apt-get install" in line and not line.strip().startswith("#")
    ]
    assert len(installed) == 1, installed
    assert installed[0].endswith("docker-cli \\"), installed[0]
    # No default command: the image cannot be started usefully by accident.
    assert "CMD [" not in dockerfile


def test_the_ops_image_asserts_the_cli_is_present_at_build_time():
    """A missing CLI must fail the build, not the smoke run.

    Without this, a base-image change or a package rename would produce an image that looks
    fine and only falls over on EC2, partway through a run that has already started a
    container.
    """
    dockerfile = (
        Path(__file__).resolve().parents[2] / "Dockerfile.ops"
    ).read_text(encoding="utf-8")
    build_steps = [
        line.strip()
        for line in dockerfile.splitlines()
        if not line.strip().startswith("#")
    ]

    assert any(step.startswith("&& command -v docker") for step in build_steps)
    assert any(step.startswith("&& docker --version") for step in build_steps)


def test_the_ops_runner_runs_as_root_because_of_what_it_has_to_read():
    """Dropping to the app user would leave the runner unable to do its job at all.

    On the EC2 host the runtime env file is root-only and the Docker socket is root:docker
    mode 660. An unprivileged process reads neither. This is not extra privilege: mounting
    the socket already grants root-equivalent control of the host, and the control that
    matters is that only this short-lived runner ever gets that mount.
    """
    dockerfile = (
        Path(__file__).resolve().parents[2] / "Dockerfile.ops"
    ).read_text(encoding="utf-8")

    user_lines = [
        line.strip()
        for line in dockerfile.splitlines()
        if line.strip().startswith("USER ")
    ]
    # The effective user is whatever the last USER says, so check that rather than the
    # presence of any particular line.
    assert user_lines, "the image must state its user rather than inherit one silently"
    assert user_lines[-1] == "USER root"
    assert "root-only" in dockerfile and "660" in dockerfile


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
