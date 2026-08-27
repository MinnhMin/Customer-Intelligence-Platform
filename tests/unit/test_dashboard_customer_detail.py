"""S3-ANL-04: the Customer Detail projection, field by field.

No disk, no Streamlit. Snapshots are built directly so every published/missing
combination can be exercised on its own -- including the ones an artifact-backed test
cannot easily produce, such as a favourite hotel whose location Sprint 1 could not map.

The rules under test are all of the same kind: the dashboard shows what was published and
names what was not. It never substitutes one for the other, and in particular never turns
a missing figure into 0.
"""

from decimal import Decimal

import pytest

from customer_intelligence.api.v1.repository import (
    RecommendationReportSummary,
    RecommendationSnapshot,
)
from customer_intelligence.dashboard.aggregations import customer_detail
from customer_intelligence.dashboard.presentation import (
    CUSTOMER_DETAIL_COLUMNS,
    CUSTOMER_OVERVIEW_FIELDS,
    CUSTOMER_RULE_FIELDS,
    EVIDENCE_FIELD_LABELS,
    EVIDENCE_TABLE_COLUMNS,
    NO_VALID_BOOKING,
    RFM_COMPONENT_LABELS,
    RULESET_PROVENANCE_FIELDS,
    SCORE_LEGEND,
    SECONDARY_FLAGS_FIELD,
    UNKNOWN_FAVORITE,
    UNKNOWN_LOCATION,
    UNKNOWN_VALUE,
    VIP_TABLE_COLUMNS,
    customer_option_label,
    customer_recommendation_business_explanation,
    customer_overview_rows,
    customer_rfm_components,
    customer_rule_rows,
    fallback_evidence_rows,
    is_fallback,
    rule_evidence_rows,
    ruleset_provenance_rows,
)
from customer_intelligence.dashboard.repository import (
    RECOMMENDATION_NOT_READY,
    RECOMMENDATION_READY,
    CustomerFeatures,
    DashboardSnapshot,
    RevenueSource,
)

# Projection fidelity and the identity boundary, not wiring.
pytestmark = pytest.mark.core_dq

AS_OF = "2026-07-23"
DATA_VERSION = "sprint1"
RULE_VERSION = "1.0"
RULESET_CHECKSUM = "d1e2f3a4b5c6"

# Profile fields the Customer Profile carries but this dashboard never projects. Asserted
# against the rendered rows, not just against the snapshot, because rendering is the last
# place a stray field could still reach a reader.
FORBIDDEN_VALUES = (
    "vip@example.com",
    "0900000001",
    "1990-01-01",
    "female",
    "Vietnamese",
)
FORBIDDEN_FIELDS = (
    "email",
    "phone",
    "birthday",
    "date_of_birth",
    "nationality",
    "gender",
    "created_at",
    "updated_at",
)


def _score_row(customer_id: int, segment: str, score: int = 90) -> dict:
    return {
        "customer_id": customer_id,
        "segment": segment,
        "secondary_flags": [],
        "rule_id": f"SEG_{segment.upper().replace(' ', '_')}",
        "rule_version": "s2-segmentation-draft-v1",
        "customer_score": score,
        "recency_score": 5,
        "frequency_score": 3,
        "monetary_score": 4,
        "as_of_date": AS_OF,
        "data_version": DATA_VERSION,
        "explanation": f"Customer thuộc {segment}.",
    }


def _recommendation_row(customer_id: int, segment: str, code: str, rule_id: str) -> dict:
    fallback = rule_id == "SYSTEM_FALLBACK"
    return {
        "customer_id": customer_id,
        "segment": segment,
        "recommendation_code": code,
        "recommendation_title": code.replace("_", " ").title(),
        "rank": 1,
        "rule_id": rule_id,
        "rule_version": RULE_VERSION,
        "as_of_date": AS_OF,
        "data_version": DATA_VERSION,
        "evidence": {
            "outcome": "NO_ELIGIBLE_RULE_MATCHED" if fallback else "MATCHED",
            "segment": segment,
            "detail": (
                "Không rule nào đủ điều kiện cho persona này."
                if fallback
                else "Rule khớp trên segment."
            ),
            "matched_conditions": (
                []
                if fallback
                else [
                    {
                        "field": "segment",
                        "operator": "eq",
                        "expected": segment,
                        "actual": segment,
                    }
                ]
            ),
            "missing_features": ["customer_lifecycle_and_timezone_semantics"] if fallback else [],
        },
        "explanation": f"Gợi ý {code} vì customer thuộc {segment}.",
    }


def _features(**overrides) -> CustomerFeatures:
    values = {
        "total_revenue": Decimal("1500.00"),
        "booking_count": 4,
        "last_booking_date": "2026-07-20",
        "favorite_hotel_id": 42,
        "favorite_location": "Đà Nẵng",
    }
    values.update(overrides)
    return CustomerFeatures(**values)


def _snapshot(
    *,
    features: dict[int, CustomerFeatures] | None = None,
    state: str = RECOMMENDATION_READY,
    reason: str | None = None,
) -> DashboardSnapshot:
    score_rows = [
        _score_row(1, "VIP", 90),
        _score_row(2, "New Customer", 20),
        _score_row(3, "Potential", 55),
    ]
    recommendation = None
    if state == RECOMMENDATION_READY:
        recommendation = RecommendationSnapshot(
            run_id="rec-run",
            source_run_id="source-run",
            score_dataset_run_id="score-run",
            as_of_date=AS_OF,
            data_version=DATA_VERSION,
            rule_version=RULE_VERSION,
            rows={
                1: _recommendation_row(1, "VIP", "LUXURY_PACKAGE", "REC-VIP-001"),
                2: _recommendation_row(2, "New Customer", "GENERAL_OFFER", "SYSTEM_FALLBACK"),
            },
            report=RecommendationReportSummary(
                output_count=2,
                fallback_invariant="APPLIED",
                status="COMPLETE",
                ruleset_checksum=RULESET_CHECKSUM,
            ),
        )
    return DashboardSnapshot(
        score_run_id="score-run",
        source_run_id="source-run",
        as_of_date=AS_OF,
        data_version=DATA_VERSION,
        score_rows=score_rows,
        revenue_by_customer={},
        revenue_source=RevenueSource(available=False, run_id=None, path=None),
        loaded_at="2026-08-19T00:00:00+00:00",
        recommendation_state=state,
        recommendation_reason=reason,
        recommendation=recommendation,
        display_names={1: "Demo Customer 001"},
        features=features if features is not None else {1: _features()},
    )


def _detail(customer_id: int = 1, **snapshot_kwargs):
    return customer_detail(_snapshot(**snapshot_kwargs), customer_id)


def _overview(customer_id: int = 1, **snapshot_kwargs) -> dict[str, str]:
    rows = customer_overview_rows(_detail(customer_id, **snapshot_kwargs))
    return {row["Trường"]: row["Giá trị"] for row in rows}


# --- the narrow Feature Dataset projection -------------------------------------------


def test_overview_renders_every_published_feature_field():
    values = _overview()

    assert values["Tổng doanh thu (USD)"] == "1.500 USD"
    assert values["Số lần đặt phòng"] == "4"
    assert values["Lần đặt gần nhất"] == "2026-07-20"
    assert values["Khách sạn yêu thích (mã · địa điểm)"] == "Mã khách sạn 42 · Đà Nẵng"


def test_zero_revenue_is_a_published_figure_and_missing_revenue_is_not_zero():
    """The distinction the whole revenue layer rests on, restated per customer."""
    zero = _overview(features={1: _features(total_revenue=Decimal("0"))})
    missing = _overview(features={1: _features(total_revenue=None)})

    assert zero["Tổng doanh thu (USD)"] == "0 USD"
    assert missing["Tổng doanh thu (USD)"] == UNKNOWN_VALUE
    assert "0" not in missing["Tổng doanh thu (USD)"]


def test_zero_booking_count_is_a_published_figure_and_missing_is_not_zero():
    zero = _overview(features={1: _features(booking_count=0)})
    missing = _overview(features={1: _features(booking_count=None)})

    assert zero["Số lần đặt phòng"] == "0"
    assert missing["Số lần đặt phòng"] == UNKNOWN_VALUE


def test_null_last_booking_date_says_there_is_no_valid_booking():
    values = _overview(features={1: _features(last_booking_date=None)})

    assert values["Lần đặt gần nhất"] == NO_VALID_BOOKING


def test_null_favorite_hotel_id_says_undetermined():
    values = _overview(features={1: _features(favorite_hotel_id=None, favorite_location=None)})

    assert values["Khách sạn yêu thích (mã · địa điểm)"] == UNKNOWN_FAVORITE


def test_hotel_without_a_mapped_location_still_shows_its_code():
    """Sprint 1 nulls only the location when a favourite hotel cannot be mapped. Dropping
    the id here would hide a fact the artifact does publish."""
    values = _overview(features={1: _features(favorite_location=None)})

    assert "42" in values["Khách sạn yêu thích (mã · địa điểm)"]
    assert UNKNOWN_LOCATION in values["Khách sạn yêu thích (mã · địa điểm)"]


def test_a_customer_with_no_feature_row_reads_as_unknown_not_as_zero():
    """No feature row is not the same as a row of nulls: nothing is known, so nothing --
    including "no valid booking" -- may be asserted."""
    values = _overview(features={})

    assert values["Tổng doanh thu (USD)"] == UNKNOWN_VALUE
    assert values["Số lần đặt phòng"] == UNKNOWN_VALUE
    assert values["Lần đặt gần nhất"] == UNKNOWN_VALUE
    assert values["Khách sạn yêu thích (mã · địa điểm)"] == UNKNOWN_VALUE


def test_no_hotel_name_is_invented_from_the_published_code():
    """Sprint 1 and the v1 contract guarantee the hotel id and location only."""
    values = _overview(features={1: _features(favorite_location="Nha Trang")})

    assert values["Khách sạn yêu thích (mã · địa điểm)"] == "Mã khách sạn 42 · Nha Trang"


# --- what the detail is allowed to show ----------------------------------------------


def test_overview_renders_exactly_the_allowlisted_fields_in_order():
    rows = customer_overview_rows(_detail())

    assert [row["Trường"] for row in rows] == list(CUSTOMER_OVERVIEW_FIELDS)
    assert all(set(row) == CUSTOMER_DETAIL_COLUMNS for row in rows)


def test_rule_rows_render_exactly_the_allowlisted_fields_in_order():
    """The fixture customer carries no secondary flag, so only the four rule fields show."""
    rows = customer_rule_rows(_detail())

    assert [row["Trường"] for row in rows] == list(CUSTOMER_RULE_FIELDS)
    assert all(set(row) == CUSTOMER_DETAIL_COLUMNS for row in rows)


def test_customer_recommendation_explanation_distinguishes_segment_from_offer():
    detail = _detail()
    explanation = customer_recommendation_business_explanation(detail)

    assert "Khách thuộc nhóm `VIP`" in explanation
    assert "rule `REC-VIP-001` đã khớp" in explanation
    assert (
        f"`{detail.recommendation.recommendation_title}` "
        f"(`{detail.recommendation.recommendation_code}`)"
    ) in explanation
    assert "chưa phải voucher, chiến dịch hoặc mức ưu đãi cụ thể" in explanation
    assert "customer_score" not in explanation


def test_customer_recommendation_explanation_never_calls_fallback_a_match():
    detail = _detail(2)
    explanation = customer_recommendation_business_explanation(detail)

    assert "`SYSTEM_FALLBACK`" in explanation
    assert "không ghi nhận rule đủ điều kiện nào khớp" in explanation
    assert "đã khớp" not in explanation


def test_picker_option_shows_the_id_and_the_projected_name():
    """The reader picks by name; the view still resolves on the published id."""
    snapshot = _snapshot()

    assert customer_option_label(1, snapshot.display_names) == "1 - Demo Customer 001"


def test_picker_option_names_a_customer_without_a_published_name():
    snapshot = _snapshot()

    assert customer_option_label(2, snapshot.display_names) == "2 - Không có"
    assert customer_option_label(2) == "2 - Không có"


def test_picker_option_uses_only_the_narrow_name_projection():
    """The picker must not become the one place a raw profile field reaches the screen."""
    rendered = repr(
        [customer_option_label(cid, _snapshot().display_names) for cid in (1, 2, 3)]
    )

    for forbidden in FORBIDDEN_VALUES + FORBIDDEN_FIELDS:
        assert forbidden not in rendered


def test_identity_is_limited_to_customer_id_and_display_name():
    values = _overview()

    assert values["Mã khách hàng"] == "1"
    assert values["Tên hiển thị"] == "Demo Customer 001"
    rendered = repr(
        [
            customer_overview_rows(_detail()),
            customer_rule_rows(_detail()),
            rule_evidence_rows(_detail().recommendation),
        ]
    )
    for forbidden in FORBIDDEN_VALUES + FORBIDDEN_FIELDS:
        assert forbidden not in rendered


def test_rfm_components_are_labelled_with_their_letters():
    components = customer_rfm_components(_detail())

    assert components == [("Gần đây (R)", "5"), ("Tần suất (F)", "3"), ("Chi tiêu (M)", "4")]


def test_everywhere_that_shows_rfm_uses_the_same_labels():
    """One label per component everywhere a component is actually displayed.

    Three places display them: the VIP list's columns, this detail view's metric row, and
    the "Điều kiện" column of the rule evidence table. The revenue ranking is not one of
    them -- it shows customer_score but no R/F/M breakdown. When those three named the
    components separately, frequency ended up as "Thường xuyên" on the Overview and
    "Tần suất (F)" here: the same published number under two names, which a reader has no
    way to reconcile. All three, and the shared legend, are derived from
    RFM_COMPONENT_LABELS, and this test is what keeps them derived.
    """
    labels = {label for _field, label in RFM_COMPONENT_LABELS}

    assert labels <= VIP_TABLE_COLUMNS
    assert labels == {label for label, _value in customer_rfm_components(_detail())}
    assert labels <= set(EVIDENCE_FIELD_LABELS.values())
    for label in labels:
        assert label in SCORE_LEGEND


def test_secondary_flags_are_stated_as_a_sentence_not_as_a_field_name():
    detail = _detail()
    object.__setattr__(detail, "secondary_flags", ["VIP"])

    values = {row["Trường"]: row["Giá trị"] for row in customer_rule_rows(detail)}

    assert values[SECONDARY_FLAGS_FIELD] == (
        "Đồng thời thỏa điều kiện VIP; không thay đổi nhóm chính."
    )
    assert "secondary_flags" not in values


@pytest.mark.parametrize("flags", [[], None])
def test_no_secondary_flag_produces_no_row_at_all(flags):
    """An empty list is not a value to render; it is the absence of a signal."""
    detail = _detail()
    object.__setattr__(detail, "secondary_flags", flags)

    rows = customer_rule_rows(detail)

    assert [row["Trường"] for row in rows] == list(CUSTOMER_RULE_FIELDS)
    assert SECONDARY_FLAGS_FIELD not in {row["Trường"] for row in rows}
    assert "(trống)" not in repr(rows)


def test_segmentation_and_recommendation_rule_fields_are_never_conflated():
    """Both artifacts publish a rule id and a rule version; the labels must keep them apart."""
    values = {row["Trường"]: row["Giá trị"] for row in customer_rule_rows(_detail())}

    assert values["Mã quy tắc phân nhóm"] == "SEG_VIP"
    assert values["Phiên bản quy tắc phân nhóm"] == "s2-segmentation-draft-v1"
    assert values["Mã quy tắc gợi ý"] == "REC-VIP-001"
    assert values["Phiên bản quy tắc gợi ý"] == RULE_VERSION


# --- explanation is passed through, never composed ------------------------------------


def test_explanation_is_the_published_string_verbatim():
    detail = _detail()
    values = _overview()

    assert values["Lý do gợi ý"] == detail.recommendation.explanation
    # Nothing from the feature projection may leak into the reason the dashboard shows.
    assert "1.500" not in values["Lý do gợi ý"]
    assert "42" not in values["Lý do gợi ý"]


def test_primary_recommendation_keeps_the_published_code_beside_its_title():
    values = _overview()

    assert values["Loại gợi ý chính (không phải voucher)"] == "Luxury Package (LUXURY_PACKAGE)"


@pytest.mark.parametrize("state", [RECOMMENDATION_NOT_READY])
def test_overview_still_renders_when_the_recommendation_layer_is_unavailable(state):
    values = _overview(state=state, reason="artifact missing")

    assert values["Nhóm khách hàng"] == "VIP"
    assert values["Tổng doanh thu (USD)"] == "1.500 USD"
    assert values["Loại gợi ý chính (không phải voucher)"] == "Không có gợi ý đã publish"
    assert values["Lý do gợi ý"] == "Không có gợi ý đã publish"


# --- rule evidence --------------------------------------------------------------------


def test_matched_evidence_is_a_four_column_table_built_from_the_published_conditions():
    rows = rule_evidence_rows(_detail().recommendation)

    assert rows == [
        {
            "Điều kiện": "Nhóm khách hàng",
            # `eq` only: the column heading already says "yêu cầu", so no "= " is added.
            "Giá trị yêu cầu": "VIP",
            "Giá trị thực tế": "VIP",
            "Kết quả": "Khớp",
        }
    ]
    assert all(set(row) == EVIDENCE_TABLE_COLUMNS for row in rows)


def test_an_unmapped_condition_field_and_operator_print_as_published():
    """A guessed wording for an operator the contract does not yet define would misstate
    the condition; the published operator cannot."""
    detail = _detail()
    detail.recommendation.evidence["matched_conditions"] = [
        {"field": "loyalty_tier", "operator": "gte", "expected": "3", "actual": "4"}
    ]

    rows = rule_evidence_rows(detail.recommendation)

    assert rows[0]["Điều kiện"] == "loyalty_tier"
    assert rows[0]["Giá trị yêu cầu"] == "gte 3"
    assert rows[0]["Giá trị thực tế"] == "4"


def test_fallback_shows_no_matched_table_at_all():
    """SYSTEM_FALLBACK matched nothing; a "Khớp" row would assert something the artifact
    explicitly denies."""
    recommendation = _detail(2).recommendation

    assert is_fallback(recommendation)
    assert rule_evidence_rows(recommendation) == []


def test_fallback_block_shows_the_published_reason_and_missing_features():
    recommendation = _detail(2).recommendation

    values = {row["Trường"]: row["Giá trị"] for row in fallback_evidence_rows(recommendation)}

    assert values["Gợi ý dự phòng"] == "SYSTEM_FALLBACK"
    assert values["Lý do fallback"] == "Không rule nào đủ điều kiện cho persona này."
    assert values["Feature thiếu"] == "customer_lifecycle_and_timezone_semantics"


def test_fallback_block_omits_missing_features_when_the_run_recorded_none():
    recommendation = _detail(2).recommendation
    recommendation.evidence["missing_features"] = []

    labels = [row["Trường"] for row in fallback_evidence_rows(recommendation)]

    assert "Feature thiếu" not in labels


def test_a_matched_recommendation_produces_no_fallback_block():
    assert fallback_evidence_rows(_detail().recommendation) == []


def test_evidence_helpers_tolerate_a_customer_without_a_recommendation():
    detail = _detail(3)

    assert detail.recommendation is None
    assert rule_evidence_rows(None) == []
    assert fallback_evidence_rows(None) == []


# --- ruleset provenance ---------------------------------------------------------------


def test_provenance_names_the_ruleset_of_the_run_being_served():
    rows = ruleset_provenance_rows(_snapshot().recommendation)
    values = {row["Trường"]: row["Giá trị"] for row in rows}

    assert [row["Trường"] for row in rows] == list(RULESET_PROVENANCE_FIELDS)
    assert values["Recommendation Dataset run ID"] == "rec-run"
    assert values["Phiên bản quy tắc gợi ý (rule_version)"] == RULE_VERSION
    assert values["ruleset_checksum"] == RULESET_CHECKSUM
    assert values["Trạng thái run"] == "COMPLETE"


def test_provenance_reports_an_absent_checksum_rather_than_leaving_it_blank():
    snapshot = _snapshot()
    recommendation = snapshot.recommendation
    stripped = type(recommendation)(
        run_id=recommendation.run_id,
        source_run_id=recommendation.source_run_id,
        score_dataset_run_id=recommendation.score_dataset_run_id,
        as_of_date=recommendation.as_of_date,
        data_version=recommendation.data_version,
        rule_version=recommendation.rule_version,
        rows=recommendation.rows,
        report=RecommendationReportSummary(),
    )

    values = {row["Trường"]: row["Giá trị"] for row in ruleset_provenance_rows(stripped)}

    assert values["ruleset_checksum"] == UNKNOWN_VALUE
    assert values["Trạng thái run"] == UNKNOWN_VALUE
