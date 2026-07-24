from collections.abc import Iterator

import httpx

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

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()

    def _records(self, path: str, model, **filters) -> Iterator:
        self.raw_pages[path] = []
        response = self._client.get(path, params=filters or None)
        try:
            response.raise_for_status()
            payload = response.json()
            self.raw_pages[path].append(payload)
            envelope = ApiEnvelope[list[model]].model_validate(payload)
            if not envelope.success or envelope.data is None:
                raise TeamAApiError(f"Team A returned an unsuccessful response for {path}")
            yield from envelope.data
        except TeamAApiError:
            raise
        except (httpx.HTTPError, AttributeError, KeyError, TypeError, ValueError) as exc:
            raise TeamAApiError(f"Invalid Team A response for {path}: {exc}") from exc

    def customers(self) -> Iterator[Customer]:
        return self._records("/customers", Customer)

    def hotels(self) -> Iterator[Hotel]:
        return self._records("/hotels", Hotel)

    def bookings(self) -> Iterator[Booking]:
        return self._records("/bookings", Booking)

    def transactions(self) -> Iterator[Transaction]:
        return self._records("/transactions", Transaction)
