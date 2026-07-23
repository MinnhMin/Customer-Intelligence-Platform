from datetime import date

from customer_intelligence.contracts.booking import Booking
from customer_intelligence.contracts.customer import Customer
from customer_intelligence.customer360.metrics import compute_customer_metrics
from customer_intelligence.customer360.normalization import normalize_customer
from customer_intelligence.contracts.hotel import Hotel
from customer_intelligence.datasets.feature_dataset import build_feature_dataset


def test_normalization_is_explicit_and_deterministic():
    customer = Customer.model_validate({
        "id": 1, "full_name": "  Nguyễn   Văn An ", "email": "AN.NGUYEN@example.com",
        "phone": "098 765 4321", "status": "active", "created_at": "2026-07-23T09:00:00Z",
    })
    normalized = normalize_customer(customer)
    assert normalized.full_name == "Nguyễn Văn An"
    assert str(normalized.email) == "an.nguyen@example.com"
    assert normalized.phone == "0987654321"


def test_metrics_use_completed_revenue_and_ignore_cancelled_booking():
    customer = Customer.model_validate({
        "id": 1, "full_name": "A", "email": "a@example.com", "phone": "123456789",
        "status": "active", "created_at": "2026-07-23T09:00:00Z",
    })
    bookings = [
        Booking.model_validate({"id": 1, "customer_id": 1, "hotel_id": 10, "check_in": "2026-07-01", "check_out": "2026-07-03", "number_of_guests": 2, "room_type": "double", "total_amount": 100, "status": "completed", "created_at": "2026-06-01T00:00:00Z"}),
        Booking.model_validate({"id": 2, "customer_id": 1, "hotel_id": 10, "check_in": "2026-07-04", "check_out": "2026-07-05", "number_of_guests": 1, "room_type": "single", "total_amount": 200, "status": "cancelled", "created_at": "2026-06-02T00:00:00Z"}),
    ]
    result = compute_customer_metrics(customer.id, bookings, date(2026, 7, 23))
    assert result["booking_count"] == 1
    assert result["total_revenue"] == 100
    assert result["favorite_hotel_id"] == 10


def test_feature_dataset_maps_favorite_location():
    customer = Customer.model_validate({"id": 1, "full_name": "A", "email": "a@example.com", "phone": "123456789", "status": "active", "created_at": "2026-07-23T09:00:00Z"})
    hotel = Hotel.model_validate({"id": 10, "name": "Hotel", "address": "Address", "city": "Đà Nẵng", "price_min": 1, "price_max": 2, "rating": 4, "review_count": 1, "status": "active"})
    booking = Booking.model_validate({"id": 1, "customer_id": 1, "hotel_id": 10, "check_in": "2026-07-01", "check_out": "2026-07-03", "number_of_guests": 2, "room_type": "double", "total_amount": 100, "status": "completed", "created_at": "2026-06-01T00:00:00Z"})
    result = build_feature_dataset([customer], [hotel], [booking], date(2026, 7, 23))
    assert result[0]["favorite_location"] == "Đà Nẵng"
