from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field


T = TypeVar("T")


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="ignore")


class ApiEnvelope(ContractModel, Generic[T]):
    success: bool
    message: str
    data: T | None


class SourcePagination(ContractModel):
    """Team A's top-level `pagination` block, a sibling of `data`.

    Distinct from PageData below, which nests `items`/`limit` *inside* `data`
    and does not describe what Team A publishes. Team A sends page, page_size
    and total alongside a plain `data` array, so that is what is modelled here.

    Validated strictly: these three numbers decide whether a read is complete,
    so a string "1" is a contract fault worth surfacing rather than something
    to quietly coerce.
    """

    model_config = ConfigDict(extra="ignore", strict=True)

    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    total: int = Field(ge=0)


# Not the Team A contract: kept for the shape some other producer may use.
# The Team A response is modelled by SourcePagination above.
class PageData(ContractModel, Generic[T]):
    items: list[T] = Field(default_factory=list)
    page: int = Field(ge=1)
    limit: int = Field(ge=1)
    total: int = Field(ge=0)
