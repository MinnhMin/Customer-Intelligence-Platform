import io
import json
from pathlib import Path

from customer_intelligence.storage.artifact_store import PublishedRuns, S3ArtifactStore
from customer_intelligence.storage.published import hydrate_published_settings
from customer_intelligence.config import Settings


class FakeS3:
    def __init__(self):
        self.objects: dict[str, bytes] = {}
        self.calls: list[str] = []
        self.reads: list[str] = []

    def upload_file(self, filename: str, bucket: str, key: str) -> None:
        self.calls.append(key)
        self.objects[key] = Path(filename).read_bytes()

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, ContentType: str) -> None:
        self.calls.append(Key)
        self.objects[Key] = Body

    def get_object(self, *, Bucket: str, Key: str) -> dict:
        self.reads.append(Key)
        return {"Body": io.BytesIO(self.objects[Key])}


def test_publish_writes_current_pointer_after_uploading_artifacts(tmp_path):
    root = tmp_path / "workspace"
    artifact = root / "output" / "source-1" / "customer_dataset.json"
    artifact.parent.mkdir(parents=True)
    artifact.write_text("[]", encoding="utf-8")
    client = FakeS3()

    S3ArtifactStore("bucket", "production", client).publish(
        root,
        PublishedRuns(
            source_run_id="source-1",
            score_dataset_run_id="score-1",
            recommendation_dataset_run_id="recommendation-1",
        ),
    )

    assert client.calls == [
        "production/output/source-1/customer_dataset.json",
        "production/published/current.json",
    ]
    assert json.loads(client.objects[client.calls[-1]]) == {
        "source_run_id": "source-1",
        "score_dataset_run_id": "score-1",
        "recommendation_dataset_run_id": "recommendation-1",
    }


def test_sync_current_downloads_the_published_api_artifacts(tmp_path):
    client = FakeS3()
    runs = PublishedRuns(
        source_run_id="source-1",
        score_dataset_run_id="score-1",
        recommendation_dataset_run_id="recommendation-1",
    )
    store = S3ArtifactStore("bucket", "production", client)
    client.objects["production/published/current.json"] = json.dumps(runs.model_dump()).encode()
    for path in store.published_paths(runs):
        client.objects[f"production/{path}"] = b"[]"

    synced = store.sync_current(tmp_path / "cache")

    assert synced == runs
    assert (tmp_path / "cache" / "output" / "source-1" / "customer_dataset.json").is_file()
    assert (tmp_path / "cache" / "reports" / "sprint3" / "recommendation-1" / "recommendation_dataset_result.json").is_file()


def test_hydrate_published_settings_uses_current_pointer_and_cache(tmp_path):
    runs = PublishedRuns(
        source_run_id="source-1",
        score_dataset_run_id="score-1",
        recommendation_dataset_run_id="recommendation-1",
    )

    class Store:
        def sync_current(self, destination):
            assert destination == tmp_path / "cache"
            return runs

    hydrated = hydrate_published_settings(
        Settings(artifact_bucket="bucket", artifact_cache_dir=tmp_path / "cache"),
        store=Store(),
    )

    assert hydrated.output_dir == tmp_path / "cache" / "output"
    assert hydrated.report_dir == tmp_path / "cache" / "reports"
    assert hydrated.recommendation_dataset_run_id == "recommendation-1"


def test_sync_current_skips_artifact_download_when_pointer_is_unchanged(tmp_path):
    client = FakeS3()
    runs = PublishedRuns(
        source_run_id="source-1",
        score_dataset_run_id="score-1",
        recommendation_dataset_run_id="recommendation-1",
    )
    store = S3ArtifactStore("bucket", "production", client)
    client.objects["production/published/current.json"] = json.dumps(runs.model_dump()).encode()
    for path in store.published_paths(runs):
        client.objects[f"production/{path}"] = b"[]"

    store.sync_current(tmp_path / "cache")
    client.reads.clear()
    store.sync_current(tmp_path / "cache")

    assert client.reads == ["production/published/current.json"]
