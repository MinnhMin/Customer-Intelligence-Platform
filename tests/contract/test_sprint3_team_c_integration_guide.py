import re
from pathlib import Path

import yaml

import pytest

# Integration guide against the published contract.
pytestmark = pytest.mark.integration_api


ROOT = Path(__file__).parents[2]
GUIDE = ROOT / "docs" / "sprint3" / "vuong020304" / "team_c_integration_guide_v1.md"
API_GUIDE = ROOT / "docs" / "sprint3" / "minh" / "customer_intelligence_api_usage_v1.md"
CONTRACT_README = ROOT / "team-c-api-contract" / "README.md"
ALIGNMENT = ROOT / "docs" / "sprint3" / "vuong020304" / "team_c_api_contract_alignment.md"
CONTEXT = ROOT / "team-c-api-contract" / "CONTEXT.md"
CONTRACT = ROOT / "team-c-api-contract" / "openapi.yaml"
# The hostname the deployment actually serves, taken from the repo's Caddyfile. Note what
# this is not: the hosted smoke receipt deliberately does not record the origin it called
# ("entrypoint: public HTTPS origin supplied at run time; deliberately not recorded"), so
# no receipt names this host. Config is the source of truth here, not a probe.
HOSTED_BASE_URL = "https://customer-intelligence.duckdns.org"
# Both Render demo hosts. Sprint 2 shipped one, Sprint 3 moved to the second, and the
# runtime has since moved to EC2. Neither may reappear in a guide a consumer follows.
LEGACY_HOSTED_BASE_URLS = (
    "https://customer-intelligence-api-demo.onrender.com",
    "https://customer-intelligence-api-demo-lufj.onrender.com",
)

REQUIRED_ROUTES = ("/v1/customer/{id}/summary", "/v1/customer/{id}/recommendation")
OPTIONAL_ROUTES = ("/v1/customer/{id}/insight",)

REQUIRED_SECTIONS = (
    "## 1. Định danh",
    "## 2. Bản đồ tài liệu",
    "## 3. Quickstart",
    "## 4. Endpoint và phạm vi đợt đầu",
    "## 5. Authentication",
    "## 6. Timeout và retry",
    "## 7. Error handling",
    "## 8. Luồng hiển thị trong AI Concierge",
    "## 9. Fixture nghiệm thu",
    "## 10. Checklist Team C xác nhận",
    "## 11. Giới hạn đã biết",
)


def _contract():
    return yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))


def _guide():
    return GUIDE.read_text(encoding="utf-8")


def _resolve(contract, ref):
    node = contract
    for part in ref.removeprefix("#/").split("/"):
        node = node[part]
    return node


def _status_to_error_code(contract):
    """(route, HTTP status) -> error code, resolved from the canonical contract."""
    mapping = {}
    for route, operations in contract["paths"].items():
        for status, response in operations["get"]["responses"].items():
            if "$ref" not in response:
                continue
            body = _resolve(contract, response["$ref"])
            for example in body["content"]["application/json"]["examples"].values():
                value = _resolve(contract, example["$ref"])["value"]
                mapping[(route, status)] = value["error"]["code"]
    return mapping


def test_guide_has_every_required_section():
    text = _guide()
    for section in REQUIRED_SECTIONS:
        assert section in text, f"Guide thiếu mục {section}"


def test_guide_covers_every_route_declared_in_contract():
    text = _guide()
    contract = _contract()

    assert set(REQUIRED_ROUTES) | set(OPTIONAL_ROUTES) == set(contract["paths"]), (
        "Contract đổi tập route; cập nhật Guide và hằng số trong test này"
    )
    for route in contract["paths"]:
        assert route in text, f"Guide thiếu route {route}"


def test_guide_marks_first_wave_scope_per_route():
    lines = [line for line in _guide().splitlines() if "|" in line]

    for route in REQUIRED_ROUTES:
        rows = [line for line in lines if route in line]
        assert rows, f"Guide thiếu dòng bảng cho {route}"
        assert any(
            "Bắt buộc" in row and "Không bắt buộc" not in row for row in rows
        ), f"{route} phải được đánh dấu Bắt buộc trong đợt đầu"

    for route in OPTIONAL_ROUTES:
        rows = [line for line in lines if route in line]
        assert rows, f"Guide thiếu dòng bảng cho {route}"
        assert any("Không bắt buộc" in row for row in rows), (
            f"{route} phải được đánh dấu Không bắt buộc trong đợt đầu"
        )


def test_guide_maps_every_http_status_to_its_contract_error_code():
    lines = _guide().splitlines()

    for (route, status), code in _status_to_error_code(_contract()).items():
        assert any(
            f"`{status}`" in line and f"`{code}`" in line for line in lines
        ), f"Guide không ánh xạ {status} -> {code} (route {route}) trên cùng một dòng"


def test_guide_presents_fallback_as_success_not_error():
    text = _guide()
    for value in ("SYSTEM_FALLBACK", "GENERAL_OFFER", "Ưu đãi phổ thông"):
        assert value in text, f"Guide thiếu {value}"

    assert "response thành công" in text
    assert "hiển thị như lỗi" in text

    error_section = text.split("## 7. Error handling")[1].split("## 8.")[0]
    assert "NO_ELIGIBLE_RULE_MATCHED" not in error_section, (
        "Fallback là response 200; nó không được nằm trong bảng error handling"
    )
    assert "trạng thái unavailable" in error_section
    assert "không render recommendation" in error_section
    assert "fallback tĩnh" not in error_section


def test_guide_limits_envelope_claim_to_data_endpoints():
    text = _guide()
    assert "ba data endpoint" in text
    assert "/v1/openapi.json" in text
    assert "/v1/docs" in text
    assert "ngoài envelope" in text


def test_guide_states_identity_field_boundary():
    text = _guide()
    for value in ("customer_id", "display_name", "^[1-9][0-9]*$"):
        assert value in text, f"Guide thiếu {value}"


def test_guide_states_agreed_timeout_and_retry_policy():
    text = _guide()
    for value in ("5 giây", "502/503/504", "tối đa 2 lần"):
        assert value in text, f"Guide thiếu chính sách {value}"


def test_guide_links_canonical_sources_instead_of_duplicating_them():
    text = _guide()
    assert "customer-intelligence-api-v1.0" in text
    assert "../minh/customer_intelligence_api_usage_v1.md" in text
    assert "../../../team-c-api-contract/openapi.yaml" in text


def test_v1_guides_use_the_current_hosted_base_url():
    """Both consumer-facing guides point at the host that is actually serving.

    A guide that still names a retired demo host sends a consumer to the wrong runtime,
    which is worse than naming no host at all.
    """
    for path in (GUIDE, API_GUIDE):
        text = path.read_text(encoding="utf-8")
        assert HOSTED_BASE_URL in text, f"Thiếu hosted base URL hiện hành trong {path}"
        for legacy in LEGACY_HOSTED_BASE_URLS:
            assert legacy not in text, f"Còn host cũ {legacy} trong {path}"


def test_guide_preserves_the_historical_render_probe_as_historical():
    """The old Render probe is evidence of that demo, never the current EC2 runtime."""
    text = _guide()
    assert "Bằng chứng lịch sử, đo trên host demo Render cũ" in text
    for status in (
        "summary=200",
        "insight=200",
        "recommendation=200",
        "invalid=400",
        "not-found=404",
        "docs=200",
        "openapi=200",
    ):
        assert status in text, f"Guide thiếu hosted smoke status {status}"


def test_prism_internal_error_command_is_documented_in_both_team_guides():
    command = 'Prefer: code=500, example=internal_error'
    for path in (CONTRACT_README, GUIDE):
        text = path.read_text(encoding="utf-8")
        assert command in text, f"Thiếu Prism 500 command trong {path}"
        assert "INTERNAL_ERROR" in text, f"Thiếu INTERNAL_ERROR trong {path}"


def test_contract_readme_forbids_retrying_all_non_retryable_statuses():
    text = CONTRACT_README.read_text(encoding="utf-8")
    assert "Không retry `400`, `401`, `404`, `409`, `500`, `503`" in text


def test_v1_guides_document_approved_operational_boundaries():
    guide = _guide()
    api_guide = API_GUIDE.read_text(encoding="utf-8")
    alignment = ALIGNMENT.read_text(encoding="utf-8")

    for text in (guide, api_guide):
        normalized = " ".join(text.lower().split())
        assert "5 giây" in normalized
        assert "--max-time 90" in normalized
        assert "chỉ dùng cho operational smoke hoặc manual probe" in normalized
        assert "502/503/504" in normalized
        assert "ngoài application contract" in normalized
        assert "`meta` là nguồn canonical" in normalized
        assert "không render response như thành công" in normalized
        assert "không log `display_name`" in normalized
        assert "request_id" in normalized

    assert "chính xác một recommendation" in guide
    assert "`rank = 1`" in guide
    assert "tăng dần" not in guide
    alignment_normalized = " ".join(alignment.lower().split())
    for value in (
        "502/503/504",
        "ngoài application contract",
        "không phải response do openapi v1 khai báo",
        "chính xác một item với `rank = 1`",
        "`meta` là nguồn canonical",
        "không log `display_name`",
        "insight` chủ đích phụ thuộc recommendation dataset",
        "snapshot nhất quán",
    ):
        assert value in alignment_normalized


def test_team_c_documents_define_the_display_name_llm_boundary():
    required = (
        "UI structured",
        "prompt",
        "`ToolResult`",
        "model trace",
        "redaction",
        "retention",
    )

    for path in (GUIDE, API_GUIDE, ALIGNMENT, CONTEXT):
        text = path.read_text(encoding="utf-8")
        for value in required:
            assert value in text, f"{path} thiếu quy định display_name: {value}"


def test_every_relative_link_in_guide_resolves():
    for target in re.findall(r"\]\(([^)]+)\)", _guide()):
        if target.startswith(("#", "http://", "https://")):
            continue
        assert (GUIDE.parent / target).exists(), f"Link hỏng: {target}"
