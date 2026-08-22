from datetime import date
from decimal import Decimal

import pytest

from customer_intelligence.contracts.booking import Booking
from customer_intelligence.contracts.customer import Customer
from customer_intelligence.contracts.hotel import Hotel
from customer_intelligence.contracts.transaction import Transaction
from customer_intelligence.customer360.metrics import compute_customer_metrics
from customer_intelligence.customer360.normalization import normalize_customer
from customer_intelligence.datasets.customer_dataset import build_customer_dataset
from customer_intelligence.datasets.feature_dataset import build_feature_dataset

# Customer metrics and feature values.
pytestmark = pytest.mark.core_dq


def _customer(**overrides) -> Customer:
    base = {
        "id": 1, "full_name": "A", "email": "a@example.com", "phone": "123456789",
        "gender": "male", "date_of_birth": "1990-01-01", "nationality": "Vietnamese",
        "created_at": "2026-07-23T09:00:00Z", "updated_at": "2026-07-23T09:00:00Z",
    }
    base.update(overrides)
    return Customer.model_validate(base)


def _booking(**overrides) -> Booking:
    base = {
        "id": 1, "customer_id": 1, "hotel_id": 10, "promotion_id": None,
        "booking_date": "2026-06-01", "check_in": "2026-07-01", "check_out": "2026-07-03",
        "total_amount": "100.00", "currency": "USD", "status": "completed",
        "created_at": "2026-06-01T00:00:00Z", "updated_at": "2026-06-01T00:00:00Z",
    }
    base.update(overrides)
    return Booking.model_validate(base)


def _transaction(**overrides) -> Transaction:
    base = {
        "id": 1, "booking_id": 1, "payment_method": "credit_card", "amount": "100.00",
        "currency": "USD", "status": "paid", "provider_ref": None,
        "created_at": "2026-06-01T00:00:00Z", "updated_at": "2026-06-01T00:00:00Z",
    }
    base.update(overrides)
    return Transaction.model_validate(base)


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


def test_booking_count_uses_booking_date_and_confirmed_completed_only():
    # docs/sprint1/minh/total_booking.md: booking_date <= as_of_date, status in {confirmed, completed}.
    bookings = [
        # check_in is after as_of_date, but booking_date is not -- must still count (booking_date is the scope field, not check_in).
        _booking(id=1, status="completed", booking_date="2026-06-10", check_in="2026-08-01"),
        _booking(id=2, status="confirmed", booking_date="2026-07-20"),
        _booking(id=3, status="cancelled", booking_date="2026-06-15"),
        _booking(id=4, status="pending", booking_date="2026-07-05"),
    ]
    result = compute_customer_metrics(1, bookings, [], {b.id: b for b in bookings}, date(2026, 7, 23))
    assert result["booking_count"] == 2
    assert result["first_booking_date"] == date(2026, 6, 10)
    assert result["last_booking_date"] == date(2026, 7, 20)
    assert result["days_since_last_booking"] == 3


def test_total_revenue_comes_from_paid_transactions_not_booking_total_amount():
    booking = _booking(id=1, status="completed", total_amount="999.00")
    transaction = _transaction(id=1, booking_id=1, amount="120.00", status="paid")
    result = compute_customer_metrics(1, [booking], [transaction], {booking.id: booking}, date(2026, 7, 23))
    assert result["total_revenue"] == Decimal("120.00")
    assert result["avg_spending"] == Decimal("120.00")


def test_avg_spending_uses_distinct_booking_ids_with_paid_transaction():
    b1 = _booking(id=1, status="completed")
    b2 = _booking(id=2, status="completed")
    t1 = _transaction(id=1, booking_id=1, amount="100.00")
    t2 = _transaction(id=2, booking_id=1, amount="50.00")
    t3 = _transaction(id=3, booking_id=2, amount="150.00")
    bookings_by_id = {1: b1, 2: b2}
    result = compute_customer_metrics(1, [b1, b2], [t1, t2, t3], bookings_by_id, date(2026, 7, 23))
    assert result["total_revenue"] == Decimal("300.00")
    assert result["avg_spending"] == Decimal("150.00")


def test_avg_spending_rounds_half_up_to_two_decimal_places():
    for amounts, expected in [
        (["100.00", "0.00", "0.00"], Decimal("33.33")),
        (["5.00"] + ["0.00"] * 7, Decimal("0.63")),
    ]:
        bookings = [_booking(id=index) for index in range(1, len(amounts) + 1)]
        transactions = [
            _transaction(id=index, booking_id=index, amount=amount)
            for index, amount in enumerate(amounts, start=1)
        ]

        result = compute_customer_metrics(
            1, bookings, transactions, {booking.id: booking for booking in bookings}, date(2026, 7, 23),
        )

        assert result["avg_spending"] == expected


def test_no_valid_transactions_gives_zero_revenue_and_null_avg_spending():
    booking = _booking(id=1, status="completed")
    result = compute_customer_metrics(1, [booking], [], {1: booking}, date(2026, 7, 23))
    assert result["total_revenue"] == Decimal("0")
    assert result["avg_spending"] is None


def test_favorite_hotel_uses_completed_scope_only():
    bookings = [
        _booking(id=1, status="completed", hotel_id=10),
        _booking(id=2, status="completed", hotel_id=10),
        _booking(id=3, status="confirmed", hotel_id=5),
        _booking(id=4, status="confirmed", hotel_id=5),
        _booking(id=5, status="confirmed", hotel_id=5),
    ]
    result = compute_customer_metrics(1, bookings, [], {b.id: b for b in bookings}, date(2026, 7, 23))
    assert result["favorite_hotel_id"] == 10


def test_favorite_hotel_counts_distinct_booking_id_not_records():
    # feature_dataset_contract.md section 3: favorite_hotel_id ranks by
    # COUNT(DISTINCT booking.id) -- a repeated booking.id must not inflate a hotel's count.
    bookings = [
        _booking(id=1, status="completed", hotel_id=10),
        _booking(id=1, status="completed", hotel_id=10),  # duplicate row, same booking.id
        _booking(id=2, status="completed", hotel_id=5),
        _booking(id=3, status="completed", hotel_id=5),
    ]
    result = compute_customer_metrics(1, bookings, [], {b.id: b for b in bookings}, date(2026, 7, 23))
    assert result["favorite_hotel_id"] == 5


def test_feature_dataset_maps_favorite_location():
    customer = _customer()
    hotel = Hotel.model_validate({
        "id": 10, "name": "Hotel", "address": "Address", "city": "  Đà Nẵng  ", "country": "Vietnam",
        "star_rating": 4, "description": "Description",
        "created_at": "2026-07-23T00:00:00Z", "updated_at": "2026-07-23T00:00:00Z",
    })
    booking = _booking()
    result = build_feature_dataset(
        [customer], [hotel], [booking], [], {booking.id: booking}, run_id="run-1", as_of_date=date(2026, 7, 23),
    )
    assert result.features[0]["favorite_location"] == "Đà Nẵng"
    assert result.audit_events == []


# Three ways the favourite hotel can carry no usable city. All three are legal
# under the Team A contract -- the row parses and the run continues -- and all
# three leave favorite_location underivable, so all three are the same Data
# Quality Issue. Which values the contract allows is locked in
# tests/contract/test_team_a_contract.py, not here.
@pytest.mark.parametrize("city", [None, "", "   "])
def test_a_favorite_hotel_without_a_usable_city_nulls_the_location_and_records_one_issue(city):
    customer = _customer()
    hotel = Hotel.model_validate({
        "id": 10, "name": "Hotel", "address": "Address", "city": city, "country": "Vietnam",
        "star_rating": 4, "description": "Description",
        "created_at": "2026-07-23T00:00:00Z", "updated_at": "2026-07-23T00:00:00Z",
    })
    booking = _booking()

    result = build_feature_dataset(
        [customer], [hotel], [booking], [], {booking.id: booking}, run_id="run-1", as_of_date=date(2026, 7, 23),
    )

    # The id survives; only the derived location is dropped.
    assert result.features[0]["favorite_hotel_id"] == 10
    assert result.features[0]["favorite_location"] is None

    assert len(result.audit_events) == 1
    event = result.audit_events[0]
    assert event["event_type"] == "favorite_hotel_city_missing"
    assert event["event_category"] == "data_quality_issue"
    assert event["source_endpoint"] == "/hotels"
    assert event["source_record_id"] == 10
    assert event["customer_id"] == 1
    assert event["field"] == "city"
    assert event["action"] == "null_favorite_location"
    assert event["reason"] == (
        "Favorite hotel's city is null, empty or whitespace-only, "
        "so favorite_location cannot be derived."
    )
    # Recorded as received: a null stays null, never a stand-in string.
    assert event["raw_value"] == city
    # Nothing identifying about the hotel travels with the event.
    assert "Hotel" not in repr(event) and "Address" not in repr(event)


def test_favorite_hotel_kept_when_hotel_missing_and_location_nulled():
    customer = _customer()
    booking = _booking(hotel_id=9999)
    result = build_feature_dataset(
        [customer], [], [booking], [], {booking.id: booking}, run_id="run-1", as_of_date=date(2026, 7, 23),
    )
    assert result.features[0]["favorite_hotel_id"] == 9999
    assert result.features[0]["favorite_location"] is None
    # Exactly one event: an unmapped hotel is not also reported as a missing city.
    assert [event["event_type"] for event in result.audit_events] == ["favorite_hotel_unmapped"]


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
    customer = _customer()

    profile = build_customer_dataset([customer])
    result = build_feature_dataset([customer], [], [], [], {}, run_id="run-1", as_of_date=date(2026, 7, 23))

    assert profile[0]["customer_id"] == 1
    assert result.features == [{
        "customer_id": 1,
        "booking_count": 0,
        "total_revenue": Decimal("0"),
        "avg_spending": None,
        "first_booking_date": None,
        "last_booking_date": None,
        "days_since_last_booking": None,
        "favorite_hotel_id": None,
        "as_of_date": date(2026, 7, 23),
        "data_version": "sprint1",
        "favorite_location": None,
    }]
    # No favourite hotel means there is no hotel to report on: no issue is raised.
    assert result.audit_events == []
