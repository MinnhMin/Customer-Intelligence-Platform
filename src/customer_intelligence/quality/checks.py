from customer_intelligence.contracts.booking import Booking
from customer_intelligence.contracts.customer import Customer
from customer_intelligence.contracts.hotel import Hotel


def orphan_bookings(customers: list[Customer], hotels: list[Hotel], bookings: list[Booking]) -> list[Booking]:
    customer_ids = {customer.id for customer in customers}
    hotel_ids = {hotel.id for hotel in hotels}
    return [booking for booking in bookings if booking.customer_id not in customer_ids or booking.hotel_id not in hotel_ids]
