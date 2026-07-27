import re

from customer_intelligence.contracts.customer import Customer

# docs/sprint1/identity_business_rules.md, section 2: trim + lowercase only,
# no provider-specific rewriting (dots, +tag). Internal whitespace or a shape
# that isn't local@domain.tld is invalid.
_EMAIL_SHAPE_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")

# section 3: strip separators, fold a leading "00" to "+", keep a leading
# domestic "0". Invalid if empty, contains letters, or "+" is not a single
# leading character.
_PHONE_SEPARATORS_RE = re.compile(r"[\s\-.()]")


def normalize_email(raw: str) -> tuple[str, bool]:
    normalized = raw.strip().lower()
    if not normalized or any(ch.isspace() for ch in normalized):
        return normalized, False
    if not _EMAIL_SHAPE_RE.match(normalized):
        return normalized, False
    return normalized, True


def normalize_phone(raw: str) -> tuple[str, bool]:
    cleaned = _PHONE_SEPARATORS_RE.sub("", raw.strip())
    if cleaned.startswith("00"):
        cleaned = "+" + cleaned[2:]
    if not cleaned:
        return cleaned, False
    digits = cleaned[1:] if cleaned.startswith("+") else cleaned
    if not digits or not digits.isdigit() or "+" in digits:
        return cleaned, False
    return cleaned, True


def normalize_customer(customer: Customer) -> Customer:
    email, _ = normalize_email(customer.email)
    phone, _ = normalize_phone(customer.phone)
    return customer.model_copy(update={
        "full_name": " ".join(customer.full_name.split()),
        "email": email,
        "phone": phone,
    })
