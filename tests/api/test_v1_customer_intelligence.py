"""Customer Intelligence API v1 tests (S3-ANL-02).

Self-contained synthetic snapshots: this module publishes its own Source, Score
and Recommendation artifacts on tmp_path so it can cover matched / churn-risk /
fallback and every lineage fault without touching the Sprint 2 fixtures.

Scope note: these tests prove the v1 runtime projects published artifacts onto
the canonical contract. They do not prove the ruleset or the Recommendation
Dataset is production-correct -- see section 4 of
docs/sprint3/minh/customer_intelligence_api_contract_gaps_draft.md.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from customer_intelligence.api.app import create_app
from customer_intelligence.api.v1.errors import ERROR_STATUS_V1
from customer_intelligence.config import Settings
from customer_intelligence.customer360.scoring import FORMULA_VERSION
from customer_intelligence.customer360.segmentation import RULE_VERSION
from customer_intelligence.storage.snapshots import checksum_file

# Customer Intelligence API v1 over TestClient.
pytestmark = pytest.mark.integration_api

SOURCE_RUN_ID = "v1-source-run"
SCORE_RUN_ID = "v1-score-run"
REC_RUN_ID = "v1-recommendation-run"
AS_OF_DATE = "2026-07-23"
DATA_VERSION = "sprint1"
RULESET_VERSION = "1.0"

# Customer roles in the synthetic snapshot:
#   1 VIP, matched to the VIP rule
#   2 Churn Risk, matched to the churn rule
#   3 New Customer, no eligible rule -> SYSTEM_FALLBACK
#   4 scored but absent from the Recommendation Dataset -> 409
#   5 in the profile but never pre-validated -> quarantined -> 404
VIP_CUSTOMER = 1
CHURN_CUSTOMER = 2
FALLBACK_CUSTOMER = 3
NO_RECOMMENDATION_CUSTOMER = 4
QUARANTINED_CUSTOMER = 5
UNKNOWN_CUSTOMER = 999999

ROUTES = ("summary", "insight", "recommendation")


def _profile(customer_id: int, name: str) -> dict:
    """Carries PII on purpose so tests can assert none of it ever leaves."""
    return {
        "customer_id": customer_id,
        "name": name,
        "email": f"user{customer_id}@seed.internal",
        "phone": f"09100000{customer_id:02d}",
        "gender": "female",
        "birthday": "1992-09-30",
        "nationality": "Japanese",
        "created_at": "2026-01-05T00:00:00+00:00",
        "updated_at": "2026-07-20T00:00:00+00:00",
    }


def _feature(customer_id: int, **overrides) -> dict:
    row = {
        "customer_id": customer_id,
        "booking_count": 5,
        "total_revenue": "350.00",
        "avg_spending": "70.00",
        "first_booking_date": "2026-01-10",
        "last_booking_date": "2026-07-20",
        "days_since_last_booking": 3,
        "favorite_hotel_id": 10,
        "favorite_location": "Da Nang",
        "as_of_date": AS_OF_DATE,
        "data_version": DATA_VERSION,
    }
    row.update(overrides)
    return row


def _score_row(customer_id: int, segment: str, rule_id: str) -> dict:
    return {
        "run_id": SCORE_RUN_ID,
        "customer_id": customer_id,
        "segment": segment,
        "rule_id": rule_id,
        "rule_version": RULE_VERSION,
        "secondary_flags": [],
        "explanation": f"Synthetic {segment} segmentation explanation.",
        "as_of_date": AS_OF_DATE,
        "data_version": DATA_VERSION,
        "recency_score": 5,
        "frequency_score": 4,
        "monetary_score": 4,
        "engagement_score": None,
        "customer_score": 83,
        "score_basis": "RFM_ONLY",
        "active_components": ["R", "F", "M"],
        "formula_version": FORMULA_VERSION,
    }


def _recommendation_row(customer_id: int, segment: str, code: str, title: str, rule_id: str, **overrides) -> dict:
    matched = rule_id != "SYSTEM_FALLBACK"
    row = {
        "run_id": REC_RUN_ID,
        "customer_id": customer_id,
        "segment": segment,
        "secondary_flags": [],
        "segmentation_rule_id": f"SEG_{segment.upper().replace(' ', '_')}",
        "segmentation_rule_version": RULE_VERSION,
        "customer_score": 83,
        "recency_score": 5,
        "frequency_score": 4,
        "monetary_score": 4,
        "formula_version": FORMULA_VERSION,
        "recommendation_code": code,
        "recommendation_title": title,
        "rank": 1,
        "rule_id": rule_id,
        "rule_version": RULESET_VERSION,
        "as_of_date": AS_OF_DATE,
        "data_version": DATA_VERSION,
        "evidence": {
            "outcome": "MATCHED" if matched else "NO_ELIGIBLE_RULE_MATCHED",
            "segment": segment,
            "detail": f"Rule {rule_id} matched customer." if matched else "No eligible rule matched.",
            "matched_conditions": (
                [{"field": "segment", "operator": "eq", "expected": segment, "actual": segment}]
                if matched else []
            ),
            "missing_features": [],
        },
        "explanation": f"Synthetic recommendation explanation for {code}.",
    }
    row.update(overrides)
    return row


def _write(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _rec_paths(output_dir: Path, report_dir: Path) -> tuple[Path, Path]:
    return (
        output_dir / "sprint3" / REC_RUN_ID / "customer_recommendation_dataset.json",
        report_dir / "sprint3" / REC_RUN_ID / "recommendation_dataset_result.json",
    )


def _publish_recommendation(output_dir: Path, report_dir: Path, rows: list[dict], **report_overrides) -> None:
    dataset_path, report_path = _rec_paths(output_dir, report_dir)
    _write(dataset_path, rows)
    report = {
        "run_id": REC_RUN_ID,
        "source_run_id": SOURCE_RUN_ID,
        "prevalidation_run_id": "v1-prevalidation-run",
        "score_dataset_run_id": SCORE_RUN_ID,
        "status": "COMPLETE",
        "as_of_date": AS_OF_DATE,
        "data_version": DATA_VERSION,
        "rule_version": RULESET_VERSION,
        "ruleset_checksum": "synthetic-ruleset-checksum",
        "canonical_v1_checksum": "synthetic-canonical-checksum",
        "input_valid_count": len(rows),
        "output_count": len(rows),
        "quarantined_count": 0,
        "reconciliation": {"input_partition_balanced": True, "fallback_invariant": "APPLIED"},
        "churn_or_inactive_missing_recency_count": 0,
        "dataset_path": f"sprint3/{REC_RUN_ID}/customer_recommendation_dataset.json",
        "dataset_checksum": checksum_file(dataset_path),
        "reproducibility_checksum": "synthetic-reproducibility-checksum",
        "quarantined": [],
    }
    report.update(report_overrides)
    _write(report_path, [report])


@pytest.fixture
def v1_dirs(tmp_path: Path) -> tuple[Path, Path]:
    output_dir = tmp_path / "output"
    report_dir = tmp_path / "reports"

    source_dir = output_dir / SOURCE_RUN_ID
    _write(source_dir / "customer_dataset.json", [
        _profile(VIP_CUSTOMER, "Yuki Tanaka"),
        _profile(CHURN_CUSTOMER, "Mai Nguyen"),
        _profile(FALLBACK_CUSTOMER, "New Joiner"),
        _profile(NO_RECOMMENDATION_CUSTOMER, "Late Comer"),
        _profile(QUARANTINED_CUSTOMER, "Bad Row"),
    ])
    # QUARANTINED_CUSTOMER deliberately has no feature row, so pre-validation
    # never marks it eligible.
    _write(source_dir / "customer_feature_dataset.json", [
        _feature(VIP_CUSTOMER),
        _feature(CHURN_CUSTOMER, days_since_last_booking=200, last_booking_date="2026-01-04"),
        _feature(
            FALLBACK_CUSTOMER,
            booking_count=0,
            total_revenue="0",
            avg_spending=None,
            first_booking_date=None,
            last_booking_date=None,
            days_since_last_booking=None,
            favorite_hotel_id=None,
            favorite_location=None,
        ),
        _feature(NO_RECOMMENDATION_CUSTOMER),
    ])

    score_path = output_dir / "sprint2" / SCORE_RUN_ID / "customer_score_dataset.json"
    _write(score_path, [
        _score_row(VIP_CUSTOMER, "VIP", "SEG_VIP"),
        _score_row(CHURN_CUSTOMER, "Churn Risk", "SEG_CHURN_RISK"),
        _score_row(FALLBACK_CUSTOMER, "New Customer", "SEG_NEW_CUSTOMER"),
        _score_row(NO_RECOMMENDATION_CUSTOMER, "Potential", "SEG_POTENTIAL_FALLBACK"),
    ])
    _write(report_dir / "sprint2" / SCORE_RUN_ID / "score_dataset_result.json", [{
        "run_id": SCORE_RUN_ID,
        "source_run_id": SOURCE_RUN_ID,
        "status": "COMPLETE",
        "dataset_path": f"sprint2/{SCORE_RUN_ID}/customer_score_dataset.json",
        "dataset_checksum": checksum_file(score_path),
        "valid_count": 4,
        "quarantined_count": 1,
    }])

    _publish_recommendation(output_dir, report_dir, [
        _recommendation_row(VIP_CUSTOMER, "VIP", "LUXURY_PACKAGE", "Luxury Resort Package", "REC-VIP-001"),
        _recommendation_row(CHURN_CUSTOMER, "Churn Risk", "WIN_BACK_OFFER", "Win-back Offer", "REC-CHURN-001"),
        _recommendation_row(FALLBACK_CUSTOMER, "New Customer", "GENERAL_OFFER", "Ưu đãi phổ thông", "SYSTEM_FALLBACK"),
    ])
    return output_dir, report_dir


def _settings(v1_dirs, **overrides) -> Settings:
    output_dir, report_dir = v1_dirs
    kwargs = dict(
        output_dir=output_dir,
        report_dir=report_dir,
        source_run_id=SOURCE_RUN_ID,
        score_dataset_run_id=SCORE_RUN_ID,
        recommendation_dataset_run_id=REC_RUN_ID,
        customer_intelligence_api_key="test-api-key",
    )
    kwargs.update(overrides)
    return Settings(**kwargs)


@pytest.fixture
def client(v1_dirs) -> TestClient:
    return TestClient(
        create_app(_settings(v1_dirs)),
        headers={"X-API-Key": "test-api-key"},
        raise_server_exceptions=False,
    )


def _client_with(v1_dirs, **overrides) -> TestClient:
    return TestClient(
        create_app(_settings(v1_dirs, **overrides)),
        headers={"X-API-Key": "test-api-key"},
        raise_server_exceptions=False,
    )


def _assert_envelope(body: dict) -> None:
    assert set(body) == {"data", "meta", "error"}
    assert set(body["meta"]) == {"as_of_date", "data_version", "rule_version", "request_id"}
    # The Sprint 2 envelope keys must not appear in v1.
    assert "run_id" not in body["meta"]
    assert "generated_at" not in body["meta"]


# --- happy paths ---------------------------------------------------------


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.smoke
def test_every_route_returns_the_canonical_envelope(client, route):
    response = client.get(f"/v1/customer/{VIP_CUSTOMER}/{route}")

    assert response.status_code == 200
    body = response.json()
    _assert_envelope(body)
    assert body["error"] is None
    assert body["meta"]["as_of_date"] == AS_OF_DATE
    assert body["meta"]["data_version"] == DATA_VERSION
    assert body["meta"]["rule_version"] == RULESET_VERSION
    assert body["meta"]["request_id"]


def test_summary_projects_all_three_snapshots(client):
    data = client.get(f"/v1/customer/{VIP_CUSTOMER}/summary").json()["data"]

    assert set(data) == {
        "customer_id", "display_name", "segment", "score",
        "favorite_hotel", "last_booking_date", "primary_recommendation",
    }
    assert data["display_name"] == "Yuki Tanaka"
    assert data["favorite_hotel"] == {"hotel_id": 10, "location": "Da Nang"}
    assert data["last_booking_date"] == "2026-07-20"
    assert data["primary_recommendation"] == {
        "code": "LUXURY_PACKAGE",
        "title": "Luxury Resort Package",
        "rule_id": "REC-VIP-001",
        "rule_version": RULESET_VERSION,
        "explanation": "Synthetic recommendation explanation for LUXURY_PACKAGE.",
    }


def test_insight_exposes_only_the_contract_profile_and_features(client):
    data = client.get(f"/v1/customer/{VIP_CUSTOMER}/insight").json()["data"]

    assert set(data) == {
        "customer_id", "profile", "features", "segment", "score",
        "as_of_date", "data_version", "rule_version",
    }
    assert set(data["profile"]) == {"customer_id", "display_name"}
    assert set(data["features"]) == {
        "booking_count", "total_revenue", "avg_spending",
        "last_booking_date", "days_since_last_booking",
    }
    assert set(data["score"]) == {
        "customer_score", "recency_score", "frequency_score", "monetary_score",
        "engagement_score", "score_basis", "formula_version",
    }
    assert data["score"]["engagement_score"] is None


def test_recommendation_returns_exactly_one_ranked_item(client):
    data = client.get(f"/v1/customer/{CHURN_CUSTOMER}/recommendation").json()["data"]

    assert set(data) == {"customer_id", "recommendations", "as_of_date", "data_version", "rule_version"}
    assert len(data["recommendations"]) == 1
    item = data["recommendations"][0]
    assert set(item) == {"rank", "code", "title", "rule_id", "rule_version", "evidence", "explanation"}
    assert item["rank"] == 1
    assert item["code"] == "WIN_BACK_OFFER"
    assert item["rule_id"] == "REC-CHURN-001"
    assert set(item["evidence"]) == {
        "outcome", "segment", "detail", "matched_conditions", "missing_features",
    }
    assert item["evidence"]["matched_conditions"][0] == {
        "field": "segment", "operator": "eq", "expected": "Churn Risk", "actual": "Churn Risk",
    }


@pytest.mark.parametrize("route", ("insight", "recommendation"))
def test_repeated_snapshot_metadata_matches_meta(client, route):
    body = client.get(f"/v1/customer/{VIP_CUSTOMER}/{route}").json()

    for field in ("as_of_date", "data_version", "rule_version"):
        assert body["data"][field] == body["meta"][field]


def test_summary_recommendation_rule_version_matches_meta(client):
    body = client.get(f"/v1/customer/{VIP_CUSTOMER}/summary").json()

    assert body["data"]["primary_recommendation"]["rule_version"] == body["meta"]["rule_version"]


def test_recommendation_item_rule_version_matches_meta(client):
    body = client.get(f"/v1/customer/{VIP_CUSTOMER}/recommendation").json()

    assert body["data"]["recommendations"][0]["rule_version"] == body["meta"]["rule_version"]


def test_fallback_customer_is_served_as_a_normal_recommendation(client):
    body = client.get(f"/v1/customer/{FALLBACK_CUSTOMER}/recommendation").json()
    item = body["data"]["recommendations"][0]

    assert body["error"] is None
    assert item["rule_id"] == "SYSTEM_FALLBACK"
    assert item["code"] == "GENERAL_OFFER"
    assert item["evidence"]["outcome"] == "NO_ELIGIBLE_RULE_MATCHED"
    assert item["evidence"]["matched_conditions"] == []


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(
            lambda row: row.__setitem__("rule_id", "REC-OTHER-001"),
            id="fallback_outcome_with_non_fallback_rule",
        ),
        pytest.param(
            lambda row: row["evidence"].__setitem__("outcome", "MATCHED"),
            id="fallback_rule_with_matched_outcome",
        ),
    ],
)
def test_fallback_rule_and_outcome_must_agree(client, v1_dirs, mutate):
    output_dir, report_dir = v1_dirs
    dataset_path, _report_path = _rec_paths(output_dir, report_dir)
    rows = _read(dataset_path)
    fallback_row = next(row for row in rows if row["customer_id"] == FALLBACK_CUSTOMER)
    mutate(fallback_row)
    _publish_recommendation(output_dir, report_dir, rows)

    response = client.get(f"/v1/customer/{FALLBACK_CUSTOMER}/recommendation")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


# --- version semantics ---------------------------------------------------


def test_segment_rule_version_comes_from_the_score_dataset(client):
    """The two rule versions are different contracts and must not be conflated."""
    body = client.get(f"/v1/customer/{VIP_CUSTOMER}/insight").json()

    assert body["data"]["segment"]["rule_version"] == RULE_VERSION
    assert body["data"]["segment"]["rule_id"] == "SEG_VIP"
    assert body["data"]["segment"]["explanation"] == "Synthetic VIP segmentation explanation."
    assert RULE_VERSION != RULESET_VERSION


@pytest.mark.parametrize("route", ROUTES)
def test_recommendation_rule_version_is_the_active_ruleset_everywhere(client, route):
    body = client.get(f"/v1/customer/{VIP_CUSTOMER}/{route}").json()
    data = body["data"]

    assert body["meta"]["rule_version"] == RULESET_VERSION
    if route == "insight":
        assert data["rule_version"] == RULESET_VERSION
    if route == "recommendation":
        assert data["rule_version"] == RULESET_VERSION
        assert data["recommendations"][0]["rule_version"] == RULESET_VERSION
    if route == "summary":
        assert data["primary_recommendation"]["rule_version"] == RULESET_VERSION


# --- request_id ----------------------------------------------------------


@pytest.mark.parametrize("route", ROUTES)
def test_request_id_is_unique_per_request(client, route):
    first = client.get(f"/v1/customer/{VIP_CUSTOMER}/{route}").json()["meta"]["request_id"]
    second = client.get(f"/v1/customer/{VIP_CUSTOMER}/{route}").json()["meta"]["request_id"]

    assert first != second


@pytest.mark.parametrize(
    ("path", "expected_status"),
    [
        (f"/v1/customer/abc/summary", 400),
        (f"/v1/customer/{UNKNOWN_CUSTOMER}/summary", 404),
        (f"/v1/customer/{NO_RECOMMENDATION_CUSTOMER}/summary", 409),
    ],
)
def test_error_carries_the_same_request_id_as_meta(client, path, expected_status):
    response = client.get(path)
    body = response.json()

    assert response.status_code == expected_status
    _assert_envelope(body)
    assert body["data"] is None
    assert body["error"]["request_id"] == body["meta"]["request_id"]
    assert body["error"]["message"]


# --- error mapping -------------------------------------------------------


@pytest.mark.parametrize("raw_id", ["abc", "0", "-1", "1.5", "١٢٣", " 1", "01", "1e3", "+1"])
def test_invalid_customer_id_is_400(client, raw_id):
    """Every id that reaches the route but fails ^[1-9][0-9]*$ is a v1 400.

    One route carries the id classes. All three handlers pass the raw path segment
    to the same _parse_customer_id through the same _respond, and rejection happens
    before any projection runs, so the classes cannot behave differently per route.
    That the guard is wired into each route is asserted separately below.
    """
    response = client.get(f"/v1/customer/{raw_id}/summary")

    assert response.status_code == 400
    body = response.json()
    _assert_envelope(body)
    assert body["error"]["code"] == "INVALID_CUSTOMER_ID"


@pytest.mark.parametrize("route", ROUTES)
def test_every_route_rejects_an_invalid_customer_id(client, route):
    """The id guard is reachable on all three routes, not only the one above."""
    response = client.get(f"/v1/customer/abc/{route}")

    assert response.status_code == 400
    body = response.json()
    _assert_envelope(body)
    assert body["error"]["code"] == "INVALID_CUSTOMER_ID"


@pytest.mark.parametrize("route", ROUTES)
def test_empty_id_never_reaches_the_v1_route(client, route):
    """An empty path segment is a routing miss, not a path-parameter failure.

    Documented rather than asserted as a v1 error: the request never reaches a v1
    handler, so it cannot carry the v1 envelope. If a v1 response is ever required
    here it needs a dedicated route, which is a contract decision, not a fix.
    """
    response = client.get(f"/v1/customer//{route}")

    assert response.status_code == 404
    assert "error" not in response.json()


@pytest.mark.parametrize("route", ROUTES)
def test_unknown_customer_is_404(client, route):
    response = client.get(f"/v1/customer/{UNKNOWN_CUSTOMER}/{route}")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "CUSTOMER_NOT_FOUND"
    assert response.json()["error"]["customer_id"] == UNKNOWN_CUSTOMER


@pytest.mark.parametrize("route", ROUTES)
def test_quarantined_customer_is_404(client, route):
    response = client.get(f"/v1/customer/{QUARANTINED_CUSTOMER}/{route}")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "CUSTOMER_NOT_FOUND"


@pytest.mark.parametrize("route", ROUTES)
def test_customer_without_a_recommendation_row_is_409(client, route):
    response = client.get(f"/v1/customer/{NO_RECOMMENDATION_CUSTOMER}/{route}")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DATA_NOT_READY"
    assert response.json()["error"]["customer_id"] == NO_RECOMMENDATION_CUSTOMER


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize(
    "unset",
    ["score_dataset_run_id", "recommendation_dataset_run_id"],
)
def test_unknown_customer_is_404_even_when_downstream_is_not_ready(v1_dirs, unset, route):
    """Existence is decided by the source snapshot, not by run readiness.

    Resolving readiness first would answer 409 for a customer that does not exist,
    telling Team C to retry a call that can never succeed.
    """
    client = _client_with(v1_dirs, **{unset: None})

    response = client.get(f"/v1/customer/{UNKNOWN_CUSTOMER}/{route}")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "CUSTOMER_NOT_FOUND"


@pytest.mark.parametrize("route", ROUTES)
def test_quarantined_customer_is_404_even_when_downstream_is_not_ready(v1_dirs, route):
    client = _client_with(v1_dirs, recommendation_dataset_run_id=None)

    response = client.get(f"/v1/customer/{QUARANTINED_CUSTOMER}/{route}")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "CUSTOMER_NOT_FOUND"


@pytest.mark.parametrize(
    "unset",
    ["source_run_id", "score_dataset_run_id", "recommendation_dataset_run_id"],
)
def test_unconfigured_run_is_409(v1_dirs, unset):
    client = _client_with(v1_dirs, **{unset: None})
    response = client.get(f"/v1/customer/{VIP_CUSTOMER}/summary")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DATA_NOT_READY"


def test_unpublished_recommendation_run_is_409(v1_dirs):
    client = _client_with(v1_dirs, recommendation_dataset_run_id="never-published")
    response = client.get(f"/v1/customer/{VIP_CUSTOMER}/summary")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DATA_NOT_READY"


# --- artifact corruption -> 500 ------------------------------------------


def test_missing_recommendation_report_is_500(client, v1_dirs):
    _dataset_path, report_path = _rec_paths(*v1_dirs)
    report_path.unlink()

    response = client.get(f"/v1/customer/{VIP_CUSTOMER}/summary")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


def test_corrupt_recommendation_json_is_500(client, v1_dirs):
    dataset_path, _report_path = _rec_paths(*v1_dirs)
    dataset_path.write_text("{not json", encoding="utf-8")

    response = client.get(f"/v1/customer/{VIP_CUSTOMER}/summary")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


def test_tampered_recommendation_dataset_fails_its_checksum(client, v1_dirs):
    dataset_path, _report_path = _rec_paths(*v1_dirs)
    rows = _read(dataset_path)
    rows[0]["recommendation_code"] = "TAMPERED_OFFER"
    _write(dataset_path, rows)

    response = client.get(f"/v1/customer/{VIP_CUSTOMER}/recommendation")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(lambda r: r.__setitem__("status", "REJECTED"), id="status"),
        pytest.param(lambda r: r.__setitem__("run_id", "other-run"), id="run_id"),
        pytest.param(lambda r: r.__setitem__("dataset_path", "sprint3/other/x.json"), id="dataset_path"),
        pytest.param(lambda r: r.__setitem__("dataset_checksum", "0" * 64), id="checksum"),
        pytest.param(lambda r: r.__setitem__("output_count", 99), id="output_count"),
        pytest.param(lambda r: r.pop("dataset_checksum"), id="missing_checksum"),
    ],
)
def test_broken_recommendation_report_is_500(client, v1_dirs, mutate):
    _dataset_path, report_path = _rec_paths(*v1_dirs)
    report = _read(report_path)
    mutate(report[0])
    _write(report_path, report)

    response = client.get(f"/v1/customer/{VIP_CUSTOMER}/summary")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(lambda rows: rows[0].__setitem__("rank", 2), id="rank"),
        pytest.param(lambda rows: rows[0].__setitem__("run_id", "other-run"), id="row_run_id"),
        pytest.param(lambda rows: rows[0]["evidence"].pop("missing_features"), id="evidence_missing_field"),
        pytest.param(lambda rows: rows[0]["evidence"].__setitem__("extra", 1), id="evidence_extra_field"),
        pytest.param(lambda rows: rows[0].__setitem__("as_of_date", "2026-01-01"), id="mixed_as_of_date"),
        pytest.param(lambda rows: rows[0].__setitem__("rule_version", "9.9"), id="mixed_rule_version"),
        pytest.param(lambda rows: rows.append(dict(rows[0])), id="duplicate_customer_id"),
    ],
)
def test_invalid_recommendation_rows_are_500(client, v1_dirs, mutate):
    output_dir, report_dir = v1_dirs
    dataset_path, _report_path = _rec_paths(output_dir, report_dir)
    rows = _read(dataset_path)
    mutate(rows)
    _publish_recommendation(output_dir, report_dir, rows)

    response = client.get(f"/v1/customer/{VIP_CUSTOMER}/summary")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(
            lambda rows: rows[0]["evidence"].__setitem__("outcome", "UNREVIEWED_OUTCOME"),
            id="outcome_outside_enum",
        ),
        pytest.param(
            lambda rows: rows[0]["evidence"].__setitem__("segment", "Some Other Segment"),
            id="evidence_segment_disagrees_with_row",
        ),
        pytest.param(
            lambda rows: rows[0]["evidence"].__setitem__("detail", ""),
            id="empty_detail",
        ),
        pytest.param(
            lambda rows: rows[0]["evidence"]["matched_conditions"][0].__setitem__("operator", "gte"),
            id="operator_outside_enum",
        ),
        pytest.param(
            lambda rows: rows[0]["evidence"]["matched_conditions"][0].pop("actual"),
            id="matched_condition_missing_field",
        ),
        pytest.param(
            lambda rows: rows[0]["evidence"].__setitem__("missing_features", [1, 2]),
            id="missing_features_not_strings",
        ),
        pytest.param(
            lambda rows: rows[0].__setitem__("segment", ""),
            id="empty_row_segment",
        ),
    ],
)
def test_evidence_outside_the_published_schema_is_500(client, v1_dirs, mutate):
    """A value outside the OpenAPI enum would be served verbatim on a 200."""
    output_dir, report_dir = v1_dirs
    dataset_path, _report_path = _rec_paths(output_dir, report_dir)
    rows = _read(dataset_path)
    mutate(rows)
    _publish_recommendation(output_dir, report_dir, rows)

    response = client.get(f"/v1/customer/{VIP_CUSTOMER}/recommendation")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


@pytest.mark.parametrize("field", ["as_of_date", "data_version", "rule_version"])
def test_report_disagreeing_with_its_rows_is_500(client, v1_dirs, field):
    """Report and dataset must identify the same batch and the same ruleset."""
    output_dir, report_dir = v1_dirs
    dataset_path, _report_path = _rec_paths(output_dir, report_dir)
    rows = _read(dataset_path)
    for row in rows:
        row[field] = "9.9" if field == "rule_version" else "2026-01-01" if field == "as_of_date" else "sprint0"
    _publish_recommendation(output_dir, report_dir, rows, **{field: AS_OF_DATE if field == "as_of_date" else DATA_VERSION if field == "data_version" else RULESET_VERSION})

    response = client.get(f"/v1/customer/{VIP_CUSTOMER}/summary")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


def test_orphan_recommendation_row_condemns_the_whole_artifact(client, v1_dirs):
    """A row the score run cannot account for is corruption, not a per-customer state.

    The request below is for a completely healthy customer: membership is an
    artifact-wide gate, so an orphan row anywhere makes every v1 route on that run
    fail rather than quietly serving the rows that happen to look fine.
    """
    output_dir, report_dir = v1_dirs
    dataset_path, _report_path = _rec_paths(output_dir, report_dir)
    rows = _read(dataset_path)
    rows.append(
        _recommendation_row(777, "VIP", "LUXURY_PACKAGE", "Luxury Resort Package", "REC-VIP-001")
    )
    _publish_recommendation(output_dir, report_dir, rows)

    response = client.get(f"/v1/customer/{VIP_CUSTOMER}/summary")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


@pytest.mark.parametrize("route", ROUTES)
def test_orphan_recommendation_row_fails_every_route(client, v1_dirs, route):
    output_dir, report_dir = v1_dirs
    dataset_path, _report_path = _rec_paths(output_dir, report_dir)
    rows = _read(dataset_path)
    rows.append(
        _recommendation_row(777, "Churn Risk", "WIN_BACK_OFFER", "Win-back Offer", "REC-CHURN-001")
    )
    _publish_recommendation(output_dir, report_dir, rows)

    response = client.get(f"/v1/customer/{CHURN_CUSTOMER}/{route}")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


def test_recommendation_segment_disagreeing_with_score_is_500(client, v1_dirs):
    """The offer was chosen for a segment the score run describes differently."""
    output_dir, report_dir = v1_dirs
    dataset_path, _report_path = _rec_paths(output_dir, report_dir)
    rows = _read(dataset_path)
    rows[0]["segment"] = "Inactive"
    rows[0]["evidence"]["segment"] = "Inactive"
    rows[0]["evidence"]["matched_conditions"] = []
    _publish_recommendation(output_dir, report_dir, rows)

    response = client.get(f"/v1/customer/{VIP_CUSTOMER}/summary")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("source_run_id", "a-different-source-run"),
        ("score_dataset_run_id", "a-different-score-run"),
    ],
)
def test_recommendation_from_another_lineage_is_500(client, v1_dirs, field, value):
    output_dir, report_dir = v1_dirs
    dataset_path, _report_path = _rec_paths(output_dir, report_dir)
    _publish_recommendation(output_dir, report_dir, _read(dataset_path), **{field: value})

    response = client.get(f"/v1/customer/{VIP_CUSTOMER}/summary")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


def test_recommendation_from_another_snapshot_date_is_500(client, v1_dirs):
    """Rows are internally consistent but describe a different batch than Source/Score."""
    output_dir, report_dir = v1_dirs
    dataset_path, _report_path = _rec_paths(output_dir, report_dir)
    rows = _read(dataset_path)
    for row in rows:
        row["as_of_date"] = "2026-01-01"
    _publish_recommendation(output_dir, report_dir, rows)

    response = client.get(f"/v1/customer/{VIP_CUSTOMER}/summary")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


def test_corrupt_source_artifact_is_500_not_409(v1_dirs):
    """A file that exists but cannot be read is corruption, not a not-ready run."""
    output_dir, report_dir = v1_dirs
    (output_dir / SOURCE_RUN_ID / "customer_feature_dataset.json").write_text("{not json", encoding="utf-8")
    client = _client_with(v1_dirs)

    response = client.get(f"/v1/customer/{VIP_CUSTOMER}/summary")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(lambda profile: profile.__setitem__("name", None), id="null_name"),
        pytest.param(lambda profile: profile.pop("name"), id="missing_name"),
    ],
)
def test_summary_rejects_invalid_profile_name(v1_dirs, mutate):
    output_dir, report_dir = v1_dirs
    profile_path = output_dir / SOURCE_RUN_ID / "customer_dataset.json"
    profiles = _read(profile_path)
    mutate(profiles[0])
    _write(profile_path, profiles)

    client = _client_with(v1_dirs)
    response = client.get(f"/v1/customer/{VIP_CUSTOMER}/summary")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


def test_corrupt_score_artifact_is_500_not_409(v1_dirs):
    output_dir, _report_dir = v1_dirs
    (output_dir / "sprint2" / SCORE_RUN_ID / "customer_score_dataset.json").write_text("{no", encoding="utf-8")
    client = _client_with(v1_dirs)

    response = client.get(f"/v1/customer/{VIP_CUSTOMER}/summary")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


# --- closed error enum ---------------------------------------------------


@pytest.mark.parametrize(
    "scenario",
    ["ok", "bad_id", "unknown", "no_row", "unset_score", "corrupt_report"],
)
def test_no_code_outside_the_v1_enum_ever_escapes(v1_dirs, scenario):
    """SCORE_NOT_READY in particular must never surface on a v1 route."""
    if scenario == "unset_score":
        client = _client_with(v1_dirs, score_dataset_run_id=None)
        path = f"/v1/customer/{VIP_CUSTOMER}/summary"
    elif scenario == "corrupt_report":
        _dataset_path, report_path = _rec_paths(*v1_dirs)
        report_path.write_text("{not json", encoding="utf-8")
        client = _client_with(v1_dirs)
        path = f"/v1/customer/{VIP_CUSTOMER}/summary"
    else:
        client = _client_with(v1_dirs)
        path = {
            "ok": f"/v1/customer/{VIP_CUSTOMER}/summary",
            "bad_id": "/v1/customer/abc/summary",
            "unknown": f"/v1/customer/{UNKNOWN_CUSTOMER}/summary",
            "no_row": f"/v1/customer/{NO_RECOMMENDATION_CUSTOMER}/summary",
        }[scenario]

    body = client.get(path).json()
    error = body["error"]

    if error is not None:
        assert error["code"] in ERROR_STATUS_V1
        assert error["code"] != "SCORE_NOT_READY"


# --- PII -----------------------------------------------------------------


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize(
    "customer_id",
    [VIP_CUSTOMER, UNKNOWN_CUSTOMER, QUARANTINED_CUSTOMER, NO_RECOMMENDATION_CUSTOMER],
)
def test_no_pii_in_any_v1_payload(client, route, customer_id):
    payload = client.get(f"/v1/customer/{customer_id}/{route}").text

    for leaked in ("@seed.internal", "0910000", "1992-09-30", "Japanese", "female",
                   "nationality", "birthday", "\"name\"", "created_at", "updated_at"):
        assert leaked not in payload


# --- Sprint 2 regression -------------------------------------------------


def test_sprint2_routes_keep_their_own_envelope(client):
    body = client.get(f"/customer/{VIP_CUSTOMER}/profile").json()

    assert set(body) == {"data", "meta", "error"}
    assert "generated_at" in body["meta"]
    assert "run_id" in body["meta"]
    assert "request_id" not in body["meta"]


def test_sprint2_error_enum_is_unchanged(v1_dirs):
    """Sprint 2 still answers SCORE_NOT_READY; only v1 translates it."""
    client = _client_with(v1_dirs, score_dataset_run_id=None)

    response = client.get(f"/customer/{VIP_CUSTOMER}/segment")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "SCORE_NOT_READY"


def test_health_and_segments_are_untouched(client):
    assert client.get("/health").status_code == 200
    assert client.get("/segments").status_code == 200


# --- generated schema ----------------------------------------------------


def test_v1_routes_are_absent_from_the_generated_openapi(client):
    """Only team-c-api-contract/openapi.yaml is canonical.

    A schema inferred from these handlers would advertise 200/422 with an empty
    body schema -- a second, contradicting OpenAPI document. Publishing Swagger
    that matches the canonical file is S3-ANL-03's job.
    """
    spec = client.get("/openapi.json").json()

    assert not [path for path in spec["paths"] if path.startswith("/v1/")]
    # Sprint 2 routes stay documented exactly as before.
    assert "/customer/{id}/profile" in spec["paths"]
    assert "/segments" in spec["paths"]
