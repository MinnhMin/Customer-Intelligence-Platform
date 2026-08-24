"""S3-compatible storage for immutable pipeline artifacts and the live-run pointer."""

import json
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator


class ArtifactStoreError(RuntimeError):
    """Raised when the published artifact pointer cannot be read safely."""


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


class S3ArtifactStore:
    """Store pipeline artifacts in an S3-compatible bucket.

    The current pointer is deliberately written after every local file uploads, so a
    reader can only discover a complete, immutable run.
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
            import boto3

            client = boto3.client("s3", endpoint_url=endpoint_url)
        self._client = client

    def _key(self, path: str) -> str:
        return "/".join(part for part in (self._prefix, path) if part)

    @staticmethod
    def published_paths(runs: PublishedRuns) -> tuple[str, ...]:
        """The minimal artifact set needed by the API and Dashboard repositories."""
        return (
            f"output/{runs.source_run_id}/customer_dataset.json",
            f"output/{runs.source_run_id}/customer_feature_dataset.json",
            f"output/sprint2/{runs.score_dataset_run_id}/customer_score_dataset.json",
            f"output/sprint3/{runs.recommendation_dataset_run_id}/customer_recommendation_dataset.json",
            f"reports/sprint2/{runs.score_dataset_run_id}/score_dataset_result.json",
            f"reports/sprint3/{runs.recommendation_dataset_run_id}/recommendation_dataset_result.json",
        )

    def publish(self, local_root: Path, runs: PublishedRuns) -> None:
        local_root = Path(local_root)
        for path in sorted(local_root.rglob("*")):
            if path.is_file():
                self._client.upload_file(str(path), self._bucket, self._key(path.relative_to(local_root).as_posix()))

        pointer = json.dumps(runs.model_dump(), sort_keys=True, separators=(",", ":")).encode("utf-8")
        self._client.put_object(
            Bucket=self._bucket,
            Key=self._key("published/current.json"),
            Body=pointer,
            ContentType="application/json",
        )

    def sync_current(self, destination: Path) -> PublishedRuns:
        try:
            response = self._client.get_object(Bucket=self._bucket, Key=self._key("published/current.json"))
            pointer = response["Body"].read()
            runs = PublishedRuns.model_validate_json(pointer)
        except (KeyError, OSError, ValueError, TypeError) as exc:
            raise ArtifactStoreError("Published artifact pointer is unavailable or invalid.") from exc

        destination = Path(destination)
        local_pointer = destination / "published" / "current.json"
        if local_pointer.is_file() and local_pointer.read_bytes() == pointer:
            return runs
        for relative_path in self.published_paths(runs):
            target = destination / relative_path
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                response = self._client.get_object(Bucket=self._bucket, Key=self._key(relative_path))
                target.write_bytes(response["Body"].read())
            except (KeyError, OSError, TypeError) as exc:
                raise ArtifactStoreError(f"Published artifact '{relative_path}' is unavailable.") from exc
        local_pointer.parent.mkdir(parents=True, exist_ok=True)
        local_pointer.write_bytes(pointer)
        return runs
