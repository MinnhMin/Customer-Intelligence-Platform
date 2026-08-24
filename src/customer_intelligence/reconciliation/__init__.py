"""S2-ANL-04 reconciliation package.

End-to-end reconciliation that, for one published snapshot, proves the Customer Score
Dataset, the Customer Insight API and the Dashboard agree. The logic is Streamlit-free and
reuses the Dashboard's own repository/aggregations so there is a single source of
aggregation truth; it computes every expected value from the running dataset/API and never
hard-codes a KPI, revenue total or score.
"""

from customer_intelligence.reconciliation.report import (
    ApiProbe,
    ApiResult,
    CheckResult,
    Difference,
    ReconciliationReport,
    SourceProbe,
    reconcile,
    write_reconciliation_report,
)

__all__ = [
    "ApiProbe",
    "ApiResult",
    "CheckResult",
    "Difference",
    "ReconciliationReport",
    "SourceProbe",
    "reconcile",
    "write_reconciliation_report",
]
