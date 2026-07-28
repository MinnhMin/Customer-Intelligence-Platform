from dataclasses import dataclass, field
from datetime import date

from customer_intelligence.contracts.booking import Booking
from customer_intelligence.contracts.customer import Customer
from customer_intelligence.contracts.hotel import Hotel
from customer_intelligence.contracts.transaction import Transaction
from customer_intelligence.customer360.metrics import compute_customer_metrics
from customer_intelligence.quality.audit import build_audit_event


@dataclass
class FeatureDatasetResult:
    features: list[dict] = field(default_factory=list)
    audit_events: list[dict] = field(default_factory=list)


def build_feature_dataset(
    customers: list[Customer],
    hotels: list[Hotel],
    bookings: list[Booking],
    valid_transactions: list[Transaction],
    bookings_by_id: dict[int, Booking],
    *,
    run_id: str,
    as_of_date: date,
) -> FeatureDatasetResult:
    hotel_cities = {hotel.id: hotel.city for hotel in hotels}
    events: list[dict] = []
    result: list[dict] = []
    for customer in customers:
        metrics = compute_customer_metrics(customer.id, bookings, valid_transactions, bookings_by_id, as_of_date)
        favorite_hotel_id = metrics["favorite_hotel_id"]
        if favorite_hotel_id is not None and favorite_hotel_id not in hotel_cities:
            # feature_dataset_contract.md section 4: keep favorite_hotel_id as-is,
            # only null favorite_location, and record a Data Quality Issue.
            events.append(build_audit_event(
                run_id=run_id, customer_id=customer.id, source_endpoint="/hotels",
                event_type="favorite_hotel_unmapped", event_category="data_quality_issue",
                field_name="favorite_hotel_id", raw_value=favorite_hotel_id, action="null_favorite_location",
                reason="favorite_hotel_id has no matching Hotel record.",
            ))
            metrics["favorite_location"] = None
        else:
            city = hotel_cities.get(favorite_hotel_id)
            if city is not None and not city.strip():
                events.append(build_audit_event(
                    run_id=run_id, customer_id=customer.id, source_endpoint="/hotels",
                    source_record_id=favorite_hotel_id, event_type="empty_hotel_city",
                    event_category="data_quality_issue", field_name="city", raw_value=city,
                    action="null_favorite_location", reason="Favorite hotel's city is empty after trimming.",
                ))
                metrics["favorite_location"] = None
            else:
                metrics["favorite_location"] = city.strip() if city is not None else None
        result.append(metrics)
    return FeatureDatasetResult(features=result, audit_events=events)
