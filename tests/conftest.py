"""Shared synthetic fixtures for the Customer Insight API tests (S2-ANL-02).

All data here is PII-free and generated on a tmp_path; no real artifact from
`data/` is used or committed.
"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from customer_intelligence.config import Settings
from customer_intelligence.storage.snapshots import checksum_file

SOURCE_RUN_ID = "source-run-test"
FINAL_RUN_ID = "score-run-test"
RECOMMENDATION_RUN_ID = "recommendation-run-test"
AS_OF_DATE = "2026-07-23"
DATA_VERSION = "sprint1"

# Customer roles in the synthetic snapshot:
#   1001 scored + feature-available, 1002 scored (booking_count 0),
#   1003 quarantined (feature row fails pre-validation via negative revenue),
#   1004 eligible source customer with no Score Dataset row (profile-only).
SCORED_CUSTOMER = 1001
SCORED_ZERO_CUSTOMER = 1002
QUARANTINED_CUSTOMER = 1003
PROFILE_ONLY_CUSTOMER = 1004
UNKNOWN_CUSTOMER = 999999


def _profile(customer_id: int, name: str) -> dict:
    # Includes PII (email/phone/birthday) on purpose so tests can assert it never leaks.
    return {
        "customer_id": customer_id,
        "name": name,
        "email": f"user{customer_id}@seed.internal",
        "phone": f"09100000{customer_id:02d}",
        "gender": None,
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


def _score_row(customer_id: int, segment: str, rule_id: str, r: int, f: int, m: int, score: int) -> dict:
    return {
        "run_id": FINAL_RUN_ID,
        "customer_id": customer_id,
        "segment": segment,
        "rule_id": rule_id,
        "rule_version": "s2-segmentation-draft-v1",
        "secondary_flags": [],
        "explanation": f"Synthetic {segment} row for tests.",
        "as_of_date": AS_OF_DATE,
        "data_version": DATA_VERSION,
        "recency_score": r,
        "frequency_score": f,
        "monetary_score": m,
        "engagement_score": None,
        "customer_score": score,
        "score_basis": "RFM_ONLY",
        "active_components": ["R", "F", "M"],
        "formula_version": "sprint2-score-rfm-v1",
    }


def _write(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")


def _build_snapshot(output_dir: Path, report_dir: Path) -> None:
    source_dir = output_dir / SOURCE_RUN_ID
    _write(source_dir / "customer_dataset.json", [
        _profile(SCORED_CUSTOMER, "Yuki Tanaka"),
        _profile(SCORED_ZERO_CUSTOMER, "Mai Nguyen"),
        _profile(QUARANTINED_CUSTOMER, "Bad Row"),
        _profile(PROFILE_ONLY_CUSTOMER, "Late Comer"),
    ])
    _write(source_dir / "customer_feature_dataset.json", [
        _feature(SCORED_CUSTOMER),
        _feature(
            SCORED_ZERO_CUSTOMER,
            booking_count=0,
            total_revenue="0",
            avg_spending=None,
            first_booking_date=None,
            last_booking_date=None,
            days_since_last_booking=None,
            favorite_hotel_id=None,
            favorite_location=None,
        ),
        _feature(PROFILE_ONLY_CUSTOMER),
        # No feature row for QUARANTINED_CUSTOMER: it never passed pre-validation.
    ])

    dataset_path = output_dir / "sprint2" / FINAL_RUN_ID / "customer_score_dataset.json"
    _write(dataset_path, [
        _score_row(SCORED_CUSTOMER, "VIP", "SEG_VIP", 5, 4, 4, 83),
        _score_row(SCORED_ZERO_CUSTOMER, "Potential", "SEG_POTENTIAL_FALLBACK", 1, 1, 1, 0),
    ])
    _write(report_dir / "sprint2" / FINAL_RUN_ID / "score_dataset_result.json", [{
        "run_id": FINAL_RUN_ID,
        "source_run_id": SOURCE_RUN_ID,
        "status": "COMPLETE",
        "dataset_path": f"sprint2/{FINAL_RUN_ID}/customer_score_dataset.json",
        "dataset_checksum": checksum_file(dataset_path),
        "valid_count": 2,
        "quarantined_count": 1,
    }])


def _recommendation_row(customer_id: int, segment: str, code: str, title: str, rule_id: str) -> dict:
    return {
        "run_id": RECOMMENDATION_RUN_ID,
        "customer_id": customer_id,
        "segment": segment,
        "secondary_flags": [],
        "segmentation_rule_id": f"SEG_{segment.upper().replace(' ', '_')}",
        "segmentation_rule_version": "s2-segmentation-draft-v1",
        "customer_score": 83,
        "recency_score": 5,
        "frequency_score": 4,
        "monetary_score": 4,
        "formula_version": "sprint2-score-rfm-v1",
        "recommendation_code": code,
        "recommendation_title": title,
        "rank": 1,
        "rule_id": rule_id,
        "rule_version": "1.0",
        "as_of_date": AS_OF_DATE,
        "data_version": DATA_VERSION,
        "evidence": {
            "outcome": "MATCHED",
            "segment": segment,
            "detail": f"Rule {rule_id} matched customer.",
            "matched_conditions": [
                {"field": "segment", "operator": "eq", "expected": segment, "actual": segment}
            ],
            "missing_features": [],
        },
        "explanation": f"Synthetic recommendation explanation for {code}.",
    }


def _build_recommendation(output_dir: Path, report_dir: Path) -> None:
    """The Sprint 3 layer on top of _build_snapshot, so the same snapshot serves /v1 too."""
    dataset_path = output_dir / "sprint3" / RECOMMENDATION_RUN_ID / "customer_recommendation_dataset.json"
    _write(dataset_path, [
        _recommendation_row(SCORED_CUSTOMER, "VIP", "LUXURY_PACKAGE", "Luxury Resort Package", "REC-VIP-001"),
    ])
    _write(report_dir / "sprint3" / RECOMMENDATION_RUN_ID / "recommendation_dataset_result.json", [{
        "run_id": RECOMMENDATION_RUN_ID,
        "source_run_id": SOURCE_RUN_ID,
        "score_dataset_run_id": FINAL_RUN_ID,
        "prevalidation_run_id": "prevalidation-run-test",
        "status": "COMPLETE",
        "as_of_date": AS_OF_DATE,
        "data_version": DATA_VERSION,
        "rule_version": "1.0",
        "ruleset_checksum": "synthetic-ruleset-checksum",
        "input_valid_count": 1,
        "output_count": 1,
        "quarantined_count": 0,
        "churn_or_inactive_missing_recency_count": 0,
        "reconciliation": {"input_partition_balanced": True, "fallback_invariant": "APPLIED"},
        "dataset_path": f"sprint3/{RECOMMENDATION_RUN_ID}/customer_recommendation_dataset.json",
        "dataset_checksum": checksum_file(dataset_path),
    }])


@pytest.fixture
def publishable_snapshot_dirs(tmp_path: Path) -> tuple[Path, Path]:
    """One workspace holding all three sprints, laid out the way the publisher expects.

    Sprint 1 and 2 come from the same builder the API tests use; only the Sprint 3 layer is
    added here. The directory names matter: the publish whitelist resolves `output/...` and
    `reports/...` relative to their shared parent.
    """
    output_dir = tmp_path / "output"
    report_dir = tmp_path / "reports"
    _build_snapshot(output_dir, report_dir)
    _build_recommendation(output_dir, report_dir)
    return output_dir, report_dir


@pytest.fixture
def snapshot_dirs(tmp_path: Path) -> tuple[Path, Path]:
    output_dir = tmp_path / "output"
    report_dir = tmp_path / "reports"
    _build_snapshot(output_dir, report_dir)
    return output_dir, report_dir


@pytest.fixture
def ready_settings(snapshot_dirs) -> Settings:
    output_dir, report_dir = snapshot_dirs
    return Settings(
        output_dir=output_dir,
        report_dir=report_dir,
        source_run_id=SOURCE_RUN_ID,
        score_dataset_run_id=FINAL_RUN_ID,
        customer_intelligence_api_key="test-api-key",
    )


@pytest.fixture
def sids() -> SimpleNamespace:
    """Snapshot identifiers exposed to tests without cross-module imports."""
    return SimpleNamespace(
        source_run_id=SOURCE_RUN_ID,
        final_run_id=FINAL_RUN_ID,
        recommendation_run_id=RECOMMENDATION_RUN_ID,
        as_of_date=AS_OF_DATE,
        data_version=DATA_VERSION,
        scored=SCORED_CUSTOMER,
        scored_zero=SCORED_ZERO_CUSTOMER,
        quarantined=QUARANTINED_CUSTOMER,
        profile_only=PROFILE_ONLY_CUSTOMER,
        unknown=UNKNOWN_CUSTOMER,
    )
