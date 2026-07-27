from datetime import date, datetime, timezone

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.customer360.identity import resolve_identities
from customer_intelligence.datasets.export import write_json_records
from customer_intelligence.datasets.feature_dataset import build_feature_dataset
from customer_intelligence.quality.audit import summarize_audit_events
from customer_intelligence.quality.checks import check_booking_references
from customer_intelligence.storage.manifests import write_manifest
from customer_intelligence.storage.snapshots import checksum_file, create_run_id, write_snapshot


def run_sprint1(client: TeamAClient, raw_dir, output_dir, report_dir, as_of_date: date) -> dict:
    started_at = datetime.now(timezone.utc).isoformat()
    run_id = create_run_id()

    source_customers = list(client.customers())
    customers_snapshot = write_snapshot(raw_dir, run_id, "customers", {"pages": client.raw_pages["/customers"]})

    hotels = list(client.hotels())
    hotels_snapshot = write_snapshot(raw_dir, run_id, "hotels", {"pages": client.raw_pages["/hotels"]})

    bookings = list(client.bookings())
    bookings_snapshot = write_snapshot(raw_dir, run_id, "bookings", {"pages": client.raw_pages["/bookings"]})

    # Transaction ingestion, needed now that Business Metrics reference
    # Transaction data (docs/sprint1/minh/total_revenue.md). Wiring
    # transactions into the Feature Dataset itself is S1-DATA-04's job once
    # S1-ANL-02 approves the formula; this only makes the raw data available.
    transactions = list(client.transactions())
    transactions_snapshot = write_snapshot(raw_dir, run_id, "transactions", {"pages": client.raw_pages["/transactions"]})

    resolution = resolve_identities(source_customers, client.parse_errors["/customers"], run_id=run_id)
    customers = resolution.accepted_customers

    referential = check_booking_references(
        bookings, client.parse_errors["/bookings"],
        customer_ids={c.id for c in customers}, hotel_ids={h.id for h in hotels},
        run_id=run_id,
    )

    checksums = {
        "customers": checksum_file(customers_snapshot),
        "hotels": checksum_file(hotels_snapshot),
        "bookings": checksum_file(bookings_snapshot),
        "transactions": checksum_file(transactions_snapshot),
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
        fetched_at=dict(client.fetched_at),
        checksums=checksums,
    )
    output_run_dir = output_dir / run_id
    write_json_records(output_run_dir / "customer_dataset.json", resolution.profiles)
    write_json_records(
        output_run_dir / "customer_feature_dataset.json",
        build_feature_dataset(customers, hotels, referential.valid_bookings, as_of_date),
    )
    quarantined_customer_count = (
        len({c.id for c in source_customers}) - len(customers)
    ) + len(client.parse_errors["/customers"])
    # Includes both referentially-invalid bookings (excluded from `bookings`) and
    # structurally-invalid ones that never made it into `bookings` at all.
    quarantined_booking_count = (len(bookings) - len(referential.valid_bookings)) + len(client.parse_errors["/bookings"])
    all_audit_events = resolution.audit_events + referential.audit_events
    write_json_records(report_dir / run_id / "data_quality_report.json", [{
        "run_id": run_id,
        "status": "TEMPLATE_INCOMPLETE",
        "quarantined_customer_count": quarantined_customer_count,
        "quarantined_booking_count": quarantined_booking_count,
        "audit_event_count": len(all_audit_events),
        # Count + example per issue type, per the S1-DATA-02/S1-DATA-03
        # acceptance criteria ("số lượng và ví dụ"); consumed as-is by S1-DATA-05.
        "issue_summary": summarize_audit_events(all_audit_events),
        "known_limitations": [
            "Cross-run stale_update detection is deferred (no persisted prior-run state yet).",
            "Transaction records are ingested but not yet consumed by Customer Feature Dataset; that mapping belongs to S1-DATA-04 pending S1-ANL-02.",
            "This template report does not satisfy the Sprint 1 Definition of Done; S1-DATA-05 publishes the full report.",
        ],
    }])
    return {"run_id": run_id, **counts}
