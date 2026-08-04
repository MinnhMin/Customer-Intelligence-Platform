from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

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


def run_scoring(feature_rows: list[dict], eligible_customer_ids: list[int], excluded: list[dict]) -> ScoringResult:
    """S2-DATA-02: score only rows that passed S2-DATA-01 pre-validation.
    `excluded` (S2-DATA-01's PreValidationResult.excluded) is carried through
    unchanged as `skipped` so this stage's own output stays self-contained
    and auditable, per the acceptance criteria's "giữ lại lý do đối với các
    dòng không đủ điều kiện".
    """
    rows_by_customer_id = {row["customer_id"]: row for row in feature_rows}
    scores = [compute_rfm_score(rows_by_customer_id[customer_id]) for customer_id in eligible_customer_ids]
    return ScoringResult(scores=scores, skipped=list(excluded))
