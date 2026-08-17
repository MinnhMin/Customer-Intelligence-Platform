"""Build the Sprint 3 Recommendation Dataset from published Sprint 1/2 artifacts.

The Customer Score Dataset is the input baseline: every row it publishes is a
customer that Sprint 2 already accepted. This module joins those rows to the
Feature Dataset for the one fact the Score Dataset does not carry
(`days_since_last_booking`), evaluates them against one activated ruleset, and
projects the result explicitly.

Explicit projection is not a style choice here. A Score Dataset row carries
`rule_id`, `rule_version` and `explanation` for *segmentation*, and the Rule
Processor returns fields with those same three names for *recommendation*. A
dict spread would silently overwrite one side with the other and still produce
a schema-valid row, so every output key is written out by hand.
"""

import hashlib
import json
from dataclasses import dataclass, field

# Facts are built from this whitelist only. Every placeholder the ruleset
# contract allows is either in here or is `recommendation.title`, which the
# processor renders from the matched rule. Building facts by whitelist rather
# than by copying rows is also what keeps Customer Profile PII out of the
# rendered explanation.
FACT_FIELDS = (
    "segment",
    "customer_score",
    "recency_score",
    "frequency_score",
    "monetary_score",
    "days_since_last_booking",
    "as_of_date",
)

# Segmentation only assigns these two segments when recency is known, so a row
# that pairs one of them with a null recency did not come from a consistent
# snapshot. Other segments may legitimately have a null recency.
RECENCY_REQUIRED_SEGMENTS = frozenset({"Churn Risk", "Inactive"})
MISSING_RECENCY_REASON = "lineage_inconsistency_missing_recency"

FALLBACK_RULE_ID = "SYSTEM_FALLBACK"


@dataclass
class RecommendationDatasetResult:
    rows: list[dict] = field(default_factory=list)
    quarantined: list[dict] = field(default_factory=list)
    reproducibility_checksum: str = ""
    as_of_date: str = ""
    data_version: str = ""
    fallback_customer_ids: list[int] = field(default_factory=list)
    unmatched_segment_customer_ids: list[int] = field(default_factory=list)
    missing_recency_count: int = 0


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


def _index_by_customer_id(rows: list[dict], dataset_name: str) -> tuple[dict[int, dict], set[int]]:
    indexed: dict[int, dict] = {}
    duplicates: set[int] = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError(f"{dataset_name} contains a record that is not an object.")
        try:
            customer_id = _customer_id(row.get("customer_id"))
        except ValueError as exc:
            raise ValueError(f"{dataset_name} contains an invalid customer_id: {exc}") from exc
        if customer_id in indexed:
            duplicates.add(customer_id)
        else:
            indexed[customer_id] = row
    return indexed, duplicates


def _snapshot_key(row: dict) -> tuple[str, str]:
    return str(row.get("as_of_date")), str(row.get("data_version"))


def _batch_snapshot(rows: list[dict], dataset_name: str) -> tuple[str, str] | None:
    """Return the one (as_of_date, data_version) a published artifact must carry.

    None when the artifact has no rows at all; that is a per-customer join
    problem, not a snapshot problem, so it is left to row-level quarantine.
    """
    keys = {_snapshot_key(row) for row in rows}
    if not keys:
        return None
    if len(keys) > 1:
        raise ValueError(
            f"{dataset_name} mixes more than one (as_of_date, data_version) snapshot."
        )
    return next(iter(keys))


def _quarantine(
    quarantined: dict[int, dict],
    customer_id: int,
    issue_type: str,
    reason: str,
) -> None:
    entry = quarantined.setdefault(
        customer_id,
        {"customer_id": customer_id, "issue_types": [], "reasons": []},
    )
    if issue_type not in entry["issue_types"]:
        entry["issue_types"].append(issue_type)
    if reason not in entry["reasons"]:
        entry["reasons"].append(reason)


def _checksum(payload: dict) -> str:
    serialized = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def build_recommendation_dataset(
    profile_rows: list[dict],
    feature_rows: list[dict],
    score_rows: list[dict],
    processor,
    *,
    run_id: str,
    source_run_id: str,
    prevalidation_run_id: str,
    score_dataset_run_id: str,
    rule_version: str,
    ruleset_checksum: str,
    fallback_personas: set[str] | frozenset[str],
) -> RecommendationDatasetResult:
    """Evaluate every published Score Dataset row against one activated ruleset.

    Batch-level lineage faults raise; per-customer faults quarantine the row and
    leave every other row publishable.
    """
    if not score_rows:
        raise ValueError("Customer Score Dataset contains no rows to evaluate.")

    profiles, duplicate_profiles = _index_by_customer_id(profile_rows, "Customer Profile")
    features, duplicate_features = _index_by_customer_id(feature_rows, "Customer Feature Dataset")
    scores, duplicate_scores = _index_by_customer_id(score_rows, "Customer Score Dataset")
    if duplicate_scores:
        raise ValueError(
            "Customer Score Dataset contains duplicate customer_id values: "
            f"{sorted(duplicate_scores)}."
        )

    score_snapshot = _batch_snapshot(score_rows, "Customer Score Dataset")
    feature_snapshot = _batch_snapshot(feature_rows, "Customer Feature Dataset")
    if feature_snapshot is not None and feature_snapshot != score_snapshot:
        raise ValueError(
            "Customer Feature Dataset and Customer Score Dataset do not share one snapshot: "
            f"feature={feature_snapshot} score={score_snapshot}."
        )
    as_of_date, data_version = score_snapshot

    quarantined: dict[int, dict] = {}
    rows: list[dict] = []
    fallback_customer_ids: list[int] = []
    unmatched_segment_customer_ids: list[int] = []
    missing_recency_count = 0

    for customer_id in sorted(scores):
        score = scores[customer_id]

        if customer_id in duplicate_profiles:
            _quarantine(
                quarantined, customer_id, "duplicate_profile",
                "Customer Profile contains more than one row for the customer.",
            )
            continue
        if customer_id in duplicate_features:
            _quarantine(
                quarantined, customer_id, "duplicate_feature",
                "Customer Feature Dataset contains more than one row for the customer.",
            )
            continue
        if customer_id not in profiles:
            _quarantine(
                quarantined, customer_id, "missing_profile",
                "Customer Profile has no row for the scored customer.",
            )
            continue
        feature = features.get(customer_id)
        if feature is None:
            _quarantine(
                quarantined, customer_id, "missing_feature",
                "Customer Feature Dataset has no row for the scored customer.",
            )
            continue
        segment = score.get("segment")
        days_since_last_booking = feature.get("days_since_last_booking")
        if segment in RECENCY_REQUIRED_SEGMENTS and days_since_last_booking is None:
            missing_recency_count += 1
            _quarantine(
                quarantined, customer_id, MISSING_RECENCY_REASON,
                f"Segment '{segment}' requires a known recency but "
                "days_since_last_booking is null in the Feature Dataset.",
            )
            continue

        facts = {
            "segment": segment,
            "customer_score": score.get("customer_score"),
            "recency_score": score.get("recency_score"),
            "frequency_score": score.get("frequency_score"),
            "monetary_score": score.get("monetary_score"),
            "days_since_last_booking": days_since_last_booking,
            "as_of_date": score.get("as_of_date"),
        }
        recommendation = processor.evaluate(facts)
        evidence = recommendation["evidence"]

        rows.append({
            "run_id": run_id,
            "customer_id": customer_id,
            "segment": segment,
            "secondary_flags": score.get("secondary_flags"),
            "segmentation_rule_id": score.get("rule_id"),
            "segmentation_rule_version": score.get("rule_version"),
            "customer_score": score.get("customer_score"),
            "recency_score": score.get("recency_score"),
            "frequency_score": score.get("frequency_score"),
            "monetary_score": score.get("monetary_score"),
            "formula_version": score.get("formula_version"),
            "recommendation_code": recommendation["code"],
            "recommendation_title": recommendation["title"],
            "rank": recommendation["rank"],
            "rule_id": recommendation["rule_id"],
            "rule_version": recommendation["rule_version"],
            "as_of_date": score.get("as_of_date"),
            "data_version": score.get("data_version"),
            "evidence": {
                "outcome": evidence["outcome"],
                "segment": evidence["segment"],
                "detail": evidence["detail"],
                "matched_conditions": evidence["matched_conditions"],
                "missing_features": evidence["missing_features"],
            },
            "explanation": recommendation["explanation"],
        })

        if recommendation["rule_id"] == FALLBACK_RULE_ID:
            fallback_customer_ids.append(customer_id)
        if segment in fallback_personas:
            unmatched_segment_customer_ids.append(customer_id)

    reproducibility_checksum = _checksum({
        "source_run_id": source_run_id,
        "prevalidation_run_id": prevalidation_run_id,
        "score_dataset_run_id": score_dataset_run_id,
        "rule_version": rule_version,
        "ruleset_checksum": ruleset_checksum,
        "rows": [
            {key: value for key, value in row.items() if key != "run_id"}
            for row in rows
        ],
        "quarantined": sorted(quarantined.values(), key=lambda row: row["customer_id"]),
    })

    return RecommendationDatasetResult(
        rows=rows,
        quarantined=sorted(quarantined.values(), key=lambda row: row["customer_id"]),
        reproducibility_checksum=reproducibility_checksum,
        as_of_date=as_of_date,
        data_version=data_version,
        fallback_customer_ids=fallback_customer_ids,
        unmatched_segment_customer_ids=unmatched_segment_customer_ids,
        missing_recency_count=missing_recency_count,
    )
