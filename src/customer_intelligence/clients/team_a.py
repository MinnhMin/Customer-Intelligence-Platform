from collections.abc import Iterator
from datetime import datetime, timezone

import httpx
from pydantic import SecretStr, ValidationError

from customer_intelligence.contracts.booking import Booking
from customer_intelligence.contracts.common import ApiEnvelope
from customer_intelligence.contracts.customer import Customer
from customer_intelligence.contracts.hotel import Hotel
from customer_intelligence.contracts.transaction import Transaction


class TeamAApiError(RuntimeError):
    """Raised when Team A returns an unusable response."""


def normalize_base_url(base_url: str) -> str:
    """Return the base URL with no trailing slash.

    httpx appends the request path to the base URL as given, so a base URL ending
    in "/" (or "//") would build "https://host//customers". This is the only place
    a base URL is cleaned up.
    """
    return base_url.strip().rstrip("/")


def normalize_api_prefix(api_prefix: str) -> str:
    """Return "" for no prefix, or "/<prefix>" with no leading or trailing slash issues.

    "/api/v1", "api/v1/" and "/api/v1/" all normalise to "/api/v1": the prefix is
    typed by hand into an environment variable, so every reasonable spelling has to
    land on the same request path. This is the only place a prefix is cleaned up.
    """
    segments = [segment for segment in api_prefix.strip().split("/") if segment]
    return "/" + "/".join(segments) if segments else ""


def auth_headers(api_key: str | SecretStr | None) -> dict[str, str]:
    """Return the ``X-API-Key`` header, or nothing when no key is configured.

    Accepts a SecretStr so ``Settings.team_a_api_key`` can be passed straight
    through. The returned dict holds the key in the clear -- it has to, it is about
    to become an HTTP header -- so callers should build it per request and let it
    go, rather than keeping it around. An empty or whitespace-only key counts as no
    key, so a blank ``TEAM_A_API_KEY=`` in an env file never sends an empty header.
    """
    raw = api_key.get_secret_value() if isinstance(api_key, SecretStr) else api_key
    if not raw or not raw.strip():
        return {}
    return {"X-API-Key": raw}


def _as_secret(api_key: str | SecretStr | None) -> SecretStr | None:
    """Wrap a configured key so the client never stores a bare string."""
    if api_key is None or isinstance(api_key, SecretStr):
        return api_key
    return SecretStr(api_key)


# Sprint 1 reads a full snapshot of every source on every run. `updated_at` is
# record metadata -- useful for choosing a canonical row during identity
# resolution -- but it is not an ingestion watermark, and Team A has not settled
# what it means for a consumer that only wants the changes. Until they do, a
# filtered run would skip any record whose state moved without `updated_at`
# moving, and its result would depend on when the previous run happened.
#
# The names below are the ones a watermark would plausibly arrive under. This is
# a deliberate list, not a pattern match: pagination parameters (`page`,
# `page_size`, `sort`, `order`, `cursor`) are legitimate and must keep working
# when Team A deploys pagination.
WATERMARK_QUERY_PARAMS = frozenset({
    "updated_at",
    "updated_since",
    "updated_after",
    "modified_since",
    "modified_after",
    "changed_since",
    "since",
    "watermark",
})


class IncrementalIngestionNotSupported(RuntimeError):
    """Raised when a caller tries to narrow a source read to what changed."""


def reject_watermark_filters(filters: dict) -> None:
    """Fail before the request when a query would turn a full read into a delta."""
    offending = sorted(name for name in filters if name.lower() in WATERMARK_QUERY_PARAMS)
    if offending:
        raise IncrementalIngestionNotSupported(
            f"Sprint 1 reads a full snapshot of every source; it does not support an "
            f"incremental updated_at watermark. Refused query parameter(s): "
            f"{', '.join(offending)}."
        )


class TeamAClient:
    def __init__(
        self,
        base_url: str,
        timeout: float = 10.0,
        client: httpx.Client | None = None,
        api_prefix: str = "",
        api_key: str | SecretStr | None = None,
    ):
        # Team A serves the four list endpoints at the host root today, so the
        # prefix is empty by default. When Team A deploys versioning, setting
        # TEAM_A_API_PREFIX to "/api/v1" moves every request without touching the
        # endpoint methods or any parsing below.
        self._api_prefix = normalize_api_prefix(api_prefix)
        # Normally None: Team A has authentication switched off, and while this is
        # unset no header is sent at all. Setting it earlier is harmless because an
        # unused header is ignored. Held as a SecretStr, so the client itself never
        # carries the key in the clear; the raw value exists only inside the header
        # dict built for one request, below. That still is not a licence to log
        # client internals or a live request object.
        self._api_key = _as_secret(api_key)
        self._client = client or httpx.Client(base_url=normalize_base_url(base_url), timeout=timeout)
        self._owns_client = client is None
        self.raw_pages: dict[str, list[dict]] = {}
        self.fetched_at: dict[str, str] = {}
        self.parse_errors: dict[str, list[dict]] = {}

    @property
    def base_url(self) -> str:
        return str(self._client.base_url)

    @property
    def api_prefix(self) -> str:
        return self._api_prefix

    def _request_path(self, path: str) -> str:
        # The endpoint paths below always start with "/" and the normalised prefix
        # never ends with one, so this join can never produce "//" or drop a segment.
        return f"{self._api_prefix}{path}"

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()

    def _records(self, path: str, model, **filters) -> Iterator:
        # Full-snapshot policy, checked before the request is built so a delta
        # read can never reach Team A.
        reject_watermark_filters(filters)
        # Team A's list endpoints have no pagination in the current contract
        # (docs/sprint1/team_a_contract_data_dictionary.md); one GET returns
        # the full list. Revisit this if Team A adds pagination later.
        self.raw_pages[path] = []
        self.fetched_at[path] = datetime.now(timezone.utc).isoformat()
        self.parse_errors[path] = []
        # `path` stays the logical endpoint ("/customers") for raw_pages,
        # fetched_at and parse_errors; only the URL carries the configured prefix.
        response = self._client.get(
            self._request_path(path),
            params=filters or None,
            headers=auth_headers(self._api_key) or None,
        )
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
