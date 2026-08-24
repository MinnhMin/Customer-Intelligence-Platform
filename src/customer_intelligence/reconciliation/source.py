"""Disk-backed SourceProbe for reconciliation (runtime, Streamlit/FastAPI-free).

Reads the Sprint 1 source snapshot (Customer Profile + Feature Dataset) of a
``source_run_id`` from disk and derives feature availability from the same pre-validation
gate the API uses, so reconciliation's expected profile/feature values come straight from
the source artifacts. Structurally satisfies ``reconciliation.report.SourceProbe``.
"""

from __future__ import annotations

import json
from pathlib import Path

from customer_intelligence.api.repository import _index_by_customer_id, _read_json_list
from customer_intelligence.quality.prevalidation import run_prevalidation

_AVAILABILITY_RUN_ID = "reconciliation-source-availability"


class FileSourceProbe:
    def __init__(self, output_dir: Path, source_run_id: str):
        source_dir = Path(output_dir) / source_run_id
        profile_rows = _read_json_list(source_dir / "customer_dataset.json")
        feature_rows = _read_json_list(
            source_dir / "customer_feature_dataset.json"
        )
        self._profiles = _index_by_customer_id(profile_rows, dataset_name="Customer Profile")
        self._features = _index_by_customer_id(
            feature_rows, dataset_name="Customer Feature Dataset"
        )
        prevalidation = run_prevalidation(feature_rows, run_id=_AVAILABILITY_RUN_ID)
        if prevalidation.batch_rejected:
            raise ValueError(
                prevalidation.batch_rejection_reason
                or "Feature Dataset failed pre-validation."
            )
        self._eligible = set(prevalidation.eligible_customer_ids)

    def profile_row(self, customer_id: int) -> dict | None:
        return self._profiles.get(customer_id)

    def feature_row(self, customer_id: int) -> dict | None:
        return self._features.get(customer_id)

    def feature_available(self, customer_id: int) -> bool:
        return customer_id in self._eligible
