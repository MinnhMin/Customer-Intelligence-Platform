from collections.abc import Iterator
from datetime import datetime, timezone

import httpx
from pydantic import ValidationError

from customer_intelligence.contracts.booking import Booking
from customer_intelligence.contracts.common import ApiEnvelope
from customer_intelligence.contracts.customer import Customer
from customer_intelligence.contracts.hotel import Hotel
from customer_intelligence.contracts.transaction import Transaction


class TeamAApiError(RuntimeError):
    """Raised when Team A returns an unusable response."""


class TeamAClient:
    def __init__(self, base_url: str, timeout: float = 10.0, client: httpx.Client | None = None):
        self._client = client or httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout)
        self._owns_client = client is None
        self.raw_pages: dict[str, list[dict]] = {}
        self.fetched_at: dict[str, str] = {}
        self.parse_errors: dict[str, list[dict]] = {}

    @property
    def base_url(self) -> str:
        return str(self._client.base_url)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()

    def _records(self, path: str, model, **filters) -> Iterator:
        # Team A's list endpoints have no pagination in the current contract
        # (docs/sprint1/team_a_contract_data_dictionary.md); one GET returns
        # the full list. Revisit this if Team A adds pagination later.
        self.raw_pages[path] = []
        self.fetched_at[path] = datetime.now(timezone.utc).isoformat()
        self.parse_errors[path] = []
        response = self._client.get(path, params=filters or None)
        try:
            response.raise_for_status()
            payload = response.json()
            self.raw_pages[path].append(payload)
            # Envelope shape (success/data-is-list) is validated atomically: a
            # malformed envelope is an infrastructure failure. Individual
            # records are validated one at a time below so that one bad
            # record does not discard the whole batch (identity_business_rules.md, section 11).
            envelope = ApiEnvelope[list[dict]].model_validate(payload)
            if not envelope.success or envelope.data is None:
                raise TeamAApiError(f"Team A returned an unsuccessful response for {path}")
        except TeamAApiError:
            raise
        except (httpx.HTTPError, AttributeError, KeyError, TypeError, ValueError) as exc:
            raise TeamAApiError(f"Invalid Team A response for {path}: {exc}") from exc

        for item in envelope.data:
            try:
                yield model.model_validate(item)
            except ValidationError as exc:
                self.parse_errors[path].append({"raw": item, "error": str(exc), "errors": exc.errors()})

    def customers(self) -> Iterator[Customer]:
        return self._records("/customers", Customer)

    def hotels(self) -> Iterator[Hotel]:
        return self._records("/hotels", Hotel)

    def bookings(self) -> Iterator[Booking]:
        return self._records("/bookings", Booking)

    def transactions(self) -> Iterator[Transaction]:
        return self._records("/transactions", Transaction)
