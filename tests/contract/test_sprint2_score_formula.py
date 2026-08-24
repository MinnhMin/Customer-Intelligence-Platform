from pathlib import Path

import pytest

# Approved RFM formula and its test vectors.
pytestmark = pytest.mark.core_dq


ROOT = Path(__file__).parents[2]
FORMULA = ROOT / "docs" / "sprint2" / "minh" / "score_formula.md"


def test_score_formula_approves_rfm_only_scope_change():
    text = FORMULA.read_text(encoding="utf-8")

    assert "APPROVED DRAFT" in text
    assert "sprint2-score-rfm-v1" in text
    assert 'score_basis = "RFM_ONLY"' in text
    assert "engagement_score = null" in text
    assert 'active_components = ["R", "F", "M"]' in text
    assert "ROUND_HALF_UP" in text
    assert "run_id" in text
    assert "reasons" in text
    assert "Engagement" in text and "deferred" in text


def test_score_formula_documents_rfm_test_vectors():
    text = FORMULA.read_text(encoding="utf-8")

    assert "customer_id = 1001" in text or '"customer_id": 1001' in text
    assert "customer_score = 83" in text
    assert "customer_score = 0" in text
