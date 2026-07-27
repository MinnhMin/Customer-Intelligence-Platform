from datetime import date

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.customer360.identity import resolve_identities
from customer_intelligence.datasets.export import write_json_records
from customer_intelligence.datasets.feature_dataset import build_feature_dataset
from customer_intelligence.quality.audit import summarize_audit_events
from customer_intelligence.quality.checks import check_booking_references
from customer_intelligence.storage.manifests import write_manifest
from customer_intelligence.storage.snapshots import checksum_file, create_run_id, write_snapshot


def run_sprint1(client: TeamAClient, raw_dir, output_dir, report_dir, as_of_date: date) -> dict:
    run_id = create_run_id()

    source_customers = list(client.customers())
    customers_snapshot = write_snapshot(raw_dir, run_id, "customers", {"pages": client.raw_pages["/customers"]})

    hotels = list(client.hotels())
    hotels_snapshot = write_snapshot(raw_dir, run_id, "hotels", {"pages": client.raw_pages["/hotels"]})

    bookings = list(client.bookings())
    bookings_snapshot = write_snapshot(raw_dir, run_id, "bookings", {"pages": client.raw_pages["/bookings"]})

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
    }
    counts = {"customers": len(customers), "hotels": len(hotels), "bookings": len(bookings)}
    write_manifest(
        raw_dir / run_id / "manifest.json",
        run_id=run_id,
        as_of_date=as_of_date,
        counts=counts,
        endpoints=["/customers", "/hotels", "/bookings"],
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
    quarantined_customer_count = len({c.id for c in source_customers}) - len(customers)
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
            "This template report does not satisfy the Sprint 1 Definition of Done; S1-DATA-05 publishes the full report.",
        ],
    }])
    return {"run_id": run_id, **counts}
