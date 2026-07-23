import re

from customer_intelligence.contracts.customer import Customer


def normalize_email(email: str) -> str:
    return email.strip().lower()


def normalize_phone(phone: str) -> str:
    return re.sub(r"[^0-9+]", "", phone.strip())


def normalize_customer(customer: Customer) -> Customer:
    return customer.model_copy(update={
        "full_name": " ".join(customer.full_name.split()),
        "email": normalize_email(str(customer.email)),
        "phone": normalize_phone(customer.phone),
    })
