"""Static catalog for GET /segments.

The six official segments, their precedence and fallback come from the approved
Segmentation Framework (S2-C360-01); the catalog version tracks the approved-draft
Rule Definition version used by the runtime segmentation logic (S2-C360-03).
This endpoint is a lookup catalog, not the Dashboard's Segment Distribution.
"""

from customer_intelligence.customer360.segmentation import RULE_VERSION

SEGMENT_CATALOG_VERSION = RULE_VERSION

# precedence_rank 1 = highest precedence (Churn Risk), 6 = Potential fallback,
# matching segmentation_framework.md section 5. business_role carries no thresholds.
SEGMENT_CATALOG: list[dict] = [
    {
        "segment": "Churn Risk",
        "precedence_rank": 1,
        "is_fallback": False,
        "business_role": "Khách có dấu hiệu rời bỏ, ưu tiên giữ chân.",
    },
    {
        "segment": "VIP",
        "precedence_rank": 2,
        "is_fallback": False,
        "business_role": "Khách giá trị/gắn bó cao, ưu tiên chăm sóc.",
    },
    {
        "segment": "High Value",
        "precedence_rank": 3,
        "is_fallback": False,
        "business_role": "Giá trị cao nhưng chưa đạt VIP.",
    },
    {
        "segment": "New Customer",
        "precedence_rank": 4,
        "is_fallback": False,
        "business_role": "Khách mới theo tín hiệu lifecycle được xác nhận.",
    },
    {
        "segment": "Inactive",
        "precedence_rank": 5,
        "is_fallback": False,
        "business_role": "Từng hoạt động nhưng đã ngừng theo rule chính thức.",
    },
    {
        "segment": "Potential",
        "precedence_rank": 6,
        "is_fallback": True,
        "business_role": "Fallback cho customer hợp lệ chưa khớp rule chuyên biệt.",
    },
]
