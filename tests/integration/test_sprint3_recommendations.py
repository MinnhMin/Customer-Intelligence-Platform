import json
import os
from datetime import date
from pathlib import Path

import httpx
import pytest
import yaml

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.pipelines.sprint1 import run_sprint1
from customer_intelligence.pipelines.sprint2 import (
    run_sprint2_prevalidation,
    run_sprint2_score_dataset,
    run_sprint2_scoring,
    run_sprint2_segmentation,
)
from customer_intelligence.pipelines.sprint3 import (
    canonical_v1_fingerprint,
    run_sprint3_recommendations,
)
from customer_intelligence.recommendations import RuleProcessor
from customer_intelligence.storage.snapshots import checksum_file

# Recommendation pipeline: lineage, quarantine, reproducibility.
pytestmark = [pytest.mark.core_dq, pytest.mark.integration_api]


ROOT = Path(__file__).parents[2]
RULES_YAML = ROOT / "docs" / "sprint3" / "vuong020304" / "recommendation_rules_v1.yaml"
RULES_JSON = ROOT / "docs" / "sprint3" / "vuong020304" / "recommendation_rules_v1.json"


def fixture_transport(request: httpx.Request) -> httpx.Response:
    name = request.url.path.rsplit("/", 1)[-1] + ".json"
    payload = json.loads((ROOT / "team-b-api-contract" / "mock-data" / name).read_text(encoding="utf-8"))
    return httpx.Response(200, json=payload, request=request)


@pytest.fixture
def snapshot(tmp_path):
    """Run Sprint 1 and Sprint 2 so Sprint 3 reads only published artifacts."""
    transport = httpx.MockTransport(fixture_transport)
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            sprint1 = run_sprint1(
                client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23),
            )
    source_run_id = sprint1["run_id"]
    prevalidation = run_sprint2_prevalidation(source_run_id, tmp_path / "output", tmp_path / "reports")
    scoring = run_sprint2_scoring(
        source_run_id, prevalidation["run_id"], tmp_path / "output", tmp_path / "reports",
    )
    segmentation = run_sprint2_segmentation(
        source_run_id, prevalidation["run_id"], tmp_path / "output", tmp_path / "reports",
    )
    score_dataset = run_sprint2_score_dataset(
        source_run_id,
        prevalidation["run_id"],
        scoring["run_id"],
        segmentation["run_id"],
        tmp_path / "output",
        tmp_path / "reports",
    )
    return {
        "source_run_id": source_run_id,
        "prevalidation_run_id": prevalidation["run_id"],
        "score_dataset_run_id": score_dataset["run_id"],
        "output_dir": tmp_path / "output",
        "report_dir": tmp_path / "reports",
    }


def run(snapshot, rules_path=RULES_YAML):
    return run_sprint3_recommendations(
        snapshot["source_run_id"],
        snapshot["score_dataset_run_id"],
        rules_path,
        snapshot["output_dir"],
        snapshot["report_dir"],
    )


def read_dataset(snapshot, run_id):
    path = snapshot["output_dir"] / "sprint3" / run_id / "customer_recommendation_dataset.json"
    return json.loads(path.read_text(encoding="utf-8"))


def read_report(snapshot, run_id):
    path = snapshot["report_dir"] / "sprint3" / run_id / "recommendation_dataset_result.json"
    return json.loads(path.read_text(encoding="utf-8"))[0]


def test_pipeline_publishes_rule_review_personas_with_evidence(snapshot):
    profile_path = snapshot["output_dir"] / snapshot["source_run_id"] / "customer_dataset.json"
    feature_path = snapshot["output_dir"] / snapshot["source_run_id"] / "customer_feature_dataset.json"
    score_path = (
        snapshot["output_dir"]
        / "sprint2"
        / snapshot["score_dataset_run_id"]
        / "customer_score_dataset.json"
    )
    score_report_path = (
        snapshot["report_dir"]
        / "sprint2"
        / snapshot["score_dataset_run_id"]
        / "score_dataset_result.json"
    )

    profile_template = json.loads(profile_path.read_text(encoding="utf-8"))[0]
    feature_template = json.loads(feature_path.read_text(encoding="utf-8"))[0]
    score_template = json.loads(score_path.read_text(encoding="utf-8"))[0]
    cases = [
        ("Churn Risk", 200, 42, 2, 2, 2),
        ("VIP", 30, 83, 5, 4, 4),
        ("High Value", 60, 50, 4, 2, 3),
        ("Inactive", 366, 17, 1, 2, 2),
        ("Potential", None, 17, 1, 2, 2),
        ("New Customer", None, 0, 1, 1, 1),
    ]

    profiles = []
    features = []
    scores = []
    for customer_id, (segment, days_since_last_booking, customer_score, recency_score, frequency_score, monetary_score) in enumerate(cases, 1):
        profile = {**profile_template, "customer_id": customer_id}
        feature = {
            **feature_template,
            "customer_id": customer_id,
            "days_since_last_booking": days_since_last_booking,
        }
        score = {
            **score_template,
            "customer_id": customer_id,
            "segment": segment,
            "rule_id": f"SEG_{segment.upper().replace(' ', '_')}",
            "customer_score": customer_score,
            "recency_score": recency_score,
            "frequency_score": frequency_score,
            "monetary_score": monetary_score,
        }
        profiles.append(profile)
        features.append(feature)
        scores.append(score)

    profile_path.write_text(json.dumps(profiles, ensure_ascii=False, indent=2), encoding="utf-8")
    feature_path.write_text(json.dumps(features, ensure_ascii=False, indent=2), encoding="utf-8")
    score_path.write_text(json.dumps(scores, ensure_ascii=False, indent=2), encoding="utf-8")
    score_report = json.loads(score_report_path.read_text(encoding="utf-8"))
    score_report[0]["input_row_count"] = len(scores)
    score_report[0]["eligible_count"] = len(scores)
    score_report[0]["valid_count"] = len(scores)
    score_report[0]["dataset_checksum"] = checksum_file(score_path)
    score_report_path.write_text(
        json.dumps(score_report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    result = run(snapshot)
    rows = read_dataset(snapshot, result["run_id"])
    rows_by_segment = {row["segment"]: row for row in rows}
    expected = {
        "Churn Risk": ("REC-CHURN-001", "WIN_BACK_OFFER", "MATCHED", ("Churn Risk", "200")),
        "VIP": ("REC-VIP-001", "LUXURY_PACKAGE", "MATCHED", ("customer_score = 83", "RFM evidence 5/4/4")),
        "High Value": ("REC-HIGH-VALUE-001", "PREMIUM_UPGRADE", "MATCHED", ("customer_score = 50", "chưa đạt điều kiện VIP")),
        "Inactive": ("REC-INACTIVE-001", "REACTIVATION_OFFER", "MATCHED", ("Inactive", "366")),
        "Potential": ("REC-POTENTIAL-001", "DISCOVERY_OFFER", "MATCHED", ("Potential", "chưa khớp nhóm ưu tiên chuyên biệt")),
        "New Customer": ("SYSTEM_FALLBACK", "GENERAL_OFFER", "NO_ELIGIBLE_RULE_MATCHED", ("Ưu đãi phổ thông", "không có rule đủ điều kiện nào khớp customer")),
    }

    assert len(rows) == len(expected)
    assert set(rows_by_segment) == set(expected)
    for segment, (rule_id, code, outcome, explanation_fragments) in expected.items():
        row = rows_by_segment[segment]
        assert row["rule_id"] == rule_id
        assert row["recommendation_code"] == code
        assert row["rank"] == 1
        assert row["evidence"]["outcome"] == outcome
        for fragment in explanation_fragments:
            assert fragment in row["explanation"]


def write_rules(tmp_path, config, name="rules.json"):
    path = tmp_path / name
    path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.mark.smoke
def test_pipeline_publishes_dataset_and_report_with_lineage(snapshot):
    result = run(snapshot)
    report = read_report(snapshot, result["run_id"])
    rows = read_dataset(snapshot, result["run_id"])

    assert report["status"] == "COMPLETE"
    assert report["source_run_id"] == snapshot["source_run_id"]
    assert report["prevalidation_run_id"] == snapshot["prevalidation_run_id"]
    assert report["score_dataset_run_id"] == snapshot["score_dataset_run_id"]
    assert report["dataset_path"] == f"sprint3/{result['run_id']}/customer_recommendation_dataset.json"
    assert report["rule_version"] == "1.0"
    assert report["ruleset_checksum"] == canonical_v1_fingerprint()
    assert report["churn_or_inactive_missing_recency_count"] == 0
    assert report["reconciliation"]["input_partition_balanced"] is True
    assert report["reconciliation"]["fallback_invariant"] == "APPLIED"
    assert report["input_valid_count"] == len(rows) + report["quarantined_count"]
    assert [row["customer_id"] for row in rows] == sorted(row["customer_id"] for row in rows)


def test_prevalidation_run_id_is_derived_from_the_score_report(snapshot):
    result = run(snapshot)

    assert result["prevalidation_run_id"] == snapshot["prevalidation_run_id"]


def test_dataset_rows_carry_the_full_contract_schema(snapshot):
    rows = read_dataset(snapshot, run(snapshot)["run_id"])

    required = {
        "run_id", "customer_id", "segment", "secondary_flags",
        "segmentation_rule_id", "segmentation_rule_version",
        "customer_score", "recency_score", "frequency_score", "monetary_score",
        "formula_version", "recommendation_code", "recommendation_title", "rank",
        "rule_id", "rule_version", "as_of_date", "data_version", "evidence", "explanation",
    }
    for row in rows:
        assert required <= set(row)
        assert set(row["evidence"]) == {
            "outcome", "segment", "detail", "matched_conditions", "missing_features",
        }
        assert "evaluation_trace" not in row
        assert "source_evidence" not in row
        assert "segmentation_explanation" not in row


def test_published_artifacts_contain_no_profile_pii(snapshot):
    result = run(snapshot)
    profiles = json.loads(
        (snapshot["output_dir"] / snapshot["source_run_id"] / "customer_dataset.json").read_text(
            encoding="utf-8"
        )
    )
    dataset_text = (
        snapshot["output_dir"] / "sprint3" / result["run_id"] / "customer_recommendation_dataset.json"
    ).read_text(encoding="utf-8")
    report_text = (
        snapshot["report_dir"] / "sprint3" / result["run_id"] / "recommendation_dataset_result.json"
    ).read_text(encoding="utf-8")

    assert profiles
    for profile in profiles:
        for field in ("name", "email", "phone", "birthday", "nationality"):
            value = profile.get(field)
            if value:
                assert str(value) not in dataset_text
                assert str(value) not in report_text


def test_yaml_and_json_rulesets_produce_identical_output(snapshot):
    from_yaml = run(snapshot, RULES_YAML)
    from_json = run(snapshot, RULES_JSON)

    assert from_yaml["ruleset_checksum"] == from_json["ruleset_checksum"]
    assert from_yaml["reproducibility_checksum"] == from_json["reproducibility_checksum"]

    yaml_rows = read_dataset(snapshot, from_yaml["run_id"])
    json_rows = read_dataset(snapshot, from_json["run_id"])
    for left, right in zip(yaml_rows, json_rows, strict=True):
        assert {k: v for k, v in left.items() if k != "run_id"} == {
            k: v for k, v in right.items() if k != "run_id"
        }


def test_rerun_is_reproducible_and_physical_rule_order_is_irrelevant(snapshot, tmp_path):
    first = run(snapshot)
    second = run(snapshot)

    reordered = yaml.safe_load(RULES_YAML.read_text(encoding="utf-8"))
    reordered["rules"].reverse()
    reordered_run = run(snapshot, write_rules(tmp_path, reordered, "reordered.json"))

    assert first["reproducibility_checksum"] == second["reproducibility_checksum"]
    assert first["ruleset_checksum"] == reordered_run["ruleset_checksum"]
    assert first["reproducibility_checksum"] == reordered_run["reproducibility_checksum"]
    assert first["run_id"] != second["run_id"]


def test_rule_reload_changes_only_the_configured_offer_and_rollback_restores_output(
    snapshot, tmp_path
):
    """S3-DATA-04 acceptance: config-only reload, rejection, and rollback."""
    baseline = run(snapshot, RULES_YAML)
    baseline_rows = read_dataset(snapshot, baseline["run_id"])

    version_1_1 = yaml.safe_load(RULES_YAML.read_text(encoding="utf-8"))
    version_1_1["version"] = "1.1"
    version_1_1["fallback"]["rule_version"] = "1.1"
    target_rule_id = next(
        row["rule_id"] for row in baseline_rows if row["rule_id"] != "SYSTEM_FALLBACK"
    )
    target_rule = next(rule for rule in version_1_1["rules"] if rule["rule_id"] == target_rule_id)
    target_rule["recommendation"] = {
        "code": "CONFIG_RELOADED_OFFER",
        "title": "Config Reloaded Offer",
    }
    version_1_1_path = write_rules(tmp_path, version_1_1, "recommendation-rules-1.1.json")

    reloaded = run(snapshot, version_1_1_path)
    reloaded_rows = read_dataset(snapshot, reloaded["run_id"])

    assert reloaded["rule_version"] == "1.1"
    assert reloaded["ruleset_checksum"] != baseline["ruleset_checksum"]
    assert [row["customer_id"] for row in reloaded_rows] == [
        row["customer_id"] for row in baseline_rows
    ]

    decision_fields = (
        "recommendation_code",
        "recommendation_title",
        "rank",
        "rule_id",
        "evidence",
        "explanation",
    )
    changed_customer_ids = {
        before["customer_id"]
        for before, after in zip(baseline_rows, reloaded_rows, strict=True)
        if {field: before[field] for field in decision_fields}
        != {field: after[field] for field in decision_fields}
    }
    target_customer_ids = {
        row["customer_id"] for row in baseline_rows if row["rule_id"] == target_rule_id
    }
    assert target_customer_ids
    assert changed_customer_ids == target_customer_ids
    assert all(row["rule_version"] == "1.1" for row in reloaded_rows)
    assert all(
        row["recommendation_code"] == "CONFIG_RELOADED_OFFER"
        for row in reloaded_rows
        if row["customer_id"] in target_customer_ids
    )

    processor = RuleProcessor()
    processor.activate(version_1_1_path)
    target_facts = {"segment": target_rule["persona"]}
    active_output = processor.evaluate(target_facts)
    malformed = yaml.safe_load(version_1_1_path.read_text(encoding="utf-8"))
    malformed["version"] = "1.2"
    # Deliberately leave fallback.rule_version at 1.1: validation must reject
    # the whole candidate and retain the last valid active ruleset atomically.
    malformed_path = write_rules(tmp_path, malformed, "recommendation-rules-invalid-1.2.json")
    with pytest.raises(ValueError, match=r"fallback\.rule_version"):
        processor.activate(malformed_path)
    assert processor.active_version == "1.1"
    assert processor.evaluate(target_facts) == active_output

    rolled_back = run(snapshot, RULES_YAML)
    rolled_back_rows = read_dataset(snapshot, rolled_back["run_id"])
    assert rolled_back["ruleset_checksum"] == baseline["ruleset_checksum"]
    assert rolled_back["reproducibility_checksum"] == baseline["reproducibility_checksum"]
    assert [
        {key: value for key, value in row.items() if key != "run_id"}
        for row in rolled_back_rows
    ] == [
        {key: value for key, value in row.items() if key != "run_id"}
        for row in baseline_rows
    ]


def test_changed_template_at_same_version_makes_the_invariant_not_applicable(snapshot, tmp_path):
    # The v1 matrix pin deliberately does not pin explanation_template, so a
    # ruleset can still claim version 1.0 with different wording. The fallback
    # invariant must key off the fingerprint, not the version string.
    retuned = yaml.safe_load(RULES_YAML.read_text(encoding="utf-8"))
    for rule in retuned["rules"]:
        if rule["rule_id"] == "REC-POTENTIAL-001":
            rule["explanation_template"] = "Gợi ý {recommendation.title} cho {segment}."

    result = run(snapshot, write_rules(tmp_path, retuned, "retuned.json"))
    report = read_report(snapshot, result["run_id"])

    assert report["rule_version"] == "1.0"
    assert report["ruleset_checksum"] != canonical_v1_fingerprint()
    assert report["reconciliation"]["fallback_invariant"] == "NOT_APPLICABLE"


def test_new_ruleset_version_still_runs_without_a_source_change(snapshot, tmp_path):
    updated = yaml.safe_load(RULES_YAML.read_text(encoding="utf-8"))
    updated["version"] = "1.1"
    updated["fallback"]["rule_version"] = "1.1"
    for rule in updated["rules"]:
        if rule["rule_id"] == "REC-POTENTIAL-001":
            rule["recommendation"] = {"code": "DISCOVERY_OFFER_PLUS", "title": "Discovery Offer Plus"}

    result = run(snapshot, write_rules(tmp_path, updated, "rules-1-1.json"))
    rows = read_dataset(snapshot, result["run_id"])
    codes = {row["recommendation_code"] for row in rows if row["segment"] == "Potential"}

    assert result["rule_version"] == "1.1"
    assert result["fallback_invariant"] == "NOT_APPLICABLE"
    assert codes == {"DISCOVERY_OFFER_PLUS"}


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda report: report.__setitem__("status", "REJECTED"), r"not COMPLETE"),
        (lambda report: report.__setitem__("source_run_id", "other-run"), r"belongs to source_run_id"),
        (lambda report: report.__setitem__("dataset_path", "sprint2/other/x.json"), r"dataset_path"),
        (lambda report: report.__setitem__("dataset_checksum", "0" * 64), r"checksum"),
        (lambda report: report.__setitem__("valid_count", 99), r"valid_count"),
    ],
)
def test_score_report_lineage_faults_fail_the_batch(snapshot, mutate, message):
    report_path = (
        snapshot["report_dir"] / "sprint2" / snapshot["score_dataset_run_id"] / "score_dataset_result.json"
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))
    mutate(report[0])
    report_path.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        run(snapshot)

    assert not (snapshot["output_dir"] / "sprint3").exists()


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda report: report.pop("prevalidation_run_id"), r"records no prevalidation_run_id"),
        (lambda report: report.__setitem__("prevalidation_run_id", None), r"records no prevalidation_run_id"),
        (lambda report: report.__setitem__("prevalidation_run_id", "   "), r"records no prevalidation_run_id"),
        (lambda report: report.__setitem__("prevalidation_run_id", "absent-run"), r"was not found"),
    ],
)
def test_unverifiable_prevalidation_reference_fails_the_batch(snapshot, mutate, message):
    report_path = (
        snapshot["report_dir"] / "sprint2" / snapshot["score_dataset_run_id"] / "score_dataset_result.json"
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))
    mutate(report[0])
    report_path.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        run(snapshot)

    assert not (snapshot["output_dir"] / "sprint3").exists()


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda result: result.__setitem__("status", "REJECTED"), r"is not COMPLETE"),
        (lambda result: result.__setitem__("run_id", "other-run"), r"run_id does not match"),
        (lambda result: result.__setitem__("source_run_id", "other-source"), r"belongs to source_run_id"),
    ],
)
def test_prevalidation_result_faults_fail_the_batch(snapshot, mutate, message):
    path = (
        snapshot["report_dir"] / "sprint2" / snapshot["prevalidation_run_id"] / "prevalidation_result.json"
    )
    result = json.loads(path.read_text(encoding="utf-8"))
    mutate(result[0])
    path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        run(snapshot)

    assert not (snapshot["output_dir"] / "sprint3").exists()


def test_canonical_baseline_override_must_declare_version_one_zero(snapshot, tmp_path):
    # A v1.1 ruleset is perfectly valid, but declaring it as the canonical v1
    # baseline would silently retarget the invariant at a different contract.
    impostor = yaml.safe_load(RULES_YAML.read_text(encoding="utf-8"))
    impostor["version"] = "1.1"
    impostor["fallback"]["rule_version"] = "1.1"
    path = tmp_path / "impostor_baseline.yaml"
    path.write_text(yaml.safe_dump(impostor, allow_unicode=True), encoding="utf-8")

    os.environ["CANONICAL_V1_RULES_PATH"] = str(path)
    try:
        with pytest.raises(ValueError, match=r"declares version '1\.1', not '1\.0'"):
            run(snapshot)
    finally:
        del os.environ["CANONICAL_V1_RULES_PATH"]

    assert not (snapshot["output_dir"] / "sprint3").exists()


def test_default_canonical_baseline_is_shipped_with_the_package(monkeypatch):
    import customer_intelligence.pipelines.sprint3 as sprint3

    monkeypatch.delenv("CANONICAL_V1_RULES_PATH", raising=False)
    expected = (
        Path(sprint3.__file__).resolve().parents[1]
        / "recommendations"
        / "recommendation_rules_v1.yaml"
    )

    assert sprint3.canonical_v1_rules_path() == expected
    assert expected.is_file()


def test_tampered_score_dataset_artifact_fails_the_batch(snapshot):
    dataset_path = (
        snapshot["output_dir"] / "sprint2" / snapshot["score_dataset_run_id"] / "customer_score_dataset.json"
    )
    rows = json.loads(dataset_path.read_text(encoding="utf-8"))
    rows[0]["segment"] = "VIP"
    dataset_path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValueError, match=r"checksum"):
        run(snapshot)

    assert not (snapshot["output_dir"] / "sprint3").exists()


def test_churn_risk_without_recency_is_quarantined_and_counted(snapshot):
    # Rewrite the published Feature Dataset so one scored customer loses the
    # recency that its segment guarantees, then republish the Score Dataset
    # checksum so only the lineage inconsistency remains.
    score_dir = snapshot["output_dir"] / "sprint2" / snapshot["score_dataset_run_id"]
    score_rows = json.loads((score_dir / "customer_score_dataset.json").read_text(encoding="utf-8"))
    target_id = score_rows[0]["customer_id"]
    score_rows[0]["segment"] = "Churn Risk"
    (score_dir / "customer_score_dataset.json").write_text(
        json.dumps(score_rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    from customer_intelligence.storage.snapshots import checksum_file

    report_path = (
        snapshot["report_dir"] / "sprint2" / snapshot["score_dataset_run_id"] / "score_dataset_result.json"
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report[0]["dataset_checksum"] = checksum_file(score_dir / "customer_score_dataset.json")
    report_path.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")

    feature_path = snapshot["output_dir"] / snapshot["source_run_id"] / "customer_feature_dataset.json"
    features = json.loads(feature_path.read_text(encoding="utf-8"))
    for feature in features:
        if feature["customer_id"] == target_id:
            feature["days_since_last_booking"] = None
    feature_path.write_text(json.dumps(features, ensure_ascii=False, indent=2), encoding="utf-8")

    result = run(snapshot)
    quarantined = read_report(snapshot, result["run_id"])["quarantined"]

    assert result["churn_or_inactive_missing_recency_count"] == 1
    assert [row["customer_id"] for row in quarantined] == [target_id]
    assert quarantined[0]["issue_types"] == ["lineage_inconsistency_missing_recency"]
    assert target_id not in {row["customer_id"] for row in read_dataset(snapshot, result["run_id"])}


def test_report_records_the_canonical_baseline_it_compared_against(snapshot, tmp_path):
    applied = read_report(snapshot, run(snapshot)["run_id"])

    retuned = yaml.safe_load(RULES_YAML.read_text(encoding="utf-8"))
    retuned["version"] = "1.1"
    retuned["fallback"]["rule_version"] = "1.1"
    skipped = read_report(
        snapshot, run(snapshot, write_rules(tmp_path, retuned, "v11.json"))["run_id"]
    )

    assert applied["canonical_v1_checksum"] == canonical_v1_fingerprint()
    assert applied["ruleset_checksum"] == applied["canonical_v1_checksum"]
    assert skipped["canonical_v1_checksum"] == canonical_v1_fingerprint()
    assert skipped["ruleset_checksum"] != skipped["canonical_v1_checksum"]
    assert skipped["reconciliation"]["fallback_invariant"] == "NOT_APPLICABLE"


def test_missing_canonical_baseline_fails_loudly_instead_of_skipping(snapshot, tmp_path, monkeypatch):
    monkeypatch.setenv(
        "CANONICAL_V1_RULES_PATH", str(tmp_path / "absent" / "recommendation_rules_v1.yaml")
    )

    with pytest.raises(ValueError, match=r"Canonical v1 ruleset baseline not found"):
        run(snapshot)

    assert not (snapshot["output_dir"] / "sprint3").exists()


def test_canonical_baseline_can_be_relocated_for_deployment(snapshot, tmp_path):
    relocated = tmp_path / "packaged" / "recommendation_rules_v1.yaml"
    relocated.parent.mkdir(parents=True, exist_ok=True)
    relocated.write_text(RULES_YAML.read_text(encoding="utf-8"), encoding="utf-8")

    import customer_intelligence.pipelines.sprint3 as sprint3

    os.environ["CANONICAL_V1_RULES_PATH"] = str(relocated)
    try:
        assert sprint3.canonical_v1_rules_path() == relocated
        result = run(snapshot)
    finally:
        del os.environ["CANONICAL_V1_RULES_PATH"]

    assert result["fallback_invariant"] == "APPLIED"


def test_canonical_v1_invariant_failure_blocks_publication(snapshot, monkeypatch):
    import customer_intelligence.pipelines.sprint3 as sprint3

    real_build = sprint3.build_recommendation_dataset

    def broken_build(*args, **kwargs):
        result = real_build(*args, **kwargs)
        # Simulate a fallback that does not correspond to a New Customer row.
        result.fallback_customer_ids = [*result.fallback_customer_ids, 999]
        return result

    monkeypatch.setattr(sprint3, "build_recommendation_dataset", broken_build)

    with pytest.raises(ValueError, match=r"fallback invariant failed"):
        run(snapshot)

    assert not (snapshot["output_dir"] / "sprint3").exists()


def test_canonical_fallback_invariant_uses_excluded_personas(snapshot):
    score_dir = snapshot["output_dir"] / "sprint2" / snapshot["score_dataset_run_id"]
    score_path = score_dir / "customer_score_dataset.json"
    score_rows = json.loads(score_path.read_text(encoding="utf-8"))
    target_id = score_rows[0]["customer_id"]
    score_rows[0]["segment"] = "Family"
    score_path.write_text(json.dumps(score_rows, ensure_ascii=False), encoding="utf-8")

    from customer_intelligence.storage.snapshots import checksum_file

    report_path = (
        snapshot["report_dir"]
        / "sprint2"
        / snapshot["score_dataset_run_id"]
        / "score_dataset_result.json"
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report[0]["dataset_checksum"] = checksum_file(score_path)
    report_path.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")

    result = run(snapshot)
    published = read_dataset(snapshot, result["run_id"])
    recommendation_report = read_report(snapshot, result["run_id"])

    assert recommendation_report["reconciliation"]["fallback_invariant"] == "APPLIED"
    assert target_id in {
        row["customer_id"] for row in published if row["rule_id"] == "SYSTEM_FALLBACK"
    }
