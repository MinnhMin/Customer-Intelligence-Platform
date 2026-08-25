from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import yaml

import pytest

# Canonical v1 API contract document.
pytestmark = pytest.mark.integration_api


ROOT = Path(__file__).parents[2]
OPENAPI = ROOT / "team-c-api-contract" / "openapi.yaml"
SPEC = ROOT / "docs" / "sprint3" / "minh" / "customer_intelligence_api_v1_draft.md"
GAPS = ROOT / "docs" / "sprint3" / "minh" / "customer_intelligence_api_contract_gaps_draft.md"
DRAFT_OPENAPI = ROOT / "docs" / "sprint3" / "minh" / "customer_intelligence_api_v1_draft.yaml"
RULES = ROOT / "docs" / "sprint3" / "vuong020304" / "recommendation_rules_v1.yaml"

PATHS = {
    "/v1/customer/{id}/summary",
    "/v1/customer/{id}/insight",
    "/v1/customer/{id}/recommendation",
}
SEGMENTS = ["VIP", "High Value", "Potential", "New Customer", "Inactive", "Churn Risk"]


def load_contract() -> dict:
    return yaml.safe_load(OPENAPI.read_text(encoding="utf-8"))


def load_rules() -> dict:
    return yaml.safe_load(RULES.read_text(encoding="utf-8"))


def example(contract: dict, name: str) -> dict:
    return contract["components"]["examples"][name]["value"]


def expected_customer_score(score: dict) -> int:
    raw = score["recency_score"] + score["frequency_score"] + score["monetary_score"]
    return int(
        (Decimal(raw - 3) / Decimal(12) * Decimal(100)).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )


def test_s3_anl_01_uses_team_c_openapi_as_the_single_v1_source():
    assert OPENAPI.exists()
    assert not DRAFT_OPENAPI.exists()

    spec = SPEC.read_text(encoding="utf-8")
    gaps = GAPS.read_text(encoding="utf-8")
    for text in (spec, gaps):
        assert "team-c-api-contract/openapi.yaml" in text
        assert "{data, meta, error}" in text
        assert "DATA_NOT_READY" in text
    assert "success/message/request_id/data" not in spec


def test_s3_anl_01_documents_route_mapping_compatibility_and_v2_rules():
    text = SPEC.read_text(encoding="utf-8")

    for route in ("summary", "insight", "recommendation"):
        assert f"GET /customer/{{id}}/{route}" in text
        assert f"GET /v1/customer/{{id}}/{route}" in text

    assert "Quy tắc tương thích trong `/v1`" in text
    assert "Thay đổi tương thích ngược" in text
    assert "Thay đổi phá vỡ tương thích" in text
    assert "Tạo `/v2`" in text
    for breaking_change in (
        "Xóa hoặc đổi tên field",
        "Đổi kiểu dữ liệu",
        "Đổi envelope",
        "Đổi path, method hoặc quy tắc validation",
    ):
        assert breaking_change in text


def test_closed_v1_objects_require_coordinated_version_migration_for_new_fields():
    text = " ".join(SPEC.read_text(encoding="utf-8").split())

    for value in (
        "object đã đóng",
        "`additionalProperties: false`",
        "phối hợp version/migration",
        "không mặc định tương thích ngược",
    ):
        assert value in text


def test_canonical_v1_routes_and_error_contract_are_complete():
    contract = load_contract()
    assert set(contract["paths"]) == PATHS

    expected_errors = {
        "401": "ApiKeyInvalid",
        "400": "InvalidCustomerId",
        "404": "CustomerNotFound",
        "409": "DataNotReady",
        "500": "InternalError",
        "503": "ApiAuthNotConfigured",
    }
    for path in PATHS:
        responses = contract["paths"][path]["get"]["responses"]
        assert set(responses) == {"200", *expected_errors}
        for status, response_name in expected_errors.items():
            assert responses[status]["$ref"] == f"#/components/responses/{response_name}"

    assert set(contract["components"]["schemas"]["ApiError"]["properties"]["code"]["enum"]) == {
        "INVALID_CUSTOMER_ID",
        "CUSTOMER_NOT_FOUND",
        "DATA_NOT_READY",
        "INTERNAL_ERROR",
        "API_KEY_INVALID",
        "API_AUTH_NOT_CONFIGURED",
    }


def test_canonical_v1_uses_data_meta_error_and_insight_rule_version():
    contract = load_contract()
    schemas = contract["components"]["schemas"]

    for name in ("SummaryResponse", "InsightResponse", "RecommendationResponse"):
        assert schemas[name]["required"] == ["data", "meta", "error"]

    assert set(schemas["Meta"]["required"]) == {
        "as_of_date",
        "data_version",
        "rule_version",
        "request_id",
    }
    assert "rule_version" in schemas["InsightData"]["required"]
    assert schemas["SegmentSummary"]["properties"]["value"]["enum"] == SEGMENTS


def test_canonical_v1_closes_main_response_objects():
    schemas = load_contract()["components"]["schemas"]

    for name in (
        "SummaryResponse",
        "InsightResponse",
        "RecommendationResponse",
        "ErrorResponse",
        "Meta",
        "ApiError",
        "SummaryData",
        "InsightData",
        "RecommendationData",
    ):
        assert schemas[name]["additionalProperties"] is False


def test_success_errors_allow_only_api_error_or_null():
    schemas = load_contract()["components"]["schemas"]

    assert schemas["NullOnly"] == {
        "type": "object",
        "nullable": True,
        "not": {"type": "object"},
    }
    assert schemas["NullableApiError"]["oneOf"] == [
        {"$ref": "#/components/schemas/ApiError"},
        {"$ref": "#/components/schemas/NullOnly"},
    ]
    for name in ("SummaryResponse", "InsightResponse", "RecommendationResponse"):
        assert schemas[name]["properties"]["error"] == {
            "$ref": "#/components/schemas/NullableApiError"
        }


def test_error_envelope_data_rejects_object_payload():
    schemas = load_contract()["components"]["schemas"]

    assert schemas["ErrorResponse"]["properties"]["data"] == {
        "$ref": "#/components/schemas/NullOnly"
    }


def test_canonical_v1_enforces_lexical_customer_id_and_single_rank_one_recommendation():
    contract = load_contract()
    customer_id = contract["components"]["parameters"]["CustomerId"]["schema"]
    assert customer_id["type"] == "string"
    assert customer_id["pattern"] == r"^[1-9][0-9]*$"

    recommendations = contract["components"]["schemas"]["RecommendationData"]["properties"]["recommendations"]
    rank = contract["components"]["schemas"]["Recommendation"]["properties"]["rank"]
    assert recommendations["minItems"] == 1
    assert recommendations["maxItems"] == 1
    assert rank["enum"] == [1]


def test_canonical_v1_examples_recalculate_rfm_score_and_use_excluded_fallback_persona():
    contract = load_contract()
    ruleset = load_rules()
    example_names = (
        "MatchedSummary",
        "ChurnRiskSummary",
        "FallbackSummary",
        "MatchedInsight",
        "FallbackInsight",
    )

    for name in example_names:
        score = example(contract, name)["data"]["score"]
        assert score["score_basis"] == "RFM_ONLY"
        assert score["engagement_score"] is None
        assert score["customer_score"] == expected_customer_score(score)

    fallback = example(contract, "FallbackRecommendations")["data"]["recommendations"][0]
    fallback_persona = fallback["evidence"]["segment"]
    active_personas = {rule["persona"] for rule in ruleset["rules"]}
    excluded_personas = {item["persona"] for item in ruleset["excluded_personas"]}
    assert fallback_persona == "New Customer"
    assert fallback_persona in excluded_personas
    assert fallback_persona not in active_personas
    assert fallback["evidence"]["outcome"] == "NO_ELIGIBLE_RULE_MATCHED"
    assert fallback["evidence"]["detail"] == ruleset["fallback"]["evidence"]["detail"]
