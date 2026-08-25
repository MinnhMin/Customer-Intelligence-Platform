"""Projections for Customer Intelligence API v1.

Every payload is built field by field from the published snapshots. Nothing is
recomputed: no score, no segment, no rule evaluation, no fallback, no
explanation. Two rules the projections exist to enforce:

* PII never leaves. `display_name` is a deliberate projection of the Customer
  Profile `name`; email, phone, birthday, gender, nationality and the profile
  timestamps have no path into any v1 payload.
* The two rule versions stay distinct. `SegmentSummary.rule_version` is the
  Sprint 2 segmentation rule version carried by the Score Dataset row, while
  `meta.rule_version` and every recommendation-side `rule_version` are the
  active recommendation ruleset version from the Recommendation Dataset.
"""

from customer_intelligence.api.v1.errors import ApiErrorV1
from customer_intelligence.api.v1.repository import (
    ArtifactCorrupt,
    DataNotReady,
    V1Snapshots,
    V1SnapshotRepository,
)


def _segment_summary(score_row: dict) -> dict:
    """SegmentSummary.rule_version is the segmentation rule, not the ruleset."""
    return {
        "value": score_row["segment"],
        "rule_id": score_row["rule_id"],
        "rule_version": score_row["rule_version"],
        "explanation": score_row["explanation"],
    }


def _score_summary(score_row: dict) -> dict:
    return {
        "customer_score": score_row["customer_score"],
        "recency_score": score_row["recency_score"],
        "frequency_score": score_row["frequency_score"],
        "monetary_score": score_row["monetary_score"],
        "engagement_score": score_row["engagement_score"],
        "score_basis": score_row["score_basis"],
        "formula_version": score_row["formula_version"],
    }


def _evidence(recommendation_row: dict) -> dict:
    evidence = recommendation_row["evidence"]
    return {
        "outcome": evidence["outcome"],
        "segment": evidence["segment"],
        "detail": evidence["detail"],
        "matched_conditions": evidence["matched_conditions"],
        "missing_features": evidence["missing_features"],
    }


def _required_display_name(profile: dict, customer_id: int) -> str:
    name = profile.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ApiErrorV1(
            "INTERNAL_ERROR",
            "Customer Profile has no valid name.",
            customer_id=customer_id,
        )
    return name


class IntelligenceServiceV1:
    def __init__(self, repository: V1SnapshotRepository, *, remote_unavailable: bool = False):
        """``remote_unavailable`` means the published store could not be verified.

        DATA_NOT_READY says "this will work once the pipeline publishes". Denied access, a
        digest mismatch or broken lineage are not that: they need someone to look. They are
        reported as INTERNAL_ERROR -- still inside the published v1 status set, and still
        without naming the bucket or the permission that failed.
        """
        self._repository = repository
        self._remote_unavailable = remote_unavailable

    def _not_ready(self, message: str, exc: Exception, customer_id: int | None = None):
        if self._remote_unavailable:
            return ApiErrorV1(
                "INTERNAL_ERROR",
                "Published artifacts are unavailable.",
                customer_id=customer_id,
            )
        return ApiErrorV1("DATA_NOT_READY", message, customer_id=customer_id)

    # --- shared resolution ---

    def _snapshots(self) -> V1Snapshots:
        try:
            return self._repository.get_snapshots()
        except DataNotReady as exc:
            raise self._not_ready(str(exc), exc) from exc
        except ArtifactCorrupt as exc:
            raise ApiErrorV1("INTERNAL_ERROR", "A published artifact is inconsistent.") from exc

    def _source(self):
        try:
            return self._repository.get_source_snapshot()
        except DataNotReady as exc:
            raise self._not_ready(str(exc), exc) from exc
        except ArtifactCorrupt as exc:
            raise ApiErrorV1("INTERNAL_ERROR", "A published artifact is inconsistent.") from exc

    def _resolve(self, customer_id: int) -> tuple[V1Snapshots, dict, dict, dict]:
        """Resolve one customer across all three snapshots.

        Existence is decided against the source snapshot *before* the downstream
        artifacts are consulted: whether a customer exists does not depend on
        whether a later run happens to be published, so an unknown id is 404 even
        while the Recommendation Dataset is unconfigured. Only a customer that
        genuinely exists can go on to report 409 for a not-yet-ready run.
        """
        source = self._source()
        if customer_id not in source.profiles or source.is_quarantined(customer_id):
            raise ApiErrorV1("CUSTOMER_NOT_FOUND", "Customer not found.", customer_id=customer_id)

        snapshots = self._snapshots()
        profile = snapshots.source.profiles[customer_id]
        score_row = snapshots.score.score_rows.get(customer_id)
        if score_row is None:
            raise ApiErrorV1(
                "DATA_NOT_READY",
                "Customer has no published score row in the configured snapshot.",
                customer_id=customer_id,
            )
        recommendation_row = snapshots.recommendation.rows.get(customer_id)
        if recommendation_row is None:
            raise ApiErrorV1(
                "DATA_NOT_READY",
                "Customer has no published recommendation row in the configured snapshot.",
                customer_id=customer_id,
            )
        return snapshots, profile, score_row, recommendation_row

    # --- routes ---

    def get_summary(self, customer_id: int) -> tuple[dict, V1Snapshots]:
        snapshots, profile, score_row, recommendation_row = self._resolve(customer_id)
        feature = snapshots.source.features.get(customer_id, {})
        data = {
            "customer_id": customer_id,
            "display_name": _required_display_name(profile, customer_id),
            "segment": _segment_summary(score_row),
            "score": _score_summary(score_row),
            "favorite_hotel": {
                "hotel_id": feature.get("favorite_hotel_id"),
                "location": feature.get("favorite_location"),
            },
            "last_booking_date": feature.get("last_booking_date"),
            "primary_recommendation": {
                "code": recommendation_row["recommendation_code"],
                "title": recommendation_row["recommendation_title"],
                "rule_id": recommendation_row["rule_id"],
                "rule_version": recommendation_row["rule_version"],
                "explanation": recommendation_row["explanation"],
            },
        }
        return data, snapshots

    def get_insight(self, customer_id: int) -> tuple[dict, V1Snapshots]:
        snapshots, profile, score_row, _recommendation_row = self._resolve(customer_id)
        feature = snapshots.source.features.get(customer_id, {})
        data = {
            "customer_id": customer_id,
            "profile": {
                "customer_id": customer_id,
                "display_name": profile.get("name"),
            },
            "features": {
                "booking_count": feature.get("booking_count"),
                "total_revenue": feature.get("total_revenue"),
                "avg_spending": feature.get("avg_spending"),
                "last_booking_date": feature.get("last_booking_date"),
                "days_since_last_booking": feature.get("days_since_last_booking"),
            },
            "segment": _segment_summary(score_row),
            "score": _score_summary(score_row),
            "as_of_date": snapshots.recommendation.as_of_date,
            "data_version": snapshots.recommendation.data_version,
            "rule_version": snapshots.recommendation.rule_version,
        }
        return data, snapshots

    def get_recommendation(self, customer_id: int) -> tuple[dict, V1Snapshots]:
        snapshots, _profile, _score_row, recommendation_row = self._resolve(customer_id)
        data = {
            "customer_id": customer_id,
            "recommendations": [
                {
                    "rank": recommendation_row["rank"],
                    "code": recommendation_row["recommendation_code"],
                    "title": recommendation_row["recommendation_title"],
                    "rule_id": recommendation_row["rule_id"],
                    "rule_version": recommendation_row["rule_version"],
                    "evidence": _evidence(recommendation_row),
                    "explanation": recommendation_row["explanation"],
                }
            ],
            "as_of_date": snapshots.recommendation.as_of_date,
            "data_version": snapshots.recommendation.data_version,
            "rule_version": snapshots.recommendation.rule_version,
        }
        return data, snapshots
