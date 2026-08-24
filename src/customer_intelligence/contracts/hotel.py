from datetime import datetime

from .common import ApiEnvelope, ContractModel


class Hotel(ContractModel):
    id: int
    name: str
    address: str | None
    city: str | None
    country: str | None
    star_rating: int | None
    description: str | None
    created_at: datetime
    updated_at: datetime


HotelResponse = ApiEnvelope[Hotel]
HotelListResponse = ApiEnvelope[list[Hotel]]
