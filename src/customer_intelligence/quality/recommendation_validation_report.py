"""S3-DATA-03: Recommendation Validation Report.

Checks the already-published Recommendation Dataset (S3-DATA-02) against the
ruleset that produced it: rule/fallback coverage per persona, output shape
(no missing metadata, no duplicate customer rows, no fallback published with
the wrong evidence shape, no rule assigned to a customer whose segment the
rule doesn't cover), and the S3-DATA-02 quarantine rolled up into the same
count+example+owner+decision shape used by S1-DATA-05/S2-DATA-04. This module
does not re-evaluate rules -- it re-derives every check from the ruleset
contract and the published rows, per the established "re-validate at the
boundary" pattern, without duplicating RuleProcessor's own matching logic.
"""

from collections import Counter

from customer_intelligence.datasets.recommendation_dataset import FALLBACK_RULE_ID

_REQUIRED_ROW_FIELDS = (
    "customer_id",
    "recommendation_code",
    "recommendation_title",
    "rank",
    "rule_id",
    "rule_version",
    "as_of_date",
    "explanation",
)

_OUTPUT_OWNER = "Nguyễn Khánh Toàn (S3-DATA-03 output validation)"
_QUARANTINE_OWNER = "Nguyễn Khánh Toàn (S3-DATA-02 pipeline join/validation)"
_REPAIR_DECISION = "Do not treat this validation run as passing; repair the artifact and rerun validation."
_QUARANTINE_DECISION = (
    "Row excluded from the Recommendation Dataset; reason retained in the "
    "quarantine/audit trail, never silently corrected."
)


def _finding(issue_type: str, rows: list[dict], owner: str, decision: str, *, max_examples: int = 3) -> dict:
    return {
        "issue_type": issue_type,
        "count": len(rows),
        "examples": rows[:max_examples],
        "owner": owner,
        "decision": decision,
    }


def _is_missing(value) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    if isinstance(value, dict) and not value:
        return True
    return False


def _summarize_quarantine(rows: list[dict], *, max_examples: int = 3) -> dict[str, dict]:
    summary: dict[str, dict] = {}
    for row in rows:
        for issue_type in row.get("issue_types", []):
            bucket = summary.setdefault(issue_type, {"count": 0, "examples": []})
            bucket["count"] += 1
            if len(bucket["examples"]) < max_examples:
                bucket["examples"].append(row)
    return summary


def _pct(count: int, total: int) -> float:
    return round(count / total * 100, 2) if total else 0.0


def build_recommendation_validation_report(
    recommendation_result: dict,
    dataset_rows: list[dict],
    ruleset: dict,
    *,
    run_id: str,
) -> dict:
    if recommendation_result.get("status") != "COMPLETE":
        raise ValueError(f"Recommendation run {recommendation_result.get('run_id')} is not COMPLETE.")
    if recommendation_result.get("rule_version") != ruleset.get("version"):
        raise ValueError(
            "Recommendation result rule_version does not match the supplied ruleset version."
        )

    findings: list[dict] = []

    # Output shape: no missing metadata/explanation.
    missing_rows = [
        row for row in dataset_rows
        if any(_is_missing(row.get(field)) for field in _REQUIRED_ROW_FIELDS)
    ]
    if missing_rows:
        findings.append(_finding("missing_metadata", missing_rows, _OUTPUT_OWNER, _REPAIR_DECISION))

    # No duplicate customer_id rows outside contract.
    id_counts = Counter(row.get("customer_id") for row in dataset_rows)
    duplicate_rows = [row for row in dataset_rows if id_counts[row.get("customer_id")] > 1]
    if duplicate_rows:
        findings.append(_finding("duplicate_customer_row", duplicate_rows, _OUTPUT_OWNER, _REPAIR_DECISION))

    # Fallback rows must carry SYSTEM_FALLBACK's declared shape.
    fallback = ruleset.get("fallback", {})
    invalid_fallback_rows = [
        row for row in dataset_rows
        if row.get("rule_id") == FALLBACK_RULE_ID
        and (
            row.get("evidence", {}).get("outcome") != fallback.get("evidence", {}).get("outcome")
            or row.get("rule_version") != ruleset.get("version")
            or _is_missing(row.get("recommendation_code"))
            or _is_missing(row.get("recommendation_title"))
            or _is_missing(row.get("explanation"))
        )
    ]
    if invalid_fallback_rows:
        findings.append(_finding("invalid_fallback_shape", invalid_fallback_rows, _OUTPUT_OWNER, _REPAIR_DECISION))

    # Rule assignment legitimacy: rule_id must be an enabled rule whose persona
    # equals the row's segment. Precedence *among* matching rules is already
    # exhaustively unit-tested at the RuleProcessor level (S3-DATA-01); this
    # check catches the class of bug that actually surfaces on published rows
    # -- a wrong or disabled rule attached to a customer.
    rules_by_id = {rule["rule_id"]: rule for rule in ruleset.get("rules", [])}
    invalid_assignment_rows = []
    for row in dataset_rows:
        rule_id = row.get("rule_id")
        if rule_id == FALLBACK_RULE_ID:
            continue
        rule = rules_by_id.get(rule_id)
        if rule is None or not rule.get("enabled") or rule.get("persona") != row.get("segment"):
            invalid_assignment_rows.append(row)
    if invalid_assignment_rows:
        findings.append(_finding("invalid_rule_assignment", invalid_assignment_rows, _OUTPUT_OWNER, _REPAIR_DECISION))

    # S3-DATA-02 quarantine, rolled into the same count+example+owner+decision
    # shape as every other validation report in this repo.
    quarantine_summary = _summarize_quarantine(recommendation_result.get("quarantined", []))
    for issue_type, bucket in sorted(quarantine_summary.items()):
        findings.append({
            "issue_type": issue_type,
            "count": bucket["count"],
            "examples": bucket["examples"],
            "owner": _QUARANTINE_OWNER,
            "decision": _QUARANTINE_DECISION,
        })

    # Rule/fallback coverage, including rules that matched nobody.
    output_count = len(dataset_rows)
    rule_counts = Counter(row.get("rule_id") for row in dataset_rows)
    rule_coverage = [
        {
            "rule_id": rule["rule_id"],
            "persona": rule["persona"],
            "enabled": rule["enabled"],
            "matched_count": rule_counts.get(rule["rule_id"], 0),
            "matched_pct": _pct(rule_counts.get(rule["rule_id"], 0), output_count),
        }
        for rule in ruleset.get("rules", [])
    ]
    rule_coverage.append({
        "rule_id": FALLBACK_RULE_ID,
        "persona": None,
        "enabled": True,
        "matched_count": rule_counts.get(FALLBACK_RULE_ID, 0),
        "matched_pct": _pct(rule_counts.get(FALLBACK_RULE_ID, 0), output_count),
    })

    # Persona breakdown: supported personas' match rate, excluded personas'
    # fallback rate (every row for an excluded persona should be fallback).
    supported_persona_breakdown = []
    for persona in sorted(ruleset.get("supported_personas", [])):
        persona_rows = [row for row in dataset_rows if row.get("segment") == persona]
        matched_rows = [row for row in persona_rows if row.get("rule_id") != FALLBACK_RULE_ID]
        supported_persona_breakdown.append({
            "persona": persona,
            "customer_count": len(persona_rows),
            "matched_count": len(matched_rows),
            "matched_pct": _pct(len(matched_rows), len(persona_rows)),
        })

    excluded_persona_breakdown = []
    for item in ruleset.get("excluded_personas", []):
        persona = item["persona"]
        persona_rows = [row for row in dataset_rows if row.get("segment") == persona]
        fallback_rows = [row for row in persona_rows if row.get("rule_id") == FALLBACK_RULE_ID]
        excluded_persona_breakdown.append({
            "persona": persona,
            "missing_feature_definition": item.get("missing_feature_definition"),
            "customer_count": len(persona_rows),
            "fallback_count": len(fallback_rows),
        })

    input_valid_count = recommendation_result.get("input_valid_count", 0)
    quarantined_count = recommendation_result.get("quarantined_count", len(recommendation_result.get("quarantined", [])))
    input_partition_balanced = input_valid_count == output_count + quarantined_count

    validation_status = "PASS" if not findings and input_partition_balanced else "FAIL"

    return {
        "run_id": run_id,
        "source_run_id": recommendation_result.get("source_run_id"),
        "score_dataset_run_id": recommendation_result.get("score_dataset_run_id"),
        "recommendation_run_id": recommendation_result.get("run_id"),
        "rule_version": ruleset.get("version"),
        "counts": {
            "input_valid_count": input_valid_count,
            "output_count": output_count,
            "quarantined_count": quarantined_count,
        },
        "counts_reconciliation": {"input_partition_balanced": input_partition_balanced},
        "rule_coverage": rule_coverage,
        "supported_persona_breakdown": supported_persona_breakdown,
        "excluded_persona_breakdown": excluded_persona_breakdown,
        "findings": findings,
        "validation_status": validation_status,
        "passed": validation_status == "PASS",
    }
