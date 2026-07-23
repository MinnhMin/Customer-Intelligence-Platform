from datetime import date, datetime
from enum import StrEnum

from .common import ApiEnvelope, ContractModel, PageData


class BookingStatus(StrEnum):
    pending = "pending"
    confirmed = "confirmed"
    cancelled = "cancelled"
    completed = "completed"


class Booking(ContractModel):
    id: int
    customer_id: int
    hotel_id: int
    check_in: date
    check_out: date
    number_of_guests: int
    room_type: str
    total_amount: float
    status: BookingStatus
    created_at: datetime


BookingResponse = ApiEnvelope[Booking]
BookingListResponse = ApiEnvelope[PageData[Booking]]
