import copy
import json
from pathlib import Path

import pytest

from customer_intelligence.datasets.recommendation_dataset import (
    FACT_FIELDS,
    build_recommendation_dataset,
)
from customer_intelligence.recommendations import RuleProcessor, load_rules

# Recommendation Dataset rows and evidence.
pytestmark = pytest.mark.core_dq


ROOT = Path(__file__).parents[2]
RULES_YAML = ROOT / "docs" / "sprint3" / "vuong020304" / "recommendation_rules_v1.yaml"

AS_OF_DATE = "2026-07-23"
DATA_VERSION = "sprint1"

# Every segment the Customer Score Dataset is allowed to publish, with the
# recommendation the canonical v1 matrix must produce for it.
SEGMENT_EXPECTATIONS = {
    "VIP": ("LUXURY_PACKAGE", "REC-VIP-001"),
    "High Value": ("PREMIUM_UPGRADE", "REC-HIGH-VALUE-001"),
    "Churn Risk": ("WIN_BACK_OFFER", "REC-CHURN-001"),
    "Inactive": ("REACTIVATION_OFFER", "REC-INACTIVE-001"),
    "Potential": ("DISCOVERY_OFFER", "REC-POTENTIAL-001"),
    "New Customer": ("GENERAL_OFFER", "SYSTEM_FALLBACK"),
}


def processor() -> RuleProcessor:
    instance = RuleProcessor()
    instance.activate_ruleset(load_rules(RULES_YAML))
    return instance


def score_row(customer_id: int, segment: str, *, secondary_flags=None, **overrides) -> dict:
    row = {
        "run_id": "score-run",
        "customer_id": customer_id,
        "segment": segment,
        # Segmentation provenance -- deliberately named rule_id/rule_version/
        # explanation, the same three names the recommendation uses.
        "rule_id": f"SEG-{segment.upper().replace(' ', '-')}",
        "rule_version": "sprint2-segment-v1",
        "secondary_flags": secondary_flags if secondary_flags is not None else [],
        "explanation": f"SEGMENTATION EXPLANATION for {segment}.",
        "as_of_date": AS_OF_DATE,
        "data_version": DATA_VERSION,
        "recency_score": 5,
        "frequency_score": 4,
        "monetary_score": 5,
        "engagement_score": None,
        "customer_score": 91,
        "score_basis": "RFM_ONLY",
        "active_components": ["R", "F", "M"],
        "formula_version": "sprint2-score-rfm-v1",
    }
    row.update(overrides)
    return row


def feature_row(customer_id: int, days_since_last_booking=30, **overrides) -> dict:
    row = {
        "customer_id": customer_id,
        "booking_count": 6,
        "total_revenue": "1000.00",
        "avg_spending": "166.67",
        "first_booking_date": "2025-01-01",
        "last_booking_date": "2026-06-23",
        "days_since_last_booking": days_since_last_booking,
        "favorite_hotel_id": 1,
        "favorite_location": "Da Nang",
        "as_of_date": AS_OF_DATE,
        "data_version": DATA_VERSION,
    }
    row.update(overrides)
    return row


def profile_row(customer_id: int) -> dict:
    """A Customer Profile row carries PII that must never reach the dataset."""
    return {
        "customer_id": customer_id,
        "name": f"Nguyen Van {customer_id}",
        "email": f"customer{customer_id}@example.com",
        "phone": f"090000000{customer_id}",
        "gender": "male",
        "birthday": "1990-01-01",
        "nationality": "VN",
        "created_at": "2020-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
    }


def build(profiles, features, scores, rule_processor=None, **overrides):
    ruleset = load_rules(RULES_YAML)
    kwargs = {
        "run_id": "rec-run",
        "source_run_id": "src-run",
        "prevalidation_run_id": "prevalidation-run",
        "score_dataset_run_id": "score-run",
        "rule_version": "1.0",
        "ruleset_checksum": "checksum",
        "fallback_personas": {
            item["persona"] for item in ruleset["excluded_personas"]
        },
    }
    kwargs.update(overrides)
    return build_recommendation_dataset(
        profiles, features, scores, rule_processor or processor(), **kwargs
    )


def all_segments_fixture():
    segments = list(SEGMENT_EXPECTATIONS)
    scores = [score_row(index + 1, segment) for index, segment in enumerate(segments)]
    features = [feature_row(index + 1) for index, _ in enumerate(segments)]
    profiles = [profile_row(index + 1) for index, _ in enumerate(segments)]
    return profiles, features, scores


def test_every_published_segment_gets_its_matrix_recommendation():
    profiles, features, scores = all_segments_fixture()

    result = build(profiles, features, scores)

    assert len(result.rows) == len(SEGMENT_EXPECTATIONS)
    assert result.quarantined == []
    for row in result.rows:
        expected_code, expected_rule_id = SEGMENT_EXPECTATIONS[row["segment"]]
        assert row["recommendation_code"] == expected_code
        assert row["rule_id"] == expected_rule_id
        assert row["rank"] == 1
        assert row["rule_version"] == "1.0"


def test_new_customer_is_the_only_fallback_and_rows_sort_by_customer_id():
    profiles, features, scores = all_segments_fixture()

    result = build(profiles, features, scores)

    assert [row["customer_id"] for row in result.rows] == sorted(
        row["customer_id"] for row in result.rows
    )
    assert result.fallback_customer_ids == result.unmatched_segment_customer_ids
    assert [row["segment"] for row in result.rows if row["rule_id"] == "SYSTEM_FALLBACK"] == [
        "New Customer"
    ]


def test_fallback_personas_follow_the_ruleset_excluded_personas():
    result = build(
        [profile_row(1)],
        [feature_row(1)],
        [score_row(1, "Family")],
    )

    assert result.fallback_customer_ids == [1]
    assert result.unmatched_segment_customer_ids == [1]


def test_segmentation_fields_never_overwrite_recommendation_fields():
    profiles, features, scores = all_segments_fixture()

    row = next(row for row in build(profiles, features, scores).rows if row["segment"] == "VIP")

    assert row["rule_id"] == "REC-VIP-001"
    assert row["rule_version"] == "1.0"
    assert "SEGMENTATION EXPLANATION" not in row["explanation"]
    assert row["explanation"].startswith("Gợi ý Luxury Resort Package")
    assert row["segmentation_rule_id"] == "SEG-VIP"
    assert row["segmentation_rule_version"] == "sprint2-segment-v1"


def test_churn_risk_with_secondary_vip_flag_still_gets_the_churn_offer():
    scores = [score_row(1, "Churn Risk", secondary_flags=["VIP"])]

    row = build([profile_row(1)], [feature_row(1, 200)], scores).rows[0]

    assert row["recommendation_code"] == "WIN_BACK_OFFER"
    assert row["rule_id"] == "REC-CHURN-001"
    assert row["secondary_flags"] == ["VIP"]


@pytest.mark.parametrize("segment", ["Potential", "New Customer"])
def test_null_recency_is_valid_for_segments_that_do_not_require_it(segment):
    result = build(
        [profile_row(1)],
        [feature_row(1, None)],
        [score_row(1, segment)],
    )

    expected_code, _rule_id = SEGMENT_EXPECTATIONS[segment]
    assert result.quarantined == []
    assert result.rows[0]["recommendation_code"] == expected_code
    assert result.missing_recency_count == 0


@pytest.mark.parametrize("segment", ["Churn Risk", "Inactive"])
def test_null_recency_quarantines_segments_that_guarantee_it(segment):
    result = build(
        [profile_row(1)],
        [feature_row(1, None)],
        [score_row(1, segment)],
    )

    assert result.rows == []
    assert result.missing_recency_count == 1
    assert result.quarantined[0]["customer_id"] == 1
    assert result.quarantined[0]["issue_types"] == ["lineage_inconsistency_missing_recency"]


def test_missing_recency_quarantine_does_not_affect_other_rows():
    scores = [score_row(1, "Churn Risk"), score_row(2, "VIP")]
    features = [feature_row(1, None), feature_row(2, 30)]

    result = build([profile_row(1), profile_row(2)], features, scores)

    assert [row["customer_id"] for row in result.rows] == [2]
    assert [row["customer_id"] for row in result.quarantined] == [1]


@pytest.mark.parametrize(
    ("profiles", "features", "issue_type"),
    [
        ([], [feature_row(1)], "missing_profile"),
        ([profile_row(1)], [], "missing_feature"),
        ([profile_row(1), profile_row(1)], [feature_row(1)], "duplicate_profile"),
        ([profile_row(1)], [feature_row(1), feature_row(1)], "duplicate_feature"),
    ],
)
def test_row_level_join_faults_quarantine_the_customer(profiles, features, issue_type):
    result = build(profiles, features, [score_row(1, "VIP")])

    assert result.rows == []
    assert result.quarantined[0]["customer_id"] == 1
    assert result.quarantined[0]["issue_types"] == [issue_type]


def test_feature_dataset_from_another_snapshot_fails_the_batch():
    with pytest.raises(ValueError, match=r"do not share one snapshot"):
        build(
            [profile_row(1)],
            [feature_row(1, as_of_date="2026-07-22")],
            [score_row(1, "VIP")],
        )


def test_feature_dataset_mixing_snapshots_fails_the_batch():
    with pytest.raises(ValueError, match=r"mixes more than one"):
        build(
            [profile_row(1), profile_row(2)],
            [feature_row(1), feature_row(2, as_of_date="2026-07-22")],
            [score_row(1, "VIP"), score_row(2, "VIP")],
        )


def test_duplicate_score_rows_fail_the_batch():
    with pytest.raises(ValueError, match=r"duplicate customer_id"):
        build([profile_row(1)], [feature_row(1)], [score_row(1, "VIP"), score_row(1, "VIP")])


def test_mixed_snapshot_between_feature_and_score_fails_the_batch():
    with pytest.raises(ValueError, match=r"do not share one snapshot"):
        build(
            [profile_row(1)],
            [feature_row(1, data_version="sprint0")],
            [score_row(1, "VIP")],
        )


def test_empty_score_dataset_fails_the_batch():
    with pytest.raises(ValueError, match=r"no rows to evaluate"):
        build([profile_row(1)], [feature_row(1)], [])


def test_facts_are_built_from_the_whitelist_only():
    captured: list[dict] = []

    class SpyProcessor:
        def __init__(self):
            self._inner = processor()

        def evaluate(self, facts):
            captured.append(copy.deepcopy(facts))
            return self._inner.evaluate(facts)

    profiles, features, scores = all_segments_fixture()
    build(profiles, features, scores, SpyProcessor())

    assert captured
    for facts in captured:
        assert set(facts) == set(FACT_FIELDS)


def test_dataset_carries_no_profile_pii_and_no_internal_fields():
    profiles, features, scores = all_segments_fixture()

    result = build(profiles, features, scores)
    payload = json.dumps(result.rows, ensure_ascii=False)

    for leaked in ("Nguyen Van", "@example.com", "0900000", "1990-01-01", "nationality"):
        assert leaked not in payload
    for row in result.rows:
        assert "evaluation_trace" not in row
        assert "source_evidence" not in row
        assert "segmentation_explanation" not in row
        assert set(row["evidence"]) == {
            "outcome", "segment", "detail", "matched_conditions", "missing_features",
        }


def test_reproducibility_checksum_ignores_run_id_but_tracks_config():
    profiles, features, scores = all_segments_fixture()

    first = build(profiles, features, scores, run_id="run-a")
    second = build(profiles, features, scores, run_id="run-b")
    other_config = build(profiles, features, scores, run_id="run-a", ruleset_checksum="other")

    assert first.reproducibility_checksum == second.reproducibility_checksum
    assert first.reproducibility_checksum != other_config.reproducibility_checksum
