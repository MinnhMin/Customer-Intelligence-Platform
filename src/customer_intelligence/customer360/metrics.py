from collections import Counter
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from customer_intelligence.contracts.booking import Booking, BookingStatus
from customer_intelligence.contracts.transaction import Transaction

# docs/sprint1/minh/valid_booking_scope.md
_BOOKING_COUNT_STATUSES = (BookingStatus.confirmed, BookingStatus.completed)


def compute_customer_metrics(
    customer_id: int,
    bookings: list[Booking],
    valid_transactions: list[Transaction],
    bookings_by_id: dict[int, Booking],
    as_of_date: date,
) -> dict:
    customer_bookings = [b for b in bookings if b.customer_id == customer_id]

    # Booking Count Scope: status in {confirmed, completed} AND booking_date <= as_of_date.
    count_scope = [b for b in customer_bookings if b.status in _BOOKING_COUNT_STATUSES and b.booking_date <= as_of_date]
    booking_count = len({b.id for b in count_scope})
    first = min((b.booking_date for b in count_scope), default=None)
    last = max((b.booking_date for b in count_scope), default=None)

    # Completed Booking Scope: status == completed AND booking_date <= as_of_date.
    completed_scope = [b for b in customer_bookings if b.status == BookingStatus.completed and b.booking_date <= as_of_date]
    # feature_dataset_contract.md section 3: favorite_hotel_id ranks by
    # COUNT(DISTINCT booking.id), so a repeated booking.id must not inflate a hotel's count.
    distinct_completed = {b.id: b for b in completed_scope}.values()
    hotel_counts = Counter(b.hotel_id for b in distinct_completed)
    favorite_hotel_id = min(hotel_counts, key=lambda hotel_id: (-hotel_counts[hotel_id], hotel_id)) if hotel_counts else None

    # Paid Transaction Scope already applied by check_transactions(); attribute to
    # this customer via the transaction's booking.
    revenue_transactions = [
        t for t in valid_transactions
        if (booking := bookings_by_id.get(t.booking_id)) is not None and booking.customer_id == customer_id
    ]
    total_revenue = sum((t.amount for t in revenue_transactions), start=Decimal("0"))
    paid_booking_ids = {t.booking_id for t in revenue_transactions}
    avg_spending = (
        (total_revenue / len(paid_booking_ids)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if paid_booking_ids else None
    )

    return {
        "customer_id": customer_id,
        "booking_count": booking_count,
        "total_revenue": total_revenue,
        "avg_spending": avg_spending,
        "first_booking_date": first,
        "last_booking_date": last,
        "days_since_last_booking": (as_of_date - last).days if last else None,
        "favorite_hotel_id": favorite_hotel_id,
        "as_of_date": as_of_date,
        "data_version": "sprint1",
    }
