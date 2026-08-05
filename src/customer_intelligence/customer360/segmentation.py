from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from customer_intelligence.customer360.scoring import compute_rfm_score
from customer_intelligence.quality.feature_validation import feature_metric_issues


RULE_VERSION = "s2-segmentation-draft-v1"
TEAM_A_TIMEZONE = timezone(timedelta(hours=7))

SEG_CHURN_RISK = "SEG_CHURN_RISK"
SEG_VIP = "SEG_VIP"
SEG_HIGH_VALUE = "SEG_HIGH_VALUE"
SEG_NEW_CUSTOMER = "SEG_NEW_CUSTOMER"
SEG_INACTIVE = "SEG_INACTIVE"
SEG_POTENTIAL_FALLBACK = "SEG_POTENTIAL_FALLBACK"


@dataclass
class SegmentationResult:
    segments: list[dict] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)


def _normalize_customer_id(value) -> int:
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


def _parse_date(value, field_name: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(f"{field_name} must be an ISO date.") from exc
    raise ValueError(f"{field_name} must be an ISO date.")


def _parse_profile_date(value) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        created_at = value
    elif isinstance(value, str):
        try:
            created_at = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None

    if created_at.tzinfo is None:
        return None
    return created_at.astimezone(TEAM_A_TIMEZONE).date()


def _validate_feature_row(row: dict) -> None:
    required_fields = (
        "customer_id",
        "as_of_date",
        "data_version",
        "booking_count",
        "total_revenue",
        "avg_spending",
        "last_booking_date",
        "days_since_last_booking",
    )
    missing = [field for field in required_fields if field not in row]
    if missing:
        raise ValueError(f"Feature Dataset row is missing fields: {', '.join(missing)}.")

    _normalize_customer_id(row["customer_id"])
    if row["data_version"] in (None, "") or not isinstance(row["data_version"], str):
        raise ValueError("data_version must be a non-empty string.")
    _parse_date(row["as_of_date"], "as_of_date")

    booking_count = row["booking_count"]
    if isinstance(booking_count, bool) or not isinstance(booking_count, int) or booking_count < 0:
        raise ValueError("booking_count must be a non-negative integer.")

    recency_days = row["days_since_last_booking"]
    if recency_days is not None and (
        isinstance(recency_days, bool) or not isinstance(recency_days, int) or recency_days < 0
    ):
        raise ValueError("days_since_last_booking must be a non-negative integer or null.")

    for field_name in ("total_revenue", "avg_spending"):
        raw_value = row[field_name]
        if raw_value is None:
            if field_name == "total_revenue":
                raise ValueError("total_revenue is required.")
            continue
        try:
            value = Decimal(str(raw_value))
        except InvalidOperation as exc:
            raise ValueError(f"{field_name} must be a decimal number.") from exc
        if not value.is_finite() or value < 0:
            raise ValueError(f"{field_name} must be a non-negative finite decimal number.")

    last_booking_date = row["last_booking_date"]
    if last_booking_date not in (None, ""):
        _parse_date(last_booking_date, "last_booking_date")

    consistency_issues = feature_metric_issues(row)
    if consistency_issues:
        raise ValueError(consistency_issues[0][3])


def _result(
    row: dict,
    customer_id: int,
    segment: str,
    rule_id: str,
    explanation: str,
    secondary_flags: list[str],
) -> dict:
    return {
        "customer_id": customer_id,
        "segment": segment,
        "rule_id": rule_id,
        "rule_version": RULE_VERSION,
        "secondary_flags": secondary_flags,
        "explanation": explanation,
        "as_of_date": row["as_of_date"],
        "data_version": row["data_version"],
    }


def segment_customer(feature_row: dict, profile_row: dict) -> dict:
    """Assign one deterministic segment to an eligible Feature Dataset row."""
    _validate_feature_row(feature_row)

    feature_customer_id = _normalize_customer_id(feature_row["customer_id"])
    profile_customer_id = _normalize_customer_id(profile_row.get("customer_id"))
    if profile_customer_id != feature_customer_id:
        raise ValueError("Customer Profile and Feature Dataset customer_id do not match.")

    as_of_date = _parse_date(feature_row["as_of_date"], "as_of_date")
    profile_created_date = _parse_profile_date(profile_row.get("created_at"))
    if profile_created_date is not None and profile_created_date > as_of_date:
        raise ValueError("Customer Profile created_at is after as_of_date.")
    profile_age_days = (
        (as_of_date - profile_created_date).days if profile_created_date is not None else None
    )

    score = compute_rfm_score(feature_row)
    recency_days = feature_row["days_since_last_booking"]
    frequency_cnt = feature_row["booking_count"]
    rfm_sum = score["recency_score"] + score["frequency_score"] + score["monetary_score"]
    m_score = score["monetary_score"]
    has_valid_booking = frequency_cnt > 0 and feature_row["last_booking_date"] not in (None, "")
    vip_value_match = rfm_sum >= 10 and m_score >= 3 and frequency_cnt >= 5

    if has_valid_booking and recency_days is not None and 181 <= recency_days <= 365:
        segment = "Churn Risk"
        rule_id = SEG_CHURN_RISK
        explanation = (
            f"Customer có booking hợp lệ gần nhất cách as_of_date {recency_days} ngày "
            "thuộc khoảng Churn Risk [181..365]."
        )
    elif vip_value_match and recency_days is not None and recency_days <= 180:
        segment = "VIP"
        rule_id = SEG_VIP
        explanation = (
            f"Customer đạt RFM sum {rfm_sum} (>=10), M score {m_score} (>=3), "
            f"frequency {frequency_cnt} (>=5) và recency {recency_days} ngày (<=180); "
            f"đủ điều kiện VIP theo {RULE_VERSION}."
        )
    elif (
        7 <= rfm_sum <= 9
        and m_score >= 3
        and recency_days is not None
        and recency_days <= 180
    ):
        segment = "High Value"
        rule_id = SEG_HIGH_VALUE
        explanation = (
            f"Customer đạt RFM sum {rfm_sum} ([7..9]), M score {m_score} (>=3) và "
            f"recency {recency_days} ngày (<=180); chưa đạt điều kiện VIP nên thuộc "
            f"High Value theo {RULE_VERSION}."
        )
    elif (
        profile_age_days is not None
        and 0 <= profile_age_days <= 30
        and frequency_cnt == 0
        and feature_row["avg_spending"] is None
    ):
        segment = "New Customer"
        rule_id = SEG_NEW_CUSTOMER
        explanation = (
            f"Profile được tạo {profile_age_days} ngày ([0..30]) trước as_of_date, "
            "booking_count=0 và avg_spending=null; chưa có booking trong Booking Count Scope "
            "và chưa có paid transaction hợp lệ."
        )
    elif has_valid_booking and recency_days is not None and recency_days > 365:
        segment = "Inactive"
        rule_id = SEG_INACTIVE
        explanation = (
            f"Customer có booking hợp lệ gần nhất cách as_of_date {recency_days} ngày, "
            "vượt ngưỡng Inactive >365 ngày."
        )
    else:
        segment = "Potential"
        rule_id = SEG_POTENTIAL_FALLBACK
        explanation = "Customer hợp lệ không khớp rule chuyên biệt nào; áp dụng Potential fallback."

    secondary_flags = ["VIP"] if vip_value_match and segment != "VIP" else []
    return _result(feature_row, feature_customer_id, segment, rule_id, explanation, secondary_flags)


def run_segmentation(
    feature_rows: list[dict],
    profile_rows: list[dict],
    eligible_customer_ids: list[int],
    excluded: list[dict],
    *,
    run_id: str,
    source_run_id: str,
) -> SegmentationResult:
    """Segment only rows accepted by S2-DATA-01 and carry exclusions forward."""
    rows_by_customer_id: dict[int, dict] = {}
    duplicate_feature_ids: set[int] = set()
    for row in feature_rows:
        try:
            customer_id = _normalize_customer_id(row.get("customer_id"))
        except ValueError:
            continue
        if customer_id in rows_by_customer_id:
            duplicate_feature_ids.add(customer_id)
        else:
            rows_by_customer_id[customer_id] = row

    profiles_by_customer_id: dict[int, dict] = {}
    duplicate_profile_ids: set[int] = set()
    for row in profile_rows:
        try:
            customer_id = _normalize_customer_id(row.get("customer_id"))
        except ValueError:
            continue
        if customer_id in profiles_by_customer_id:
            duplicate_profile_ids.add(customer_id)
        else:
            profiles_by_customer_id[customer_id] = row

    normalized_eligible_ids = [_normalize_customer_id(customer_id) for customer_id in eligible_customer_ids]
    if len(normalized_eligible_ids) != len(set(normalized_eligible_ids)):
        raise ValueError("Segmentation input contains duplicate eligible customer_id values.")

    eligible_rows = [
        rows_by_customer_id[customer_id]
        for customer_id in normalized_eligible_ids
        if customer_id in rows_by_customer_id
    ]
    as_of_dates = {row.get("as_of_date") for row in eligible_rows}
    if len(as_of_dates) > 1:
        raise ValueError("Segmentation input contains multiple as_of_date values.")
    data_versions = {row.get("data_version") for row in eligible_rows}
    if len(data_versions) > 1:
        raise ValueError("Segmentation input contains multiple data_version values.")

    segments: list[dict] = []
    skipped = list(excluded)
    for customer_id in normalized_eligible_ids:
        if customer_id not in rows_by_customer_id:
            skipped.append({
                "customer_id": customer_id,
                "issue_types": ["missing_feature_row"],
                "reasons": ["Eligible customer_id is missing from the Feature Dataset."],
            })
            continue
        if customer_id in duplicate_feature_ids:
            skipped.append({
                "customer_id": customer_id,
                "issue_types": ["duplicate_feature_row"],
                "reasons": ["Customer has more than one Feature Dataset row."],
            })
            continue
        if customer_id not in profiles_by_customer_id:
            skipped.append({
                "customer_id": customer_id,
                "issue_types": ["missing_customer_profile"],
                "reasons": ["Customer Profile row is missing for an eligible customer."],
            })
            continue
        if customer_id in duplicate_profile_ids:
            skipped.append({
                "customer_id": customer_id,
                "issue_types": ["duplicate_customer_profile"],
                "reasons": ["Customer Profile contains more than one row for the customer."],
            })
            continue

        try:
            segment = segment_customer(rows_by_customer_id[customer_id], profiles_by_customer_id[customer_id])
        except ValueError as exc:
            skipped.append({
                "customer_id": customer_id,
                "issue_types": ["segmentation_input_error"],
                "reasons": [str(exc)],
            })
            continue

        segment["run_id"] = run_id
        segment["source_run_id"] = source_run_id
        segments.append(segment)

    return SegmentationResult(segments=segments, skipped=skipped)
