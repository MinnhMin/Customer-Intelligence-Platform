from datetime import date

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.customer360.identity import canonical_customers
from customer_intelligence.datasets.customer_dataset import build_customer_dataset
from customer_intelligence.datasets.export import write_json_records
from customer_intelligence.datasets.feature_dataset import build_feature_dataset
from customer_intelligence.quality.checks import orphan_bookings
from customer_intelligence.storage.manifests import write_manifest
from customer_intelligence.storage.snapshots import checksum_file, create_run_id, write_snapshot


def run_sprint1(client: TeamAClient, raw_dir, output_dir, report_dir, as_of_date: date) -> dict:
    run_id = create_run_id()
    source_customers = list(client.customers())
    hotels = list(client.hotels())
    bookings = list(client.bookings())
    customers = canonical_customers(source_customers)
    snapshot_paths = {
        "customers": write_snapshot(raw_dir, run_id, "customers", {"pages": client.raw_pages["/customers"]}),
        "hotels": write_snapshot(raw_dir, run_id, "hotels", {"pages": client.raw_pages["/hotels"]}),
        "bookings": write_snapshot(raw_dir, run_id, "bookings", {"pages": client.raw_pages["/bookings"]}),
    }
    checksums = {name: checksum_file(path) for name, path in snapshot_paths.items()}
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
    write_json_records(output_run_dir / "customer_dataset.json", build_customer_dataset(customers))
    write_json_records(output_run_dir / "customer_feature_dataset.json", build_feature_dataset(customers, hotels, bookings, as_of_date))
    write_json_records(report_dir / run_id / "data_quality_report.json", [{
        "run_id": run_id,
        "status": "TEMPLATE_INCOMPLETE",
        "duplicate_customer_count": len(source_customers) - len(customers),
        "orphan_booking_count": len(orphan_bookings(customers, hotels, bookings)),
        "known_limitations": [
            "Email/phone/null/conflict checks and quarantine details are not yet implemented.",
            "This template report does not satisfy the Sprint 1 Definition of Done.",
        ],
    }])
    return {"run_id": run_id, **counts}
