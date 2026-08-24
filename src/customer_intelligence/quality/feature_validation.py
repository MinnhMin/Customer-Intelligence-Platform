from datetime import date, datetime


def _parse_date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def feature_metric_issues(row: dict) -> list[tuple[str, str, object, str]]:
    """Return booking-date consistency issues without duplicating stage policy."""
    as_of_raw = row.get("as_of_date")
    last_raw = row.get("last_booking_date")
    recency = row.get("days_since_last_booking")
    booking_count = row.get("booking_count")
    if as_of_raw in (None, "") or "last_booking_date" not in row:
        return []

    as_of_date = _parse_date(as_of_raw)
    if as_of_date is None:
        return []

    if last_raw in (None, ""):
        issues: list[tuple[str, str, object, str]] = []
        if isinstance(booking_count, int) and not isinstance(booking_count, bool) and booking_count > 0:
            issues.append((
                "missing_last_booking_date",
                "last_booking_date",
                last_raw,
                "last_booking_date is required when booking_count is positive.",
            ))
        if recency is not None and isinstance(recency, int) and not isinstance(recency, bool):
            issues.append((
                "inconsistent_recency",
                "days_since_last_booking",
                recency,
                "days_since_last_booking must be null when last_booking_date is null.",
            ))
        return issues

    last_date = _parse_date(last_raw)
    if last_date is None:
        return [(
            "invalid_last_booking_date",
            "last_booking_date",
            last_raw,
            "last_booking_date must be an ISO date.",
        )]
    if last_date > as_of_date:
        return [(
            "future_last_booking_date",
            "last_booking_date",
            last_raw,
            "last_booking_date is after as_of_date.",
        )]

    issues = []
    if isinstance(booking_count, int) and not isinstance(booking_count, bool) and booking_count == 0:
        issues.append((
            "inconsistent_booking_history",
            "last_booking_date",
            last_raw,
            "last_booking_date must be null when booking_count is zero.",
        ))
    if recency is None or isinstance(recency, bool) or not isinstance(recency, int):
        return issues
    if recency < 0:
        return issues
    expected_recency = (as_of_date - last_date).days
    if recency != expected_recency:
        issues.append((
            "inconsistent_recency",
            "days_since_last_booking",
            recency,
            "days_since_last_booking must equal as_of_date - last_booking_date.",
        ))
    return issues
