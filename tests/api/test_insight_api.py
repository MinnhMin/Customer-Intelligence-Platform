import json

import pytest
from fastapi.testclient import TestClient

from customer_intelligence.api.app import create_app
from customer_intelligence.config import Settings
from customer_intelligence.storage.snapshots import checksum_file

# Sprint 2 Insight API over TestClient.
pytestmark = pytest.mark.integration_api

_SEGMENTS = {"VIP", "High Value", "Potential", "New Customer", "Inactive", "Churn Risk"}


@pytest.fixture
def client(ready_settings) -> TestClient:
    return TestClient(create_app(ready_settings), headers={"X-API-Key": "test-api-key"})


def _client_with(ready_settings, **overrides) -> TestClient:
    kwargs = dict(
        output_dir=ready_settings.output_dir,
        report_dir=ready_settings.report_dir,
        source_run_id=ready_settings.source_run_id,
        score_dataset_run_id=ready_settings.score_dataset_run_id,
        customer_intelligence_api_key=ready_settings.customer_intelligence_api_key,
    )
    kwargs.update(overrides)
    return TestClient(
        create_app(Settings(**kwargs)),
        headers={"X-API-Key": "test-api-key"},
    )


def _assert_envelope(body):
    assert set(body) == {"data", "meta", "error"}
    assert "generated_at" in body["meta"]


# --- /customers ---

def test_customers_returns_all_canonical_profile_ids_in_order(client, sids):
    response = client.get("/customers")

    assert response.status_code == 200
    body = response.json()
    _assert_envelope(body)
    assert body["error"] is None
    assert body["data"] == {
        "customer_ids": [
            sids.scored,
            sids.scored_zero,
            sids.quarantined,
            sids.profile_only,
        ]
    }
    assert body["meta"]["as_of_date"] == sids.as_of_date
    assert body["meta"]["data_version"] == sids.data_version
    assert body["meta"]["run_id"] == sids.source_run_id


def test_customers_does_not_depend_on_score_dataset(ready_settings, sids):
    client = _client_with(ready_settings, score_dataset_run_id=None)

    response = client.get("/customers")

    assert response.status_code == 200
    assert response.json()["data"] == {
        "customer_ids": [
            sids.scored,
            sids.scored_zero,
            sids.quarantined,
            sids.profile_only,
        ]
    }


def test_customers_returns_500_when_source_is_unavailable(ready_settings):
    client = _client_with(ready_settings, source_run_id=None)

    response = client.get("/customers")

    assert response.status_code == 500
    body = response.json()
    assert body["data"] is None
    assert body["error"]["code"] == "INTERNAL_ERROR"
    assert body["meta"]["run_id"] is None


# --- /segments ---

def test_segments_returns_six_official_segments(client, sids):
    response = client.get("/segments")
    assert response.status_code == 200
    body = response.json()
    _assert_envelope(body)
    assert body["error"] is None

    segments = body["data"]["segments"]
    assert [s["segment"] for s in segments] == [
        "Churn Risk", "VIP", "High Value", "New Customer", "Inactive", "Potential",
    ]
    assert [s["precedence_rank"] for s in segments] == [1, 2, 3, 4, 5, 6]
    assert [s for s in segments if s["is_fallback"]] == [segments[-1]]
    assert body["meta"]["segment_catalog_version"] == "s2-segmentation-draft-v1"
    # A 200 must carry valid snapshot metadata, never null.
    assert body["meta"]["as_of_date"] == sids.as_of_date
    assert body["meta"]["data_version"] == sids.data_version


def test_segments_available_without_score_dataset(ready_settings, sids):
    client = _client_with(ready_settings, score_dataset_run_id=None)
    response = client.get("/segments")
    assert response.status_code == 200
    assert response.json()["meta"]["as_of_date"] == sids.as_of_date


def test_segments_500_when_source_unavailable(ready_settings):
    client = _client_with(ready_settings, source_run_id=None)
    response = client.get("/segments")
    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "INTERNAL_ERROR"
    assert body["meta"]["segment_catalog_version"] is None


# --- /customer/{id}/profile ---

def test_profile_available_hides_pii(client, sids):
    response = client.get(f"/customer/{sids.scored}/profile")
    assert response.status_code == 200
    body = response.json()
    _assert_envelope(body)

    assert body["data"]["feature_availability"] == "AVAILABLE"
    profile = body["data"]["profile"]
    assert set(profile) == {"customer_id", "name", "gender", "nationality", "created_at", "updated_at"}
    assert body["data"]["features"]["booking_count"] == 5
    assert body["meta"]["run_id"] == sids.source_run_id
    # PII must never appear anywhere in the payload.
    assert "email" not in response.text
    assert "phone" not in response.text
    assert "birthday" not in response.text


def test_profile_quarantined_marks_features_unavailable(client, sids):
    response = client.get(f"/customer/{sids.quarantined}/profile")
    assert response.status_code == 200
    body = response.json()
    assert body["data"]["feature_availability"] == "UNAVAILABLE_PREVALIDATION"
    assert body["data"]["features"] is None
    assert body["data"]["profile"]["customer_id"] == sids.quarantined


def test_profile_does_not_depend_on_score_dataset(ready_settings, sids):
    client = _client_with(ready_settings, score_dataset_run_id=None)
    response = client.get(f"/customer/{sids.scored}/profile")
    assert response.status_code == 200  # never 409
    assert response.json()["data"]["feature_availability"] == "AVAILABLE"


def test_profile_500_when_source_unavailable(ready_settings, sids):
    client = _client_with(ready_settings, source_run_id=None)
    response = client.get(f"/customer/{sids.scored}/profile")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


def test_profile_unknown_customer_404(client, sids):
    response = client.get(f"/customer/{sids.unknown}/profile")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "CUSTOMER_NOT_FOUND"
    assert body["error"]["customer_id"] == sids.unknown
    assert body["data"] is None


@pytest.mark.parametrize("bad_id", ["abc", "-3", "1.5", "0", "\u00b2"])
def test_invalid_id_400(client, bad_id):
    response = client.get(f"/customer/{bad_id}/profile")
    assert response.status_code == 400
    body = response.json()
    assert body["error"]["code"] == "INVALID_CUSTOMER_ID"
    assert body["error"]["customer_id"] is None


# --- /customer/{id}/segment ---

def test_segment_success(client, sids):
    response = client.get(f"/customer/{sids.scored}/segment")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["segment"] in _SEGMENTS
    assert data["rule_version"] == "s2-segmentation-draft-v1"
    assert set(data) == {
        "customer_id", "segment", "customer_score", "secondary_flags", "rule_id",
        "rule_version", "explanation", "as_of_date", "data_version",
    }
    assert response.json()["meta"]["run_id"] == sids.final_run_id


def test_segment_includes_customer_score(client, sids):
    """/segment echoes the total customer_score (int 0..100) from the same score row /score
    reads -- headline score without a second call, no R/F/M breakdown leaking in."""
    segment = client.get(f"/customer/{sids.scored}/segment").json()["data"]
    score = client.get(f"/customer/{sids.scored}/score").json()["data"]

    assert isinstance(segment["customer_score"], int)
    assert 0 <= segment["customer_score"] <= 100
    # Same value as /score for the same customer, straight from one Score Dataset row.
    assert segment["customer_score"] == score["customer_score"]
    # /segment stays segment + total score; the breakdown remains exclusive to /score.
    assert "recency_score" not in segment
    assert "engagement_score" not in segment


def test_segment_zero_customer_score(client, sids):
    """A zero total is a real value, not a missing field -- /segment must surface it."""
    data = client.get(f"/customer/{sids.scored_zero}/segment").json()["data"]
    assert data["customer_score"] == 0


def test_segment_quarantined_is_404_not_potential(client, sids):
    response = client.get(f"/customer/{sids.quarantined}/segment")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "CUSTOMER_NOT_FOUND"


def test_segment_profile_only_customer_409(client, sids):
    response = client.get(f"/customer/{sids.profile_only}/segment")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "SCORE_NOT_READY"


# --- /customer/{id}/score ---

def test_score_success_is_rfm_only(client, sids):
    response = client.get(f"/customer/{sids.scored}/score")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["engagement_score"] is None
    assert data["score_basis"] == "RFM_ONLY"
    assert data["active_components"] == ["R", "F", "M"]
    assert data["formula_version"] == "sprint2-score-rfm-v1"
    assert isinstance(data["customer_score"], int) and 0 <= data["customer_score"] <= 100


def test_score_zero_customer_success(client, sids):
    response = client.get(f"/customer/{sids.scored_zero}/score")
    assert response.status_code == 200
    assert response.json()["data"]["customer_score"] == 0


def test_score_quarantined_is_404(client, sids):
    response = client.get(f"/customer/{sids.quarantined}/score")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "CUSTOMER_NOT_FOUND"


def test_score_profile_only_customer_409(client, sids):
    response = client.get(f"/customer/{sids.profile_only}/score")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "SCORE_NOT_READY"


def test_score_unknown_customer_404(client, sids):
    response = client.get(f"/customer/{sids.unknown}/score")
    assert response.status_code == 404


# --- readiness / failure modes ---

def test_valid_customer_409_when_score_dataset_unconfigured(ready_settings, sids):
    client = _client_with(ready_settings, score_dataset_run_id=None)
    for endpoint in ("segment", "score"):
        response = client.get(f"/customer/{sids.scored}/{endpoint}")
        assert response.status_code == 409, endpoint
        body = response.json()
        assert body["error"]["code"] == "SCORE_NOT_READY"
        assert body["meta"]["run_id"] is None


def test_lineage_mismatch_returns_500(ready_settings, sids):
    report_path = ready_settings.report_dir / "sprint2" / sids.final_run_id / "score_dataset_result.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))[0]
    report["source_run_id"] = "wrong-source"  # score run built on a different snapshot
    report_path.write_text(json.dumps([report]), encoding="utf-8")

    client = TestClient(create_app(ready_settings), headers={"X-API-Key": "test-api-key"})
    for endpoint in ("segment", "score"):
        response = client.get(f"/customer/{sids.scored}/{endpoint}")
        assert response.status_code == 500, endpoint
        assert response.json()["error"]["code"] == "INTERNAL_ERROR"


def test_corrupt_score_dataset_returns_500(ready_settings, sids):
    dataset = ready_settings.output_dir / "sprint2" / sids.final_run_id / "customer_score_dataset.json"
    dataset.write_text("{ broken", encoding="utf-8")
    client = TestClient(create_app(ready_settings), headers={"X-API-Key": "test-api-key"})
    response = client.get(f"/customer/{sids.scored}/score")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


def test_invalid_score_dataset_value_returns_500(ready_settings, sids):
    dataset = ready_settings.output_dir / "sprint2" / sids.final_run_id / "customer_score_dataset.json"
    records = json.loads(dataset.read_text(encoding="utf-8"))
    records[0]["customer_score"] = "83"
    dataset.write_text(json.dumps(records), encoding="utf-8")

    report_path = ready_settings.report_dir / "sprint2" / sids.final_run_id / "score_dataset_result.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))[0]
    report["dataset_checksum"] = checksum_file(dataset)
    report_path.write_text(json.dumps([report]), encoding="utf-8")

    client = TestClient(create_app(ready_settings), headers={"X-API-Key": "test-api-key"})
    for endpoint in ("segment", "score"):
        response = client.get(f"/customer/{sids.scored}/{endpoint}")
        assert response.status_code == 500, endpoint
        assert response.json()["error"]["code"] == "INTERNAL_ERROR"


def test_health_ok(client):
    assert client.get("/health").json() == {"status": "ok"}
