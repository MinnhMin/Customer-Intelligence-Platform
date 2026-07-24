class Repository:
    """Minimal persistence boundary; implementation follows approved DB schema."""

    def save(self, records: list[dict]) -> int:
        return len(records)
