"""S3-compatible storage for one published serving snapshot and the pointer to it.

What lives in the bucket: the six artifacts the API and Dashboard read, named by the three
run IDs that produced them, plus a pointer object naming those runs and the digest of each
artifact. Nothing else. This is not a backup of ``data/`` and not a data lake.

Fail-closed in both directions:

* publish walks an explicit whitelist derived from the run IDs. It never walks the local
  tree, so a file that is not on the list cannot reach the bucket even by accident -- and
  ``data/raw`` (Team A payloads), the Data Quality Report (its ``issue_summary.examples``
  embed raw values) and env files therefore have no path to S3 at all;
* every artifact is parsed and checked against a per-artifact field allowlist before any
  request is sent, so a key nobody approved -- a credential, a contact detail, a raw payload
  -- is refused or dropped by default rather than having to be named first, and the two
  result reports must agree with their datasets on checksum and lineage;
* objects are written with ``If-None-Match: *`` so an existing key is never overwritten, and
  the pointer is swapped with ``If-Match`` on its ETag so two publishers cannot clobber each
  other. The pointer is written last, so a reader sees a complete snapshot or the previous
  one.

This module defines no credential setting and passes none to the client: boto3 resolves an
identity through its own provider chain, so which one is used is an operational decision
rather than one made here. docs/ops/aws-artifact-store.md carries the rules that go with it.

No error raised by this module carries the bucket name, the key prefix or the provider's
wording, because these errors travel up to an API that answers DATA_NOT_READY without
describing anyone's infrastructure. Provider failures are re-raised with ``from None`` rather
than ``from exc``: a cause chain would put the provider's own message back into any traceback
a publisher run prints, and endpoint URLs and profile names live in those messages. Local
parse failures keep their cause, because that one points at our own file rather than at
someone's infrastructure.

Debugging a provider failure therefore means turning on the provider's own logging
(``logging.getLogger("botocore").setLevel(logging.DEBUG)``) rather than reading a traceback.
"""

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

POINTER_PATH = "published/current.json"
POINTER_SCHEMA_VERSION = 2

# What may be published, artifact by artifact. An allowlist, not a denylist: a denylist only
# refuses the field names someone thought of, so `contact_email`, `raw_payload`,
# `authorization_header` or a secret parked under a generic `value` key would all sail
# through it. Here a key that is not named below is refused (datasets) or dropped (reports),
# which is what makes the boundary fail-closed rather than best-effort.
#
# Widening any of these lists is a deliberate, reviewable edit -- that is the point.

# Customer Profile. Published as a *projection*: the runtime reads a display name and the
# Sprint 2 /profile field list, and nothing reads email, phone or birthday, so those three
# never leave the machine. What remains (a name) is still personal data; see
# docs/ops/aws-artifact-store.md for the conditions that go with publishing it at all.
PROFILE_PUBLISHED_FIELDS = (
    "customer_id",
    "name",
    "gender",
    "nationality",
    "created_at",
    "updated_at",
)

FEATURE_FIELDS = frozenset(
    {
        "customer_id",
        "booking_count",
        "total_revenue",
        "avg_spending",
        "first_booking_date",
        "last_booking_date",
        "days_since_last_booking",
        "favorite_hotel_id",
        "favorite_location",
        "as_of_date",
        "data_version",
    }
)

SCORE_ROW_FIELDS = frozenset(
    {
        "run_id",
        "customer_id",
        "segment",
        "rule_id",
        "rule_version",
        "secondary_flags",
        "explanation",
        "as_of_date",
        "data_version",
        "recency_score",
        "frequency_score",
        "monetary_score",
        "engagement_score",
        "customer_score",
        "score_basis",
        "formula_version",
        "active_components",
    }
)

RECOMMENDATION_EVIDENCE_FIELDS = frozenset(
    {"outcome", "segment", "detail", "matched_conditions", "missing_features"}
)
MATCHED_CONDITION_FIELDS = frozenset({"field", "operator", "expected", "actual"})
RECOMMENDATION_ROW_FIELDS = frozenset(
    {
        "run_id",
        "customer_id",
        "segment",
        "secondary_flags",
        "segmentation_rule_id",
        "segmentation_rule_version",
        "customer_score",
        "recency_score",
        "frequency_score",
        "monetary_score",
        "formula_version",
        "recommendation_code",
        "recommendation_title",
        "rank",
        "rule_id",
        "rule_version",
        "as_of_date",
        "data_version",
        "evidence",
        "explanation",
    }
)

# Result reports are operational documents: they also carry `quarantined`, whose rows name
# customers and spell out why each was excluded. The runtime never reads that from the
# published copy, so the published report is a projection of the fields consumers and
# lineage checks actually use.
SCORE_REPORT_FIELDS = (
    "run_id",
    "source_run_id",
    "prevalidation_run_id",
    "scoring_run_id",
    "segmentation_run_id",
    "status",
    "dataset_path",
    "dataset_checksum",
    "input_row_count",
    "eligible_count",
    "valid_count",
    "quarantined_count",
    "excluded_count",
)
RECOMMENDATION_REPORT_FIELDS = (
    "run_id",
    "source_run_id",
    "score_dataset_run_id",
    "prevalidation_run_id",
    "status",
    "dataset_path",
    "dataset_checksum",
    "as_of_date",
    "data_version",
    "rule_version",
    "ruleset_checksum",
    "input_valid_count",
    "output_count",
    "quarantined_count",
    "churn_or_inactive_missing_recency_count",
    "reconciliation",
)
RECONCILIATION_FIELDS = frozenset({"input_partition_balanced", "fallback_invariant"})

PROFILE_ARTIFACT = "customer_dataset.json"


class ArtifactStoreError(RuntimeError):
    """Base error: the published snapshot cannot be produced or read safely."""


class ArtifactRejected(ArtifactStoreError):
    """A local file failed a publish gate. Nothing was uploaded."""


class ArtifactNotPublished(ArtifactStoreError):
    """An object that should be part of a snapshot is absent.

    On the read side this means the pointer named a key the bucket does not hold: the
    snapshot is incomplete, which is a fault rather than a state to wait out. On the publish
    side it means a whitelisted artifact is missing locally, so the run has nothing to
    upload.
    """


class PointerNotPublished(ArtifactNotPublished):
    """There is no pointer: nothing has ever been published to this store.

    Kept separate from its parent because it is the *only* absence that is a readiness
    state. A pointer that exists but names a key the bucket does not hold is a corrupt
    snapshot -- half a publish, a lifecycle rule that deleted too much, or a wrong prefix --
    and answering "come back later" would leave that undiagnosed.
    """


class ArtifactAccessDenied(ArtifactStoreError):
    """The runtime identity may not read or write the published artifacts."""


class ArtifactChecksumMismatch(ArtifactStoreError):
    """A downloaded object does not match the digest recorded when it was published."""


class ArtifactLineageMismatch(ArtifactStoreError):
    """An artifact does not belong to the snapshot the pointer describes."""


class ArtifactConflict(ArtifactStoreError):
    """A conditional write was refused: the key exists, or the pointer moved on."""


class PublishedRuns(BaseModel):
    """The three immutable runs that form one serving snapshot."""

    model_config = ConfigDict(extra="forbid", strict=True)

    source_run_id: str
    score_dataset_run_id: str
    recommendation_dataset_run_id: str

    @field_validator("source_run_id", "score_dataset_run_id", "recommendation_dataset_run_id")
    @classmethod
    def _run_id_is_safe_path_component(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value):
            raise ValueError("run IDs must be non-empty path-safe strings")
        return value


class PublishedPointer(BaseModel):
    """The pointer object: which runs are current, and what each artifact hashed to.

    Strict and versioned on purpose. A pointer written by an older backend has no digests,
    so it cannot be verified; rather than guess, this refuses to serve it until the snapshot
    is published again.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: int
    runs: PublishedRuns
    artifact_digests: dict[str, str]

    @field_validator("schema_version")
    @classmethod
    def _supported_schema(cls, value: int) -> int:
        if value != POINTER_SCHEMA_VERSION:
            raise ValueError("unsupported pointer schema version")
        return value


def published_artifact_paths(runs: PublishedRuns) -> tuple[str, ...]:
    """The only artifacts any publisher may upload: what the API and Dashboard read.

    Six files, named by the run IDs that produced them -- four datasets plus the two result
    reports that carry their checksums and lineage.

    Deliberately absent: everything under ``data/raw`` (Team A payloads), the Data Quality
    Report, every intermediate Sprint 2 stage (pre-validation, scoring, segmentation) and
    every file that simply happens to sit in the workspace.
    """
    return (
        f"output/{runs.source_run_id}/customer_dataset.json",
        f"output/{runs.source_run_id}/customer_feature_dataset.json",
        f"output/sprint2/{runs.score_dataset_run_id}/customer_score_dataset.json",
        f"output/sprint3/{runs.recommendation_dataset_run_id}/customer_recommendation_dataset.json",
        f"reports/sprint2/{runs.score_dataset_run_id}/score_dataset_result.json",
        f"reports/sprint3/{runs.recommendation_dataset_run_id}/recommendation_dataset_result.json",
    )


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _read_local_artifact(local_root: Path, relative_path: str) -> bytes:
    """Read one whitelisted artifact, refusing anything that is not a real file inside root.

    ``relative_path`` comes from the whitelist rather than from user input, but it is still
    resolved and re-checked: a symlink dropped into the workspace could otherwise point at
    ``data/raw`` or outside the workspace entirely.
    """
    root = local_root.resolve()
    candidate = root / relative_path
    if candidate.is_symlink() or any(parent.is_symlink() for parent in candidate.parents if root in parent.parents or parent == root):
        raise ArtifactRejected(
            f"'{relative_path}' is reached through a symlink; a published artifact must be a real file."
        )
    target = candidate.resolve()
    if not target.is_relative_to(root):
        raise ArtifactRejected(
            f"'{relative_path}' resolves outside the published workspace; nothing was uploaded."
        )
    if not target.is_file():
        raise ArtifactNotPublished(
            f"'{relative_path}' is missing locally; the run has not published it."
        )
    return target.read_bytes()


def _artifact_kind(relative_path: str) -> str:
    """Which schema applies, decided by the whitelisted path rather than by content."""
    if relative_path.endswith("customer_dataset.json"):
        return "profile"
    if relative_path.endswith("customer_feature_dataset.json"):
        return "features"
    if relative_path.endswith("customer_score_dataset.json"):
        return "score"
    if relative_path.endswith("customer_recommendation_dataset.json"):
        return "recommendation"
    if relative_path.endswith("score_dataset_result.json"):
        return "score_report"
    if relative_path.endswith("recommendation_dataset_result.json"):
        return "recommendation_report"
    raise ArtifactRejected(f"'{relative_path}' has no publish schema.")


def _rows(document: Any, relative_path: str) -> list[dict]:
    if not isinstance(document, list) or not all(isinstance(row, dict) for row in document):
        raise ArtifactRejected(f"'{relative_path}' must be a JSON array of objects.")
    return document


def _reject_unknown(relative_path: str, row: dict, allowed: frozenset, where: str) -> None:
    unknown = sorted(set(row) - allowed)
    if unknown:
        raise ArtifactRejected(
            f"'{relative_path}' has the unpublishable field '{unknown[0]}' in {where}; only "
            "fields named in the publish schema may leave the machine."
        )


def _validate_dataset(relative_path: str, kind: str, document: Any) -> None:
    """Every row key must be named in this artifact's schema. Unknown key -> refuse."""
    rows = _rows(document, relative_path)
    if kind == "profile":
        allowed = frozenset(PROFILE_PUBLISHED_FIELDS)
    elif kind == "features":
        allowed = FEATURE_FIELDS
    elif kind == "score":
        allowed = SCORE_ROW_FIELDS
    else:
        allowed = RECOMMENDATION_ROW_FIELDS

    for row in rows:
        _reject_unknown(relative_path, row, allowed, "a row")
        if kind != "recommendation":
            continue
        evidence = row.get("evidence")
        if evidence is not None:
            if not isinstance(evidence, dict):
                raise ArtifactRejected(f"'{relative_path}' has a non-object evidence block.")
            _reject_unknown(relative_path, evidence, RECOMMENDATION_EVIDENCE_FIELDS, "evidence")
            for condition in evidence.get("matched_conditions") or []:
                if not isinstance(condition, dict):
                    raise ArtifactRejected(
                        f"'{relative_path}' has a non-object matched condition."
                    )
                _reject_unknown(
                    relative_path, condition, MATCHED_CONDITION_FIELDS, "a matched condition"
                )


def _project_report(relative_path: str, kind: str, document: Any) -> dict:
    """Keep the fields the runtime and the lineage checks read; drop everything else."""
    body = document[0] if isinstance(document, list) and document else document
    if not isinstance(body, dict):
        raise ArtifactRejected(f"'{relative_path}' is not a result report object.")
    fields = SCORE_REPORT_FIELDS if kind == "score_report" else RECOMMENDATION_REPORT_FIELDS
    projected = {field: body[field] for field in fields if field in body}
    reconciliation = projected.get("reconciliation")
    if isinstance(reconciliation, dict):
        projected["reconciliation"] = {
            field: value
            for field, value in reconciliation.items()
            if field in RECONCILIATION_FIELDS
        }
    elif "reconciliation" in projected:
        del projected["reconciliation"]
    return projected


def prepare_for_publish(relative_path: str, payload: bytes) -> tuple[bytes, Any]:
    """Return the bytes that may be published, and the parsed document behind them.

    Datasets are validated against their schema and published unchanged, so their bytes
    still match what the pipeline wrote. The Customer Profile and the two result reports are
    published as projections: those documents contain fields nothing downstream reads and
    that should not leave the machine at all.
    """
    try:
        document = json.loads(payload)
    except ValueError as exc:
        raise ArtifactRejected(f"'{relative_path}' is not valid JSON.") from exc

    kind = _artifact_kind(relative_path)
    if kind in {"score_report", "recommendation_report"}:
        projected = _project_report(relative_path, kind, document)
        projected_records = [projected]
        return json.dumps(projected_records, ensure_ascii=False).encode("utf-8"), projected_records
    if kind == "profile":
        rows = _rows(document, relative_path)
        projected_rows = [
            {field: row[field] for field in PROFILE_PUBLISHED_FIELDS if field in row}
            for row in rows
        ]
        # Validated after projection, so the projection itself has to satisfy the schema
        # rather than being trusted to have removed the right fields.
        _validate_dataset(relative_path, kind, projected_rows)
        return json.dumps(projected_rows, ensure_ascii=False).encode("utf-8"), projected_rows

    _validate_dataset(relative_path, kind, document)
    return payload, document


def validate_published_payload(relative_path: str, payload: bytes) -> Any:
    """Re-apply the schema to bytes coming back from the bucket.

    A digest proves an object matches the pointer, not that the pair is sane: whoever could
    write the object could write the pointer too. Re-validating on the way in means a
    published artifact that has grown a field nobody approved is refused at read time as
    well as at publish time.
    """
    try:
        document = json.loads(payload)
    except ValueError as exc:
        raise ArtifactChecksumMismatch(
            f"Published artifact '{relative_path}' is not valid JSON."
        ) from exc

    kind = _artifact_kind(relative_path)
    try:
        if kind in {"score_report", "recommendation_report"}:
            body = document[0] if isinstance(document, list) and document else document
            if not isinstance(body, dict):
                raise ArtifactRejected(f"'{relative_path}' is not a result report object.")
            allowed = frozenset(
                SCORE_REPORT_FIELDS if kind == "score_report" else RECOMMENDATION_REPORT_FIELDS
            )
            _reject_unknown(relative_path, body, allowed, "the report")
            reconciliation = body.get("reconciliation")
            if isinstance(reconciliation, dict):
                _reject_unknown(
                    relative_path, reconciliation, RECONCILIATION_FIELDS, "reconciliation"
                )
        else:
            _validate_dataset(relative_path, kind, document)
    except ArtifactRejected as exc:
        raise ArtifactLineageMismatch(
            f"Published artifact '{relative_path}' does not match its publish schema."
        ) from exc
    return document


def _report_body(document: Any, relative_path: str) -> dict:
    body = document[0] if isinstance(document, list) and document else document
    if not isinstance(body, dict):
        raise ArtifactLineageMismatch(f"'{relative_path}' is not a result report object.")
    return body


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ArtifactLineageMismatch(message)


def check_lineage(artifacts: dict[str, bytes], documents: dict[str, Any], runs: PublishedRuns) -> None:
    """The two result reports must describe this snapshot and match their own datasets."""
    score_report_path = f"reports/sprint2/{runs.score_dataset_run_id}/score_dataset_result.json"
    score_dataset_path = f"output/sprint2/{runs.score_dataset_run_id}/customer_score_dataset.json"
    rec_report_path = (
        f"reports/sprint3/{runs.recommendation_dataset_run_id}/recommendation_dataset_result.json"
    )
    rec_dataset_path = (
        f"output/sprint3/{runs.recommendation_dataset_run_id}/customer_recommendation_dataset.json"
    )

    score_report = _report_body(documents[score_report_path], score_report_path)
    rec_report = _report_body(documents[rec_report_path], rec_report_path)

    _require(
        score_report.get("run_id") == runs.score_dataset_run_id,
        "The Score Dataset report names a different run than the pointer.",
    )
    _require(
        score_report.get("source_run_id") == runs.source_run_id,
        "The Score Dataset report names a different source run than the pointer.",
    )
    _require(
        score_report.get("dataset_path")
        == f"sprint2/{runs.score_dataset_run_id}/customer_score_dataset.json",
        "The Score Dataset report points at a different dataset file.",
    )
    _require(
        score_report.get("dataset_checksum") == _sha256(artifacts[score_dataset_path]),
        "The Score Dataset does not match the checksum its own report records.",
    )

    _require(
        rec_report.get("run_id") == runs.recommendation_dataset_run_id,
        "The Recommendation Dataset report names a different run than the pointer.",
    )
    _require(
        rec_report.get("source_run_id") == runs.source_run_id,
        "The Recommendation Dataset report names a different source run than the pointer.",
    )
    _require(
        rec_report.get("score_dataset_run_id") == runs.score_dataset_run_id,
        "The Recommendation Dataset report names a different Score Dataset run than the pointer.",
    )
    _require(
        rec_report.get("dataset_path")
        == f"sprint3/{runs.recommendation_dataset_run_id}/customer_recommendation_dataset.json",
        "The Recommendation Dataset report points at a different dataset file.",
    )
    _require(
        rec_report.get("dataset_checksum") == _sha256(artifacts[rec_dataset_path]),
        "The Recommendation Dataset does not match the checksum its own report records.",
    )


def prepare_snapshot(local_root: Path, runs: PublishedRuns) -> dict[str, bytes]:
    """Every local gate a publish applies, with no client and no network involved.

    Reads the six whitelisted artifacts, applies the per-artifact schema allowlist and the
    Customer Profile / report projections, then checks that the two result reports still
    agree with their datasets on checksum and lineage. Returns the exact bytes that would be
    uploaded, keyed by the relative path each would take in the bucket.

    Split out of :meth:`S3ArtifactStore.publish` so that a rehearsal can run the identical
    gates without constructing a client: a caller that never wants to reach AWS calls this
    directly, and cannot reach it by accident. Anything that fails here raises before a
    publish sends its first request, which is what makes a rejected artifact mean "nothing
    was uploaded" rather than "half a snapshot is in the bucket".
    """
    local_root = Path(local_root)
    artifacts: dict[str, bytes] = {}
    documents: dict[str, Any] = {}
    for relative_path in published_artifact_paths(runs):
        payload = _read_local_artifact(local_root, relative_path)
        publishable, document = prepare_for_publish(relative_path, payload)
        documents[relative_path] = document
        artifacts[relative_path] = publishable

    check_lineage(artifacts, documents, runs)
    return artifacts


def _error_code(exc: Exception) -> str:
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        error = response.get("Error") or {}
        code = str(error.get("Code", ""))
        status = str((response.get("ResponseMetadata") or {}).get("HTTPStatusCode", ""))
        return code or status
    return type(exc).__name__


def _is_missing_bucket(exc: Exception) -> bool:
    """The bucket itself is not there, which is never a statement about publication.

    Deliberately separate from :func:`_is_missing`: a missing *key* under a bucket that
    exists can mean "nothing published yet", while a missing bucket means the name is wrong,
    the endpoint is wrong, or someone deleted it. Reading that as readiness would answer 409
    to a misconfigured deployment and leave it looking like it was merely waiting for a run.

    ``GetObject`` reports this as ``NoSuchBucket``. ``HeadObject`` has no body to carry an
    error code and answers a bare ``404`` for both cases, so the publish-side probe cannot
    make this distinction -- which is why the read path, the one that decides the API status,
    uses ``GetObject`` rather than a head request.
    """
    return _error_code(exc) == "NoSuchBucket"


def _is_missing(exc: Exception) -> bool:
    return _error_code(exc) in {"NoSuchKey", "404", "NotFound", "KeyError"}


def _is_denied(exc: Exception) -> bool:
    return _error_code(exc) in {"AccessDenied", "403", "Forbidden", "PermissionError"}


def _is_conflict(exc: Exception) -> bool:
    """A conditional write was refused.

    S3 answers ``412 PreconditionFailed`` when ``If-None-Match``/``If-Match`` is not
    satisfied, and ``409 ConditionalRequestConflict`` when a concurrent write raced this one.
    Both mean the same thing here: do not overwrite.
    """
    return _error_code(exc) in {
        "PreconditionFailed",
        "412",
        "ConditionalRequestConflict",
        "409",
    }


class S3ArtifactStore:
    """Publish and read one serving snapshot in a private S3-compatible bucket.

    Constructing this either succeeds or raises :class:`ArtifactStoreError`. That is a
    contract the callers depend on: ``resolve_published_settings`` catches that one type to
    keep the process up, so a constructor that raised anything else would take the whole
    application down at import instead of degrading the data routes.
    """

    def __init__(
        self,
        bucket: str,
        prefix: str = "customer-intelligence",
        client: Any | None = None,
        endpoint_url: str | None = None,
    ):
        if not bucket.strip():
            raise ValueError("artifact bucket must not be empty")
        self._bucket = bucket
        self._prefix = prefix.strip("/")
        if client is None:
            client = self._build_client(endpoint_url)
        self._client = client

    @staticmethod
    def _build_client(endpoint_url: str | None) -> Any:
        """Build the provider client, turning setup failures into this module's error type.

        Two things go wrong here on a misconfigured runtime, and neither is a reason to
        refuse to start: the provider library is not installed, and the provider refuses to
        build a client at all (no region, an unknown profile, half a credential). Both used
        to escape as their own exception types and crash ``create_app`` at import time.

        No credentials are passed, and this repository defines no access-key setting. boto3
        resolves an identity through its standard provider chain -- environment variables,
        SSO/STS cache, shared config, then instance or container role -- so keeping static
        keys out of that chain is an operational control, not something this code enforces.
        """
        try:
            import boto3
        except ImportError:
            raise ArtifactStoreError(
                "The artifact store client library is not available in this runtime."
            ) from None

        try:
            return boto3.client("s3", endpoint_url=endpoint_url)
        except Exception:  # noqa: BLE001 - provider exception types are not this contract
            raise ArtifactStoreError(
                "The artifact store client could not be created from this configuration."
            ) from None

    def _key(self, path: str) -> str:
        return "/".join(part for part in (self._prefix, path) if part)

    @staticmethod
    def published_paths(runs: PublishedRuns) -> tuple[str, ...]:
        """The minimal artifact set needed by the API and Dashboard repositories."""
        return published_artifact_paths(runs)

    # --- publish -----------------------------------------------------------------------

    def publish(self, local_root: Path, runs: PublishedRuns) -> PublishedPointer:
        """Upload exactly the whitelisted artifacts, then make them visible.

        Every gate runs over the whole set before the first S3 request, so a rejected
        artifact means nothing was published rather than a half-written snapshot.
        """
        local_root = Path(local_root)
        relative_paths = published_artifact_paths(runs)
        artifacts = prepare_snapshot(local_root, runs)
        digests = {path: _sha256(payload) for path, payload in artifacts.items()}

        for relative_path in relative_paths:
            self._put_immutable(relative_path, artifacts[relative_path], digests[relative_path])

        pointer = PublishedPointer(
            schema_version=POINTER_SCHEMA_VERSION, runs=runs, artifact_digests=digests
        )
        # Written last and only once every object is in place: the pointer is what makes a
        # snapshot visible, so a reader can never resolve a run that is still uploading.
        self._swap_pointer(pointer)
        return pointer

    def _put_immutable(self, relative_path: str, payload: bytes, digest: str) -> None:
        """Create one object, or accept that an identical one is already there.

        ``If-None-Match: *`` is the guarantee: S3 accepts the write only if the key does not
        exist. Reading first and writing after would leave a window where two publishers both
        see nothing and both write; the precondition closes it in the service.

        A refused precondition means the key exists. Identical bytes are a retry of an
        interrupted publish and are fine to skip; different bytes mean two runs claimed one
        run id, which is a lineage failure rather than something to overwrite.
        """
        try:
            self._client.put_object(
                Bucket=self._bucket,
                Key=self._key(relative_path),
                Body=payload,
                ContentType="application/json",
                IfNoneMatch="*",
            )
            return
        except Exception as exc:  # noqa: BLE001 - provider exception types are not this contract
            if _is_denied(exc):
                raise ArtifactAccessDenied(
                    "The publishing identity may not write the published artifacts."
                ) from None
            if not _is_conflict(exc):
                raise ArtifactStoreError(f"Publishing '{relative_path}' failed.") from None

        existing = self._get(relative_path)
        if _sha256(existing) != digest:
            raise ArtifactConflict(
                f"'{relative_path}' already exists with different content; run IDs are "
                "immutable, so publishing stopped instead of overwriting it."
            )

    def _swap_pointer(self, pointer: PublishedPointer) -> None:
        """Replace the pointer only if it still holds the ETag this publish observed.

        The pointer is the one mutable object in the layout, so it is the one place two
        publishers could overwrite each other. ``If-Match`` on the observed ETag makes the
        loser fail loudly instead of silently winning; the first publish uses
        ``If-None-Match: *`` because there is nothing to match yet.
        """
        etag = self._pointer_etag()
        condition = {"IfMatch": etag} if etag else {"IfNoneMatch": "*"}
        try:
            self._client.put_object(
                Bucket=self._bucket,
                Key=self._key(POINTER_PATH),
                Body=pointer.model_dump_json().encode("utf-8"),
                ContentType="application/json",
                **condition,
            )
        except Exception as exc:  # noqa: BLE001 - provider exception types are not this contract
            if _is_denied(exc):
                raise ArtifactAccessDenied(
                    "The publishing identity may not update the published pointer."
                ) from None
            if _is_conflict(exc) or _is_missing(exc):
                # 412 = the ETag moved on. 409 = a concurrent request raced this one. 404 =
                # the pointer was deleted between the head and the put; S3 documents all
                # three for conditional writes, and the answer to each is the same: re-read
                # and publish again rather than force a write.
                raise ArtifactConflict(
                    "Another publish changed the pointer while this one was running; "
                    "nothing was overwritten. Re-read the pointer and publish again."
                ) from None
            raise ArtifactStoreError("Publishing the pointer failed.") from None

    def _pointer_etag(self) -> str | None:
        """ETag of the current pointer, or None when there is none yet."""
        try:
            response = self._client.head_object(
                Bucket=self._bucket, Key=self._key(POINTER_PATH)
            )
        except Exception as exc:  # noqa: BLE001 - provider exception types are not this contract
            if _is_missing(exc):
                return None
            if _is_denied(exc):
                raise ArtifactAccessDenied(
                    "The publishing identity may not read the published pointer."
                ) from None
            raise ArtifactStoreError("Reading the published pointer failed.") from None
        return response.get("ETag")

    # --- read --------------------------------------------------------------------------

    def sync_current(self, destination: Path) -> PublishedRuns:
        """Download the current snapshot into ``destination`` and verify it end to end.

        Only the pointer and the six keys it names are requested: there is no ``ListBucket``
        call anywhere in this class, so a stray object in the bucket is never discovered,
        let alone served.
        """
        pointer = self._read_pointer()
        runs = pointer.runs
        relative_paths = published_artifact_paths(runs)

        if set(pointer.artifact_digests) != set(relative_paths):
            raise ArtifactLineageMismatch(
                "The published pointer does not record a digest for exactly the published "
                "artifact set."
            )

        destination = Path(destination)
        if self._cache_is_current(destination, pointer, relative_paths):
            # The cached copy is byte-identical to what the pointer describes, so the
            # snapshot is already local and verified. Skipping the download matters: the API
            # re-resolves the pointer on every request, and re-fetching six objects each time
            # would turn one request into seven.
            return runs

        artifacts: dict[str, bytes] = {}
        documents: dict[str, Any] = {}
        for relative_path in relative_paths:
            payload = self._get(relative_path)
            if _sha256(payload) != pointer.artifact_digests[relative_path]:
                raise ArtifactChecksumMismatch(
                    f"Published artifact '{relative_path}' does not match its recorded digest."
                )
            artifacts[relative_path] = payload
            documents[relative_path] = validate_published_payload(relative_path, payload)

        # Re-checked on the way in as well as on the way out: the pointer and the reports are
        # separate objects, and only this proves they still describe the same snapshot.
        check_lineage(artifacts, documents, runs)

        for relative_path, payload in artifacts.items():
            target = destination / relative_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(payload)
        local_pointer = destination / POINTER_PATH
        local_pointer.parent.mkdir(parents=True, exist_ok=True)
        local_pointer.write_text(pointer.model_dump_json(), encoding="utf-8")
        return runs

    def _cache_is_current(
        self, destination: Path, pointer: PublishedPointer, relative_paths: tuple[str, ...]
    ) -> bool:
        """True when every cached artifact already matches the digest the pointer records.

        Verification is not skipped here, only the network: the cached bytes are hashed and
        compared, so a truncated or edited cache file is treated as no cache at all.
        """
        cached_pointer = destination / POINTER_PATH
        if not cached_pointer.is_file():
            return False
        if cached_pointer.read_text(encoding="utf-8") != pointer.model_dump_json():
            return False
        for relative_path in relative_paths:
            target = destination / relative_path
            if not target.is_file():
                return False
            if _sha256(target.read_bytes()) != pointer.artifact_digests[relative_path]:
                return False
        return True

    def _read_pointer(self) -> PublishedPointer:
        payload = self._get(POINTER_PATH, label="pointer")
        try:
            return PublishedPointer.model_validate_json(payload)
        except ValueError as exc:
            # A pointer written by the pre-whitelist backend has no digests and no schema
            # version. It cannot be verified, so it is refused rather than trusted: publish
            # the snapshot again with this backend to make it servable.
            raise ArtifactLineageMismatch(
                "The published pointer is not a supported, verifiable pointer; republish the "
                "snapshot before serving it."
            ) from exc

    def _get(self, relative_path: str, label: str | None = None) -> bytes:
        """Fetch one object, translating provider errors into this module's taxonomy.

        Messages carry the relative artifact path only. The bucket, the prefix and the
        provider's own wording stay out of them.
        """
        try:
            response = self._client.get_object(
                Bucket=self._bucket, Key=self._key(relative_path)
            )
            return response["Body"].read()
        except Exception as exc:  # noqa: BLE001 - provider exception types are not this contract
            if _is_missing_bucket(exc):
                # Checked before the key cases: with no bucket there is nowhere for a
                # snapshot to be published, so this is a deployment fault -- a wrong name, a
                # wrong endpoint, a deleted bucket -- and never a readiness state.
                raise ArtifactStoreError(
                    "The published artifact store is not reachable."
                ) from None
            if _is_missing(exc):
                # Which object is missing decides what kind of answer the runtime owes.
                # No pointer at all: nothing has been published, which is readiness. An
                # object the pointer names: the snapshot is incomplete, which is a fault.
                if relative_path == POINTER_PATH:
                    raise PointerNotPublished(
                        "No snapshot has been published to this store yet."
                    ) from None
                raise ArtifactNotPublished(
                    f"Published {label or 'artifact'} '{relative_path}' is named by the "
                    "pointer but is not in the store."
                ) from None
            if _is_denied(exc):
                raise ArtifactAccessDenied(
                    "The runtime identity may not read the published artifacts."
                ) from None
            raise ArtifactStoreError(
                f"Reading published {label or 'artifact'} '{relative_path}' failed."
            ) from None
