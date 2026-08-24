"""An opt-in receipt for one live source read.

What this is: a small, permanent record that on a given day Team B asked Team A
for four sources over a stated route, and received a stated number of rows, with
the timings and status codes of every call. The route is recorded as origin plus
prefix plus logical endpoint, so the receipt shows a versioned read as such. It is written only when explicitly asked for, only
from artifacts a run already published, and only when a set of automatic checks
pass. There is no manual approval step.

What this is **not**: proof that the four sources are a consistent point-in-time
snapshot of Team A. A multi-page read can straddle two states of the source, and
no client-side check can tell. Until Team A commits to snapshot consistency, this
is source-read evidence and nothing more -- which is what `claim` says out loud.
It is also not a Team C confirmation and not proof of who made the calls.
"""

import json
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from customer_intelligence.clients.team_a import ALLOWED_API_PREFIXES, origin_or_none

EVIDENCE_SCHEMA_VERSION = "1.0"
EVIDENCE_TYPE = "team_a_source_read"
EVIDENCE_CLAIM = "source_read_complete_not_point_in_time_snapshot"
OWNER_ROLE = "Team B pipeline owner"
RECEIPT_FILENAME = "team_a_source_read.json"
SOURCE_ENDPOINTS = ("/customers", "/hotels", "/bookings", "/transactions")

# One list, owned by the client that knows Team A's routes. The client refuses an
# unreviewed prefix before any request is made; this second check is not redundant with it,
# because a manifest is a file on disk and a receipt is permanent: the writer validates what
# it reads rather than trusting that it was written by the code that produced it.

# Aggregate fields of the Data Quality Report that carry no example, no raw value
# and no identifier. The report also holds `issue_summary`, which embeds whole
# audit events; only its per-type counts are taken, never the events themselves.
SAFE_DQ_COUNTS = (
    "quarantined_customer_count",
    "quarantined_booking_count",
    "quarantined_transaction_count",
    "affected_customer_count",
    "audit_event_count",
)


class EvidenceError(RuntimeError):
    """Raised when a receipt cannot be written, or would not be trustworthy."""


class EvidenceIngestionCounts(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    received: int = Field(ge=0)
    parsed: int = Field(ge=0)
    failed: int = Field(ge=0)


class EvidencePagination(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    page: int
    page_size: int
    total: int


class EvidenceRequest(BaseModel):
    """One HTTP call, copied field by field from the run's telemetry.

    The same allowlist as the telemetry itself: no URL query, no request or
    response headers beyond the correlation id, no payload, no response text, no
    exception text, no credential.
    """

    model_config = ConfigDict(extra="forbid")

    request_number: int = Field(ge=1)
    request_kind: Literal["initial", "pagination"]
    started_at_utc: str
    completed_at_utc: str
    duration_ms: int = Field(ge=0)
    http_status: int | None = None
    team_a_request_id: str | None = None
    pagination: EvidencePagination | None = None
    received_rows: int | None = None


class EvidenceEndpoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ingestion_counts: EvidenceIngestionCounts
    snapshot_checksum: str
    requests: list[EvidenceRequest]


class EvidenceSource(BaseModel):
    """Where the run read from: origin, route prefix, and the logical endpoints.

    The three are separate on purpose. ``base_url`` is the origin, ``api_prefix`` is the
    route prefix the client prepended, and the keys of ``endpoints`` stay logical paths, so
    a reader reconstructs the request path as ``base_url + api_prefix + endpoint`` -- for
    example ``https://host`` + ``/api/v1`` + ``/customers``. Strict: a prefix that arrives
    as a number or a boolean is a broken manifest, not something to coerce.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    base_url: str
    api_prefix: str
    endpoints: dict[str, EvidenceEndpoint]


class EvidenceDataQuality(BaseModel):
    """Aggregates only. Never the report itself, which carries examples."""

    model_config = ConfigDict(extra="forbid")

    status: str
    counts: dict[str, int]
    issue_counts: dict[str, int]


class EvidenceRedaction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Stated as constants rather than computed: the receipt is built from an
    # allowlist, so these are claims the schema itself enforces.
    contains_raw_payload: Literal[False] = False
    contains_pii_or_secret: Literal[False] = False


class SourceReadReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_schema_version: Literal["1.0"] = EVIDENCE_SCHEMA_VERSION
    evidence_type: Literal["team_a_source_read"] = EVIDENCE_TYPE
    claim: Literal["source_read_complete_not_point_in_time_snapshot"] = EVIDENCE_CLAIM
    source_run_id: str
    as_of_date: str
    generated_at_utc: str
    git_commit: str
    owner_role: Literal["Team B pipeline owner"] = OWNER_ROLE
    source: EvidenceSource
    dq_summary: EvidenceDataQuality
    redaction: EvidenceRedaction = Field(default_factory=EvidenceRedaction)


def _default_git_runner(args: list[str]) -> str:
    result = subprocess.run(
        ["git", *args], capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if result.returncode != 0:
        raise EvidenceError(f"git {' '.join(args)} failed; cannot determine the working tree state.")
    return result.stdout


def resolve_git_commit(git_runner=None) -> str:
    """The commit the receipt describes. Injectable so tests never read real Git."""
    runner = git_runner or _default_git_runner
    commit = runner(["rev-parse", "HEAD"]).strip()
    if not commit:
        raise EvidenceError("Could not determine the current git commit for the receipt.")
    return commit


def assert_worktree_is_clean(evidence_root: Path, git_runner=None) -> None:
    """Refuse to write a receipt from a modified working tree.

    The commit recorded in the receipt has to describe the code that actually ran.
    Files under the evidence root are ignored: a previously written receipt, or the
    directory being created for this one, must not count as unrelated drift.
    """
    runner = git_runner or _default_git_runner
    root = evidence_root.resolve()
    dirty = []
    for line in runner(["status", "--porcelain"]).splitlines():
        entry = line[3:].strip().strip('"')
        if not entry:
            continue
        try:
            if Path(entry).resolve().is_relative_to(root):
                continue
        except (OSError, ValueError):
            pass
        dirty.append(entry)
    if dirty:
        raise EvidenceError(
            f"The working tree has {len(dirty)} uncommitted change(s), so the commit recorded "
            "in the receipt would not describe the code that ran. Commit or stash first."
        )


def _safe_dq_summary(report: dict) -> EvidenceDataQuality:
    counts = {name: report[name] for name in SAFE_DQ_COUNTS if isinstance(report.get(name), int)}
    # issue_summary maps an issue type to {count, examples}. Only the counts are
    # taken; the examples embed whole audit events and never leave the report.
    issue_counts = {
        issue_type: entry["count"]
        for issue_type, entry in (report.get("issue_summary") or {}).items()
        if isinstance(entry, dict) and isinstance(entry.get("count"), int)
    }
    return EvidenceDataQuality(
        status=str(report.get("status", "")), counts=counts, issue_counts=issue_counts
    )


def _validated_base_url(manifest: dict) -> str:
    """The origin from the published manifest, canonicalised, or a refusal.

    ``base_url`` has to be an origin and nothing more, because the receipt states that the
    request path is ``base_url + api_prefix + endpoint``. A base URL carrying its own path
    would make that sum ambiguous -- was the version in the origin or in the prefix? -- and
    one carrying userinfo would put credentials into a permanent artifact. Neither is
    quoted back in an error for that same reason.
    """
    raw = manifest.get("base_url")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        raise EvidenceError(
            "The manifest carries no base_url, so the receipt could not say which origin "
            "the run read from."
        )
    # Same rule as the client applies before a request is made; canonicalised here too, so
    # a trailing slash cannot turn the documented sum into "https://host//api/v1/customers".
    origin = origin_or_none(raw) if isinstance(raw, str) else None
    if origin is None:
        raise EvidenceError(
            "The manifest base_url is not a bare origin: it carries a path, query, fragment "
            "or credentials, or it is not http(s). The origin goes in base_url and the route "
            "goes in api_prefix, so that base_url + api_prefix + endpoint is unambiguous."
        )
    return origin


def _validated_api_prefix(manifest: dict) -> str:
    """The route prefix from the published manifest, or a refusal.

    Read from the manifest of the run being described -- never from Settings, an env file
    or the client that happens to exist now. A receipt has to state what that run called,
    and today's configuration is not evidence of what happened then.

    Checked against ALLOWED_API_PREFIXES rather than against a shape, so an arbitrary string
    -- a pasted key included -- cannot reach the permanent artifact by looking path-like.
    """
    if "api_prefix" not in manifest:
        raise EvidenceError(
            "The manifest carries no api_prefix, so the receipt could not show which route "
            "the run actually called. Runs published before the manifest recorded it cannot "
            "produce a receipt; re-read the source with the current build."
        )
    prefix = manifest["api_prefix"]
    if not isinstance(prefix, str):
        raise EvidenceError(
            f"The manifest api_prefix must be a string, got {type(prefix).__name__}."
        )
    if prefix not in ALLOWED_API_PREFIXES:
        # Deliberately quotes nothing back: the rejected value may be exactly the secret this
        # check exists to keep out of the receipt, and an error message is written to a
        # console and often into a log.
        allowed = ", ".join(repr(allowed_prefix) for allowed_prefix in ALLOWED_API_PREFIXES)
        raise EvidenceError(
            "The manifest api_prefix is not one of the route prefixes a receipt may record "
            f"({allowed}). Adding a prefix is a deliberate change: extend "
            "ALLOWED_API_PREFIXES in customer_intelligence/clients/team_a.py, cover it "
            "with a test, and document it in docs/sprint1/evidence/README.md."
        )
    # "" is a real configuration (root-mounted fixtures and the local mock), so it is
    # recorded as itself rather than treated as a missing field.
    return prefix


def _read_json(path: Path):
    if not path.exists():
        raise EvidenceError(f"{path.name} is missing; the source run has not published it.")
    return json.loads(path.read_text(encoding="utf-8"))


def build_receipt(
    *,
    run_id: str,
    manifest: dict,
    dq_report: dict,
    git_commit: str,
    now: datetime | None = None,
) -> SourceReadReceipt:
    """Assemble and validate a receipt from artifacts the run already published.

    Nothing here reads a raw Team A payload, copies the Data Quality Report
    wholesale, or dumps the manifest as-is: each field is selected by name, so a
    field added to the manifest later cannot silently join the receipt.
    """
    # Lineage first: a receipt names a run, and the artifacts it is built from
    # have to be that run. Reading a manifest from a different run would produce
    # a receipt that looks impeccable and describes the wrong read.
    manifest_run_id = str(manifest.get("run_id", ""))
    if manifest_run_id != run_id:
        raise EvidenceError(
            f"The manifest describes run {manifest_run_id!r}, not {run_id!r}; a receipt "
            "must be built from the run it names."
        )
    as_of_date = str(manifest.get("as_of_date", "")).strip()
    if not as_of_date:
        raise EvidenceError(
            "The manifest carries no as_of_date, so the receipt could not say which "
            "snapshot date it describes."
        )
    # Kept as a string so the serialised receipt is unchanged, but it has to be a
    # real date: this is the snapshot cut-off every count in the receipt is
    # measured against. The round trip also rejects ISO forms that are valid but
    # not the YYYY-MM-DD the schema and the docs promise.
    try:
        canonical = date.fromisoformat(as_of_date).isoformat()
    except ValueError:
        raise EvidenceError(
            f"The manifest as_of_date {as_of_date!r} is not a date in YYYY-MM-DD form."
        ) from None
    if canonical != as_of_date:
        raise EvidenceError(
            f"The manifest as_of_date {as_of_date!r} is not written as YYYY-MM-DD."
        )

    base_url = _validated_base_url(manifest)
    api_prefix = _validated_api_prefix(manifest)

    telemetry = manifest.get("source_request_telemetry") or {}
    counts = manifest.get("ingestion_counts") or {}
    checksums = manifest.get("snapshot_checksums") or {}

    missing = [
        endpoint
        for endpoint in SOURCE_ENDPOINTS
        if endpoint not in counts or endpoint not in telemetry
    ]
    if missing:
        raise EvidenceError(
            f"The run did not read every source: {', '.join(missing)} has no counts or telemetry."
        )

    endpoints = {}
    for endpoint in SOURCE_ENDPOINTS:
        name = endpoint.lstrip("/")
        if name not in checksums:
            raise EvidenceError(f"No raw snapshot checksum was published for {endpoint}.")
        requests = [EvidenceRequest.model_validate(entry) for entry in telemetry[endpoint]]
        if not requests:
            raise EvidenceError(
                f"{endpoint} has no recorded request, so nothing here shows it was read. "
                "An empty endpoint and an unread endpoint look identical in the counts."
            )

        numbers = [request.request_number for request in requests]
        if numbers != list(range(1, len(requests) + 1)):
            raise EvidenceError(
                f"{endpoint} request numbers are {numbers}, not 1..{len(requests)}; "
                "an entry is missing or out of order."
            )
        kinds = [request.request_kind for request in requests]
        if kinds[0] != "initial" or set(kinds[1:]) - {"pagination"}:
            raise EvidenceError(
                f"{endpoint} request kinds are {kinds}; a read opens with one initial "
                "request and every later one is a pagination request."
            )

        non_success = [
            request.request_number for request in requests if not (request.http_status or 0) // 100 == 2
        ]
        if non_success:
            raise EvidenceError(
                f"{endpoint} has request(s) {non_success} without a 2xx status; a receipt may "
                "only describe a read that succeeded."
            )

        received_from_requests = sum(request.received_rows or 0 for request in requests)
        endpoint_counts = EvidenceIngestionCounts.model_validate(counts[endpoint])
        if received_from_requests != endpoint_counts.received:
            raise EvidenceError(
                f"{endpoint} telemetry accounts for {received_from_requests} rows while the "
                f"ingestion counts say {endpoint_counts.received}; the two disagree."
            )
        if endpoint_counts.received != endpoint_counts.parsed + endpoint_counts.failed:
            raise EvidenceError(f"{endpoint} ingestion counts do not add up.")

        endpoints[endpoint] = EvidenceEndpoint(
            ingestion_counts=endpoint_counts,
            snapshot_checksum=checksums[name],
            requests=requests,
        )

    generated_at = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return SourceReadReceipt(
        source_run_id=run_id,
        as_of_date=as_of_date,
        generated_at_utc=generated_at.isoformat(),
        git_commit=git_commit,
        source=EvidenceSource(
            base_url=base_url,
            api_prefix=api_prefix,
            endpoints=endpoints,
        ),
        dq_summary=_safe_dq_summary(dq_report),
    )


def receipt_path(evidence_root: Path, run_id: str) -> Path:
    """`<evidence-root>/<source_run_id>/team_a_source_read.json`, and never outside it."""
    root = Path(evidence_root).resolve()
    target = (root / run_id / RECEIPT_FILENAME).resolve()
    if not target.is_relative_to(root):
        raise EvidenceError(f"Run id {run_id!r} would place the receipt outside the evidence root.")
    return target


def write_source_read_evidence(
    *,
    evidence_root: Path,
    run_id: str,
    source_mode,
    raw_dir: Path,
    output_dir: Path,
    report_dir: Path,
    git_runner=None,
    now: datetime | None = None,
) -> Path:
    """Write the receipt for a published live source run, or refuse to.

    Called after `run_sprint1` returns, so a failed run cannot reach it: there is
    no receipt without a published run, and the pipeline's own error is never
    swallowed to produce one.
    """
    if str(source_mode) != "live":
        raise EvidenceError(
            f"Source-read evidence describes a read of Team A; source mode {str(source_mode)!r} "
            "does not read Team A, so no receipt is written."
        )

    run_raw = Path(raw_dir) / run_id
    run_output = Path(output_dir) / run_id
    run_report = Path(report_dir) / run_id
    for published in (
        run_output / "customer_dataset.json",
        run_output / "customer_feature_dataset.json",
    ):
        if not published.exists():
            raise EvidenceError(f"{published.name} is missing; the source run has not published it.")

    manifest = _read_json(run_raw / "manifest.json")
    dq_report = _read_json(run_report / "data_quality_report.json")
    if isinstance(dq_report, list):
        dq_report = dq_report[0] if dq_report else {}

    target = receipt_path(Path(evidence_root), run_id)
    if target.exists():
        raise EvidenceError(
            f"A receipt already exists for run {run_id}. Receipts are permanent; delete it "
            "deliberately rather than overwriting it."
        )

    assert_worktree_is_clean(Path(evidence_root), git_runner)
    commit = resolve_git_commit(git_runner)

    try:
        receipt = build_receipt(
            run_id=run_id, manifest=manifest, dq_report=dq_report, git_commit=commit, now=now
        )
    except ValidationError as exc:
        raise EvidenceError(f"The receipt does not match its schema: {exc.error_count()} error(s).") from None

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(receipt.model_dump(), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return target
