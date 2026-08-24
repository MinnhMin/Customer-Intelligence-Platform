"""Local HTTP stand-in for the unavailable Team A list API.

It serves the deterministic reconciliation fixture only; it is not a Team A
production implementation.
"""

from fastapi import FastAPI

from customer_intelligence.reconciliation.fixture import (
    AS_OF_DATE,
    _customer_specs,
    _reference_hotels,
    build_raw_pages,
)


_PAGES = build_raw_pages(_reference_hotels(), _customer_specs(), AS_OF_DATE)
app = FastAPI(title="Team A Mock API")


@app.get("/api/v1/customers")
def customers() -> dict:
    return _PAGES["customers"]


@app.get("/api/v1/hotels")
def hotels() -> dict:
    return _PAGES["hotels"]


@app.get("/api/v1/bookings")
def bookings() -> dict:
    return _PAGES["bookings"]


@app.get("/api/v1/transactions")
def transactions() -> dict:
    return _PAGES["transactions"]
