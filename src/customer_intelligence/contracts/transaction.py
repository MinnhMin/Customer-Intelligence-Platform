from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from .common import ApiEnvelope, ContractModel


class TransactionStatus(StrEnum):
    pending = "pending"
    paid = "paid"
    failed = "failed"
    refunded = "refunded"


class Transaction(ContractModel):
    id: int
    booking_id: int
    payment_method: str
    amount: Decimal
    currency: str
    status: TransactionStatus
    provider_ref: str | None
    created_at: datetime
    updated_at: datetime


TransactionResponse = ApiEnvelope[Transaction]
TransactionListResponse = ApiEnvelope[list[Transaction]]
