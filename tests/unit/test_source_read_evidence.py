"""The opt-in receipt for one live source read.

A receipt is a permanent record that Team B asked Team A for four sources on a
given day and received a stated number of rows. It is not proof that those four
reads describe one consistent moment of Team A's data -- see `claim`.

Everything here runs on a temporary directory. No receipt is ever written under
docs/, and no test reads real Git state.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from customer_intelligence.storage.source_read_evidence import (
    ALLOWED_API_PREFIXES,
    EvidenceError,
    EvidenceRequest,
    SourceReadReceipt,
    build_receipt,
    receipt_path,
    resolve_git_commit,
    write_source_read_evidence,
)

# Team A ingestion evidence: the opt-in source-read receipt.
pytestmark = [pytest.mark.core_dq, pytest.mark.integration_api]

COMMIT = "0123456789abcdef0123456789abcdef01234567"
RUN_ID = "20260822T000000Z-abcd1234"
NOW = datetime(2026, 8, 22, 3, 0, tzinfo=timezone.utc)
ENDPOINTS = ("/customers", "/hotels", "/bookings", "/transactions")

# Values that must never reach a receipt, one of each kind.
SENTINELS = {
    "api_key": "sentinel-api-key-not-a-real-secret",
    "full_name": "Nguyen Van Sentinel",
    "email": "sentinel@example.invalid",
    "phone": "0900000001",
    "date_of_birth": "1990-01-01",
    "error_body": "sentinel upstream failure detail",
}


def _git_runner(commit: str = COMMIT, status: str = ""):
    def runner(args: list[str]) -> str:
        if args[:1] == ["rev-parse"]:
            return commit + "\n"
        if args[:1] == ["status"]:
            return status
        raise AssertionError(f"unexpected git call: {args}")

    return runner


def _request(number: int, rows: int, kind: str = "initial", pagination=None) -> dict:
    return {
        "request_number": number,
        "request_kind": kind,
        "started_at_utc": "2026-08-22T02:59:59+00:00",
        "completed_at_utc": "2026-08-22T03:00:00+00:00",
        "duration_ms": 12,
        "http_status": 200,
        "team_a_request_id": f"corr-{number}",
        "pagination": pagination,
        "received_rows": rows,
    }


def _manifest(
    rows: int = 4,
    telemetry=None,
    counts=None,
    checksums=None,
    api_prefix="/api/v1",
    base_url="https://edp-main.example",
) -> dict:
    manifest = {
        "run_id": RUN_ID,
        "as_of_date": "2026-08-21",
        "started_at": "2026-08-22T02:59:00+00:00",
        "base_url": base_url,
        "api_prefix": api_prefix,
        "endpoints": list(ENDPOINTS),
        "fetched_at": {endpoint: "2026-08-22T03:00:00+00:00" for endpoint in ENDPOINTS},
        "counts": {endpoint.lstrip("/"): rows for endpoint in ENDPOINTS},
        "ingestion_counts": counts
        or {endpoint: {"received": rows, "parsed": rows, "failed": 0} for endpoint in ENDPOINTS},
        "source_request_telemetry": telemetry
        or {endpoint: [_request(1, rows)] for endpoint in ENDPOINTS},
        "snapshot_checksums": checksums
        or {endpoint.lstrip("/"): f"checksum-{endpoint.lstrip('/')}" for endpoint in ENDPOINTS},
    }
    # `None` means "leave the key out", which is how a manifest from an older build looks.
    if api_prefix is None:
        del manifest["api_prefix"]
    return manifest


def _dq_report() -> dict:
    """Shaped like the real report, including the parts that must not be copied."""
    return {
        "run_id": RUN_ID,
        "status": "COMPLETE",
        "quarantined_customer_count": 1,
        "quarantined_booking_count": 0,
        "quarantined_transaction_count": 0,
        "affected_customer_count": 1,
        "audit_event_count": 2,
        "issue_summary": {
            "missing_customer_id": {
                "count": 1,
                # Examples embed whole audit events, raw values and all.
                "examples": [
                    {
                        "customer_id": 4242,
                        "raw_value": SENTINELS["email"],
                        "reason": f"{SENTINELS['full_name']} could not be resolved",
                    }
                ],
            }
        },
    }


def _publish(tmp_path: Path, manifest=None, dq_report=None) -> dict:
    """Lay out what a finished run leaves on disk."""
    raw_dir, output_dir, report_dir = tmp_path / "raw", tmp_path / "output", tmp_path / "reports"
    (raw_dir / RUN_ID).mkdir(parents=True)
    (output_dir / RUN_ID).mkdir(parents=True)
    (report_dir / RUN_ID).mkdir(parents=True)
    (raw_dir / RUN_ID / "manifest.json").write_text(
        json.dumps(manifest or _manifest()), encoding="utf-8"
    )
    (report_dir / RUN_ID / "data_quality_report.json").write_text(
        json.dumps([dq_report or _dq_report()]), encoding="utf-8"
    )
    for name in ("customer_dataset.json", "customer_feature_dataset.json"):
        (output_dir / RUN_ID / name).write_text("[]", encoding="utf-8")
    return {"raw_dir": raw_dir, "output_dir": output_dir, "report_dir": report_dir}


def _write(tmp_path: Path, source_mode="live", git_runner=None, **overrides) -> Path:
    published = _publish(tmp_path, **{k: v for k, v in overrides.items() if k in {"manifest", "dq_report"}})
    return write_source_read_evidence(
        evidence_root=tmp_path / "evidence",
        run_id=RUN_ID,
        source_mode=source_mode,
        git_runner=git_runner or _git_runner(),
        now=NOW,
        **published,
    )


# --- a receipt that gets written -------------------------------------------


def test_the_receipt_lands_on_the_agreed_path(tmp_path):
    written = _write(tmp_path)

    assert written == tmp_path / "evidence" / RUN_ID / "team_a_source_read.json"
    assert written.exists()


def test_the_receipt_states_what_it_is_and_what_it_is_not(tmp_path):
    receipt = json.loads(_write(tmp_path).read_text(encoding="utf-8"))

    assert receipt["evidence_schema_version"] == "1.0"
    assert receipt["evidence_type"] == "team_a_source_read"
    # The claim is the caveat: a complete read, not a point-in-time snapshot.
    assert receipt["claim"] == "source_read_complete_not_point_in_time_snapshot"
    assert receipt["owner_role"] == "Team B pipeline owner"
    assert receipt["source_run_id"] == RUN_ID
    assert receipt["as_of_date"] == "2026-08-21"
    assert receipt["git_commit"] == COMMIT
    assert receipt["generated_at_utc"] == NOW.isoformat()
    assert receipt["redaction"] == {"contains_raw_payload": False, "contains_pii_or_secret": False}


def test_the_receipt_covers_all_four_sources_with_counts_checksums_and_calls(tmp_path):
    receipt = json.loads(_write(tmp_path).read_text(encoding="utf-8"))
    source = receipt["source"]

    assert source["base_url"] == "https://edp-main.example"
    assert sorted(source["endpoints"]) == sorted(ENDPOINTS)
    for endpoint, entry in source["endpoints"].items():
        assert entry["ingestion_counts"] == {"received": 4, "parsed": 4, "failed": 0}
        assert entry["snapshot_checksum"] == f"checksum-{endpoint.lstrip('/')}"
        assert [request["request_number"] for request in entry["requests"]] == [1]


def test_the_receipt_is_written_deterministically(tmp_path):
    """Sorted keys and a fixed indent, so a re-run produces a reviewable diff."""
    first = _write(tmp_path / "a").read_text(encoding="utf-8")
    second = _write(tmp_path / "b").read_text(encoding="utf-8")

    assert first == second
    assert first.endswith("\n")
    body = json.loads(first)
    assert list(body) == sorted(body)


def test_a_paginated_read_keeps_one_entry_per_page(tmp_path):
    pages = [
        _request(1, 10, pagination={"page": 1, "page_size": 10, "total": 25}),
        _request(2, 10, kind="pagination", pagination={"page": 2, "page_size": 10, "total": 25}),
        _request(3, 5, kind="pagination", pagination={"page": 3, "page_size": 10, "total": 25}),
    ]
    telemetry = {endpoint: [_request(1, 25)] for endpoint in ENDPOINTS}
    telemetry["/customers"] = pages
    counts = {endpoint: {"received": 25, "parsed": 25, "failed": 0} for endpoint in ENDPOINTS}

    receipt = json.loads(
        _write(tmp_path, manifest=_manifest(25, telemetry=telemetry, counts=counts)).read_text(encoding="utf-8")
    )
    requests = receipt["source"]["endpoints"]["/customers"]["requests"]

    assert [request["request_kind"] for request in requests] == ["initial", "pagination", "pagination"]
    assert sum(request["received_rows"] for request in requests) == 25
    assert receipt["source"]["endpoints"]["/customers"]["ingestion_counts"]["received"] == 25


def test_rows_that_failed_to_parse_are_reported_rather_than_hidden(tmp_path):
    """A receipt describes the read and its parse outcome. It does not claim the
    data was clean, so a failed row is recorded, not a reason to refuse."""
    counts = {endpoint: {"received": 4, "parsed": 4, "failed": 0} for endpoint in ENDPOINTS}
    counts["/customers"] = {"received": 4, "parsed": 3, "failed": 1}

    receipt = json.loads(_write(tmp_path, manifest=_manifest(counts=counts)).read_text(encoding="utf-8"))

    assert receipt["source"]["endpoints"]["/customers"]["ingestion_counts"]["failed"] == 1


def test_the_data_quality_summary_keeps_aggregates_and_drops_examples(tmp_path):
    receipt = json.loads(_write(tmp_path).read_text(encoding="utf-8"))
    summary = receipt["dq_summary"]

    assert summary["status"] == "COMPLETE"
    assert summary["counts"]["quarantined_customer_count"] == 1
    assert summary["counts"]["audit_event_count"] == 2
    # Issue types keep their counts; the events behind them stay in the report.
    assert summary["issue_counts"] == {"missing_customer_id": 1}
    assert "examples" not in json.dumps(summary)


# --- redaction --------------------------------------------------------------


def test_no_sentinel_value_survives_into_the_receipt(tmp_path):
    """One payload row, one API key, one error body, one report full of examples."""
    telemetry = {endpoint: [_request(1, 4)] for endpoint in ENDPOINTS}
    telemetry["/customers"][0]["team_a_request_id"] = "corr-1"
    manifest = _manifest(telemetry=telemetry)
    # Things a future manifest might carry that must not be copied across.
    manifest["api_key"] = SENTINELS["api_key"]
    manifest["raw_sample"] = {"email": SENTINELS["email"], "full_name": SENTINELS["full_name"]}

    rendered = _write(tmp_path, manifest=manifest).read_text(encoding="utf-8")

    for sentinel in SENTINELS.values():
        assert sentinel not in rendered
    for forbidden in ("Authorization", "X-API-Key", "cookie", "query", "headers"):
        assert forbidden.lower() not in rendered.lower()
    # "payload" appears exactly once, as the redaction flag declaring there is none.
    assert rendered.lower().count("payload") == 1
    assert '"contains_raw_payload": false' in rendered


# --- the schema is a decision ----------------------------------------------


def test_the_receipt_schema_refuses_an_unknown_field():
    with pytest.raises(ValueError):
        SourceReadReceipt(
            source_run_id=RUN_ID,
            as_of_date="2026-08-21",
            generated_at_utc=NOW.isoformat(),
            git_commit=COMMIT,
            source={"base_url": "x", "api_prefix": "/api/v1", "endpoints": {}},
            dq_summary={"status": "COMPLETE", "counts": {}, "issue_counts": {}},
            operator_note="added later by someone in a hurry",
        )


def test_a_request_entry_refuses_an_unknown_field():
    with pytest.raises(ValueError):
        EvidenceRequest(
            request_number=1,
            request_kind="initial",
            started_at_utc="2026-08-22T03:00:00+00:00",
            completed_at_utc="2026-08-22T03:00:00+00:00",
            duration_ms=1,
            request_url="https://edp-main.example/customers?page=1",
        )


def test_a_pagination_entry_refuses_an_unknown_field():
    with pytest.raises(ValueError):
        EvidenceRequest(
            request_number=1,
            request_kind="initial",
            started_at_utc="2026-08-22T03:00:00+00:00",
            completed_at_utc="2026-08-22T03:00:00+00:00",
            duration_ms=1,
            pagination={"page": 1, "page_size": 10, "total": 25, "next_url": "..."},
        )


# --- when no receipt may be written ----------------------------------------


@pytest.mark.parametrize("mode", ["fixture", "backtest"])
def test_a_non_live_run_gets_no_receipt(tmp_path, mode):
    """A fixture run never touched Team A, so an artifact named after a Team A read
    would be a false claim."""
    with pytest.raises(EvidenceError, match="does not read Team A"):
        _write(tmp_path, source_mode=mode)

    assert not (tmp_path / "evidence").exists()


def test_an_existing_receipt_is_never_overwritten(tmp_path):
    written = _write(tmp_path)
    before = written.read_text(encoding="utf-8")

    with pytest.raises(EvidenceError, match="already exists"):
        write_source_read_evidence(
            evidence_root=tmp_path / "evidence",
            run_id=RUN_ID,
            source_mode="live",
            raw_dir=tmp_path / "raw",
            output_dir=tmp_path / "output",
            report_dir=tmp_path / "reports",
            git_runner=_git_runner(),
            now=NOW,
        )

    assert written.read_text(encoding="utf-8") == before


def test_a_missing_endpoint_stops_the_receipt(tmp_path):
    manifest = _manifest()
    del manifest["ingestion_counts"]["/hotels"]

    with pytest.raises(EvidenceError, match="did not read every source"):
        _write(tmp_path, manifest=manifest)


def test_a_missing_checksum_stops_the_receipt(tmp_path):
    checksums = {endpoint.lstrip("/"): "c" for endpoint in ENDPOINTS}
    del checksums["bookings"]

    with pytest.raises(EvidenceError, match="No raw snapshot checksum"):
        _write(tmp_path, manifest=_manifest(checksums=checksums))


def test_telemetry_that_disagrees_with_the_counts_stops_the_receipt(tmp_path):
    telemetry = {endpoint: [_request(1, 4)] for endpoint in ENDPOINTS}
    telemetry["/transactions"] = [_request(1, 3)]

    with pytest.raises(EvidenceError, match="telemetry accounts for 3 rows"):
        _write(tmp_path, manifest=_manifest(telemetry=telemetry))


def test_a_request_without_a_success_status_stops_the_receipt(tmp_path):
    telemetry = {endpoint: [_request(1, 4)] for endpoint in ENDPOINTS}
    telemetry["/bookings"][0]["http_status"] = 503

    with pytest.raises(EvidenceError, match="without a 2xx status"):
        _write(tmp_path, manifest=_manifest(telemetry=telemetry))


@pytest.mark.parametrize("missing", ["manifest.json", "data_quality_report.json", "customer_dataset.json"])
def test_an_unpublished_run_gets_no_receipt(tmp_path, missing):
    published = _publish(tmp_path)
    for directory in published.values():
        for path in (directory / RUN_ID).glob(missing):
            path.unlink()

    with pytest.raises(EvidenceError, match="has not published it"):
        write_source_read_evidence(
            evidence_root=tmp_path / "evidence",
            run_id=RUN_ID,
            source_mode="live",
            git_runner=_git_runner(),
            now=NOW,
            **published,
        )


# --- git state --------------------------------------------------------------


def test_the_commit_comes_from_the_injected_runner():
    assert resolve_git_commit(_git_runner("abc123")) == "abc123"


def test_an_unknown_commit_stops_the_receipt(tmp_path):
    with pytest.raises(EvidenceError, match="determine the current git commit"):
        _write(tmp_path, git_runner=_git_runner(commit=""))


def test_a_dirty_working_tree_stops_the_receipt(tmp_path):
    """The commit in the receipt has to describe the code that ran."""
    with pytest.raises(EvidenceError, match="uncommitted change"):
        _write(tmp_path, git_runner=_git_runner(status=" M src/customer_intelligence/cli.py\n"))


def test_changes_under_the_evidence_root_do_not_count_as_a_dirty_tree(tmp_path):
    """A receipt written earlier, or the directory being created for this one, is
    not unrelated drift."""
    root = tmp_path / "evidence"
    status = f"?? {root.as_posix()}/20260101T000000Z-old/team_a_source_read.json\n"

    written = _write(tmp_path, git_runner=_git_runner(status=status))

    assert written.exists()


def test_a_run_id_cannot_escape_the_evidence_root(tmp_path):
    with pytest.raises(EvidenceError, match="outside the evidence root"):
        receipt_path(tmp_path / "evidence", "../../somewhere-else")


def test_build_receipt_is_usable_on_its_own_for_review():
    """The assembler is separable from writing, so a reviewer can see the shape
    without producing a file."""
    receipt = build_receipt(
        run_id=RUN_ID, manifest=_manifest(), dq_report=_dq_report(), git_commit=COMMIT, now=NOW
    )

    assert isinstance(receipt, SourceReadReceipt)
    assert sorted(receipt.source.endpoints) == sorted(ENDPOINTS)


# --- the receipt has to describe the run it names --------------------------


def test_a_manifest_from_another_run_stops_the_receipt(tmp_path):
    """Otherwise a receipt looks impeccable while describing a different read."""
    manifest = _manifest()
    manifest["run_id"] = "20260101T000000Z-someother"

    with pytest.raises(EvidenceError, match="describes run"):
        _write(tmp_path, manifest=manifest)

    assert not (tmp_path / "evidence").exists()


@pytest.mark.parametrize("as_of_date", ["", "   "])
def test_a_manifest_without_an_as_of_date_stops_the_receipt(tmp_path, as_of_date):
    manifest = _manifest()
    manifest["as_of_date"] = as_of_date

    with pytest.raises(EvidenceError, match="no as_of_date"):
        _write(tmp_path, manifest=manifest)


@pytest.mark.parametrize(
    "as_of_date",
    [
        "tomorrow",
        "21-08-2026",
        "2026/08/21",
        "2026-13-01",  # a shape that parses as text but is not a month
        "2026-08-21T00:00:00+00:00",  # a timestamp, not a snapshot date
        "20260821",  # valid ISO, but not the form the schema promises
    ],
)
def test_an_as_of_date_that_is_not_a_plain_date_stops_the_receipt(tmp_path, as_of_date):
    """The receipt calls this the snapshot cut-off, so it has to be a real date."""
    manifest = _manifest()
    manifest["as_of_date"] = as_of_date

    with pytest.raises(EvidenceError, match="as_of_date"):
        _write(tmp_path, manifest=manifest)

    assert not (tmp_path / "evidence").exists()


def test_an_endpoint_with_no_recorded_request_stops_the_receipt(tmp_path):
    """Zero rows and zero requests passes every count check -- received, parsed and
    failed are all 0 -- yet nothing in it shows the endpoint was ever read."""
    telemetry = {endpoint: [_request(1, 4)] for endpoint in ENDPOINTS}
    telemetry["/hotels"] = []
    counts = {endpoint: {"received": 4, "parsed": 4, "failed": 0} for endpoint in ENDPOINTS}
    counts["/hotels"] = {"received": 0, "parsed": 0, "failed": 0}

    with pytest.raises(EvidenceError, match="no recorded request"):
        _write(tmp_path, manifest=_manifest(telemetry=telemetry, counts=counts))


@pytest.mark.parametrize(
    ("name", "numbers"),
    [
        ("starts at two", [2, 3]),
        ("skips one", [1, 3]),
        ("out of order", [2, 1]),
        ("repeats", [1, 1]),
    ],
)
def test_request_numbers_must_run_from_one_without_gaps(tmp_path, name, numbers):
    pages = [
        _request(number, 2, kind="initial" if index == 0 else "pagination")
        for index, number in enumerate(numbers)
    ]
    telemetry = {endpoint: [_request(1, 4)] for endpoint in ENDPOINTS}
    telemetry["/customers"] = pages
    counts = {endpoint: {"received": 4, "parsed": 4, "failed": 0} for endpoint in ENDPOINTS}

    with pytest.raises(EvidenceError, match="request numbers are"):
        _write(tmp_path, manifest=_manifest(telemetry=telemetry, counts=counts))


@pytest.mark.parametrize(
    ("name", "kinds"),
    [
        ("opens with a pagination request", ["pagination", "pagination"]),
        ("a later request calls itself initial", ["initial", "initial"]),
    ],
)
def test_the_first_request_is_initial_and_the_rest_are_pagination(tmp_path, name, kinds):
    pages = [_request(index + 1, 2, kind=kind) for index, kind in enumerate(kinds)]
    telemetry = {endpoint: [_request(1, 4)] for endpoint in ENDPOINTS}
    telemetry["/customers"] = pages
    counts = {endpoint: {"received": 4, "parsed": 4, "failed": 0} for endpoint in ENDPOINTS}

    with pytest.raises(EvidenceError, match="request kinds are"):
        _write(tmp_path, manifest=_manifest(telemetry=telemetry, counts=counts))


def test_a_single_request_endpoint_is_still_accepted(tmp_path):
    """The sequence rule must not reject the ordinary unpaginated case."""
    written = _write(tmp_path)

    receipt = json.loads(written.read_text(encoding="utf-8"))
    for entry in receipt["source"]["endpoints"].values():
        assert [request["request_kind"] for request in entry["requests"]] == ["initial"]


# --- route provenance ------------------------------------------------------


def test_the_receipt_records_the_versioned_route_the_run_called(tmp_path):
    """base_url + api_prefix + endpoint key is the request path that was issued."""
    receipt = json.loads(_write(tmp_path).read_text(encoding="utf-8"))
    source = receipt["source"]

    assert source["base_url"] == "https://edp-main.example"
    assert source["api_prefix"] == "/api/v1"
    # Endpoint keys stay logical, so the prefix is the only thing that says "versioned".
    assert sorted(source["endpoints"]) == sorted(ENDPOINTS)
    assert (
        source["base_url"] + source["api_prefix"] + "/customers"
        == "https://edp-main.example/api/v1/customers"
    )


def test_a_root_mounted_read_records_the_empty_prefix_explicitly(tmp_path):
    """The fixtures and the local mock serve at the root; that is a value, not a gap."""
    receipt = build_receipt(
        run_id=RUN_ID,
        manifest=_manifest(api_prefix=""),
        dq_report=_dq_report(),
        git_commit=COMMIT,
        now=NOW,
    ).model_dump()

    assert "api_prefix" in receipt["source"]
    assert receipt["source"]["api_prefix"] == ""


def test_a_manifest_without_a_prefix_cannot_produce_a_receipt():
    """A run published before the manifest recorded the route cannot claim one now."""
    with pytest.raises(EvidenceError, match="no api_prefix"):
        build_receipt(
            run_id=RUN_ID,
            manifest=_manifest(api_prefix=None),
            dq_report=_dq_report(),
            git_commit=COMMIT,
            now=NOW,
        )


@pytest.mark.parametrize(
    ("label", "prefix"),
    [
        ("not a string", 1),
        ("not a string, boolean", True),
        ("relative path", "api/v1"),
        ("trailing slash", "/api/v1/"),
        ("empty segment", "//api/v1"),
        ("query string", "/api/v1?page=1"),
        ("fragment", "/api/v1#top"),
        ("query pair", "/api/v1&key=abc"),
        ("assignment", "/api/v1=1"),
        ("inner whitespace", "/api/ v1"),
        ("surrounding whitespace", " /api/v1"),
        ("api key header", "/api/v1/X-API-Key"),
        ("authorization header", "/api/v1?Authorization=Bearer+abc"),
        ("credential field", "/api/v1/api_key/abc"),
        ("secret value", "/api/v1/secret-abc"),
        # A pasted key is path-shaped and contains no telling word; only an allowlist
        # keeps it out of a permanent artifact.
        ("pasted key, no telling word", "/9f2c41ab7d6e40f8b1c35a07e2d94c18"),
        ("plausible but unlisted version", "/api/v2"),
        ("plausible but unlisted route", "/edp/api/v1"),
    ],
)
def test_a_malformed_or_unsafe_prefix_stops_the_receipt(label, prefix):
    with pytest.raises(EvidenceError):
        build_receipt(
            run_id=RUN_ID,
            manifest=_manifest(api_prefix=prefix),
            dq_report=_dq_report(),
            git_commit=COMMIT,
            now=NOW,
        )


def test_a_prefix_carrying_the_api_key_sentinel_never_reaches_a_receipt(tmp_path):
    """The redaction rule holds for the new field too: no credential, in any field."""
    with pytest.raises(EvidenceError):
        build_receipt(
            run_id=RUN_ID,
            manifest=_manifest(api_prefix=f"/api/v1?X-API-Key={SENTINELS['api_key']}"),
            dq_report=_dq_report(),
            git_commit=COMMIT,
            now=NOW,
        )


def test_only_reviewed_route_prefixes_may_reach_a_receipt():
    """The allowlist is the rule. Changing it is a visible, deliberate edit."""
    assert ALLOWED_API_PREFIXES == ("", "/api/v1")


def test_a_rejected_prefix_is_never_echoed_back(tmp_path):
    """The rejected value may be the secret itself, and errors reach consoles and logs."""
    pasted_key = SENTINELS["api_key"]

    with pytest.raises(EvidenceError) as raised:
        build_receipt(
            run_id=RUN_ID,
            manifest=_manifest(api_prefix=f"/{pasted_key}"),
            dq_report=_dq_report(),
            git_commit=COMMIT,
            now=NOW,
        )

    assert pasted_key not in str(raised.value)
    # And nothing was written: the refusal happens before any receipt exists.
    assert not list(tmp_path.glob("**/team_a_source_read.json"))


# --- the origin half of the route -----------------------------------------


@pytest.mark.parametrize(
    ("label", "base_url"),
    [
        ("missing", None),
        ("empty", ""),
        ("blank", "   "),
        ("not a string", 1),
        ("no scheme", "edp-main.example"),
        ("not http", "ftp://edp-main.example"),
        ("carries a path", "https://edp-main.example/api/v1"),
        ("carries a query", "https://edp-main.example?page=1"),
        ("carries a fragment", "https://edp-main.example#top"),
        ("carries userinfo", "https://user:pass@edp-main.example"),
    ],
)
def test_a_base_url_that_is_not_a_bare_origin_stops_the_receipt(label, base_url):
    """base_url + api_prefix + endpoint is only unambiguous when base_url is an origin."""
    manifest = _manifest(base_url=base_url)
    if base_url is None:
        del manifest["base_url"]

    with pytest.raises(EvidenceError):
        build_receipt(
            run_id=RUN_ID, manifest=manifest, dq_report=_dq_report(), git_commit=COMMIT, now=NOW
        )


def test_a_base_url_with_a_trailing_slash_is_recorded_as_a_clean_origin():
    """So the documented sum never produces a doubled slash."""
    receipt = build_receipt(
        run_id=RUN_ID,
        manifest=_manifest(base_url="https://edp-main.example/"),
        dq_report=_dq_report(),
        git_commit=COMMIT,
        now=NOW,
    ).model_dump()

    source = receipt["source"]
    assert source["base_url"] == "https://edp-main.example"
    assert (
        source["base_url"] + source["api_prefix"] + "/customers"
        == "https://edp-main.example/api/v1/customers"
    )


def test_a_rejected_base_url_never_echoes_its_credentials():
    """The userinfo in a base URL is exactly what must not reach a console or a log."""
    with pytest.raises(EvidenceError) as raised:
        build_receipt(
            run_id=RUN_ID,
            manifest=_manifest(base_url=f"https://admin:{SENTINELS['api_key']}@edp-main.example"),
            dq_report=_dq_report(),
            git_commit=COMMIT,
            now=NOW,
        )

    assert SENTINELS["api_key"] not in str(raised.value)
    assert "admin" not in str(raised.value)
