import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from customer_intelligence.contracts.booking import BookingListResponse
from customer_intelligence.contracts.customer import CustomerListResponse
from customer_intelligence.contracts.hotel import Hotel, HotelListResponse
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


# --- Hotel: required key, nullable value ------------------------------------
#
# Team A confirmed these five fields carry a null *value*; they did not make the
# keys optional, and HotelRead lists all nine keys as required. "Nullable" and
# "may be absent" are different statements about a contract, so they get separate
# tests here rather than one test that only checks "it fails".

HOTEL_NULLABLE_FIELDS = ("address", "city", "country", "star_rating", "description")


def _hotel(**overrides) -> dict:
    """A HotelRead row with every key present. Synthetic values, no real property."""
    row = {
        "id": 1,
        "name": "Contract Fixture Hotel",
        "address": "1 Example Street",
        "city": "Da Nang",
        "country": "Vietnam",
        "star_rating": 4,
        "description": "Fixture row used by the contract tests.",
        "created_at": "2026-07-23T09:00:00Z",
        "updated_at": "2026-07-23T09:00:00Z",
    }
    row.update(overrides)
    return row


@pytest.mark.parametrize("field", HOTEL_NULLABLE_FIELDS)
def test_hotel_nullable_field_accepts_a_null_value(field):
    hotel = Hotel.model_validate(_hotel(**{field: None}))

    assert getattr(hotel, field) is None


@pytest.mark.parametrize("field", HOTEL_NULLABLE_FIELDS)
def test_hotel_nullable_field_is_still_a_required_key(field):
    """Nullable value, required key: an absent key stays a contract violation."""
    payload = _hotel()
    del payload[field]

    with pytest.raises(ValidationError) as error:
        Hotel.model_validate(payload)

    assert [(e["loc"], e["type"]) for e in error.value.errors()] == [((field,), "missing")]


def test_hotel_name_rejects_a_null_value():
    """name was not part of what Team A relaxed."""
    with pytest.raises(ValidationError) as error:
        Hotel.model_validate(_hotel(name=None))

    # A present-but-null value, which is a different fault from an absent key.
    assert [(e["loc"], e["type"]) for e in error.value.errors()] == [(("name",), "string_type")]


def test_hotel_name_rejects_an_absent_key():
    payload = _hotel()
    del payload["name"]

    with pytest.raises(ValidationError) as error:
        Hotel.model_validate(payload)

    assert [(e["loc"], e["type"]) for e in error.value.errors()] == [(("name",), "missing")]
