from pathlib import Path

import yaml

import pytest

# Team C mock contract and examples.
pytestmark = pytest.mark.integration_api


ROOT = Path(__file__).parents[2]
CONTRACT = ROOT / "team-c-api-contract" / "openapi.yaml"
MINUTES = ROOT / "docs" / "sprint3" / "vuong020304" / "team_c_api_contract_alignment.md"
API_CONTRACT_DOC = ROOT / "docs" / "sprint3" / "vuong020304" / "customer_intelligence_api_contract_v1.md"


def load_contract():
    return yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))


def test_team_c_mock_exposes_sprint3_routes_and_rfm_contract():
    contract = load_contract()

    assert set(contract["paths"]) == {
        "/v1/customer/{id}/summary",
        "/v1/customer/{id}/insight",
        "/v1/customer/{id}/recommendation",
    }
    schemas = contract["components"]["schemas"]
    assert schemas["ScoreSummary"]["properties"]["customer_score"]["minimum"] == 0
    assert schemas["ScoreSummary"]["properties"]["customer_score"]["maximum"] == 100
    assert schemas["ScoreSummary"]["properties"]["score_basis"]["enum"] == ["RFM_ONLY"]

    for path, expected_examples in {
        "/v1/customer/{id}/summary": {"matched", "churn_risk", "fallback"},
        "/v1/customer/{id}/insight": {"matched", "fallback"},
        "/v1/customer/{id}/recommendation": {"matched", "churn_risk", "fallback"},
    }.items():
        examples = contract["paths"][path]["get"]["responses"]["200"]["content"]["application/json"]["examples"]
        assert expected_examples <= set(examples)
    assert "/v1/customer/{id}/insight" in contract["paths"]


def test_team_c_mock_uses_sprint3_envelope_and_versioned_metadata():
    contract = load_contract()
    expected_data_schemas = {
        "/v1/customer/{id}/summary": "SummaryResponse",
        "/v1/customer/{id}/insight": "InsightResponse",
        "/v1/customer/{id}/recommendation": "RecommendationResponse",
    }
    for path, schema_name in expected_data_schemas.items():
        response = contract["paths"][path]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
        assert response["$ref"] == f"#/components/schemas/{schema_name}"
        assert set(schemas := contract["components"]["schemas"][schema_name]["properties"]) >= {"data", "meta", "error"}
        assert schemas["meta"]["$ref"] == "#/components/schemas/Meta"
        assert schemas["error"]["$ref"] == "#/components/schemas/NullableApiError"

    meta = contract["components"]["schemas"]["Meta"]["required"]
    assert set(meta) >= {"as_of_date", "data_version", "rule_version"}
    assert contract["security"] == [{"XApiKey": []}]
    assert contract["components"]["securitySchemes"]["XApiKey"]["name"] == "X-API-Key"


def test_team_c_mock_declares_v1_error_statuses_and_request_id():
    contract = load_contract()

    for path in contract["paths"]:
        responses = contract["paths"][path]["get"]["responses"]
        assert {"200", "400", "401", "404", "409", "500", "503"} <= set(responses)
        assert responses["400"]["$ref"] == "#/components/responses/InvalidCustomerId"
        assert responses["401"]["$ref"] == "#/components/responses/ApiKeyInvalid"
        assert responses["404"]["$ref"] == "#/components/responses/CustomerNotFound"
        assert responses["409"]["$ref"] == "#/components/responses/DataNotReady"
        assert responses["500"]["$ref"] == "#/components/responses/InternalError"
        assert responses["503"]["$ref"] == "#/components/responses/ApiAuthNotConfigured"

    error = contract["components"]["schemas"]["ApiError"]
    assert {"code", "message", "request_id"} <= set(error["required"])
    assert "customer_id" in error["properties"]


def test_team_c_mock_matches_active_ruleset_and_snapshot_versions():
    contract = load_contract()
    examples = contract["components"]["examples"]

    for name in (
        "MatchedSummary",
        "ChurnRiskSummary",
        "FallbackSummary",
        "MatchedInsight",
        "FallbackInsight",
        "MatchedRecommendations",
        "ChurnRiskRecommendations",
        "FallbackRecommendations",
    ):
        value = examples[name]["value"]
        assert value["meta"]["data_version"] == "sprint1"
        assert value["meta"]["rule_version"] == "1.0"

    for name in (
        "MatchedSummary",
        "ChurnRiskSummary",
        "FallbackSummary",
        "MatchedInsight",
        "FallbackInsight",
        "MatchedRecommendations",
        "ChurnRiskRecommendations",
        "FallbackRecommendations",
    ):
        data = examples[name]["value"]["data"]
        if "rule_version" in data:
            assert data["rule_version"] == "1.0"
        if "primary_recommendation" in data:
            assert data["primary_recommendation"]["rule_version"] == "1.0"
        if "recommendations" in data:
            assert data["recommendations"][0]["rule_version"] == "1.0"


def test_team_c_recommendation_examples_include_required_data_fields():
    contract = load_contract()
    required = set(contract["components"]["schemas"]["RecommendationData"]["required"])

    for name in (
        "MatchedRecommendations",
        "ChurnRiskRecommendations",
        "FallbackRecommendations",
    ):
        data = contract["components"]["examples"][name]["value"]["data"]
        assert required <= set(data), f"{name} thiếu field trong data: {required - set(data)}"


def test_team_c_mock_declares_named_error_examples_and_fallback_detail():
    contract = load_contract()
    responses = contract["components"]["responses"]

    for response_name, example_name in {
        "InvalidCustomerId": "invalid_customer_id",
        "CustomerNotFound": "customer_not_found",
        "DataNotReady": "data_not_ready",
        "InternalError": "internal_error",
        "ApiKeyInvalid": "api_key_invalid",
        "ApiAuthNotConfigured": "api_auth_not_configured",
    }.items():
        content = responses[response_name]["content"]["application/json"]
        assert example_name in content["examples"]

    evidence = contract["components"]["schemas"]["RecommendationEvidence"]
    assert "detail" in evidence["required"]
    assert evidence["properties"]["detail"]["type"] == "string"
    fallback = contract["components"]["examples"]["FallbackRecommendations"]["value"]
    assert fallback["data"]["recommendations"][0]["evidence"]["detail"]


def test_team_c_mock_enforces_six_segments_and_single_rank_one_recommendation():
    contract = load_contract()
    schemas = contract["components"]["schemas"]

    assert schemas["SegmentSummary"]["properties"]["value"]["enum"] == [
        "VIP",
        "High Value",
        "Potential",
        "New Customer",
        "Inactive",
        "Churn Risk",
    ]
    recommendations = schemas["RecommendationData"]["properties"]["recommendations"]
    assert recommendations["maxItems"] == 1
    assert schemas["Recommendation"]["properties"]["rank"]["enum"] == [1]


def test_team_c_mock_examples_follow_rfm_only_formula():
    contract = load_contract()
    examples = contract["components"]["examples"]

    for name in ("MatchedSummary", "ChurnRiskSummary", "FallbackSummary", "MatchedInsight", "FallbackInsight"):
        score = examples[name]["value"]["data"]["score"]
        raw = score["recency_score"] + score["frequency_score"] + score["monetary_score"]
        expected = round((raw - 3) * 100 / 12)
        assert score["customer_score"] == expected

    assert examples["FallbackRecommendations"]["value"]["data"]["recommendations"][0]["evidence"]["segment"] == "New Customer"


def test_team_c_summary_includes_reduced_profile_display_name():
    contract = load_contract()
    summary = contract["components"]["schemas"]["SummaryData"]

    assert "display_name" in summary["required"]
    assert summary["properties"]["display_name"]["type"] == "string"
    for name in ("MatchedSummary", "ChurnRiskSummary", "FallbackSummary"):
        assert contract["components"]["examples"][name]["value"]["data"]["display_name"]


def test_team_c_mock_documents_team_c_scope_and_sprint3_contract():
    context = (ROOT / "team-c-api-contract" / "CONTEXT.md").read_text(encoding="utf-8")
    readme = (ROOT / "team-c-api-contract" / "README.md").read_text(encoding="utf-8")

    for text in (context, readme):
        assert "{data, meta, error}" in text
        normalized = text.lower()
        assert "x-api-key" in normalized
        assert "team_a_api_key" in normalized
        assert "/v1/customer/{id}/summary" in text
        assert "/v1/customer/{id}/recommendation" in text
        assert "SYSTEM_FALLBACK" in text
        assert "NO_ELIGIBLE_RULE_MATCHED" in text

    assert "team c chỉ tích hợp" in context.lower()
    assert "summary" in context.lower()
    assert "recommendation" in context.lower()
    assert "/v1/customer/{id}/insight" in context
    assert "customer_score" in context
    assert "RFM_ONLY" in context
    assert "sprint2-score-v1" not in context
    assert "recommendation-strategy-v1.0" not in context
    assert '"data_version": "sprint1"' in readme
    assert '"rule_version": "1.0"' in readme


def test_team_c_api_contract_document_matches_mock_metadata_and_summary_shape():
    text = API_CONTRACT_DOC.read_text(encoding="utf-8")

    assert "display_name" in text
    assert '"data_version": "sprint1"' in text
    assert '"rule_version": "1.0"' in text
    assert "recommendation-strategy-v1.0" not in text


def test_team_c_mock_documents_preview_boundary_without_invalid_new_customer_rule():
    context = (ROOT / "team-c-api-contract" / "CONTEXT.md").read_text(encoding="utf-8")
    normalized = " ".join(context.lower().split())

    assert "preview" in normalized
    assert "production" in normalized
    assert "booking_count = 0" in context
    assert "không đồng nghĩa customer chưa từng đặt phòng" in normalized


def test_team_c_alignment_minutes_record_confirmed_scope_and_inbound_auth():
    text = MINUTES.read_text(encoding="utf-8")

    normalized = " ".join(text.lower().split())
    assert "phạm vi team c xác nhận" in normalized
    assert "chỉ tích hợp `summary` và `recommendation`" in normalized
    assert "GET /v1/customer/{id}/summary" in text
    assert "GET /v1/customer/{id}/recommendation" in text
    assert "GET /v1/customer/{id}/insight" in text
    assert "x-api-key" in normalized
    assert "customer_intelligence_api_key" in normalized
    assert "customer-intelligence-api-v1.0" in text
    assert "owner" in normalized
    assert "hạn xử lý" in normalized
    assert "s3-anl-03" in normalized
    assert "s3-int-02" in normalized
