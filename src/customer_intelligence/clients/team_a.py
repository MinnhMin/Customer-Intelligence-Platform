import time
from collections.abc import Iterator
from datetime import datetime, timezone
from typing import Literal
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from customer_intelligence.contracts.booking import Booking
from customer_intelligence.contracts.common import ApiEnvelope, SourcePagination
from customer_intelligence.contracts.customer import Customer
from customer_intelligence.contracts.hotel import Hotel
from customer_intelligence.contracts.transaction import Transaction


class TeamAApiError(RuntimeError):
    """Raised when Team A returns an unusable response."""


class TeamAPaginationError(TeamAApiError):
    """Raised when a paginated read cannot be shown to have read everything.

    Deliberately not a per-record parse error. A bad record costs that record
    and is quarantined; a broken pagination contract costs an unknown number
    of records that were never asked for, and the result would publish as a
    complete snapshot. There is no safe partial answer, so the read fails.
    """


class TeamAConfigError(RuntimeError):
    """Raised when the Team A configuration itself is wrong, before any request is made."""


# The route prefixes Team A is known to serve: "" is the host root the fixtures and the
# local mock use, "/api/v1" is the live versioned route. Checked as an allowlist rather
# than as a shape, and checked here rather than downstream, because an unreviewed value in
# TEAM_A_API_PREFIX would otherwise be sent to Team A inside the request path and then
# recorded in the run manifest. A key pasted into that variable is path-shaped and no
# keyword rule can recognise it, so the list is the rule.
#
# A new prefix is a deliberate change: extend this tuple, cover it with a test, and update
# docs/sprint1/evidence/README.md.
ALLOWED_API_PREFIXES = ("", "/api/v1")


class IngestionCountError(RuntimeError):
    """Raised when the per-endpoint counts of a read do not add up.

    The three numbers are collected independently -- received from the raw pages,
    parsed by counting successes, failed from the quarantine list -- precisely so
    that they can disagree. If they ever do, something is wrong with the read or
    with this bookkeeping, and neither is worth publishing a count for.
    """


def normalize_base_url(base_url: str) -> str:
    """Return the base URL with no trailing slash.

    httpx appends the request path to the base URL as given, so a base URL ending
    in "/" (or "//") would build "https://host//customers". This is the only place
    a base URL is cleaned up.
    """
    return base_url.strip().rstrip("/")


def origin_or_none(url: str) -> str | None:
    """``scheme://host[:port]`` if ``url`` is a bare origin, otherwise None.

    "Bare" means http or https, a host, and nothing else: no path, no query, no fragment
    and no userinfo. The base URL and the route prefix are separate settings, so a path in
    the base URL makes the pair ambiguous -- was the version configured as the origin or as
    the prefix? -- and userinfo would carry a credential into every recorded URL. Returns a
    value rather than raising so each caller can phrase its own refusal without ever quoting
    the rejected string back.
    """
    if not isinstance(url, str) or not url.strip():
        return None
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    if "@" in parts.netloc:
        return None
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        return None
    return f"{parts.scheme}://{parts.netloc}"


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


class TelemetryPagination(BaseModel):
    """The three published pagination numbers, and strictly nothing else.

    A plain dict[str, int] would still have let an unexpected numeric key
    through; naming the three fields is what makes the allowlist real.

    No range constraints on purpose: this records what the server said, and a
    nonsensical page number is worth seeing while debugging. Whether the block
    is *usable* is decided by SourcePagination, which fails the read.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    page: int
    page_size: int
    total: int


class RequestTelemetry(BaseModel):
    """What one HTTP request to Team A is allowed to leave behind.

    A strict allowlist, not a filter over everything available. Nothing that could
    carry a credential or a person travels here: no headers, no query string, no
    payload, no response text, no exception text. Adding a field is a deliberate
    decision, which is the point of modelling it rather than building a dict.
    """

    model_config = ConfigDict(extra="forbid")

    request_number: int = Field(ge=1)
    request_kind: Literal["initial", "pagination"]
    started_at_utc: str
    completed_at_utc: str
    duration_ms: int = Field(ge=0)
    # None when no response came back at all, for example a transport failure.
    http_status: int | None = None
    # The correlation id Team A echoed, purely for lining up two sides of a
    # conversation when something needs investigating. It identifies a request,
    # not a caller, and proves nothing about who made it.
    team_a_request_id: str | None = None
    # Only the three published numbers, never the raw block.
    pagination: TelemetryPagination | None = None
    # Rows in `data`, recorded for a successful response only.
    received_rows: int | None = None


def safe_pagination(payload) -> TelemetryPagination | None:
    """Keep the three published pagination numbers, and nothing else.

    The three keys are selected first, so a server that adds fields to the
    block does not widen what gets stored. Anything that will not validate --
    a missing number, a string where an int belongs, no block at all -- is
    recorded as no pagination rather than raising: telemetry must never invent
    a new way for a read to fail.
    """
    block = payload.get("pagination") if isinstance(payload, dict) else None
    if not isinstance(block, dict):
        return None
    numbers = {key: block[key] for key in ("page", "page_size", "total") if key in block}
    try:
        return TelemetryPagination.model_validate(numbers)
    except ValidationError:
        return None


class TeamAClient:
    def __init__(
        self,
        base_url: str,
        timeout: float = 10.0,
        client: httpx.Client | None = None,
        api_prefix: str = "",
        api_key: str | SecretStr | None = None,
    ):
        # The prefix moves every request without touching the endpoint methods or any
        # parsing below. It is validated here, before the client exists, so an unreviewed
        # value can neither reach Team A in a URL nor reach the manifest of a run.
        self._api_prefix = normalize_api_prefix(api_prefix)
        if self._api_prefix not in ALLOWED_API_PREFIXES:
            # The rejected value is never quoted back: if a key was pasted into
            # TEAM_A_API_PREFIX, the message would put it on a console and into a log.
            allowed = ", ".join(repr(prefix) for prefix in ALLOWED_API_PREFIXES)
            raise TeamAConfigError(
                f"TEAM_A_API_PREFIX is not one of the routes Team A serves ({allowed}). "
                "Adding a route is a deliberate change: extend ALLOWED_API_PREFIXES, cover "
                "it with a test, and document it."
            )
        # Team A requires an API key in production, so a live run needs one here; an
        # empty or unset key means no X-API-Key header is sent at all, which Team A
        # answers with 401. Fixture and backtest runs never call Team A and need no key.
        # Held as a SecretStr, so the client itself never carries the key in the clear;
        # the raw value exists only inside the header dict built for one request, below.
        # That still is not a licence to log client internals or a live request object.
        self._api_key = _as_secret(api_key)
        # The base URL is checked before any client exists, so a URL carrying a path,
        # a query or userinfo can neither reach Team A nor be recorded in a run manifest.
        # An injected client is checked too: it is the URL requests are actually built
        # from, and `TeamAClient.base_url` reports it.
        normalized_base_url = normalize_base_url(base_url)
        effective_base_url = str(client.base_url) if client is not None else normalized_base_url
        for candidate in (normalized_base_url, effective_base_url):
            if origin_or_none(candidate) is None:
                # Never quoted back: a base URL can carry userinfo, and an error message
                # reaches a console and usually a log.
                raise TeamAConfigError(
                    "TEAM_A_BASE_URL must be a bare origin: scheme and host only, with no "
                    "path, query, fragment or credentials. The route belongs in "
                    "TEAM_A_API_PREFIX."
                )
        self._client = client or httpx.Client(base_url=normalized_base_url, timeout=timeout)
        self._owns_client = client is None
        self.raw_pages: dict[str, list[dict]] = {}
        self.fetched_at: dict[str, str] = {}
        self.parse_errors: dict[str, list[dict]] = {}
        # Counted as rows are accepted, rather than derived by subtracting the
        # parse errors from what arrived. Deriving it would make the invariant
        # below true by construction and prove nothing.
        self.parsed_counts: dict[str, int] = {}
        # One entry per HTTP request, keyed by logical endpoint.
        self.request_telemetry: dict[str, list[dict]] = {}
        self._materialized: set[str] = set()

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

    def _fetch_page(
        self,
        path: str,
        params: dict | None,
        request_kind: Literal["initial", "pagination"] = "initial",
    ) -> tuple[dict, list[dict]]:
        """GET one page, keep the raw payload, and return it with its rows.

        Telemetry is recorded here, where the request actually happens, rather than
        reconstructed later from a snapshot or a manifest. A failed request leaves
        an entry too: knowing a call was made and came back 503 after 900ms is the
        part worth keeping, and the body it came back with is not.
        """
        entries = self.request_telemetry.setdefault(path, [])
        started_at = datetime.now(timezone.utc)
        started = time.perf_counter()
        status: int | None = None
        request_id: str | None = None
        pagination: TelemetryPagination | None = None
        received_rows: int | None = None
        try:
            # `path` stays the logical endpoint ("/customers") for raw_pages,
            # fetched_at, parse_errors and telemetry; only the URL carries the
            # configured prefix, so provenance survives a move to /api/v1.
            response = self._client.get(
                self._request_path(path),
                params=params or None,
                headers=auth_headers(self._api_key) or None,
            )
            status = response.status_code
            request_id = response.headers.get("X-Request-ID")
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
            pagination = safe_pagination(payload)
            received_rows = len(envelope.data)
        finally:
            completed_at = datetime.now(timezone.utc)
            entries.append(
                RequestTelemetry(
                    request_number=len(entries) + 1,
                    request_kind=request_kind,
                    started_at_utc=started_at.isoformat(),
                    completed_at_utc=completed_at.isoformat(),
                    duration_ms=round((time.perf_counter() - started) * 1000),
                    http_status=status,
                    team_a_request_id=request_id,
                    pagination=pagination,
                    received_rows=received_rows,
                ).model_dump()
            )
        return payload, list(envelope.data)

    @staticmethod
    def _pagination_of(path: str, payload, page_number: int) -> SourcePagination:
        block = payload.get("pagination") if isinstance(payload, dict) else None
        if block is None:
            raise TeamAPaginationError(
                f"Page {page_number} of {path} carries no pagination block while page 1 did; "
                "the read cannot be shown to be complete."
            )
        try:
            return SourcePagination.model_validate(block)
        except ValidationError as exc:
            raise TeamAPaginationError(
                f"Page {page_number} of {path} has an unusable pagination block: {exc}"
            ) from exc

    @staticmethod
    def _expected_page_rows(page_number: int, page_size: int, total: int) -> int:
        """How many rows page `page_number` must carry for the window to line up."""
        offset = (page_number - 1) * page_size
        return max(0, min(page_size, total - offset))

    @classmethod
    def _reject_misaligned_page(cls, path: str, page_number: int, rows: list, meta) -> None:
        """Refuse a page that does not fill its own slice of the window.

        Checking only the final count against `total` is not enough. A window that
        slides can hand back a short page and make the arithmetic work again later
        with rows that were never in the original range: 5 + 10 + 10 still sums to
        25, with no repeated id, while the rows that belonged in the gap are gone.
        Pinning each page to `min(page_size, total - offset)` is what closes that.
        """
        expected = cls._expected_page_rows(page_number, meta.page_size, meta.total)
        if len(rows) != expected:
            raise TeamAPaginationError(
                f"Page {page_number} of {path} carries {len(rows)} rows where "
                f"page_size={meta.page_size} and total={meta.total} require {expected}. "
                "A page that does not fill its window means rows were skipped or "
                "invented, even if the totals add up across the read."
            )

    @staticmethod
    def _reject_duplicate_ids(path: str, rows: list, seen_ids: dict, page_number: int) -> None:
        """Refuse the same record id appearing on two pages of one endpoint.

        This is a Team A pagination fault, not the duplicate-record business rule.
        Identity resolution decides what to do about two records that genuinely
        describe the same customer; it is not involved here, and its policy is
        unchanged.
        """
        for row in rows:
            if not isinstance(row, dict):
                continue
            record_id = row.get("id")
            if record_id is None or isinstance(record_id, (dict, list)):
                continue
            if record_id in seen_ids:
                raise TeamAPaginationError(
                    f"{path} returned record id {record_id!r} on both page "
                    f"{seen_ids[record_id]} and page {page_number}; the page window moved "
                    "and rows in between were skipped."
                )
            seen_ids[record_id] = page_number

    def _read_source_rows(self, path: str, filters: dict) -> list:
        """Return every raw row of one source, following pages when Team A sends them.

        The response decides which of two shapes applies:

        - No top-level `pagination`: today's contract. One GET with no query, and
          `data` is the whole source.
        - Top-level `pagination`: the first page is read the same unqueried way,
          then the remaining pages are walked using the `page_size` the server
          itself published, until the raw rows received equal `pagination.total`.

        The first request never carries `page` or `page_size`, so a deployment
        that still ignores query parameters behaves exactly as it does today.
        Rows are counted as received from the source: a record that later fails
        model validation is still a row Team A sent, and still counts towards
        `total`.
        """
        payload, rows = self._fetch_page(path, filters)
        if not isinstance(payload, dict) or "pagination" not in payload:
            return rows

        first = self._pagination_of(path, payload, page_number=1)
        if first.page != 1:
            raise TeamAPaginationError(
                f"{path} answered an unqueried request with page {first.page}; "
                "the first page of a full read must be page 1."
            )

        self._reject_misaligned_page(path, 1, rows, first)
        seen_ids: dict = {}
        self._reject_duplicate_ids(path, rows, seen_ids, page_number=1)
        page_number = 1
        while len(rows) < first.total:
            page_number += 1
            payload, page_rows = self._fetch_page(
                path,
                {**filters, "page": page_number, "page_size": first.page_size},
                request_kind="pagination",
            )
            meta = self._pagination_of(path, payload, page_number)
            if meta.page != page_number:
                raise TeamAPaginationError(
                    f"{path} returned page {meta.page} when page {page_number} was requested; "
                    "the read would repeat or skip rows."
                )
            if (meta.page_size, meta.total) != (first.page_size, first.total):
                raise TeamAPaginationError(
                    f"{path} changed its pagination mid-read: page 1 said page_size="
                    f"{first.page_size}, total={first.total}; page {page_number} says page_size="
                    f"{meta.page_size}, total={meta.total}."
                )
            # Also what keeps the loop finite: an empty page can never fill its
            # window, so it raises here instead of spinning without progress.
            self._reject_misaligned_page(path, page_number, page_rows, meta)
            self._reject_duplicate_ids(path, page_rows, seen_ids, page_number)
            rows.extend(page_rows)

        # Backstop. With every page pinned to its window this can only fire if the
        # arithmetic above is wrong, which is worth catching loudly rather than
        # trusting silently.
        if len(rows) != first.total:
            raise TeamAPaginationError(
                f"{path} returned {len(rows)} rows but reported total={first.total}; "
                "publishing this snapshot would misstate the source."
            )
        return rows

    def _records(self, path: str, model, **filters) -> Iterator:
        # Full-snapshot policy, checked before the request is built so a delta
        # read can never reach Team A. Pagination parameters are not watermarks:
        # they split one full read into pages, and this client adds them itself
        # rather than taking them from a caller.
        reject_watermark_filters(filters)
        self.raw_pages[path] = []
        self.fetched_at[path] = datetime.now(timezone.utc).isoformat()
        self.parse_errors[path] = []
        self.parsed_counts[path] = 0
        self.request_telemetry[path] = []
        self._materialized.discard(path)

        # Every page is read and checked before a single record is yielded, so a
        # consumer can never receive rows from a read that turned out to be short.
        for item in self._read_source_rows(path, filters):
            try:
                record = model.model_validate(item)
            except ValidationError as exc:
                self.parse_errors[path].append({"raw": item, "error": str(exc), "errors": exc.errors()})
                continue
            self.parsed_counts[path] += 1
            yield record
        # Reached only when the caller drained the generator, which is what
        # makes the counts safe to publish.
        self._materialized.add(path)

    def ingestion_counts(self, path: str | None = None) -> dict:
        """Per-endpoint row counts for a finished read.

        - `received`: raw rows Team A sent, summed over every page that was read.
        - `parsed`: rows the source model accepted.
        - `failed`: rows that could not be parsed; the same rows as `parse_errors`.

        These describe ingestion only. They are not the Feature Dataset row count,
        not the count after identity resolution, and not the business quarantine
        count in the Data Quality Report -- those answer different questions and
        are produced further down the pipeline.

        Only available once the endpoint has been read to the end. A generator
        abandoned half way has a real count for the rows pulled so far, and
        publishing that as if it were the whole source is exactly the mistake
        worth refusing.
        """
        if path is not None:
            paths = [path]
        else:
            # A summary must not quietly leave out an endpoint that was started
            # and abandoned: the result would look like a complete picture of the
            # read while missing a source entirely. An endpoint never read at all
            # is a different matter and simply does not appear.
            started = set(self.raw_pages)
            incomplete = sorted(started - self._materialized)
            if incomplete:
                raise IngestionCountError(
                    "Cannot summarise the read: "
                    f"{', '.join(incomplete)} was started but not read to the end."
                )
            paths = sorted(started)
        summary = {}
        for endpoint in paths:
            if endpoint not in self._materialized:
                raise IngestionCountError(
                    f"{endpoint} has not been read to the end, so its counts are partial. "
                    "Materialise the endpoint before asking for them."
                )
            received = sum(len(page.get("data") or []) for page in self.raw_pages[endpoint])
            parsed = self.parsed_counts[endpoint]
            failed = len(self.parse_errors[endpoint])
            if received != parsed + failed:
                raise IngestionCountError(
                    f"{endpoint} counts do not add up: received={received}, "
                    f"parsed={parsed}, failed={failed}."
                )
            summary[endpoint] = {"received": received, "parsed": parsed, "failed": failed}
        return summary

    def customers(self) -> Iterator[Customer]:
        return self._records("/customers", Customer)

    def hotels(self) -> Iterator[Hotel]:
        return self._records("/hotels", Hotel)

    def bookings(self) -> Iterator[Booking]:
        return self._records("/bookings", Booking)

    def transactions(self) -> Iterator[Transaction]:
        return self._records("/transactions", Transaction)
