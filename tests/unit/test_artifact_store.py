"""The S3 artifact store, exercised entirely against a fake client.

No AWS: no credentials, no bucket, no network, no upload. The fake below is the whole
service, and most tests assert on what the store *asked* it to do -- which is the point,
because the property under test is that a forbidden file never becomes a request at all.
"""

import hashlib
import io
import json
import sys
import traceback
from pathlib import Path

import pytest

from customer_intelligence.api.auth import API_KEY_HEADER
from customer_intelligence.config import Settings
from customer_intelligence.storage.artifact_store import (
    POINTER_PATH,
    POINTER_SCHEMA_VERSION,
    ArtifactAccessDenied,
    ArtifactChecksumMismatch,
    ArtifactConflict,
    ArtifactLineageMismatch,
    ArtifactNotPublished,
    ArtifactRejected,
    ArtifactStoreError,
    PointerNotPublished,
    PublishedPointer,
    PublishedRuns,
    S3ArtifactStore,
    published_artifact_paths,
)
from customer_intelligence.storage import published as published_module
from customer_intelligence.storage.published import (
    REMOTE_NOT_PUBLISHED,
    REMOTE_READY,
    REMOTE_UNAVAILABLE,
    hydrate_published_settings,
    hydrate_published_settings_or_unready,
    resolve_published_settings,
)

# Published artifact set, its S3 layout, and the runtime that reads it.
pytestmark = [pytest.mark.core_dq, pytest.mark.integration_api]

SOURCE = "20260824T041940Z-source01"
SCORE = "20260824T072813Z-score01"
RECOMMENDATION = "20260824T073029Z-rec0001"
BUCKET = "artifacts-bucket-for-tests"
PREFIX = "production"

RUNS = PublishedRuns(
    source_run_id=SOURCE,
    score_dataset_run_id=SCORE,
    recommendation_dataset_run_id=RECOMMENDATION,
)

# Every route that serves published data: three on v1, five on Sprint 2. Kept in one place
# because each of these is a public contract, and a route added to the API but not to this
# tuple is a status nobody checked. `/v1/openapi.json` and `/v1/docs` are deliberately absent
# -- they serve the contract document itself and stay available with no snapshot at all.
DATA_ROUTES = (
    "/v1/customer/1/summary",
    "/v1/customer/1/insight",
    "/v1/customer/1/recommendation",
    "/customer/1/profile",
    "/customer/1/segment",
    "/customer/1/score",
    "/customers",
    "/segments",
)

# One of each kind that must never reach a bucket.
SENTINELS = {
    "api_key": "sentinel-api-key-not-a-real-secret",
    "email": "sentinel@example.invalid",
}
API_TEST_KEY = "artifact-store-test-api-key"
API_HEADERS = {API_KEY_HEADER: API_TEST_KEY}


class ClientError(Exception):
    """Shaped like botocore's ClientError: the store reads response['Error']['Code']."""

    def __init__(self, code: str, status: int):
        super().__init__(code)
        self.response = {"Error": {"Code": code}, "ResponseMetadata": {"HTTPStatusCode": status}}


class FakeS3:
    """Records every key the store touches; nothing else exists.

    Implements only the four calls the store makes. There is deliberately no ``list_objects``
    here: if the store ever started listing the bucket, these tests would fail with an
    AttributeError rather than quietly passing.
    """

    def __init__(self, bucket_exists: bool = True):
        # key -> (payload, etag)
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.puts: list[str] = []
        self.gets: list[str] = []
        self.denied: set[str] = set()
        # A deleted, misnamed or wrong-endpoint bucket fails every call, not just one key.
        self.bucket_exists = bucket_exists
        self._etag = 0

    def payload(self, key: str) -> bytes:
        return self.objects[key][0]

    def _check_bucket(self) -> None:
        if not self.bucket_exists:
            raise ClientError("NoSuchBucket", 404)

    def put_object(self, *, Bucket, Key, Body, ContentType="", IfNoneMatch=None, IfMatch=None):
        self.puts.append(Key)
        self._check_bucket()
        if Key in self.denied:
            raise ClientError("AccessDenied", 403)
        current = self.objects.get(Key)
        if IfNoneMatch == "*" and current is not None:
            raise ClientError("PreconditionFailed", 412)
        if IfMatch is not None and (current is None or current[1] != IfMatch):
            raise ClientError("PreconditionFailed", 412)
        self._etag += 1
        self.objects[Key] = (Body, f'"etag-{self._etag}"')

    def get_object(self, *, Bucket, Key):
        self.gets.append(Key)
        self._check_bucket()
        if Key in self.denied:
            raise ClientError("AccessDenied", 403)
        if Key not in self.objects:
            raise ClientError("NoSuchKey", 404)
        return {"Body": io.BytesIO(self.objects[Key][0])}

    def head_object(self, *, Bucket, Key):
        self.gets.append(f"{Key}#head")
        self._check_bucket()
        if Key in self.denied:
            raise ClientError("AccessDenied", 403)
        if Key not in self.objects:
            raise ClientError("NoSuchKey", 404)
        return {"ETag": self.objects[Key][1]}


def _score_report(dataset: bytes, **overrides) -> dict:
    report = {
        "run_id": SCORE,
        "source_run_id": SOURCE,
        "dataset_path": f"sprint2/{SCORE}/customer_score_dataset.json",
        "dataset_checksum": hashlib.sha256(dataset).hexdigest(),
        "valid_count": 1,
    }
    report.update(overrides)
    return report


def _recommendation_report(dataset: bytes, **overrides) -> dict:
    report = {
        "run_id": RECOMMENDATION,
        "source_run_id": SOURCE,
        "score_dataset_run_id": SCORE,
        "dataset_path": f"sprint3/{RECOMMENDATION}/customer_recommendation_dataset.json",
        "dataset_checksum": hashlib.sha256(dataset).hexdigest(),
        "output_count": 1,
    }
    report.update(overrides)
    return report


def _write(path: Path, payload) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
    path.write_bytes(data)
    return data


def workspace(tmp_path: Path, **overrides) -> Path:
    """A workspace holding one publishable snapshot plus data nobody may publish."""
    root = tmp_path / "data"
    profile = overrides.get(
        "profile",
        [
            {
                "customer_id": 1,
                "name": "Fixture Person",
                "email": SENTINELS["email"],
                "phone": "0900000001",
                "birthday": "1992-09-30",
            }
        ],
    )
    features = overrides.get("features", [{"customer_id": 1, "booking_count": 2, "total_revenue": "10.00"}])
    score_rows = overrides.get("score_rows", [{"customer_id": 1, "segment": "Potential", "customer_score": 17}])
    rec_rows = overrides.get("rec_rows", [{"customer_id": 1, "rule_id": "REC-POTENTIAL-001", "rank": 1}])

    _write(root / "output" / SOURCE / "customer_dataset.json", profile)
    _write(root / "output" / SOURCE / "customer_feature_dataset.json", features)
    score_bytes = _write(root / "output" / "sprint2" / SCORE / "customer_score_dataset.json", score_rows)
    rec_bytes = _write(
        root / "output" / "sprint3" / RECOMMENDATION / "customer_recommendation_dataset.json", rec_rows
    )
    _write(
        root / "reports" / "sprint2" / SCORE / "score_dataset_result.json",
        overrides.get("score_report", [_score_report(score_bytes)]),
    )
    _write(
        root / "reports" / "sprint3" / RECOMMENDATION / "recommendation_dataset_result.json",
        overrides.get("rec_report", [_recommendation_report(rec_bytes)]),
    )

    # Present in every real workspace and never publishable.
    _write(root / "raw" / SOURCE / "customers.json", {"data": [{"email": SENTINELS["email"]}]})
    _write(root / "raw" / SOURCE / "manifest.json", {"run_id": SOURCE, "api_prefix": "/api/v1"})
    _write(
        root / "reports" / SOURCE / "data_quality_report.json",
        [
            {
                "status": "COMPLETE",
                "issue_summary": {
                    "null_gender": {"count": 1, "examples": [{"raw_value": SENTINELS["email"]}]}
                },
            }
        ],
    )
    _write(root / ".env", f"TEAM_A_API_KEY={SENTINELS['api_key']}\n".encode("utf-8"))
    return root


def store(client: FakeS3) -> S3ArtifactStore:
    return S3ArtifactStore(BUCKET, PREFIX, client)


# --- the whitelist is the rule ----------------------------------------------------------


def test_publish_uploads_exactly_the_six_whitelisted_objects_then_the_pointer(tmp_path):
    client = FakeS3()

    pointer = store(client).publish(workspace(tmp_path), RUNS)

    expected = [f"{PREFIX}/{path}" for path in published_artifact_paths(RUNS)]
    assert client.puts == expected + [f"{PREFIX}/{POINTER_PATH}"]
    assert client.puts[-1].endswith(POINTER_PATH)
    assert pointer.schema_version == POINTER_SCHEMA_VERSION
    assert set(pointer.artifact_digests) == set(published_artifact_paths(RUNS))


def test_publish_preserves_one_element_result_report_arrays(tmp_path):
    client = FakeS3()

    store(client).publish(workspace(tmp_path), RUNS)

    for report_path in (
        f"reports/sprint2/{SCORE}/score_dataset_result.json",
        f"reports/sprint3/{RECOMMENDATION}/recommendation_dataset_result.json",
    ):
        report = json.loads(client.payload(f"{PREFIX}/{report_path}"))
        assert isinstance(report, list)
        assert len(report) == 1


def test_publish_never_touches_raw_data_the_dq_report_or_the_env_file(tmp_path):
    client = FakeS3()

    store(client).publish(workspace(tmp_path), RUNS)

    touched = "\n".join(client.puts)
    assert "/raw/" not in touched
    assert "data_quality_report" not in touched
    assert ".env" not in touched
    uploaded = b"".join(client.payload(key) for key in client.objects).decode("utf-8")
    assert SENTINELS["api_key"] not in uploaded


@pytest.mark.parametrize(
    ("label", "relative_path"),
    [
        ("raw Team A payload", f"raw/{SOURCE}/customers.json"),
        ("raw manifest", f"raw/{SOURCE}/manifest.json"),
        ("data quality report", f"reports/{SOURCE}/data_quality_report.json"),
        ("env file", ".env"),
        ("prevalidation stage", f"reports/sprint2/{SCORE}/prevalidation_result.json"),
        ("traversal", f"output/{SOURCE}/../../../.env"),
    ],
)
def test_forbidden_paths_are_not_in_the_whitelist(label, relative_path):
    assert relative_path not in published_artifact_paths(RUNS)


def test_the_store_never_lists_the_bucket(tmp_path):
    """FakeS3 has no list_objects; publishing and reading must not need one."""
    client = FakeS3()
    published = store(client)
    published.publish(workspace(tmp_path), RUNS)

    published.sync_current(tmp_path / "cache")

    assert not hasattr(client, "list_objects_v2")
    assert all("#head" in key or key.startswith(f"{PREFIX}/") for key in client.gets)


# --- publish gates ----------------------------------------------------------------------


def test_a_missing_artifact_stops_the_publish_before_any_request(tmp_path):
    client = FakeS3()
    root = workspace(tmp_path)
    (root / "output" / "sprint2" / SCORE / "customer_score_dataset.json").unlink()

    with pytest.raises(ArtifactNotPublished):
        store(client).publish(root, RUNS)

    assert client.puts == []


def test_a_symlinked_artifact_is_refused(tmp_path):
    client = FakeS3()
    root = workspace(tmp_path)
    target = root / "output" / SOURCE / "customer_feature_dataset.json"
    target.unlink()
    try:
        target.symlink_to(root / "raw" / SOURCE / "customers.json")
    except (OSError, NotImplementedError):
        pytest.skip("this platform does not allow creating symlinks without elevation")

    with pytest.raises(ArtifactRejected, match="symlink"):
        store(client).publish(root, RUNS)
    assert client.puts == []


@pytest.mark.parametrize(
    ("label", "override"),
    [
        ("an obvious credential key", {"features": [{"customer_id": 1, "api_key": SENTINELS["api_key"]}]}),
        # The four a denylist of "known bad names" would have let through.
        ("a renamed identity field", {"features": [{"customer_id": 1, "contact_email": SENTINELS["email"]}]}),
        ("a raw payload dump", {"score_rows": [{"customer_id": 1, "raw_payload": {"email": SENTINELS["email"]}}]}),
        ("a renamed header field", {"score_rows": [{"customer_id": 1, "authorization_header": "Bearer x"}]}),
        ("a secret under a generic key", {"features": [{"customer_id": 1, "value": SENTINELS["api_key"]}]}),
    ],
)
def test_any_field_outside_the_publish_schema_stops_the_publish(tmp_path, label, override):
    """Allowlist, not denylist: an unnamed field is refused whatever it is called."""
    client = FakeS3()

    with pytest.raises(ArtifactRejected, match="unpublishable field"):
        store(client).publish(workspace(tmp_path, **override), RUNS)

    assert client.puts == []


def test_an_unknown_field_nested_deep_inside_an_artifact_is_still_refused(tmp_path):
    """Nested structures have their own schemas, so depth does not hide a new field."""
    client = FakeS3()
    root = workspace(
        tmp_path,
        rec_rows=[
            {
                "customer_id": 1,
                "rank": 1,
                "evidence": {
                    "outcome": "MATCHED",
                    "matched_conditions": [
                        {"field": "segment", "operator": "eq", "authorization": "Bearer x"}
                    ],
                },
            }
        ],
    )

    with pytest.raises(ArtifactRejected, match="unpublishable field"):
        store(client).publish(root, RUNS)

    assert client.puts == []


@pytest.mark.parametrize(
    ("label", "override"),
    [
        ("email in the score dataset", {"score_rows": [{"customer_id": 1, "email": SENTINELS["email"]}]}),
        ("name in the feature dataset", {"features": [{"customer_id": 1, "name": "Fixture Person"}]}),
        ("phone in the recommendation dataset", {"rec_rows": [{"customer_id": 1, "phone": "0900000001"}]}),
    ],
)
def test_identity_fields_are_refused_outside_the_customer_profile(tmp_path, label, override):
    client = FakeS3()
    root = workspace(tmp_path, **override)

    with pytest.raises(ArtifactRejected, match="unpublishable field"):
        store(client).publish(root, RUNS)

    assert client.puts == []


def test_the_published_profile_drops_contact_identifiers(tmp_path):
    """Email, phone and birthday are removed at the boundary; nothing downstream reads them."""
    client = FakeS3()

    store(client).publish(workspace(tmp_path), RUNS)

    profile = json.loads(client.payload(f"{PREFIX}/output/{SOURCE}/customer_dataset.json"))
    assert profile == [{"customer_id": 1, "name": "Fixture Person"}]
    for dropped in ("email", "phone", "birthday"):
        assert dropped not in profile[0]
    # The local artifact is untouched: only what leaves the machine is reduced.
    local = json.loads(
        (workspace(tmp_path / "again") / "output" / SOURCE / "customer_dataset.json").read_text(
            encoding="utf-8"
        )
    )
    assert local[0]["email"] == SENTINELS["email"]


def test_the_published_profile_keeps_what_the_sprint2_profile_route_serves(tmp_path):
    client = FakeS3()
    root = workspace(
        tmp_path,
        profile=[
            {
                "customer_id": 1,
                "name": "Fixture Person",
                "gender": "female",
                "nationality": "Vietnamese",
                "created_at": "2026-01-05T00:00:00+00:00",
                "updated_at": "2026-07-20T00:00:00+00:00",
                "email": SENTINELS["email"],
                "phone": "0900000001",
                "birthday": "1992-09-30",
            }
        ],
    )

    store(client).publish(root, RUNS)

    published = json.loads(client.payload(f"{PREFIX}/output/{SOURCE}/customer_dataset.json"))[0]
    assert sorted(published) == [
        "created_at",
        "customer_id",
        "gender",
        "name",
        "nationality",
        "updated_at",
    ]


def test_the_published_reports_drop_the_quarantined_rows(tmp_path):
    """A result report names excluded customers and why; the bucket copy does not need that."""
    client = FakeS3()
    score_dataset = json.dumps([{"customer_id": 1, "segment": "Potential", "customer_score": 17}]).encode("utf-8")
    root = workspace(
        tmp_path,
        score_report=[
            _score_report(
                score_dataset,
                quarantined=[{"customer_id": 42, "issue_types": ["negative_revenue"], "reasons": ["…"]}],
                reproducibility_checksum="abc",
            )
        ],
    )

    store(client).publish(root, RUNS)

    published = json.loads(client.payload(f"{PREFIX}/reports/sprint2/{SCORE}/score_dataset_result.json"))
    assert isinstance(published, list)
    assert len(published) == 1
    published = published[0]
    assert "quarantined" not in published
    assert "reproducibility_checksum" not in published
    # What lineage and the runtime read is still there.
    assert published["dataset_checksum"] == _score_report(score_dataset)["dataset_checksum"]
    assert published["run_id"] == SCORE


def test_an_artifact_that_is_not_json_is_refused(tmp_path):
    client = FakeS3()
    root = workspace(tmp_path)
    _write(root / "output" / SOURCE / "customer_feature_dataset.json", b"not json at all")

    with pytest.raises(ArtifactRejected, match="valid JSON"):
        store(client).publish(root, RUNS)

    assert client.puts == []


@pytest.mark.parametrize(
    ("label", "override"),
    [
        ("score report names another run", {"score_report": [_score_report(b"[]", run_id="other")]}),
        ("score report names another source", {"score_report": [_score_report(b"[]", source_run_id="other")]}),
        ("score report points elsewhere", {"score_report": [_score_report(b"[]", dataset_path="sprint2/other/x.json")]}),
        ("recommendation report names another score run", {"rec_report": [_recommendation_report(b"[]", score_dataset_run_id="other")]}),
    ],
)
def test_a_report_from_another_snapshot_stops_the_publish(tmp_path, label, override):
    client = FakeS3()

    with pytest.raises(ArtifactLineageMismatch):
        store(client).publish(workspace(tmp_path, **override), RUNS)

    assert client.puts == []


def test_a_dataset_that_does_not_match_its_report_checksum_stops_the_publish(tmp_path):
    client = FakeS3()
    root = workspace(tmp_path)
    _write(
        root / "output" / "sprint2" / SCORE / "customer_score_dataset.json",
        [{"customer_id": 999, "segment": "VIP", "customer_score": 99}],
    )

    with pytest.raises(ArtifactLineageMismatch, match="checksum"):
        store(client).publish(root, RUNS)

    assert client.puts == []


# --- conditional writes -----------------------------------------------------------------


def test_every_artifact_is_written_with_if_none_match(tmp_path):
    client = FakeS3()
    seen: list[tuple[str, object, object]] = []
    original = FakeS3.put_object

    def recording(self, *, Bucket, Key, Body, ContentType="", IfNoneMatch=None, IfMatch=None):
        seen.append((Key, IfNoneMatch, IfMatch))
        return original(
            self, Bucket=Bucket, Key=Key, Body=Body, ContentType=ContentType,
            IfNoneMatch=IfNoneMatch, IfMatch=IfMatch,
        )

    FakeS3.put_object = recording
    try:
        store(client).publish(workspace(tmp_path), RUNS)
    finally:
        FakeS3.put_object = original

    artifacts = [entry for entry in seen if not entry[0].endswith(POINTER_PATH)]
    assert [entry[1] for entry in artifacts] == ["*"] * len(published_artifact_paths(RUNS))
    assert all(entry[2] is None for entry in artifacts)
    # First publish: the pointer must not exist yet either.
    pointer_entry = [entry for entry in seen if entry[0].endswith(POINTER_PATH)]
    assert pointer_entry == [(f"{PREFIX}/{POINTER_PATH}", "*", None)]


def test_republishing_identical_bytes_is_accepted_as_a_retry(tmp_path):
    client = FakeS3()
    root = workspace(tmp_path)
    published = store(client)
    published.publish(root, RUNS)
    etags = {key: value[1] for key, value in client.objects.items()}

    published.publish(root, RUNS)

    artifact_keys = [f"{PREFIX}/{path}" for path in published_artifact_paths(RUNS)]
    # Not one artifact was rewritten: If-None-Match refused every one of them.
    assert {key: client.objects[key][1] for key in artifact_keys} == {
        key: etags[key] for key in artifact_keys
    }


def test_a_different_snapshot_claiming_the_same_run_ids_is_refused(tmp_path):
    client = FakeS3()
    store(client).publish(workspace(tmp_path), RUNS)

    tampered = workspace(tmp_path / "second", features=[{"customer_id": 2, "booking_count": 9}])
    with pytest.raises(ArtifactConflict, match="immutable"):
        store(client).publish(tampered, RUNS)


def test_a_conditional_request_conflict_is_handled_like_a_precondition_failure(tmp_path):
    """S3 answers 409 ConditionalRequestConflict when two writes race the same key."""
    client = FakeS3()
    root = workspace(tmp_path)
    original = FakeS3.put_object
    first_key = f"{PREFIX}/{published_artifact_paths(RUNS)[0]}"

    def conflicting(self, *, Bucket, Key, Body, ContentType="", IfNoneMatch=None, IfMatch=None):
        if Key == first_key and Key not in self.objects:
            # The racing publisher won: the key now exists with different bytes.
            self._etag += 1
            self.objects[Key] = (b"[]", f'"etag-{self._etag}"')
            raise ClientError("ConditionalRequestConflict", 409)
        return original(
            self, Bucket=Bucket, Key=Key, Body=Body, ContentType=ContentType,
            IfNoneMatch=IfNoneMatch, IfMatch=IfMatch,
        )

    FakeS3.put_object = conflicting
    try:
        with pytest.raises(ArtifactConflict):
            store(client).publish(root, RUNS)
    finally:
        FakeS3.put_object = original


def test_a_pointer_moved_by_another_publisher_stops_this_publish(tmp_path):
    """If-Match on the observed ETag: the loser of a race fails instead of overwriting."""
    client = FakeS3()
    published = store(client)
    published.publish(workspace(tmp_path), RUNS)

    original = FakeS3.put_object

    def racing(self, *, Bucket, Key, Body, ContentType="", IfNoneMatch=None, IfMatch=None):
        if Key.endswith(POINTER_PATH):
            # Another publisher advanced the pointer between this publish's head and its put.
            self._etag += 1
            self.objects[Key] = (b"{}", f'"etag-{self._etag}"')
        return original(
            self, Bucket=Bucket, Key=Key, Body=Body, ContentType=ContentType,
            IfNoneMatch=IfNoneMatch, IfMatch=IfMatch,
        )

    FakeS3.put_object = racing
    try:
        with pytest.raises(ArtifactConflict, match="Another publish"):
            published.publish(workspace(tmp_path / "third"), RUNS)
    finally:
        FakeS3.put_object = original


def test_a_pointer_deleted_mid_publish_is_reported_as_a_conflict(tmp_path):
    """S3 answers 404 to an If-Match put when a concurrent delete won; that is retriable."""
    client = FakeS3()
    published = store(client)
    published.publish(workspace(tmp_path), RUNS)

    original = FakeS3.put_object

    def deleted_underneath(self, *, Bucket, Key, Body, ContentType="", IfNoneMatch=None, IfMatch=None):
        if Key.endswith(POINTER_PATH) and IfMatch is not None:
            raise ClientError("NoSuchKey", 404)
        return original(
            self, Bucket=Bucket, Key=Key, Body=Body, ContentType=ContentType,
            IfNoneMatch=IfNoneMatch, IfMatch=IfMatch,
        )

    FakeS3.put_object = deleted_underneath
    try:
        with pytest.raises(ArtifactConflict, match="Re-read the pointer"):
            published.publish(workspace(tmp_path / "again"), RUNS)
    finally:
        FakeS3.put_object = original


def test_a_denied_write_never_names_the_bucket(tmp_path):
    client = FakeS3()
    client.denied.add(f"{PREFIX}/{published_artifact_paths(RUNS)[0]}")

    with pytest.raises(ArtifactAccessDenied) as raised:
        store(client).publish(workspace(tmp_path), RUNS)

    assert BUCKET not in str(raised.value)
    assert PREFIX not in str(raised.value)


# --- read -------------------------------------------------------------------------------


def test_sync_current_downloads_verifies_and_writes_the_snapshot(tmp_path):
    client = FakeS3()
    published = store(client)
    published.publish(workspace(tmp_path), RUNS)
    client.gets.clear()

    runs = published.sync_current(tmp_path / "cache")

    assert runs == RUNS
    for relative_path in published_artifact_paths(RUNS):
        assert (tmp_path / "cache" / relative_path).is_file()
    assert client.gets == [f"{PREFIX}/{POINTER_PATH}"] + [
        f"{PREFIX}/{path}" for path in published_artifact_paths(RUNS)
    ]


def test_sync_current_reuses_a_verified_cache_without_refetching(tmp_path):
    """The API re-resolves the pointer per request; a verified cache keeps that to one GET."""
    client = FakeS3()
    published = store(client)
    published.publish(workspace(tmp_path), RUNS)
    published.sync_current(tmp_path / "cache")
    client.gets.clear()

    published.sync_current(tmp_path / "cache")

    assert client.gets == [f"{PREFIX}/{POINTER_PATH}"]


def test_sync_current_refetches_when_a_cached_file_was_edited(tmp_path):
    client = FakeS3()
    published = store(client)
    published.publish(workspace(tmp_path), RUNS)
    published.sync_current(tmp_path / "cache")
    (tmp_path / "cache" / published_artifact_paths(RUNS)[1]).write_text("[]", encoding="utf-8")
    client.gets.clear()

    published.sync_current(tmp_path / "cache")

    assert len(client.gets) == 1 + len(published_artifact_paths(RUNS))


def test_sync_current_rejects_an_object_that_changed_after_publication(tmp_path):
    client = FakeS3()
    published = store(client)
    published.publish(workspace(tmp_path), RUNS)
    key = f"{PREFIX}/output/{SOURCE}/customer_feature_dataset.json"
    client.objects[key] = (b"[]", '"etag-tampered"')

    with pytest.raises(ArtifactChecksumMismatch, match="digest"):
        published.sync_current(tmp_path / "cache")


def test_sync_current_rejects_a_pointer_whose_report_belongs_to_another_snapshot(tmp_path):
    client = FakeS3()
    published = store(client)
    published.publish(workspace(tmp_path), RUNS)

    forged = json.dumps([_score_report(b"[]", run_id="other-run")]).encode("utf-8")
    client.objects[f"{PREFIX}/reports/sprint2/{SCORE}/score_dataset_result.json"] = (forged, '"e"')
    pointer_key = f"{PREFIX}/{POINTER_PATH}"
    pointer = PublishedPointer.model_validate_json(client.payload(pointer_key))
    digests = dict(pointer.artifact_digests)
    digests[f"reports/sprint2/{SCORE}/score_dataset_result.json"] = hashlib.sha256(forged).hexdigest()
    client.objects[pointer_key] = (
        PublishedPointer(
            schema_version=POINTER_SCHEMA_VERSION, runs=pointer.runs, artifact_digests=digests
        )
        .model_dump_json()
        .encode("utf-8"),
        '"e"',
    )

    with pytest.raises(ArtifactLineageMismatch):
        published.sync_current(tmp_path / "cache")


def test_sync_current_before_any_publication_says_not_published(tmp_path):
    client = FakeS3()

    with pytest.raises(PointerNotPublished):
        store(client).sync_current(tmp_path / "cache")


def test_a_missing_bucket_is_a_deployment_fault_not_an_unpublished_store(tmp_path):
    """No bucket means the runtime is pointed somewhere wrong, not that a run is pending.

    A deleted bucket, a typo in ARTIFACT_BUCKET and a wrong endpoint all arrive here, and
    none of them resolve by waiting: there is nowhere for a publisher to write. Answering
    409 would present a misconfigured deployment as one that is merely between runs.
    """
    client = FakeS3(bucket_exists=False)

    with pytest.raises(ArtifactStoreError) as raised:
        store(client).sync_current(tmp_path / "cache")

    # PointerNotPublished subclasses ArtifactNotPublished, so this rules out both.
    assert not isinstance(raised.value, ArtifactNotPublished)


def test_a_missing_object_is_a_broken_snapshot_not_an_unpublished_one(tmp_path):
    """A pointer that names a key the bucket does not hold is corrupt, not "not yet".

    The two absences look alike at the provider (both are a 404) and mean opposite things:
    no pointer is the state before the first publish, while a pointer whose objects are
    missing is a half-finished publish, an over-eager lifecycle rule or a wrong prefix.
    Reporting the second as readiness would leave it to be waited out.
    """
    client = FakeS3()
    published = store(client)
    published.publish(workspace(tmp_path), RUNS)
    del client.objects[f"{PREFIX}/output/sprint3/{RECOMMENDATION}/customer_recommendation_dataset.json"]

    with pytest.raises(ArtifactNotPublished) as raised:
        published.sync_current(tmp_path / "cache")

    assert not isinstance(raised.value, PointerNotPublished)


def test_a_legacy_pointer_without_digests_is_refused(tmp_path):
    """The old backend wrote three run IDs and no digests; that cannot be verified."""
    client = FakeS3()
    legacy = json.dumps(
        {
            "source_run_id": SOURCE,
            "score_dataset_run_id": SCORE,
            "recommendation_dataset_run_id": RECOMMENDATION,
        }
    ).encode("utf-8")
    client.objects[f"{PREFIX}/{POINTER_PATH}"] = (legacy, '"legacy"')

    with pytest.raises(ArtifactLineageMismatch, match="republish"):
        store(client).sync_current(tmp_path / "cache")


def test_a_pointer_with_an_unsupported_schema_version_is_refused(tmp_path):
    """Shape alone is not enough: the version has to be one this backend wrote."""
    client = FakeS3()
    published = store(client)
    published.publish(workspace(tmp_path), RUNS)
    pointer_key = f"{PREFIX}/{POINTER_PATH}"
    pointer = json.loads(client.payload(pointer_key))
    pointer["schema_version"] = POINTER_SCHEMA_VERSION + 1
    client.objects[pointer_key] = (json.dumps(pointer).encode("utf-8"), '"e"')

    with pytest.raises(ArtifactLineageMismatch, match="republish"):
        published.sync_current(tmp_path / "cache")


def test_a_denied_read_never_names_the_bucket(tmp_path):
    client = FakeS3()
    published = store(client)
    published.publish(workspace(tmp_path), RUNS)
    client.denied.add(f"{PREFIX}/{POINTER_PATH}")

    with pytest.raises(ArtifactAccessDenied) as raised:
        published.sync_current(tmp_path / "cache")

    assert BUCKET not in str(raised.value)
    assert PREFIX not in str(raised.value)


# --- runtime integration ------------------------------------------------------------------


class _UnavailableStore:
    def __init__(self, error):
        self._error = error

    def sync_current(self, destination):
        raise self._error


def test_hydrate_returns_the_published_runs(tmp_path):
    client = FakeS3()
    published = store(client)
    published.publish(workspace(tmp_path), RUNS)
    settings = Settings(artifact_bucket=BUCKET, artifact_cache_dir=tmp_path / "cache")

    hydrated = hydrate_published_settings(settings, store=published)

    assert hydrated.source_run_id == SOURCE
    assert hydrated.score_dataset_run_id == SCORE
    assert hydrated.recommendation_dataset_run_id == RECOMMENDATION
    assert hydrated.output_dir == tmp_path / "cache" / "output"


@pytest.mark.parametrize(
    ("label", "error", "expected_state"),
    [
        ("no pointer at all", PointerNotPublished("pointer"), REMOTE_NOT_PUBLISHED),
        ("pointer names a missing object", ArtifactNotPublished("gone"), REMOTE_UNAVAILABLE),
        ("identity may not read", ArtifactAccessDenied("denied"), REMOTE_UNAVAILABLE),
        ("digest mismatch", ArtifactChecksumMismatch("digest"), REMOTE_UNAVAILABLE),
        ("lineage mismatch", ArtifactLineageMismatch("lineage"), REMOTE_UNAVAILABLE),
        ("provider failure", ArtifactStoreError("boom"), REMOTE_UNAVAILABLE),
    ],
)
def test_resolve_reports_the_state_it_is_actually_in(tmp_path, label, error, expected_state):
    """Only a missing pointer is readiness; everything else is a fault to investigate."""
    settings = Settings(artifact_bucket=BUCKET, artifact_cache_dir=tmp_path / "cache")

    degraded, state = resolve_published_settings(settings, store=_UnavailableStore(error))

    assert state == expected_state
    assert degraded.source_run_id == ""
    assert degraded.score_dataset_run_id == ""
    assert degraded.recommendation_dataset_run_id == ""


@pytest.mark.parametrize(
    ("label", "error"),
    [
        ("access denied", ArtifactAccessDenied("denied")),
        ("digest mismatch", ArtifactChecksumMismatch("digest")),
        ("lineage mismatch", ArtifactLineageMismatch("lineage")),
        ("provider failure", ArtifactStoreError("boom")),
        ("incomplete snapshot", ArtifactNotPublished("an object the pointer names is gone")),
    ],
)
def test_a_broken_store_is_an_error_state_not_a_readiness_state(monkeypatch, tmp_path, label, error):
    """Denied IAM, tampering and corruption must not hide behind DATA_NOT_READY.

    They keep the process up -- /health is liveness -- but the data routes report a fault, so
    someone goes and looks instead of waiting for a publication that already happened.
    """
    from fastapi.testclient import TestClient

    from customer_intelligence.api.app import create_app
    from customer_intelligence.storage import published as published_module

    monkeypatch.setattr(
        published_module, "S3ArtifactStore", lambda *a, **k: _UnavailableStore(error)
    )
    settings = Settings(
        artifact_bucket=BUCKET,
        artifact_cache_dir=tmp_path / "cache",
        customer_intelligence_api_key=API_TEST_KEY,
    )
    client = TestClient(create_app(settings), raise_server_exceptions=False)

    assert client.get("/health").status_code == 200

    for path in DATA_ROUTES:
        response = client.get(path, headers=API_HEADERS)
        assert response.status_code == 500, path
        assert response.json()["error"]["code"] == "INTERNAL_ERROR", path
        rendered = json.dumps(response.json()).lower()
        for leak in ("bucket", BUCKET, PREFIX, "s3", "denied", "iam", "digest"):
            assert leak not in rendered, (path, leak)


def test_the_sprint2_customer_routes_answer_not_ready_within_their_contract(monkeypatch, tmp_path):
    """S2-ANL-02 documents 409 SCORE_NOT_READY for the customer routes, so use it.

    The list routes (`/customers`, `/segments`) publish a 200/500 status set only, so an
    unpublished snapshot still answers 500 there. Widening that is a public-contract change
    and is deliberately not done here.
    """
    from fastapi.testclient import TestClient

    from customer_intelligence.api.app import create_app
    from customer_intelligence.storage import published as published_module

    monkeypatch.setattr(
        published_module,
        "S3ArtifactStore",
        lambda *a, **k: _UnavailableStore(PointerNotPublished("no pointer in the store")),
    )
    settings = Settings(
        artifact_bucket=BUCKET,
        artifact_cache_dir=tmp_path / "cache",
        customer_intelligence_api_key=API_TEST_KEY,
    )
    client = TestClient(create_app(settings), raise_server_exceptions=False)

    for path in ("/customer/1/profile", "/customer/1/segment", "/customer/1/score"):
        response = client.get(path, headers=API_HEADERS)
        assert response.status_code == 409, path
        assert response.json()["error"]["code"] == "SCORE_NOT_READY"

    # The v1 routes answer the same readiness state under their own code. This is the
    # property the isolated smoke procedure verifies against a real empty bucket
    # (docs/ops/isolated-readiness-smoke.md); asserted here so the offline suite owns the
    # contract and the live run only has to confirm a real store behaves like the fake one.
    for path in (
        "/v1/customer/1/summary",
        "/v1/customer/1/recommendation",
        "/v1/customer/1/insight",
    ):
        response = client.get(path, headers=API_HEADERS)
        assert response.status_code == 409, path
        assert response.json()["error"]["code"] == "DATA_NOT_READY", path

    for path in ("/customers", "/segments"):
        response = client.get(path, headers=API_HEADERS)
        assert response.status_code == 500, path

    # Whatever the status, the answer never describes the infrastructure.
    for path in ("/customer/1/segment", "/customers"):
        rendered = json.dumps(client.get(path, headers=API_HEADERS).json()).lower()
        assert BUCKET not in rendered
        assert PREFIX not in rendered
        assert "s3" not in rendered


def test_a_missing_bucket_answers_500_on_all_eight_data_routes(monkeypatch, tmp_path):
    """End to end: a bucket that is not there must not read as "no snapshot yet".

    This is the misconfiguration case -- wrong bucket name, wrong endpoint, bucket deleted
    -- and it is the one most likely to be met on a first deployment, which is exactly when
    a 409 "come back later" would send someone looking in the wrong place.

    Asserted across all eight data routes rather than a sample: the three v1 routes share a
    service, but each answers a published contract of its own, so each is pinned directly.
    """
    from fastapi.testclient import TestClient

    from customer_intelligence.api.app import create_app
    from customer_intelligence.storage import published as published_module

    monkeypatch.setattr(
        published_module, "S3ArtifactStore", lambda *a, **k: store(FakeS3(bucket_exists=False))
    )
    settings = Settings(
        artifact_bucket=BUCKET,
        artifact_cache_dir=tmp_path / "cache",
        customer_intelligence_api_key=API_TEST_KEY,
    )
    client = TestClient(create_app(settings), raise_server_exceptions=False)

    assert client.get("/health").status_code == 200

    for path in DATA_ROUTES:
        response = client.get(path, headers=API_HEADERS)
        assert response.status_code == 500, path
        assert response.json()["error"]["code"] == "INTERNAL_ERROR", path
        rendered = json.dumps(response.json()).lower()
        for leak in ("bucket", BUCKET, PREFIX, "s3", "endpoint"):
            assert leak not in rendered, (path, leak)


def test_an_incomplete_snapshot_answers_500_on_all_eight_data_routes(monkeypatch, tmp_path):
    """End to end through a real store: a pointer whose object is gone is a fault.

    The stubbed variants above prove the exception maps to a status; this one proves the
    exception itself is raised, by publishing a snapshot and then deleting one object out of
    the bucket underneath it. Nothing here may answer "not published yet": the snapshot was
    published, and part of it has since gone missing.
    """
    from fastapi.testclient import TestClient

    from customer_intelligence.api.app import create_app
    from customer_intelligence.storage import published as published_module

    client_s3 = FakeS3()
    published = store(client_s3)
    published.publish(workspace(tmp_path), RUNS)
    del client_s3.objects[f"{PREFIX}/reports/sprint2/{SCORE}/score_dataset_result.json"]

    monkeypatch.setattr(published_module, "S3ArtifactStore", lambda *a, **k: published)
    settings = Settings(
        artifact_bucket=BUCKET,
        artifact_cache_dir=tmp_path / "cache",
        customer_intelligence_api_key=API_TEST_KEY,
    )
    client = TestClient(create_app(settings), raise_server_exceptions=False)

    assert client.get("/health").status_code == 200

    for path in DATA_ROUTES:
        response = client.get(path, headers=API_HEADERS)
        assert response.status_code == 500, path
        assert response.json()["error"]["code"] == "INTERNAL_ERROR", path


def test_the_dashboard_loader_does_not_crash_when_the_pointer_is_missing(monkeypatch, tmp_path):
    """Dashboard degrades through its existing not-ready path rather than raising."""
    from customer_intelligence.storage import published as published_module

    monkeypatch.setattr(
        published_module,
        "S3ArtifactStore",
        lambda *a, **k: _UnavailableStore(PointerNotPublished("no pointer in the store")),
    )
    settings = Settings(artifact_bucket=BUCKET, artifact_cache_dir=tmp_path / "cache")

    degraded = hydrate_published_settings_or_unready(settings)

    from customer_intelligence.dashboard.repository import DashboardRepository

    repository = DashboardRepository(
        output_dir=degraded.output_dir,
        report_dir=degraded.report_dir,
        score_dataset_run_id=degraded.score_dataset_run_id,
        recommendation_dataset_run_id=degraded.recommendation_dataset_run_id,
    )
    assert repository is not None


def test_sync_current_revalidates_content_not_just_the_digest(tmp_path):
    """Whoever can rewrite an object can rewrite the pointer, so the digest alone proves little."""
    client = FakeS3()
    published = store(client)
    published.publish(workspace(tmp_path), RUNS)

    tampered = json.dumps([{"customer_id": 1, "booking_count": 2, "raw_payload": {"email": SENTINELS["email"]}}]).encode("utf-8")
    key = f"{PREFIX}/output/{SOURCE}/customer_feature_dataset.json"
    client.objects[key] = (tampered, '"e"')
    pointer_key = f"{PREFIX}/{POINTER_PATH}"
    pointer = PublishedPointer.model_validate_json(client.payload(pointer_key))
    digests = dict(pointer.artifact_digests)
    digests[f"output/{SOURCE}/customer_feature_dataset.json"] = hashlib.sha256(tampered).hexdigest()
    client.objects[pointer_key] = (
        PublishedPointer(
            schema_version=POINTER_SCHEMA_VERSION, runs=pointer.runs, artifact_digests=digests
        )
        .model_dump_json()
        .encode("utf-8"),
        '"e"',
    )

    with pytest.raises(ArtifactLineageMismatch, match="publish schema"):
        published.sync_current(tmp_path / "cache")


def test_a_pointer_carrying_an_unknown_field_is_refused(tmp_path):
    """extra="forbid" on the pointer, asserted rather than assumed."""
    client = FakeS3()
    published = store(client)
    published.publish(workspace(tmp_path), RUNS)
    pointer_key = f"{PREFIX}/{POINTER_PATH}"
    pointer = json.loads(client.payload(pointer_key))
    pointer["published_by"] = "someone"
    client.objects[pointer_key] = (json.dumps(pointer).encode("utf-8"), '"e"')

    with pytest.raises(ArtifactLineageMismatch, match="republish"):
        published.sync_current(tmp_path / "cache")


# --- publishing a snapshot that already exists ------------------------------------------
#
# `publish-existing-artifacts` takes three run IDs whose artifacts are already on disk and
# does nothing else: no Team A call, no pipeline stage, no recomputed metric. These tests
# drive the production-level function the CLI calls, against the same fake client, so the
# data-protection properties proven above are re-proven on the path an operator will use.


def _publish_settings(tmp_path, **overrides):
    """Settings pointed at the workspace() layout, with no bucket unless one is asked for.

    Every field these tests depend on is pinned here. Settings reads the developer's own
    ``.env``, so leaving one unpinned would make the result depend on whatever that file
    happens to hold today -- and a test that passes or fails with someone's local
    configuration is not testing this code.
    """
    return Settings(
        output_dir=tmp_path / "data" / "output",
        report_dir=tmp_path / "data" / "reports",
        # Deliberately a path that does not exist: nothing in this command may read it.
        raw_snapshot_dir=tmp_path / "nonexistent-raw",
        **{"artifact_bucket": None, **overrides},
    )


class _ExplodingStoreFactory:
    """Stands in for S3ArtifactStore to prove a code path never constructs a client."""

    def __init__(self):
        self.calls = 0

    def __call__(self, *args, **kwargs):
        self.calls += 1
        raise AssertionError("a client was constructed on a path that must not touch AWS")


def test_publish_existing_artifacts_uploads_the_six_keys_and_the_pointer(tmp_path):
    from customer_intelligence.pipelines.production import publish_existing_artifacts

    client = FakeS3()
    workspace(tmp_path)

    result = publish_existing_artifacts(
        _publish_settings(tmp_path), RUNS, store=store(client)
    )

    expected = [f"{PREFIX}/{path}" for path in published_artifact_paths(RUNS)]
    assert client.puts == expected + [f"{PREFIX}/{POINTER_PATH}"]
    assert result["published"] is True
    assert result["artifacts"] == list(published_artifact_paths(RUNS))
    assert result["runs"]["source_run_id"] == SOURCE


def test_publish_existing_artifacts_reads_nothing_outside_output_and_reports(tmp_path):
    """RAW_SNAPSHOT_DIR is not even a real directory here, and the publish still succeeds.

    That is the claim this command makes: the raw Team A payloads are not an input, so a
    missing or misconfigured raw directory cannot change what is published.
    """
    from customer_intelligence.pipelines.production import publish_existing_artifacts

    client = FakeS3()
    workspace(tmp_path)
    settings = _publish_settings(tmp_path)
    assert not settings.raw_snapshot_dir.exists()

    publish_existing_artifacts(settings, RUNS, store=store(client))

    assert all("/raw/" not in key for key in client.puts)
    assert len(client.puts) == 7


def test_dry_run_never_constructs_a_client_and_writes_no_pointer(tmp_path, monkeypatch):
    from customer_intelligence.pipelines import production

    factory = _ExplodingStoreFactory()
    monkeypatch.setattr(production, "S3ArtifactStore", factory)
    workspace(tmp_path)

    result = production.publish_existing_artifacts(
        _publish_settings(tmp_path, artifact_bucket=BUCKET), RUNS, dry_run=True
    )

    assert factory.calls == 0
    assert result["published"] is False
    assert result["mode"] == "dry-run"
    assert result["artifacts"] == list(published_artifact_paths(RUNS))


def test_dry_run_reports_a_bad_snapshot_without_reaching_a_store(tmp_path, monkeypatch):
    """A rehearsal that passes means something only if a broken one fails."""
    from customer_intelligence.pipelines import production

    factory = _ExplodingStoreFactory()
    monkeypatch.setattr(production, "S3ArtifactStore", factory)
    root = workspace(tmp_path)
    (root / "output" / "sprint3" / RECOMMENDATION / "customer_recommendation_dataset.json").unlink()

    with pytest.raises(ArtifactNotPublished):
        production.publish_existing_artifacts(
            _publish_settings(tmp_path, artifact_bucket=BUCKET), RUNS, dry_run=True
        )

    assert factory.calls == 0


def test_dry_run_does_not_require_a_bucket(tmp_path, monkeypatch):
    """Validation is local, so it has to work before a bucket exists to publish into."""
    from customer_intelligence.pipelines import production

    factory = _ExplodingStoreFactory()
    monkeypatch.setattr(production, "S3ArtifactStore", factory)
    workspace(tmp_path)
    settings = _publish_settings(tmp_path)
    assert not settings.artifact_bucket

    result = production.publish_existing_artifacts(settings, RUNS, dry_run=True)

    assert result["published"] is False
    assert factory.calls == 0


def test_a_real_publish_without_a_bucket_stops_before_any_cloud_work(tmp_path, monkeypatch):
    from customer_intelligence.pipelines import production

    factory = _ExplodingStoreFactory()
    monkeypatch.setattr(production, "S3ArtifactStore", factory)
    workspace(tmp_path)

    with pytest.raises(ValueError, match="ARTIFACT_BUCKET"):
        production.publish_existing_artifacts(_publish_settings(tmp_path), RUNS)

    assert factory.calls == 0


def _break_missing_artifact(root):
    (root / "output" / SOURCE / "customer_feature_dataset.json").unlink()


def _break_score_report_checksum(root):
    _write(
        root / "reports" / "sprint2" / SCORE / "score_dataset_result.json",
        [_score_report(b"different bytes entirely")],
    )


def _break_recommendation_report_lineage(root):
    dataset = (
        root / "output" / "sprint3" / RECOMMENDATION / "customer_recommendation_dataset.json"
    ).read_bytes()
    _write(
        root / "reports" / "sprint3" / RECOMMENDATION / "recommendation_dataset_result.json",
        [_recommendation_report(dataset, source_run_id="some-other-source-run")],
    )


def _break_dataset_with_an_unapproved_field(root):
    _write(
        root / "output" / SOURCE / "customer_feature_dataset.json",
        [{"customer_id": 1, "booking_count": 2, "contact_email": SENTINELS["email"]}],
    )


@pytest.mark.parametrize(
    ("label", "break_it"),
    [
        ("a whitelisted artifact is missing", _break_missing_artifact),
        ("a report disagrees with its dataset checksum", _break_score_report_checksum),
        ("a report claims a different source run", _break_recommendation_report_lineage),
        ("a dataset grew a field nobody approved", _break_dataset_with_an_unapproved_field),
    ],
)
def test_a_rejected_snapshot_uploads_nothing_at_all(tmp_path, label, break_it):
    """Every gate runs before the first request, so a failure leaves the bucket untouched."""
    from customer_intelligence.pipelines.production import publish_existing_artifacts

    client = FakeS3()
    root = workspace(tmp_path)
    break_it(root)

    with pytest.raises(ArtifactStoreError):
        publish_existing_artifacts(_publish_settings(tmp_path), RUNS, store=store(client))

    assert client.puts == []
    assert client.objects == {}


def test_publishing_the_same_run_twice_is_a_safe_retry(tmp_path):
    """An interrupted publish gets re-run by hand; identical bytes must not be an error."""
    from customer_intelligence.pipelines.production import publish_existing_artifacts

    client = FakeS3()
    workspace(tmp_path)
    settings = _publish_settings(tmp_path)

    publish_existing_artifacts(settings, RUNS, store=store(client))
    first = {key: value[0] for key, value in client.objects.items()}

    publish_existing_artifacts(settings, RUNS, store=store(client))

    assert {key: value[0] for key, value in client.objects.items()} == first


def test_republishing_a_run_id_with_different_bytes_is_refused(tmp_path):
    """Run IDs are immutable: two different snapshots may not claim the same one."""
    from customer_intelligence.pipelines.production import publish_existing_artifacts

    client = FakeS3()
    workspace(tmp_path)
    settings = _publish_settings(tmp_path)
    publish_existing_artifacts(settings, RUNS, store=store(client))
    pointer_before = client.objects[f"{PREFIX}/{POINTER_PATH}"]

    # Same run IDs, different content: what re-running against edited data would produce.
    workspace(tmp_path, features=[{"customer_id": 1, "booking_count": 99}])

    with pytest.raises(ArtifactConflict):
        publish_existing_artifacts(settings, RUNS, store=store(client))

    assert client.objects[f"{PREFIX}/{POINTER_PATH}"] == pointer_before


def test_nothing_forbidden_reaches_the_store_through_this_command(tmp_path):
    """The workspace holds raw payloads, a DQ report and a .env; none may be uploaded."""
    from customer_intelligence.pipelines.production import publish_existing_artifacts

    client = FakeS3()
    root = workspace(tmp_path)
    # A real result report carries quarantined rows, which name customers and their reasons.
    score_bytes = (root / "output" / "sprint2" / SCORE / "customer_score_dataset.json").read_bytes()
    _write(
        root / "reports" / "sprint2" / SCORE / "score_dataset_result.json",
        [
            _score_report(
                score_bytes,
                quarantined=[{"customer_id": 42, "reasons": [SENTINELS["email"]]}],
            )
        ],
    )

    publish_existing_artifacts(_publish_settings(tmp_path), RUNS, store=store(client))

    uploaded = b"".join(payload for payload, _ in client.objects.values()).decode("utf-8")
    for forbidden in (
        SENTINELS["email"],
        SENTINELS["api_key"],
        "quarantined",
        "raw_value",
        "phone",
        "birthday",
        "TEAM_A_API_KEY",
    ):
        assert forbidden not in uploaded, forbidden
    assert all(
        "/raw/" not in key and "data_quality_report" not in key and ".env" not in key
        for key in client.objects
    )


@pytest.mark.parametrize(
    ("label", "output_name", "report_name", "same_parent"),
    [
        ("output dir is not named output", "out", "reports", True),
        ("report dir is not named reports", "output", "results", True),
        ("the two dirs are not siblings", "output", "reports", False),
    ],
)
def test_a_misconfigured_workspace_layout_fails_with_one_clear_error(
    tmp_path, label, output_name, report_name, same_parent
):
    """One error naming the setting, rather than six errors naming the run IDs."""
    from customer_intelligence.pipelines.production import local_artifact_root

    report_parent = tmp_path / "data" if same_parent else tmp_path / "elsewhere"
    settings = Settings(
        output_dir=tmp_path / "data" / output_name,
        report_dir=report_parent / report_name,
    )

    with pytest.raises(ValueError, match="OUTPUT_DIR"):
        local_artifact_root(settings)


# --- a missing or unusable provider library is a degrade, not a crash -------------------


def _without_boto3(monkeypatch):
    """Make `import boto3` fail the way an environment without it would.

    A module mapped to None in sys.modules raises ImportError on import, so this holds
    whether or not boto3 is installed where the suite happens to run.
    """
    monkeypatch.setitem(sys.modules, "boto3", None)


def test_a_missing_provider_library_is_an_artifact_store_error(monkeypatch):
    """The constructor's contract is: succeed, or raise ArtifactStoreError. Nothing else.

    resolve_published_settings() keeps the process up by catching exactly that type, so an
    ImportError escaping from here would crash create_app() at import instead of degrading.
    """
    _without_boto3(monkeypatch)

    with pytest.raises(ArtifactStoreError) as raised:
        S3ArtifactStore(BUCKET, PREFIX)

    message = str(raised.value)
    for leak in (BUCKET, PREFIX, "boto", "s3://"):
        assert leak not in message, leak


def test_a_blank_configured_endpoint_reaches_the_client_as_no_endpoint(monkeypatch):
    """The native-S3 path: `ARTIFACT_ENDPOINT_URL=` must build a normal AWS client.

    Settings normalises blank to None; this checks the value that actually arrives at the
    provider, because an empty string reaching it here is not a configuration nicety -- the
    client cannot be built from it, and the runtime turns that into a store fault on every
    data route. A deployment whose env file merely lists the variable would answer 500 where
    it should answer 409.
    """
    captured = {}

    class _RecordingBoto3:
        @staticmethod
        def client(service, **kwargs):
            captured.update(service=service, **kwargs)
            return object()

    monkeypatch.setitem(sys.modules, "boto3", _RecordingBoto3())
    settings = Settings(artifact_bucket=BUCKET, artifact_endpoint_url="", _env_file=None)

    S3ArtifactStore(
        settings.artifact_bucket, PREFIX, endpoint_url=settings.artifact_endpoint_url
    )

    assert captured["service"] == "s3"
    assert captured["endpoint_url"] is None


def test_a_provider_that_refuses_to_build_a_client_is_also_an_artifact_store_error(monkeypatch):
    """No region, an unknown profile, half a credential: config faults, not crashes."""

    class _RefusingBoto3:
        @staticmethod
        def client(*args, **kwargs):
            raise RuntimeError("NoRegionError: you must specify a region")

    monkeypatch.setitem(sys.modules, "boto3", _RefusingBoto3())

    with pytest.raises(ArtifactStoreError) as raised:
        S3ArtifactStore(BUCKET, PREFIX)

    assert "region" not in str(raised.value).lower()


def test_the_api_still_starts_when_the_provider_library_is_missing(monkeypatch, tmp_path):
    """ARTIFACT_BUCKET set and no provider library: /health lives, data routes report a fault.

    This is the misconfigured-deployment case that used to be fatal -- create_app() builds a
    store at import, so an ImportError there took the whole application down before it could
    answer anything. Liveness must not depend on a client library being installed.
    """
    from fastapi.testclient import TestClient

    from customer_intelligence.api.app import create_app

    _without_boto3(monkeypatch)
    settings = Settings(
        artifact_bucket=BUCKET,
        artifact_cache_dir=tmp_path / "cache",
        customer_intelligence_api_key=API_TEST_KEY,
    )

    client = TestClient(create_app(settings), raise_server_exceptions=False)

    assert client.get("/health").status_code == 200

    for path in DATA_ROUTES:
        response = client.get(path, headers=API_HEADERS)
        assert response.status_code == 500, path
        assert response.json()["error"]["code"] == "INTERNAL_ERROR", path
        rendered = json.dumps(response.json()).lower()
        for leak in ("bucket", BUCKET, PREFIX, "s3", "boto", "credential", "endpoint"):
            assert leak not in rendered, (path, leak)


# --- provider wording must not survive into a traceback ---------------------------------
#
# The API catches these errors, so a response never shows them. A publisher run does not:
# `publish-existing-artifacts` lets an ArtifactStoreError propagate, and Python then prints
# the whole chain. With `raise ... from exc` the provider's own message rides along in that
# chain -- and provider messages carry endpoint URLs and profile names. These tests put a
# sentinel in the provider failure and assert it cannot be found in the rendered traceback.

PROVIDER_SENTINEL = "https://artifacts.internal-endpoint.invalid profile=prod-publisher"


class _LeakyS3(FakeS3):
    """A client whose failures carry infrastructure wording, on one chosen call."""

    def __init__(self, failing_call: str):
        super().__init__()
        self._failing_call = failing_call

    def get_object(self, **kwargs):
        if self._failing_call == "get_object":
            raise RuntimeError(PROVIDER_SENTINEL)
        return super().get_object(**kwargs)

    def put_object(self, **kwargs):
        if self._failing_call == "put_object":
            raise RuntimeError(PROVIDER_SENTINEL)
        return super().put_object(**kwargs)

    def head_object(self, **kwargs):
        if self._failing_call == "head_object":
            raise RuntimeError(PROVIDER_SENTINEL)
        return super().head_object(**kwargs)


def _rendered_traceback(excinfo) -> str:
    error = excinfo.value
    return "".join(
        traceback.format_exception(type(error), error, error.__traceback__)
    )


def _construct_with_a_leaky_provider(tmp_path, monkeypatch):
    class _LeakyBoto3:
        @staticmethod
        def client(*args, **kwargs):
            raise RuntimeError(PROVIDER_SENTINEL)

    monkeypatch.setitem(sys.modules, "boto3", _LeakyBoto3())
    S3ArtifactStore(BUCKET, PREFIX)


def _read_with_a_leaky_provider(tmp_path, monkeypatch):
    store(_LeakyS3("get_object")).sync_current(tmp_path / "cache")


def _publish_with_a_leaky_provider(tmp_path, monkeypatch):
    store(_LeakyS3("put_object")).publish(workspace(tmp_path), RUNS)


def _swap_the_pointer_with_a_leaky_provider(tmp_path, monkeypatch):
    store(_LeakyS3("head_object")).publish(workspace(tmp_path), RUNS)


@pytest.mark.parametrize(
    ("label", "action"),
    [
        ("building the client", _construct_with_a_leaky_provider),
        ("reading an object", _read_with_a_leaky_provider),
        ("writing an object", _publish_with_a_leaky_provider),
        ("reading the pointer etag", _swap_the_pointer_with_a_leaky_provider),
    ],
)
def test_provider_wording_never_reaches_a_printed_traceback(tmp_path, monkeypatch, label, action):
    with pytest.raises(ArtifactStoreError) as raised:
        action(tmp_path, monkeypatch)

    rendered = _rendered_traceback(raised)
    assert PROVIDER_SENTINEL not in rendered, label
    assert "internal-endpoint" not in rendered, label
    assert "prod-publisher" not in rendered, label
    # No cause chain at all: these are the two headings Python prints when one exists.
    assert "direct cause of the following exception" not in rendered, label
    assert "During handling of the above exception" not in rendered, label


def test_a_local_parse_failure_keeps_its_cause(tmp_path):
    """The opposite case, so the rule above is not applied where it costs debuggability.

    A malformed local artifact is our own file, not someone's infrastructure, and the cause
    says which line of JSON is wrong. That is worth keeping.
    """
    client = FakeS3()
    root = workspace(tmp_path)
    (root / "output" / SOURCE / "customer_feature_dataset.json").write_bytes(b"{not json")

    with pytest.raises(ArtifactRejected) as raised:
        store(client).publish(root, RUNS)

    assert raised.value.__cause__ is not None
    assert isinstance(raised.value.__cause__, ValueError)


# --- serving from the pointer, with nothing configured locally --------------------------
#
# The deployed API and Dashboard have no pipeline workspace: their container never runs a
# pipeline stage, and the three run IDs are not in their environment. Everything they serve
# has to come from the pointer. The failure cases above prove they degrade; these prove the
# healthy path actually reads S3 and nothing else.


def _serving_settings(tmp_path, **overrides):
    """What a deployed container's environment looks like: a bucket, a cache, no workspace.

    OUTPUT_DIR and REPORT_DIR point at a directory that does not exist, standing in for the
    pipeline workspace a serving container does not have: if anything reached for a local
    artifact instead of the cache, these tests would fail rather than quietly pass on a
    machine whose data/output happens to be populated.

    The three run IDs are deliberately set to values that appear nowhere in the published
    snapshot. Configuring them is not how a container is meant to be set up, but the point
    is what happens if someone does it anyway: the pointer must win, because it is the only
    source that can name three runs known to belong together.
    """
    return Settings(
        artifact_bucket=BUCKET,
        artifact_cache_dir=tmp_path / "container-cache",
        output_dir=tmp_path / "no-local-workspace" / "output",
        report_dir=tmp_path / "no-local-workspace" / "reports",
        source_run_id="stale-source-run",
        score_dataset_run_id="stale-score-run",
        recommendation_dataset_run_id="stale-recommendation-run",
        customer_intelligence_api_key=API_TEST_KEY,
        **overrides,
    )


def _publish_serving_snapshot(monkeypatch, publishable_snapshot_dirs, sids):
    """Publish the shared three-sprint snapshot, and point the runtime at that same store.

    The snapshot comes from tests/conftest.py, which is also what the API tests serve from:
    one description of a valid snapshot, so a change to what "valid" means cannot pass here
    while breaking there.
    """
    output_dir, _ = publishable_snapshot_dirs
    runs = PublishedRuns(
        source_run_id=sids.source_run_id,
        score_dataset_run_id=sids.final_run_id,
        recommendation_dataset_run_id=sids.recommendation_run_id,
    )
    published = store(FakeS3())
    published.publish(output_dir.parent, runs)
    monkeypatch.setattr(published_module, "S3ArtifactStore", lambda *a, **k: published)
    return published, runs


def test_the_pointer_outranks_any_run_id_left_in_the_environment(
    monkeypatch, tmp_path, publishable_snapshot_dirs, sids
):
    """Configured run IDs lose to the pointer; a stale one cannot pin the runtime to old data.

    This is the direction that matters. Three run IDs configured by hand can name runs that
    never belonged to one snapshot, and a leftover value from a previous deployment would
    otherwise keep serving data the store has moved past. Leaving the variables empty is a
    convention that avoids the confusion; it is not what makes the pointer authoritative.
    """
    from fastapi.testclient import TestClient

    from customer_intelligence.api.app import create_app

    _, runs = _publish_serving_snapshot(monkeypatch, publishable_snapshot_dirs, sids)
    settings = _serving_settings(tmp_path)
    assert settings.source_run_id == "stale-source-run"

    app = create_app(settings)

    assert app.state.remote_state == REMOTE_READY
    serving = app.state.serving_settings
    assert (
        serving.source_run_id,
        serving.score_dataset_run_id,
        serving.recommendation_dataset_run_id,
    ) == (sids.source_run_id, sids.final_run_id, sids.recommendation_run_id)

    # The repositories read the verified cache, not the configured local directories.
    cache = tmp_path / "container-cache"
    assert serving.output_dir == cache / "output"
    assert serving.report_dir == cache / "reports"
    for relative_path in published_artifact_paths(runs):
        assert (cache / relative_path).is_file(), relative_path
    assert not (tmp_path / "no-local-workspace").exists()

    client = TestClient(app, raise_server_exceptions=False)
    assert client.get("/health").status_code == 200


def test_the_api_answers_200_from_a_snapshot_it_downloaded_through_the_pointer(
    monkeypatch, tmp_path, publishable_snapshot_dirs, sids
):
    """One Sprint 2 route and one v1 route serve real data, from S3 and nothing else.

    Uses the shared snapshot the API tests already build rather than a second synthetic one,
    so there is one description of what a valid snapshot looks like. Asserting only that the
    routes avoid a readiness status would pass with every route returning 500, which is why
    this checks the payload and its lineage instead.
    """
    from fastapi.testclient import TestClient

    from customer_intelligence.api.app import create_app

    _publish_serving_snapshot(monkeypatch, publishable_snapshot_dirs, sids)

    client = TestClient(
        create_app(_serving_settings(tmp_path)), raise_server_exceptions=False
    )

    sprint2 = client.get(f"/customer/{sids.scored}/score", headers=API_HEADERS)
    assert sprint2.status_code == 200, sprint2.text
    assert sprint2.json()["error"] is None
    assert sprint2.json()["data"]["customer_id"] == sids.scored
    # The metadata has to describe the snapshot the pointer named, not the configured one.
    assert sprint2.json()["meta"]["run_id"] == sids.final_run_id
    assert sprint2.json()["meta"]["as_of_date"] == sids.as_of_date

    v1 = client.get(f"/v1/customer/{sids.scored}/summary", headers=API_HEADERS)
    assert v1.status_code == 200, v1.text
    assert v1.json()["error"] is None
    assert v1.json()["data"]["customer_id"] == sids.scored
    assert v1.json()["meta"]["request_id"]
    assert v1.json()["meta"]["as_of_date"] == sids.as_of_date

    # Nothing was read from the configured local directories.
    assert not (tmp_path / "no-local-workspace").exists()


def test_the_dashboard_loads_the_snapshot_named_by_the_pointer(
    monkeypatch, tmp_path, publishable_snapshot_dirs, sids
):
    """Same pointer, same six objects, through the Dashboard's own loader."""
    from customer_intelligence.dashboard import app as dashboard_app

    _publish_serving_snapshot(monkeypatch, publishable_snapshot_dirs, sids)
    settings = _serving_settings(tmp_path)
    monkeypatch.setattr(dashboard_app, "Settings", lambda: settings)

    snapshot = dashboard_app.load_snapshot()

    assert snapshot.score_run_id == sids.final_run_id
    assert snapshot.source_run_id == sids.source_run_id
    assert not (tmp_path / "no-local-workspace").exists()


def test_the_dashboard_does_not_keep_serving_a_snapshot_the_store_lost(
    monkeypatch, tmp_path, publishable_snapshot_dirs, sids
):
    """A store that breaks after a good load must not leave the previous run on screen.

    The cache still holds the previous snapshot on disk, so this is a real risk rather than
    a theoretical one. What stops it is that a failed resolve clears the run IDs, leaving
    the repository with nothing to open: load_snapshot() then raises ScoreNotReady, which
    the page catches and renders as a not-ready state, instead of returning data the store
    can no longer vouch for.
    """
    from customer_intelligence.api.repository import ScoreNotReady
    from customer_intelligence.dashboard import app as dashboard_app

    published, _ = _publish_serving_snapshot(monkeypatch, publishable_snapshot_dirs, sids)
    settings = _serving_settings(tmp_path)
    monkeypatch.setattr(dashboard_app, "Settings", lambda: settings)

    good = dashboard_app.load_snapshot()
    assert good.score_run_id == sids.final_run_id
    cached = (
        tmp_path / "container-cache" / "output" / "sprint2" / sids.final_run_id
        / "customer_score_dataset.json"
    )
    assert cached.is_file()

    # The bucket goes away underneath a running container.
    published._client.bucket_exists = False

    with pytest.raises(ScoreNotReady):
        dashboard_app.load_snapshot()

    # The stale bytes are still on disk; nothing points at them any more, which is the point.
    assert cached.is_file()
