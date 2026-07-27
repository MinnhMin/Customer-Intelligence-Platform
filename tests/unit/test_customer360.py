from datetime import date

from customer_intelligence.contracts.booking import Booking
from customer_intelligence.contracts.customer import Customer
from customer_intelligence.customer360.metrics import compute_customer_metrics
from customer_intelligence.customer360.normalization import normalize_customer
from customer_intelligence.contracts.hotel import Hotel
from customer_intelligence.datasets.customer_dataset import build_customer_dataset
from customer_intelligence.datasets.feature_dataset import build_feature_dataset


def test_normalization_is_explicit_and_deterministic():
    customer = Customer.model_validate({
        "id": 1, "full_name": "  Nguyễn   Văn An ", "email": "AN.NGUYEN@example.com",
        "phone": "098 765 4321", "gender": "male", "date_of_birth": "1990-01-01", "nationality": "Vietnamese",
        "created_at": "2026-07-23T09:00:00Z", "updated_at": "2026-07-23T09:00:00Z",
    })
    normalized = normalize_customer(customer)
    assert normalized.full_name == "Nguyễn Văn An"
    assert str(normalized.email) == "an.nguyen@example.com"
    assert normalized.phone == "0987654321"


def test_metrics_use_completed_revenue_and_ignore_cancelled_booking():
    customer = Customer.model_validate({
        "id": 1, "full_name": "A", "email": "a@example.com", "phone": "123456789",
        "gender": "male", "date_of_birth": "1990-01-01", "nationality": "Vietnamese",
        "created_at": "2026-07-23T09:00:00Z", "updated_at": "2026-07-23T09:00:00Z",
    })
    bookings = [
        Booking.model_validate({"id": 1, "customer_id": 1, "hotel_id": 10, "promotion_id": None, "booking_date": "2026-06-01", "check_in": "2026-07-01", "check_out": "2026-07-03", "total_amount": 100, "currency": "USD", "status": "completed", "created_at": "2026-06-01T00:00:00Z", "updated_at": "2026-06-01T00:00:00Z"}),
        Booking.model_validate({"id": 2, "customer_id": 1, "hotel_id": 10, "promotion_id": None, "booking_date": "2026-06-02", "check_in": "2026-07-04", "check_out": "2026-07-05", "total_amount": 200, "currency": "USD", "status": "cancelled", "created_at": "2026-06-02T00:00:00Z", "updated_at": "2026-06-02T00:00:00Z"}),
    ]
    result = compute_customer_metrics(customer.id, bookings, date(2026, 7, 23))
    assert result["booking_count"] == 1
    assert result["total_revenue"] == 100
    assert result["favorite_hotel_id"] == 10


def test_feature_dataset_maps_favorite_location():
    customer = Customer.model_validate({"id": 1, "full_name": "A", "email": "a@example.com", "phone": "123456789", "gender": "male", "date_of_birth": "1990-01-01", "nationality": "Vietnamese", "created_at": "2026-07-23T09:00:00Z", "updated_at": "2026-07-23T09:00:00Z"})
    hotel = Hotel.model_validate({"id": 10, "name": "Hotel", "address": "Address", "city": "Đà Nẵng", "country": "Vietnam", "star_rating": 4, "description": "Description", "created_at": "2026-07-23T00:00:00Z", "updated_at": "2026-07-23T00:00:00Z"})
    booking = Booking.model_validate({"id": 1, "customer_id": 1, "hotel_id": 10, "promotion_id": None, "booking_date": "2026-06-01", "check_in": "2026-07-01", "check_out": "2026-07-03", "total_amount": 100, "currency": "USD", "status": "completed", "created_at": "2026-06-01T00:00:00Z", "updated_at": "2026-06-01T00:00:00Z"})
    result = build_feature_dataset([customer], [hotel], [booking], date(2026, 7, 23))
    assert result[0]["favorite_location"] == "Đà Nẵng"


def test_customer_dataset_maps_profile_fields_from_source():
    customer = Customer.model_validate({
        "id": 1, "full_name": "  A  ", "email": " A@EXAMPLE.COM ", "phone": "123 456 789",
        "gender": None, "date_of_birth": None, "nationality": None,
        "created_at": "2026-07-23T09:00:00Z", "updated_at": "2026-07-24T09:00:00Z",
    })

    result = build_customer_dataset([customer])

    assert result[0] == {
        "customer_id": 1,
        "name": "A",
        "email": "a@example.com",
        "phone": "123456789",
        "gender": None,
        "birthday": None,
        "nationality": None,
        "created_at": "2026-07-23T09:00:00+00:00",
        "updated_at": "2026-07-24T09:00:00+00:00",
    }


def test_customer_without_bookings_has_profile_and_empty_feature_metrics():
    customer = Customer.model_validate({
        "id": 1, "full_name": "A", "email": "a@example.com", "phone": "123456789",
        "gender": "male", "date_of_birth": "1990-01-01", "nationality": "Vietnamese",
        "created_at": "2026-07-23T09:00:00Z", "updated_at": "2026-07-23T09:00:00Z",
    })

    profile = build_customer_dataset([customer])
    features = build_feature_dataset([customer], [], [], date(2026, 7, 23))

    assert profile[0]["customer_id"] == 1
    assert features == [{
        "customer_id": 1,
        "booking_count": 0,
        "total_revenue": 0,
        "avg_spending": None,
        "first_booking_date": None,
        "last_booking_date": None,
        "days_since_last_booking": None,
        "favorite_hotel_id": None,
        "as_of_date": date(2026, 7, 23),
        "data_version": "sprint1-draft-v0.1",
        "favorite_location": None,
    }]
