import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime

from customer_intelligence.customer360.scoring import FORMULA_VERSION
from customer_intelligence.customer360.segmentation import RULE_VERSION


_ALLOWED_SEGMENTS = {
    "VIP",
    "High Value",
    "Potential",
    "New Customer",
    "Inactive",
    "Churn Risk",
}
_ACTIVE_COMPONENTS = ["R", "F", "M"]


@dataclass
class ScoreDatasetResult:
    rows: list[dict] = field(default_factory=list)
    quarantined: list[dict] = field(default_factory=list)
    reproducibility_checksum: str = ""


def _customer_id(value) -> int:
    if isinstance(value, bool):
        raise ValueError("customer_id must be a positive integer.")
    if isinstance(value, int):
        customer_id = value
    elif isinstance(value, str) and value.strip().isdigit():
        customer_id = int(value.strip())
    else:
        raise ValueError("customer_id must be a positive integer.")
    if customer_id < 1:
        raise ValueError("customer_id must be a positive integer.")
    return customer_id


def _date_value(value) -> str | None:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str):
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            return None
    return None


def _add_issue(
    issues_by_customer: dict,
    customer_id,
    issue_types: list[str],
    reasons: list[str],
) -> None:
    key = customer_id
    try:
        key = _customer_id(customer_id)
    except ValueError:
        pass
    entry = issues_by_customer.setdefault(key, {
        "customer_id": customer_id,
        "issue_types": [],
        "reasons": [],
    })
    for issue_type in issue_types:
        if issue_type not in entry["issue_types"]:
            entry["issue_types"].append(issue_type)
    for reason in reasons:
        if reason not in entry["reasons"]:
            entry["reasons"].append(reason)


def _carry_issues(issues_by_customer: dict, rows: list[dict]) -> None:
    for row in rows:
        _add_issue(
            issues_by_customer,
            row.get("customer_id"),
            row.get("issue_types", ["unknown_stage_issue"]),
            row.get("reasons", ["Stage did not produce a valid output row."]),
        )


def _index_rows(rows: list[dict]) -> tuple[dict[int, dict], set[int], list[dict]]:
    indexed: dict[int, dict] = {}
    duplicates: set[int] = set()
    invalid_rows: list[dict] = []
    for row in rows:
        try:
            customer_id = _customer_id(row.get("customer_id"))
        except ValueError as exc:
            invalid_rows.append({"customer_id": row.get("customer_id"), "reason": str(exc)})
            continue
        if customer_id in indexed:
            duplicates.add(customer_id)
        else:
            indexed[customer_id] = row
    return indexed, duplicates, invalid_rows


def _stage_metadata(
    stage: dict,
    *,
    stage_name: str,
    run_id: str,
    source_run_id: str,
    prevalidation_run_id: str,
) -> None:
    if stage.get("status") != "COMPLETE":
        raise ValueError(f"{stage_name} run {run_id} is not COMPLETE.")
    if stage.get("run_id") != run_id:
        raise ValueError(f"{stage_name} run_id does not match the requested run.")
    if stage.get("source_run_id") != source_run_id:
        raise ValueError(f"{stage_name} run has a different source_run_id.")
    if stage.get("prevalidation_run_id") != prevalidation_run_id:
        raise ValueError(f"{stage_name} run has a different prevalidation_run_id.")


def _validate_pair(
    customer_id: int,
    score: dict,
    segment: dict,
    *,
    source_run_id: str,
    scoring_run_id: str,
    segmentation_run_id: str,
) -> list[tuple[str, str]]:
    issues: list[tuple[str, str]] = []

    try:
        if _customer_id(score.get("customer_id")) != customer_id:
            issues.append(("customer_id_mismatch", "Scoring row customer_id does not match the join key."))
    except ValueError as exc:
        issues.append(("invalid_score_customer_id", str(exc)))
    try:
        if _customer_id(segment.get("customer_id")) != customer_id:
            issues.append(("customer_id_mismatch", "Segmentation row customer_id does not match the join key."))
    except ValueError as exc:
        issues.append(("invalid_segment_customer_id", str(exc)))

    if score.get("run_id") != scoring_run_id:
        issues.append(("score_run_id_mismatch", "Scoring row run_id does not match scoring result."))
    if segment.get("run_id") != segmentation_run_id:
        issues.append(("segment_run_id_mismatch", "Segmentation row run_id does not match segmentation result."))
    if score.get("source_run_id") != source_run_id or segment.get("source_run_id") != source_run_id:
        issues.append(("source_run_id_mismatch", "Stage output does not belong to the requested source snapshot."))

    score_date = _date_value(score.get("as_of_date"))
    segment_date = _date_value(segment.get("as_of_date"))
    if score_date is None or segment_date is None or score_date != segment_date:
        issues.append(("snapshot_mismatch", "Scoring and segmentation as_of_date values do not match."))
    if score.get("data_version") != segment.get("data_version"):
        issues.append(("snapshot_mismatch", "Scoring and segmentation data_version values do not match."))

    if segment.get("segment") not in _ALLOWED_SEGMENTS:
        issues.append(("invalid_segment", "segment must be one of the six approved values."))
    if not segment.get("rule_id"):
        issues.append(("missing_rule_id", "Segmentation output is missing rule_id."))
    if segment.get("rule_version") != RULE_VERSION:
        issues.append(("invalid_rule_version", "Segmentation output has an unsupported rule_version."))
    if not isinstance(segment.get("secondary_flags"), list) or segment.get("secondary_flags") not in ([], ["VIP"]):
        issues.append(("invalid_secondary_flags", "secondary_flags must be [] or ['VIP']."))
    if not segment.get("explanation"):
        issues.append(("missing_explanation", "Segmentation output is missing explanation."))

    for field_name in ("recency_score", "frequency_score", "monetary_score"):
        value = score.get(field_name)
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 5:
            issues.append(("invalid_component_score", f"{field_name} must be an integer in 1..5."))
    customer_score = score.get("customer_score")
    if isinstance(customer_score, bool) or not isinstance(customer_score, int) or not 0 <= customer_score <= 100:
        issues.append(("invalid_customer_score", "customer_score must be an integer in 0..100."))
    if score.get("engagement_score") is not None:
        issues.append(("invalid_engagement_score", "engagement_score must be null in RFM-only scope."))
    if score.get("score_basis") != "RFM_ONLY":
        issues.append(("invalid_score_basis", "score_basis must be RFM_ONLY."))
    if score.get("active_components") != _ACTIVE_COMPONENTS:
        issues.append(("invalid_active_components", "active_components must be ['R', 'F', 'M']."))
    if score.get("formula_version") != FORMULA_VERSION:
        issues.append(("invalid_formula_version", "Scoring output has an unsupported formula_version."))

    return issues


def _checksum(rows: list[dict]) -> str:
    canonical_rows = [
        {key: value for key, value in row.items() if key != "run_id"}
        for row in rows
    ]
    payload = json.dumps(canonical_rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_customer_score_dataset(
    prevalidation: dict,
    scoring: dict,
    segmentation: dict,
    *,
    run_id: str,
    source_run_id: str,
    prevalidation_run_id: str,
    scoring_run_id: str,
    segmentation_run_id: str,
) -> ScoreDatasetResult:
    """Join and validate the independent scoring and segmentation outputs."""
    if prevalidation.get("status") != "COMPLETE":
        raise ValueError(f"Pre-validation run {prevalidation_run_id} is not COMPLETE.")
    if prevalidation.get("run_id") != prevalidation_run_id:
        raise ValueError("Pre-validation run_id does not match the requested run.")
    if prevalidation.get("source_run_id") != source_run_id:
        raise ValueError("Pre-validation result has a different source_run_id.")
    _stage_metadata(
        scoring,
        stage_name="Scoring",
        run_id=scoring_run_id,
        source_run_id=source_run_id,
        prevalidation_run_id=prevalidation_run_id,
    )
    _stage_metadata(
        segmentation,
        stage_name="Segmentation",
        run_id=segmentation_run_id,
        source_run_id=source_run_id,
        prevalidation_run_id=prevalidation_run_id,
    )

    eligible_ids = [_customer_id(value) for value in prevalidation.get("eligible_customer_ids", [])]
    if len(eligible_ids) != len(set(eligible_ids)):
        raise ValueError("Pre-validation result contains duplicate eligible customer_id values.")

    issues_by_customer: dict = {}
    _carry_issues(issues_by_customer, prevalidation.get("excluded", []))
    _carry_issues(issues_by_customer, scoring.get("skipped", []))
    _carry_issues(issues_by_customer, segmentation.get("skipped", []))

    scores, duplicate_score_ids, invalid_score_rows = _index_rows(scoring.get("scores", []))
    segments, duplicate_segment_ids, invalid_segment_rows = _index_rows(segmentation.get("segments", []))
    for row in invalid_score_rows:
        _add_issue(
            issues_by_customer,
            row["customer_id"],
            ["invalid_score_output_customer_id"],
            [f"Scoring output customer_id is invalid: {row['reason']}"],
        )
    for row in invalid_segment_rows:
        _add_issue(
            issues_by_customer,
            row["customer_id"],
            ["invalid_segment_output_customer_id"],
            [f"Segmentation output customer_id is invalid: {row['reason']}"],
        )
    rows: list[dict] = []

    for customer_id in sorted(eligible_ids):
        if customer_id in issues_by_customer:
            continue
        if customer_id in duplicate_score_ids:
            _add_issue(issues_by_customer, customer_id, ["duplicate_score_output"], ["Scoring produced more than one row for the customer."])
            continue
        if customer_id in duplicate_segment_ids:
            _add_issue(issues_by_customer, customer_id, ["duplicate_segment_output"], ["Segmentation produced more than one row for the customer."])
            continue
        score = scores.get(customer_id)
        segment = segments.get(customer_id)
        if score is None:
            _add_issue(issues_by_customer, customer_id, ["missing_score_output"], ["Scoring did not produce a row for the eligible customer."])
            continue
        if segment is None:
            _add_issue(issues_by_customer, customer_id, ["missing_segment_output"], ["Segmentation did not produce a row for the eligible customer."])
            continue

        pair_issues = _validate_pair(
            customer_id,
            score,
            segment,
            source_run_id=source_run_id,
            scoring_run_id=scoring_run_id,
            segmentation_run_id=segmentation_run_id,
        )
        if pair_issues:
            _add_issue(
                issues_by_customer,
                customer_id,
                [issue_type for issue_type, _reason in pair_issues],
                [reason for _issue_type, reason in pair_issues],
            )
            continue

        rows.append({
            "run_id": run_id,
            "customer_id": customer_id,
            "segment": segment["segment"],
            "rule_id": segment["rule_id"],
            "rule_version": segment["rule_version"],
            "secondary_flags": segment["secondary_flags"],
            "explanation": segment["explanation"],
            "as_of_date": segment["as_of_date"],
            "data_version": segment["data_version"],
            "recency_score": score["recency_score"],
            "frequency_score": score["frequency_score"],
            "monetary_score": score["monetary_score"],
            "engagement_score": score["engagement_score"],
            "customer_score": score["customer_score"],
            "score_basis": score["score_basis"],
            "active_components": score["active_components"],
            "formula_version": score["formula_version"],
        })

    rows.sort(key=lambda row: row["customer_id"])
    quarantined = sorted(issues_by_customer.values(), key=lambda row: str(row["customer_id"]))
    return ScoreDatasetResult(
        rows=rows,
        quarantined=quarantined,
        reproducibility_checksum=_checksum(rows),
    )
