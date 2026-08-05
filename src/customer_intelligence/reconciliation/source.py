"""Disk-backed SourceProbe for reconciliation (runtime, Streamlit/FastAPI-free).

Reads the Sprint 1 source snapshot (Customer Profile + Feature Dataset) of a
``source_run_id`` from disk and derives feature availability from the same pre-validation
gate the API uses, so reconciliation's expected profile/feature values come straight from
the source artifacts. Structurally satisfies ``reconciliation.report.SourceProbe``.
"""

from __future__ import annotations

import json
from pathlib import Path

from customer_intelligence.quality.prevalidation import run_prevalidation

_AVAILABILITY_RUN_ID = "reconciliation-source-availability"


class FileSourceProbe:
    def __init__(self, output_dir: Path, source_run_id: str):
        source_dir = Path(output_dir) / source_run_id
        profile_rows = json.loads(
            (source_dir / "customer_dataset.json").read_text(encoding="utf-8")
        )
        feature_rows = json.loads(
            (source_dir / "customer_feature_dataset.json").read_text(encoding="utf-8")
        )
        self._profiles = {row["customer_id"]: row for row in profile_rows}
        self._features = {row["customer_id"]: row for row in feature_rows}
        prevalidation = run_prevalidation(feature_rows, run_id=_AVAILABILITY_RUN_ID)
        self._eligible = set(prevalidation.eligible_customer_ids)

    def profile_row(self, customer_id: int) -> dict | None:
        return self._profiles.get(customer_id)

    def feature_row(self, customer_id: int) -> dict | None:
        return self._features.get(customer_id)

    def feature_available(self, customer_id: int) -> bool:
        return customer_id in self._eligible
