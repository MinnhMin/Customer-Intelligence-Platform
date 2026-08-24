"""Tests for the S2-ANL-03 Dashboard loading + aggregation logic.

All artifacts are synthetic, PII-free and written to tmp_path; no file under data/ is
touched. Streamlit is not imported here: only the Streamlit-free repository and
aggregation modules are exercised, which is exactly the code the dashboard renders from
and the code S2-ANL-04 will reuse.
"""

import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

from customer_intelligence.dashboard.aggregations import (
    OFFICIAL_SEGMENTS,
    revenue_distribution,
    segment_distribution,
    vip_list,
)
from customer_intelligence.dashboard.presentation import (
    DEFAULT_VIP_PAGE_SIZE,
    SEGMENT_COLORS,
    VIP_PAGE_SIZE_OPTIONS,
    VIP_TABLE_COLUMNS,
    axis_domain_max,
    format_int,
    format_money,
    kpi_values,
    paginate_vips,
    revenue_insight,
    revenue_table_rows,
    segment_insight,
    segment_table_rows,
    vip_table_rows,
)
from customer_intelligence.dashboard.repository import (
    DashboardRepository,
    ScoreCorrupt,
    ScoreNotReady,
    _parse_revenue,
)
from customer_intelligence.storage.snapshots import checksum_file

# Dashboard loading (wiring) and its aggregations (data logic).
pytestmark = [pytest.mark.core_dq, pytest.mark.integration_api]

SCORE_RUN_ID = "score-run-dash"
SOURCE_RUN_ID = "source-run-dash"
AS_OF_DATE = "2026-07-23"
DATA_VERSION = "sprint1"


def _score_row(customer_id, segment, rule_id, r, f, m, score, run_id=SCORE_RUN_ID):
    return {
        "run_id": run_id,
        "customer_id": customer_id,
        "segment": segment,
        "rule_id": rule_id,
        "rule_version": "s2-segmentation-draft-v1",
        "secondary_flags": [],
        "explanation": f"Synthetic {segment} row.",
        "as_of_date": AS_OF_DATE,
        "data_version": DATA_VERSION,
        "recency_score": r,
        "frequency_score": f,
        "monetary_score": m,
        "engagement_score": None,
        "customer_score": score,
        "score_basis": "RFM_ONLY",
        "active_components": ["R", "F", "M"],
        "formula_version": "sprint2-score-rfm-v1",
    }


def _feature(customer_id, total_revenue):
    return {
        "customer_id": customer_id,
        "booking_count": 3,
        "total_revenue": total_revenue,
        "avg_spending": "10.00",
        "last_booking_date": "2026-07-20",
        "as_of_date": AS_OF_DATE,
        "data_version": DATA_VERSION,
    }


# Snapshot with all four scored segments represented plus two VIPs and one missing-revenue
# customer. VIP: 1 (score 90) and 5 (score 95). Revenue for 6 is intentionally absent.
SCORE_ROWS = [
    _score_row(1, "VIP", "SEG_VIP", 5, 4, 4, 90),
    _score_row(2, "High Value", "SEG_HIGH_VALUE", 4, 3, 4, 70),
    _score_row(3, "Potential", "SEG_POTENTIAL_FALLBACK", 2, 1, 2, 30),
    _score_row(4, "Churn Risk", "SEG_CHURN_RISK", 1, 4, 4, 55),
    _score_row(5, "VIP", "SEG_VIP", 5, 5, 5, 95),
    _score_row(6, "Potential", "SEG_POTENTIAL_FALLBACK", 1, 1, 1, 5),
]
FEATURE_ROWS = [
    _feature(1, "100.00"),
    _feature(2, "250.50"),
    _feature(3, "40.00"),
    _feature(4, "80.00"),
    _feature(5, "300.00"),
    # customer 6 has no feature row -> revenue missing, must not be assumed zero.
]


def _write(path: Path, records) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")


def _default_report(dataset_path: Path, run_id: str = SCORE_RUN_ID) -> dict:
    # A faithful publish: the report carries the checksum of the dataset it published.
    return {
        "run_id": run_id,
        "source_run_id": SOURCE_RUN_ID,
        "status": "COMPLETE",
        "dataset_path": f"sprint2/{run_id}/customer_score_dataset.json",
        "dataset_checksum": checksum_file(dataset_path),
    }


def _publish(output_dir: Path, report_dir: Path, run_id: str, rows: list[dict]) -> None:
    """Publish a valid run: dataset + report written together with a matching checksum."""
    dataset_path = output_dir / "sprint2" / run_id / "customer_score_dataset.json"
    _write(dataset_path, rows)
    _write(report_dir / "sprint2" / run_id / "score_dataset_result.json", [_default_report(dataset_path, run_id)])


def _build(tmp_path: Path, *, score_rows=None, report=None, feature_rows=FEATURE_ROWS) -> tuple[Path, Path]:
    output_dir = tmp_path / "output"
    report_dir = tmp_path / "reports"
    dataset_path = output_dir / "sprint2" / SCORE_RUN_ID / "customer_score_dataset.json"
    _write(dataset_path, SCORE_ROWS if score_rows is None else score_rows)
    # Default report is checksum-synced with whatever dataset was just written, so tests
    # targeting a later check (schema, run_id) still pass the checksum gate. Tests that
    # pass an explicit `report=` control the report verbatim.
    report_records = [report] if report is not None else [_default_report(dataset_path)]
    _write(report_dir / "sprint2" / SCORE_RUN_ID / "score_dataset_result.json", report_records)
    if feature_rows is not None:
        _write(output_dir / SOURCE_RUN_ID / "customer_feature_dataset.json", feature_rows)
    return output_dir, report_dir


def _repo(output_dir: Path, report_dir: Path, run_id: str | None = SCORE_RUN_ID) -> DashboardRepository:
    return DashboardRepository(output_dir=output_dir, report_dir=report_dir, score_dataset_run_id=run_id)


# --- segment distribution -------------------------------------------------------------


def test_distribution_has_all_six_segments_including_zeros():
    distribution = segment_distribution(SCORE_ROWS)
    segments = [row.segment for row in distribution.rows]
    assert segments == list(OFFICIAL_SEGMENTS)
    by_segment = {row.segment: row for row in distribution.rows}
    # New Customer and Inactive have no customers but must still appear with count 0.
    assert by_segment["New Customer"].count == 0
    assert by_segment["Inactive"].count == 0
    assert by_segment["VIP"].count == 2


def test_distribution_counts_and_percentages():
    distribution = segment_distribution(SCORE_ROWS)
    by_segment = {row.segment: row for row in distribution.rows}
    assert distribution.total == 6
    assert by_segment["VIP"].count == 2
    assert by_segment["VIP"].pct == pytest.approx(2 / 6 * 100)
    assert by_segment["Potential"].count == 2
    assert by_segment["Inactive"].pct == pytest.approx(0.0)
    # Percentages over the six official segments sum to 100 for a fully-official dataset.
    assert sum(row.pct for row in distribution.rows) == pytest.approx(100.0)


def test_distribution_empty_dataset_is_all_zero_without_dividing_by_zero():
    distribution = segment_distribution([])
    assert distribution.total == 0
    assert all(row.count == 0 and row.pct == 0.0 for row in distribution.rows)
    assert len(distribution.rows) == 6


def test_distribution_surfaces_unexpected_segment():
    rows = SCORE_ROWS + [_score_row(99, "Mystery", "SEG_X", 1, 1, 1, 1)]
    distribution = segment_distribution(rows)
    assert distribution.unexpected_segments == {"Mystery": 1}


# --- revenue distribution -------------------------------------------------------------


def test_revenue_aggregation_matches_source_revenue():
    revenue_by_customer = {1: Decimal("100.00"), 2: Decimal("250.50"), 3: Decimal("40.00"),
                           4: Decimal("80.00"), 5: Decimal("300.00"), 6: None}
    revenue = revenue_distribution(SCORE_ROWS, revenue_by_customer)
    by_segment = {row.segment: row for row in revenue.rows}
    assert by_segment["VIP"].total_revenue == Decimal("400.00")  # 100 + 300
    assert by_segment["High Value"].total_revenue == Decimal("250.50")
    assert by_segment["Churn Risk"].total_revenue == Decimal("80.00")
    # customer 3 (40) is counted; customer 6 is missing and excluded from the sum.
    assert by_segment["Potential"].total_revenue == Decimal("40.00")
    assert by_segment["Potential"].missing_revenue_count == 1
    assert revenue.grand_total == Decimal("770.50")
    assert revenue.missing_revenue_count == 1


def test_revenue_missing_customer_not_assumed_zero():
    revenue = revenue_distribution(
        [_score_row(1, "VIP", "SEG_VIP", 5, 5, 5, 90)],
        {1: None},
    )
    by_segment = {row.segment: row for row in revenue.rows}
    assert by_segment["VIP"].total_revenue == Decimal("0")
    assert by_segment["VIP"].revenue_customer_count == 0
    assert by_segment["VIP"].missing_revenue_count == 1


@pytest.mark.parametrize("invalid_revenue", ["NaN", "Infinity", "-1.00"])
def test_invalid_source_revenue_is_treated_as_missing(tmp_path, invalid_revenue):
    feature_rows = [dict(row) for row in FEATURE_ROWS]
    feature_rows[0]["total_revenue"] = invalid_revenue
    output_dir, report_dir = _build(tmp_path, feature_rows=feature_rows)

    snapshot = _repo(output_dir, report_dir).load()
    revenue = revenue_distribution(snapshot.score_rows, snapshot.revenue_by_customer)

    assert snapshot.revenue_source.available is True
    assert snapshot.revenue_by_customer[1] is None
    assert revenue.grand_total == Decimal("670.50")
    assert revenue.missing_revenue_count == 2


@pytest.mark.parametrize("invalid_decimal", [
    Decimal("NaN"),
    Decimal("Infinity"),
    Decimal("-Infinity"),
    Decimal("-1"),
])
def test_invalid_decimal_revenue_is_treated_as_missing(invalid_decimal):
    # json.loads yields int/float, never Decimal, so this branch is only reached by a
    # direct caller -- it must still match the string/float branch, which already rejects
    # non-finite and negative values.
    assert _parse_revenue(invalid_decimal) is None

    # And such a value must land in missing_revenue_count rather than as revenue of 0.
    revenue = revenue_distribution(
        [_score_row(1, "VIP", "SEG_VIP", 5, 5, 5, 90), _score_row(5, "VIP", "SEG_VIP", 5, 5, 5, 95)],
        {1: _parse_revenue(invalid_decimal), 5: _parse_revenue(Decimal("300.00"))},
    )
    by_segment = {row.segment: row for row in revenue.rows}
    assert by_segment["VIP"].total_revenue == Decimal("300.00")
    assert by_segment["VIP"].revenue_customer_count == 1
    assert by_segment["VIP"].missing_revenue_count == 1
    assert revenue.grand_total == Decimal("300.00")


@pytest.mark.parametrize("valid_decimal", [Decimal("0"), Decimal("0.00"), Decimal("100.50")])
def test_valid_decimal_revenue_is_preserved(valid_decimal):
    # Zero is a real reported revenue, not missing: it must survive the finite/>=0 gate.
    assert _parse_revenue(valid_decimal) == valid_decimal


# --- VIP list -------------------------------------------------------------------------


def test_vip_list_filters_and_sorts():
    vips = vip_list(SCORE_ROWS)
    assert [row["customer_id"] for row in vips] == [5, 1]  # 95 before 90
    assert all("email" not in row and "phone" not in row for row in vips)
    assert set(vips[0].keys()) == {
        "customer_id", "customer_score", "recency_score",
        "frequency_score", "monetary_score", "rule_id", "as_of_date",
    }


def test_vip_list_tie_breaks_on_customer_id():
    rows = [
        _score_row(20, "VIP", "SEG_VIP", 5, 5, 5, 88),
        _score_row(10, "VIP", "SEG_VIP", 5, 5, 5, 88),
    ]
    vips = vip_list(rows)
    assert [row["customer_id"] for row in vips] == [10, 20]


def test_vip_list_empty_when_no_vip():
    rows = [_score_row(1, "Potential", "SEG_POTENTIAL_FALLBACK", 1, 1, 1, 5)]
    assert vip_list(rows) == []


# --- repository: happy path + revenue tracing -----------------------------------------


def test_repository_loads_snapshot_and_traces_revenue(tmp_path):
    output_dir, report_dir = _build(tmp_path)
    snapshot = _repo(output_dir, report_dir).load()
    assert snapshot.score_run_id == SCORE_RUN_ID
    assert snapshot.source_run_id == SOURCE_RUN_ID
    assert snapshot.as_of_date == AS_OF_DATE
    assert snapshot.data_version == DATA_VERSION
    assert len(snapshot.score_rows) == 6
    assert snapshot.revenue_source.available is True
    assert snapshot.revenue_by_customer[1] == Decimal("100.00")
    # customer 6 has no feature row, so it is absent from the map; aggregation .get() ->
    # None treats it as missing revenue rather than zero.
    assert snapshot.revenue_by_customer.get(6) is None
    assert 6 not in snapshot.revenue_by_customer


def test_repository_revenue_unavailable_when_feature_dataset_missing(tmp_path):
    output_dir, report_dir = _build(tmp_path, feature_rows=None)
    snapshot = _repo(output_dir, report_dir).load()
    # Missing revenue source must not fail the whole load; sections 1 and 3 still work.
    assert snapshot.revenue_source.available is False
    assert snapshot.revenue_by_customer == {}
    assert len(snapshot.score_rows) == 6
    assert segment_distribution(snapshot.score_rows).total == 6


# --- repository: error handling -------------------------------------------------------


def test_missing_run_id_raises_not_ready(tmp_path):
    output_dir, report_dir = _build(tmp_path)
    with pytest.raises(ScoreNotReady):
        _repo(output_dir, report_dir, run_id=None).load()


def test_missing_dataset_file_raises_not_ready(tmp_path):
    output_dir, report_dir = _build(tmp_path)
    with pytest.raises(ScoreNotReady):
        _repo(output_dir, report_dir, run_id="does-not-exist").load()


def test_invalid_json_raises_corrupt(tmp_path):
    output_dir, report_dir = _build(tmp_path)
    (output_dir / "sprint2" / SCORE_RUN_ID / "customer_score_dataset.json").write_text(
        "{ not valid json", encoding="utf-8"
    )
    with pytest.raises(ScoreCorrupt):
        _repo(output_dir, report_dir).load()


def test_non_complete_status_raises_corrupt(tmp_path):
    output_dir, report_dir = _build(tmp_path, report={
        "run_id": SCORE_RUN_ID,
        "source_run_id": SOURCE_RUN_ID,
        "status": "FAILED",
        "dataset_path": f"sprint2/{SCORE_RUN_ID}/customer_score_dataset.json",
    })
    with pytest.raises(ScoreCorrupt):
        _repo(output_dir, report_dir).load()


def test_lineage_mismatch_raises_corrupt(tmp_path):
    output_dir, report_dir = _build(tmp_path, report={
        "run_id": "some-other-run",
        "source_run_id": SOURCE_RUN_ID,
        "status": "COMPLETE",
        "dataset_path": f"sprint2/{SCORE_RUN_ID}/customer_score_dataset.json",
    })
    with pytest.raises(ScoreCorrupt):
        _repo(output_dir, report_dir).load()


def test_missing_report_raises_corrupt(tmp_path):
    output_dir, report_dir = _build(tmp_path)
    (report_dir / "sprint2" / SCORE_RUN_ID / "score_dataset_result.json").unlink()
    with pytest.raises(ScoreCorrupt):
        _repo(output_dir, report_dir).load()


def test_duplicate_customer_id_raises_corrupt(tmp_path):
    dup_rows = SCORE_ROWS + [_score_row(1, "VIP", "SEG_VIP", 5, 5, 5, 90)]
    output_dir, report_dir = _build(tmp_path, score_rows=dup_rows)
    with pytest.raises(ScoreCorrupt):
        _repo(output_dir, report_dir).load()


# --- refresh: a new run id / new artifact is picked up without code changes ------------


def test_refresh_picks_up_new_run_id(tmp_path):
    output_dir, report_dir = _build(tmp_path)
    # A second, faithfully-published run with a different id and distribution.
    new_run = "score-run-dash-v2"
    _publish(output_dir, report_dir, new_run, [
        _score_row(1, "Inactive", "SEG_INACTIVE", 1, 1, 1, 10, run_id=new_run),
    ])

    first = _repo(output_dir, report_dir, run_id=SCORE_RUN_ID).load()
    # Simulating a config change to SCORE_DATASET_RUN_ID, then a refresh (new load()).
    second = _repo(output_dir, report_dir, run_id=new_run).load()

    assert segment_distribution(first.score_rows).total == 6
    assert segment_distribution(second.score_rows).total == 1
    assert {r.segment: r.count for r in segment_distribution(second.score_rows).rows}["Inactive"] == 1


def test_refresh_picks_up_valid_republish_same_run_id(tmp_path):
    output_dir, report_dir = _build(tmp_path)
    repo = _repo(output_dir, report_dir)
    assert len(repo.load().score_rows) == 6

    # A valid republish under the same run id: dataset AND report/checksum are updated
    # together, so a fresh load reflects the new content and still passes the checksum gate.
    _publish(output_dir, report_dir, SCORE_RUN_ID, [
        _score_row(1, "VIP", "SEG_VIP", 5, 5, 5, 90),
    ])
    assert len(repo.load().score_rows) == 1


# --- regression: mandatory source_run_id lineage --------------------------------------


@pytest.mark.parametrize("bad_source", [
    {},                       # key absent entirely
    {"source_run_id": None},  # explicit null
    {"source_run_id": ""},    # empty string
    {"source_run_id": "   "}, # whitespace-only
    {"source_run_id": 12345}, # wrong type
])
def test_missing_or_invalid_source_run_id_raises_corrupt(tmp_path, bad_source):
    report = {
        "run_id": SCORE_RUN_ID,
        "status": "COMPLETE",
        "dataset_path": f"sprint2/{SCORE_RUN_ID}/customer_score_dataset.json",
    }
    report.update(bad_source)
    output_dir, report_dir = _build(tmp_path, report=report)
    with pytest.raises(ScoreCorrupt):
        _repo(output_dir, report_dir).load()


# --- regression: mandatory dataset_path lineage ---------------------------------------


@pytest.mark.parametrize("bad_dataset_path", [
    {},                                                     # key absent entirely
    {"dataset_path": None},                                 # explicit null
    {"dataset_path": ""},                                   # empty string
    {"dataset_path": "sprint2/other-run/customer_score_dataset.json"},  # wrong run
])
def test_missing_or_invalid_dataset_path_raises_corrupt(tmp_path, bad_dataset_path):
    # The API rejects every one of these; the dashboard must not render a snapshot from a
    # report whose lineage names no artifact (or a different run's artifact).
    output_dir, report_dir = _build(tmp_path)
    dataset_path = output_dir / "sprint2" / SCORE_RUN_ID / "customer_score_dataset.json"
    # Otherwise faithful publish -- run_id, source_run_id, status and checksum all valid --
    # so dataset_path is the only gate that can reject it.
    report = _default_report(dataset_path)
    del report["dataset_path"]
    report.update(bad_dataset_path)
    _write(report_dir / "sprint2" / SCORE_RUN_ID / "score_dataset_result.json", [report])
    with pytest.raises(ScoreCorrupt):
        _repo(output_dir, report_dir).load()


# --- regression: full Customer Score Dataset schema validation ------------------------


def test_segment_outside_official_six_raises_corrupt(tmp_path):
    rows = [_score_row(1, "Mystery", "SEG_X", 3, 3, 3, 50)]
    output_dir, report_dir = _build(tmp_path, score_rows=rows)
    with pytest.raises(ScoreCorrupt):
        _repo(output_dir, report_dir).load()


def test_missing_required_field_raises_corrupt(tmp_path):
    row = _score_row(1, "VIP", "SEG_VIP", 5, 5, 5, 90)
    del row["rule_id"]
    output_dir, report_dir = _build(tmp_path, score_rows=[row])
    with pytest.raises(ScoreCorrupt):
        _repo(output_dir, report_dir).load()


@pytest.mark.parametrize("field, value", [
    ("customer_score", "90"),          # numeric-looking string, not an int
    ("customer_score", 150),           # out of 0..100 range
    ("recency_score", 0),              # out of 1..5 range
    ("frequency_score", None),         # missing numeric
    ("monetary_score", 3.5),           # float, not int
    ("rule_version", ""),              # empty required string
    ("formula_version", 123),          # wrong type for required string
    ("score_basis", "FULL"),           # not RFM-only scope
    ("engagement_score", 42),          # must be null in RFM-only scope
    ("active_components", ["R", "F"]), # must be exactly ["R","F","M"]
    ("as_of_date", "not-a-date"),      # unparseable date
    ("data_version", ""),              # empty snapshot metadata
])
def test_bad_field_type_or_value_raises_corrupt(tmp_path, field, value):
    row = _score_row(1, "VIP", "SEG_VIP", 5, 5, 5, 90)
    row[field] = value
    output_dir, report_dir = _build(tmp_path, score_rows=[row])
    with pytest.raises(ScoreCorrupt):
        _repo(output_dir, report_dir).load()


def test_inconsistent_as_of_date_across_rows_raises_corrupt(tmp_path):
    row_a = _score_row(1, "VIP", "SEG_VIP", 5, 5, 5, 90)
    row_b = _score_row(2, "Potential", "SEG_POTENTIAL_FALLBACK", 2, 2, 2, 30)
    row_b["as_of_date"] = "2026-07-24"  # different snapshot date
    output_dir, report_dir = _build(tmp_path, score_rows=[row_a, row_b])
    with pytest.raises(ScoreCorrupt):
        _repo(output_dir, report_dir).load()


def test_inconsistent_data_version_across_rows_raises_corrupt(tmp_path):
    row_a = _score_row(1, "VIP", "SEG_VIP", 5, 5, 5, 90)
    row_b = _score_row(2, "Potential", "SEG_POTENTIAL_FALLBACK", 2, 2, 2, 30)
    row_b["data_version"] = "sprint2"  # different snapshot version
    output_dir, report_dir = _build(tmp_path, score_rows=[row_a, row_b])
    with pytest.raises(ScoreCorrupt):
        _repo(output_dir, report_dir).load()


def test_valid_artifact_still_loads_and_aggregates(tmp_path):
    output_dir, report_dir = _build(tmp_path)
    snapshot = _repo(output_dir, report_dir).load()
    # The valid current artifact loads and every aggregation still produces the expected
    # shape after the stricter validation is in place.
    assert len(snapshot.score_rows) == 6
    assert snapshot.source_run_id == SOURCE_RUN_ID
    distribution = segment_distribution(snapshot.score_rows)
    assert distribution.total == 6
    assert len(distribution.rows) == 6
    assert distribution.unexpected_segments == {}
    revenue = revenue_distribution(snapshot.score_rows, snapshot.revenue_by_customer)
    assert revenue.grand_total == Decimal("770.50")
    assert [row["customer_id"] for row in vip_list(snapshot.score_rows)] == [5, 1]


# --- regression: strict integer customer_id (no string coercion) ----------------------


@pytest.mark.parametrize("bad_id", ["1", " 1 ", "01", True, 1.0, None, "abc"])
def test_non_integer_customer_id_raises_corrupt(tmp_path, bad_id):
    rows = [_score_row(bad_id, "VIP", "SEG_VIP", 5, 5, 5, 90)]
    output_dir, report_dir = _build(tmp_path, score_rows=rows)
    with pytest.raises(ScoreCorrupt):
        _repo(output_dir, report_dir).load()


def test_string_customer_id_cannot_break_revenue_or_vip(tmp_path):
    # A string id "5" would (if coerced) still be an int key mismatch against the int
    # revenue map and would sort as a string in the VIP list. It must be rejected outright.
    rows = [
        _score_row(5, "VIP", "SEG_VIP", 5, 5, 5, 95),
        _score_row("1", "VIP", "SEG_VIP", 5, 4, 4, 90),  # string id
    ]
    output_dir, report_dir = _build(tmp_path, score_rows=rows)
    with pytest.raises(ScoreCorrupt):
        _repo(output_dir, report_dir).load()


def test_loaded_ids_are_int_so_revenue_and_vip_are_exact(tmp_path):
    output_dir, report_dir = _build(tmp_path)
    snapshot = _repo(output_dir, report_dir).load()
    assert all(isinstance(row["customer_id"], int) for row in snapshot.score_rows)
    # Int keys line up with the revenue map: every customer with a feature row is counted,
    # only customer 6 (no feature row) is missing -- no silent under-counting from strings.
    revenue = revenue_distribution(snapshot.score_rows, snapshot.revenue_by_customer)
    assert revenue.grand_total == Decimal("770.50")
    assert revenue.missing_revenue_count == 1
    assert [row["customer_id"] for row in vip_list(snapshot.score_rows)] == [5, 1]


# --- regression: dataset checksum / run membership identity ---------------------------


@pytest.mark.parametrize("checksum_override", [
    {},                             # dataset_checksum absent
    {"dataset_checksum": None},     # null
    {"dataset_checksum": ""},       # empty
    {"dataset_checksum": "   "},    # whitespace-only
    {"dataset_checksum": 12345},    # wrong type
])
def test_missing_or_invalid_dataset_checksum_raises_corrupt(tmp_path, checksum_override):
    report = {
        "run_id": SCORE_RUN_ID,
        "source_run_id": SOURCE_RUN_ID,
        "status": "COMPLETE",
        "dataset_path": f"sprint2/{SCORE_RUN_ID}/customer_score_dataset.json",
    }
    report.update(checksum_override)
    output_dir, report_dir = _build(tmp_path, report=report)
    with pytest.raises(ScoreCorrupt):
        _repo(output_dir, report_dir).load()


def test_wrong_dataset_checksum_raises_corrupt(tmp_path):
    # Report claims a checksum that does not match the dataset on disk.
    report = {
        "run_id": SCORE_RUN_ID,
        "source_run_id": SOURCE_RUN_ID,
        "status": "COMPLETE",
        "dataset_path": f"sprint2/{SCORE_RUN_ID}/customer_score_dataset.json",
        "dataset_checksum": "0" * 64,
    }
    output_dir, report_dir = _build(tmp_path, report=report)
    with pytest.raises(ScoreCorrupt):
        _repo(output_dir, report_dir).load()


def test_dataset_modified_after_publish_raises_corrupt(tmp_path):
    output_dir, report_dir = _build(tmp_path)  # report checksum matches original dataset
    # Tamper with the dataset without re-publishing the report (stale/edited artifact).
    tampered = [dict(row) for row in SCORE_ROWS]
    tampered[0]["customer_score"] = 99
    _write(output_dir / "sprint2" / SCORE_RUN_ID / "customer_score_dataset.json", tampered)
    with pytest.raises(ScoreCorrupt):
        _repo(output_dir, report_dir).load()


def test_dataset_replaced_by_other_run_rows_raises_corrupt(tmp_path):
    # Schema-valid rows, but they belong to a different run than SCORE_DATASET_RUN_ID.
    rows = [_score_row(1, "VIP", "SEG_VIP", 5, 5, 5, 90, run_id="some-other-run")]
    output_dir, report_dir = _build(tmp_path, score_rows=rows)
    with pytest.raises(ScoreCorrupt):
        _repo(output_dir, report_dir).load()


def test_row_missing_run_id_raises_corrupt(tmp_path):
    row = _score_row(1, "VIP", "SEG_VIP", 5, 5, 5, 90)
    del row["run_id"]
    output_dir, report_dir = _build(tmp_path, score_rows=[row])
    with pytest.raises(ScoreCorrupt):
        _repo(output_dir, report_dir).load()


# --- S3-ANL-04: the narrow Feature Dataset projection ---------------------------------
#
# The projection is taken at the repository boundary, so these tests read published JSON
# rather than constructing the dataclass: what matters is that nothing wider than the five
# fields survives the read, and that a published null stays a null.


def _feature_full(customer_id, **overrides):
    """A Feature Dataset row carrying every field Sprint 1 publishes, not just the five."""
    row = {
        "customer_id": customer_id,
        "booking_count": 3,
        "total_revenue": "120.00",
        "avg_spending": "40.00",
        "first_booking_date": "2026-01-05",
        "last_booking_date": "2026-07-20",
        "days_since_last_booking": 3,
        "favorite_hotel_id": 42,
        "favorite_location": "Đà Nẵng",
        "as_of_date": AS_OF_DATE,
        "data_version": DATA_VERSION,
    }
    row.update(overrides)
    return row


def test_snapshot_projects_only_the_five_published_feature_fields(tmp_path):
    output_dir, report_dir = _build(tmp_path, feature_rows=[_feature_full(1)])

    features = _repo(output_dir, report_dir).load().features[1]

    assert features.total_revenue == Decimal("120.00")
    assert features.booking_count == 3
    assert features.last_booking_date == "2026-07-20"
    assert features.favorite_hotel_id == 42
    assert features.favorite_location == "Đà Nẵng"
    # avg_spending, days_since_last_booking and first_booking_date are published but are
    # not part of this view, so they must not be reachable from the snapshot at all.
    assert not hasattr(features, "avg_spending")
    assert not hasattr(features, "days_since_last_booking")
    assert not hasattr(features, "first_booking_date")


def test_published_nulls_stay_null_in_the_projection(tmp_path):
    row = _feature_full(
        1, total_revenue=None, booking_count=None, last_booking_date=None,
        favorite_hotel_id=None, favorite_location=None,
    )
    output_dir, report_dir = _build(tmp_path, feature_rows=[row])

    features = _repo(output_dir, report_dir).load().features[1]

    assert features.total_revenue is None
    assert features.booking_count is None
    assert features.last_booking_date is None
    assert features.favorite_hotel_id is None
    assert features.favorite_location is None


def test_zero_revenue_and_zero_booking_count_survive_as_published_zeros(tmp_path):
    """The projection must not confuse a published 0 with a missing value."""
    output_dir, report_dir = _build(
        tmp_path, feature_rows=[_feature_full(1, total_revenue="0.00", booking_count=0)]
    )

    features = _repo(output_dir, report_dir).load().features[1]

    assert features.total_revenue == Decimal("0.00")
    assert features.booking_count == 0


def test_unmapped_favorite_hotel_keeps_its_id_and_loses_only_the_location(tmp_path):
    """Sprint 1's documented behaviour for a hotel it cannot map: id kept, location nulled."""
    output_dir, report_dir = _build(
        tmp_path, feature_rows=[_feature_full(1, favorite_location=None)]
    )

    features = _repo(output_dir, report_dir).load().features[1]

    assert features.favorite_hotel_id == 42
    assert features.favorite_location is None


def test_revenue_totals_are_derived_from_the_same_projection(tmp_path):
    """One read, one parse: the Overview totals and a customer's detail cannot disagree."""
    output_dir, report_dir = _build(
        tmp_path, feature_rows=[_feature_full(1, total_revenue="120.00"), _feature_full(2)]
    )

    snapshot = _repo(output_dir, report_dir).load()

    assert snapshot.revenue_by_customer == {
        customer_id: features.total_revenue
        for customer_id, features in snapshot.features.items()
    }


def test_missing_feature_dataset_leaves_no_feature_rows_at_all(tmp_path):
    """Losing the Sprint 1 source costs the five fields, not the whole dashboard."""
    output_dir, report_dir = _build(tmp_path, feature_rows=None)

    snapshot = _repo(output_dir, report_dir).load()

    assert snapshot.features == {}
    assert snapshot.revenue_source.available is False
    assert segment_distribution(snapshot.score_rows).total == len(SCORE_ROWS)


# --- presentation helpers (pure, Streamlit-free) --------------------------------------


def test_format_helpers():
    assert format_money(Decimal("1234.5")) == "1.234,50"
    assert format_money(Decimal("6000.00")) == "6.000"
    assert format_money(Decimal("0")) == "0"
    assert format_int(1234) == "1,234"
    assert format_int(0) == "0"


def test_axis_domain_max_leaves_headroom_for_labels():
    # Domain top is strictly greater than the peak so the end-of-bar label is not clipped.
    assert axis_domain_max([1, 2, 5], factor=1.15) == pytest.approx(5 * 1.15)
    assert axis_domain_max([100.0, 250.5, 40.0]) > 250.5
    # Works from a generator (as app.py passes it) and with Decimal-derived floats.
    assert axis_domain_max(float(v) for v in (Decimal("400.00"), Decimal("250.50"))) > 400.0


def test_axis_domain_max_all_zero_or_empty_returns_positive_floor():
    # An all-zero or empty axis must still have a positive, non-degenerate top.
    assert axis_domain_max([0, 0, 0]) == 1.0
    assert axis_domain_max([]) == 1.0
    assert axis_domain_max([], minimum=5.0) == 5.0


def test_kpi_values_with_revenue():
    distribution = segment_distribution(SCORE_ROWS)
    revenue = revenue_distribution(SCORE_ROWS, {1: Decimal("100.00"), 2: Decimal("250.50"),
                                               3: Decimal("40.00"), 4: Decimal("80.00"),
                                               5: Decimal("300.00"), 6: None})
    kpi = kpi_values(distribution, revenue, revenue_available=True)
    assert kpi.total_customers == "6"
    assert kpi.vip_customers == "2"
    assert kpi.churn_customers == "1"
    assert kpi.total_revenue == "770,50 USD"
    assert kpi.revenue_available is True


def test_kpi_values_revenue_unavailable_shows_na_not_zero():
    distribution = segment_distribution(SCORE_ROWS)
    # Even with an all-zero revenue aggregation, an unavailable source must read "N/A".
    revenue = revenue_distribution(SCORE_ROWS, {})
    kpi = kpi_values(distribution, revenue, revenue_available=False)
    assert kpi.total_revenue == "N/A"
    assert kpi.revenue_available is False
    # The non-revenue KPIs still come from the score dataset.
    assert kpi.total_customers == "6"
    assert kpi.vip_customers == "2"


def test_segment_insight_reports_largest_segment():
    distribution = segment_distribution(SCORE_ROWS)
    text = segment_insight(distribution)
    # VIP and Potential both have 2; max() picks the first in official order (VIP).
    assert "VIP" in text
    assert "2 khách" in text


def test_segment_insight_empty_dataset():
    assert "Chưa có khách hàng" in segment_insight(segment_distribution([]))


def test_revenue_insight_top_segment_and_unavailable():
    revenue = revenue_distribution(SCORE_ROWS, {1: Decimal("100.00"), 2: Decimal("250.50"),
                                               3: Decimal("40.00"), 4: Decimal("80.00"),
                                               5: Decimal("300.00"), 6: None})
    top_text = revenue_insight(revenue, revenue_available=True)
    assert "VIP" in top_text  # VIP total 400.00 is the largest
    assert "400 USD" in top_text
    unavailable = revenue_insight(revenue, revenue_available=False)
    assert "Chưa truy vết" in unavailable


def test_segment_and_revenue_table_rows_shape():
    distribution = segment_distribution(SCORE_ROWS)
    seg_rows = segment_table_rows(distribution)
    assert len(seg_rows) == 6
    assert set(seg_rows[0].keys()) == {"Nhóm khách hàng", "Số khách", "Tỷ lệ"}
    # Percentages carry their symbol rather than rendering as a bare number.
    assert seg_rows[0]["Tỷ lệ"].endswith("%")
    revenue = revenue_distribution(SCORE_ROWS, {1: Decimal("100.00")})
    rev_rows = revenue_table_rows(revenue)
    assert len(rev_rows) == 6
    assert set(rev_rows[0].keys()) == {
        "Nhóm khách hàng", "Doanh thu (USD)", "Khách có doanh thu hợp lệ",
        "Khách thiếu doanh thu",
    }


def test_vip_table_rows_adds_rank_preserves_order_and_hides_pii():
    vips = vip_list(SCORE_ROWS)  # [5 (95), 1 (90)]
    rows = vip_table_rows(vips)
    assert [row["Hạng"] for row in rows] == [1, 2]
    assert [row["Customer ID"] for row in rows] == [5, 1]  # order preserved
    assert set(rows[0].keys()) == VIP_TABLE_COLUMNS
    # SEG_VIP is the segmentation rule id, not the segment name; it stays out of the
    # Marketing table but remains on the aggregation row for reconciliation.
    assert "SEG_VIP" not in repr(rows)
    # No PII columns leaked into the display shape.
    for row in rows:
        assert "email" not in row and "phone" not in row and "birthday" not in row


def test_vip_table_rows_empty():
    assert vip_table_rows([]) == []


# --- VIP List pagination (pure helper, Streamlit-free) --------------------------------


def _vip_rows(n: int) -> list[dict]:
    """N VIP rows already in business order (customer_score desc). Pagination must slice
    this list without ever reordering it."""
    return [
        {
            "customer_id": i,
            "customer_score": 1000 - i,
            "recency_score": 5,
            "frequency_score": 5,
            "monetary_score": 5,
            "rule_id": "SEG_VIP",
        }
        for i in range(1, n + 1)
    ]


def test_vip_page_options_and_default():
    assert VIP_PAGE_SIZE_OPTIONS == (10, 20, 50, 100)
    assert DEFAULT_VIP_PAGE_SIZE == 20
    assert DEFAULT_VIP_PAGE_SIZE in VIP_PAGE_SIZE_OPTIONS


def test_paginate_vips_zero_rows_has_no_controls():
    page = paginate_vips([], page=1, page_size=DEFAULT_VIP_PAGE_SIZE)
    assert page.rows == []
    assert page.total == 0
    assert page.total_pages == 1
    assert page.page == 1
    assert page.start_index == 0 and page.end_index == 0
    assert page.has_prev is False and page.has_next is False


def test_paginate_vips_five_rows_page_size_twenty_single_page():
    page = paginate_vips(_vip_rows(5), page=1, page_size=20)
    assert [row["customer_id"] for row in page.rows] == [1, 2, 3, 4, 5]
    assert page.total == 5
    assert page.total_pages == 1
    assert page.has_prev is False and page.has_next is False
    assert page.start_index == 1 and page.end_index == 5
    assert page.range_label == "Hiển thị 1–5 / 5 khách VIP"
    assert page.page_label == "Trang 1 / 1"


def test_paginate_vips_multiple_pages_middle_page():
    page = paginate_vips(_vip_rows(137), page=2, page_size=20)
    assert [row["customer_id"] for row in page.rows] == list(range(21, 41))
    assert page.total_pages == 7  # ceil(137 / 20)
    assert page.start_index == 21 and page.end_index == 40
    assert page.has_prev is True and page.has_next is True
    assert page.range_label == "Hiển thị 21–40 / 137 khách VIP"
    assert page.page_label == "Trang 2 / 7"


def test_paginate_vips_last_page_has_fewer_rows():
    page = paginate_vips(_vip_rows(137), page=7, page_size=20)
    assert [row["customer_id"] for row in page.rows] == list(range(121, 138))
    assert len(page.rows) == 17
    assert page.start_index == 121 and page.end_index == 137
    assert page.has_prev is True and page.has_next is False


def test_paginate_vips_clamps_page_out_of_range():
    vips = _vip_rows(45)  # 3 pages at size 20
    # A stale page past the end (e.g. after the VIP list shrank) clamps to the last page.
    over = paginate_vips(vips, page=99, page_size=20)
    assert over.page == 3 and over.end_index == 45 and over.has_next is False
    # Non-positive pages clamp up to page 1.
    assert paginate_vips(vips, page=0, page_size=20).page == 1
    assert paginate_vips(vips, page=-5, page_size=20).page == 1


@pytest.mark.parametrize("page_size", VIP_PAGE_SIZE_OPTIONS)
def test_paginate_vips_every_offered_page_size_works(page_size):
    import math

    page = paginate_vips(_vip_rows(100), page=1, page_size=page_size)
    assert page.page_size == page_size
    assert page.total_pages == math.ceil(100 / page_size)
    assert len(page.rows) == min(page_size, 100)


def test_paginate_vips_preserves_input_order_across_pages():
    vips = _vip_rows(50)
    expected = [row["customer_id"] for row in vips]
    collected: list[int] = []
    for page_number in range(1, 4):  # 3 pages at size 20
        collected += [row["customer_id"] for row in paginate_vips(vips, page_number, 20).rows]
    # Concatenated pages reproduce the original order exactly -- nothing was reordered.
    assert collected == expected


def test_paginate_vips_rejects_non_positive_page_size():
    with pytest.raises(ValueError):
        paginate_vips(_vip_rows(3), page=1, page_size=0)


def test_vip_table_rows_start_rank_keeps_full_list_rank_on_a_page():
    page = paginate_vips(_vip_rows(40), page=2, page_size=20)
    rows = vip_table_rows(page.rows, start_rank=page.start_index)
    assert rows[0]["Hạng"] == 21
    assert rows[-1]["Hạng"] == 40
    assert [row["Customer ID"] for row in rows] == list(range(21, 41))


def test_segment_colors_cover_all_official_segments():
    """What the renderer needs: every segment has a colour and the binding is stable.

    Which hue carries which meaning is a visual judgement, documented in the Dashboard
    Guide and checked by manual smoke -- asserting it through RGB channels here would
    dress a design choice up as a business invariant.
    """
    assert set(SEGMENT_COLORS) == set(OFFICIAL_SEGMENTS)
    # Keys are in the official segment order so the color->segment binding is stable.
    assert list(SEGMENT_COLORS) == list(OFFICIAL_SEGMENTS)


def test_segment_colors_are_valid_distinct_hex():
    colors = list(SEGMENT_COLORS.values())
    assert len(colors) == 6
    for color in colors:
        assert re.fullmatch(r"#[0-9A-Fa-f]{6}", color), color
    # Every segment must be visually distinguishable -- no two share a color.
    assert len(set(colors)) == 6
