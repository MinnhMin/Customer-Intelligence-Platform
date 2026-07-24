from datetime import datetime

from .common import ApiEnvelope, ContractModel


class Hotel(ContractModel):
    id: int
    name: str
    address: str
    city: str
    country: str
    star_rating: int
    description: str
    created_at: datetime
    updated_at: datetime


HotelResponse = ApiEnvelope[Hotel]
HotelListResponse = ApiEnvelope[list[Hotel]]
