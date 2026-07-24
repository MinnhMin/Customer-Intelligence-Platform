from customer_intelligence.contracts.customer import Customer
from customer_intelligence.customer360.normalization import normalize_customer


def build_customer_dataset(customers: list[Customer]) -> list[dict]:
    return [{
        "customer_id": customer.id,
        "name": customer.full_name,
        "email": str(customer.email),
        "phone": customer.phone,
        "gender": customer.gender,
        "birthday": customer.date_of_birth.isoformat() if customer.date_of_birth else None,
        "nationality": customer.nationality,
        "created_at": customer.created_at.isoformat(),
        "updated_at": customer.updated_at.isoformat(),
    } for customer in map(normalize_customer, customers)]
