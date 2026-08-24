import pytest

from customer_intelligence.datasets.score_dataset import build_customer_score_dataset

# Score Dataset join, quarantine and stage lineage.
pytestmark = pytest.mark.core_dq


def _prevalidation(**overrides) -> dict:
    result = {
        "run_id": "pre-1",
        "source_run_id": "source-1",
        "status": "COMPLETE",
        "input_row_count": 2,
        "eligible_customer_ids": [1, 2],
        "eligible_count": 2,
        "excluded": [],
        "excluded_count": 0,
    }
    result.update(overrides)
    return result


def _score(customer_id: int, **overrides) -> dict:
    result = {
        "customer_id": customer_id,
        "recency_score": 5,
        "frequency_score": 4,
        "monetary_score": 4,
        "customer_score": 83,
        "engagement_score": None,
        "score_basis": "RFM_ONLY",
        "active_components": ["R", "F", "M"],
        "as_of_date": "2026-07-23",
        "data_version": "sprint1",
        "formula_version": "sprint2-score-rfm-v1",
        "run_id": "score-1",
        "source_run_id": "source-1",
    }
    result.update(overrides)
    return result


def _segment(customer_id: int, **overrides) -> dict:
    result = {
        "customer_id": customer_id,
        "segment": "VIP",
        "rule_id": "SEG_VIP",
        "rule_version": "s2-segmentation-draft-v1",
        "secondary_flags": [],
        "explanation": "VIP explanation",
        "as_of_date": "2026-07-23",
        "data_version": "sprint1",
        "run_id": "segment-1",
        "source_run_id": "source-1",
    }
    result.update(overrides)
    return result


def _scoring(scores: list[dict], **overrides) -> dict:
    result = {
        "run_id": "score-1",
        "source_run_id": "source-1",
        "prevalidation_run_id": "pre-1",
        "status": "COMPLETE",
        "formula_version": "sprint2-score-rfm-v1",
        "scores": scores,
        "skipped": [],
    }
    result.update(overrides)
    return result


def _segmentation(segments: list[dict], **overrides) -> dict:
    result = {
        "run_id": "segment-1",
        "source_run_id": "source-1",
        "prevalidation_run_id": "pre-1",
        "status": "COMPLETE",
        "rule_version": "s2-segmentation-draft-v1",
        "segments": segments,
        "skipped": [],
    }
    result.update(overrides)
    return result


def _build(**overrides):
    inputs = {
        "prevalidation": _prevalidation(),
        "scoring": _scoring([_score(1), _score(2)]),
        "segmentation": _segmentation([_segment(1), _segment(2)]),
        "run_id": "dataset-1",
        "source_run_id": "source-1",
        "prevalidation_run_id": "pre-1",
        "scoring_run_id": "score-1",
        "segmentation_run_id": "segment-1",
    }
    inputs.update(overrides)
    return build_customer_score_dataset(**inputs)


def test_build_customer_score_dataset_joins_both_stage_outputs():
    result = _build()

    assert [row["customer_id"] for row in result.rows] == [1, 2]
    assert all(row["run_id"] == "dataset-1" for row in result.rows)
    assert result.rows[0]["segment"] == "VIP"
    assert result.rows[0]["customer_score"] == 83
    assert result.quarantined == []
    assert result.reproducibility_checksum


def test_invalid_score_is_quarantined_instead_of_published():
    result = _build(scoring=_scoring([_score(1), _score(2, customer_score=101)]))

    assert [row["customer_id"] for row in result.rows] == [1]
    assert result.quarantined[0]["customer_id"] == 2
    assert result.quarantined[0]["issue_types"] == ["invalid_customer_score"]


def test_prevalidation_exclusion_is_carried_once():
    excluded = {
        "customer_id": 2,
        "issue_types": ["negative_revenue"],
        "reasons": ["total_revenue is negative."],
    }
    result = _build(
        prevalidation=_prevalidation(
            eligible_customer_ids=[1], eligible_count=1, excluded=[excluded], excluded_count=1,
        ),
        scoring=_scoring([_score(1)], skipped=[excluded]),
        segmentation=_segmentation([_segment(1)], skipped=[excluded]),
    )

    assert [row["customer_id"] for row in result.rows] == [1]
    assert result.quarantined == [excluded]


def test_mismatched_stage_source_run_is_rejected():
    with pytest.raises(ValueError, match="source_run_id"):
        _build(segmentation=_segmentation([_segment(1), _segment(2)], source_run_id="other-source"))


def test_invalid_score_customer_id_is_quarantined_with_specific_reason():
    result = _build(
        prevalidation=_prevalidation(eligible_customer_ids=[1], eligible_count=1, input_row_count=1),
        scoring=_scoring([_score(1), _score("not-an-id")]),
        segmentation=_segmentation([_segment(1)]),
    )

    invalid_output = next(row for row in result.quarantined if row["customer_id"] == "not-an-id")
    assert invalid_output["issue_types"] == ["invalid_score_output_customer_id"]
    assert "positive integer" in invalid_output["reasons"][0]
