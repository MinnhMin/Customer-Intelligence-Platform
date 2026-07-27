from datetime import date, datetime

from pydantic import EmailStr

from .common import ApiEnvelope, ContractModel


class Customer(ContractModel):
    id: int
    full_name: str
    email: EmailStr
    phone: str
    gender: str | None
    date_of_birth: date | None
    nationality: str | None
    created_at: datetime
    updated_at: datetime


CustomerResponse = ApiEnvelope[Customer]
CustomerListResponse = ApiEnvelope[list[Customer]]
