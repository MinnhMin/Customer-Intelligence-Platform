from pathlib import Path

import yaml


ROOT = Path(__file__).parents[2]
CONTRACT = ROOT / "team-c-api-contract" / "openapi.yaml"


def load_contract():
    return yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))


def test_team_c_mock_exposes_only_requested_routes_and_rfm_preview():
    contract = load_contract()

    assert set(contract["paths"]) == {
        "/v1/customer/{id}/summary",
        "/v1/customer/{id}/recommendation",
    }
    assert "score_scale" in contract["components"]["schemas"]["ScoreSummary"]["properties"]
    summary_examples = contract["paths"]["/v1/customer/{id}/summary"]["get"]["responses"]["200"]["content"]["application/json"]["examples"]
    assert {"matched", "low_tier", "fallback"} <= set(summary_examples)


def test_team_c_mock_documents_preview_boundary_without_invalid_new_customer_rule():
    context = (ROOT / "team-c-api-contract" / "CONTEXT.md").read_text(encoding="utf-8")

    assert "experimental" in context.lower()
    assert "production" in context.lower()
    assert "booking_count = 0" in context
    assert "không đồng nghĩa customer chưa từng đặt phòng" in context
