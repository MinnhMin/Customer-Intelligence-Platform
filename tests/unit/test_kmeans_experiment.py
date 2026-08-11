"""Unit tests for the S2-ANL-05 K-Means experiment pure logic (experiments/kmeans.py).

Pure logic only: no file IO, no numpy install assumptions beyond the 'experiment' extra.
"""

import numpy as np
import pytest

from customer_intelligence.experiments.kmeans import (
    EXPERIMENT_VERSION,
    FEATURE_NAMES,
    NO_BOOKING_RECENCY_DAYS,
    KMeansExperimentError,
    build_experiment,
    canonicalize,
    evaluate_k_range,
    fit_kmeans,
    preprocess,
    select_recommended_k,
    silhouette_score,
)


def _row(customer_id, booking_count, total_revenue, recency, **extra):
    return {
        "customer_id": customer_id,
        "booking_count": booking_count,
        "total_revenue": total_revenue,
        "days_since_last_booking": recency,
        "as_of_date": "2026-07-23",
        "data_version": "sprint1",
        **extra,
    }


def _spread_rows(n=40):
    """n eligible customers over a few rough profiles (enough for K up to 8)."""
    rows, segments = [], {}
    cid = 1
    profiles = [
        (6, "600.00", 10, "VIP"),
        (2, "120.00", 120, "High Value"),
        (1, "30.00", 15, "Potential"),
        (0, "0", None, "New Customer"),
        (1, "100.00", 200, "Churn Risk"),
        (1, "100.00", 400, "Inactive"),
    ]
    while len(rows) < n:
        booking, revenue, recency, segment = profiles[len(rows) % len(profiles)]
        rows.append(_row(cid, booking, revenue, recency))
        segments[cid] = segment
        cid += 1
    return rows, segments


# --- validation / preprocessing ------------------------------------------------------


def test_preprocess_rejects_negative_revenue():
    rows = [_row(1, 2, "-10.00", 30), _row(2, 1, "5.00", 40)]
    with pytest.raises(KMeansExperimentError, match="non-negative"):
        preprocess(rows, [1, 2])


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "-Infinity", "abc"])
def test_preprocess_rejects_non_finite_or_unparseable_revenue(bad):
    with pytest.raises(KMeansExperimentError):
        preprocess([_row(1, 1, bad, 10), _row(2, 1, "5.00", 10)], [1, 2])


def test_preprocess_rejects_finite_decimal_that_overflows_float():
    # Decimal("1e9999").is_finite() is True, but float("1e9999") == inf, which would poison
    # log1p/standardisation. It must be rejected, not capped/zeroed, before clustering.
    rows = [_row(1, 1, "1e9999", 10), _row(2, 1, "5.00", 10)]
    with pytest.raises(KMeansExperimentError, match="overflow"):
        preprocess(rows, [1, 2])
    with pytest.raises(KMeansExperimentError, match="overflow"):
        build_experiment(
            rows, [1, 2], {1: "VIP", 2: "Potential"},
            source_run_id="s", score_dataset_run_id="d", as_of_date="2026-07-23", data_version="sprint1",
        )


def test_preprocess_rejects_wrong_types():
    with pytest.raises(KMeansExperimentError):
        preprocess([_row(1, 1.5, "5.00", 10), _row(2, 1, "5.00", 10)], [1, 2])
    with pytest.raises(KMeansExperimentError):
        preprocess([_row(1, True, "5.00", 10)], [1])  # bool is not a valid booking_count
    with pytest.raises(KMeansExperimentError, match="days_since_last_booking"):
        preprocess([_row(1, 1, "5.00", -3), _row(2, 1, "5.00", 10)], [1, 2])


def test_preprocess_rejects_duplicate_customer_id():
    with pytest.raises(KMeansExperimentError, match="Duplicate"):
        preprocess([_row(1, 1, "5.00", 10), _row(1, 2, "9.00", 20)], [1])


def test_preprocess_raises_when_eligible_row_missing():
    with pytest.raises(KMeansExperimentError, match="missing"):
        preprocess([_row(1, 1, "5.00", 10)], [1, 999])


def test_quarantined_duplicate_rows_do_not_block_another_eligible_customer():
    rows = [
        _row(1, 1, "5.00", 10),
        _row(1, 1, "5.00", 10),
        _row(2, 1, "5.00", 10),
        _row(3, 1, "9.00", 20),
    ]

    pre = preprocess(rows, [2, 3])

    assert pre.customer_ids == [2, 3]


def test_preprocess_matrix_shape_and_scaling():
    rows, _ = _spread_rows(12)
    pre = preprocess(rows, [r["customer_id"] for r in rows])
    assert pre.matrix.shape == (12, len(FEATURE_NAMES))
    # z-score: every non-constant column has ~zero mean and unit variance.
    means = pre.matrix.mean(axis=0)
    assert np.allclose(means, 0, atol=1e-9)


def test_preprocess_reports_effective_std_for_constant_features():
    rows = [_row(1, 1, "5.00", 10), _row(2, 1, "5.00", 10)]

    pre = preprocess(rows, [1, 2])

    assert pre.scaler_std == [1.0, 1.0, 1.0, 1.0]


# --- null recency handling -----------------------------------------------------------


def test_null_recency_is_imputed_and_flagged_not_dropped():
    rows = [_row(1, 0, "0", None), _row(2, 3, "90.00", 20), _row(3, 0, "0", None)]
    pre = preprocess(rows, [1, 2, 3])
    assert pre.customer_ids == [1, 2, 3]  # no customer silently dropped
    assert pre.imputed_recency_count == 2
    # has_booking indicator and the sentinel recency for the no-booking customers.
    assert list(pre.has_booking) == [0.0, 1.0, 0.0]
    assert pre.recency_imputed[0] == float(NO_BOOKING_RECENCY_DAYS)
    assert pre.recency_imputed[1] == 20.0


# --- deterministic / canonical labels ------------------------------------------------


def test_build_experiment_is_reproducible():
    rows, segments = _spread_rows(48)
    eligible = [r["customer_id"] for r in rows]
    kwargs = dict(source_run_id="s", score_dataset_run_id="d", as_of_date="2026-07-23", data_version="sprint1")
    a = build_experiment(rows, eligible, segments, **kwargs)
    b = build_experiment(rows, eligible, segments, **kwargs)
    assert a.assignments == b.assignments
    assert a.report["reproducibility_checksum"] == b.report["reproducibility_checksum"]
    assert a.report["recommended_k"] == b.report["recommended_k"]


def test_canonicalize_orders_by_business_profile():
    # Two clusters: cluster label 0 is low revenue, label 1 is high revenue.
    labels = np.array([0, 0, 1, 1])
    revenue = np.array([10.0, 20.0, 900.0, 800.0])
    booking = np.array([1.0, 1.0, 6.0, 5.0])
    recency = np.array([300.0, 320.0, 5.0, 8.0])
    canonical = canonicalize(labels, recency, booking, revenue)
    # Highest-revenue cluster becomes canonical id 0.
    assert list(canonical) == [1, 1, 0, 0]


def test_canonical_labels_stable_across_runs():
    rows, _ = _spread_rows(30)
    pre = preprocess(rows, [r["customer_id"] for r in rows])
    _metrics1, labels1 = evaluate_k_range(pre, k_min=2, k_max=5)
    _metrics2, labels2 = evaluate_k_range(pre, k_min=2, k_max=5)
    for k in labels1:
        assert list(labels1[k]) == list(labels2[k])


# --- invalid K -----------------------------------------------------------------------


def test_fit_kmeans_rejects_invalid_k():
    rows, _ = _spread_rows(10)
    pre = preprocess(rows, [r["customer_id"] for r in rows])
    with pytest.raises(KMeansExperimentError, match=">= 2"):
        fit_kmeans(pre.matrix, 1)
    with pytest.raises(KMeansExperimentError, match="smaller than"):
        fit_kmeans(pre.matrix, 10)  # k must be < n
    with pytest.raises(KMeansExperimentError):
        fit_kmeans(pre.matrix, True)  # bool is not an int k


def test_evaluate_k_range_filters_and_validates():
    rows, _ = _spread_rows(5)
    pre = preprocess(rows, [r["customer_id"] for r in rows])
    # k_max beyond n-1 is silently filtered; only K < n survive.
    metrics, labels = evaluate_k_range(pre, k_min=2, k_max=8)
    assert [m["k"] for m in metrics] == [2, 3, 4]
    assert set(labels) == {2, 3, 4}
    with pytest.raises(KMeansExperimentError, match="k_min"):
        evaluate_k_range(pre, k_min=1, k_max=4)
    with pytest.raises(KMeansExperimentError, match="No valid K"):
        evaluate_k_range(preprocess([_row(1, 1, "5.00", 10), _row(2, 1, "5.00", 10)], [1, 2]), k_min=3, k_max=8)


def test_evaluate_k_range_skips_degenerate_empty_clusters():
    rows = [_row(customer_id, 1, "5.00", 10) for customer_id in range(1, 5)]

    with pytest.raises(KMeansExperimentError, match="non-empty clusters"):
        evaluate_k_range(preprocess(rows, [1, 2, 3, 4]), k_min=2, k_max=3)


def test_silhouette_score_processes_distances_in_batches():
    matrix = np.array([[0.0], [0.1], [10.0], [10.1]])
    labels = np.array([0, 0, 1, 1])

    assert silhouette_score(matrix, labels, batch_size=2) == pytest.approx(0.99, abs=0.01)


# --- recommended K selection ---------------------------------------------------------


def test_select_recommended_k_prefers_no_small_cluster_then_silhouette():
    metrics = [
        {"k": 2, "silhouette": 0.5, "small_clusters": []},
        {"k": 3, "silhouette": 0.9, "small_clusters": [2]},  # higher sil but a tiny cluster
        {"k": 4, "silhouette": 0.6, "small_clusters": []},
    ]
    k, reason = select_recommended_k(metrics)
    assert k == 4  # best silhouette among clusters with no small cluster
    assert "silhouette" in reason.lower()


def test_select_recommended_k_ties_prefer_smaller_k():
    metrics = [
        {"k": 3, "silhouette": 0.8, "small_clusters": []},
        {"k": 5, "silhouette": 0.8, "small_clusters": []},
    ]
    k, _reason = select_recommended_k(metrics)
    assert k == 3


def test_select_recommended_k_falls_back_when_all_have_small_clusters():
    metrics = [
        {"k": 2, "silhouette": 0.4, "small_clusters": [1]},
        {"k": 3, "silhouette": 0.7, "small_clusters": [2]},
    ]
    k, _reason = select_recommended_k(metrics)
    assert k == 3


# --- no leakage ----------------------------------------------------------------------


def test_segment_and_score_fields_never_affect_clustering():
    rows, segments = _spread_rows(36)
    eligible = [r["customer_id"] for r in rows]
    kwargs = dict(source_run_id="s", score_dataset_run_id="d", as_of_date="2026-07-23", data_version="sprint1")
    baseline = build_experiment(rows, eligible, segments, **kwargs)

    # Inject segment/score leakage fields into the feature rows and flip the comparison map:
    # clustering must be byte-for-byte identical (only the crosstab may change).
    poisoned = [
        {**r, "segment": "VIP", "customer_score": 99, "rule_id": "SEG_VIP", "recency_score": 5}
        for r in rows
    ]
    flipped = {cid: "Inactive" for cid in segments}
    result = build_experiment(poisoned, eligible, flipped, **kwargs)
    assert result.assignments == baseline.assignments
    assert result.report["reproducibility_checksum"] == baseline.report["reproducibility_checksum"]


def test_config_declares_excluded_leakage_features():
    rows, segments = _spread_rows(30)
    result = build_experiment(
        rows, [r["customer_id"] for r in rows], segments,
        source_run_id="s", score_dataset_run_id="d", as_of_date="2026-07-23", data_version="sprint1",
    )
    config = result.report["config"]
    assert config["experiment_version"] == EXPERIMENT_VERSION
    assert "avg_spending" in config["excluded_features"]
    assert "segment" in config["excluded_features"]
    assert "customer_score" in config["excluded_features"]
    assert set(config["feature_names"]) == set(FEATURE_NAMES)
    # None of the leakage fields are used as an input feature.
    for banned in ("segment", "customer_id", "customer_score", "rule_id", "avg_spending"):
        assert banned not in config["feature_names"]


def test_crosstab_always_shows_six_official_segments():
    rows, segments = _spread_rows(36)
    result = build_experiment(
        rows, [r["customer_id"] for r in rows], segments,
        source_run_id="s", score_dataset_run_id="d", as_of_date="2026-07-23", data_version="sprint1",
    )
    table = result.report["comparison"]["recommended"]["cluster_x_segment"]
    official = {"VIP", "High Value", "Potential", "New Customer", "Inactive", "Churn Risk"}
    for _cluster, counts in table.items():
        assert official.issubset(set(counts))
