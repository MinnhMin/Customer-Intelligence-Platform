from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field


T = TypeVar("T")


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="ignore")


class ApiEnvelope(ContractModel, Generic[T]):
    success: bool
    message: str
    data: T | None


class PageData(ContractModel, Generic[T]):
    items: list[T] = Field(default_factory=list)
    page: int = Field(ge=1)
    limit: int = Field(ge=1)
    total: int = Field(ge=0)
