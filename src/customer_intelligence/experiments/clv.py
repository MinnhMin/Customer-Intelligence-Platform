"""S2-ANL-06 (Bonus): simple, exploratory Customer Lifetime Value (CLV) estimate.

This is an EXPLORATORY, rule-based revenue proxy -- NOT a production CLV, NOT a predictive
model, NOT net-profit CLV. It never changes the six rule-based segments, the Score Formula,
the Customer Score Dataset, the Insight API, the Dashboard or the K-Means experiment. It only
reads published artifacts and writes its own experiment-scoped output.

Each eligible customer gets three separate values:
  * ``historical_value``       -- revenue already generated up to as_of_date (= total_revenue);
  * ``projected_future_value`` -- a transparent 12-month rule-based projection;
  * ``clv_simple_total``       -- historical_value + projected_future_value.

Everything here is PURE (no file IO); the IO + lineage wiring lives in
``pipelines/sprint2_clv.py``. Only the Python standard library is used (``Decimal`` for all
money, ``datetime`` for dates) -- no new dependency.

Anti-leakage: only ``total_revenue``, ``avg_spending``, ``booking_count`` and the booking
dates feed the calculation. ``segment``/``rule_id``/``customer_score``, the R/F/M component
scores and any K-Means cluster are NEVER inputs.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

FORMULA_VERSION = "s2-clv-simple-v1"
HORIZON_MONTHS = 12
DAYS_PER_MONTH = Decimal("30.4375")

_MONEY_QUANT = Decimal("0.01")   # 2 decimal places for money
_RATE_QUANT = Decimal("0.0001")  # 4 decimal places for rate / months / expected bookings
_ZERO_MONEY = Decimal("0.00")
_ZERO_BOOKINGS = Decimal("0.0000")

# Recency -> future-activity multiplier (days since last booking). A customer who has not
# booked in over a year is projected to generate no future bookings (multiplier 0.00).
_RECENCY_BANDS = (
    (90, Decimal("1.00"), "RECENCY_0_90"),
    (180, Decimal("0.50"), "RECENCY_91_180"),
    (365, Decimal("0.20"), "RECENCY_181_365"),
)
_RECENCY_OVER = (Decimal("0.00"), "RECENCY_OVER_365")

# Reason codes for customers that are valid but lack the signal to project forward.
REASON_NO_BOOKING = "NO_VALID_BOOKING_ACTIVITY_FOR_PROJECTION"
REASON_NO_PAID = "NO_VALID_PAID_TRANSACTION_FOR_PROJECTION"

_PERCENTILES = ("min", "median", "p75", "p90", "max")


class CLVExperimentError(ValueError):
    """Raised when an eligible feature row cannot be turned into a valid CLV estimate."""


# --- parsing / validation ------------------------------------------------------------


def _positive_int_id(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise CLVExperimentError(f"customer_id must be a positive integer, got {value!r}.")
    return value


def _validate_booking_count(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise CLVExperimentError(f"booking_count must be a non-negative integer, got {value!r}.")
    return value


def _validate_recency(value) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise CLVExperimentError(
            f"days_since_last_booking must be a non-negative integer or null, got {value!r}."
        )
    return value


def _validate_money(value, field_name: str, *, required: bool) -> Decimal | None:
    if value is None or value == "":
        if required:
            raise CLVExperimentError(f"{field_name} is required and must be a decimal number.")
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation as exc:
        raise CLVExperimentError(f"{field_name} could not be parsed as a decimal: {value!r}.") from exc
    if not amount.is_finite():
        raise CLVExperimentError(f"{field_name} must be finite (no NaN/Infinity), got {value!r}.")
    if amount < 0:
        raise CLVExperimentError(f"{field_name} must be non-negative, got {value!r}.")
    try:
        amount.quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise CLVExperimentError(f"{field_name} exceeds supported decimal precision.") from exc
    return amount


def _parse_date(value, field_name: str) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise CLVExperimentError(f"{field_name} must be an ISO date, got {value!r}.") from exc
    raise CLVExperimentError(f"{field_name} must be an ISO date, got {value!r}.")


@dataclass(frozen=True)
class _ValidatedRow:
    customer_id: int
    total_revenue: Decimal
    avg_spending: Decimal | None
    booking_count: int
    recency_days: int | None
    as_of_date: date
    first_booking_date: date | None
    last_booking_date: date | None
    as_of_date_raw: str
    data_version: str | None


def _validate_row(row: dict) -> _ValidatedRow:
    """Parse and hard-validate one eligible Feature Dataset row; fail fast on bad data."""
    customer_id = _positive_int_id(row.get("customer_id"))
    total_revenue = _validate_money(row.get("total_revenue"), "total_revenue", required=True)
    assert total_revenue is not None
    avg_spending = _validate_money(row.get("avg_spending"), "avg_spending", required=False)
    booking_count = _validate_booking_count(row.get("booking_count"))
    recency_days = _validate_recency(row.get("days_since_last_booking"))

    as_of_date = _parse_date(row.get("as_of_date"), "as_of_date")
    if as_of_date is None:
        raise CLVExperimentError(f"Customer {customer_id}: as_of_date is required.")
    first_booking_date = _parse_date(row.get("first_booking_date"), "first_booking_date")
    last_booking_date = _parse_date(row.get("last_booking_date"), "last_booking_date")

    for label, booking_date in (("first_booking_date", first_booking_date), ("last_booking_date", last_booking_date)):
        if booking_date is not None and booking_date > as_of_date:
            raise CLVExperimentError(f"Customer {customer_id}: {label} {booking_date} is after as_of_date {as_of_date}.")
    if first_booking_date is not None and last_booking_date is not None and first_booking_date > last_booking_date:
        raise CLVExperimentError(
            f"Customer {customer_id}: first_booking_date {first_booking_date} is after "
            f"last_booking_date {last_booking_date}."
        )

    if booking_count > 0 and (first_booking_date is None or last_booking_date is None):
        raise CLVExperimentError(
            f"Customer {customer_id}: booking_count is {booking_count} but "
            "first_booking_date/last_booking_date is missing."
        )
    # If both recency signals are present they must agree with as_of_date (Feature Dataset
    # computes days_since_last_booking = (as_of_date - last_booking_date).days).
    if last_booking_date is not None and recency_days is not None:
        expected = (as_of_date - last_booking_date).days
        if expected != recency_days:
            raise CLVExperimentError(
                f"Customer {customer_id}: days_since_last_booking {recency_days} is inconsistent with "
                f"last_booking_date {last_booking_date} and as_of_date {as_of_date} (expected {expected})."
            )

    data_version = row.get("data_version")
    if data_version is not None and not isinstance(data_version, str):
        raise CLVExperimentError(f"Customer {customer_id}: data_version must be a string or null.")

    return _ValidatedRow(
        customer_id=customer_id,
        total_revenue=total_revenue,
        avg_spending=avg_spending,
        booking_count=booking_count,
        recency_days=recency_days,
        as_of_date=as_of_date,
        first_booking_date=first_booking_date,
        last_booking_date=last_booking_date,
        as_of_date_raw=as_of_date.isoformat(),
        data_version=data_version,
    )


# --- per-customer CLV ----------------------------------------------------------------


def _multiplier_and_reason(recency_days: int) -> tuple[Decimal, str]:
    for threshold, multiplier, reason in _RECENCY_BANDS:
        if recency_days <= threshold:
            return multiplier, reason
    return _RECENCY_OVER


def compute_customer_clv(row: dict) -> dict:
    """Compute the CLV simple estimate row for one eligible Feature Dataset row.

    Money stays in ``Decimal`` throughout; values are quantized only for the output. The
    projection needs both a booking cadence (booking_count > 0 and a non-null recency) and a
    spend-per-booking (``avg_spending``); when either is missing the customer keeps its
    historical revenue and gets a zero projection with an explicit reason code. It never
    derives avg_spending as total_revenue / booking_count -- those metrics have different
    scopes in the Feature Dataset contract.
    """
    valid = _validate_row(row)
    historical_value = valid.total_revenue.quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP)
    avg_spending_out = (
        valid.avg_spending.quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP)
        if valid.avg_spending is not None else None
    )

    base = {
        "customer_id": valid.customer_id,
        "historical_value": historical_value,
        "avg_spending": avg_spending_out,
        "horizon_months": HORIZON_MONTHS,
        "as_of_date": valid.as_of_date_raw,
        "data_version": valid.data_version,
        "formula_version": FORMULA_VERSION,
    }

    def _no_projection(reason: str) -> dict:
        return {
            **base,
            "observation_months": None,
            "historical_booking_rate": None,
            "activity_multiplier": None,
            "expected_future_bookings": _ZERO_BOOKINGS,
            "projected_future_value": _ZERO_MONEY,
            "clv_simple_total": historical_value,
            "projection_reason": reason,
        }

    if valid.booking_count == 0 or valid.recency_days is None:
        # Valid state (incl. booking_count=0 with total_revenue>0): keep historical revenue,
        # no cadence to project from.
        return _no_projection(REASON_NO_BOOKING)
    if valid.avg_spending is None:
        return _no_projection(REASON_NO_PAID)

    assert valid.first_booking_date is not None
    observation_days = (valid.as_of_date - valid.first_booking_date).days + 1
    observation_months = max(Decimal(1), Decimal(observation_days) / DAYS_PER_MONTH)
    historical_booking_rate = Decimal(valid.booking_count) / observation_months
    multiplier, reason = _multiplier_and_reason(valid.recency_days)
    expected_future_bookings = historical_booking_rate * Decimal(HORIZON_MONTHS) * multiplier
    projected_future_value = (valid.avg_spending * expected_future_bookings).quantize(
        _MONEY_QUANT, rounding=ROUND_HALF_UP
    )

    return {
        **base,
        "observation_months": observation_months.quantize(_RATE_QUANT, rounding=ROUND_HALF_UP),
        "historical_booking_rate": historical_booking_rate.quantize(_RATE_QUANT, rounding=ROUND_HALF_UP),
        "activity_multiplier": multiplier,
        "expected_future_bookings": expected_future_bookings.quantize(_RATE_QUANT, rounding=ROUND_HALF_UP),
        "projected_future_value": projected_future_value,
        "clv_simple_total": historical_value + projected_future_value,
        "projection_reason": reason,
    }


# --- aggregation / report ------------------------------------------------------------


def _percentile(sorted_values: list[Decimal], fraction: Decimal) -> Decimal:
    """Linear-interpolation percentile over a sorted Decimal list (numpy 'linear' method)."""
    n = len(sorted_values)
    if n == 1:
        return sorted_values[0]
    rank = fraction * Decimal(n - 1)
    low = int(rank)
    high = min(low + 1, n - 1)
    frac = rank - Decimal(low)
    return sorted_values[low] + (sorted_values[high] - sorted_values[low]) * frac


def _summary(values: list[Decimal]) -> dict:
    if not values:
        return {key: None for key in (*_PERCENTILES, "total")}
    ordered = sorted(values)

    def quant(amount: Decimal) -> Decimal:
        return amount.quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP)

    return {
        "min": quant(ordered[0]),
        "median": quant(_percentile(ordered, Decimal("0.50"))),
        "p75": quant(_percentile(ordered, Decimal("0.75"))),
        "p90": quant(_percentile(ordered, Decimal("0.90"))),
        "max": quant(ordered[-1]),
        "total": quant(sum(ordered, start=Decimal("0"))),
    }


def _reproducibility_checksum(config: dict, rows: list[dict]) -> str:
    payload = json.dumps(
        {"config": config, "rows": sorted(rows, key=lambda r: r["customer_id"])},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass
class CLVExperimentResult:
    rows: list[dict] = field(default_factory=list)
    report: dict = field(default_factory=dict)


def build_clv_experiment(
    feature_rows: list[dict],
    eligible_customer_ids: list[int],
    *,
    source_run_id: str,
    prevalidation_run_id: str,
    as_of_date: str | None,
    data_version: str | None,
) -> CLVExperimentResult:
    """Compute CLV simple estimates for every eligible customer and build the report dict.

    An eligible customer with no Feature Dataset row is a hard error (no silent drop).
    """
    eligible_sorted = sorted({_positive_int_id(cid) for cid in eligible_customer_ids})
    if not eligible_sorted:
        raise CLVExperimentError("No eligible customers to estimate CLV for.")
    eligible_ids = set(eligible_sorted)

    rows_by_id: dict[int, dict] = {}
    for row in feature_rows:
        raw_id = row.get("customer_id")
        try:
            customer_id = _positive_int_id(raw_id)
        except CLVExperimentError:
            continue  # eligibility is the S2-DATA-01 gate; unrelated malformed rows are ignored
        if customer_id not in eligible_ids:
            continue
        if customer_id in rows_by_id:
            raise CLVExperimentError(f"Duplicate customer_id {customer_id} in the Feature Dataset.")
        rows_by_id[customer_id] = row

    output_rows: list[dict] = []
    for customer_id in eligible_sorted:
        row = rows_by_id.get(customer_id)
        if row is None:
            raise CLVExperimentError(
                f"Eligible customer_id {customer_id} is missing from the Feature Dataset."
            )
        computed = compute_customer_clv(row)
        computed["source_run_id"] = source_run_id
        computed["prevalidation_run_id"] = prevalidation_run_id
        output_rows.append(computed)

    projected = [r for r in output_rows if r["projection_reason"].startswith("RECENCY_")]
    no_projection: dict[str, int] = {}
    for r in output_rows:
        if not r["projection_reason"].startswith("RECENCY_"):
            no_projection[r["projection_reason"]] = no_projection.get(r["projection_reason"], 0) + 1

    config = {
        "formula_version": FORMULA_VERSION,
        "horizon_months": HORIZON_MONTHS,
        "days_per_month": str(DAYS_PER_MONTH),
        "recency_multiplier_table": {
            "0..90": "1.00",
            "91..180": "0.50",
            "181..365": "0.20",
            ">365": "0.00",
        },
        "rounding_policy": {
            "money": "2 decimals, ROUND_HALF_UP",
            "rate_months_expected_bookings": "4 decimals, ROUND_HALF_UP",
        },
        "input_features": ["total_revenue", "avg_spending", "booking_count",
                           "first_booking_date", "last_booking_date", "days_since_last_booking"],
        "excluded_inputs": ["segment", "rule_id", "rule_version", "customer_score",
                            "recency_score", "frequency_score", "monetary_score", "kmeans_cluster"],
    }

    report = {
        "experiment": "S2-ANL-06 CLV simple estimate (exploratory revenue proxy)",
        "formula_version": FORMULA_VERSION,
        "source_run_id": source_run_id,
        "prevalidation_run_id": prevalidation_run_id,
        "as_of_date": as_of_date,
        "data_version": data_version,
        "config": config,
        "eligible_customer_count": len(output_rows),
        "projected_customer_count": len(projected),
        "no_projection_by_reason": no_projection,
        "summary": {
            "historical_value": _summary([r["historical_value"] for r in output_rows]),
            "projected_future_value": _summary([r["projected_future_value"] for r in output_rows]),
            "clv_simple_total": _summary([r["clv_simple_total"] for r in output_rows]),
        },
        "disclaimer": (
            "Ước lượng rule-based, KHÔNG phải forecast đã backtest và KHÔNG phải net-profit CLV; "
            "chỉ là revenue proxy để khám phá/ưu tiên retention."
        ),
        "reproducibility_checksum": _reproducibility_checksum(config, output_rows),
    }
    return CLVExperimentResult(rows=output_rows, report=report)
