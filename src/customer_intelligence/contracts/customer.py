from datetime import datetime

from pydantic import EmailStr

from .common import ApiEnvelope, ContractModel, PageData


class Customer(ContractModel):
    id: int
    full_name: str
    email: EmailStr
    phone: str
    status: str
    created_at: datetime


CustomerResponse = ApiEnvelope[Customer]
CustomerListResponse = ApiEnvelope[PageData[Customer]]
