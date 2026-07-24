import json
from pathlib import Path

from customer_intelligence.contracts.booking import BookingListResponse
from customer_intelligence.contracts.customer import CustomerListResponse
from customer_intelligence.contracts.hotel import HotelListResponse


ROOT = Path(__file__).parents[2]


def load(name):
    return json.loads((ROOT / "team-b-api-contract" / "mock-data" / name).read_text(encoding="utf-8"))


def test_customer_fixture_matches_contract():
    response = CustomerListResponse.model_validate(load("customers.json"))
    assert response.data.items[0].id == 1


def test_booking_fixture_matches_contract():
    response = BookingListResponse.model_validate(load("bookings.json"))
    assert response.data.items[0].total_amount == 1600000


def test_hotel_fixture_matches_contract():
    response = HotelListResponse.model_validate(load("hotels.json"))
    assert response.data.items[0].city == "Nha Trang"
