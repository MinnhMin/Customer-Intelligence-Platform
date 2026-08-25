"""S2-ANL-04: end-to-end reconciliation of Customer Score Dataset <-> Insight API <-> Dashboard.

Everything runs against ONE snapshot produced by the real Sprint 1 -> Sprint 2 pipeline from
the deterministic reconciliation fixture (customer_intelligence.reconciliation.fixture). The
API is exercised through a real FastAPI test client on the Sprint 2 (unversioned) contract;
the Dashboard side reuses DashboardRepository + build_aggregations. Expected values are
computed from the running dataset/source, never hard-coded.
"""

import json
import threading
import time
import tempfile
from collections import Counter
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
import uvicorn
from fastapi.testclient import TestClient
from pydantic import SecretStr

from customer_intelligence.api.app import create_app
from customer_intelligence.dashboard.aggregations import OFFICIAL_SEGMENTS
from customer_intelligence.dashboard.repository import DashboardRepository
from customer_intelligence.reconciliation import (
    ApiResult,
    reconcile,
    write_reconciliation_report,
)
from customer_intelligence.reconciliation.fixture import (
    _PROJECT_ROOT,
    EXPECTED_DISTRIBUTION,
    FixtureError,
    build_reconciliation_fixture,
    generate_fixture,
)
from customer_intelligence.reconciliation.fixture import (
    main as fixture_main,
)
from customer_intelligence.reconciliation.runner import main as runner_main
from customer_intelligence.reconciliation.runner import run as runner_run
from customer_intelligence.reconciliation.runner import run_for_snapshot
from customer_intelligence.reconciliation.source import FileSourceProbe
from customer_intelligence.reconciliation.team_a_mock import app as team_a_mock_app
from customer_intelligence.storage.snapshots import checksum_file

# Dataset, API and Dashboard reconciled on one fixture.
pytestmark = [pytest.mark.core_dq, pytest.mark.integration_api]

_OFFICIAL = set(OFFICIAL_SEGMENTS)
_PII_KEYS = ("email", "phone", "birthday", "date_of_birth")


@pytest.fixture(autouse=True)
def inbound_api_key(monkeypatch):
    monkeypatch.setenv("CUSTOMER_INTELLIGENCE_API_KEY", "test-api-key")


@pytest.fixture
def team_a_mock_url():
    server = uvicorn.Server(
        uvicorn.Config(team_a_mock_app, host="127.0.0.1", port=0, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            port = server.servers[0].sockets[0].getsockname()[1]
            break
        time.sleep(0.01)
    else:
        server.should_exit = True
        thread.join(timeout=1)
        pytest.fail("Team A mock server did not start.")

    try:
        # An origin: the /api/v1 the mock mounts is the client's route prefix, not part
        # of the base URL.
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        assert not thread.is_alive()


# --- API probe backed by a real FastAPI test client -----------------------------------


class _TestClientApiProbe:
    """Adapts the Sprint 2 Insight API (via FastAPI test client) to the ApiProbe protocol."""

    def __init__(self, client: TestClient):
        self._client = client

    def _call(self, path: str) -> ApiResult:
        response = self._client.get(path)
        body = response.json()
        return ApiResult(
            response.status_code,
            body.get("data"),
            body.get("meta") or {},
            body.get("error"),
        )

    def profile(self, customer_id: int) -> ApiResult:
        return self._call(f"/customer/{customer_id}/profile")

    def segment(self, customer_id: int) -> ApiResult:
        return self._call(f"/customer/{customer_id}/segment")

    def score(self, customer_id: int) -> ApiResult:
        return self._call(f"/customer/{customer_id}/score")

    def segments(self) -> ApiResult:
        return self._call("/segments")


class _WrongSegmentProbe:
    """Wraps a probe but reports a wrong segment for one customer (negative-case injection)."""

    def __init__(
        self, inner: _TestClientApiProbe, customer_id: int, wrong_segment: str
    ):
        self._inner = inner
        self._customer_id = customer_id
        self._wrong_segment = wrong_segment

    def profile(self, customer_id: int) -> ApiResult:
        return self._inner.profile(customer_id)

    def score(self, customer_id: int) -> ApiResult:
        return self._inner.score(customer_id)

    def segments(self) -> ApiResult:
        return self._inner.segments()

    def segment(self, customer_id: int) -> ApiResult:
        result = self._inner.segment(customer_id)
        if customer_id == self._customer_id and result.data is not None:
            tampered = dict(result.data)
            tampered["segment"] = self._wrong_segment
            return ApiResult(result.status_code, tampered, result.meta, result.error)
        return result


class _WrongSegmentScoreProbe:
    """Wraps a probe but reports a wrong customer_score on /segment (negative-case injection)."""

    def __init__(self, inner: _TestClientApiProbe, customer_id: int, wrong_score):
        self._inner = inner
        self._customer_id = customer_id
        self._wrong_score = wrong_score

    def profile(self, customer_id: int) -> ApiResult:
        return self._inner.profile(customer_id)

    def score(self, customer_id: int) -> ApiResult:
        return self._inner.score(customer_id)

    def segments(self) -> ApiResult:
        return self._inner.segments()

    def segment(self, customer_id: int) -> ApiResult:
        result = self._inner.segment(customer_id)
        if customer_id == self._customer_id and result.data is not None:
            tampered = dict(result.data)
            tampered["customer_score"] = self._wrong_score
            return ApiResult(result.status_code, tampered, result.meta, result.error)
        return result


class _WrongFeatureProbe:
    """Wraps a probe but corrupts one /profile feature value (negative-case injection)."""

    def __init__(
        self, inner: _TestClientApiProbe, customer_id: int, field: str, wrong_value
    ):
        self._inner = inner
        self._customer_id = customer_id
        self._field = field
        self._wrong_value = wrong_value

    def segment(self, customer_id: int) -> ApiResult:
        return self._inner.segment(customer_id)

    def score(self, customer_id: int) -> ApiResult:
        return self._inner.score(customer_id)

    def segments(self) -> ApiResult:
        return self._inner.segments()

    def profile(self, customer_id: int) -> ApiResult:
        result = self._inner.profile(customer_id)
        if (
            customer_id == self._customer_id
            and result.data is not None
            and result.data.get("features")
        ):
            data = dict(result.data)
            data["features"] = {**data["features"], self._field: self._wrong_value}
            return ApiResult(result.status_code, data, result.meta, result.error)
        return result


class _WrongProfileMetaProbe:
    """Wraps a probe but corrupts /profile meta.run_id (negative-case injection)."""

    def __init__(self, inner: _TestClientApiProbe, customer_id: int, wrong_run_id: str):
        self._inner = inner
        self._customer_id = customer_id
        self._wrong_run_id = wrong_run_id

    def segment(self, customer_id: int) -> ApiResult:
        return self._inner.segment(customer_id)

    def score(self, customer_id: int) -> ApiResult:
        return self._inner.score(customer_id)

    def segments(self) -> ApiResult:
        return self._inner.segments()

    def profile(self, customer_id: int) -> ApiResult:
        result = self._inner.profile(customer_id)
        if customer_id == self._customer_id:
            return ApiResult(
                result.status_code,
                result.data,
                {**result.meta, "run_id": self._wrong_run_id},
                result.error,
            )
        return result


class _WrongSegmentsProbe:
    """Wraps a probe but drops one segment from GET /segments (negative-case injection)."""

    def __init__(self, inner: _TestClientApiProbe):
        self._inner = inner

    def profile(self, customer_id: int) -> ApiResult:
        return self._inner.profile(customer_id)

    def segment(self, customer_id: int) -> ApiResult:
        return self._inner.segment(customer_id)

    def score(self, customer_id: int) -> ApiResult:
        return self._inner.score(customer_id)

    def segments(self) -> ApiResult:
        result = self._inner.segments()
        data = dict(result.data)
        data["segments"] = list(data["segments"])[:-1]  # drop the last official segment
        return ApiResult(result.status_code, data, result.meta, result.error)


class _FilteredRepository:
    """Wraps a repository and drops one segment's rows from the loaded snapshot."""

    def __init__(self, inner: DashboardRepository, drop_segment: str):
        self._inner = inner
        self._drop_segment = drop_segment

    def load(self):
        snapshot = self._inner.load()
        kept = [
            row for row in snapshot.score_rows if row["segment"] != self._drop_segment
        ]
        return replace(snapshot, score_rows=kept)


class _TamperedRevenueRepository:
    """Wraps a repository with a wrong Dashboard revenue map."""

    def __init__(self, inner: DashboardRepository, customer_id: int):
        self._inner = inner
        self._customer_id = customer_id

    def load(self):
        snapshot = self._inner.load()
        revenue_by_customer = dict(snapshot.revenue_by_customer)
        revenue_by_customer[self._customer_id] = Decimal("999999.99")
        return replace(snapshot, revenue_by_customer=revenue_by_customer)


class _TamperedRevenueSource:
    """Wraps a source probe with an invalid revenue value for one customer."""

    def __init__(self, inner: FileSourceProbe, customer_id: int, revenue):
        self._inner = inner
        self._customer_id = customer_id
        self._revenue = revenue

    def profile_row(self, customer_id: int) -> dict | None:
        return self._inner.profile_row(customer_id)

    def feature_row(self, customer_id: int) -> dict | None:
        row = self._inner.feature_row(customer_id)
        if customer_id != self._customer_id or row is None:
            return row
        return {**row, "total_revenue": self._revenue}

    def feature_available(self, customer_id: int) -> bool:
        return self._inner.feature_available(customer_id)


# --- shared fixture: build once, reuse across the module ------------------------------


@pytest.fixture(scope="module")
def fixture(tmp_path_factory):
    return build_reconciliation_fixture(tmp_path_factory.mktemp("recon"))


@pytest.fixture(scope="module")
def settings(fixture):
    return fixture.settings().model_copy(
        update={"customer_intelligence_api_key": SecretStr("test-api-key")}
    )


@pytest.fixture(scope="module")
def api(settings):
    return _TestClientApiProbe(
        TestClient(create_app(settings), headers={"X-API-Key": "test-api-key"})
    )


@pytest.fixture(scope="module")
def repository(settings):
    return DashboardRepository(
        settings.output_dir, settings.report_dir, settings.score_dataset_run_id
    )


@pytest.fixture(scope="module")
def source(fixture):
    return FileSourceProbe(fixture.output_dir, fixture.source_run_id)


@pytest.fixture(scope="module")
def report(repository, api, source):
    return reconcile(repository, api, source)


def _dataset(fixture) -> list[dict]:
    path = (
        fixture.output_dir
        / "sprint2"
        / fixture.final_run_id
        / "customer_score_dataset.json"
    )
    return json.loads(path.read_text(encoding="utf-8"))


def _feature_rows(fixture) -> list[dict]:
    path = fixture.output_dir / fixture.source_run_id / "customer_feature_dataset.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _feature_source_profiles(fixture) -> list[dict]:
    path = fixture.output_dir / fixture.source_run_id / "customer_dataset.json"
    return json.loads(path.read_text(encoding="utf-8"))


# --- 1. pipeline success + dataset/lineage/checksum -----------------------------------


def test_pipeline_produces_valid_score_dataset(fixture):
    dataset = _dataset(fixture)
    assert len(dataset) == 100
    # Exact committed distribution, not merely "all six segments present".
    assert Counter(row["segment"] for row in dataset) == Counter(
        fixture.expected_distribution
    )
    assert fixture.expected_distribution == {
        "VIP": 5,
        "High Value": 15,
        "Potential": 30,
        "New Customer": 35,
        "Churn Risk": 10,
        "Inactive": 5,
    }
    assert {row["segment"] for row in dataset} == _OFFICIAL

    # 100 bookings and 100 paid transactions were ingested from the raw source.
    raw_bookings = json.loads(
        (fixture.raw_dir / fixture.source_run_id / "bookings.json").read_text(
            encoding="utf-8"
        )
    )
    raw_transactions = json.loads(
        (fixture.raw_dir / fixture.source_run_id / "transactions.json").read_text(
            encoding="utf-8"
        )
    )
    assert len(raw_bookings["pages"][0]["data"]) == 100
    assert len(raw_transactions["pages"][0]["data"]) == 100

    report_path = (
        fixture.report_dir
        / "sprint2"
        / fixture.final_run_id
        / "score_dataset_result.json"
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))[0]
    assert report["status"] == "COMPLETE"
    assert report["valid_count"] == 100
    assert report["quarantined_count"] == 0
    # Lineage + checksum are what the Dashboard/API trust.
    assert report["source_run_id"] == fixture.source_run_id
    dataset_path = (
        fixture.output_dir
        / "sprint2"
        / fixture.final_run_id
        / "customer_score_dataset.json"
    )
    assert report["dataset_checksum"] == checksum_file(dataset_path)
    # A loadable Dashboard snapshot proves lineage/checksum/run_id all validate.
    snapshot = DashboardRepository(
        fixture.output_dir, fixture.report_dir, fixture.final_run_id
    ).load()
    assert len(snapshot.score_rows) == 100


# --- 2. fixture contains exactly 15 static hotel records ------------------------------


def test_fixture_has_fifteen_static_hotels(fixture):
    hotels = fixture.hotels
    assert len(hotels) == 15
    assert [hotel["hotel_id"] for hotel in hotels] == list(range(1, 16))
    # Every hotel carries non-empty reference name/address/city.
    for hotel in hotels:
        assert hotel["name"].strip()
        assert hotel["address"].strip()
        assert hotel["city"].strip()

    # First and last hotels preserve the static reference values (Vietnamese preserved).
    assert hotels[0]["name"] == "VinHolidays Fiesta Phú Quốc"
    assert hotels[0]["city"] == "Phú Quốc"
    assert (
        hotels[0]["address"]
        == "Khu Du lịch Bãi Dài, khu phố Gành Dầu, Đặc khu Phú Quốc, tỉnh An Giang"
    )
    assert hotels[14]["name"] == "Vinpearl Resort & Spa Hạ Long"
    assert hotels[14]["city"] == "Quảng Ninh"
    assert (
        hotels[14]["address"] == "Đảo Rều, Bãi Cháy, Thành phố Hạ Long, Tỉnh Quảng Ninh"
    )

    # Every one of the 15 hotels received at least one booking.
    raw_bookings = json.loads(
        (fixture.raw_dir / fixture.source_run_id / "bookings.json").read_text(
            encoding="utf-8"
        )
    )
    booked_hotels = {row["hotel_id"] for row in raw_bookings["pages"][0]["data"]}
    assert booked_hotels == set(range(1, 16))


def test_repeated_hotel_drives_favorite_hotel(fixture, api):
    # VIP customer 1 booked hotel 1 three times -> favorite_hotel_id must resolve to it.
    vip_customer, expected_hotel = 1, fixture.vip_favorite_hotel[1]
    feature = next(
        row for row in _feature_rows(fixture) if row["customer_id"] == vip_customer
    )
    assert feature["favorite_hotel_id"] == expected_hotel
    expected_city = next(
        h["city"] for h in fixture.hotels if h["hotel_id"] == expected_hotel
    )
    assert feature["favorite_location"] == expected_city
    # And the API surfaces the same favorite without leaking PII.
    profile = api.profile(vip_customer)
    assert profile.status_code == 200
    assert profile.data["features"]["favorite_hotel_id"] == expected_hotel
    assert not any(key in profile.data["profile"] for key in _PII_KEYS)


# --- 3. API matches dataset for a representative of every segment ----------------------


def test_api_matches_dataset_for_every_segment(fixture, report, api):
    check = _check(report, "api_vs_dataset")
    assert check.passed, check.differences
    # A representative of all six segments was actually checked.
    assert set(check.expected["representatives"]) == _OFFICIAL

    # Explicit spot-check on one VIP customer across all three endpoints.
    dataset = {row["customer_id"]: row for row in _dataset(fixture)}
    vip_id = fixture.customer_ids_by_segment["VIP"][0]
    row = dataset[vip_id]

    segment = api.segment(vip_id)
    assert segment.status_code == 200
    assert segment.data["segment"] == row["segment"] == "VIP"
    assert segment.data["rule_id"] == row["rule_id"]
    assert segment.data["explanation"] == row["explanation"]
    # /segment echoes the total customer_score (int 0..100) from the same dataset row,
    # matching /score; the R/F/M breakdown stays exclusive to /score.
    assert isinstance(segment.data["customer_score"], int)
    assert 0 <= segment.data["customer_score"] <= 100
    assert segment.data["customer_score"] == row["customer_score"]
    assert "recency_score" not in segment.data

    score = api.score(vip_id)
    assert score.status_code == 200
    assert score.data["customer_score"] == row["customer_score"]
    assert segment.data["customer_score"] == score.data["customer_score"]
    assert score.data["recency_score"] == row["recency_score"]
    assert score.data["engagement_score"] is None
    assert score.data["score_basis"] == "RFM_ONLY"

    # Full /profile spot-check: identity + availability + features vs source, no PII.
    source_profile = next(
        r for r in _feature_source_profiles(fixture) if r["customer_id"] == vip_id
    )
    source_feature = next(
        r for r in _feature_rows(fixture) if r["customer_id"] == vip_id
    )
    profile = api.profile(vip_id)
    assert profile.status_code == 200
    assert profile.data["feature_availability"] == "AVAILABLE"
    for field in (
        "customer_id",
        "name",
        "gender",
        "nationality",
        "created_at",
        "updated_at",
    ):
        assert profile.data["profile"][field] == source_profile[field]
    assert not any(key in profile.data["profile"] for key in _PII_KEYS)
    for field in (
        "booking_count",
        "total_revenue",
        "avg_spending",
        "last_booking_date",
        "days_since_last_booking",
        "favorite_hotel_id",
        "favorite_location",
    ):
        assert profile.data["features"][field] == source_feature[field]


# --- 4. Segment Distribution == dataset ------------------------------------------------


def test_segment_distribution_matches_dataset(fixture, report):
    check = _check(report, "segment_distribution_vs_dataset")
    assert check.passed, check.differences

    dataset = _dataset(fixture)
    assert check.actual["total"] == len(dataset) == 100
    for segment in OFFICIAL_SEGMENTS:
        expected = sum(1 for row in dataset if row["segment"] == segment)
        assert check.actual["counts"][segment] == expected
    # Percentages sum to 100 within the documented float tolerance (1e-9).
    assert not any(diff.field == "pct_sum" for diff in check.differences)


# --- 5. Revenue Distribution == Sprint 1 total_revenue (Decimal) ----------------------


def test_revenue_distribution_matches_source(fixture, report):
    check = _check(report, "revenue_distribution_vs_source")
    assert check.passed, check.differences

    # Independently sum Sprint 1 total_revenue per scored customer (Decimal, no rounding).
    dataset = {row["customer_id"]: row for row in _dataset(fixture)}
    revenue_by_customer = {
        row["customer_id"]: Decimal(str(row["total_revenue"]))
        for row in _feature_rows(fixture)
    }
    expected_grand = sum(
        (revenue_by_customer[cid] for cid in dataset), start=Decimal(0)
    )
    assert check.actual["grand_total"] == expected_grand
    assert isinstance(check.actual["grand_total"], Decimal)


def test_revenue_reconciliation_detects_wrong_dashboard_revenue_map(
    fixture, repository, api, source
):
    customer_id = fixture.customer_ids_by_segment["VIP"][0]
    report = reconcile(_TamperedRevenueRepository(repository, customer_id), api, source)

    check = _check(report, "revenue_distribution_vs_source")
    assert not check.passed
    assert any(diff.field == "revenue[VIP]" for diff in check.differences)


@pytest.mark.parametrize("invalid_revenue", [None, "NaN", "Infinity", "-1.00"])
def test_revenue_reconciliation_rejects_invalid_source_revenue(
    fixture, repository, api, source, invalid_revenue
):
    customer_id = fixture.customer_ids_by_segment["VIP"][0]
    tampered_source = _TamperedRevenueSource(source, customer_id, invalid_revenue)
    report = reconcile(repository, api, tampered_source)

    check = _check(report, "revenue_distribution_vs_source")
    assert not check.passed
    assert any(diff.customer_id == customer_id for diff in check.differences)


# --- 6. VIP list holds exactly and only VIP customers, ordered, PII-free --------------


def test_vip_list_is_exact_ordered_and_pii_free(fixture, report):
    check = _check(report, "vip_list_vs_dataset")
    assert check.passed, check.differences

    dataset = _dataset(fixture)
    expected = sorted(
        (row for row in dataset if row["segment"] == "VIP"),
        key=lambda row: (-row["customer_score"], row["customer_id"]),
    )
    assert check.actual["ids_in_order"] == [row["customer_id"] for row in expected]
    # Scores are not all identical, so the desc-score ordering is genuinely exercised.
    assert len({row["customer_score"] for row in expected}) > 1


# --- 7. metadata consistency across dataset / API / Dashboard -------------------------


def test_metadata_is_consistent(fixture, report, api, repository):
    check = _check(report, "metadata_consistency")
    assert check.passed, check.differences

    snapshot = repository.load()
    assert snapshot.score_run_id == fixture.final_run_id
    assert snapshot.source_run_id == fixture.source_run_id
    assert snapshot.as_of_date == fixture.as_of_date.isoformat()

    vip_id = fixture.customer_ids_by_segment["VIP"][0]
    # /segment and /score carry the score dataset run id; /profile carries the source run id.
    segment_meta = api.segment(vip_id).meta
    assert segment_meta["run_id"] == fixture.final_run_id
    assert segment_meta["as_of_date"] == snapshot.as_of_date
    assert segment_meta["data_version"] == snapshot.data_version
    assert api.score(vip_id).meta["run_id"] == fixture.final_run_id
    assert api.profile(vip_id).meta["run_id"] == fixture.source_run_id


def test_segments_catalog_matches_contract(report):
    check = _check(report, "segments_catalog_vs_contract")
    assert check.passed, check.differences
    assert check.actual["segments"] == list(OFFICIAL_SEGMENTS) or set(
        check.actual["segments"]
    ) == set(OFFICIAL_SEGMENTS)


def test_overall_report_passes_and_is_exportable(report, fixture, tmp_path):
    assert report.passed
    assert [check.name for check in report.checks] == [
        "segment_distribution_vs_dataset",
        "revenue_distribution_vs_source",
        "vip_list_vs_dataset",
        "api_vs_dataset",
        "segments_catalog_vs_contract",
        "metadata_consistency",
    ]
    # JSON export is a runtime artifact written under a tmp report dir (never committed).
    path = write_reconciliation_report(report, tmp_path, fixture.final_run_id)
    assert path.exists()
    payload = json.loads(path.read_text(encoding="utf-8"))[0]
    assert payload["passed"] is True


# --- 8. negative: a mismatch is detected and reported with debuggable detail -----------


def test_segment_mismatch_is_detected(repository, api, source, fixture):
    vip_id = fixture.customer_ids_by_segment["VIP"][0]
    wrong_api = _WrongSegmentProbe(api, customer_id=vip_id, wrong_segment="Inactive")

    report = reconcile(repository, wrong_api, source)
    assert not report.passed  # no false PASS

    api_check = _check(report, "api_vs_dataset")
    assert not api_check.passed
    mismatch = next(
        diff
        for diff in api_check.differences
        if diff.customer_id == vip_id and diff.field == "segment.segment"
    )
    assert mismatch.expected == "VIP"
    assert mismatch.actual == "Inactive"


def test_segment_customer_score_mismatch_is_detected(repository, api, source, fixture):
    # If /segment echoes a customer_score that differs from the Customer Score Dataset,
    # reconciliation must fail on segment.customer_score (no false PASS).
    vip_id = fixture.customer_ids_by_segment["VIP"][0]
    real_score = next(
        r for r in _dataset(fixture) if r["customer_id"] == vip_id
    )["customer_score"]
    wrong_api = _WrongSegmentScoreProbe(api, customer_id=vip_id, wrong_score=real_score + 1)

    report = reconcile(repository, wrong_api, source)
    assert not report.passed

    api_check = _check(report, "api_vs_dataset")
    assert not api_check.passed
    mismatch = next(
        diff
        for diff in api_check.differences
        if diff.customer_id == vip_id and diff.field == "segment.customer_score"
    )
    assert mismatch.expected == real_score
    assert mismatch.actual == real_score + 1


def test_feature_mismatch_is_detected(repository, api, source, fixture):
    vip_id = fixture.customer_ids_by_segment["VIP"][0]
    real_revenue = next(
        r for r in _feature_rows(fixture) if r["customer_id"] == vip_id
    )["total_revenue"]
    wrong_api = _WrongFeatureProbe(
        api, customer_id=vip_id, field="total_revenue", wrong_value="999999.99"
    )

    report = reconcile(repository, wrong_api, source)
    assert not report.passed

    api_check = _check(report, "api_vs_dataset")
    mismatch = next(
        diff
        for diff in api_check.differences
        if diff.customer_id == vip_id and diff.field == "profile.features.total_revenue"
    )
    assert mismatch.expected == real_revenue
    assert mismatch.actual == "999999.99"


def test_profile_metadata_mismatch_is_detected(repository, api, source, fixture):
    vip_id = fixture.customer_ids_by_segment["VIP"][0]
    wrong_api = _WrongProfileMetaProbe(
        api, customer_id=vip_id, wrong_run_id="tampered-run-id"
    )

    report = reconcile(repository, wrong_api, source)
    assert not report.passed

    meta_check = _check(report, "metadata_consistency")
    mismatch = next(
        diff
        for diff in meta_check.differences
        if diff.customer_id == vip_id and diff.field == "profile.meta.run_id"
    )
    assert mismatch.expected == fixture.source_run_id
    assert mismatch.actual == "tampered-run-id"


# --- fixture runtime generator (CLI / public function; no API server or Streamlit) -----


def test_generate_fixture_writes_artifacts_and_manifest(tmp_path):
    workspace = tmp_path / "ws"
    manifest = generate_fixture(workspace)

    manifest_path = workspace / "reconciliation_fixture_manifest.json"
    assert manifest_path.exists()
    assert json.loads(manifest_path.read_text(encoding="utf-8")) == manifest

    assert manifest["counts"] == {
        "customers": 100,
        "bookings": 100,
        "hotels": 15,
        "transactions": 100,
    }
    assert manifest["segment_distribution"] == EXPECTED_DISTRIBUTION
    assert manifest["as_of_date"] == "2026-07-23"
    assert manifest["source_run_id"] and manifest["score_dataset_run_id"]

    # raw/output/reports are separate subtrees, and the key artifacts exist on disk.
    assert (workspace / "raw").is_dir()
    assert (workspace / "output").is_dir()
    assert (workspace / "reports").is_dir()
    for key in (
        "customer_dataset",
        "customer_feature_dataset",
        "customer_score_dataset",
        "score_dataset_result",
    ):
        assert (workspace / manifest["artifacts"][key]).exists()

    score_rows = json.loads(
        (workspace / manifest["artifacts"]["customer_score_dataset"]).read_text(
            encoding="utf-8"
        )
    )
    assert Counter(row["segment"] for row in score_rows) == Counter(
        EXPECTED_DISTRIBUTION
    )


def test_generate_fixture_records_mock_transport_provenance(tmp_path):
    manifest = generate_fixture(tmp_path / "transport")

    assert manifest["source_mode"] == "mock_transport"
    assert manifest["team_a_base_url"] is None


def test_generate_fixture_over_http_records_http_provenance(tmp_path, team_a_mock_url):
    workspace = tmp_path / "http"
    manifest = generate_fixture(workspace, team_a_base_url=team_a_mock_url)

    assert manifest["source_mode"] == "http"
    assert manifest["team_a_base_url"] == team_a_mock_url
    assert manifest["segment_distribution"] == EXPECTED_DISTRIBUTION
    report, report_path = runner_run(workspace)
    assert report.passed
    assert report_path.exists()


def test_generate_fixture_does_not_silently_overwrite(tmp_path):
    workspace = tmp_path / "ws"
    first = generate_fixture(workspace)
    # A second run without clean must refuse rather than overwrite the existing manifest.
    with pytest.raises(FixtureError):
        generate_fixture(workspace)
    regenerated = generate_fixture(workspace, clean=True)
    assert regenerated["source_run_id"] != first["source_run_id"]


def test_fixture_cli_main_exit_codes(tmp_path):
    workspace = tmp_path / "cli_ws"
    assert fixture_main(["--workspace-dir", str(workspace)]) == 0
    assert (workspace / "reconciliation_fixture_manifest.json").exists()
    # Re-running without --clean exits non-zero (no silent overwrite); --clean succeeds.
    assert fixture_main(["--workspace-dir", str(workspace)]) == 1
    assert fixture_main(["--workspace-dir", str(workspace), "--clean"]) == 0


# --- finding 1: --clean is guarded against deleting anything but a fixture workspace ---


def test_clean_regenerates_inside_temp_workspace(tmp_path):
    workspace = tmp_path / "ws"  # under the system temp dir -> allowed
    first = generate_fixture(workspace)
    regenerated = generate_fixture(workspace, clean=True)
    assert regenerated["source_run_id"] != first["source_run_id"]


def test_clean_refuses_project_root_and_preserves_files():
    sentinel = _PROJECT_ROOT / f".recon_clean_sentinel_{uuid4().hex}"
    sentinel.write_text("keep", encoding="utf-8")
    try:
        with pytest.raises(FixtureError):
            generate_fixture(_PROJECT_ROOT, clean=True)
        assert sentinel.exists()  # nothing under the project root was deleted
    finally:
        sentinel.unlink(missing_ok=True)


def test_clean_refuses_dot_when_cwd_is_project_root(monkeypatch):
    monkeypatch.chdir(_PROJECT_ROOT)
    with pytest.raises(FixtureError):
        generate_fixture(Path("."), clean=True)


def test_clean_refuses_drive_root():
    drive_root = Path(_PROJECT_ROOT.anchor)  # e.g. "D:\\"
    with pytest.raises(FixtureError):
        generate_fixture(drive_root, clean=True)


def test_clean_refuses_system_temp_root():
    with pytest.raises(FixtureError):
        generate_fixture(Path(tempfile.gettempdir()), clean=True)


def test_clean_refuses_non_fixture_directory_and_preserves_files(tmp_path):
    # A normal directory (right location, but not a fixture workspace) must not be deleted.
    normal_dir = tmp_path / "not_a_fixture"
    normal_dir.mkdir()
    sentinel = normal_dir / "keep.txt"
    sentinel.write_text("keep", encoding="utf-8")

    with pytest.raises(FixtureError):
        generate_fixture(normal_dir, clean=True)
    assert sentinel.exists()  # nothing was deleted


def test_clean_refuses_workspace_with_foreign_manifest(tmp_path):
    # A directory with a manifest that lacks the fixture marker is still refused.
    workspace = tmp_path / "foreign"
    workspace.mkdir()
    (workspace / "reconciliation_fixture_manifest.json").write_text(
        '{"foo": 1}', encoding="utf-8"
    )
    sentinel = workspace / "keep.txt"
    sentinel.write_text("keep", encoding="utf-8")

    with pytest.raises(FixtureError):
        generate_fixture(workspace, clean=True)
    assert sentinel.exists()


@pytest.mark.parametrize(
    "manifest",
    [
        # Right marker, but manifest_version missing / wrong type / wrong value.
        {
            "fixture_marker": "s2-anl-04-reconciliation-fixture",
            "source_run_id": "a",
            "score_dataset_run_id": "b",
            "as_of_date": "2026-07-23",
            "counts": {
                "customers": 100,
                "bookings": 100,
                "hotels": 15,
                "transactions": 100,
            },
            "segment_distribution": {
                "VIP": 5,
                "High Value": 15,
                "Potential": 30,
                "New Customer": 35,
                "Churn Risk": 10,
                "Inactive": 5,
            },
        },
        # Right marker + version, but counts wrong type (string values).
        {
            "fixture_marker": "s2-anl-04-reconciliation-fixture",
            "manifest_version": 1,
            "source_run_id": "a",
            "score_dataset_run_id": "b",
            "as_of_date": "2026-07-23",
            "counts": {
                "customers": "100",
                "bookings": "100",
                "hotels": "15",
                "transactions": "100",
            },
            "segment_distribution": {
                "VIP": 5,
                "High Value": 15,
                "Potential": 30,
                "New Customer": 35,
                "Churn Risk": 10,
                "Inactive": 5,
            },
        },
        # Right marker + version, but as_of_date not an ISO date.
        {
            "fixture_marker": "s2-anl-04-reconciliation-fixture",
            "manifest_version": 1,
            "source_run_id": "a",
            "score_dataset_run_id": "b",
            "as_of_date": "not-a-date",
            "counts": {
                "customers": 100,
                "bookings": 100,
                "hotels": 15,
                "transactions": 100,
            },
            "segment_distribution": {
                "VIP": 5,
                "High Value": 15,
                "Potential": 30,
                "New Customer": 35,
                "Churn Risk": 10,
                "Inactive": 5,
            },
        },
    ],
)
def test_clean_refuses_marker_but_malformed_manifest(tmp_path, manifest):
    workspace = tmp_path / "malformed"
    workspace.mkdir()
    (workspace / "reconciliation_fixture_manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    sentinel = workspace / "keep.txt"
    sentinel.write_text("keep", encoding="utf-8")

    with pytest.raises(FixtureError, match="Refusing to --clean non-fixture workspace"):
        generate_fixture(workspace, clean=True)
    assert sentinel.exists()


# --- finding 2: --as-of-date is honored; all timestamps derive from it ----------------


def test_generate_fixture_with_custom_as_of_date(tmp_path):
    as_of = "2027-01-15"
    workspace = tmp_path / "ws2027"
    manifest = generate_fixture(workspace, as_of_date=date.fromisoformat(as_of))

    assert manifest["as_of_date"] == as_of
    assert manifest["segment_distribution"] == EXPECTED_DISTRIBUTION

    score_path = workspace / manifest["artifacts"]["customer_score_dataset"]
    score_rows = json.loads(score_path.read_text(encoding="utf-8"))
    assert len(score_rows) == 100
    assert Counter(row["segment"] for row in score_rows) == Counter(
        EXPECTED_DISTRIBUTION
    )

    report = json.loads(
        (workspace / manifest["artifacts"]["score_dataset_result"]).read_text(
            encoding="utf-8"
        )
    )[0]
    assert report["status"] == "COMPLETE"
    assert report["source_run_id"] == manifest["source_run_id"]
    assert report["dataset_checksum"] == checksum_file(score_path)

    # Every transaction created_at is before the as_of snapshot cutoff (next-day Vietnam midnight).
    raw_tx = json.loads(
        (workspace / manifest["artifacts"]["raw_dir"] / "transactions.json").read_text(
            encoding="utf-8"
        )
    )
    cutoff = datetime(2027, 1, 16, tzinfo=timezone(timedelta(hours=7)))
    for transaction in raw_tx["pages"][0]["data"]:
        assert transaction["created_at"].startswith("2027-01-15")
        created = datetime.fromisoformat(transaction["created_at"])
        assert created < cutoff


# --- negative: missing segment coverage and broken /segments --------------------------


def test_api_vs_dataset_allows_a_snapshot_without_each_official_segment(repository, api, source):
    # A live snapshot may have zero customers in a valid segment. The catalog check keeps
    # the six-segment contract strict; this check only reconciles published rows.
    dropped = _FilteredRepository(repository, "Inactive")
    report = reconcile(dropped, api, source)
    assert report.passed

    check = _check(report, "api_vs_dataset")
    assert check.passed


def test_segments_catalog_fails_when_response_is_broken(repository, api, source):
    wrong_api = _WrongSegmentsProbe(api)
    report = reconcile(repository, wrong_api, source)
    assert not report.passed

    check = _check(report, "segments_catalog_vs_contract")
    assert not check.passed
    coverage = next(
        diff for diff in check.differences if diff.field == "segments.coverage"
    )
    assert coverage.actual["missing"]  # a segment is missing from the tampered catalog


# --- reconciliation runner (real API via TestClient, writes evidence JSON) -------------


def test_runner_writes_reconciliation_report(tmp_path):
    workspace = tmp_path / "runner_ws"
    manifest = generate_fixture(workspace)

    report, report_path = runner_run(workspace)
    assert report.passed
    expected_path = (
        workspace
        / "reports"
        / "sprint2"
        / manifest["score_dataset_run_id"]
        / "reconciliation_report.json"
    )
    assert report_path == expected_path
    assert report_path.exists()
    payload = json.loads(report_path.read_text(encoding="utf-8"))[0]
    assert payload["passed"] is True
    assert payload["snapshot"]["run_id"] == manifest["score_dataset_run_id"]


def test_runner_reconciles_explicit_snapshot_runs(tmp_path):
    workspace = tmp_path / "direct_runner_ws"
    manifest = generate_fixture(workspace)

    report, report_path = run_for_snapshot(
        workspace / "output",
        workspace / "reports",
        manifest["source_run_id"],
        manifest["score_dataset_run_id"],
    )

    assert report.passed
    assert report_path == (
        workspace
        / "reports"
        / "sprint2"
        / manifest["score_dataset_run_id"]
        / "reconciliation_report.json"
    )


def test_runner_reconciles_without_inbound_runtime_key(tmp_path, monkeypatch):
    monkeypatch.setenv("CUSTOMER_INTELLIGENCE_API_KEY", "")
    workspace = tmp_path / "runner_without_inbound_key_ws"
    generate_fixture(workspace)

    report, _ = runner_run(workspace)

    assert report.passed


def test_runner_main_reconciles_explicit_snapshot_runs(tmp_path):
    workspace = tmp_path / "direct_runner_cli_ws"
    manifest = generate_fixture(workspace)

    assert runner_main([
        "--output-dir", str(workspace / "output"),
        "--report-dir", str(workspace / "reports"),
        "--source-run-id", manifest["source_run_id"],
        "--score-dataset-run-id", manifest["score_dataset_run_id"],
    ]) == 0


def test_runner_main_exit_codes(tmp_path):
    workspace = tmp_path / "runner_cli_ws"
    generate_fixture(workspace)
    assert runner_main(["--workspace-dir", str(workspace)]) == 0
    # A workspace without a fixture manifest is a runtime error (non-zero).
    assert runner_main(["--workspace-dir", str(tmp_path / "missing")]) == 2


def test_runner_reports_error_on_corrupt_source_artifact(tmp_path, capsys):
    workspace = tmp_path / "corrupt_ws"
    manifest = generate_fixture(workspace)
    # Corrupt a Sprint 1 source artifact the FileSourceProbe must read/parse.
    feature_path = (
        workspace
        / "output"
        / manifest["source_run_id"]
        / "customer_feature_dataset.json"
    )
    feature_path.write_text("{ not valid json", encoding="utf-8")

    exit_code = runner_main(["--workspace-dir", str(workspace)])
    assert exit_code == 2
    assert "ERROR:" in capsys.readouterr().err

    # Reconciliation never ran, so no evidence report was written.
    report_path = (
        workspace
        / "reports"
        / "sprint2"
        / manifest["score_dataset_run_id"]
        / "reconciliation_report.json"
    )
    assert not report_path.exists()


@pytest.mark.parametrize("malformation", ["wrong_shape", "duplicate_customer_id"])
def test_runner_rejects_malformed_source_artifact(tmp_path, capsys, malformation):
    workspace = tmp_path / f"malformed_{malformation}"
    manifest = generate_fixture(workspace)
    feature_path = (
        workspace
        / "output"
        / manifest["source_run_id"]
        / "customer_feature_dataset.json"
    )
    if malformation == "wrong_shape":
        feature_path.write_text(json.dumps({"rows": []}), encoding="utf-8")
    else:
        rows = json.loads(feature_path.read_text(encoding="utf-8"))
        rows.append(dict(rows[0]))
        feature_path.write_text(json.dumps(rows), encoding="utf-8")

    exit_code = runner_main(["--workspace-dir", str(workspace)])
    assert exit_code == 2
    assert "ERROR:" in capsys.readouterr().err

    report_path = (
        workspace
        / "reports"
        / "sprint2"
        / manifest["score_dataset_run_id"]
        / "reconciliation_report.json"
    )
    assert not report_path.exists()


def _check(report, name):
    return next(check for check in report.checks if check.name == name)


def test_the_fixture_builder_declares_the_fixture_mode(tmp_path):
    """A future as-of date is refused for a live run and allowed here, so building
    a fixture dated in the future proves the builder declares `fixture` rather
    than leaning on the strict default."""
    fixture = build_reconciliation_fixture(tmp_path / "future", as_of_date=date(2099, 1, 1))

    assert fixture.source_run_id
    assert (fixture.output_dir / fixture.source_run_id / "customer_feature_dataset.json").exists()
