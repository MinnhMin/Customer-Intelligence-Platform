"""S3-ANL-04: the dashboard's Sprint 3 layer against real published artifacts.

Built on the deterministic reconciliation fixture (100 customers covering all six
segments) plus a real Sprint 3 run, so matched rules, Churn Risk and SYSTEM_FALLBACK are
all exercised by data the pipeline actually produced rather than by hand-written rows.
"""

import json
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from streamlit.testing.v1 import AppTest
from streamlit.proto import SelectWidgetFilterMode_pb2

from customer_intelligence.api.app import create_app
from customer_intelligence.dashboard.aggregations import (
    build_aggregations,
    customer_detail,
)
from customer_intelligence.dashboard.presentation import (
    EVIDENCE_TABLE_COLUMNS,
    OFFER_CODE_SCOPE_NOTE,
    customer_overview_rows,
    customer_rule_rows,
    fallback_evidence_rows,
    format_usd,
    is_fallback,
    rule_evidence_rows,
    ruleset_provenance_rows,
)
from customer_intelligence.dashboard.repository import (
    RECOMMENDATION_CORRUPT,
    RECOMMENDATION_NOT_READY,
    RECOMMENDATION_READY,
    DashboardRepository,
    ScoreCorrupt,
)
from customer_intelligence.pipelines.sprint3 import run_sprint3_recommendations
from customer_intelligence.reconciliation import runner_v1
from customer_intelligence.reconciliation.fixture import (
    EXPECTED_COUNTS,
    EXPECTED_DISTRIBUTION,
    FIXTURE_MANIFEST_VERSION,
    FIXTURE_MARKER,
    MANIFEST_FILENAME,
    build_reconciliation_fixture,
)
from customer_intelligence.reconciliation.v1 import (
    V1ApiResult,
    reconcile_v1,
    write_v1_reconciliation_report,
)

# Dashboard Sprint 3 layer over real artifacts, with checksum and torn-read guards.
pytestmark = [pytest.mark.core_dq, pytest.mark.integration_api]

ROOT = Path(__file__).resolve().parents[2]
RULES_PATH = ROOT / "docs" / "sprint3" / "vuong020304" / "recommendation_rules_v1.yaml"
APP_PATH = ROOT / "src" / "customer_intelligence" / "dashboard" / "app.py"


@pytest.fixture(autouse=True)
def inbound_api_key(monkeypatch):
    monkeypatch.setenv("CUSTOMER_INTELLIGENCE_API_KEY", "test-api-key")


class _V1TestClientProbe:
    """Runtime probe hitting the real v1 route through FastAPI's TestClient (no network)."""

    def __init__(self, client: TestClient):
        self._client = client

    def recommendation(self, customer_id: int) -> V1ApiResult:
        response = self._client.get(f"/v1/customer/{customer_id}/recommendation")
        body = response.json()
        return V1ApiResult(response.status_code, body.get("data"), body.get("meta") or {})


@pytest.fixture(scope="module")
def workspace(tmp_path_factory):
    """Sprint 1 -> Sprint 2 fixture, then a real Sprint 3 recommendation run on top."""
    fixture = build_reconciliation_fixture(tmp_path_factory.mktemp("s3dash"))
    recommendation = run_sprint3_recommendations(
        fixture.source_run_id,
        fixture.final_run_id,
        RULES_PATH,
        fixture.output_dir,
        fixture.report_dir,
    )
    return {
        "fixture": fixture,
        "output_dir": fixture.output_dir,
        "report_dir": fixture.report_dir,
        "source_run_id": fixture.source_run_id,
        "score_run_id": fixture.final_run_id,
        "recommendation_run_id": recommendation["run_id"],
    }


def _repository(workspace, *, recommendation_run_id: str | None = "__default__"):
    run_id = (
        workspace["recommendation_run_id"]
        if recommendation_run_id == "__default__"
        else recommendation_run_id
    )
    return DashboardRepository(
        workspace["output_dir"], workspace["report_dir"], workspace["score_run_id"], run_id
    )


def _settings(workspace):
    settings = workspace["fixture"].settings()
    return settings.model_copy(
        update={
            "recommendation_dataset_run_id": workspace["recommendation_run_id"],
            "customer_intelligence_api_key": SecretStr("test-api-key"),
        }
    )


def _app_test(workspace, monkeypatch) -> AppTest:
    """Run the Streamlit entry point against this test's published artifacts only."""
    monkeypatch.setenv("OUTPUT_DIR", str(workspace["output_dir"]))
    monkeypatch.setenv("REPORT_DIR", str(workspace["report_dir"]))
    monkeypatch.setenv("SOURCE_RUN_ID", workspace["source_run_id"])
    monkeypatch.setenv("SCORE_DATASET_RUN_ID", workspace["score_run_id"])
    monkeypatch.setenv("RECOMMENDATION_DATASET_RUN_ID", workspace["recommendation_run_id"])
    app = AppTest.from_file(str(APP_PATH))
    app.run(timeout=30)
    assert not app.exception
    return app


# --- READY ---------------------------------------------------------------------------


@pytest.mark.smoke
def test_ready_snapshot_exposes_recommendation_metadata_and_rows(workspace):
    snapshot = _repository(workspace).load()

    assert snapshot.recommendation_state == RECOMMENDATION_READY
    assert snapshot.recommendation_reason is None
    assert snapshot.recommendation.run_id == workspace["recommendation_run_id"]
    assert snapshot.recommendation.rule_version
    assert snapshot.recommendation.as_of_date == snapshot.as_of_date
    assert snapshot.recommendation.data_version == snapshot.data_version
    assert snapshot.recommendation.rows


def test_customer_picker_requires_an_explicit_choice_and_returns_the_selected_id(
    workspace, monkeypatch
):
    """The native picker starts empty and resolves its chosen id, never a raw profile."""
    app = _app_test(workspace, monkeypatch)

    app.switch_page("app_pages/customer_detail.py").run(timeout=30)
    assert not app.exception
    assert app.selectbox[0].label == "Tìm theo mã hoặc tên khách hàng"
    assert app.selectbox[0].value is None
    assert app.selectbox[0].proto.filter_mode == SelectWidgetFilterMode_pb2.FILTER_MODE_CONTAINS
    assert not any("### Khách hàng" in element.value for element in app.markdown)

    app.selectbox[0].set_value(1)
    app.run(timeout=30)
    assert app.selectbox[0].value == 1
    assert any("### Khách hàng `1`" in element.value for element in app.markdown)

    app.switch_page("app_pages/recommendations.py").run(timeout=30)
    app.switch_page("app_pages/customer_detail.py").run(timeout=30)

    assert app.selectbox[0].value == 1
    assert any("### Khách hàng `1`" in element.value for element in app.markdown)


def test_recommendation_view_explains_that_an_offer_code_is_not_a_voucher_or_campaign(
    workspace, monkeypatch
):
    app = _app_test(workspace, monkeypatch)

    app.switch_page("app_pages/recommendations.py").run(timeout=30)

    rendered = "\n".join(element.value for element in app.markdown)
    assert OFFER_CODE_SCOPE_NOTE in rendered


def test_customer_detail_explains_the_published_offer_without_recomputing_it(workspace, monkeypatch):
    app = _app_test(workspace, monkeypatch)
    snapshot = _repository(workspace).load()
    customer_id, _fallback_id = _matched_and_fallback_ids(snapshot)
    published = snapshot.recommendation.rows[customer_id]

    app.switch_page("app_pages/customer_detail.py").run(timeout=30)
    app.selectbox[0].set_value(customer_id)
    app.run(timeout=30)

    rendered = "\n".join(element.value for element in app.markdown)
    assert "Vì sao khách này nhận gợi ý này?" in rendered
    assert f"`{published['rule_id']}`" in rendered
    assert f"`{published['recommendation_title']}`" in rendered
    assert "chưa phải voucher, chiến dịch hoặc mức ưu đãi cụ thể" in rendered


def test_customer_detail_explains_a_published_fallback_without_calling_it_a_match(
    workspace, monkeypatch
):
    app = _app_test(workspace, monkeypatch)
    snapshot = _repository(workspace).load()
    _matched_id, customer_id = _matched_and_fallback_ids(snapshot)

    app.switch_page("app_pages/customer_detail.py").run(timeout=30)
    app.selectbox[0].set_value(customer_id)
    app.run(timeout=30)

    rendered = "\n".join(element.value for element in app.markdown)
    assert "Vì sao khách này nhận gợi ý này?" in rendered
    assert "`SYSTEM_FALLBACK`" in rendered
    assert "không ghi nhận rule đủ điều kiện nào khớp" in rendered


def test_distribution_covers_matched_churn_risk_and_system_fallback(workspace):
    """The representative fixture must exercise all three paths, not just the happy one."""
    snapshot = _repository(workspace).load()

    distribution = build_aggregations(snapshot)["recommendation_distribution"]
    rule_ids = {row.rule_id for row in distribution.rows}

    assert "REC-CHURN-001" in rule_ids
    assert "SYSTEM_FALLBACK" in rule_ids
    assert distribution.matched_count > 0
    assert distribution.fallback_count > 0
    assert distribution.matched_count + distribution.fallback_count == distribution.total


def test_report_counters_are_carried_onto_the_snapshot(workspace):
    snapshot = _repository(workspace).load()
    report_path = (
        workspace["report_dir"]
        / "sprint3"
        / workspace["recommendation_run_id"]
        / "recommendation_dataset_result.json"
    )
    published = json.loads(report_path.read_text(encoding="utf-8"))[0]

    report = snapshot.recommendation.report

    assert report.output_count == published["output_count"]
    assert report.quarantined_count == published["quarantined_count"]
    assert report.fallback_invariant == published["reconciliation"]["fallback_invariant"]


def test_display_name_is_projected_and_no_other_profile_field_is_carried(workspace):
    snapshot = _repository(workspace).load()

    assert snapshot.display_names
    customer_id = next(iter(sorted(snapshot.display_names)))
    detail = customer_detail(snapshot, customer_id)

    assert detail.display_name == snapshot.display_names[customer_id]
    # The snapshot must expose identity only through this narrow mapping.
    assert all(isinstance(name, str) for name in snapshot.display_names.values())
    assert not hasattr(snapshot, "profiles")


# --- NOT_READY -----------------------------------------------------------------------


def test_unconfigured_run_id_is_not_ready_and_overview_still_loads(workspace):
    snapshot = _repository(workspace, recommendation_run_id=None).load()

    assert snapshot.recommendation_state == RECOMMENDATION_NOT_READY
    assert "RECOMMENDATION_DATASET_RUN_ID" in snapshot.recommendation_reason
    assert snapshot.recommendation is None
    # Sprint 2 content is untouched.
    assert build_aggregations(snapshot)["segment_distribution"].total == len(snapshot.score_rows)


def test_missing_artifact_is_not_ready_and_overview_still_loads(workspace):
    snapshot = _repository(workspace, recommendation_run_id="never-published").load()

    assert snapshot.recommendation_state == RECOMMENDATION_NOT_READY
    assert snapshot.recommendation is None
    assert build_aggregations(snapshot)["vip_list"]


# --- CORRUPT -------------------------------------------------------------------------


def test_checksum_mismatch_is_corrupt_and_overview_still_loads(workspace):
    """A dataset edited after publication must be refused, not shown with a warning.

    Published under a new run id inside the same workspace, so Source and Score stay
    valid and only the Sprint 3 layer is broken -- exactly the degrade case.
    """
    broken_run = "broken-checksum-run"
    good_run = workspace["recommendation_run_id"]
    dataset_dir = workspace["output_dir"] / "sprint3" / broken_run
    report_dir = workspace["report_dir"] / "sprint3" / broken_run
    dataset_dir.mkdir(parents=True, exist_ok=True)
    report_dir.mkdir(parents=True, exist_ok=True)

    rows = json.loads(
        (
            workspace["output_dir"] / "sprint3" / good_run / "customer_recommendation_dataset.json"
        ).read_text(encoding="utf-8")
    )
    for row in rows:
        row["run_id"] = broken_run
    # The edit the checksum has to catch: schema-valid content that is not what the
    # report published.
    rows[0]["explanation"] = "edited after publication"
    (dataset_dir / "customer_recommendation_dataset.json").write_text(
        json.dumps(rows, ensure_ascii=False), encoding="utf-8"
    )

    report = json.loads(
        (
            workspace["report_dir"] / "sprint3" / good_run / "recommendation_dataset_result.json"
        ).read_text(encoding="utf-8")
    )
    report[0]["run_id"] = broken_run
    report[0]["dataset_path"] = f"sprint3/{broken_run}/customer_recommendation_dataset.json"
    (report_dir / "recommendation_dataset_result.json").write_text(
        json.dumps(report, ensure_ascii=False), encoding="utf-8"
    )

    snapshot = _repository(workspace, recommendation_run_id=broken_run).load()

    assert snapshot.recommendation_state == RECOMMENDATION_CORRUPT
    assert snapshot.recommendation is None
    assert snapshot.recommendation_reason
    assert build_aggregations(snapshot)["segment_distribution"].total == len(snapshot.score_rows)


def test_a_break_after_a_good_load_cannot_resurface_the_earlier_rows(workspace):
    """No stale recommendation: each load re-reads, so a later fault leaves nothing behind."""
    repository = _repository(workspace)
    good = repository.load()
    assert good.recommendation_state == RECOMMENDATION_READY

    dataset_path = (
        workspace["output_dir"]
        / "sprint3"
        / workspace["recommendation_run_id"]
        / "customer_recommendation_dataset.json"
    )
    original = dataset_path.read_text(encoding="utf-8")
    dataset_path.write_text("{ not a dataset", encoding="utf-8")
    try:
        broken = repository.load()
    finally:
        dataset_path.write_text(original, encoding="utf-8")

    assert broken.recommendation_state == RECOMMENDATION_CORRUPT
    assert broken.recommendation is None
    assert customer_detail(broken, next(iter(sorted(good.recommendation.rows)))).recommendation is None

    # And a repaired artifact is picked up again without restarting the app.
    assert repository.load().recommendation_state == RECOMMENDATION_READY


# --- customer detail, end to end from the published artifacts -------------------------
#
# The unit tests cover each projection rule on constructed snapshots. These start from
# artifacts the pipeline actually wrote and compare the rendered rows against those files,
# so the claim being checked is the one that matters operationally: every value on the
# Customer Detail screen is a value some artifact published, joined by customer_id, and
# nothing on that screen was derived by the dashboard.


def _published(workspace, filename: str, customer_id: int) -> dict | None:
    path = workspace["output_dir"] / workspace["source_run_id"] / filename
    rows = json.loads(path.read_text(encoding="utf-8"))
    return next((row for row in rows if row.get("customer_id") == customer_id), None)


def _matched_and_fallback_ids(snapshot) -> tuple[int, int]:
    rows = snapshot.recommendation.rows
    matched = next(
        cid for cid, row in sorted(rows.items()) if row["rule_id"] != "SYSTEM_FALLBACK"
    )
    fallback = next(
        cid for cid, row in sorted(rows.items()) if row["rule_id"] == "SYSTEM_FALLBACK"
    )
    return matched, fallback


def test_detail_projects_the_published_feature_row_and_nothing_else(workspace):
    snapshot = _repository(workspace).load()
    customer_id, _fallback_id = _matched_and_fallback_ids(snapshot)
    feature_row = _published(workspace, "customer_feature_dataset.json", customer_id)

    values = {
        row["Trường"]: row["Giá trị"]
        for row in customer_overview_rows(customer_detail(snapshot, customer_id))
    }

    assert values["Tổng doanh thu (USD)"] == format_usd(Decimal(str(feature_row["total_revenue"])))
    assert values["Số lần đặt phòng"] == str(feature_row["booking_count"])
    assert values["Lần đặt gần nhất"] == feature_row["last_booking_date"]
    # Only the id and the location -- no published artifact on this path carries a hotel
    # name, so the rendered cell must be exactly these two published values.
    assert values["Khách sạn yêu thích (mã · địa điểm)"] == (
        f"Mã khách sạn {feature_row['favorite_hotel_id']} · {feature_row['favorite_location']}"
    )


def test_detail_carries_no_profile_field_other_than_the_display_name(workspace):
    """Every other published profile value must be absent from the rendered rows."""
    snapshot = _repository(workspace).load()
    customer_id, _fallback_id = _matched_and_fallback_ids(snapshot)
    profile = _published(workspace, "customer_dataset.json", customer_id)
    detail = customer_detail(snapshot, customer_id)

    rendered = repr(
        [
            customer_overview_rows(detail),
            customer_rule_rows(detail),
            rule_evidence_rows(detail.recommendation),
        ]
    )

    assert detail.display_name == profile["name"]
    for field_name, value in profile.items():
        if field_name in ("customer_id", "name") or not isinstance(value, str) or not value:
            continue
        assert value not in rendered, f"profile field {field_name} reached the screen"


def test_matched_customer_renders_the_published_evidence_as_a_four_column_table(workspace):
    snapshot = _repository(workspace).load()
    customer_id, _fallback_id = _matched_and_fallback_ids(snapshot)
    published = snapshot.recommendation.rows[customer_id]
    detail = customer_detail(snapshot, customer_id)

    rows = rule_evidence_rows(detail.recommendation)

    assert not is_fallback(detail.recommendation)
    assert len(rows) == len(published["evidence"]["matched_conditions"])
    assert all(set(row) == EVIDENCE_TABLE_COLUMNS for row in rows)
    assert {row["Kết quả"] for row in rows} == {"Khớp"}
    # The condition on segment is the one this ruleset publishes; it must arrive with the
    # published expected/actual, not with anything the dashboard re-derived.
    condition = published["evidence"]["matched_conditions"][0]
    assert rows[0]["Giá trị yêu cầu"] == condition["expected"]
    assert rows[0]["Giá trị thực tế"] == condition["actual"]


def test_fallback_customer_renders_the_published_reason_and_no_match_table(workspace):
    snapshot = _repository(workspace).load()
    _matched_id, customer_id = _matched_and_fallback_ids(snapshot)
    published = snapshot.recommendation.rows[customer_id]
    detail = customer_detail(snapshot, customer_id)

    assert is_fallback(detail.recommendation)
    assert rule_evidence_rows(detail.recommendation) == []

    values = {row["Trường"]: row["Giá trị"] for row in fallback_evidence_rows(detail.recommendation)}
    assert values["Gợi ý dự phòng"] == "SYSTEM_FALLBACK"
    assert values["Lý do fallback"] == published["evidence"]["detail"]


def test_explanation_is_the_published_string_and_is_never_composed(workspace):
    snapshot = _repository(workspace).load()
    matched_id, fallback_id = _matched_and_fallback_ids(snapshot)

    for customer_id in (matched_id, fallback_id):
        detail = customer_detail(snapshot, customer_id)
        values = {row["Trường"]: row["Giá trị"] for row in customer_overview_rows(detail)}
        assert values["Lý do gợi ý"] == snapshot.recommendation.rows[customer_id]["explanation"]


def test_provenance_block_matches_the_published_report(workspace):
    snapshot = _repository(workspace).load()
    report_path = (
        workspace["report_dir"]
        / "sprint3"
        / workspace["recommendation_run_id"]
        / "recommendation_dataset_result.json"
    )
    published = json.loads(report_path.read_text(encoding="utf-8"))[0]

    values = {
        row["Trường"]: row["Giá trị"] for row in ruleset_provenance_rows(snapshot.recommendation)
    }

    assert values["Recommendation Dataset run ID"] == workspace["recommendation_run_id"]
    assert values["Phiên bản quy tắc gợi ý (rule_version)"] == published["rule_version"]
    assert values["ruleset_checksum"] == published["ruleset_checksum"]
    assert values["Trạng thái run"] == published["status"]


def test_detail_still_renders_the_score_half_when_the_recommendation_layer_is_gone(workspace):
    """Degrade stays local: the feature and score fields are unaffected."""
    snapshot = _repository(workspace, recommendation_run_id=None).load()
    customer_id = next(iter(sorted(snapshot.features)))

    values = {
        row["Trường"]: row["Giá trị"]
        for row in customer_overview_rows(customer_detail(snapshot, customer_id))
    }

    assert values["Loại gợi ý chính (không phải voucher)"] == "Không có gợi ý đã publish"
    assert values["Tổng doanh thu (USD)"] != "Không có gợi ý đã publish"
    assert values["Nhóm khách hàng"] in EXPECTED_DISTRIBUTION


# --- reconciliation ------------------------------------------------------------------


@pytest.mark.smoke
def test_dashboard_dataset_and_api_v1_agree_on_the_representative_fixture(workspace):
    repository = _repository(workspace)
    api = _V1TestClientProbe(
        TestClient(create_app(_settings(workspace)), headers={"X-API-Key": "test-api-key"})
    )

    report = reconcile_v1(repository, api)

    assert report.passed, [check.to_dict() for check in report.failed_checks()]
    assert [check.name for check in report.checks] == [
        "recommendation_available",
        "counts_match_report",
        "recommendation_rows_match",
        "metadata_matches",
    ]
    assert report.snapshot["published_row_count"] > 0


def test_reconciliation_reports_unavailability_as_a_finding_not_a_crash(workspace):
    repository = _repository(workspace, recommendation_run_id=None)
    api = _V1TestClientProbe(
        TestClient(create_app(_settings(workspace)), headers={"X-API-Key": "test-api-key"})
    )

    report = reconcile_v1(repository, api)

    assert not report.passed
    assert [check.name for check in report.checks] == ["recommendation_available"]


def test_reconciliation_report_is_written_under_the_sprint3_run(workspace, tmp_path):
    repository = _repository(workspace)
    api = _V1TestClientProbe(
        TestClient(create_app(_settings(workspace)), headers={"X-API-Key": "test-api-key"})
    )
    report = reconcile_v1(repository, api)

    path = write_v1_reconciliation_report(report, tmp_path, workspace["recommendation_run_id"])

    assert path.is_file()
    written = json.loads(path.read_text(encoding="utf-8"))
    assert written["passed"] is True
    assert written["snapshot"]["recommendation_run_id"] == workspace["recommendation_run_id"]


def test_score_changing_between_the_two_reads_is_refused(workspace):
    """load() reads the Score Dataset twice: once for itself, once through the v1 gate.

    A publication landing between them would leave the snapshot rendering one version
    while having validated the recommendation against another, with both halves
    individually valid. The torn read must be detected, not rendered.
    """
    repository = _repository(workspace)
    dataset_path = (
        workspace["output_dir"]
        / "sprint2"
        / workspace["score_run_id"]
        / "customer_score_dataset.json"
    )
    original = dataset_path.read_text(encoding="utf-8")

    def _mutating_gate(source_run_id):
        rows = json.loads(original)
        rows[0]["customer_score"] = (rows[0].get("customer_score") or 0) + 1
        dataset_path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        return RECOMMENDATION_NOT_READY, "gate ran", None

    repository._load_recommendation = _mutating_gate
    try:
        with pytest.raises(ScoreCorrupt, match="changed while this snapshot was being read"):
            repository.load()
    finally:
        dataset_path.write_text(original, encoding="utf-8")

    # The workspace is intact again, so a fresh load succeeds.
    assert _repository(workspace).load().recommendation_state == RECOMMENDATION_READY


def test_score_report_replaced_immediately_after_being_read_is_refused(workspace, monkeypatch):
    """The digest must be taken before the first read, not after it.

    The dataset half has a second line of defence -- _validate_score_checksum re-reads the
    file and compares it against the report, so a swap there is caught anyway. The report
    itself is read once and never re-checked, so it is the file that proves the ordering:
    a digest taken after the read would already describe the replacement, and the
    comparison at the end of load() would find nothing changed while the recommendation
    gate had validated against a different publication.
    """
    from customer_intelligence.dashboard import repository as repository_module

    report_path = (
        workspace["report_dir"]
        / "sprint2"
        / workspace["score_run_id"]
        / "score_dataset_result.json"
    )
    original = report_path.read_text(encoding="utf-8")
    real_read = repository_module._read_score_report

    def _read_then_replace(path, *args, **kwargs):
        report = real_read(path, *args, **kwargs)
        payload = json.loads(original)
        record = payload[0] if isinstance(payload, list) else payload
        record["reconciliation_note"] = "republished mid-load"
        report_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return report

    monkeypatch.setattr(repository_module, "_read_score_report", _read_then_replace)
    try:
        with pytest.raises(ScoreCorrupt, match="score report"):
            _repository(workspace).load()
    finally:
        report_path.write_text(original, encoding="utf-8")

    monkeypatch.undo()
    assert _repository(workspace).load().recommendation_state == RECOMMENDATION_READY


def test_artifact_vanishing_while_digesting_is_reported_as_a_snapshot_error(
    workspace, monkeypatch
):
    """A file deleted between the existence check and the read must not leak an OSError.

    load() may only fail with ScoreNotReady or ScoreCorrupt -- those are the two the app
    knows how to render. Anything else reaches the user as a traceback.
    """
    from customer_intelligence.dashboard import repository as repository_module

    real_checksum = repository_module.checksum_file
    calls = {"n": 0}

    def _vanishing_checksum(path):
        calls["n"] += 1
        # Fail only on a later capture, so the "before" digest is a real hash and the
        # comparison has something to differ from.
        if calls["n"] > 4:
            raise FileNotFoundError(path)
        return real_checksum(path)

    monkeypatch.setattr(repository_module, "checksum_file", _vanishing_checksum)

    with pytest.raises(ScoreCorrupt):
        _repository(workspace).load()

    monkeypatch.undo()
    assert _repository(workspace).load().recommendation_state == RECOMMENDATION_READY


# --- CLI runner ----------------------------------------------------------------------


def _write_manifest(workspace, **overrides) -> Path:
    """Write a manifest the Sprint 2 validator accepts, with optional bad fields."""
    workspace_dir = workspace["output_dir"].parent
    manifest = {
        "fixture_marker": FIXTURE_MARKER,
        "manifest_version": FIXTURE_MANIFEST_VERSION,
        "source_run_id": workspace["source_run_id"],
        "score_dataset_run_id": workspace["score_run_id"],
        "as_of_date": workspace["fixture"].as_of_date.isoformat(),
        "counts": dict(EXPECTED_COUNTS),
        "segment_distribution": dict(EXPECTED_DISTRIBUTION),
    }
    manifest.update(overrides)
    (workspace_dir / MANIFEST_FILENAME).write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    return workspace_dir


def test_cli_writes_the_sprint3_report_and_exits_zero_on_agreement(workspace, capsys):
    workspace_dir = _write_manifest(workspace)

    exit_code = runner_v1.main(
        [
            "--workspace-dir",
            str(workspace_dir),
            "--recommendation-run-id",
            workspace["recommendation_run_id"],
        ]
    )

    assert exit_code == 0
    assert "PASS" in capsys.readouterr().out
    report_path = (
        workspace["report_dir"]
        / "sprint3"
        / workspace["recommendation_run_id"]
        / "reconciliation_v1_report.json"
    )
    assert report_path.is_file()
    assert json.loads(report_path.read_text(encoding="utf-8"))["passed"] is True


def test_cli_reconciles_without_inbound_runtime_key(workspace, capsys, monkeypatch):
    monkeypatch.setenv("CUSTOMER_INTELLIGENCE_API_KEY", "")
    workspace_dir = _write_manifest(workspace)

    exit_code = runner_v1.main(
        [
            "--workspace-dir",
            str(workspace_dir),
            "--recommendation-run-id",
            workspace["recommendation_run_id"],
        ]
    )

    assert exit_code == 0
    assert "PASS" in capsys.readouterr().out


def test_cli_exits_one_when_the_recommendation_layer_is_unavailable(workspace, capsys):
    workspace_dir = _write_manifest(workspace)

    exit_code = runner_v1.main(
        ["--workspace-dir", str(workspace_dir), "--recommendation-run-id", "never-published"]
    )

    assert exit_code == 1
    assert "FAIL" in capsys.readouterr().out


def test_cli_exits_two_without_a_manifest(tmp_path, capsys):
    exit_code = runner_v1.main(
        ["--workspace-dir", str(tmp_path), "--recommendation-run-id", "whatever"]
    )

    assert exit_code == 2
    assert "ERROR" in capsys.readouterr().out


def test_cli_exits_two_when_writing_the_reconciliation_report_fails(
    workspace, capsys, monkeypatch
):
    workspace_dir = _write_manifest(workspace)

    def _write_fails(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(runner_v1, "write_v1_reconciliation_report", _write_fails)

    exit_code = runner_v1.main(
        [
            "--workspace-dir",
            str(workspace_dir),
            "--recommendation-run-id",
            workspace["recommendation_run_id"],
        ]
    )

    assert exit_code == 2
    assert "disk full" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"fixture_marker": "some-other-fixture"}, "fixture marker"),
        ({"manifest_version": 999}, "manifest_version"),
        ({"counts": {"customers": 1, "bookings": 1, "hotels": 1, "transactions": 1}}, "counts"),
        ({"segment_distribution": {"VIP": 1}}, "segment_distribution"),
    ],
)
def test_cli_refuses_a_manifest_that_is_not_the_reconciliation_fixture(
    workspace, capsys, overrides, expected
):
    """Evidence from the wrong workspace would be a PASS that proves nothing.

    The gate must be as strict as the Sprint 2 runner's, so a foreign or downgraded
    manifest stops the run instead of producing a report.
    """
    workspace_dir = _write_manifest(workspace, **overrides)
    report_path = (
        workspace["report_dir"]
        / "sprint3"
        / workspace["recommendation_run_id"]
        / "reconciliation_v1_report.json"
    )
    report_path.unlink(missing_ok=True)

    exit_code = runner_v1.main(
        [
            "--workspace-dir",
            str(workspace_dir),
            "--recommendation-run-id",
            workspace["recommendation_run_id"],
        ]
    )

    assert exit_code == 2
    assert expected in capsys.readouterr().out
    # No evidence may be written for a run that was refused.
    assert not report_path.is_file()

    _write_manifest(workspace)


def test_sprint1_artifact_changing_mid_load_is_refused(workspace):
    """The guard covers every artifact the snapshot rests on, not just the Score files.

    Revenue and display names come from the Sprint 1 run, and the recommendation gate
    reads it too, so a republish there could mix publications just as silently.
    """
    repository = _repository(workspace)
    profile_path = workspace["output_dir"] / workspace["source_run_id"] / "customer_dataset.json"
    original = profile_path.read_text(encoding="utf-8")

    def _mutating_gate(source_run_id):
        rows = json.loads(original)
        rows[0]["name"] = "Renamed mid-load"
        profile_path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        return RECOMMENDATION_NOT_READY, "gate ran", None

    repository._load_recommendation = _mutating_gate
    try:
        with pytest.raises(ScoreCorrupt, match="customer profile"):
            repository.load()
    finally:
        profile_path.write_text(original, encoding="utf-8")

    assert _repository(workspace).load().recommendation_state == RECOMMENDATION_READY


@pytest.mark.parametrize("artifact_name", ["dataset", "report"])
def test_recommendation_artifact_changing_mid_load_is_refused(
    workspace, monkeypatch, artifact_name
):
    """A Recommendation publish landing during the read must not be rendered."""
    from customer_intelligence.api.v1 import repository as v1_repository_module

    dataset_path = (
        workspace["output_dir"]
        / "sprint3"
        / workspace["recommendation_run_id"]
        / "customer_recommendation_dataset.json"
    )
    report_path = (
        workspace["report_dir"]
        / "sprint3"
        / workspace["recommendation_run_id"]
        / "recommendation_dataset_result.json"
    )
    originals = {
        dataset_path: dataset_path.read_text(encoding="utf-8"),
        report_path: report_path.read_text(encoding="utf-8"),
    }
    real_load = v1_repository_module.V1SnapshotRepository._load_recommendation

    def _mutating_load(repository, dataset, report):
        snapshot = real_load(repository, dataset, report)
        path = dataset if artifact_name == "dataset" else report
        path.write_text(originals[path] + "\n", encoding="utf-8")
        return snapshot

    monkeypatch.setattr(
        v1_repository_module.V1SnapshotRepository,
        "_load_recommendation",
        _mutating_load,
    )
    try:
        snapshot = _repository(workspace).load()
    finally:
        for path, contents in originals.items():
            path.write_text(contents, encoding="utf-8")

    assert snapshot.recommendation_state == RECOMMENDATION_CORRUPT
    assert snapshot.recommendation is None
