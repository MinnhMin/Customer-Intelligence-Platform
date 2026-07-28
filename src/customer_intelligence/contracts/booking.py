from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from .common import ApiEnvelope, ContractModel


class BookingStatus(StrEnum):
    pending = "pending"
    confirmed = "confirmed"
    cancelled = "cancelled"
    completed = "completed"


class Booking(ContractModel):
    id: int
    customer_id: int
    hotel_id: int
    promotion_id: int | None
    booking_date: date
    check_in: date
    check_out: date
    total_amount: Decimal
    currency: str
    status: BookingStatus
    created_at: datetime
    updated_at: datetime


BookingResponse = ApiEnvelope[Booking]
BookingListResponse = ApiEnvelope[list[Booking]]
