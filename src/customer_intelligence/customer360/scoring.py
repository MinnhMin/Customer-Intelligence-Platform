from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from customer_intelligence.quality.feature_validation import feature_metric_issues

# docs/sprint2/minh/score_formula.md: approved RFM-only draft. Engagement is
# DEFERRED_BY_SCOPE_CHANGE (section 4) -- never a self-invented proxy, per
# S2-C360-01's explicit prohibition on deriving engagement_score from fields
# that aren't a real behavioral input.
FORMULA_VERSION = "sprint2-score-rfm-v1"
_RAW_MIN = 3
_RAW_MAX = 15


def _recency_score(recency_days: int | None) -> int:
    # section 3.2: null recency (no valid booking yet) maps to the same
    # score as "> 365 days" -- a valid state, not an error.
    if recency_days is None or recency_days > 365:
        return 1
    if recency_days > 180:
        return 2
    if recency_days > 90:
        return 3
    if recency_days > 30:
        return 4
    return 5


def _frequency_score(frequency_cnt: int) -> int:
    if frequency_cnt >= 6:
        return 5
    if frequency_cnt >= 4:
        return 4
    if frequency_cnt >= 2:
        return 3
    if frequency_cnt == 1:
        return 2
    return 1


def _monetary_score(monetary_amt: Decimal) -> int:
    if monetary_amt > Decimal("500.00"):
        return 5
    if monetary_amt > Decimal("200.00"):
        return 4
    if monetary_amt > Decimal("50.00"):
        return 3
    if monetary_amt > Decimal("0"):
        return 2
    return 1


def _customer_score(raw: int) -> int:
    # section 5.1/5.3: raw_min=3, raw_max=15 for the fixed RFM-only weights
    # (w_r=w_f=w_m=1); range 0..100, ROUND_HALF_UP.
    normalized = (Decimal(raw - _RAW_MIN) / Decimal(_RAW_MAX - _RAW_MIN)) * Decimal(100)
    return int(normalized.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def compute_rfm_score(row: dict) -> dict:
    """Score one Customer Feature Dataset row per
    docs/sprint2/minh/score_formula.md `sprint2-score-rfm-v1`. Caller must
    only pass rows that already passed S2-DATA-01 pre-validation -- this
    function does not re-check revenue validity."""
    r_score = _recency_score(row.get("days_since_last_booking"))
    f_score = _frequency_score(row["booking_count"])
    m_score = _monetary_score(Decimal(str(row["total_revenue"])))
    raw = r_score + f_score + m_score

    return {
        "customer_id": row["customer_id"],
        "recency_score": r_score,
        "frequency_score": f_score,
        "monetary_score": m_score,
        "customer_score": _customer_score(raw),
        "engagement_score": None,
        "score_basis": "RFM_ONLY",
        "active_components": ["R", "F", "M"],
        "as_of_date": row["as_of_date"],
        "data_version": row["data_version"],
        "formula_version": FORMULA_VERSION,
    }


@dataclass
class ScoringResult:
    scores: list[dict] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)


def _score_input_issues(row: dict) -> list[tuple[str, str]]:
    issues: list[tuple[str, str]] = []

    for field_name in ("customer_id", "as_of_date", "data_version", "booking_count", "total_revenue"):
        if row.get(field_name) in (None, ""):
            issues.append((
                "missing_required_feature",
                f"Required field '{field_name}' is null or missing from the Feature Dataset row.",
            ))

    booking_count = row.get("booking_count")
    if booking_count not in (None, ""):
        if isinstance(booking_count, bool) or not isinstance(booking_count, int):
            issues.append(("invalid_booking_count", "booking_count must be a non-negative integer."))
        elif booking_count < 0:
            issues.append(("negative_booking_count", "booking_count is negative."))

    recency_days = row.get("days_since_last_booking")
    if recency_days is not None:
        if isinstance(recency_days, bool) or not isinstance(recency_days, int):
            issues.append(("invalid_recency_format", "days_since_last_booking must be a non-negative integer or null."))
        elif recency_days < 0:
            issues.append(("negative_recency", "days_since_last_booking is negative."))

    if "last_booking_date" in row:
        issues.extend((issue_type, reason) for issue_type, _field, _raw, reason in feature_metric_issues(row))

    data_version = row.get("data_version")
    if data_version not in (None, "") and not isinstance(data_version, str):
        issues.append(("invalid_data_version", "data_version must be a non-empty string."))

    raw_revenue = row.get("total_revenue")
    if raw_revenue not in (None, ""):
        try:
            revenue = Decimal(str(raw_revenue))
        except InvalidOperation:
            issues.append(("invalid_revenue_format", "total_revenue could not be parsed as a decimal number."))
        else:
            if not revenue.is_finite():
                issues.append(("invalid_revenue_format", "total_revenue must be a finite decimal number."))
            elif revenue < 0:
                issues.append(("negative_revenue", "total_revenue is negative."))

    return issues


def run_scoring(
    feature_rows: list[dict], eligible_customer_ids: list[int], excluded: list[dict], *,
    run_id: str, source_run_id: str,
) -> ScoringResult:
    """S2-DATA-02: score only rows that passed S2-DATA-01 pre-validation.
    `excluded` (S2-DATA-01's PreValidationResult.excluded) is carried through
    unchanged as `skipped` so this stage's own output stays self-contained
    and auditable, per the acceptance criteria's "giữ lại lý do đối với các
    dòng không đủ điều kiện". Feature inputs are checked again here because
    the external dataset may change between pre-validation and scoring.
    """
    rows_by_customer_id = {row.get("customer_id"): row for row in feature_rows}
    skipped = list(excluded)
    valid_rows: list[dict] = []

    for customer_id in eligible_customer_ids:
        row = rows_by_customer_id.get(customer_id)
        if row is None:
            raise ValueError(f"Eligible customer_id {customer_id} is missing from the Feature Dataset.")

        issues = _score_input_issues(row)
        if issues:
            skipped.append({
                "customer_id": customer_id,
                "issue_types": sorted({issue_type for issue_type, _ in issues}),
                "reasons": [reason for _, reason in issues],
            })
            continue
        valid_rows.append(row)

    as_of_dates = {row["as_of_date"] for row in valid_rows}
    if len(as_of_dates) > 1:
        raise ValueError("Scoring input contains multiple as_of_date values.")

    data_versions = {row["data_version"] for row in valid_rows}
    if len(data_versions) > 1:
        raise ValueError("Scoring input contains multiple data_version values.")

    scores = []
    for row in valid_rows:
        score = compute_rfm_score(row)
        score["run_id"] = run_id
        score["source_run_id"] = source_run_id
        scores.append(score)
    return ScoringResult(scores=scores, skipped=skipped)
