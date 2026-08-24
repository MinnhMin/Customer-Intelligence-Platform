"""S2-ANL-03 Dashboard package.

A read-only dashboard over the published Customer Score Dataset. It never recomputes
segmentation or scoring; it only reads already-published artifacts. The loading and
aggregation logic here is kept free of any Streamlit dependency so the same snapshot
and aggregations can be reused by the S2-ANL-04 reconciliation task.
"""
