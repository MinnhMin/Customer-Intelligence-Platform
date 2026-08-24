from datetime import date, datetime, timezone

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.contracts.booking import BookingStatus
from customer_intelligence.customer360.identity import resolve_identities
from customer_intelligence.pipelines.admission import SourceMode, check_as_of_date_is_admissible
from customer_intelligence.datasets.export import write_json_records
from customer_intelligence.datasets.feature_dataset import build_feature_dataset
from customer_intelligence.quality.audit import summarize_audit_events
from customer_intelligence.quality.checks import check_booking_references, check_transactions
from customer_intelligence.storage.manifests import write_manifest
from customer_intelligence.storage.snapshots import checksum_file, create_run_id, write_snapshot


class HotelSourceParseError(RuntimeError):
    """Raised when /hotels returned rows Team B could not parse.

    Hotel is the one source that stops the run. Customers, bookings and
    transactions quarantine bad rows one at a time, on purpose: there, a broken
    row costs that row (identity_business_rules.md, section 11). /hotels is the
    master reference behind favorite_location, so a single unparsable hotel
    silently empties the location of every customer whose favourite it was --
    and the batch would still publish as COMPLETE. Stopping is the honest
    outcome; widening this to the other three endpoints is not.
    """


def run_sprint1(
    client: TeamAClient,
    raw_dir,
    output_dir,
    report_dir,
    as_of_date: date,
    *,
    source_mode: SourceMode | str = SourceMode.live,
) -> dict:
    # Admission check first: before any request to Team A, before a run id
    # exists and before a single directory is created. The default is the
    # strictest mode, so a caller that forgets to declare one is guarded
    # rather than exempt.
    check_as_of_date_is_admissible(source_mode, as_of_date)

    started_at = datetime.now(timezone.utc).isoformat()
    run_id = create_run_id()

    source_customers = list(client.customers())
    customers_snapshot = write_snapshot(raw_dir, run_id, "customers", {"pages": client.raw_pages["/customers"]})

    hotels = list(client.hotels())
    hotels_snapshot = write_snapshot(raw_dir, run_id, "hotels", {"pages": client.raw_pages["/hotels"]})

    bookings = list(client.bookings())
    bookings_snapshot = write_snapshot(raw_dir, run_id, "bookings", {"pages": client.raw_pages["/bookings"]})

    # Transaction ingestion, needed now that Business Metrics reference
    # Transaction data (docs/sprint1/minh/total_revenue.md).
    transactions = list(client.transactions())
    transactions_snapshot = write_snapshot(raw_dir, run_id, "transactions", {"pages": client.raw_pages["/transactions"]})

    # Hotel-only fail-fast. All four generators are materialised above, so
    # parse_errors is complete for every endpoint, and the raw snapshots are
    # already on disk: stopping here still leaves the evidence of what Team A
    # returned. Nothing downstream has been written yet, so no dataset, manifest
    # or Data Quality Report can claim a run that was never fit to publish.
    # The message carries the count only -- never a raw row, hotel name, address
    # or city, which would put source data into logs.
    invalid_hotel_count = len(client.parse_errors["/hotels"])
    if invalid_hotel_count:
        raise HotelSourceParseError(
            f"Hotel endpoint contains {invalid_hotel_count} invalid record(s); "
            "Sprint 1 stopped before publishing datasets."
        )

    # Ingestion counts, taken once all four generators are drained. Computing them
    # here also means an inconsistent count stops the run before any dataset,
    # report or manifest is written.
    ingestion_counts = client.ingestion_counts()
    # Telemetry is published on the same terms as the counts: only once every
    # source is materialised, the Hotel gate has passed and the counts add up.
    # It is validated at capture, so nothing unvalidated reaches the manifest.
    request_telemetry = {
        endpoint: list(entries) for endpoint, entries in sorted(client.request_telemetry.items())
    }

    resolution = resolve_identities(source_customers, client.parse_errors["/customers"], run_id=run_id)
    customers = resolution.accepted_customers
    accepted_customer_ids = {c.id for c in customers}

    # Referential quality report (S1-DATA-03): flags both customer- and
    # hotel-orphan bookings, deduplicates repeated booking.id, and quarantines
    # customer-orphan/conflicting-duplicate rows. Hotel-orphan bookings are
    # kept in `valid_bookings` -- feature_dataset_contract.md section 4
    # requires favorite_hotel_id to be kept even when the hotel_id doesn't
    # map to a Hotel record (only favorite_location is nulled downstream).
    referential = check_booking_references(
        bookings, client.parse_errors["/bookings"],
        customer_ids=accepted_customer_ids, hotel_ids={h.id for h in hotels},
        run_id=run_id,
    )

    bookings_by_id = {b.id: b for b in referential.valid_bookings}
    transaction_check = check_transactions(
        transactions, client.parse_errors["/transactions"], bookings_by_id, as_of_date, run_id=run_id,
    )
    # Metric scope per feature_dataset_contract.md: excludes customer-orphan
    # and duplicate-conflicting bookings, keeps hotel-orphan bookings so
    # booking_count/favorite_hotel_id still reflect them.
    metric_bookings = referential.valid_bookings

    feature_result = build_feature_dataset(
        customers, hotels, metric_bookings, transaction_check.valid_transactions, bookings_by_id,
        run_id=run_id, as_of_date=as_of_date,
    )
    output_run_dir = output_dir / run_id
    customer_dataset_path = write_json_records(output_run_dir / "customer_dataset.json", resolution.profiles)
    feature_dataset_path = write_json_records(output_run_dir / "customer_feature_dataset.json", feature_result.features)

    checksums = {
        "customers": checksum_file(customers_snapshot),
        "hotels": checksum_file(hotels_snapshot),
        "bookings": checksum_file(bookings_snapshot),
        "transactions": checksum_file(transactions_snapshot),
        # Output checksums, not just raw input -- S1-DATA-04 acceptance
        # criteria: "checksum đầu ra hoặc bằng chứng tương đương".
        "customer_dataset": checksum_file(customer_dataset_path),
        "customer_feature_dataset": checksum_file(feature_dataset_path),
    }
    # Raw counts as received from Team A (structurally valid + invalid) for
    # ingestion audit purposes -- distinct from the accepted/quarantined
    # counts in the Data Quality Report below.
    counts = {
        "customers": len(source_customers) + len(client.parse_errors["/customers"]),
        "hotels": len(hotels) + len(client.parse_errors["/hotels"]),
        "bookings": len(bookings) + len(client.parse_errors["/bookings"]),
        "transactions": len(transactions) + len(client.parse_errors["/transactions"]),
    }
    write_manifest(
        raw_dir / run_id / "manifest.json",
        run_id=run_id,
        as_of_date=as_of_date,
        started_at=started_at,
        counts=counts,
        endpoints=["/customers", "/hotels", "/bookings", "/transactions"],
        base_url=client.base_url,
        api_prefix=client.api_prefix,
        fetched_at=dict(client.fetched_at),
        checksums=checksums,
        ingestion_counts=ingestion_counts,
        request_telemetry=request_telemetry,
    )

    quarantined_customer_count = (
        len({c.id for c in source_customers}) - len(customers)
    ) + len(client.parse_errors["/customers"])
    # Row-accurate count: `referential.valid_bookings` retains hotel-orphan
    # bookings (kept for metrics) and dedupes same-contribution duplicates,
    # so this only counts rows genuinely excluded -- customer-orphans,
    # conflicting duplicates, and structurally-invalid rows.
    quarantined_booking_count = (len(bookings) - len(referential.valid_bookings)) + len(client.parse_errors["/bookings"])
    # Row-accurate count, not event count: a single duplicate-transaction.id
    # event can represent more than one excluded row (see check_transactions()).
    # Routine scope exclusions (pending/failed/refunded, past as_of_date) are
    # not Data Quality Issues and are not counted here.
    quarantined_transaction_count = transaction_check.quarantined_row_count
    # Booking Count Scope / Data Quality Checklist item 5: count distinct
    # customers affected by an orphan booking reference, not just booking rows.
    affected_customer_count = len({
        e["customer_id"] for e in referential.audit_events
        if e["event_type"] in ("orphan_booking_customer", "orphan_booking_hotel") and e["customer_id"] is not None
    })
    customer_orphan_booking_count = len([e for e in referential.audit_events if e["event_type"] == "orphan_booking_customer"])
    hotel_orphan_booking_count = len([e for e in referential.audit_events if e["event_type"] == "orphan_booking_hotel"])
    orphan_transaction_count = len([e for e in transaction_check.audit_events if e["event_type"] == "orphan_transaction_booking"])
    cancelled_booking_count = len([b for b in bookings if b.status == BookingStatus.cancelled])
    all_audit_events = resolution.audit_events + referential.audit_events + transaction_check.audit_events + feature_result.audit_events
    write_json_records(report_dir / run_id / "data_quality_report.json", [{
        "run_id": run_id,
        "status": "COMPLETE",
        "total_input_counts": counts,
        "output_row_counts": {
            "customer_dataset": len(resolution.profiles),
            "customer_feature_dataset": len(feature_result.features),
        },
        "quarantined_customer_count": quarantined_customer_count,
        "quarantined_booking_count": quarantined_booking_count,
        "quarantined_transaction_count": quarantined_transaction_count,
        "affected_customer_count": affected_customer_count,
        "audit_event_count": len(all_audit_events),
        # Count + example per issue type, per the S1-DATA-02/S1-DATA-03
        # acceptance criteria ("số lượng và ví dụ"); consumed as-is by S1-DATA-05.
        "issue_summary": summarize_audit_events(all_audit_events),
        # Reflects what was actually found, not just that a check ran --
        # `consistent=False` whenever check_booking_references()/check_transactions()
        # recorded a matching orphan-reference Data Quality Issue.
        "referential_consistency": {
            "customer_to_booking": {
                "checked": True, "consistent": customer_orphan_booking_count == 0,
                "issue_count": customer_orphan_booking_count,
            },
            "booking_to_hotel": {
                "checked": True, "consistent": hotel_orphan_booking_count == 0,
                "issue_count": hotel_orphan_booking_count,
            },
            "transaction_to_booking": {
                "checked": True, "consistent": orphan_transaction_count == 0,
                "issue_count": orphan_transaction_count,
            },
        },
        "cancelled_booking_handling": {
            "cancelled_booking_count": cancelled_booking_count,
            "confirmation": (
                "Cancelled bookings excluded from Booking Count Scope and Completed Booking Scope "
                "(docs/sprint1/minh/valid_booking_scope.md); their Transactions excluded from Paid "
                "Transaction Scope as cancelled_parent_booking (docs/sprint1/minh/total_revenue.md)."
            ),
        },
        "reproducibility_evidence": {
            "snapshot_and_output_checksums": f"manifest.json (run_id={run_id}), field snapshot_checksums",
            "automated_proof": "tests/integration/test_sprint1_pipeline.py::test_sprint1_pipeline_is_reproducible_for_same_input",
        },
        "known_limitations": [
            "Cross-run stale_update detection is deferred (no persisted prior-run state yet).",
        ],
    }])
    return {"run_id": run_id, **counts}
