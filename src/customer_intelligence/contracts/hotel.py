from .common import ApiEnvelope, ContractModel, PageData


class Hotel(ContractModel):
    id: int
    name: str
    address: str
    city: str
    price_min: float
    price_max: float
    rating: float
    review_count: int
    status: str


HotelResponse = ApiEnvelope[Hotel]
HotelListResponse = ApiEnvelope[PageData[Hotel]]
