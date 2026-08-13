"""Contract tests for the S3-ANL-01 Customer Intelligence API v1 draft.

These tests pin the *draft contract* (OpenAPI + spec + gaps docs). They do not
exercise a running API: the v1 runtime is S3-ANL-02 and does not exist yet.

Rule, fallback and offer values are cross-checked against S3-C360-02
(`docs/sprint3/vuong020304/recommendation_rules_v1.yaml`), which is the source of
truth. The Team C mock is preview-only and is never used as an expectation here.
"""

from pathlib import Path
from string import Formatter

import pytest
import yaml


ROOT = Path(__file__).parents[2]
OPENAPI = ROOT / "docs" / "sprint3" / "minh" / "customer_intelligence_api_v1_draft.yaml"
SPEC = ROOT / "docs" / "sprint3" / "minh" / "customer_intelligence_api_v1_draft.md"
GAPS = ROOT / "docs" / "sprint3" / "minh" / "customer_intelligence_api_contract_gaps_draft.md"
RULES_YAML = ROOT / "docs" / "sprint3" / "vuong020304" / "recommendation_rules_v1.yaml"

PATHS = {
    "/v1/customer/{id}/summary",
    "/v1/customer/{id}/insight",
    "/v1/customer/{id}/recommendation",
}
ERROR_CODES = ["INVALID_CUSTOMER_ID", "CUSTOMER_NOT_FOUND", "SCORE_NOT_READY", "INTERNAL_ERROR"]
OFFICIAL_SEGMENTS = ["VIP", "High Value", "Potential", "New Customer", "Inactive", "Churn Risk"]
PII_FIELDS = {"email", "phone", "birthday", "birth_date", "date_of_birth", "phone_number", "mobile"}


@pytest.fixture(scope="module")
def contract() -> dict:
    return yaml.safe_load(OPENAPI.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def ruleset() -> dict:
    return yaml.safe_load(RULES_YAML.read_text(encoding="utf-8"))


def resolve(contract: dict, ref: str):
    node = contract
    for part in ref.lstrip("#/").split("/"):
        node = node[part]
    return node


def example_value(contract: dict, name: str) -> dict:
    return resolve(contract, f"#/components/examples/{name}")["value"]


def schema(contract: dict, name: str) -> dict:
    return contract["components"]["schemas"][name]


def walk(node, path="$"):
    """Yield (json-path, key, value) for every mapping entry in the document."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield path, key, value
            yield from walk(value, f"{path}.{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from walk(value, f"{path}[{index}]")


def render(template: str, context: dict) -> str:
    """Render an explanation_template the way the contract describes it.

    Placeholders such as `{recommendation.title}` are contract names, not Python
    attribute access, so they are substituted literally.
    """
    rendered = template
    for _, field_name, _, _ in Formatter().parse(template):
        if field_name:
            rendered = rendered.replace("{" + field_name + "}", str(context[field_name]))
    return rendered


# --------------------------------------------------------------------------- #
# Versioned routes, path validation, status codes
# --------------------------------------------------------------------------- #


def test_openapi_draft_declares_the_three_versioned_endpoints(contract):
    assert set(contract["paths"]) == PATHS
    assert contract["info"]["x-spec-version"] == "sprint3-customer-intelligence-api-v1-draft"
    assert contract["info"]["x-task"] == "S3-ANL-01"
    assert "DRAFT" in contract["info"]["x-status"]

    for path in PATHS:
        assert set(contract["paths"][path]) == {"get"}


def test_server_urls_never_repeat_the_version_prefix_already_in_the_paths(contract):
    """`/v1` lives in the paths, so a server URL carrying it would yield /v1/v1/..."""
    servers = contract["servers"]

    assert servers
    for server in servers:
        url = server["url"]
        assert "/v1" not in url, f"server url {url} duplicates the /v1 path prefix"
        assert not url.endswith("/"), f"server url {url} must not end with a slash"

    composed = f"{servers[-1]['url']}/v1/customer/1001/summary"
    assert composed == "http://localhost:8000/v1/customer/1001/summary"


def test_customer_id_is_a_canonical_positive_integer(contract):
    parameter = contract["components"]["parameters"]["CustomerId"]

    assert parameter["in"] == "path"
    assert parameter["required"] is True
    assert parameter["schema"]["type"] == "integer"
    assert parameter["schema"]["minimum"] == 1
    assert "INVALID_CUSTOMER_ID" in parameter["description"]
    assert "CUSTOMER_NOT_FOUND" in parameter["description"]

    for path in PATHS:
        assert contract["paths"][path]["get"]["parameters"] == [
            {"$ref": "#/components/parameters/CustomerId"}
        ]


def test_every_endpoint_declares_the_minimum_error_status_codes_and_no_422(contract):
    expected = {
        "400": "#/components/responses/InvalidCustomerId",
        "404": "#/components/responses/CustomerNotFound",
        "409": "#/components/responses/ScoreNotReady",
        "500": "#/components/responses/InternalError",
    }

    for path in PATHS:
        responses = contract["paths"][path]["get"]["responses"]
        assert set(responses) == {"200", *expected}
        for status, ref in expected.items():
            assert responses[status]["$ref"] == ref
        assert "422" not in responses


def test_error_examples_exist_for_each_documented_error_code(contract):
    documented = {}
    for name in ("InvalidCustomerId", "CustomerNotFound", "ScoreNotReady", "InternalError"):
        examples = contract["components"]["responses"][name]["content"]["application/json"]["examples"]
        assert len(examples) == 1
        value = next(iter(examples.values()))["value"]
        documented[value["code"]] = value

    assert set(documented) == set(ERROR_CODES)
    for value in documented.values():
        assert value["success"] is False
        assert value["data"] is None
        assert value["request_id"]
        assert value["message"]


# --------------------------------------------------------------------------- #
# Envelope + metadata placement
# --------------------------------------------------------------------------- #


def test_success_envelope_is_success_message_request_id_data(contract):
    for name in ("SummaryResponse", "InsightResponse", "RecommendationResponse"):
        envelope = schema(contract, name)
        assert envelope["required"] == ["success", "message", "request_id", "data"]
        assert envelope["properties"]["success"]["enum"] == [True]
        assert envelope["properties"]["request_id"]["$ref"] == "#/components/schemas/RequestId"


def test_error_envelope_carries_code_message_request_id_and_null_data(contract):
    error = schema(contract, "ErrorResponse")

    assert error["required"] == ["success", "code", "message", "request_id", "data"]
    assert error["properties"]["success"]["enum"] == [False]
    assert error["properties"]["code"]["enum"] == ERROR_CODES
    assert error["properties"]["data"]["nullable"] is True
    assert error["properties"]["data"]["enum"] == [None]


def test_metadata_versions_sit_where_the_spec_says_they_sit(contract):
    summary = schema(contract, "SummaryData")
    insight = schema(contract, "InsightData")
    recommendation = schema(contract, "RecommendationData")

    # request_id is on the envelope, never inside data.
    for data_schema in (summary, insight, recommendation):
        assert "request_id" not in data_schema["properties"]
        assert "as_of_date" in data_schema["required"]
        assert "data_version" in data_schema["required"]

    # formula_version travels with the score block.
    assert "formula_version" in schema(contract, "SummaryScore")["required"]
    assert "formula_version" in schema(contract, "InsightScore")["required"]

    # rule_version at data level = recommendation ruleset; insight has none.
    assert "rule_version" in summary["required"]
    assert "rule_version" in recommendation["required"]
    assert "rule_version" not in insight["properties"]
    assert "rule_version" in schema(contract, "SegmentBlock")["required"]


# --------------------------------------------------------------------------- #
# Endpoint schemas
# --------------------------------------------------------------------------- #


def test_summary_schema_has_the_required_fields_and_no_rfm_breakdown(contract):
    summary = schema(contract, "SummaryData")

    assert summary["required"] == [
        "customer_id",
        "display_name",
        "segment",
        "score",
        "favorite_hotel",
        "last_booking_date",
        "primary_recommendation",
        "explanation",
        "as_of_date",
        "data_version",
        "rule_version",
    ]
    for breakdown in ("recency_score", "frequency_score", "monetary_score", "engagement_score"):
        assert breakdown not in summary["properties"]

    assert schema(contract, "SummaryScore")["properties"]["customer_score"]["maximum"] == 100
    assert schema(contract, "SummaryScore")["properties"]["score_scale"]["enum"] == ["0..100"]
    assert set(schema(contract, "PrimaryRecommendation")["required"]) == {
        "code",
        "title",
        "rule_id",
        "rule_version",
        "explanation",
    }
    assert set(schema(contract, "FavoriteHotel")["required"]) == {"hotel_id", "location"}


def test_insight_schema_pins_rfm_only_scope_without_an_engagement_proxy(contract):
    insight_score = schema(contract, "InsightScore")
    properties = insight_score["properties"]

    assert insight_score["required"] == [
        "recency_score",
        "frequency_score",
        "monetary_score",
        "engagement_score",
        "customer_score",
        "score_scale",
        "score_basis",
        "active_components",
        "formula_version",
    ]
    assert properties["engagement_score"]["nullable"] is True
    assert properties["engagement_score"]["enum"] == [None]
    assert properties["score_basis"]["enum"] == ["RFM_ONLY"]
    assert properties["active_components"]["items"]["enum"] == ["R", "F", "M"]
    for component in ("recency_score", "frequency_score", "monetary_score"):
        assert properties[component]["minimum"] == 1
        assert properties[component]["maximum"] == 5

    # No proxy field may sneak in under another name.
    for _, key, _ in walk(schema(contract, "InsightData")):
        assert "engagement" not in key.lower() or key == "engagement_score"

    features = schema(contract, "FeatureEvidence")
    assert set(features["required"]) == {
        "booking_count",
        "total_revenue",
        "avg_spending",
        "last_booking_date",
        "days_since_last_booking",
        "favorite_hotel",
    }


def test_insight_profile_block_exposes_only_non_sensitive_context(contract):
    profile = schema(contract, "ProfileBlock")

    assert set(profile["properties"]) == {"display_name", "gender", "nationality", "created_at"}
    assert profile["properties"]["display_name"]["nullable"] is True
    assert profile["properties"]["display_name"]["x-status"] == "CONDITIONAL_PII_APPROVAL"


def test_segment_block_uses_the_six_official_sprint2_segments(contract):
    segment = schema(contract, "SegmentBlock")

    assert segment["properties"]["code"]["enum"] == OFFICIAL_SEGMENTS
    assert set(segment["required"]) == {"code", "label", "rule_id", "rule_version", "explanation"}
    # Preview tiers from the Team C mock must not leak into the production enum.
    for preview_tier in ("GOLD", "SILVER", "BRONZE"):
        assert preview_tier not in segment["properties"]["code"]["enum"]


def test_recommendation_schema_ranks_offers_and_requires_rule_traceability(contract):
    data = schema(contract, "RecommendationData")
    item = schema(contract, "Recommendation")

    assert data["properties"]["recommendations"]["minItems"] == 1
    assert set(data["required"]) == {
        "customer_id",
        "recommendations",
        "as_of_date",
        "data_version",
        "rule_version",
    }
    assert set(item["required"]) == {
        "rank",
        "code",
        "title",
        "rule_id",
        "rule_version",
        "evidence",
        "explanation",
    }
    assert item["properties"]["rank"]["minimum"] == 1


def test_evidence_requires_snapshot_metadata_and_keeps_proposed_fields_optional(contract):
    evidence = schema(contract, "RecommendationEvidence")

    assert set(evidence["required"]) == {
        "outcome",
        "detail",
        "segment",
        "segmentation_rule_id",
        "segmentation_rule_version",
        "customer_score",
        "recency_score",
        "frequency_score",
        "monetary_score",
        "secondary_flags",
        "formula_version",
        "as_of_date",
        "data_version",
    }
    assert evidence["properties"]["outcome"]["enum"] == ["MATCHED", "NO_ELIGIBLE_RULE_MATCHED"]
    assert evidence["properties"]["segment"]["enum"] == OFFICIAL_SEGMENTS
    assert evidence["properties"]["secondary_flags"]["items"]["enum"] == ["VIP"]

    # matched_conditions / missing_features are proposals until S3-DATA-01 confirms.
    for proposed in ("matched_conditions", "missing_features"):
        assert proposed in evidence["properties"]
        assert proposed not in evidence["required"]
        assert evidence["properties"][proposed]["x-status"] == "PROPOSED"
    assert schema(contract, "MatchedCondition")["x-status"] == "PROPOSED"


# --------------------------------------------------------------------------- #
# Examples: rule match, fallback, cross-endpoint consistency
# --------------------------------------------------------------------------- #


def test_every_endpoint_documents_the_required_success_examples(contract):
    def example_names(path):
        return set(
            contract["paths"][path]["get"]["responses"]["200"]["content"]["application/json"]["examples"]
        )

    assert example_names("/v1/customer/{id}/summary") == {"rule_matched", "fallback"}
    assert example_names("/v1/customer/{id}/recommendation") == {"rule_matched", "fallback"}
    assert example_names("/v1/customer/{id}/insight") == {"rule_matched"}


def test_matched_example_comes_from_the_s3_c360_02_production_matrix(contract, ruleset):
    data = example_value(contract, "RecommendationRuleMatched")["data"]
    item = data["recommendations"][0]
    rule = next(r for r in ruleset["rules"] if r["rule_id"] == item["rule_id"])

    assert item["rank"] == 1
    assert item["code"] == rule["recommendation"]["code"]
    assert item["title"] == rule["recommendation"]["title"]
    assert item["rule_version"] == ruleset["version"] == data["rule_version"]
    assert item["evidence"]["outcome"] == "MATCHED"
    assert item["evidence"]["segment"] == rule["persona"]

    evidence = item["evidence"]
    assert item["explanation"] == render(
        rule["explanation_template"],
        {
            "recommendation.title": rule["recommendation"]["title"],
            "segment": evidence["segment"],
            "customer_score": evidence["customer_score"],
            "recency_score": evidence["recency_score"],
            "frequency_score": evidence["frequency_score"],
            "monetary_score": evidence["monetary_score"],
            "as_of_date": evidence["as_of_date"],
        },
    )
    assert "{" not in item["explanation"]


def test_fallback_examples_match_the_s3_c360_02_fallback_contract(contract, ruleset):
    fallback = ruleset["fallback"]
    data = example_value(contract, "RecommendationFallback")["data"]
    item = data["recommendations"][0]

    assert len(data["recommendations"]) == 1
    assert item["rule_id"] == fallback["rule_id"] == "SYSTEM_FALLBACK"
    assert item["rank"] == fallback["rank"] == 1
    assert item["rule_version"] == ruleset["version"] == data["rule_version"]
    assert item["code"] == fallback["recommendation"]["code"] == "GENERAL_OFFER"
    assert item["title"] == fallback["recommendation"]["title"] == "Ưu đãi phổ thông"
    assert item["evidence"]["outcome"] == fallback["evidence"]["outcome"] == "NO_ELIGIBLE_RULE_MATCHED"
    assert item["evidence"]["detail"] == fallback["evidence"]["detail"]
    assert item["explanation"] == fallback["explanation"]
    assert "{" not in item["explanation"]

    # The summary of the same customer must carry the identical fallback payload.
    summary = example_value(contract, "SummaryFallback")["data"]
    assert summary["customer_id"] == data["customer_id"]
    assert summary["primary_recommendation"] == {
        "code": item["code"],
        "title": item["title"],
        "rule_id": item["rule_id"],
        "rule_version": item["rule_version"],
        "explanation": item["explanation"],
    }


def test_fallback_example_uses_an_excluded_persona_rather_than_inventing_a_rule(contract, ruleset):
    data = example_value(contract, "RecommendationFallback")["data"]
    segment = data["recommendations"][0]["evidence"]["segment"]
    excluded = {item["persona"] for item in ruleset["excluded_personas"]}

    assert segment in excluded
    assert segment not in {rule["persona"] for rule in ruleset["rules"]}


def test_summary_reuses_the_rank_one_recommendation_without_rewriting_it(contract):
    summary = example_value(contract, "SummaryRuleMatched")["data"]
    recommendation = example_value(contract, "RecommendationRuleMatched")["data"]
    item = recommendation["recommendations"][0]

    assert summary["customer_id"] == recommendation["customer_id"]
    assert summary["primary_recommendation"]["rule_id"] == item["rule_id"]
    assert summary["primary_recommendation"]["code"] == item["code"]
    assert summary["primary_recommendation"]["title"] == item["title"]
    assert summary["primary_recommendation"]["rule_version"] == item["rule_version"]
    assert summary["primary_recommendation"]["explanation"] == item["explanation"]
    # The short summary explanation is the rendered explanation, not a new sentence.
    assert summary["explanation"] == item["explanation"]


def test_summary_insight_and_recommendation_examples_share_one_snapshot(contract):
    summary = example_value(contract, "SummaryRuleMatched")["data"]
    insight = example_value(contract, "InsightScored")["data"]
    evidence = example_value(contract, "RecommendationRuleMatched")["data"]["recommendations"][0]["evidence"]

    assert summary["customer_id"] == insight["customer_id"]
    for snapshot_field in ("as_of_date", "data_version"):
        assert summary[snapshot_field] == insight[snapshot_field] == evidence[snapshot_field]

    assert summary["score"]["customer_score"] == insight["score"]["customer_score"] == evidence["customer_score"]
    assert summary["score"]["formula_version"] == insight["score"]["formula_version"] == evidence["formula_version"]
    assert summary["segment"] == insight["segment"]
    assert summary["segment"]["code"] == evidence["segment"]
    assert summary["segment"]["rule_id"] == evidence["segmentation_rule_id"]
    assert summary["segment"]["rule_version"] == evidence["segmentation_rule_version"]


def test_insight_example_keeps_engagement_null_and_rfm_only_basis(contract):
    score = example_value(contract, "InsightScored")["data"]["score"]

    assert score["engagement_score"] is None
    assert score["score_basis"] == "RFM_ONLY"
    assert score["active_components"] == ["R", "F", "M"]
    assert score["score_scale"] == "0..100"
    assert 0 <= score["customer_score"] <= 100


def test_every_success_example_carries_request_id_and_version_metadata(contract):
    for name in (
        "SummaryRuleMatched",
        "SummaryFallback",
        "InsightScored",
        "RecommendationRuleMatched",
        "RecommendationFallback",
    ):
        value = example_value(contract, name)
        assert value["success"] is True
        assert value["request_id"]
        assert value["message"]

        data = value["data"]
        assert data["as_of_date"] and data["data_version"]
        if name.startswith("Insight"):
            assert data["score"]["formula_version"]
        else:
            assert data["rule_version"]


# --------------------------------------------------------------------------- #
# PII
# --------------------------------------------------------------------------- #


def test_no_schema_property_or_example_key_exposes_pii(contract):
    """email / phone / birthday must not appear as a key anywhere in the contract."""
    for path, key, _ in walk(contract):
        assert key.lower() not in PII_FIELDS, f"PII key {key} at {path}"


def test_no_example_value_leaks_an_email_or_phone_number(contract):
    examples = {
        "components.examples": contract["components"]["examples"],
        "components.responses": contract["components"]["responses"],
    }

    for root, node in examples.items():
        for path, key, value in walk(node, root):
            assert key.lower() not in PII_FIELDS, f"PII key {key} at {path}"
            if isinstance(value, str):
                assert "@" not in value, f"email-like value at {path}.{key}"
                digits = "".join(char for char in value if char.isdigit())
                is_identifier = key in {"request_id", "rule_id", "rule_version", "code"}
                is_timestamp = key.endswith(("_at", "_date"))
                assert is_identifier or is_timestamp or len(digits) < 9, (
                    f"phone-like value at {path}.{key}"
                )


# --------------------------------------------------------------------------- #
# Spec + gaps documents
# --------------------------------------------------------------------------- #


def normalized(path: Path) -> str:
    """Markdown wraps lines, so assertions run against whitespace-normalised text."""
    return " ".join(path.read_text(encoding="utf-8").split())


def test_spec_documents_versioning_compatibility_and_new_version_conditions():
    text = normalized(SPEC)

    assert "DRAFT — CHỜ REVIEW" in text
    assert "sprint3-customer-intelligence-api-v1-draft" in text
    for endpoint in (
        "GET /v1/customer/{id}/summary",
        "GET /v1/customer/{id}/insight",
        "GET /v1/customer/{id}/recommendation",
    ):
        assert endpoint in text
    assert "Quy tắc tương thích trong `/v1`" in text
    assert "Thay đổi tương thích ngược (giữ nguyên `/v1`)" in text
    assert "Thay đổi phá vỡ tương thích (bắt buộc tạo `/v2`)" in text
    assert "Khi nào tạo API version mới" in text
    assert "KHÔNG tạo API version mới" in text


def test_spec_pins_validation_errors_and_pii_policy():
    text = normalized(SPEC)

    assert "Canonical positive integer" in text
    for code in ERROR_CODES:
        assert code in text
    assert "Vì sao v1 draft không định nghĩa `422`" in text
    assert "`422` **không** được định nghĩa" in text
    assert "**Không bao giờ** trả `email`, `phone`, `birthday`" in text
    assert "**Không được tạo Engagement Score proxy**" in text


def test_spec_records_the_open_decisions_for_vuong_and_team_c():
    text = normalized(SPEC)

    for open_id in ("OPEN-01", "OPEN-02", "OPEN-03", "OPEN-04"):
        assert open_id in text
    assert "**Envelope v1**" in text
    assert "`data` / `meta` / `error`" in text
    assert "Team C có dùng `/insight` không" in text
    assert "matched_conditions" in text and "missing_features" in text
    assert "Timeout, retry an toàn, authentication" in text
    assert "không tự đánh dấu DONE" in text
    assert "**Chưa** đạt" in text


def test_gaps_document_compares_sprint2_api_team_c_mock_and_v1():
    text = normalized(GAPS)

    assert "S2 API" in text and "Mock C" in text and "v1 draft" in text
    for gap in ("GAP-01", "GAP-05", "GAP-11", "GAP-13", "GAP-14", "GAP-15", "GAP-20"):
        assert gap in text
    assert "Checklist review gửi Cao Đặng Quốc Vương" in text
    assert "Checklist review gửi Team C" in text
    assert "GENERAL_OFFER" in text and "NO_SPECIALIZED_OFFER" in text
    assert "preview" in text.lower()
    assert "Không gap nào trong tài liệu này được coi là đã chốt" in text
