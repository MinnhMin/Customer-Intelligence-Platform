"""Customer Intelligence API v1 (S3-ANL-02).

A boundary of its own: the versioned contract in team-c-api-contract/openapi.yaml
requires a four-field `meta` and a `request_id` on every error, neither of which
the Sprint 2 envelope carries, and it publishes a different error enum. Sharing
the Sprint 2 response helpers would either break those routes or leak a code
(`SCORE_NOT_READY`) that the v1 contract does not define, so v1 keeps its own
envelope, error enum, repository and projections.
"""
