"""Dashboard view switching, checked in a real browser against a real Streamlit server.

What this locks is a contract: at any moment the main content region holds exactly one
screen, and switching screens replaces that region instead of adding to it. It drives a
Streamlit server on loopback, a real Chromium, real clicks on the sidebar, and asserts on
the text of the main content region.

Where this test does and does not discriminate, measured rather than assumed:

- On a local checkout it passes against BOTH builds. Re-measured on 2026-08-27 with the
  settle-waits in place: the pre-fix `main()` from 059e38a, with its three early returns
  and no content slot, still passes every assertion here. Locally this separates nothing,
  and a green local run is not evidence that the production symptom is fixed.
- The symptom was observed on the deployment image and reproduced in CI. That is where
  these assertions have teeth, so a failure there is the signal worth acting on, and a CI
  run is what has to be green before the fix is called proven.

Read a local green as "the contract still holds", never as "the reported bug is fixed".

Why a browser test rather than another AppTest: `streamlit.testing.v1.AppTest` reports the
elements a rerun *produced*, not what the frontend leaves mounted in the page. A rendered
DOM is the only layer at which the reported symptom could be observed at all.

Everything here is local and synthetic. The server binds 127.0.0.1 on a free port, the
artifacts are built on tmp_path with generated ids and display names, and no production
hostname, credential or customer record is involved.

Requires Playwright and its Chromium build:

    pip install -e ".[dev]"
    python -m playwright install --with-deps chromium
"""

import json
import socket
import subprocess
import sys
import time
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

# Real browser against a real server: slower than the rest of the suite and deliberately
# separate from it.
pytestmark = [pytest.mark.integration_api, pytest.mark.e2e]

ROOT = Path(__file__).resolve().parents[2]
APP_PATH = ROOT / "src" / "customer_intelligence" / "dashboard" / "app.py"
RULES_PATH = ROOT / "docs" / "sprint3" / "vuong020304" / "recommendation_rules_v1.yaml"

SOURCE_RUN_ID = "e2e-view-source"
SCORE_RUN_ID = "e2e-view-score"
RULE_VERSION = "s2-segmentation-draft-v1"
FORMULA_VERSION = "sprint2-score-rfm-v1"
AS_OF = date(2026, 7, 23)
AS_OF_DATE = AS_OF.isoformat()
LAST_BOOKING_DATE = date(2026, 7, 22)
DATA_VERSION = "sprint1"

# Above the VIP page size, so the VIP list renders its pagination controls -- part of what
# the report described as remaining visible after a view switch.
VIP_COUNT = 25

# The three sidebar labels, and the headings each screen puts in the main region.
VIEW_OVERVIEW = "Tổng quan"
VIEW_RECOMMENDATION = "Kết quả gợi ý"
VIEW_CUSTOMER = "Chi tiết khách hàng"

VIP_HEADING = "Danh sách khách VIP"
TOP_CUSTOMERS_HEADING = "Khách hàng theo tổng doanh thu"
RULE_GROUP_HEADING = "Theo nhóm khách hàng và quy tắc"
OVERVIEW_PAGINATION = "Hiển thị"

SERVER_START_TIMEOUT = 90.0
RENDER_TIMEOUT = 30.0
LOG_TAIL_LINES = 40


def _write_json(path: Path, rows: list[dict]) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(rows, ensure_ascii=False, indent=2).encode("utf-8")
    path.write_bytes(payload)
    return payload


def _build_workspace(root: Path) -> dict:
    """A published Sprint 1 -> Sprint 3 snapshot with enough VIPs to paginate.

    The shared reconciliation fixture publishes five VIPs and the controls only appear
    above twenty, so the Sprint 1 and 2 artifacts are written here. Sprint 3 is produced by
    the real runner on top of them, so the Recommendation screen renders from a dataset the
    pipeline actually generated rather than from hand-written rows.
    """
    from customer_intelligence.pipelines.sprint2 import (
        run_sprint2_prevalidation,
        run_sprint2_score_dataset,
        run_sprint2_scoring,
        run_sprint2_segmentation,
    )
    from customer_intelligence.pipelines.sprint3 import run_sprint3_recommendations

    output_dir = root / "output"
    report_dir = root / "reports"
    customer_ids = list(range(1, VIP_COUNT + 1))

    # Sprint 1 output, written directly: this test needs a specific *shape* of snapshot
    # (enough top-segment customers to fill more than one VIP page), which the shared
    # reconciliation fixture's fixed 100-customer distribution does not produce.
    _write_json(
        output_dir / SOURCE_RUN_ID / "customer_dataset.json",
        [
            {
                "customer_id": cid,
                "name": f"Demo Customer {cid:03d}",
                "gender": None,
                "nationality": None,
                "created_at": "2026-01-05T00:00:00+00:00",
                "updated_at": "2026-07-20T00:00:00+00:00",
            }
            for cid in customer_ids
        ],
    )
    # High recency, frequency and revenue, so the real segmentation rules put every one of
    # them in the top segment. The segments are computed by the pipeline, not asserted into
    # the fixture -- these tests would rather fail than describe a snapshot nobody could
    # produce.
    #
    # The derived fields have to agree with each other or pre-validation quarantines the
    # row and the Score Dataset comes out empty: avg_spending is revenue over bookings, and
    # days_since_last_booking is the gap between last_booking_date and as_of_date.
    feature_rows = []
    for cid in customer_ids:
        booking_count = 30 + cid
        total_revenue = Decimal(50000 + cid * 100)
        feature_rows.append(
            {
                "customer_id": cid,
                "booking_count": booking_count,
                "total_revenue": f"{total_revenue:.2f}",
                "avg_spending": f"{(total_revenue / booking_count).quantize(Decimal('0.01'), ROUND_HALF_UP)}",
                "first_booking_date": "2025-01-10",
                "last_booking_date": LAST_BOOKING_DATE.isoformat(),
                "days_since_last_booking": (AS_OF - LAST_BOOKING_DATE).days,
                "favorite_hotel_id": 10,
                "favorite_location": "Da Nang",
                "as_of_date": AS_OF_DATE,
                "data_version": DATA_VERSION,
            }
        )
    _write_json(output_dir / SOURCE_RUN_ID / "customer_feature_dataset.json", feature_rows)

    # Sprint 1's Data Quality Report, which pre-validation reads to carry forward Sprint 1's
    # own duplicate-booking findings. This snapshot has none, so the summary is empty --
    # written rather than omitted, because pre-validation reads the file unconditionally.
    _write_json(
        report_dir / SOURCE_RUN_ID / "data_quality_report.json",
        [{"run_id": SOURCE_RUN_ID, "status": "COMPLETE", "issue_summary": {}}],
    )

    # Sprint 2 and Sprint 3 are run by their own pipeline code, so the lineage chain the
    # dashboard validates -- prevalidation -> scoring -> segmentation -> score dataset ->
    # recommendation -- is real rather than hand-written.
    prevalidation = run_sprint2_prevalidation(SOURCE_RUN_ID, output_dir, report_dir)
    scoring = run_sprint2_scoring(
        SOURCE_RUN_ID, prevalidation["run_id"], output_dir, report_dir
    )
    segmentation = run_sprint2_segmentation(
        SOURCE_RUN_ID, prevalidation["run_id"], output_dir, report_dir
    )
    score = run_sprint2_score_dataset(
        SOURCE_RUN_ID,
        prevalidation["run_id"],
        scoring["run_id"],
        segmentation["run_id"],
        output_dir,
        report_dir,
    )
    recommendation = run_sprint3_recommendations(
        SOURCE_RUN_ID, score["run_id"], RULES_PATH, output_dir, report_dir
    )
    return {
        "output_dir": output_dir,
        "report_dir": report_dir,
        "score_run_id": score["run_id"],
        "recommendation_run_id": recommendation["run_id"],
    }


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _log_tail(log_path: Path, lines: int = LOG_TAIL_LINES) -> str:
    """The end of the server log, for an error message that has to travel to a CI page.

    A start-up failure is otherwise reported as an exit code alone, which says nothing about
    a missing artifact, a port already taken or a traceback in the app.
    """
    try:
        text = log_path.read_bytes().decode("utf-8", errors="replace")
    except OSError as exc:  # pragma: no cover - only if the log itself is unreadable
        return f"\n[server log unavailable: {exc}]"
    if not text.strip():
        return "\n[server log empty]"
    tail = text.splitlines()[-lines:]
    body = "\n".join(tail)
    return f"\n[last {len(tail)} lines of the Streamlit server log]\n{body}"


def _wait_for_server(port: int, process: subprocess.Popen, log_path: Path) -> None:
    deadline = time.monotonic() + SERVER_START_TIMEOUT
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(
                f"the Streamlit server exited during start-up with code "
                f"{process.returncode}{_log_tail(log_path)}"
            )
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return
        except OSError:
            time.sleep(0.5)
    raise RuntimeError(
        f"the Streamlit server did not accept connections within "
        f"{SERVER_START_TIMEOUT:.0f}s{_log_tail(log_path)}"
    )


@pytest.fixture(scope="module")
def dashboard_server(tmp_path_factory):
    """A Streamlit server on loopback, serving synthetic artifacts, stopped on the way out."""
    root = tmp_path_factory.mktemp("e2e-dashboard")
    workspace = _build_workspace(root)
    port = _free_port()
    # A file rather than a PIPE nobody drains: the output has to outlive a failed start-up
    # so the error can carry it, and a PIPE that fills would block the server instead.
    log_path = root / "streamlit-server.log"

    environment = {
        **_clean_environment(),
        "OUTPUT_DIR": str(workspace["output_dir"]),
        "REPORT_DIR": str(workspace["report_dir"]),
        "SOURCE_RUN_ID": SOURCE_RUN_ID,
        "SCORE_DATASET_RUN_ID": workspace["score_run_id"],
        "RECOMMENDATION_DATASET_RUN_ID": workspace["recommendation_run_id"],
    }
    log_file = log_path.open("wb")
    process = subprocess.Popen(
        [
            sys.executable, "-m", "streamlit", "run", str(APP_PATH),
            "--server.address", "127.0.0.1",
            "--server.port", str(port),
            "--server.headless", "true",
            "--browser.gatherUsageStats", "false",
        ],
        cwd=str(ROOT), env=environment,
        stdout=log_file, stderr=subprocess.STDOUT,
    )
    try:
        _wait_for_server(port, process, log_path)
        yield f"http://127.0.0.1:{port}"
    finally:
        # Terminate, then insist. A leaked server holds its port and would make the next
        # run of this file fail for a reason that has nothing to do with the dashboard.
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=15)
        log_file.close()


def _clean_environment() -> dict:
    """The parent environment minus anything that would point the app somewhere else."""
    import os

    blocked = {
        "ARTIFACT_BUCKET", "ARTIFACT_PREFIX", "ARTIFACT_ENDPOINT_URL",
        "RECOMMENDATION_DATASET_RUN_ID", "SOURCE_RUN_ID", "SCORE_DATASET_RUN_ID",
        "OUTPUT_DIR", "REPORT_DIR",
    }
    return {key: value for key, value in os.environ.items() if key not in blocked}


@pytest.fixture(scope="module")
def page(dashboard_server):
    """A real Chromium on the running dashboard."""
    try:
        from playwright import sync_api as playwright
    except ImportError as exc:  # pragma: no cover - environment problem, not a code path
        # Deliberately a failure rather than a skip. Playwright is a declared dev
        # dependency and CI installs the browser; an environment without it cannot see
        # rendering regressions at all, and a green skip would hide that.
        raise AssertionError(
            "Playwright is missing. This test is not optional: run "
            '`pip install -e ".[dev]"` then '
            "`python -m playwright install --with-deps chromium`."
        ) from exc
    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True)
        try:
            browser_page = browser.new_page()
            browser_page.set_default_timeout(RENDER_TIMEOUT * 1000)
            browser_page.goto(dashboard_server)
            _wait_for_text(browser_page, VIP_HEADING)
            yield browser_page
        finally:
            browser.close()


def _main_text(page) -> str:
    """The text of the main content region only.

    Scoped deliberately: the sidebar carries all three view labels on every screen, so a
    whole-page search for "Kết quả gợi ý" matches its own navigation button and can never
    tell one screen from another.
    """
    return page.locator('[data-testid="stMain"]').inner_text()


def _wait_for_text(page, needle: str) -> None:
    deadline = time.monotonic() + RENDER_TIMEOUT
    while time.monotonic() < deadline:
        if needle in _main_text(page):
            return
        page.wait_for_timeout(200)
    raise AssertionError(f"{needle!r} did not appear in the main region within "
                         f"{RENDER_TIMEOUT:.0f}s")


def _open_view(
    page, label: str, expect_text: str, absent_texts: tuple[str, ...]
) -> str:
    """Click a view and wait until its rerun has both appeared and finished clearing.

    Streamlit streams a rerun as several frontend deltas. The new heading can arrive before
    the old view's tail has been removed, especially on a slower CI runner. Waiting only for
    the heading would turn that in-flight state into a false failure; waiting for both sides
    of the contract still fails if old content remains mounted after the rerun settles.
    """
    page.get_by_test_id("stSidebar").get_by_role("button", name=label, exact=True).click()
    deadline = time.monotonic() + RENDER_TIMEOUT
    while time.monotonic() < deadline:
        text = _main_text(page)
        if expect_text in text and all(needle not in text for needle in absent_texts):
            return text
        page.wait_for_timeout(200)
    remaining = [needle for needle in absent_texts if needle in _main_text(page)]
    raise AssertionError(
        f"{label!r} did not settle within {RENDER_TIMEOUT:.0f}s: expected "
        f"{expect_text!r}; stale text={remaining!r}"
    )


def test_switching_views_replaces_the_main_region_instead_of_stacking_it(page):
    """The whole user journey, in one test, because the contract is about what *survives* a move.

    Splitting this into four tests would let each one start from a fresh page load, which
    is exactly the state in which nothing is stale. The sequence is the test.

    Standing caveat, so nobody reads more into a green run than it carries: on a local
    checkout these assertions also hold against the pre-fix `main()` that used early
    returns, so a local pass separates nothing. The reported stale rendering was seen on
    the deployment image and reproduced in CI -- that run, not this one on a developer
    machine, is what can tell the two builds apart. See the module docstring.
    """
    # 1. Overview is what a fresh page shows.
    overview = _main_text(page)
    assert VIP_HEADING in overview
    assert TOP_CUSTOMERS_HEADING in overview
    assert OVERVIEW_PAGINATION in overview

    # 2. Recommendation replaces it -- and Overview must be gone, not pushed down.
    recommendation = _open_view(
        page,
        VIEW_RECOMMENDATION,
        RULE_GROUP_HEADING,
        (VIP_HEADING, TOP_CUSTOMERS_HEADING, OVERVIEW_PAGINATION),
    )
    assert VIEW_RECOMMENDATION in recommendation
    assert RULE_GROUP_HEADING in recommendation
    assert VIP_HEADING not in recommendation
    assert TOP_CUSTOMERS_HEADING not in recommendation
    assert OVERVIEW_PAGINATION not in recommendation

    # 3. Customer Detail replaces Recommendation, and neither earlier screen remains.
    detail = _open_view(
        page,
        VIEW_CUSTOMER,
        VIEW_CUSTOMER,
        (RULE_GROUP_HEADING, VIP_HEADING, TOP_CUSTOMERS_HEADING, OVERVIEW_PAGINATION),
    )
    assert VIEW_CUSTOMER in detail
    assert RULE_GROUP_HEADING not in detail
    assert VIP_HEADING not in detail
    assert TOP_CUSTOMERS_HEADING not in detail
    assert OVERVIEW_PAGINATION not in detail

    # 4. Back to Overview: it returns, and the two screens visited in between do not.
    back = _open_view(
        page,
        VIEW_OVERVIEW,
        VIP_HEADING,
        (RULE_GROUP_HEADING, VIEW_CUSTOMER),
    )
    assert VIP_HEADING in back
    assert TOP_CUSTOMERS_HEADING in back
    assert RULE_GROUP_HEADING not in back
    # "Chi tiết khách hàng" is also the sidebar label, which is why this reads the main
    # region: its heading is what must be gone.
    assert VIEW_CUSTOMER not in back
