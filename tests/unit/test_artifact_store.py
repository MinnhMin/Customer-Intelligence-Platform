"""The S3 artifact store, exercised entirely against a fake client.

No AWS: no credentials, no bucket, no network, no upload. The fake below is the whole
service, and most tests assert on what the store *asked* it to do -- which is the point,
because the property under test is that a forbidden file never becomes a request at all.
"""

import hashlib
import io
import json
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
from customer_intelligence.storage.published import (
    REMOTE_NOT_PUBLISHED,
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
