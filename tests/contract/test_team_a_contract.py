import json
from pathlib import Path

import pytest

from customer_intelligence.contracts.booking import BookingListResponse
from customer_intelligence.contracts.customer import CustomerListResponse
from customer_intelligence.contracts.hotel import HotelListResponse
from customer_intelligence.contracts.transaction import TransactionListResponse

# Team A field contract: types, nullability, parsing.
pytestmark = pytest.mark.core_dq


ROOT = Path(__file__).parents[2]


def load(name):
    return json.loads((ROOT / "team-b-api-contract" / "mock-data" / name).read_text(encoding="utf-8"))


def test_customer_fixture_matches_contract():
    response = CustomerListResponse.model_validate(load("customers.json"))
    assert response.data[0].gender == "male"


def test_booking_fixture_matches_contract():
    response = BookingListResponse.model_validate(load("bookings.json"))
    assert response.data[0].total_amount == 120


def test_hotel_fixture_matches_contract():
    response = HotelListResponse.model_validate(load("hotels.json"))
    assert response.data[0].city == "Ho Chi Minh City"


def test_transaction_fixture_matches_contract():
    response = TransactionListResponse.model_validate(load("transactions.json"))
    assert response.data[0].status == "paid"
