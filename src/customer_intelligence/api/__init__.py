"""S2-ANL-02 Customer Insight API.

Implements the four Sprint 2 read-only endpoints defined by the source contract
`docs/sprint2/minh/customer_insight_api_spec.md`:

    GET /customer/{id}/profile
    GET /customer/{id}/segment
    GET /customer/{id}/score
    GET /segments

The service reads the published Customer Score Dataset (S2-DATA-03) and the
Sprint 1 Customer Profile / Feature Dataset from disk; it never recomputes
segments or scores.
"""
