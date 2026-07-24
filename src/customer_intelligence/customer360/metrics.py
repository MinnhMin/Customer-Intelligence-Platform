from collections import Counter
from datetime import date

from customer_intelligence.contracts.booking import Booking, BookingStatus


def compute_customer_metrics(customer_id: int, bookings: list[Booking], as_of_date: date) -> dict:
    customer_bookings = [b for b in bookings if b.customer_id == customer_id and b.check_in <= as_of_date]
    valid = [b for b in customer_bookings if b.status != BookingStatus.cancelled]
    hotels = Counter(b.hotel_id for b in valid)
    favorite_hotel = min(hotels, key=lambda hotel_id: (-hotels[hotel_id], hotel_id)) if hotels else None
    first = min((b.check_in for b in valid), default=None)
    last = max((b.check_out for b in valid), default=None)
    total_revenue = sum(b.total_amount for b in valid if b.status == BookingStatus.completed)
    return {
        "customer_id": customer_id,
        "booking_count": len(valid),
        "total_revenue": total_revenue,
        "avg_spending": total_revenue / len(valid) if valid else None,
        "first_booking_date": first,
        "last_booking_date": last,
        "days_since_last_booking": (as_of_date - last).days if last else None,
        "favorite_hotel_id": favorite_hotel,
        "as_of_date": as_of_date,
        "data_version": "sprint1-draft-v0.1",
    }
