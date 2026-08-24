"""Deterministic S2-ANL-04 reconciliation fixture generator (runtime module + CLI).

This produces MOCK acceptance data only -- NOT production data. It builds raw Team A pages
(customers, hotels, bookings, transactions) entirely in code, feeds them through the real
Sprint 1 -> Sprint 2 pipeline (identity + feature dataset -> pre-validation -> RFM scoring
-> segmentation -> published Customer Score Dataset), and writes the real JSON artifacts to
disk so the Insight API and Dashboard can be pointed at the same snapshot for reconciliation.

Run as a command to generate a runtime workspace:

    python -m customer_intelligence.reconciliation.fixture --workspace-dir data/reconciliation_fixture

Design invariants (see docs/sprint2/minh/reconciliation_implementation.md):

* Exactly 100 customers, 100 bookings, 15 static reference hotels, 100 paid USD
  transactions (one per booking). New Customers have no booking/transaction.
* Customer/booking distribution: VIP 5/25, High Value 15/30, Potential 30/30,
  New Customer 35/0, Churn Risk 10/10, Inactive 5/5.
* ``include_pending_paid_customer=True`` adds one further customer (id 101) on top of that
  design: a single ``pending`` Booking carrying a ``paid`` Transaction, for tests that need
  Booking Count Scope and Paid Transaction Scope to pull apart. It is opt-in so the
  acceptance workspace, the mock Team A server and every existing consumer keep the exact
  100-customer distribution they document; see PENDING_PAID_CUSTOMER_ID below.
* Segments come from the real rules; no segment/score is written directly. Inputs are shaped
  so each customer lands in the intended segment under the current rule/precedence.
* Hotel name/address/city and hotel_id 1..15 are a static reference list (Vietnamese Unicode
  kept verbatim); country/star_rating/description/created_at/updated_at are minimal
  deterministic *technical* fixture values, not real hotel data.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.config import Settings
from customer_intelligence.pipelines.admission import SourceMode
from customer_intelligence.pipelines.sprint1 import run_sprint1
from customer_intelligence.pipelines.sprint2 import (
    run_sprint2_prevalidation,
    run_sprint2_score_dataset,
    run_sprint2_scoring,
    run_sprint2_segmentation,
)
from customer_intelligence.storage.snapshots import checksum_file

AS_OF_DATE = date(2026, 7, 23)
DATA_VERSION = "sprint1"
DEFAULT_WORKSPACE_DIR = Path("data/reconciliation_fixture")
MANIFEST_FILENAME = "reconciliation_fixture_manifest.json"

# Marker written into every fixture manifest so --clean can positively identify a workspace
# this generator produced -- location alone is not enough to authorize deletion.
FIXTURE_MARKER = "s2-anl-04-reconciliation-fixture"
FIXTURE_MANIFEST_VERSION = 1
# The default fixture always produces exactly these counts, regardless of as_of_date. They
# describe the generated workspace and the manifest, which never include the opt-in
# pending+paid customer.
EXPECTED_COUNTS = {"customers": 100, "bookings": 100, "hotels": 15, "transactions": 100}

# Metric-contract edge case. Team B reads revenue from paid Transactions and counts only
# confirmed/completed Bookings, so one pending Booking with a paid Transaction against it must
# publish booking_count 0 and revenue from the payment. The booking amount is deliberately a
# different number from the paid amount, so an assertion on total_revenue can only hold if the
# value came from the Transaction rather than from Booking.total_amount.
PENDING_PAID_CUSTOMER_ID = 101
PENDING_PAID_BOOKING_AMOUNT = "250.00"
PENDING_PAID_TRANSACTION_AMOUNT = "100.00"
# Segment the current rules place it in: no valid booking and a profile far older than the
# New Customer window leave it on the Potential fallback. Recorded here so a rule change that
# moves it shows up as a failed expectation instead of a silent shift in coverage.
PENDING_PAID_SEGMENT = "Potential"
# Booking date sits a few days before as_of_date, so the booking is inside the snapshot and
# is excluded by its status alone, not by the as_of_date boundary.
PENDING_PAID_RECENCY_DAYS = 5

# Project root (…/Customer-Intelligence), derived from this module's location:
# src/customer_intelligence/reconciliation/fixture.py -> parents[3].
_PROJECT_ROOT = Path(__file__).resolve().parents[3]

# New Customer profiles are created exactly 10 days before as_of (rule window 0..30).
# Non-New customers are created well before as_of; their exact age never affects
# segmentation (they have bookings, so booking_count > 0), it only keeps created_at safely
# earlier than any booking. Both are derived from as_of_date, never hard-coded to one date.
_NEW_CUSTOMER_AGE_DAYS = 10
_NON_NEW_CREATED_AGE_DAYS = 800

# The committed reconciliation distribution the generated dataset must reproduce.
EXPECTED_DISTRIBUTION: dict[str, int] = {
    "VIP": 5,
    "High Value": 15,
    "Potential": 30,
    "New Customer": 35,
    "Churn Risk": 10,
    "Inactive": 5,
}

# Technical, non-real placeholder values for Hotel contract fields absent from the static
# reference list. Fixture-technical; never presented as real hotel attributes.
_FIXTURE_STAR_RATING = 3
_FIXTURE_HOTEL_DESCRIPTION = (
    "Reconciliation fixture hotel; technical placeholder, not real hotel data."
)


class FixtureError(RuntimeError):
    """Raised when the fixture cannot be generated or fails post-generation validation."""


def _fixture_timestamp(day: date) -> str:
    """Deterministic technical timestamp at UTC midnight of ``day`` (derived from as_of_date).

    Used for hotel/booking/transaction created_at/updated_at. For a transaction this is
    ``as_of_date`` 00:00Z, which is always before the snapshot cutoff (next-day Vietnam
    midnight = ``as_of_date`` 17:00Z), so transactions stay in-scope for any as_of_date.
    """
    return f"{day.isoformat()}T00:00:00Z"


# --- Static hotel reference list -------------------------------------------------------

# name/address/city and hotel_id 1..15 kept verbatim (Vietnamese Unicode preserved).
# Static list, not read from any runtime file.
_HOTEL_REFERENCE: tuple[tuple[str, str, str], ...] = (
    (
        "Phú Quốc",
        "VinHolidays Fiesta Phú Quốc",
        "Khu Du lịch Bãi Dài, khu phố Gành Dầu, Đặc khu Phú Quốc, tỉnh An Giang",
    ),
    (
        "Phú Quốc",
        "Vinpearl Wonderworld Phú Quốc",
        "Khu Du lịch Bãi Dài, khu phố Gành Dầu, Đặc khu Phú Quốc, tỉnh An Giang",
    ),
    (
        "Phú Quốc",
        "Vinpearl Resort & Spa Phú Quốc",
        "Bãi Dài, Gành Dầu, Phú Quốc, An Giang, Việt Nam",
    ),
    (
        "Nha Trang",
        "Hòn Tằm Resort",
        "Đảo Hòn Tằm, Phường Nha Trang, Tỉnh Khánh Hòa, Việt Nam",
    ),
    (
        "Nha Trang",
        "Vinpearl Resort & Spa Nha Trang Bay",
        "Đảo Hòn Tre, Nha Trang, Khánh Hòa, Việt Nam",
    ),
    (
        "Nha Trang",
        "Vinpearl Resort Nha Trang",
        "Đảo Hòn Tre, Phường Nha Trang, Khánh Hòa, Việt Nam",
    ),
    (
        "Nha Trang",
        "Vinpearl Luxury Nha Trang",
        "Đảo Hòn Tre, Nha Trang, Khánh Hòa, Việt Nam",
    ),
    (
        "Nha Trang",
        "Vinpearl Beachfront Nha Trang",
        "78 - 80 Đ. Trần Phú, P.Nha Trang, Khánh Hòa",
    ),
    (
        "Nha Trang",
        "Vinpearl Empire Nha Trang, Affiliated by Meliá",
        "44-46 đường Lê Thánh Tôn, phường Nha Trang, tỉnh Khánh Hòa",
    ),
    (
        "Hội An",
        "Vinpearl Resort & Golf Nam Hội An",
        "Đường Võ Chí Công, Xã Thăng An, Thành phố Đà Nẵng, Việt Nam",
    ),
    (
        "Hà Tĩnh",
        "Vinpearl Cua Sot Resort, Affiliated by Meliá",
        "Thịnh Lộc, Lộc Hà, Hà Tĩnh",
    ),
    (
        "Hà Tĩnh",
        "Vinpearl Ha Tinh, Affiliated by Meliá",
        "Hàm Nghi, Hà Huy Tập, Hà Tĩnh",
    ),
    (
        "Nghệ An",
        "Vinpearl Cua Hoi Resort, Affiliated by Meliá",
        "Đường Bình Minh, Phường Cửa Lò, Nghệ An",
    ),
    (
        "Bắc Ninh",
        "Vinpearl Hotel Bắc Ninh",
        "Km 1+200 Đường Trần Hưng Đạo, phường Kinh Bắc, tỉnh Bắc Ninh",
    ),
    (
        "Quảng Ninh",
        "Vinpearl Resort & Spa Hạ Long",
        "Đảo Rều, Bãi Cháy, Thành phố Hạ Long, Tỉnh Quảng Ninh",
    ),
)


def _reference_hotels() -> list[dict]:
    """The 15 static reference hotels with hotel_id 1..15 in order (no file IO)."""
    hotels = [
        {"hotel_id": index, "name": name, "address": address, "city": city}
        for index, (city, name, address) in enumerate(_HOTEL_REFERENCE, start=1)
    ]
    if [hotel["hotel_id"] for hotel in hotels] != list(range(1, 16)):
        raise FixtureError(
            f"Expected 15 hotels numbered 1..15, got {[h['hotel_id'] for h in hotels]}."
        )
    return hotels


# --- customer / booking design --------------------------------------------------------


@dataclass(frozen=True)
class _BookingSpec:
    hotel_id: int
    recency_days: int
    amount: str
    status: str = "completed"
    # Paid Transaction amount when it differs from the booking amount (a deposit against a
    # booking that is not settled yet). None means the transaction pays ``amount`` in full.
    transaction_amount: str | None = None
    # Timestamp the Transaction at the booking date instead of the shared fixture timestamp,
    # which puts the payment strictly before as_of_date rather than at 00:00Z on it. Both are
    # inside the snapshot; this one just makes "paid before the snapshot date" explicit.
    transaction_at_booking_date: bool = False


@dataclass(frozen=True)
class _CustomerSpec:
    customer_id: int
    segment: str
    is_new: bool
    bookings: tuple[_BookingSpec, ...]


def _customer_specs(*, include_pending_paid_customer: bool = False) -> list[_CustomerSpec]:
    """Deterministic per-customer input design that lands each customer in its segment.

    ``include_pending_paid_customer`` appends the opt-in metric-contract edge case described
    at PENDING_PAID_CUSTOMER_ID; it is off by default so the acceptance counts stay fixed.
    """
    specs: list[_CustomerSpec] = []

    # VIP: ids 1..5, 5 completed bookings each (25 total), recent, high revenue -> VIP.
    # Amounts alternate so VIP customer_scores vary (92 vs 83), exercising VIP-list ordering.
    # Hotels split 3/2 so favorite_hotel_id is a repeated hotel (verifiable).
    vip_amount = {1: "60.00", 2: "150.00", 3: "60.00", 4: "150.00", 5: "60.00"}
    vip_hotels = {
        1: (1, 1, 1, 2, 2),
        2: (3, 3, 3, 4, 4),
        3: (5, 5, 5, 6, 6),
        4: (7, 7, 7, 8, 8),
        5: (9, 9, 9, 10, 10),
    }
    for customer_id in range(1, 6):
        bookings = tuple(
            _BookingSpec(hotel_id, 10, vip_amount[customer_id])
            for hotel_id in vip_hotels[customer_id]
        )
        specs.append(_CustomerSpec(customer_id, "VIP", False, bookings))

    # High Value: ids 6..20, 2 completed bookings each (30 total), recency 120d, mid revenue.
    for customer_id in range(6, 21):
        hotel_id = 11 + ((customer_id - 6) % 5)  # covers hotels 11..15
        bookings = (
            _BookingSpec(hotel_id, 120, "40.00"),
            _BookingSpec(hotel_id, 120, "40.00"),
        )
        specs.append(_CustomerSpec(customer_id, "High Value", False, bookings))

    # Potential: ids 21..50, 1 booking each (30 total), recent, low revenue -> fallback.
    for customer_id in range(21, 51):
        hotel_id = ((customer_id - 21) % 15) + 1
        specs.append(
            _CustomerSpec(
                customer_id, "Potential", False, (_BookingSpec(hotel_id, 10, "30.00"),)
            )
        )

    # New Customer: ids 51..85, no bookings, profile created recently -> New Customer.
    for customer_id in range(51, 86):
        specs.append(_CustomerSpec(customer_id, "New Customer", True, ()))

    # Churn Risk: ids 86..95, 1 booking each (10 total), recency 200d (181..365) -> Churn.
    for customer_id in range(86, 96):
        hotel_id = ((customer_id - 86) % 15) + 1
        specs.append(
            _CustomerSpec(
                customer_id,
                "Churn Risk",
                False,
                (_BookingSpec(hotel_id, 200, "100.00"),),
            )
        )

    # Inactive: ids 96..100, 1 booking each (5 total), recency 400d (>365) -> Inactive.
    for customer_id in range(96, 101):
        hotel_id = ((customer_id - 96) % 15) + 1
        specs.append(
            _CustomerSpec(
                customer_id, "Inactive", False, (_BookingSpec(hotel_id, 400, "100.00"),)
            )
        )

    if include_pending_paid_customer:
        specs.append(
            _CustomerSpec(
                PENDING_PAID_CUSTOMER_ID,
                PENDING_PAID_SEGMENT,
                False,
                (
                    _BookingSpec(
                        1,
                        PENDING_PAID_RECENCY_DAYS,
                        PENDING_PAID_BOOKING_AMOUNT,
                        status="pending",
                        transaction_amount=PENDING_PAID_TRANSACTION_AMOUNT,
                        transaction_at_booking_date=True,
                    ),
                ),
            )
        )

    return specs


# --- raw Team A page construction -----------------------------------------------------


def _envelope(name: str, data: list[dict]) -> dict:
    return {"success": True, "message": f"{name} retrieved", "data": data}


def _hotel_records(hotels: list[dict], timestamp: str) -> list[dict]:
    return [
        {
            "id": hotel["hotel_id"],
            "name": hotel["name"],
            "address": hotel["address"],
            "city": hotel["city"],
            "country": "Vietnam",
            "star_rating": _FIXTURE_STAR_RATING,
            "description": _FIXTURE_HOTEL_DESCRIPTION,
            "created_at": timestamp,
            "updated_at": timestamp,
        }
        for hotel in hotels
    ]


def _customer_record(spec: _CustomerSpec, as_of_date: date) -> dict:
    age_days = _NEW_CUSTOMER_AGE_DAYS if spec.is_new else _NON_NEW_CREATED_AGE_DAYS
    created_at = _fixture_timestamp(as_of_date - timedelta(days=age_days))
    return {
        "id": spec.customer_id,
        "full_name": f"Reconciliation Customer {spec.customer_id:03d}",
        "email": f"customer{spec.customer_id:03d}@fixture.internal",
        "phone": f"0910{spec.customer_id:06d}",
        "date_of_birth": "1990-01-01",
        "gender": "female" if spec.customer_id % 2 else "male",
        "nationality": "Vietnamese",
        "created_at": created_at,
        "updated_at": created_at,
    }


def _booking_and_transaction_records(
    specs: list[_CustomerSpec],
    as_of_date: date,
    timestamp: str,
) -> tuple[list[dict], list[dict]]:
    bookings: list[dict] = []
    transactions: list[dict] = []
    next_id = 1
    for spec in specs:
        for booking in spec.bookings:
            booking_date = as_of_date - timedelta(days=booking.recency_days)
            bookings.append(
                {
                    "id": next_id,
                    "customer_id": spec.customer_id,
                    "hotel_id": booking.hotel_id,
                    "promotion_id": None,
                    "booking_date": booking_date.isoformat(),
                    "check_in": (booking_date + timedelta(days=1)).isoformat(),
                    "check_out": (booking_date + timedelta(days=3)).isoformat(),
                    "status": booking.status,
                    "currency": "USD",
                    "total_amount": booking.amount,
                    "created_at": timestamp,
                    "updated_at": timestamp,
                }
            )
            transaction_timestamp = (
                _fixture_timestamp(booking_date) if booking.transaction_at_booking_date else timestamp
            )
            transactions.append(
                {
                    "id": next_id,
                    "booking_id": next_id,
                    "payment_method": "credit_card",
                    "amount": booking.transaction_amount or booking.amount,
                    "currency": "USD",
                    "status": "paid",
                    "provider_ref": None,
                    "created_at": transaction_timestamp,
                    "updated_at": transaction_timestamp,
                }
            )
            next_id += 1
    return bookings, transactions


def build_raw_pages(
    hotels: list[dict], specs: list[_CustomerSpec], as_of_date: date
) -> dict[str, dict]:
    # All technical timestamps derive from as_of_date (transaction created_at stays before
    # the as_of snapshot cutoff for any date).
    timestamp = _fixture_timestamp(as_of_date)
    customers = [_customer_record(spec, as_of_date) for spec in specs]
    bookings, transactions = _booking_and_transaction_records(
        specs, as_of_date, timestamp
    )
    return {
        "customers": _envelope("Customers", customers),
        "hotels": _envelope("Hotels", _hotel_records(hotels, timestamp)),
        "bookings": _envelope("Bookings", bookings),
        "transactions": _envelope("Transactions", transactions),
    }


def _mock_transport(pages: dict[str, dict]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json=pages[name], request=request)

    return httpx.MockTransport(handler)


# --- fixture assembly -----------------------------------------------------------------


@dataclass(frozen=True)
class ReconciliationFixture:
    output_dir: Path
    report_dir: Path
    raw_dir: Path
    as_of_date: date
    source_run_id: str
    final_run_id: str
    source_mode: str
    team_a_base_url: str | None
    hotels: list[dict]
    customer_ids_by_segment: dict[str, list[int]]
    # Counts and distribution implied by the specs this fixture was built from, so a variant
    # (see include_pending_paid_customer) validates and manifests against itself rather than
    # against the default fixture's module-level constants.
    expected_counts: dict[str, int]
    expected_distribution: dict[str, int]
    vip_favorite_hotel: dict[int, int]

    def settings(self) -> Settings:
        """One Settings for both the API (source + score run) and the Dashboard (score run)."""
        return Settings(
            output_dir=self.output_dir,
            report_dir=self.report_dir,
            source_run_id=self.source_run_id,
            score_dataset_run_id=self.final_run_id,
        )


def build_reconciliation_fixture(
    base_dir: Path,
    *,
    as_of_date: date = AS_OF_DATE,
    team_a_base_url: str | None = None,
    include_pending_paid_customer: bool = False,
) -> ReconciliationFixture:
    """Build raw data under ``base_dir`` and run the full Sprint 1 -> Sprint 2 pipeline.

    Creates ``base_dir/{raw,output,reports}`` and writes real JSON artifacts. Never
    overwrites an existing run: each run gets its own timestamped run id.

    ``include_pending_paid_customer`` adds the opt-in metric-contract edge case
    (PENDING_PAID_CUSTOMER_ID) to the generated source data. The returned
    ``expected_distribution`` follows the specs actually used, so it reports Potential + 1
    when the edge case is included; ``EXPECTED_DISTRIBUTION`` keeps describing the default.
    """
    hotels = _reference_hotels()
    specs = _customer_specs(include_pending_paid_customer=include_pending_paid_customer)
    pages = build_raw_pages(hotels, specs, as_of_date)

    base_dir = Path(base_dir)
    output_dir = base_dir / "output"
    report_dir = base_dir / "reports"
    raw_dir = base_dir / "raw"

    # Note: the local `source_mode` below is the provenance recorded in the
    # fixture manifest ("mock_transport" or "http"). It is a different thing
    # from the pipeline SourceMode passed to run_sprint1, which is always
    # `fixture` here: both branches build a fixture workspace, so neither is
    # subject to the live as_of_date guard.
    if team_a_base_url is None:
        source_mode = "mock_transport"
        transport = _mock_transport(pages)
        with httpx.Client(
            base_url="http://team-a", transport=transport
        ) as http_client, TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            sprint1 = run_sprint1(
                client, raw_dir, output_dir, report_dir, as_of_date, source_mode=SourceMode.fixture,
            )
    else:
        source_mode = "http"
        # team_a_mock mounts the four endpoints under /api/v1, and the base URL is an
        # origin only, so the prefix is passed separately here as it is everywhere else.
        with TeamAClient(team_a_base_url, api_prefix="/api/v1") as client:
            sprint1 = run_sprint1(
                client, raw_dir, output_dir, report_dir, as_of_date, source_mode=SourceMode.fixture,
            )
    source_run_id = sprint1["run_id"]

    prevalidation = run_sprint2_prevalidation(source_run_id, output_dir, report_dir)
    if prevalidation["status"] != "COMPLETE":
        raise FixtureError(f"Fixture pre-validation was not COMPLETE: {prevalidation}")
    scoring = run_sprint2_scoring(
        source_run_id, prevalidation["run_id"], output_dir, report_dir
    )
    segmentation = run_sprint2_segmentation(
        source_run_id, prevalidation["run_id"], output_dir, report_dir
    )
    score_dataset = run_sprint2_score_dataset(
        source_run_id,
        prevalidation["run_id"],
        scoring["run_id"],
        segmentation["run_id"],
        output_dir,
        report_dir,
    )

    customer_ids_by_segment: dict[str, list[int]] = {}
    for spec in specs:
        customer_ids_by_segment.setdefault(spec.segment, []).append(spec.customer_id)
    expected_distribution = {
        segment: len(ids) for segment, ids in customer_ids_by_segment.items()
    }
    # One paid transaction per booking, so bookings and transactions always agree.
    booking_count = sum(len(spec.bookings) for spec in specs)
    expected_counts = {
        "customers": len(specs),
        "bookings": booking_count,
        "hotels": len(hotels),
        "transactions": booking_count,
    }
    # For each VIP the favorite is the hotel booked 3x (first hotel in its split).
    vip_favorite_hotel = {
        spec.customer_id: spec.bookings[0].hotel_id
        for spec in specs
        if spec.segment == "VIP"
    }

    return ReconciliationFixture(
        output_dir=output_dir,
        report_dir=report_dir,
        raw_dir=raw_dir,
        as_of_date=as_of_date,
        source_run_id=source_run_id,
        final_run_id=score_dataset["run_id"],
        source_mode=source_mode,
        team_a_base_url=team_a_base_url,
        hotels=hotels,
        customer_ids_by_segment=customer_ids_by_segment,
        expected_counts=expected_counts,
        expected_distribution=expected_distribution,
        vip_favorite_hotel=vip_favorite_hotel,
    )


# --- runtime generation: paths, manifest, validation, CLI -----------------------------


def _artifact_paths(fixture: ReconciliationFixture, base_dir: Path) -> dict[str, str]:
    """Artifact paths relative to the workspace base_dir (POSIX style for the manifest)."""

    def rel(path: Path) -> str:
        return path.relative_to(base_dir).as_posix()

    source = fixture.source_run_id
    final = fixture.final_run_id
    return {
        "raw_dir": rel(fixture.raw_dir / source),
        "output_dir": rel(fixture.output_dir),
        "report_dir": rel(fixture.report_dir),
        "customer_dataset": rel(fixture.output_dir / source / "customer_dataset.json"),
        "customer_feature_dataset": rel(
            fixture.output_dir / source / "customer_feature_dataset.json"
        ),
        "customer_score_dataset": rel(
            fixture.output_dir / "sprint2" / final / "customer_score_dataset.json"
        ),
        "score_dataset_result": rel(
            fixture.report_dir / "sprint2" / final / "score_dataset_result.json"
        ),
    }


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def validate_generated(fixture: ReconciliationFixture, base_dir: Path) -> dict:
    """Validate the on-disk artifacts; raise FixtureError with context on any mismatch.

    Checks against the specs the fixture was built from (``fixture.expected_counts`` and
    ``fixture.expected_distribution``), not the default fixture's module-level constants, so
    a variant such as ``include_pending_paid_customer`` is validated as itself.

    Returns the observed counts/distribution used in the manifest.
    """
    paths = _artifact_paths(fixture, base_dir)
    score_dataset_path = base_dir / paths["customer_score_dataset"]
    report_path = base_dir / paths["score_dataset_result"]

    expected_counts = fixture.expected_counts
    score_rows = _read_json(score_dataset_path)
    if len(score_rows) != expected_counts["customers"]:
        raise FixtureError(
            f"Expected {expected_counts['customers']} valid Customer Score Dataset rows, "
            f"got {len(score_rows)}."
        )

    distribution: dict[str, int] = {}
    for row in score_rows:
        distribution[row["segment"]] = distribution.get(row["segment"], 0) + 1
    if distribution != fixture.expected_distribution:
        raise FixtureError(
            f"Segment distribution mismatch: expected {fixture.expected_distribution}, "
            f"got {distribution}."
        )

    report = _read_json(report_path)[0]
    if report.get("status") != "COMPLETE":
        raise FixtureError(
            f"Score dataset report status is not COMPLETE: {report.get('status')}."
        )
    if report.get("source_run_id") != fixture.source_run_id:
        raise FixtureError(
            "Score dataset report source_run_id does not match the source run (broken lineage)."
        )
    expected_checksum = report.get("dataset_checksum")
    actual_checksum = checksum_file(score_dataset_path)
    if expected_checksum != actual_checksum:
        raise FixtureError(
            "Score dataset checksum does not match its report (artifact/report out of sync)."
        )

    raw_bookings = _read_json(base_dir / paths["raw_dir"] / "bookings.json")["pages"][
        0
    ]["data"]
    raw_transactions = _read_json(base_dir / paths["raw_dir"] / "transactions.json")[
        "pages"
    ][0]["data"]
    if len(raw_bookings) != expected_counts["bookings"]:
        raise FixtureError(
            f"Expected {expected_counts['bookings']} raw bookings, got {len(raw_bookings)}."
        )
    if len(raw_transactions) != expected_counts["transactions"]:
        raise FixtureError(
            f"Expected {expected_counts['transactions']} raw transactions, "
            f"got {len(raw_transactions)}."
        )
    if len(fixture.hotels) != expected_counts["hotels"]:
        raise FixtureError(
            f"Expected {expected_counts['hotels']} hotels, got {len(fixture.hotels)}."
        )

    return {
        "counts": {
            "customers": len(score_rows),
            "bookings": len(raw_bookings),
            "hotels": len(fixture.hotels),
            "transactions": len(raw_transactions),
        },
        "segment_distribution": distribution,
    }


def _build_manifest(
    fixture: ReconciliationFixture, base_dir: Path, observed: dict
) -> dict:
    return {
        "fixture_marker": FIXTURE_MARKER,
        "manifest_version": FIXTURE_MANIFEST_VERSION,
        "source_run_id": fixture.source_run_id,
        "score_dataset_run_id": fixture.final_run_id,
        "source_mode": fixture.source_mode,
        "team_a_base_url": fixture.team_a_base_url,
        "as_of_date": fixture.as_of_date.isoformat(),
        "data_version": DATA_VERSION,
        "counts": observed["counts"],
        "segment_distribution": observed["segment_distribution"],
        "artifacts": _artifact_paths(fixture, base_dir),
        "generated_at": datetime.now(UTC).isoformat(),
        "note": "Mock reconciliation fixture (S2-ANL-04). Not production data; do not commit.",
    }


def _is_within(path: Path, root: Path) -> bool:
    """True if ``path`` is ``root`` or a descendant of it (resolved paths, no string prefix)."""
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _ensure_removable_workspace(workspace_dir: Path) -> Path:
    """Validate that ``workspace_dir``'s location is safe for --clean; never deletes anything.

    Only a strict subdirectory of the project root or the system temp directory may be
    removed. A filesystem/drive root, the project root itself, the current working directory
    when it is the project root, the system temp root, or any path outside those two roots is
    refused with a FixtureError -- so ``--workspace-dir . --clean`` or a stray drive path can
    never wipe the repository. Location is necessary but not sufficient; see
    :func:`_ensure_is_fixture_workspace`. Returns the resolved target on success.
    """
    target = workspace_dir.resolve()
    temp_root = Path(tempfile.gettempdir()).resolve()
    allowed_roots = (_PROJECT_ROOT, temp_root)

    if target.parent == target:
        raise FixtureError(
            f"Refusing to --clean {target}: it is a filesystem/drive root; nothing was deleted."
        )
    if target in allowed_roots:
        raise FixtureError(
            f"Refusing to --clean {target}: it is a protected root (project root or system temp); nothing was deleted."
        )
    if not any(_is_within(target, root) for root in allowed_roots):
        raise FixtureError(
            f"Refusing to --clean {target}: it is outside the project root and the system temp "
            "directory; nothing was deleted."
        )
    return target


def _is_nonempty_str(value) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _is_positive_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _is_iso_date(value) -> bool:
    if not isinstance(value, str):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _fixture_manifest_problems(manifest) -> list[str]:
    """Minimal but explicit schema check; returns human-readable problems (empty if valid).

    This identifies a workspace the CLI produced, and the CLI generates the default fixture
    only -- hence the exact match against EXPECTED_COUNTS/EXPECTED_DISTRIBUTION. Teaching
    ``generate_fixture`` to emit a variant means teaching this check which variants are
    legitimate; :func:`validate_generated` already follows the fixture's own specs.
    """
    if not isinstance(manifest, dict):
        return ["is not a JSON object"]

    problems: list[str] = []
    if manifest.get("fixture_marker") != FIXTURE_MARKER:
        problems.append("is missing the reconciliation fixture marker")
    version = manifest.get("manifest_version")
    if (
        isinstance(version, bool)
        or not isinstance(version, int)
        or version != FIXTURE_MANIFEST_VERSION
    ):
        problems.append(
            f"has an unsupported manifest_version (expected int {FIXTURE_MANIFEST_VERSION})"
        )
    for field in ("source_run_id", "score_dataset_run_id"):
        if not _is_nonempty_str(manifest.get(field)):
            problems.append(f"has an invalid {field}")
    if not _is_iso_date(manifest.get("as_of_date")):
        problems.append("has an invalid as_of_date")

    counts = manifest.get("counts")
    if (
        not isinstance(counts, dict)
        or set(counts) != set(EXPECTED_COUNTS)
        or not all(_is_positive_int(counts.get(key)) for key in EXPECTED_COUNTS)
    ):
        problems.append("has an invalid counts block")
    elif counts != EXPECTED_COUNTS:
        problems.append("has counts that do not match the fixed fixture")

    distribution = manifest.get("segment_distribution")
    if (
        not isinstance(distribution, dict)
        or not distribution
        or not all(
            _is_nonempty_str(key) and _is_positive_int(value)
            for key, value in distribution.items()
        )
    ):
        problems.append("has an invalid segment_distribution block")
    elif distribution != EXPECTED_DISTRIBUTION:
        problems.append(
            "has a segment_distribution that does not match the fixed fixture"
        )

    return problems


def _ensure_is_fixture_workspace(workspace_dir: Path) -> None:
    """Confirm ``workspace_dir`` is a workspace THIS generator produced; never deletes anything.

    A valid location is not enough (an ordinary dir like ``data/output`` also lives inside the
    project). --clean is only authorized when the workspace holds a
    ``reconciliation_fixture_manifest.json`` that passes minimal schema validation: the marker,
    an int ``manifest_version`` equal to the current one, non-empty run ids, an ISO
    ``as_of_date``, and well-typed ``counts``/``segment_distribution`` matching the fixed
    fixture. A missing/corrupt/foreign/malformed manifest is refused and nothing is deleted.
    """
    manifest_path = workspace_dir / MANIFEST_FILENAME
    refuse = f"Refusing to --clean non-fixture workspace {workspace_dir}"

    if not manifest_path.is_file():
        raise FixtureError(
            f"{refuse}: no {MANIFEST_FILENAME} present; nothing was deleted."
        )
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise FixtureError(
            f"{refuse}: {MANIFEST_FILENAME} is unreadable ({exc}); nothing was deleted."
        ) from exc

    problems = _fixture_manifest_problems(manifest)
    if problems:
        raise FixtureError(
            f"{refuse}: {MANIFEST_FILENAME} {problems[0]}; nothing was deleted."
        )


def generate_fixture(
    workspace_dir,
    *,
    as_of_date: date = AS_OF_DATE,
    clean: bool = False,
    team_a_base_url: str | None = None,
) -> dict:
    """Generate the fixture workspace and return the manifest dict.

    Non-destructive by default: a new timestamped run is created and the manifest is written.
    If a manifest already exists and ``clean`` is False, raises FixtureError rather than
    silently overwriting. ``clean=True`` removes the workspace first, but only after two
    guards pass: :func:`_ensure_removable_workspace` (location) and
    :func:`_ensure_is_fixture_workspace` (a valid fixture manifest marker). So --clean can
    never delete the project root, ``.``, a drive root, an outside path, or an ordinary
    non-fixture directory such as ``data/output``.
    """
    workspace_dir = Path(workspace_dir)
    manifest_path = workspace_dir / MANIFEST_FILENAME

    if clean and workspace_dir.exists():
        safe_target = _ensure_removable_workspace(workspace_dir)
        _ensure_is_fixture_workspace(workspace_dir)
        shutil.rmtree(safe_target)
    if manifest_path.exists():
        raise FixtureError(
            f"{manifest_path} already exists. Pass --clean to regenerate, or choose another --workspace-dir."
        )

    workspace_dir.mkdir(parents=True, exist_ok=True)
    fixture = build_reconciliation_fixture(
        workspace_dir,
        as_of_date=as_of_date,
        team_a_base_url=team_a_base_url,
    )
    observed = validate_generated(fixture, workspace_dir)
    manifest = _build_manifest(fixture, workspace_dir, observed)
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest


def _print_summary(workspace_dir: Path, manifest: dict) -> None:
    artifacts = manifest["artifacts"]
    lines = [
        "Reconciliation fixture generated (mock runtime data; do not commit).",
        f"SOURCE_RUN_ID={manifest['source_run_id']}",
        f"SCORE_DATASET_RUN_ID={manifest['score_dataset_run_id']}",
        f"source_mode={manifest['source_mode']}",
        f"team_a_base_url={manifest['team_a_base_url']}",
        f"as_of_date={manifest['as_of_date']}  data_version={manifest['data_version']}",
        f"counts={manifest['counts']}",
        f"segment_distribution={manifest['segment_distribution']}",
        f"raw_dir: {workspace_dir / artifacts['raw_dir']}",
        f"output_dir: {workspace_dir / artifacts['output_dir']}",
        f"report_dir: {workspace_dir / artifacts['report_dir']}",
        f"customer_feature_dataset: {workspace_dir / artifacts['customer_feature_dataset']}",
        f"customer_score_dataset: {workspace_dir / artifacts['customer_score_dataset']}",
        f"score_dataset_result: {workspace_dir / artifacts['score_dataset_result']}",
        f"manifest: {workspace_dir / MANIFEST_FILENAME}",
    ]
    print("\n".join(lines))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m customer_intelligence.reconciliation.fixture",
        description="Generate the S2-ANL-04 reconciliation fixture (mock runtime data).",
    )
    parser.add_argument(
        "--workspace-dir",
        default=str(DEFAULT_WORKSPACE_DIR),
        help="Directory for fixture artifacts (default: data/reconciliation_fixture).",
    )
    parser.add_argument(
        "--as-of-date",
        default=AS_OF_DATE.isoformat(),
        help="Snapshot as_of_date (default: 2026-07-23).",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Remove the workspace dir before regenerating (avoids silent overwrite).",
    )
    parser.add_argument(
        "--team-a-base-url",
        help="Use this Team A-compatible HTTP API instead of the in-process mock transport.",
    )
    args = parser.parse_args(argv)

    try:
        as_of_date = date.fromisoformat(args.as_of_date)
    except ValueError:
        print(
            f"ERROR: --as-of-date must be an ISO date (YYYY-MM-DD), got {args.as_of_date!r}.",
            file=sys.stderr,
        )
        return 2

    workspace_dir = Path(args.workspace_dir)
    try:
        manifest = generate_fixture(
            workspace_dir,
            as_of_date=as_of_date,
            clean=args.clean,
            team_a_base_url=args.team_a_base_url,
        )
    except FixtureError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    _print_summary(workspace_dir, manifest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
