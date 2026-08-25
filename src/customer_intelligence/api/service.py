"""Business logic for the Customer Insight API.

Turns the loaded snapshots into contract payloads and maps missing/unavailable data
onto the required error codes. It never returns PII (email/phone/birthday) and never
fabricates a segment/score for a customer that has none.
"""

from customer_intelligence.api.errors import ApiError
from customer_intelligence.api.repository import (
    ScoreCorrupt,
    ScoreNotReady,
    SourceNotReady,
    ScoreSnapshot,
    SnapshotRepository,
    SourceSnapshot,
    SourceUnavailable,
)
from customer_intelligence.api.segments_catalog import SEGMENT_CATALOG

# Profile identity fields exposed by the API. email/phone/birthday are deliberately
# excluded (PII not needed for voucher/upsell/churn/VIP).
_PROFILE_FIELDS = ("customer_id", "name", "gender", "nationality", "created_at", "updated_at")
_FEATURE_FIELDS = (
    "booking_count",
    "total_revenue",
    "avg_spending",
    "last_booking_date",
    "days_since_last_booking",
    "favorite_hotel_id",
    "favorite_location",
)
_SEGMENT_FIELDS = (
    "customer_id",
    "segment",
    # Total normalized RFM score (0..100) echoed straight from the same Customer Score
    # Dataset row /score reads, so consumers get the headline score without a second call.
    # The R/F/M breakdown, engagement_score and formula metadata stay exclusive to /score.
    "customer_score",
    "secondary_flags",
    "rule_id",
    "rule_version",
    "explanation",
    "as_of_date",
    "data_version",
)
_SCORE_FIELDS = (
    "customer_id",
    "recency_score",
    "frequency_score",
    "monetary_score",
    "engagement_score",
    "customer_score",
    "score_basis",
    "active_components",
    "formula_version",
    "as_of_date",
    "data_version",
)


def _project(row: dict, fields: tuple[str, ...]) -> dict:
    return {field: row.get(field) for field in fields}


def _customer_not_found(customer_id: int) -> ApiError:
    return ApiError("CUSTOMER_NOT_FOUND", "No customer found for the requested id.", customer_id=customer_id)


class InsightService:
    def __init__(
        self, repository: SnapshotRepository, *, remote_artifacts_not_published: bool = False
    ):
        """``remote_artifacts_not_published`` marks the one state that is readiness, not fault.

        A locally misconfigured SOURCE_RUN_ID stays INTERNAL_ERROR: someone set the runtime
        up wrong, and saying "try later" would hide that. When the runtime serves from a
        remote store that has not published a snapshot yet, the same missing artifacts mean
        "not published yet", which the contract already expresses as 409 SCORE_NOT_READY on
        the customer routes.
        """
        self._repository = repository
        self._remote_artifacts_not_published = remote_artifacts_not_published

    def _source(self, *, not_ready_is_conflict: bool = False) -> SourceSnapshot:
        """Resolve the source snapshot, choosing the error the route is allowed to return.

        ``not_ready_is_conflict`` is set by the customer-scoped routes, whose contract
        (docs/sprint2/minh/customer_insight_api_spec.md) already documents 409
        SCORE_NOT_READY as "the data this customer needs is not published yet". The list
        routes leave it False: their documented status set is 200/500 only, so answering 409
        there would change the published contract rather than honour it.
        """
        try:
            return self._repository.get_source_snapshot()
        except SourceNotReady as exc:
            if not_ready_is_conflict and self._remote_artifacts_not_published:
                raise ApiError(
                    "SCORE_NOT_READY", "Customer data is not published yet."
                ) from exc
            raise ApiError("INTERNAL_ERROR", "Customer source snapshot could not be read.") from exc
        except SourceUnavailable as exc:
            raise ApiError("INTERNAL_ERROR", "Customer source snapshot could not be read.") from exc

    def _score(self) -> ScoreSnapshot:
        try:
            return self._repository.get_score_snapshot()
        except ScoreNotReady as exc:
            raise ApiError("SCORE_NOT_READY", "Customer Score Dataset is not ready.") from exc
        except ScoreCorrupt as exc:
            raise ApiError("INTERNAL_ERROR", "Customer Score Dataset could not be read.") from exc

    def get_profile(self, customer_id: int) -> tuple[dict, SourceSnapshot]:
        source = self._source(not_ready_is_conflict=True)
        profile = source.profiles.get(customer_id)
        if profile is None:
            raise _customer_not_found(customer_id)

        if source.feature_availability(customer_id) == "AVAILABLE":
            feature_availability = "AVAILABLE"
            features = _project(source.features[customer_id], _FEATURE_FIELDS)
        else:
            feature_availability = "UNAVAILABLE_PREVALIDATION"
            features = None

        data = {
            "feature_availability": feature_availability,
            "profile": _project(profile, _PROFILE_FIELDS),
            "features": features,
        }
        return data, source

    def get_segment(self, customer_id: int) -> tuple[dict, ScoreSnapshot]:
        row, score = self._resolve_scored_row(customer_id)
        return _project(row, _SEGMENT_FIELDS), score

    def get_score(self, customer_id: int) -> tuple[dict, ScoreSnapshot]:
        row, score = self._resolve_scored_row(customer_id)
        return _project(row, _SCORE_FIELDS), score

    def _resolve_scored_row(self, customer_id: int) -> tuple[dict, ScoreSnapshot]:
        """Shared 404-vs-409 resolution for /segment and /score.

        Existence and quarantine are decided from the source snapshot (404); only a
        valid, non-quarantined customer with no published row is 409 SCORE_NOT_READY.
        """
        source = self._source(not_ready_is_conflict=True)
        if customer_id not in source.profiles or source.is_quarantined(customer_id):
            raise _customer_not_found(customer_id)
        score = self._score()
        row = score.score_rows.get(customer_id)
        if row is None:
            raise ApiError(
                "SCORE_NOT_READY",
                "Customer Score Dataset has no row for this customer yet.",
                customer_id=customer_id,
            )
        return row, score

    def list_segments(self) -> tuple[dict, SourceSnapshot]:
        """The static six-segment catalog plus the source snapshot for valid metadata."""
        source = self._source()
        data = {"segments": [dict(entry) for entry in SEGMENT_CATALOG]}
        return data, source

    def list_customer_ids(self) -> tuple[dict, SourceSnapshot]:
        source = self._source()
        return {"customer_ids": sorted(source.profiles)}, source
