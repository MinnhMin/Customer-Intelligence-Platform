from collections import defaultdict

from customer_intelligence.contracts.customer import Customer


def group_customers(customers: list[Customer]) -> dict[int, list[Customer]]:
    groups: dict[int, list[Customer]] = defaultdict(list)
    for customer in customers:
        groups[customer.id].append(customer)
    return dict(groups)


def canonical_customers(customers: list[Customer]) -> list[Customer]:
    """Keep one source row per canonical Team A customer ID."""
    return [records[0] for records in group_customers(customers).values()]
