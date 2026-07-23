from datetime import date

from customer_intelligence.contracts.booking import Booking
from customer_intelligence.contracts.customer import Customer
from customer_intelligence.contracts.hotel import Hotel
from customer_intelligence.customer360.metrics import compute_customer_metrics


def build_feature_dataset(customers: list[Customer], hotels: list[Hotel], bookings: list[Booking], as_of_date: date) -> list[dict]:
    hotel_cities = {hotel.id: hotel.city for hotel in hotels}
    result = []
    for customer in customers:
        metrics = compute_customer_metrics(customer.id, bookings, as_of_date)
        metrics["favorite_location"] = hotel_cities.get(metrics["favorite_hotel_id"])
        result.append(metrics)
    return result
